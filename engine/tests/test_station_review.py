"""Station fixes from the review (11 Dec): the reading at midnight closes the day before, so that day is added up again
when it comes, whether the station sends it or the farm copies it over SSH; and a station with a wrong or missing key
is sent to the place in the app where a key is really made."""
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock
from zoneinfo import ZoneInfo

from farmstories import schema, station, sync

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
WHERE = "Weather › Station and forecast › Let the station send its readings"

IST = ZoneInfo("Asia/Kolkata")
MIDNIGHT = int(dt.datetime(2026, 12, 10, tzinfo=IST).timestamp())     # the 10th begins; this reading ends the 9th


def rec(at, rain):
    return {"dateTime": at, "usUnits": 17, "interval": 5, "outTemp": 22.5, "outHumidity": 80, "rain": rain,
            "windSpeed": 1.0, "windGust": 2.5, "barometer": 1012.0}


class StationFarm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        self.con = sqlite3.connect(farm)
        self.addCleanup(self.con.close)
        schema.create_farm_file(self.con, "Test farm", "d", "2026-12-09T00:00:00Z")
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('timezone', 'Asia/Kolkata')")
        self.con.commit()

    def rain_of(self, day):
        row = self.con.execute("SELECT quantity, attrs FROM events WHERE uid=?", ("wx-" + day,)).fetchone()
        self.assertIsNotNone(row, "no weather for " + day)
        self.assertEqual(row[0], json.loads(row[1])["rain_mm"])
        return row[0]


class MidnightReadingTest(StationFarm):
    def test_an_upload_at_midnight_adds_up_the_day_before_again(self):
        station.upload(self.con, {"records": [rec(MIDNIGHT - 300, 1.0)]}, now=MIDNIGHT)        # 23:55 on the 9th
        self.assertEqual(self.rain_of("2026-12-09"), 1.0)
        station.upload(self.con, {"records": [rec(MIDNIGHT, 5.0)]}, now=MIDNIGHT + 300)      # 00:00: the 9th's last five minutes
        self.assertEqual(self.rain_of("2026-12-09"), 6.0)
        self.assertIsNone(self.con.execute("SELECT 1 FROM events WHERE uid='wx-2026-12-10'").fetchone())
        station.upload(self.con, {"records": [rec(MIDNIGHT + 300, 2.0)]}, now=MIDNIGHT + 600)  # 00:05 is the 10th's
        self.assertEqual((self.rain_of("2026-12-09"), self.rain_of("2026-12-10")), (6.0, 2.0))

    def test_a_pull_that_brings_the_midnight_reading_adds_up_the_day_before_again(self):
        pi = os.path.join(self.tmp.name, "weewx.sdb")
        p = sqlite3.connect(pi)
        p.execute("CREATE TABLE archive (dateTime INTEGER PRIMARY KEY, usUnits INTEGER, interval INTEGER, outTemp REAL, "
                  "outHumidity REAL, rain REAL, windSpeed REAL, windGust REAL, barometer REAL)")

        def add(at, rain):
            p.execute("INSERT INTO archive VALUES (?,17,5,22.5,80,?,1.0,2.5,1012.0)", (at, rain))
            p.commit()

        def run_here(argv):
            if argv[0] == "sh":
                return station.DBS[0] + "\n"
            return subprocess.run([pi if a == station.DBS[0] else a for a in argv], capture_output=True, text=True,
                                  check=True).stdout

        add(MIDNIGHT - 300, 1.0)
        station.pull(self.con, run=run_here)
        self.assertEqual(self.rain_of("2026-12-09"), 1.0)
        add(MIDNIGHT, 5.0)
        station.pull(self.con, run=run_here)
        p.close()
        self.assertEqual(self.rain_of("2026-12-09"), 6.0)


