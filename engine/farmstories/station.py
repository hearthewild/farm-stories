"""The farm's own weather station (WeeWX on a Raspberry Pi), kept in the farm file.

How: over SSH with a key (never a password), the Pi's WeeWX archive is read by the Pi's own Python with the database opened
read-only - nothing on the Pi changes or is installed. Every archive record since the last one we have is copied into `station_archive` (metric units), and
each day is added up into a 'weather' event ('wx-<day>', origin 'station', how 'measured') that the weather card uses
ahead of any other source. The server pulls again every few minutes, so the farm file keeps its own full history
even if the Pi is later wiped.

Settings live in farm_meta 'station': {"host": "weatherpi.local", "user": "weewx", "key": "~/.ssh/<key>",
"db": "<path on the Pi>", "site": "https://weather.example.org"} - every part optional.

Or the station sends its readings itself (upload()): scripts/farmstories_station_upload.py runs on the Pi every 5
minutes, asks for the newest record the farm has (GET /station/upload/state) and posts newer ones (POST
/station/upload), with a key that can send weather readings and nothing else (Authorization: Bearer fss_...; only its
SHA-256 is kept, in farm_meta 'station_upload_key'). This is the way for a farm that lives on a server, which can't
reach the Pi over SSH; the same records land in the same table, so the two ways never count a reading twice.

Live weather (live()): from the station's own web site when it publishes WeeWX's Belchertown data file
(<site>/json/weewx_data.json, rewritten after every WeeWX cycle); otherwise the newest record copied over SSH. The site
is also shown as it is, inside the app's Weather page.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
import time
import json
import os
import re
import shlex
import sqlite3
import subprocess
from typing import Any, Callable, Dict, Iterable, List, Optional

DBS = ["/home/weewx/weewx-data/archive/weewx.sdb", "/var/lib/weewx/weewx.sdb", "/home/weewx/archive/weewx.sdb"]
COLS = ["dateTime", "usUnits", "interval", "outTemp", "outHumidity", "rain", "windSpeed", "windGust", "barometer",
        "radiation", "UV", "dewpoint"]
from . import counts as _c
BATCH = 50000
POLL_S = 300

TABLE = """CREATE TABLE IF NOT EXISTS station_archive (
  at INTEGER PRIMARY KEY, interval_min INTEGER, t_c REAL, rh REAL, rain_mm REAL, wind_ms REAL, gust_ms REAL,
  pressure_hpa REAL, solar_wm2 REAL, uv REAL, dew_c REAL)"""

Run = Callable[[List[str]], str]


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _has_table(con: sqlite3.Connection) -> bool:
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='station_archive'").fetchone())


def _table(con: sqlite3.Connection) -> None:
    """Make the archive table if it is missing. Looked up first: CREATE TABLE IF NOT EXISTS takes the write lock even
    when the table is there, so a page's read would wait behind any long save."""
    if not _has_table(con):
        con.execute(TABLE)


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    s = json.loads(_meta(con, "station") or "{}")
    n, lo, hi = con.execute("SELECT count(*), min(at), max(at) FROM station_archive").fetchone() if _has_table(con) else (0, None, None)
    s.update(records=n, first=_day(lo, _c.farm_tz(con)) if lo else None, last=dt.datetime.fromtimestamp(hi, _c.farm_tz(con)).isoformat() if hi else None,
             synced=_meta(con, "station_synced"), problem=_meta(con, "station_problem"),
             uploads=bool(_meta(con, "station_upload_key")), upload_key_made=_meta(con, "station_upload_made"),
             uploader=_meta(con, "station_uploader") or None)
    return s


def save_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    host = str(body.get("host") or "").strip()
    user = str(body.get("user") or "").strip()
    db = str(body.get("db") or "").strip()
    site = str(body.get("site") or "").strip().rstrip("/")
    if site and not re.match(r"^https?://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?$", site):
        raise ValueError("the station's web site should look like https://example.org")
    key = str(body.get("key") or "").strip()
    if key and not re.match(r"^~/\.ssh/[A-Za-z0-9._-]{1,80}$", key):
        raise ValueError("the key should be a file in ~/.ssh, like ~/.ssh/station")
    if host and not re.match(r"^[A-Za-z0-9.-]{1,120}$", host):
        raise ValueError("that isn't a computer name")
    if user and not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", user):
        raise ValueError("that isn't a user name")
    if db and not re.match(r"^/[A-Za-z0-9._/-]{1,200}$", db):
        raise ValueError("the database path should look like /home/weewx/weewx-data/archive/weewx.sdb")
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('station', ?)",
                (json.dumps({"host": host, "user": user or None, "db": db or None, "key": key or None, "site": site or None}),))
    con.commit()
    return settings(con)


