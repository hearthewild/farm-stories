"""Solar: readings from the farm's inverters, from two kinds of file.

1. The CSV logs the inverters' own monitoring app exports ("datalog_<serial>_<...>.csv"), one file per inverter, a
   row a minute or so: mode, PV input voltage and power, grid, battery voltage and charge, charging and discharge
   current, and the AC output. Columns are read by their header, so logs with and without the grid columns both
   import. Each inverter is kept apart by its serial (stored only in the farm file) and shown as "Inverter 1",
   "Inverter 2"..., numbered in serial order. The app cuts an export at 1,500 rows, so these cover a few days each.
2. Solar Assistant's backups: the .zip from its Backup page, an InfluxDB database read by tsm.py. It reads the
   inverters every 10 seconds and keeps everything, so one backup fills in years. It calls the inverters "inverter_0",
   "inverter_1"... with no serial, so on the first import each is matched to an inverter already here by its PV voltage
   at full sun (each inverter's panel strings give it its own), else in order; the match is kept in farm_meta
   solar_assistant_inverters. Readings are stored as 5-minute averages: the energy stays right and the farm file
   doesn't grow by millions of rows. Battery charge is the shared bank's, so it is the same for each inverter.

A reading already in is skipped (key: inverter and time), so the same files can be imported again. Days a backup has
already filled are not decoded again, so a newer backup takes seconds once the first is in. Each reading keeps its
source; where two sources cover the same inverter on the same day, the one that covers more of the day is used, so
they are never added together. The decoding runs without holding the farm's save lock; only the writes take it.

A log in a subfolder other than "Daily data" (e.g. "Borewell runs") also marks its time span with the folder's name, so
those runs can be picked out.

A day's energy is the PV power summed over time (each reading counts until the next one, but not for more than 10
minutes, so gaps in the log are not filled with guesses)."""
import csv
import datetime as dt
import json
import os
import re
import sqlite3
import statistics
import struct
import tarfile
import zipfile
import zlib
from bisect import bisect_left
from itertools import permutations
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from . import tsm
from . import weather as _weather
from . import plainjson as _plain

COLS = {   # header -> column
    "Device mode": "mode", "Time": "at", "PV input voltage": "pv_v", "PV input power": "pv_w", "Grid voltage": "grid_v",
    "Battery voltage": "batt_v", "Battery capacity": "batt_pct", "Charging current": "charge_a",
    "Battery discharge current": "discharge_a", "AC output voltage": "out_v", "AC output active power": "out_w",
    "AC output apparent power": "out_va", "Output load percent": "load_pct",
}
NUM = [c for c in COLS.values() if c not in ("mode", "at")]
MAX_GAP_S = 600
EXPORT_CAP = 1500   # the monitoring app stops an export at this many rows
NAME = re.compile(r"datalog_(\d+)_(.*)\.csv$", re.I)

CSV, SA = "csv", "solar_assistant"
SOURCES = {CSV: "Inverter app logs", SA: "Solar Assistant backups"}
BUCKET_S = 300                  # Solar Assistant readings are kept as 5-minute averages
DAY_BUCKETS = 86400 // BUCKET_S
FULL_SUN_W = 800                # PV power above which the PV voltage is an inverter's fingerprint
SA_COLS = {   # Solar Assistant measurement (field "inverter_N") -> column; battery current is split into two
    "PV power": "pv_w", "PV voltage": "pv_v", "Load power": "out_w", "Battery voltage": "batt_v",
    "Grid voltage": "grid_v", "AC output voltage": "out_v", "Battery current": None,
}
SA_SOC = "Battery state of charge"   # field "combined": the shared battery bank
SA_INV = re.compile(r"inverter_(\d+)$")
ACC = ["pv_w", "pv_v", "out_w", "batt_v", "grid_v", "out_v", "charge_a", "discharge_a"]
POS = {c: i for i, c in enumerate(ACC)}
DIGITS = {"pv_w": 0, "out_w": 0, "pv_v": 1, "batt_v": 2, "grid_v": 1, "out_v": 1, "charge_a": 1, "discharge_a": 1}
SA_NUM = ACC + ["batt_pct"]


