#!/usr/bin/env python3
"""Publish a WeeWX station's air quality as a small open feed (JSON and CSV) on the station's own web site.

For air-quality networks that read a feed you host, such as OAQ (oaq.notf.in) or anything OpenAQ-like. Runs on the
computer that runs WeeWX, as the WeeWX user, every 5 minutes from cron. Python 3's standard library only. WeeWX's
archive is opened read-only; nothing on the station changes. Each run works the feed out again from the archive, so
after a power cut or an outage the missed rows fill in by themselves.

    python3 air_quality_feed.py --out /var/www/<site>/aq --lat 12.9716 --lon 77.5946 --decimals 2

It writes, in --out:
  latest.json          the newest full period
  last24h.json         the last 24 hours, one row a period
  daily/YYYY-MM-DD.csv one file a UTC day (the last --days days are rewritten each run)
  history.csv.gz       with --history (once): every row since the archive began, and a daily file for each day
  about.json           what the fields are, units, location precision, how it is made

Values are averages over --step minutes (default 5, WeeWX's usual archive interval, so one record a row) of the
archive records that end in that period, labelled by the period's end, in UTC. Readings outside a plausible range are left out (they count in 'dropped'). The location is rounded to
--decimals places (2 is about 1 km) before it is written anywhere; the exact one is never published by this script.
"""
import argparse
import csv
import datetime as dt
import gzip
import io
import json
import os
import sqlite3
import sys
import time

DBS = ["/home/weewx/weewx-data/archive/weewx.sdb", "/var/lib/weewx/weewx.sdb", "/home/weewx/archive/weewx.sdb"]
VERSION = "air_quality_feed/1.0"
STEP = 300  # set by --step

# field in the feed: (WeeWX column, unit, plausible low, plausible high)
AIR = {
    "pm1_0": ("pm1_0", "ug/m3", 0, 1000),
    "pm2_5": ("pm2_5", "ug/m3", 0, 1000),
    "pm10": ("pm10_0", "ug/m3", 0, 2000),
    "co2": ("co2", "ppm", 300, 10000),
}
WEATHER = {
    "temperature": ("outTemp", "C", -40, 60),
    "humidity": ("outHumidity", "%", 0, 100),
    "pressure": ("barometer", "hPa", 850, 1100),
    "wind_speed": ("windSpeed", "m/s", 0, 75),
    "wind_dir": ("windDir", "deg", 0, 360),
}
FIELDS = {**AIR, **WEATHER}


def metric(field, v, us_units):
    """WeeWX stores in the station's unit system: 1 US, 16 METRIC (km/h), 17 METRICWX (m/s)."""
    if v is None:
        return None
    if field == "temperature" and us_units == 1:
        return (v - 32) * 5 / 9
    if field == "pressure" and us_units == 1:
        return v * 33.8639
    if field == "wind_speed":
        return v * 0.44704 if us_units == 1 else v / 3.6 if us_units == 16 else v
    return v


def find_db():
    for p in DBS:
        if os.path.exists(p):
            return p
    sys.exit("no WeeWX database found (looked in %s); give --db" % ", ".join(DBS))


def read(db, since):
    con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    have = {r[1] for r in con.execute("PRAGMA table_info(archive)")}
    if not any(c in have for c, *_ in AIR.values()):
        sys.exit("the archive has no air-quality columns (%s)" % ", ".join(c for c, *_ in AIR.values()))
    cols = ["dateTime", "usUnits"] + [c if c in have else "NULL" for c, *_ in FIELDS.values()]
    q = "SELECT %s FROM archive WHERE dateTime > ? ORDER BY dateTime" % ", ".join(cols)
    rows = con.execute(q, (since,)).fetchall()
    con.close()
    return rows


