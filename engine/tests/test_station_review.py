"""Station fixes from the review (11 Dec): the reading at midnight closes the day before, so that day is added up again
when it comes, whether the station sends it or the farm copies it over SSH."""
import datetime as dt
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from zoneinfo import ZoneInfo

from farmstories import schema, station

IST = ZoneInfo("Asia/Kolkata")
MIDNIGHT = int(dt.datetime(2026, 12, 10, tzinfo=IST).timestamp())     # the 10th begins; this reading ends the 9th


def rec(at, rain):
    return {"dateTime": at, "usUnits": 17, "interval": 5, "outTemp": 22.5, "outHumidity": 80, "rain": rain,
            "windSpeed": 1.0, "windGust": 2.5, "barometer": 1012.0}


class MidnightReadingTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