def ssh_run(host: str, user: Optional[str], key: Optional[str] = None) -> Run:
    target = "%s@%s" % (user, host) if user else host
    opts = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
    if key:
        opts += ["-o", "IdentitiesOnly=yes", "-i", os.path.expanduser(key)]

    def run(argv: List[str]) -> str:
        cmd = ["ssh"] + opts + [target, " ".join(shlex.quote(a) for a in argv)]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired as ex:      # not an OSError: it would stop the watching for good
            raise OSError("the station took too long to answer") from ex
        if p.returncode != 0:
            err = (p.stderr or "").strip().splitlines()[-1:] or ["ssh failed"]
            if "Permission denied" in err[0]:
                raise OSError("the station did not accept this computer's SSH key: add its public key to the station's ~/.ssh/authorized_keys")
            raise OSError(err[0])
        return p.stdout

    return run


# ------------------------------------------------------------------ units
def _metric(r: Dict[str, Optional[float]]) -> Dict[str, Optional[float]]:
    u = r["usUnits"]
    f = lambda v, k: None if v is None else round(v * k, 3)  # noqa: E731
    t = r["outTemp"]
    dew = r["dewpoint"]
    if u == 1:   # US: F, inch, mph, inHg
        conv = dict(t=None if t is None else round((t - 32) / 1.8, 2), dew=None if dew is None else round((dew - 32) / 1.8, 2),
                    rain=f(r["rain"], 25.4), wind=f(r["windSpeed"], 0.44704), gust=f(r["windGust"], 0.44704),
                    p=f(r["barometer"], 33.8639))
    elif u == 16:  # METRIC: C, cm, km/h, mbar
        conv = dict(t=t, dew=dew, rain=f(r["rain"], 10), wind=f(r["windSpeed"], 1 / 3.6), gust=f(r["windGust"], 1 / 3.6),
                    p=r["barometer"])
    else:          # METRICWX (17): C, mm, m/s, mbar
        conv = dict(t=t, dew=dew, rain=r["rain"], wind=r["windSpeed"], gust=r["windGust"], p=r["barometer"])
    return {"t_c": conv["t"], "rh": r["outHumidity"], "rain_mm": conv["rain"], "wind_ms": conv["wind"],
            "gust_ms": conv["gust"], "pressure_hpa": conv["p"], "solar_wm2": r["radiation"], "uv": r["UV"], "dew_c": conv["dew"]}


def _num(s: str) -> Optional[float]:
    return None if s == "" else float(s)


def _day(ts: int, tz: dt.tzinfo) -> str:
    return dt.datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d")


# ------------------------------------------------------------------ pulling
# Read with the Pi's own Python (WeeWX runs on it), opening the database read-only. Nothing is installed on the Pi.
READER = ("import sqlite3,sys\n"
          "c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True)\n"
          "for r in c.execute(sys.argv[2]):print('|'.join('' if v is None else str(v) for v in r))")


def query(run: Run, db: str, sql: str) -> List[List[str]]:
    return [line.split("|") for line in run(["python3", "-c", READER, db, sql]).splitlines() if line]


def _columns(run: Run, db: str) -> List[str]:
    return [r[1] for r in query(run, db, "PRAGMA table_info(archive)")]


def find_db(run: Run) -> str:
    out = run(["sh", "-c", "ls " + " ".join(DBS) + " 2>/dev/null; true"])
    for line in out.splitlines():
        if line.strip() in DBS:
            return line.strip()
    raise OSError("no WeeWX database found on the station (looked in %s)" % ", ".join(DBS))


