#!/usr/bin/env python3
"""Send a WeeWX weather station's readings to your Farm Stories farm.

Runs on the computer that runs WeeWX (a Raspberry Pi), every 5 minutes, from cron or a systemd timer. Python 3's
standard library only. It asks the farm for the newest reading it already has, then reads newer records from WeeWX's
archive (opened read-only) and sends them in batches. The first run sends the whole history; after a power cut or a
network outage it catches up by itself. Nothing on the station is changed.

    FARMSTORIES_STATION_KEY=fss_... python3 farmstories_station_upload.py \\
        --url http://<your farm server>:8787 --db /home/weewx/weewx-data/archive/weewx.sdb

The key comes from Farm Stories: Weather › Station and forecast › Let the station send its readings. It can send weather
readings and nothing else. Keep it in a file only the WeeWX user can read, not on the command line. The farm's address
is the one your phones use; for a farm on a server, the station needs to reach that server (for example on the same
Tailscale network). Full steps: docs/SELF-HOSTING.md › The weather station.
"""
import argparse
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request

FIELDS = ("dateTime", "usUnits", "interval", "outTemp", "outHumidity", "rain", "windSpeed", "windGust", "barometer",
          "radiation", "UV", "dewpoint")
BATCH = 2000
VERSION = "farmstories_station_upload/1.0"


def call(url, key, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                 method="GET" if body is None else "POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                                          "User-Agent": VERSION})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def why(e):
    try:
        return json.loads(e.read()).get("error") or e.reason
    except Exception:  # noqa: BLE001
        return e.reason


def main(argv=None):
    ap = argparse.ArgumentParser(description="Send a WeeWX station's readings to a Farm Stories farm.")
    ap.add_argument("--url", required=True, help="the farm's address, e.g. http://farm-server:8787")
    ap.add_argument("--db", default="/home/weewx/weewx-data/archive/weewx.sdb", help="WeeWX's SQLite archive")
    ap.add_argument("--max-batches", type=int, default=200, help="stop after this many batches; the rest goes next run")
    a = ap.parse_args(argv)
    key = (os.environ.get("FARMSTORIES_STATION_KEY") or "").strip()
    if not key:
        sys.exit("Set FARMSTORIES_STATION_KEY. Make the key in Farm Stories: Weather › Station and forecast.")
    base = a.url.rstrip("/") + "/station/upload"
    try:
        have = call(base + "/state", key).get("last_ts") or 0
    except urllib.error.HTTPError as e:
        sys.exit("The farm said no: %s" % why(e))
    except (urllib.error.URLError, OSError) as e:
        sys.exit("Can't reach the farm (%s); will try again next run." % getattr(e, "reason", e))
    con = sqlite3.connect("file:%s?mode=ro" % a.db, uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    cols = {r[1] for r in con.execute("PRAGMA table_info(archive)")}
    use = [f for f in FIELDS if f in cols]
    sent = 0
    for _ in range(a.max_batches):
        rows = con.execute("SELECT %s FROM archive WHERE dateTime > ? ORDER BY dateTime LIMIT ?" % ", ".join(use),
                           (have, BATCH)).fetchall()
        if not rows:
            break
        recs = [{k: r[k] for k in use if r[k] is not None} for r in rows]
        try:
            out = call(base, key, {"software": VERSION, "records": recs})
        except urllib.error.HTTPError as e:
            sys.exit("The farm refused the readings: %s" % why(e))
        except (urllib.error.URLError, OSError) as e:
            sys.exit("Lost the farm (%s) after %d readings; the rest go next run." % (getattr(e, "reason", e), sent))
        sent += out.get("accepted", 0)
        have = rows[-1]["dateTime"]
    print("sent %d readings; newest %s" % (sent, have))


if __name__ == "__main__":
    main()
