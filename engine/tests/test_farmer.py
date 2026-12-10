"""Farmer cards: jobs, pest patrol, crop raiders, visitors and newcomers, from stand-in sound records."""
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import farmer as F
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source


class FarmerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        c = self.con
        traits = {"Dicrurus macrocercus": {"job": "insects", "pest_patrol": True, "job_text": "Catch insects."},
                  "Psittacula krameri": {"job": "fruit"},
                  "Phylloscopus trochiloides": {"job": "insects", "pest_patrol": True, "movement": "migrant"},
                  "Gallus gallus domesticus": {"domestic": True}}
        for s, t in traits.items():
            c.execute("INSERT INTO species_traits (scientific, common, traits, fetched_at) VALUES (?,?,?, 'x')", (s, s, json.dumps(t)))
        night = [0] * 24
        night[21] = 4
        day = [0] * 24
        day[7] = 10

        def heard(d, sci, common, hours, best=0.9):
            c.execute("INSERT INTO sound_hours (day, bid, scientific, common, grp, hours, calls, best, source) "
                      "VALUES (?,?,?,?, 'Aves', ?, ?, ?, 'test')", (d, sci, sci, common, json.dumps(hours), sum(hours), best))
        for d in ("2026-11-20", "2026-12-01", "2026-12-08"):
            heard(d, "Dicrurus macrocercus", "Black Drongo", day)
            heard(d, "Psittacula krameri", "Rose-ringed Parakeet", night)
            heard(d, "Gallus gallus domesticus", "Chicken", day)
        heard("2026-12-05", "Phylloscopus trochiloides", "Greenish Warbler", day)
        heard("2026-12-06", "Corvus splendens", "House Crow", day, best=0.3)   # too unsure to count
        c.execute("INSERT INTO listening (day, hours_heard, audio_hours, how, source) VALUES ('2026-11-01', 20, 20, 'estimated', 'test')")
        c.commit()

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_cards(self):
        out = F.cards(self.con, today="2026-12-08")
        self.assertEqual(out["wild_species"], 3)                        # no chicken, no unsure crow
        jobs = {j["job"]: j for j in out["jobs"]}
        self.assertEqual(jobs["insects"]["species"], 2)
        self.assertEqual(out["pest_patrol"]["calls"], 40)               # drongo 30 + warbler 10, of 52 bird calls
        self.assertEqual(out["pest_patrol"]["bird_calls"], 52)
        self.assertEqual(out["pest_patrol"]["level"], "strong")
        r = out["raiders"][0]
        self.assertEqual((r["label"], r["days_heard"], r["recent"], r["peak_hour"]), ("Parakeets", 3, True, 21))
        self.assertEqual(r["night_share"], 1.0)
        self.assertEqual([v["common"] for v in out["visitors"]], ["Greenish Warbler"])
        self.assertEqual([v["common"] for v in out["newcomers"]], ["Greenish Warbler"])  # first heard within 14 days
        self.assertEqual(out["hourly"][7], 40)                         # sure kinds only, no chicken

    def test_custom_range(self):
        default = F.cards(self.con, today="2026-12-08")
        self.assertEqual((default["days"], default["to"]), (30, "2026-12-08"))
        same = F.cards(self.con, first="2026-11-09", last_day="2026-12-08")
        self.assertEqual((same["from"], same["days"], same["wild_species"]), ("2026-11-09", 30, default["wild_species"]))
        flipped = F.cards(self.con, first="2026-12-08", last_day="2026-11-09")       # given the wrong way round
        self.assertEqual((flipped["from"], flipped["to"]), ("2026-11-09", "2026-12-08"))
        empty = F.cards(self.con, first="2020-01-01", last_day="2020-01-31")
        self.assertEqual((empty["days"], empty["wild_species"]), (31, 0))


if __name__ == "__main__":
    unittest.main()