def pull(con: sqlite3.Connection, run: Optional[Run] = None, now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """Copy new archive records from the station, then add up the days they touch."""
    _table(con)
    s = json.loads(_meta(con, "station") or "{}")
    if run is None:
        if not s.get("host"):
            raise ValueError("no weather station set up")
        run = ssh_run(s["host"], s.get("user"), s.get("key"))
    try:
        db = s.get("db") or find_db(run)
        have = set(_columns(run, db))
        cols = [c if c in have else "NULL" for c in COLS]
        last = con.execute("SELECT max(at) FROM station_archive").fetchone()[0] or 0
        added, days, tz = 0, set(), _c.farm_tz(con)
        while True:
            touched = set()
            q = "SELECT %s FROM archive WHERE dateTime > %d ORDER BY dateTime LIMIT %d" % (
                ",".join("`%s`" % c if c != "NULL" else c for c in cols), int(last), BATCH)
            rows = query(run, db, q)
            for parts in rows:
                r = dict(zip(COLS, (_num(x) for x in parts)))
                m = _metric(r)
                at = int(r["dateTime"])
                con.execute("INSERT OR IGNORE INTO station_archive VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (at, int(r["interval"] or 5), m["t_c"], m["rh"], m["rain_mm"], m["wind_ms"], m["gust_ms"],
                             m["pressure_hpa"], m["solar_wm2"], m["uv"], m["dew_c"]))
                touched.add(_day(at - 1, tz))     # a reading ends its interval: the one at 00:00 closes the day before
                last = at
            added += len(rows)
            roll_days(con, sorted(touched))    # with the readings: if the next batch fails, these days are still added up
            days |= touched
            con.commit()
            if len(rows) < BATCH:
                break
    except OSError as ex:
        _set(con, "station_problem", str(ex))
        con.commit()
        raise
    _set(con, "station_synced", (now or dt.datetime.now(dt.timezone.utc)).isoformat(timespec="seconds"))
    _set(con, "station_problem", "")
    con.commit()
    return {"added": added, "days": len(days), **settings(con)}


def _set(con: sqlite3.Connection, k: str, v: str) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (k, v))


def roll_days(con: sqlite3.Connection, days: Iterable[str]) -> None:
    """One 'weather' event per day: min/max temperature, rain, humidity, wind and how many hours were logged."""
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tz, off = _c.farm_tz(con), _c.offset_text(con)
    for day in days:
        d0 = int(dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=tz).timestamp())
        r = con.execute(
            "SELECT min(t_c), max(t_c), sum(rain_mm), avg(rh), avg(wind_ms), max(gust_ms), sum(interval_min), "
            "avg(t_c), max(solar_wm2), max(uv) FROM station_archive WHERE at > ? AND at <= ?", (d0, d0 + 86400)).fetchone()
        if r[6] is None:
            continue
        attrs = {"how": "measured", "source": "station", "t_min": r[0], "t_max": r[1],
                 "rain_mm": None if r[2] is None else round(r[2], 1), "humidity": None if r[3] is None else round(r[3]),
                 "wind_ms": None if r[4] is None else round(r[4], 1), "gust_ms": r[5],
                 "t_mean": None if r[7] is None else round(r[7], 1), "solar_max": r[8], "uv_max": r[9],
                 "hours_logged": round(r[6] / 60, 1)}
        uid = "wx-" + day
        if con.execute("SELECT 1 FROM events WHERE uid=?", (uid,)).fetchone():
            con.execute("UPDATE events SET attrs=?, quantity=?, updated_at=? WHERE uid=?",
                        (json.dumps(attrs), attrs["rain_mm"], now, uid))
        else:
            con.execute("INSERT INTO events (uid, at, kind, subject_type, quantity, unit, origin, attrs, created_at, "
                        "updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (uid, day + "T00:00:00" + off, "weather", "farm", attrs["rain_mm"], "mm", "station",
                         json.dumps(attrs), now, now, "station"))
    con.commit()


