"""Solar: inverter logs and Solar Assistant backups import once, Solar Assistant's inverters are matched to ours, and a
day's energy is summed without filling gaps or adding two sources together. All data here is made up."""
import datetime as dt
import io
import json
import os
import sqlite3
import struct
import tarfile
import tempfile
import unittest
import zipfile
import zlib
from unittest import mock

from farmstories import solar, tsm, weather

HEAD = "#,Device mode,Time,PV input voltage,PV input power,Battery voltage,Battery capacity,Charging current,Battery discharge current,AC output voltage,AC output frequency,AC output apparent power,AC output active power,Output load percent\n"
HEAD_GRID = "#,Device mode,Time,PV input voltage,PV input power,Grid voltage,Grid frequency,Battery voltage,Battery capacity,Charging current,Battery discharge current,AC output voltage,AC output frequency,AC output apparent power,AC output active power,Output load percent\n"


def row(i, t, pw, ow=100, grid=False):
    g = "0.0,0.0," if grid else ""
    return "%d,Battery,%s,70.0,%s,%s50.0,80,0.0,0.0,230.0,50.0,120,%s,2\n" % (i, t, pw, g, ow)


class SolarTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.con = sqlite3.connect(":memory:")
        self.con.execute("CREATE TABLE farm_meta (key TEXT PRIMARY KEY, value TEXT)")
        daily = os.path.join(self.d, "Daily data")
        runs = os.path.join(self.d, "Borewell runs")
        os.makedirs(daily)
        os.makedirs(runs)
        # 1 kW for an hour of 5-minute readings, newest first as the app writes them, then a 2-hour gap.
        ts = ["2024/03/01 %02d:%02d:00" % (10 + m // 60, m % 60) for m in range(0, 65, 5)] + ["2024/03/01 13:05:00"]
        with open(os.path.join(daily, "datalog_111_2024-03-01_00_00_2024-03-01_23_59_1.csv"), "w") as f:
            f.write(HEAD + "".join(row(i, t, 1000) for i, t in enumerate(reversed(ts))))
        with open(os.path.join(runs, "datalog_222_2024.csv"), "w") as f:
            f.write(HEAD_GRID + row(1, "2024/03/01 10:00:00", 500, grid=True) + row(2, "2024/03/01 10:10:00", 500, grid=True))
        with open(os.path.join(self.d, "notes.csv"), "w") as f:
            f.write("not,a,log\n")

    def test_import_once_and_energy(self):
        r = solar.import_folder(self.con, self.d)
        self.assertEqual(r["files"], 2)
        self.assertEqual(r["by_inverter"], {"Inverter 1": 14, "Inverter 2": 2})
        self.assertEqual(solar.import_folder(self.con, self.d)["added"], 0)
        days = {d["inverter"]: d for d in solar.days(self.con)}
        self.assertAlmostEqual(days["Inverter 1"]["pv_kwh"], 1.0)        # the 2-hour gap is not counted
        self.assertAlmostEqual(days["Inverter 2"]["pv_kwh"], 0.08, places=2)
        s = solar.summary(self.con)
        self.assertEqual(s["marks"][0]["label"], "Borewell runs")
        self.assertEqual(len(s["totals"]), 1)
        self.assertEqual(len(solar.day(self.con, "2024-03-01")["inverters"]["Inverter 1"]), 14)
        with self.assertRaises(ValueError):
            solar.import_folder(self.con, os.path.join(self.d, "nowhere"))


# ---- a made-up Solar Assistant backup, written with the encodings InfluxDB uses

def _uv(n):
    out = bytearray()
    while n >= 0x80:
        out.append(n & 0x7F | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def _zz(v):
    return v << 1 if v >= 0 else (-v << 1) - 1


def ts_raw(ts):
    return bytes([0]) + struct.pack(">%dQ" % len(ts), ts[0], *[b - a for a, b in zip(ts, ts[1:])])


def ts_rle(first, step_s, n):        # deltas scaled down by 10^9, as InfluxDB does for whole seconds
    return bytes([2 << 4 | 9]) + struct.pack(">Q", first) + _uv(step_s) + _uv(n)


def ints_raw(vals):
    zz, prev = [], 0
    for v in vals:
        zz.append(_zz(v - prev))
        prev = v
    return bytes([0]) + struct.pack(">%dQ" % len(zz), *zz)


def ints_rle(first, delta, n):
    return bytes([2 << 4]) + struct.pack(">Q", _zz(first)) + _uv(_zz(delta)) + _uv(n - 1)


def floats_gorilla(vals):
    bits = []

    def put(v, n):
        bits.extend((v >> (n - 1 - i)) & 1 for i in range(n))
    words = [struct.unpack(">Q", struct.pack(">d", v))[0] for v in vals] + [tsm.UVNAN]
    put(words[0], 64)
    for a, b in zip(words, words[1:]):
        x = a ^ b
        if not x:
            bits.append(0)
            continue
        lead, trail = min(64 - x.bit_length(), 31), (x & -x).bit_length() - 1
        m = 64 - lead - trail
        put(0b11, 2)
        put(lead, 5)
        put(m & 0x3F, 6)
        put(x >> trail, m)
    bits += [0] * (-len(bits) % 8)
    return bytes([1 << 4]) + bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))


def tsm_file(series):
    """series: [(key, type, [(timestamps, ts bytes, value bytes)])] -> a TSM file."""
    out, index = bytearray(tsm.MAGIC + b"\x01"), bytearray()
    for key, typ, blocks in sorted(series):
        index += struct.pack(">H", len(key)) + key + bytes([typ]) + struct.pack(">H", len(blocks))
        for ts, tb, vb in blocks:
            data = bytes([typ]) + _uv(len(tb)) + tb + vb
            index += struct.pack(">qqQI", ts[0], ts[-1], len(out), 4 + len(data))
            out += struct.pack(">I", zlib.crc32(data)) + data
    return bytes(out + index + struct.pack(">Q", len(out)))


def backup_zip(path, series):
    tsm_bytes = tsm_file(series)
    tbuf = io.BytesIO()
    with tarfile.open(fileobj=tbuf, mode="w:gz") as tf:
        info = tarfile.TarInfo("solar_assistant/autogen/1/000000001-000000001.tsm")
        info.size = len(tsm_bytes)
        tf.addfile(info, io.BytesIO(tsm_bytes))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("20240302T060000Z.manifest", "{}")
        z.writestr("20240302T060000Z.meta", b"\x00")
        z.writestr("20240302T060000Z.s1.tar.gz", tbuf.getvalue())


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
T0 = int(dt.datetime(2024, 3, 2, 10, 0, tzinfo=IST).timestamp()) * 10 ** 9   # 10:00 at the farm
N = 361                                                                       # every 10 s, 10:00 to 11:00
TS = [T0 + i * 10 ** 10 for i in range(N)]


def made_up_backup(path):
    k = lambda m, f: m.replace(" ", "\\ ").encode() + tsm.FIELD_SEP + f.encode()
    rle = lambda: ts_rle(T0, 10, N)
    series = [
        # inverter_0: 1,200 W at about 90 V, in two blocks (raw timestamps, then run-length)
        (k("PV power", "inverter_0"), tsm.INTEGER, [(TS[:200], ts_raw(TS[:200]), ints_raw([1200] * 200)),
                                                    (TS[200:], rle_from(200), ints_rle(1200, 0, N - 200))]),
        (k("PV voltage", "inverter_0"), tsm.FLOAT, [(TS, rle(), floats_gorilla([90.0 if i % 2 else 90.5 for i in range(N)]))]),
        # inverter_1: 2,400 W at about 60 V
        (k("PV power", "inverter_1"), tsm.INTEGER, [(TS, rle(), ints_rle(2400, 0, N))]),
        (k("PV voltage", "inverter_1"), tsm.FLOAT, [(TS, rle(), floats_gorilla([60.0 if i % 2 else 60.25 for i in range(N)]))]),
        (k("Load power", "inverter_0"), tsm.INTEGER, [(TS, rle(), ints_raw([300 + (i % 3) for i in range(N)]))]),
        (k("Load power", "inverter_1"), tsm.INTEGER, [(TS, rle(), ints_rle(100, 0, N))]),
        (k("Battery voltage", "inverter_0"), tsm.FLOAT, [(TS, rle(), floats_gorilla([52.5] * N))]),
        (k("Battery current", "inverter_0"), tsm.FLOAT, [(TS, rle(), floats_gorilla([5.0 if i % 2 == 0 else -2.0 for i in range(N)]))]),
        (k("Battery state of charge", "combined"), tsm.INTEGER, [(TS, rle(), ints_raw([60 + i // 120 for i in range(N)]))]),
        (k("Grid power", "combined"), tsm.INTEGER, [(TS, rle(), ints_rle(0, 0, N))]),     # not imported
    ]
    backup_zip(path, series)


def rle_from(i):
    return ts_rle(TS[i], 10, N - i)


def log(path, serial, day, volts, n=14, watts=1000, sec=0):
    with open(os.path.join(path, "datalog_%s_%s.csv" % (serial, day)), "w") as f:
        f.write(HEAD + "".join("%d,Battery,%s 10:%02d:%02d,%s,%s,50.0,80,0.0,0.0,230.0,50.0,120,100,2\n"
                               % (i, day.replace("-", "/"), i * 5 % 60, sec, volts, watts) for i in range(n)))


class SolarAssistantTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.con = sqlite3.connect(":memory:")
        self.con.execute("CREATE TABLE farm_meta (key TEXT PRIMARY KEY, value TEXT)")
        # the inverter app's logs: serial 111 at 60 V, 222 at 90 V (each gets its own folder: one log a serial a day)
        self.logs = os.path.join(self.d, "logs")
        os.makedirs(self.logs)
        log(self.logs, "111", "2024-03-01", 60.0)
        log(self.logs, "222", "2024-03-01", 90.0)
        self.zip = os.path.join(self.d, "sa-backup.zip")
        made_up_backup(self.zip)

    def test_decoders(self):
        # simple8b: selector 0 is 240 ones; selector 15 is one 60-bit value
        t = tsm.times(bytes([1 << 4 | 9]) + struct.pack(">QQ", 10 ** 18, 0))
        self.assertEqual((len(t), t[-1] - t[0]), (241, 240 * 10 ** 9))
        packed = bytes([1 << 4]) + struct.pack(">QQQQ", _zz(5), 15 << 60 | _zz(2), 15 << 60 | _zz(0), 15 << 60 | _zz(-4))
        self.assertEqual(tsm.integers(packed), [5, 7, 7, 3])
        self.assertEqual(tsm.floats(floats_gorilla([1.5, 1.5, -3.25, 1e6]), 4), [1.5, 1.5, -3.25, 1e6])
        self.assertEqual(tsm.measurement(b"PV\\ power,host=x"), "PV power")
        with self.assertRaises(tsm.TSMError):
            list(tsm.series(b"not a tsm file at all", lambda *a: True))

    def test_backup_matches_inverters_and_imports_once(self):
        solar.import_folder(self.con, self.logs)          # Inverter 1 = serial 111 (60 V), Inverter 2 = 222 (90 V)
        r = solar.import_solar_assistant(self.con, self.zip, tz=IST)
        # inverter_0 runs at 90 V, so it is Inverter 2, though it comes first
        self.assertEqual(solar.summary(self.con)["solar_assistant"], {"names": {"inverter_0": "Inverter 2", "inverter_1": "Inverter 1"},
                                                                      "matched_by": "PV voltage"})
        self.assertEqual(r["backups"][0]["from"], "2024-03-02T10:00:00")
        self.assertEqual(r["backups"][0]["to"], "2024-03-02T10:55:00")    # 11:00 has one reading: waits for the next backup
        self.assertEqual(r["by_inverter"], {"Inverter 2": 12, "Inverter 1": 12})
        self.assertEqual(solar.import_solar_assistant(self.con, self.zip, tz=IST)["added"], 0)
        row = self.con.execute("SELECT pv_w, pv_v, out_w, batt_v, charge_a, discharge_a, batt_pct, grid_v, source FROM solar_readings "
                               "WHERE inverter='Inverter 2' AND at='2024-03-02T10:00:00'").fetchone()
        self.assertEqual(row, (1200, 90.2, 301, 52.5, 2.5, 1.0, 60.0, None, "solar_assistant"))
        days = {(d["inverter"], d["day"]): d for d in solar.days(self.con)}
        self.assertAlmostEqual(days[("Inverter 2", "2024-03-02")]["pv_kwh"], 1.1)    # 12 readings, 11 five-minute steps
        self.assertAlmostEqual(days[("Inverter 1", "2024-03-02")]["pv_kwh"], 2.2)
        self.assertEqual(days[("Inverter 1", "2024-03-01")]["source"], "csv")
        s = solar.summary(self.con)
        self.assertEqual([x["source"] for x in s["sources"]], ["csv", "solar_assistant"])
        self.assertTrue(all(x["imported"] for x in s["sources"]))
        d = solar.day(self.con, "2024-03-02")
        self.assertEqual(d["together"][0], {"t": "10:00", "pv_w": 3600, "out_w": 401, "batt_pct": 60.0})
        self.assertEqual(len(d["together"]), 12)

    def test_the_page_reads_a_backup_by_the_farms_clock(self):
        from farmstories import weatherroutes
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('timezone', '+02:00')")
        con, test = self.con, self

        class Sync:
            def write(self, fn, *a):
                return fn(con, *a)
            read = write

        class H:
            def _here(self):
                return True

            def _json(self):
                return {"folder": test.zip}

            def _send(self, code, body):
                self.sent = code
        h = H()
        weatherroutes.handle_post(Sync(), h, "/solar/import")
        self.assertEqual(h.sent, 200)
        got = [r[0] for r in con.execute("SELECT at FROM solar_readings ORDER BY inverter, at")]
        con.execute("DELETE FROM solar_readings")
        con.execute("DELETE FROM farm_meta WHERE key LIKE 'solar%'")
        solar.import_solar_assistant(con, self.zip, tz=dt.timezone(dt.timedelta(hours=2)))
        self.assertEqual(got, [r[0] for r in con.execute("SELECT at FROM solar_readings ORDER BY inverter, at")])

    def test_overlapping_sources_are_not_added(self):
        solar.import_folder(self.con, self.logs)
        solar.import_solar_assistant(self.con, self.zip, tz=IST)
        more = os.path.join(self.d, "more")
        os.makedirs(more)
        log(more, "111", "2024-03-02", 60.0, n=3, watts=4000, sec=7)    # 10 minutes of the same morning from the app
        self.assertEqual(solar.import_folder(self.con, more)["added"], 3)   # both sources are kept...
        days = {(d["inverter"], d["day"]): d for d in solar.days(self.con)}   # ...but only one is counted
        self.assertEqual(days[("Inverter 1", "2024-03-02")]["source"], "solar_assistant")   # it covers more of the day
        self.assertAlmostEqual(days[("Inverter 1", "2024-03-02")]["pv_kwh"], 2.2)
        self.assertEqual(len(solar.day(self.con, "2024-03-02")["inverters"]["Inverter 1"]), 12)

    def test_day_facts_rain_temperature_and_full_batteries(self):
        solar.import_solar_assistant(self.con, self.zip, tz=IST)
        t = {x["day"]: x for x in solar.summary(self.con)["totals"]}["2024-03-02"]
        self.assertEqual((t["rain_mm"], t["t_max"], t["full_at"]), (None, None, None))   # no station, never full
        self.con.execute("CREATE TABLE events (uid TEXT, kind TEXT, at TEXT, attrs TEXT, deleted_at TEXT)")
        self.con.execute("INSERT INTO events VALUES ('wx-2024-03-02', 'weather', '2024-03-02T00:00:00+05:30', ?, NULL)",
                         ('{"how": "measured", "rain_mm": 12.5, "t_max": 31.0, "t_min": 22.0, "hours_logged": 24}',))
        self.con.execute("UPDATE solar_readings SET batt_pct=99 WHERE at='2024-03-02T10:30:00'")
        t = {x["day"]: x for x in solar.summary(self.con)["totals"]}["2024-03-02"]
        self.assertEqual((t["rain_mm"], t["t_max"], t["t_min"], t["full_at"]), (12.5, 31.0, 22.0, "10:30"))

    def test_sunny_or_cloudy_from_the_satellite(self):
        solar.import_solar_assistant(self.con, self.zip, tz=IST)
        t = {x["day"]: x for x in solar.summary(self.con)["totals"]}["2024-03-02"]
        self.assertEqual((t["sky"], t["sun"]), (None, None))              # nothing kept from NASA yet
        kept = {"place": {"lat": 12.0, "lon": 76.0}, "start": "2024-03-01", "fetched_at": "2024-03-10", "elev_m": 800.0,
                "rain": [0, 0], "tmax": [30, 30], "tmin": [20, 20], "rh": [60, 60], "wind": [2, 2], "sun": [None, 13.0]}
        self.con.execute("INSERT INTO farm_meta VALUES ('wx_history', ?)", (json.dumps(kept),))
        with mock.patch.object(weather, "_place", return_value={"lat": 12.0, "lon": 76.0}):
            s = solar.summary(self.con)
        t = {x["day"]: x for x in s["totals"]}["2024-03-02"]
        rso = (0.75 + 2e-5 * 800) * weather._ra_mm(12.0, 62) / 0.408       # a clear day's sunlight, 2 March
        self.assertEqual((t["sun"], t["sun_mj"]), (round(13.0 / rso, 2), 13.0))
        self.assertEqual(t["sky"], "cloudy")                              # about half a clear day's
        self.assertEqual((s["sunny_pct"], s["cloudy_pct"]), (80, 55))
        self.assertIn("satellites", s["how"])

    def test_folder_finds_backups_and_order_without_logs(self):
        folder = os.path.join(self.d, "downloads")
        os.makedirs(folder)
        made_up_backup(os.path.join(folder, "backup.zip"))
        with open(os.path.join(folder, "other.zip"), "wb") as f:
            f.write(b"not a zip")
        r = solar.import_solar_assistant(self.con, folder, tz=IST)
        self.assertEqual(r["files"], 0)
        self.assertEqual(len(r["backups"]), 1)
        # nothing to match against: in order
        self.assertEqual(solar.summary(self.con)["solar_assistant"]["names"], {"inverter_0": "Inverter 1", "inverter_1": "Inverter 2"})
        with self.assertRaises(ValueError):
            solar.import_solar_assistant(self.con, os.path.join(folder, "other.zip"))
        empty = os.path.join(self.d, "empty")
        os.makedirs(empty)
        with self.assertRaises(ValueError):
            solar.import_solar_assistant(self.con, empty)


if __name__ == "__main__":
    unittest.main()
