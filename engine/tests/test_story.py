"""The farm's story: facts by year from the farm file, no farm name, no people's names, no threatened species."""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import story as S
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source


def ev(con, uid, at, kind, notes, attrs):
    con.execute("INSERT INTO events (uid, at, kind, subject_type, origin, notes, attrs, created_at, updated_at, device_uid) "
                "VALUES (?,?,?,'farm','import',?,?,'x','x','x')", (uid, at, kind, notes, json.dumps(attrs)))


class StoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Secret Valley Farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        ev(self.con, "o1", "2022-03-23T10:00:00", "observation", "Common Tiger Butterfly", {"what": "Common Tiger Butterfly"})
        ev(self.con, "o2", "2022-04-01T10:00:00", "observation", "Rare Bird", {"what": "Rare Bird", "scientific": "Rarus threatus"})
        ev(self.con, "o3", "2024-04-08T10:00:00", "observation",
           "Butterflies\nHundreds of butterflies in front of Dhruv's house at Secret Valley Farm today, all over the land.", {})
        ev(self.con, "w1", "2024-03-07T10:00:00", "compost_made", "Prepare Manure", {})
        ev(self.con, "wx-2024-05-04", "2024-05-04", "weather", "", {"t_max": 38.9, "t_min": 22.0, "rain_mm": 12.0})
        self.con.execute("INSERT INTO species_traits VALUES ('Rarus threatus', 'Rare Bird', ?, 'x')", (json.dumps({"status": "EN"}),))
        self.con.commit()

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def year(self, f, y):
        return next(x for x in f["years"] if x["year"] == y)

    def test_facts(self):
        f = S.facts(self.con, dt.date(2026, 12, 9))
        y22 = self.year(f, 2022)
        self.assertIn("Common Tiger Butterfly", y22["first_recorded"])
        self.assertNotIn("Rare Bird", json.dumps(f))                      # threatened: never named
        y24 = self.year(f, 2024)
        self.assertEqual(y24["work"], {"compost made": 1})
        self.assertEqual(y24["weather"]["hottest"], {"day": "2024-05-04", "c": 38.9})
        text = json.dumps(f)
        self.assertNotIn("Secret Valley", text)                          # no farm name
        self.assertNotIn("Dhruv", text)                                  # no people's names from notes
        self.assertIn("Hundreds of butterflies", text)

    def test_write_stores_and_scrubs(self):
        seen = {}

        def ask(system, user):
            seen["user"] = user
            return {"title": "Secret Valley Farm", "opening": "o", "chapters": [{"years": "2022", "heading": "h", "text": "t"}], "ahead": "a"}
        out = S.write(self.con, ask=ask, today=dt.date(2026, 12, 9))
        self.assertNotIn("Secret Valley", seen["user"])
        self.assertEqual(out["story"]["story"]["title"], "the farm")      # even if the writer says it, it goes
        self.assertEqual(out["story"]["by"], "test")

    def test_versions_are_kept(self):
        import time
        first = S.write(self.con, "plain", today=dt.date(2026, 12, 9))["story"]["at"]
        time.sleep(1.1)
        out = S.write(self.con, ask=lambda s, u: {"title": "Second", "opening": "o", "chapters": [], "ahead": "a"},
                      today=dt.date(2026, 12, 9))
        self.assertEqual([v["title"] for v in out["versions"]], ["The farm's story", "Second"])
        self.assertEqual(S.pick(self.con, first)["story"]["at"], first)          # the first comes back, nothing written
        out = S.forget(self.con, first)
        self.assertEqual([v["title"] for v in out["versions"]], ["Second"])
        self.assertEqual(out["story"]["story"]["title"], "Second")
        with self.assertRaises(ValueError):
            S.pick(self.con, "1999-01-01T00:00:00Z")

    def test_plain(self):
        out = S.write(self.con, use="plain", today=dt.date(2026, 12, 9))
        self.assertTrue(out["story"]["story"]["chapters"])
        self.assertEqual(out["story"]["by"], "plain")


if __name__ == "__main__":
    unittest.main()