class BrokenPullTest(StationFarm):
    """A copy that breaks off half way, or a station that never answers."""

    def test_days_already_copied_are_added_up(self):
        station.save_settings(self.con, {"host": "weather.test", "user": "farm", "db": "/x/weewx.sdb"})
        cols = "\n".join("%d|%s" % (i, c) for i, c in enumerate(station.COLS))
        asked = []

        def run(argv):
            if "PRAGMA" in argv[-1]:
                return cols
            asked.append(argv[-1])
            if len(asked) == 2:
                raise OSError("the Wi-Fi went")
            r = [rec(MIDNIGHT + 300 * i, 1.0) for i in (1, 2, 3)] if len(asked) == 1 else []
            return "\n".join("|".join(str(x.get(c, "")) for c in station.COLS) for x in r)
        with mock.patch.object(station, "BATCH", 3):
            with self.assertRaises(OSError):
                station.pull(self.con, run)
            self.assertEqual(self.rain_of("2026-12-10"), 3.0)
            station.pull(self.con, run)                     # and nothing new comes: the day is still there
        self.assertEqual(self.rain_of("2026-12-10"), 3.0)

    def test_no_answer_in_time_is_a_station_problem(self):
        station.save_settings(self.con, {"host": "weather.test", "user": "farm", "db": "/x/weewx.sdb"})
        with mock.patch.object(station.subprocess, "run", side_effect=subprocess.TimeoutExpired("ssh", 180)):
            with self.assertRaises(OSError):
                station.pull(self.con)
        self.assertIn("too long", station.settings(self.con)["problem"])

    def test_the_watching_goes_on_after_any_error(self):
        station.save_settings(self.con, {"host": "weather.test"})
        path = [r[2] for r in self.con.execute("PRAGMA database_list")][0]
        tries = []

        class Farm:
            class stopping:
                is_set = staticmethod(lambda: False)
                wait = staticmethod(lambda s: len(tries) >= 2)

            def _con(self):
                return sqlite3.connect(path)

            def _watch(self, loop):
                loop()

            def source_sync(self, which):
                tries.append(which)
                raise RuntimeError("something new")
        sync.FarmSync.watch_station(Farm())
        self.assertEqual(tries, ["station", "station"])


class WhereTheKeyIsMadeTest(unittest.TestCase):
    def test_the_path_is_the_apps_own(self):
        with open(os.path.join(ROOT, "app", "src", "Sidebar.tsx"), encoding="utf-8") as f:
            self.assertIn("['weather', 'Weather']", f.read())
        with open(os.path.join(ROOT, "app", "src", "Weather.tsx"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn("'Station and forecast'", page)
        self.assertIn(">Let the station send its readings<", page)

    def test_a_wrong_key_is_told_where_to_make_a_new_one(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        farm = os.path.join(tmp.name, "farm.gpkg")
        con = sqlite3.connect(farm)
        schema.create_farm_file(con, "Test farm", "d", "2026-12-10T00:00:00Z")
        con.commit()
        con.close()
        srv = sync.make_server(farm, "1234-5678-9012", host="127.0.0.1", port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        req = urllib.request.Request("http://127.0.0.1:%d/station/upload/state" % srv.server_address[1],
                                     headers={"Authorization": "Bearer fss_wrong"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        self.assertEqual(e.exception.code, 401)
        said = json.loads(e.exception.read())["error"]
        self.assertIn(WHERE, said)
        self.assertIn("doesn't know this station key", said)       # the uploader's test looks for these words
        self.assertNotIn("Settings", said)

    def test_the_station_script_without_a_key_says_where_to_make_one(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "FARMSTORIES_"))}
        out = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "farmstories_station_upload.py"),
                              "--url", "http://127.0.0.1:9"], env=env, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("Weather › Station and forecast", out.stderr)
        self.assertNotIn("Settings", out.stderr)
        with open(os.path.join(ROOT, "scripts", "farmstories_station_upload.py"), encoding="utf-8") as f:
            self.assertNotIn("Settings › Weather station", f.read())


if __name__ == "__main__":
    unittest.main()