# ------------------------------------------------------------------ the station sends its own readings
KEY_PREFIX = "fss_"
UPLOAD_MAX = 5000            # records in one upload
UPLOAD_FIELDS = ("dateTime", "usUnits", "interval", "outTemp", "outHumidity", "rain", "windSpeed", "windGust",
                 "barometer", "radiation", "UV", "dewpoint")


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def make_upload_key(con: sqlite3.Connection) -> Dict[str, Any]:
    """A new key for the station's uploader, shown once. It replaces any earlier key; readings are kept."""
    key = KEY_PREFIX + secrets.token_urlsafe(24)
    _set(con, "station_upload_key", _hash(key))
    _set(con, "station_upload_made", dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    con.commit()
    return {"key": key}


def upload_key_ok(con: sqlite3.Connection, given: str) -> bool:
    want = _meta(con, "station_upload_key") or ""
    return bool(want) and given.startswith(KEY_PREFIX) and hmac.compare_digest(_hash(given), want)


def upload_state(con: sqlite3.Connection) -> Dict[str, Any]:
    """The newest reading the farm has, so the uploader sends only what comes after it."""
    last = con.execute("SELECT max(at) FROM station_archive").fetchone()[0] if _has_table(con) else None
    return {"last_ts": last or 0}


def _val(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if not isinstance(v, (int, float)):
        raise ValueError("a reading should be a number")
    v = float(v)
    return v if v == v and abs(v) < 1e11 else None   # NaN and absurd numbers are no reading


def upload(con: sqlite3.Connection, body: Dict[str, Any], now: Optional[float] = None) -> Dict[str, Any]:
    """Keep WeeWX archive records the station sent: {"software": "...", "records": [{dateTime, usUnits, ...}]}."""
    recs = body.get("records")
    if not isinstance(recs, list):
        raise ValueError("records should be a list")
    if len(recs) > UPLOAD_MAX:
        raise ValueError("at most %d records at a time" % UPLOAD_MAX)
    _table(con)
    newest = (now or time.time()) + 86400
    tz, days, accepted = _c.farm_tz(con), set(), 0
    for rec in recs:
        if not isinstance(rec, dict):
            raise ValueError("each record should be an object")
        r = {k: _val(rec.get(k)) for k in UPLOAD_FIELDS}
        at = r["dateTime"]
        if at is None or not 946684800 <= at <= newest:      # from 2000 to tomorrow
            raise ValueError("a record has no time, or a time that can't be right")
        if r["usUnits"] not in (1.0, 16.0, 17.0):
            raise ValueError("WeeWX units should be 1 (US), 16 (METRIC) or 17 (METRICWX)")
        m = _metric(r)
        cur = con.execute("INSERT OR IGNORE INTO station_archive VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (int(at), int(r["interval"] or 5), m["t_c"], m["rh"], m["rain_mm"], m["wind_ms"], m["gust_ms"],
                           m["pressure_hpa"], m["solar_wm2"], m["uv"], m["dew_c"]))
        if cur.rowcount:
            accepted += 1
            days.add(_day(int(at) - 1, tz))    # the 00:00 reading closes the day before (see roll_days)
    con.commit()
    roll_days(con, sorted(days))
    _set(con, "station_synced", dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    _set(con, "station_problem", "")
    _set(con, "station_uploader", str(body.get("software") or "")[:60])
    con.commit()
    return {"accepted": accepted, "days": len(days)}


# ------------------------------------------------------------------ live
_LIVE: Dict[str, Any] = {}
LIVE_S = 60


def _n(v: Any) -> Optional[float]:
    m = re.search(r"-?\d+(?:\.\d+)?", str(v or ""))
    return float(m.group()) if m else None


def _temp(v: Any) -> Optional[float]:
    x = _n(v)
    if x is None:
        return None
    return round((x - 32) / 1.8, 1) if "F" in str(v).replace("&#176;", "°") else x


def _rain(v: Any) -> Optional[float]:
    x, t = _n(v), str(v or "")
    if x is None:
        return None
    return round(x * 25.4, 1) if re.search(r"\bin\b", t) else round(x * 10, 1) if "cm" in t else round(x, 1)


def _wind(v: Any) -> Optional[float]:
    x, t = _n(v), str(v or "")
    if x is None:
        return None
    if "km/h" in t or "kph" in t:
        return round(x / 3.6, 1)
    if "mph" in t:
        return round(x * 0.44704, 1)
    if "knot" in t:
        return round(x * 0.5144, 1)
    return x


def _press(v: Any) -> Optional[float]:
    x, t = _n(v), str(v or "")
    if x is None:
        return None
    return round(x * 33.8639, 1) if "inHg" in t else x


def belchertown(d: Dict[str, Any]) -> Dict[str, Any]:
    c, day, al = d.get("current") or {}, d.get("day") or {}, d.get("almanac") or {}
    rain_day = (day.get("rain") or {}).get("sum") if isinstance(day.get("rain"), dict) else None
    return {"at": int(_n(c.get("datetime_raw") or c.get("epoch")) or 0) or None,
            "temp_c": _temp(c.get("outTemp")), "feels_c": _temp(c.get("appTemp")), "dew_c": _temp(c.get("dewpoint")),
            "rh": _n(c.get("outHumidity")), "wind_ms": _wind(c.get("windspeed")), "gust_ms": _wind(c.get("windGust")),
            "wind_from": c.get("windcompass"), "pressure_hpa": _press(c.get("barometer")),
            "trend_hpa": _press(c.get("barometer_trend")), "rain_rate_mmh": _rain(c.get("rainRate")),
            "rain_today_mm": _rain(rain_day),
            "today": {"t_min": _temp((day.get("outTemp") or {}).get("min")), "t_max": _temp((day.get("outTemp") or {}).get("max")),
                      "gust_max_ms": _wind((day.get("wind") or {}).get("max"))},
            "sunrise": al.get("sunrise"), "sunset": al.get("sunset"), "name": d.get("site")}


def from_archive(con: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    if not _has_table(con):     # a read never makes the table (that would wait behind a long save)
        return None
    r = con.execute("SELECT at, t_c, rh, wind_ms, gust_ms, pressure_hpa, rain_mm, dew_c FROM station_archive "
                    "ORDER BY at DESC LIMIT 1").fetchone()
    if not r:
        return None
    d0 = int(dt.datetime.fromtimestamp(r[0], _c.farm_tz(con)).replace(hour=0, minute=0, second=0).timestamp())
    lo, hi, rain, gust = con.execute("SELECT min(t_c), max(t_c), sum(rain_mm), max(gust_ms) FROM station_archive "
                                     "WHERE at > ?", (d0,)).fetchone()
    hour = con.execute("SELECT sum(rain_mm) FROM station_archive WHERE at > ?", (r[0] - 3600,)).fetchone()[0]
    p3 = con.execute("SELECT pressure_hpa FROM station_archive WHERE at <= ? ORDER BY at DESC LIMIT 1", (r[0] - 10800,)).fetchone()
    return {"at": r[0], "temp_c": r[1], "rh": r[2], "wind_ms": r[3], "gust_ms": r[4], "pressure_hpa": r[5], "dew_c": r[7],
            "trend_hpa": round(r[5] - p3[0], 1) if r[5] is not None and p3 and p3[0] is not None else None,
            "rain_today_mm": None if rain is None else round(rain, 1), "rain_rate_mmh": None if hour is None else round(hour, 1),
            "today": {"t_min": lo, "t_max": hi, "gust_max_ms": gust}}


def live(con: sqlite3.Connection, fetch: Optional[Callable[[str], Dict[str, Any]]] = None,
         now: Optional[float] = None) -> Dict[str, Any]:
    """The weather right now: the station's site if it publishes WeeWX data, else the newest record from the station."""
    import time
    now = now or time.time()
    s = json.loads(_meta(con, "station") or "{}")
    site = s.get("site")
    out: Dict[str, Any] = {"site": site, "source": None, "now": None, "problem": None}
    if site:
        hit = _LIVE.get(site)
        if hit and now - hit[0] < LIVE_S:
            out.update(hit[1])
            return out
        if fetch is None:
            from .weather import http_json as fetch  # noqa: F811 - the app's plain User-Agent
        try:
            got = {"source": "site", "now": belchertown(fetch(site + "/json/weewx_data.json"))}
            _LIVE[site] = (now, got)
            out.update(got)
            return out
        except Exception as ex:  # a site without the Belchertown data file, or offline: fall back below
            out["problem"] = "the site gave no live data (%s)" % type(ex).__name__
    a = from_archive(con)
    if a:
        out.update(source="station", now=a)
    return out