def _table(con: sqlite3.Connection) -> None:
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='solar_readings'").fetchone():
        con.execute("CREATE TABLE IF NOT EXISTS solar_readings (inverter TEXT NOT NULL, at TEXT NOT NULL, mode TEXT, %s, "
                    "source TEXT, PRIMARY KEY (inverter, at))" % ", ".join("%s REAL" % c for c in NUM))
    elif "source" not in {r[1] for r in con.execute("PRAGMA table_info(solar_readings)")}:
        con.execute("ALTER TABLE solar_readings ADD COLUMN source TEXT")   # older rows: NULL, read as "csv"
    con.execute("CREATE TABLE IF NOT EXISTS solar_marks (inverter TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, "
                "label TEXT NOT NULL, PRIMARY KEY (inverter, start, label))")


def _meta(con: sqlite3.Connection, key: str, default: Any) -> Any:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def _set_meta(con: sqlite3.Connection, key: str, value: Any) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)", (key, json.dumps(value)))


def inverters(con: sqlite3.Connection) -> Dict[str, str]:
    """serial -> name."""
    return _meta(con, "solar_inverters", {})


def _name(con: sqlite3.Connection, serial: str) -> str:
    names = inverters(con)
    if serial not in names:
        names[serial] = "Inverter %d" % (len(names) + 1)
        _set_meta(con, "solar_inverters", names)
    return names[serial]