def periods(rows):
    """{period end (epoch): {field: average, 'n': records, 'dropped': out-of-range readings}}"""
    acc = {}
    for r in rows:
        at, us = int(r[0]), r[1]
        end = -(-at // STEP) * STEP  # a record ends its interval; 10:15:00 belongs to the period ending 10:15
        q = acc.setdefault(end, {"n": 0, "dropped": 0, "sums": {}, "counts": {}})
        q["n"] += 1
        for (field, (_, _, lo, hi)), v in zip(FIELDS.items(), r[2:]):
            v = metric(field, v, us)
            if v is None:
                continue
            if not lo <= v <= hi:
                q["dropped"] += 1
                continue
            q["sums"][field] = q["sums"].get(field, 0.0) + v
            q["counts"][field] = q["counts"].get(field, 0) + 1
    out = {}
    for end, q in acc.items():
        vals = {f: round(q["sums"][f] / q["counts"][f], 1) for f in q["sums"]}
        if not any(f in vals for f in AIR):
            continue
        out[end] = dict(vals, n=q["n"], dropped=q["dropped"])
    return out


def iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row(end, q, lat, lon):
    r = {"time_utc": iso(end), "period_minutes": STEP // 60, "latitude": lat, "longitude": lon}
    for f in FIELDS:
        r[f] = q.get(f)
    r["records"] = q["n"]
    r["dropped"] = q["dropped"]
    return r


def write(path, text):
    """Write beside, then rename: a reader never sees half a file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", help="WeeWX's SQLite archive (found by itself in the usual places)")
    ap.add_argument("--out", required=True, help="folder the web site serves, e.g. /var/www/<site>/aq")
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--decimals", type=int, default=2, help="location precision: 2 = about 1 km, 3 = about 100 m")
    ap.add_argument("--days", type=int, default=2, help="daily CSV files rewritten each run (use more once, to backfill)")
    ap.add_argument("--name", default="Farm weather station", help="name shown in about.json")
    ap.add_argument("--placement", default="outdoor", help="outdoor or indoor")
    ap.add_argument("--sensor", default="low-cost optical PM sensor and NDIR CO2 sensor",
                    help="sensor description for about.json")
    ap.add_argument("--step", type=int, default=5, help="minutes a row: 5, 15 or 60")
    ap.add_argument("--history", action="store_true", help="once: write every row since the archive began")
    ap.add_argument("--pm-note", default="as the station reports them; see sensor", help="note on the PM values")
    ap.add_argument("--now", type=int, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    global STEP
    STEP = a.step * 60

    db = a.db or find_db()
    lat, lon = round(a.lat, a.decimals), round(a.lon, a.decimals)
    now = a.now or int(time.time())
    last_full = now // STEP * STEP  # the period still running is left out
    day0 = dt.datetime.fromtimestamp(now, dt.timezone.utc).date() - dt.timedelta(days=max(a.days, 1) - 1)
    since = min(int(dt.datetime(day0.year, day0.month, day0.day, tzinfo=dt.timezone.utc).timestamp()),
                last_full - 86400) - STEP
    qs = {k: v for k, v in periods(read(db, 0 if a.history else since)).items() if k <= last_full}
    ends = sorted(qs)
    days = max(a.days, 1)
    if a.history and ends:
        day0 = dt.datetime.fromtimestamp(ends[0] - 1, dt.timezone.utc).date()
        days = (dt.datetime.fromtimestamp(now, dt.timezone.utc).date() - day0).days + 1

    os.makedirs(os.path.join(a.out, "daily"), exist_ok=True)
    day_rows = [row(e, qs[e], lat, lon) for e in ends if e > last_full - 86400]
    write(os.path.join(a.out, "last24h.json"), json.dumps({"generated_utc": iso(now), "rows": day_rows}, indent=1))
    latest = row(ends[-1], qs[ends[-1]], lat, lon) if ends else None
    write(os.path.join(a.out, "latest.json"), json.dumps({"generated_utc": iso(now), "latest": latest}, indent=1))

    header = list(row(0, {"n": 0, "dropped": 0}, 0, 0))
    for i in range(days):
        d = day0 + dt.timedelta(days=i)
        lo = int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())
        rows = [row(e, qs[e], lat, lon) for e in ends if lo < e <= lo + 86400]
        if not rows:
            continue
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=header, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
        write(os.path.join(a.out, "daily", d.isoformat() + ".csv"), buf.getvalue())
    if a.history:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=header, lineterminator="\n")
        w.writeheader()
        w.writerows(row(e, qs[e], lat, lon) for e in ends)
        tmp = os.path.join(a.out, "history.csv.gz.tmp")
        with gzip.open(tmp, "wt", encoding="utf-8", newline="") as f:
            f.write(buf.getvalue())
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(a.out, "history.csv.gz"))

    about = {
        "name": a.name,
        "made_by": VERSION,
        "placement": a.placement,
        "sensor": a.sensor,
        "quality": "raw: not collocated with a reference monitor; out-of-range readings are left out",
        "location": {"latitude": lat, "longitude": lon,
                     "precision": "rounded to %d decimal places (about %s)" % (
                         a.decimals, {1: "11 km", 2: "1.1 km", 3: "110 m", 4: "11 m"}.get(a.decimals, "?"))},
        "time": "UTC, ISO 8601; each row is the average of the %d minutes ending at time_utc" % (STEP // 60),
        "refresh": "every %d minutes" % (STEP // 60),
        "fields": {f: u for f, (_, u, _, _) in FIELDS.items()},
        "notes": {"pressure": "sea-level (WeeWX barometer)", "pm": a.pm_note},
        "files": {"latest.json": "newest full period", "last24h.json": "last 24 hours",
                  "daily/YYYY-MM-DD.csv": "one file a UTC day"},
    }
    h = os.path.join(a.out, "history.csv.gz")
    if os.path.exists(h):
        about["files"]["history.csv.gz"] = "every row from the start to %s (written once; daily files carry on)" % iso(
            int(os.path.getmtime(h)))
    write(os.path.join(a.out, "about.json"), json.dumps(about, indent=1))
    print("%s: %d rows, latest %s" % (a.out, len(ends), latest["time_utc"] if latest else "none"))


if __name__ == "__main__":
    main()
