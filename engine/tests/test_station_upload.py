"""The weather station sends its own readings to the farm (station.upload, POST /station/upload): with its own key,
which can do nothing else, the way a farm that lives on a server gets its weather."""
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from farmstories import schema, station, sync
from farmstories import homecopy as hc

CODE = "1234-5678-9012"
T0 = 1796860800   # 2026-12-10 00:00 UTC


def rec(at, **k):
    r = {"dateTime": at, "usUnits": 17, "interval": 5, "outTemp": 22.5, "outHumidity": 80, "rain": 0.2,
         "windSpeed": 1.0, "windGust": 2.5, "barometer": 1012.0}
    r.update(k)
    return r


class StationUploadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Test farm", "d", "2026-12-10T00:00:00Z")
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('timezone', 'Asia/Kolkata')")
        con.commit()
        con.close()

    def con(self):
        return sqlite3.connect(self.farm)

    def test_readings_are_kept_once_and_make_the_day(self):
        con = self.con()
        r = station.upload(con, {"software": "test/1", "records": [rec(T0 + i * 300) for i in range(12)]}, now=T0 + 7200)
        self.assertEqual(r["accepted"], 12)
        again = station.upload(con, {"records": [rec(T0 + i * 300) for i in range(12)]}, now=T0 + 7200)
        self.assertEqual(again["accepted"], 0)                     # a retried upload adds nothing
        self.assertEqual(station.upload_state(con)["last_ts"], T0 + 11 * 300)
        day = con.execute("SELECT quantity, attrs FROM events WHERE uid='wx-2026-12-10'").fetchone()
        self.assertAlmostEqual(day[0], 2.4)                         # 12 x 0.2 mm
        self.assertEqual(json.loads(day[1])["how"], "measured")

    def test_us_units_are_turned_metric(self):
        con = self.con()
        station.upload(con, {"records": [rec(T0, usUnits=1, outTemp=68.0, rain=0.1)]}, now=T0)
        t, rain = con.execute("SELECT t_c, rain_mm FROM station_archive").fetchone()
        self.assertAlmostEqual(t, 20.0)
        self.assertAlmostEqual(rain, 2.54)

    def test_bad_records_are_refused(self):
        con = self.con()
        for body in ({"records": "x"}, {"records": [rec(T0, usUnits=3)]}, {"records": [rec(T0 + 30 * 86400)]},
                     {"records": [rec(T0, outTemp="hot")]}, {"records": [rec(T0)] * (station.UPLOAD_MAX + 1)}):
            with self.assertRaises(ValueError):
                station.upload(con, body, now=T0)

    def test_the_key_is_kept_only_as_a_hash(self):
        con = self.con()
        key = station.make_upload_key(con)["key"]
        self.assertTrue(key.startswith("fss_"))
        kept = con.execute("SELECT value FROM farm_meta WHERE key='station_upload_key'").fetchone()[0]
        self.assertNotIn(key, kept)
        self.assertTrue(station.upload_key_ok(con, key))
        self.assertFalse(station.upload_key_ok(con, key + "x"))
        station.make_upload_key(con)                               # a new key replaces the old one
        self.assertFalse(station.upload_key_ok(con, key))


class StationUploadOverHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Test farm", "d", "2026-12-10T00:00:00Z")
        con.commit()
        con.close()
        self.cc = hc.computer_code(self.farm)

    def serve(self, **kw):
        srv = sync.make_server(self.farm, CODE, host="127.0.0.1", port=0, **kw)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return "http://127.0.0.1:%d" % srv.server_address[1]

    def req(self, base, method, path, body=None, headers=None):
        r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method)
        r.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            r.add_header(k, v)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_the_station_key_sends_readings_and_nothing_else(self):
        base = self.serve(remote=True)
        st, _ = self.req(base, "POST", "/station/upload-key", {}, {"X-Farm-Code": CODE})
        self.assertEqual(st, 403)                                   # a phone's pairing code can't make one
        st, out = self.req(base, "POST", "/station/upload-key", {}, {"X-Farm-Code": self.cc})
        self.assertEqual(st, 200)
        auth = {"Authorization": "Bearer " + out["key"]}
        self.assertEqual(self.req(base, "GET", "/station/upload/state", headers=auth), (200, {"last_ts": 0}))
        st, out = self.req(base, "POST", "/station/upload", {"software": "t", "records": [rec(1796860800)]}, auth)
        self.assertEqual((st, out["accepted"]), (200, 1))
        self.assertEqual(self.req(base, "GET", "/farm/name", headers=auth)[0], 401)   # the key opens nothing else
        st, _ = self.req(base, "POST", "/station/upload", {"records": []}, {"Authorization": "Bearer fss_wrong"})
        self.assertEqual(st, 401)
        st, _ = self.req(base, "POST", "/station/upload", {"records": []}, {"X-Farm-Code": CODE})
        self.assertEqual(st, 401)                                   # nor does the pairing code send readings

    def test_wrong_keys_lock_the_door_for_a_minute(self):
        p = mock.patch.object(sync, "MAX_WRONG_CODES", 2)
        p.start()
        self.addCleanup(p.stop)
        base = self.serve()
        for _ in range(2):
            self.assertEqual(self.req(base, "GET", "/station/upload/state", headers={"Authorization": "Bearer fss_no"})[0], 401)
        self.assertEqual(self.req(base, "GET", "/station/upload/state", headers={"Authorization": "Bearer fss_no"})[0], 429)

    def test_the_pi_script_sends_the_archive_and_catches_up(self):
        import subprocess, sys
        wx = os.path.join(self.tmp.name, "weewx.sdb")
        w = sqlite3.connect(wx)
        w.execute("CREATE TABLE archive (dateTime INTEGER PRIMARY KEY, usUnits INTEGER, interval INTEGER, outTemp REAL, "
                  "outHumidity REAL, rain REAL, windSpeed REAL, windGust REAL, barometer REAL, soilMoist1 REAL)")
        w.executemany("INSERT INTO archive VALUES (?,17,5,24.0,70,0.4,1.2,3.0,1010,NULL)", [(T0 + i * 300,) for i in range(30)])
        w.commit()
        base = self.serve()
        con = sqlite3.connect(self.farm)
        key = station.make_upload_key(con)["key"]
        con.close()
        script = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "farmstories_station_upload.py")
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
        env["FARMSTORIES_STATION_KEY"] = key
        run = lambda: subprocess.run([sys.executable, "-I", script, "--url", base, "--db", wx], env=env,  # noqa: E731
                                     capture_output=True, text=True, timeout=60)
        out = run()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("sent 30 readings", out.stdout)
        w.executemany("INSERT INTO archive VALUES (?,17,5,25.0,70,0,1.2,3.0,1010,NULL)", [(T0 + 9000 + i * 300,) for i in range(4)])
        w.commit()
        self.assertIn("sent 4 readings", run().stdout)              # only what is new
        env["FARMSTORIES_STATION_KEY"] = "fss_wrong"
        bad = run()
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("doesn't know this station key", bad.stderr)

    def test_a_computers_copy_sends_the_station_to_the_server(self):
        base = self.serve(copy=True)
        st, _ = self.req(base, "GET", "/station/upload/state", headers={"Authorization": "Bearer fss_x"})
        self.assertEqual(st, 409)


if __name__ == "__main__":
    unittest.main()
