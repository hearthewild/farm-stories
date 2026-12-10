"""Bird sounds from BirdNET-Go (web API) and BirdNET-Pi (database over SSH): one source per day, noises and
threatened names left out."""
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from farmstories import birds as B
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source

TODAY = dt.date(2026, 12, 9)


def go_day(day):
    if day == "2026-12-09":
        return [{"scientific_name": "Pycnonotus jocosus", "common_name": "Red-whiskered Bulbul", "hourly_counts": [0] * 6 + [5, 3] + [0] * 16, "max_confidence": 0.93},
                {"scientific_name": "Human vocal", "common_name": "Human vocal", "hourly_counts": [0] * 10 + [9] + [0] * 13, "max_confidence": 0.9},
                {"scientific_name": "Rarus threatus", "common_name": "Rare Bird", "hourly_counts": [1] + [0] * 23, "max_confidence": 0.8}]
    if day == "2026-12-08":
        return [{"scientific_name": "Spilopelia chinensis", "common_name": "Spotted Dove", "hourly_counts": [0] * 7 + [4] + [0] * 16, "max_confidence": 0.7}]
    return []


class BirdsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        self.con.execute("INSERT INTO species_traits VALUES ('Rarus threatus', 'Rare Bird', ?, 'x')", (json.dumps({"status": "EN"}),))
        self.asked = []

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def fetch(self, url):
        self.asked.append(url)
        return go_day(url.split("date=")[1][:10])

    def test_birdnet_go_days(self):
        B.save_settings(self.con, {"go": "https://farm.example/birdnet"})
        rep = B.go_sync(self.con, fetch=self.fetch, today=TODAY)
        self.assertEqual(rep["days"], 2)
        rows = self.con.execute("SELECT day, scientific, calls, source FROM sound_hours ORDER BY day, calls").fetchall()
        self.assertIn(("2026-12-09", "Pycnonotus jocosus", 8, "birdnet-go"), rows)
        self.assertFalse(any(r[1] and r[1].startswith("Human") for r in rows))          # people left out
        self.assertIn(None, [r[1] for r in rows if r[0] == "2026-12-09"])               # threatened: counted, unnamed
        self.assertNotIn("Rare Bird", json.dumps(rows))
        heard = [r[0] for r in self.con.execute("SELECT uid FROM events WHERE uid LIKE 'bng-%' AND deleted_at IS NULL")]
        self.assertEqual(sorted(heard), ["bng-2026-12-08-Spilopeliachinensis", "bng-2026-12-09-Pycnonotusjocosus"])
        n = len(self.asked)
        B.go_sync(self.con, fetch=self.fetch, today=TODAY)                              # again: just the last days
        self.assertLessEqual(len(self.asked) - n, 3)

    def test_recorder_wins_over_hear_the_wild(self):
        self.con.execute("INSERT INTO sound_hours VALUES ('2026-12-09','Pycnonotus jocosus','Pycnonotus jocosus','Bulbul','Aves',?,4,0.5,'hearthewild')",
                         (json.dumps([0] * 24),))
        self.con.execute("INSERT INTO events (uid, at, kind, subject_type, origin, attrs, created_at, updated_at, device_uid) "
                         "VALUES ('htw-2026-12-09-x', '2026-12-09', 'observation', 'farm', 'birds', '{}', 'x', 'x', 'x')")
        B.save_settings(self.con, {"go": "https://farm.example/birdnet"})
        B.go_sync(self.con, fetch=self.fetch, today=TODAY)
        self.assertEqual({r[0] for r in self.con.execute("SELECT source FROM sound_hours WHERE day='2026-12-09'")}, {"birdnet-go"})
        self.assertIsNotNone(self.con.execute("SELECT deleted_at FROM events WHERE uid='htw-2026-12-09-x'").fetchone()[0])

    def test_birdnet_pi_database(self):
        db = os.path.join(self.tmp.name, "birds.db")
        p = sqlite3.connect(db)
        p.execute("CREATE TABLE detections (Date DATE, Time TIME, Sci_Name VARCHAR, Com_Name VARCHAR, Confidence FLOAT)")
        p.executemany("INSERT INTO detections VALUES (?,?,?,?,?)", [
            ("2026-12-08", "06:10:00", "Copsychus saularis", "Oriental Magpie-Robin", 0.8),
            ("2026-12-08", "06:40:00", "Copsychus saularis", "Oriental Magpie-Robin", 0.9),
            ("2026-12-08", "18:05:00", "Dog", "Dog", 0.9)])
        p.commit()
        p.close()

        def run(argv):
            if argv[0] == "sh":
                return "/home/pi/BirdNET-Pi/scripts/birds.db\n"
            argv = [sys.executable if a == "python3" else db if a.endswith("birds.db") else a for a in argv]
            return subprocess.run(argv, capture_output=True, text=True, check=True).stdout
        rep = B.pi_sync(self.con, run=run)
        self.assertEqual(rep, {"days": 1, "kinds": 1})
        hours, calls = self.con.execute("SELECT hours, calls FROM sound_hours WHERE scientific='Copsychus saularis'").fetchone()
        self.assertEqual((json.loads(hours)[6], calls), (2, 2))

    def test_settings_checked(self):
        for bad in ({"go": "ftp://x"}, {"pi": {"host": "a;b"}}, {"pi": {"host": "pi.local", "key": "/etc/x"}}):
            with self.assertRaises(ValueError):
                B.save_settings(self.con, bad)
        B.save_settings(self.con, {"go": "http://birdnet.local:8080", "pi": {"host": "birdnetpi.local", "user": "pi"},
                                   "htw_link": "https://hearthewild.org/share/AbCdEf123456"})
        self.assertEqual(B.ready(self.con), ["htw"])                       # one source only; Hear The Wild first
        B.save_settings(self.con, {"use": "go"})
        self.assertEqual(B.ready(self.con), ["go"])


if __name__ == "__main__":
    unittest.main()