def _note(con: sqlite3.Connection, source: str, added: int, seen: int) -> None:
    """When each source last brought readings in, for the page (and a nudge when it's been a while)."""
    m = _meta(con, "solar_imports", {})
    m[source] = {"at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "added": added, "readings": seen}
    _set_meta(con, "solar_imports", m)


def _noted(con: sqlite3.Connection, source: str, added: int, seen: int) -> None:
    _note(con, source, added, seen)
    con.commit()


def _num(v: str) -> Optional[float]:
    try:
        return _plain.number(v)
    except (TypeError, ValueError):
        return None


# ---- the inverter app's CSV logs

def read_log(path: str) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    m = NAME.search(os.path.basename(path))
    rows: List[Dict[str, Any]] = []
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        r = csv.reader(f)
        head = next(r, None)
        if not head:
            return None, []
        idx = {COLS[h.strip()]: i for i, h in enumerate(head) if h.strip() in COLS}
        if "at" not in idx:
            return None, []
        for line in r:
            if len(line) <= idx["at"]:
                continue
            try:
                at = dt.datetime.strptime(line[idx["at"]].strip(), "%Y/%m/%d %H:%M:%S").isoformat()
            except ValueError:
                continue
            row: Dict[str, Any] = {"at": at, "mode": line[idx["mode"]].strip() if "mode" in idx else None}
            for c in NUM:
                row[c] = _num(line[idx[c]]) if c in idx and idx[c] < len(line) else None
            rows.append(row)
    return (m.group(1) if m else None), rows


def _import_logs(con: sqlite3.Connection, folder: str) -> Dict[str, Any]:
    folder = os.path.expanduser(folder)
    if not os.path.isdir(folder):
        raise ValueError("that folder isn't there")
    _table(con)
    files = added = seen = 0
    capped: List[Dict[str, str]] = []
    per: Dict[str, int] = {}
    serials = sorted({m.group(1) for _, _, ns in os.walk(folder) for m in map(NAME.search, ns) if m})
    for serial in serials:     # numbered in serial order, so the names don't depend on which folder came first
        _name(con, serial)
    for root, _, names in sorted(os.walk(folder)):
        for n in sorted(names):
            if not NAME.search(n):
                continue
            serial, rows = read_log(os.path.join(root, n))
            if not serial or not rows:
                continue
            files += 1
            inv = _name(con, serial)
            before = con.total_changes
            con.executemany("INSERT OR IGNORE INTO solar_readings (inverter, at, mode, source, %s) VALUES (?, ?, ?, ?, %s)"
                            % (", ".join(NUM), ", ".join("?" * len(NUM))),
                            [(inv, x["at"], x["mode"], CSV, *[x[c] for c in NUM]) for x in rows])
            got = con.total_changes - before
            added += got
            seen += len(rows)
            per[inv] = per.get(inv, 0) + got
            ats = sorted(x["at"] for x in rows)
            label = os.path.basename(root)
            if os.path.abspath(root) != os.path.abspath(folder) and label.lower() != "daily data":
                con.execute("INSERT OR IGNORE INTO solar_marks VALUES (?, ?, ?, ?)", (inv, ats[0], ats[-1], label))
            if len(rows) >= EXPORT_CAP and (dt.datetime.fromisoformat(ats[-1]) - dt.datetime.fromisoformat(ats[0])).days < 20:
                capped.append({"file": n, "inverter": inv, "from": ats[0][:10], "to": ats[-1][:10]})
    if files:
        _note(con, CSV, added, seen)
    con.commit()
    return {"files": files, "readings": seen, "added": added, "by_inverter": per, "cut_short": capped}


def import_folder(con: sqlite3.Connection, folder: str) -> Dict[str, Any]:
    """The inverter app's CSV logs in a folder (and its subfolders)."""
    r = _import_logs(con, folder)
    r["summary"] = summary(con)
    return r


# ---- Solar Assistant backups

def _local(sec: int, tz: Optional[dt.tzinfo]) -> dt.datetime:
    """The farm's clock time (the computer's own zone unless one is given), as the inverter logs are."""
    return dt.datetime.fromtimestamp(sec, tz).replace(tzinfo=None) if tz else dt.datetime.fromtimestamp(sec)


def _inv_no(field: str) -> int:
    m = SA_INV.match(field)
    return int(m.group(1)) if m else 1 << 30


def _ordered(names: Set[str]) -> List[str]:
    def key(n: str) -> Tuple[int, str]:
        m = re.search(r"(\d+)$", n)
        return (int(m.group(1)) if m else 1 << 30, n)
    return sorted(names, key=key)


def find_backups(folder: str) -> List[str]:
    """Solar Assistant backup zips (and unzipped backup folders) in a folder and below."""
    out: List[str] = []
    for root, dirs, names in os.walk(folder):
        if tsm.is_backup_dir(root):
            out.append(root)
            dirs[:] = []
            continue
        dirs.sort()
        out += [os.path.join(root, n) for n in sorted(names)
                if n.lower().endswith(".zip") and tsm.is_backup_zip(os.path.join(root, n))]
    return sorted(out)


def _decode_shard(buf: bytes, names: Dict[str, str], full: Dict[str, Set[str]],
                  tz: Optional[dt.tzinfo]) -> Tuple[Dict[str, List[tuple]], Dict[str, Optional[float]]]:
    """One shard (a week) of a backup -> per Solar Assistant inverter, 5-minute rows (at, *SA_NUM), and each inverter's
    PV voltage at full sun. Blocks wholly inside days already imported for that inverter are passed over."""
    B = BUCKET_S * 10 ** 9
    meas: Dict[bytes, str] = {}
    acc: Dict[str, Dict[int, List[float]]] = {}
    soc: Dict[int, List[float]] = {}
    last: Dict[str, int] = {}

    def m_of(sk: bytes) -> str:
        if sk not in meas:
            meas[sk] = tsm.measurement(sk)
        return meas[sk]

    def want(sk: bytes, field: bytes) -> bool:
        m, f = m_of(sk), field.decode("utf-8", "replace")
        return (m == SA_SOC and f == "combined") or (m in SA_COLS and SA_INV.match(f) is not None)

    def keep(sk: bytes, field: bytes, t0: int, t1: int) -> bool:
        f = field.decode("utf-8", "replace")
        whose = list(names.values()) if f == "combined" else [names[f]] if f in names else []
        if not whose:
            return True
        days = {_local(t0 // 10 ** 9, tz).strftime("%Y-%m-%d"), _local(t1 // 10 ** 9, tz).strftime("%Y-%m-%d")}
        return not all(days <= full.get(n, set()) for n in whose)

    for sk, field, ts, vals in tsm.series(buf, want, keep):
        m, f = m_of(sk), field.decode("utf-8", "replace")
        if m != SA_SOC:
            tgt = acc.setdefault(f, {})
            last[f] = max(last.get(f, 0), ts[-1])
        i, n = 0, len(ts)
        while i < n:
            b = ts[i] // B
            j = bisect_left(ts, (b + 1) * B, i)
            chunk = vals[i:j]
            if m == SA_SOC:
                s = soc.setdefault(b, [0.0, 0])
                s[0] += sum(chunk)
                s[1] += j - i
            else:
                a = tgt.get(b)
                if a is None:
                    a = tgt[b] = [0.0] * (2 * len(ACC))
                if m == "Battery current":      # + charging, - discharging
                    k, k2 = 2 * POS["charge_a"], 2 * POS["discharge_a"]
                    a[k] += sum(v for v in chunk if v > 0)
                    a[k2] -= sum(v for v in chunk if v < 0)
                    a[k + 1] += j - i
                    a[k2 + 1] += j - i
                else:
                    k = 2 * POS[str(SA_COLS[m])]
                    a[k] += sum(chunk)
                    a[k + 1] += j - i
            i = j
    rows: Dict[str, List[tuple]] = {}
    fp: Dict[str, Optional[float]] = {}
    when: Dict[int, str] = {}
    for f, bs in acc.items():
        lim = last[f] + 20 * 10 ** 9      # a 5 minutes still filling up at the end of the backup waits for the next one
        out: List[tuple] = []
        sun: List[float] = []
        for b in sorted(bs):
            if (b + 1) * B > lim:
                continue
            a = bs[b]
            v = [round(a[2 * k] / a[2 * k + 1], DIGITS[c]) if a[2 * k + 1] else None for k, c in enumerate(ACC)]
            s = soc.get(b)
            if b not in when:
                when[b] = _local(b * BUCKET_S, tz).isoformat(timespec="seconds")
            out.append((when[b], *v, round(s[0] / s[1], 1) if s and s[1] else None))
            if v[POS["pv_w"]] is not None and v[POS["pv_w"]] > FULL_SUN_W and v[POS["pv_v"]]:
                sun.append(v[POS["pv_v"]])
        rows[f] = out
        fp[f] = statistics.median(sun) if len(sun) >= 12 else None
    return rows, fp


def _sa_saved(con: sqlite3.Connection) -> Dict[str, Any]:
    return _meta(con, "solar_assistant_inverters", {"names": {}, "how": None})


def _fingerprint(con: sqlite3.Connection, name: str) -> Optional[float]:
    """An inverter's PV voltage at full sun, from readings that didn't come from Solar Assistant."""
    vs = [r[0] for r in con.execute("SELECT pv_v FROM solar_readings WHERE inverter=? AND pv_w > ? AND pv_v > 0 "
                                    "AND COALESCE(source, 'csv') != ?", (name, FULL_SUN_W, SA))]
    return statistics.median(vs) if len(vs) >= 12 else None


def _sa_names(con: sqlite3.Connection, fields: List[str], fp: Dict[str, Optional[float]]) -> Dict[str, str]:
    """Solar Assistant's inverter_N -> our inverter name, decided once and kept."""
    saved = _sa_saved(con)
    names: Dict[str, str] = dict(saved["names"])
    new = [f for f in fields if f not in names]
    if not new:
        return names
    free = [n for n in _ordered(set(inverters(con).values())) if n not in set(names.values())]
    how = "order"
    mine = {n: _fingerprint(con, n) for n in free}
    known = [v for v in mine.values() if v is not None]
    if (1 < len(new) <= len(free) <= 6 and all(fp.get(f) for f in new) and len(known) == len(free)
            and max(known) - min(known) >= 2):
        best = min(permutations(free, len(new)), key=lambda p: sum(abs((fp[f] or 0) - (mine[n] or 0)) for f, n in zip(new, p)))
        names.update(zip(new, best))
        how = "PV voltage"
    else:
        used = set(names.values()) | set(inverters(con).values())
        for f in new:
            if free:
                names[f] = free.pop(0)
            else:
                k = 1
                while "Inverter %d" % k in used:
                    k += 1
                names[f] = "Inverter %d" % k
            used.add(names[f])
    _set_meta(con, "solar_assistant_inverters", {"names": names, "how": saved["how"] or how})
    return names


def _sa_state(con: sqlite3.Connection) -> Tuple[Dict[str, str], Dict[str, Set[str]]]:
    """The inverter match so far, and per inverter the days a backup has already filled."""
    _table(con)
    full: Dict[str, Set[str]] = {}
    for inv, d in con.execute("SELECT inverter, substr(at, 1, 10) FROM solar_readings WHERE source=? GROUP BY 1, 2 "
                              "HAVING COUNT(*) >= ?", (SA, DAY_BUCKETS)):
        full.setdefault(inv, set()).add(d)
    return _sa_saved(con)["names"], full


def _store_backup(con: sqlite3.Connection, rows: Dict[str, List[tuple]], fp: Dict[str, Optional[float]]) -> Dict[str, Any]:
    _table(con)
    names = _sa_names(con, sorted(rows, key=_inv_no), fp)
    added: Dict[str, int] = {}
    for f, rs in rows.items():
        before = con.total_changes
        con.executemany("INSERT OR IGNORE INTO solar_readings (inverter, at, source, %s) VALUES (?, ?, ?, %s)"
                        % (", ".join(SA_NUM), ", ".join("?" * len(SA_NUM))), [(names[f], r[0], SA, *r[1:]) for r in rs])
        added[names[f]] = added.get(names[f], 0) + con.total_changes - before
    con.commit()
    return {"names": names, "added": added}


def _import_backup(write: Callable[..., Any], path: str, tz: Optional[dt.tzinfo]) -> Dict[str, Any]:
    names, full = write(_sa_state)
    res: Dict[str, Any] = {"file": os.path.basename(path.rstrip(os.sep)), "weeks": 0, "readings": 0, "added": 0,
                           "from": None, "to": None, "by_inverter": {}}
    try:
        for _, buf in tsm.tsm_files(path):
            rows, fp = _decode_shard(buf, names, full, tz)
            res["weeks"] += 1
            if not any(rows.values()):
                continue
            got = write(_store_backup, rows, fp)
            names = got["names"]
            for inv, n in got["added"].items():
                res["by_inverter"][inv] = res["by_inverter"].get(inv, 0) + n
                res["added"] += n
            ats = [r[0] for rs in rows.values() for r in rs]
            res["readings"] += len(ats)
            res["from"] = min(filter(None, [res["from"], min(ats)]))
            res["to"] = max(filter(None, [res["to"], max(ats)]))
    except (tarfile.TarError, zipfile.BadZipFile, zlib.error, EOFError, struct.error, IndexError, OSError) as ex:
        raise ValueError("couldn't read %s: %s" % (res["file"], ex))
    return res


def run_import(write: Callable[..., Any], path: str, tz: Optional[dt.tzinfo] = None) -> Dict[str, Any]:
    """A folder (the inverter app's CSV logs and any Solar Assistant backups in it) or one backup .zip.
    write(fn, *args) runs fn(con, *args) holding the farm's save lock; the slow decoding runs between those calls."""
    path = os.path.expanduser((path or "").strip())
    if not path or not os.path.exists(path):
        raise ValueError("that folder or file isn't there")
    out: Dict[str, Any] = {"files": 0, "readings": 0, "added": 0, "by_inverter": {}, "cut_short": [], "backups": []}
    if os.path.isdir(path):
        r = write(_import_logs, path)
        out.update({k: r[k] for k in ("files", "readings", "added", "cut_short")})
        out["by_inverter"] = dict(r["by_inverter"])
        backups = find_backups(path)
    elif tsm.is_backup_zip(path):
        backups = [path]
    else:
        raise ValueError("choose a folder with the inverter logs or Solar Assistant backups, or one backup .zip")
    if not out["files"] and not backups:
        raise ValueError("no inverter logs (datalog_….csv) or Solar Assistant backups (.zip) in that folder")
    for b in backups:
        r = _import_backup(write, b, tz)
        out["backups"].append(r)
        out["readings"] += r["readings"]
        out["added"] += r["added"]
        for inv, n in r["by_inverter"].items():
            out["by_inverter"][inv] = out["by_inverter"].get(inv, 0) + n
    if backups:
        write(_noted, SA, sum(b["added"] for b in out["backups"]), sum(b["readings"] for b in out["backups"]))
    out["summary"] = write(summary)
    return out


def import_solar_assistant(con: sqlite3.Connection, path: str, tz: Optional[dt.tzinfo] = None) -> Dict[str, Any]:
    """One connection, no lock: for a script or a test."""
    return run_import(lambda fn, *a: fn(con, *a), path, tz)


# ---- what the page shows

def _days(con: sqlite3.Connection, d: Optional[str] = None) -> List[Dict[str, Any]]:
    """Per inverter, day and source: readings, time logged and energy, worked out in the database."""
    where, args = ("WHERE at >= ? AND at < ?", (d, d + "~")) if d else ("", ())
    q = """SELECT inverter, day, src, COUNT(*), MIN(at), MAX(at), SUM(MIN(gap, ?)),
                  SUM(CASE WHEN gap > 0 AND gap <= ? THEN COALESCE(pv_w, 0) * gap END),
                  SUM(CASE WHEN gap > 0 AND gap <= ? THEN COALESCE(out_w, 0) * gap END),
                  MAX(COALESCE(pv_w, 0)), MIN(batt_pct), MAX(batt_pct), GROUP_CONCAT(DISTINCT mode)
           FROM (SELECT inverter, COALESCE(source, 'csv') AS src, substr(at, 1, 10) AS day, at, pv_w, out_w, batt_pct, mode,
                        CAST(strftime('%%s', LEAD(at) OVER w) AS INTEGER) - CAST(strftime('%%s', at) AS INTEGER) AS gap
                 FROM solar_readings %s
                 WINDOW w AS (PARTITION BY inverter, COALESCE(source, 'csv'), substr(at, 1, 10) ORDER BY at))
           GROUP BY inverter, day, src""" % where
    best: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in con.execute(q, (MAX_GAP_S, MAX_GAP_S, MAX_GAP_S, *args)):
        x = {"inverter": r[0], "day": r[1], "source": r[2], "readings": r[3], "from": r[4][11:16], "to": r[5][11:16],
             "hours": round((r[6] or 0) / 3600, 1), "pv_kwh": round((r[7] or 0) / 3600 / 1000, 2),
             "out_kwh": round((r[8] or 0) / 3600 / 1000, 2), "pv_peak_w": r[9], "batt_min": r[10], "batt_max": r[11],
             "modes": sorted(set((r[12] or "").split(",")) - {""}), "covered": r[6] or 0}
        k = (r[0], r[1])
        if k not in best or (x["covered"], x["readings"]) > (best[k]["covered"], best[k]["readings"]):
            best[k] = x      # two sources on one inverter-day: the one that covers more of it
    for x in best.values():
        del x["covered"]
    return sorted(best.values(), key=lambda x: (x["day"], x["inverter"]))


def days(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    _table(con)
    return _days(con)


FULL_PCT = 98     # battery at or above this: full, and the inverters hold the panels back


def _day_facts(con: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    """What else is known about each day: the station's rain and temperatures (measured only), how sunny it was
    (NASA POWER's satellite sunlight for the area, as kept by the weather pages) and when the batteries first filled.
    Whether a day was sunny is not guessed from the panels: off-grid, they are held back once the batteries are full
    (most days by mid-morning), so a low total can mean little was used, not little sun."""
    _w = _weather
    out: Dict[str, Dict[str, Any]] = {}
    try:
        for r in _w.station_rows(con):
            out[r["day"]] = {"rain_mm": r["rain_mm"], "t_max": r["t_max"], "t_min": r["t_min"]}
    except sqlite3.Error:      # no events table (a bare farm file, a test)
        pass
    try:
        lat = (_w._place(con) or {}).get("lat")
        first = (con.execute("SELECT MIN(at) FROM solar_readings").fetchone()[0] or "~")[:10]
        for d, s in _w.sunlight(con).items():
            share = _w.sky(d, s["sun_mj"], lat, s.get("elev_m") or 0.0) if d >= first else None
            if share is not None:
                out.setdefault(d, {}).update(sun=share, sky=_w.sky_word(share), sun_mj=round(s["sun_mj"], 1))
    except sqlite3.Error:      # no map tables to find the farm by (a test)
        pass
    for d, t in con.execute("SELECT substr(at, 1, 10), MIN(substr(at, 12, 5)) FROM solar_readings WHERE batt_pct >= ? "
                            "GROUP BY 1", (FULL_PCT,)):
        out.setdefault(d, {})["full_at"] = t
    return out


def summary(con: sqlite3.Connection) -> Dict[str, Any]:
    _table(con)
    ds = _days(con)
    marks = [{"inverter": r[0], "start": r[1], "end": r[2], "label": r[3]}
             for r in con.execute("SELECT inverter, start, end, label FROM solar_marks ORDER BY start")]
    by_day: Dict[str, Dict[str, Any]] = {}
    facts = _day_facts(con)
    for d in ds:
        if d["day"] not in by_day:
            f = facts.get(d["day"], {})
            by_day[d["day"]] = {"day": d["day"], "pv_kwh": 0.0, "out_kwh": 0.0, "hours": 0.0, "inverters": 0,
                                "rain_mm": f.get("rain_mm"), "t_max": f.get("t_max"), "t_min": f.get("t_min"),
                                "full_at": f.get("full_at"), "sun": f.get("sun"), "sky": f.get("sky"), "sun_mj": f.get("sun_mj")}
        t = by_day[d["day"]]
        t["pv_kwh"] = round(t["pv_kwh"] + d["pv_kwh"], 2)
        t["out_kwh"] = round(t["out_kwh"] + d["out_kwh"], 2)
        t["hours"] = max(t["hours"], d["hours"])
        t["inverters"] += 1
    whole = [t for t in by_day.values() if t["hours"] >= 20]
    imports = _meta(con, "solar_imports", {})
    sources = [{"source": r[0], "label": SOURCES.get(r[0], r[0]), "readings": r[1], "first": r[2], "last": r[3],
                "imported": (imports.get(r[0]) or {}).get("at")}
               for r in con.execute("SELECT COALESCE(source, 'csv'), COUNT(*), MIN(at), MAX(at) FROM solar_readings GROUP BY 1 ORDER BY 4")]
    sa = _sa_saved(con)
    n = sum(s["readings"] for s in sources)
    return {"readings": n, "inverters": _ordered(set(inverters(con).values()) | set(sa["names"].values())),
            "days": ds, "totals": sorted(by_day.values(), key=lambda t: t["day"]),
            "whole_days": len(whole), "avg_pv_kwh": round(sum(t["pv_kwh"] for t in whole) / len(whole), 2) if whole else None,
            "marks": marks, "sources": sources,
            "solar_assistant": {"names": sa["names"], "matched_by": sa["how"]} if sa["names"] else None,
            "how": "Energy: PV power summed over time, each reading counting until the next one but not for more than 10 "
                   "minutes. Only days with 20 or more hours logged count as whole days in the average. Solar Assistant "
                   "readings are 5-minute averages of its 10-second readings; its battery charge is the shared bank's. "
                   "Where two sources cover the same inverter on the same day, the one that covers more of the day is used. "
                   "Rain and temperatures are the weather station's. The batteries count as full at %d%%; from then on "
                   "the inverters hold the panels back, so a day's total says how much was used and stored, not how "
                   "sunny it was. How sunny it was comes from satellites instead: NASA POWER's daily sunlight for the "
                   "area (a square some 50 to 100 km across, so a cloud over the farm alone isn't seen), as a share of a "
                   "clear day's. Sunny is %d%% or more, cloudy under %d%%. It comes in a few days late." % (
                       FULL_PCT, round(_weather.SUNNY * 100), round(_weather.CLOUDY * 100)),
            "full_pct": FULL_PCT, "sunny_pct": round(_weather.SUNNY * 100), "cloudy_pct": round(_weather.CLOUDY * 100)}


def _together(per: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """The inverters added up, in 5-minute steps, where every inverter logged that day has a reading."""
    slots: Dict[str, Dict[int, List[float]]] = {}
    for inv, rs in per.items():
        s = slots.setdefault(inv, {})
        for r in rs:
            k = (int(r["t"][:2]) * 60 + int(r["t"][3:5])) // (BUCKET_S // 60)
            a = s.setdefault(k, [0.0, 0.0, 0.0, 0, 0])
            a[0] += r["pv_w"] or 0
            a[1] += r["out_w"] or 0
            a[3] += 1
            if r["batt_pct"] is not None:
                a[2] += r["batt_pct"]
                a[4] += 1
    if not slots:
        return []
    out = []
    for k in sorted(set.intersection(*(set(s) for s in slots.values()))):
        parts = [s[k] for s in slots.values()]
        pct = [a[2] / a[4] for a in parts if a[4]]
        m = k * (BUCKET_S // 60)
        out.append({"t": "%02d:%02d" % (m // 60, m % 60), "pv_w": round(sum(a[0] / a[3] for a in parts)),
                    "out_w": round(sum(a[1] / a[3] for a in parts)), "batt_pct": round(sum(pct) / len(pct), 1) if pct else None})
    return out


def day(con: sqlite3.Connection, d: str) -> Dict[str, Any]:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or ""):
        raise ValueError("give a day as YYYY-MM-DD")
    _table(con)
    pick = {x["inverter"]: x["source"] for x in _days(con, d)}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in con.execute("SELECT inverter, at, pv_w, out_w, batt_pct, batt_v, mode, COALESCE(source, 'csv') FROM solar_readings "
                         "WHERE at >= ? AND at < ? ORDER BY inverter, at", (d, d + "~")):
        if r[7] == pick.get(r[0]):
            out.setdefault(r[0], []).append({"t": r[1][11:16], "pv_w": r[2], "out_w": r[3], "batt_pct": r[4], "batt_v": r[5], "mode": r[6]})
    return {"day": d, "inverters": out, "sources": pick, "together": _together(out)}
