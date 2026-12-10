"""The web of life from the farm's records, and the nature score made of its three parts."""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import web as W
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source

DAY = "2026-11-30"


class WebOfLifeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        self.con.commit()

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def seen(self, uid, what, sci, group, where="farm", at="2026-11-20T08:00:00Z"):
        self.con.execute("INSERT INTO events (uid, kind, subject_type, at, attrs, created_at, updated_at) "
                         "VALUES (?, 'observation', 'farm', ?, ?, 'x', 'x')",
                         (uid, at, json.dumps({"what": what, "scientific": sci, "group": group, "where": where})))

    def heard(self, sci, common, job, grp="Aves", day="2026-11-10"):
        if sci:
            self.con.execute("INSERT OR IGNORE INTO species_traits (scientific, common, traits, fetched_at) VALUES (?,?,?, 'x')",
                             (sci, common, json.dumps({"job": job})))
        self.con.execute("INSERT INTO sound_hours (day, bid, scientific, common, grp, hours, calls, best, source) "
                         "VALUES (?,?,?,?,?, ?, 5, 0.9, 't')", (day, sci or "hidden-1", sci, common, grp, json.dumps([0] * 24)))

    def node(self, w, k):
        return next(n for n in w["nodes"] if n["id"] == k)

    def test_insects_are_sorted_by_what_they_do_and_around_never_counts(self):
        self.seen("inat-1", "Giant Honey Bee", "Apis dorsata", "Insecta")
        self.seen("inat-2", "Lady Beetles", "Coccinellidae", "Insecta")
        self.seen("inat-3", "Mango Stem Borer", "Batocera rufomaculata", "Insecta")
        self.seen("inat-4", "Grasshoppers", "Acrididea", "Insecta")
        self.seen("inat-5", "Plain Tiger Butterfly", "Danaus chrysippus", "Insecta", where="around")
        self.seen("inat-6", "Pond snail", "Lymnaeoidea", "Mollusca", at="2025-01-01T08:00:00Z")   # over a year before
        self.con.commit()
        w = W.web(self.con, DAY)
        self.assertEqual(self.node(w, "pollinators")["names"], ["Giant Honey Bee"])   # a lady beetle is no bee
        self.assertEqual(self.node(w, "bughunters")["names"], ["Lady Beetles"])
        self.assertEqual(self.node(w, "pests")["names"], ["Mango Stem Borer"])
        self.assertEqual(self.node(w, "insects")["kinds"], 4)
        self.assertFalse(self.node(w, "decomposers")["found"])
        self.assertTrue(self.node(w, "decomposers")["hint"])
        link = next(l for l in w["links"] if l["from"] == "bughunters" and l["to"] == "pests")
        self.assertTrue(link["working"])

    def test_birds_by_job_and_threatened_ones_are_never_named(self):
        self.heard("Dicrurus macrocercus", "Black Drongo", "insects")
        self.heard("Psittacula krameri", "Rose-ringed Parakeet", "fruit")
        self.heard(None, "should not show", "insects")   # a threatened bird: no scientific name in the file
        self.con.commit()
        w = W.web(self.con, DAY)
        ib = self.node(w, "insectbirds")
        self.assertEqual(ib["names"], ["Black Drongo"])
        self.assertEqual(self.node(w, "fruitbirds")["names"], ["Rose-ringed Parakeet"])
        self.assertNotIn("should not show", json.dumps(w))

    def test_plants_by_genus_and_a_kinds_own_roles(self):
        w = W.web(self.con, DAY)
        trees = self.node(w, "trees")
        self.assertTrue(trees["found"])
        self.assertEqual(W.plant_roles("Gliricidia sepium", {}), {"nitrogen", "flowers"})
        self.assertEqual(W.plant_roles("Gliricidia sepium", {"roles": ["fruit"]}), {"fruit"})
        self.assertEqual(W.plant_roles(None, {}), set())

    def test_strength_is_the_weaker_end_and_the_score_its_average(self):
        w = W.web(self.con, DAY)
        depth = {n["id"]: n["depth"] for n in w["nodes"]}
        for l in w["links"]:
            self.assertEqual(l["strength"], min(depth[l["from"]], depth[l["to"]]))
            self.assertEqual(l["working"], depth[l["from"]] > 0 and depth[l["to"]] > 0)
        self.assertEqual(w["connected"]["score"], round(100 * sum(l["strength"] for l in w["links"]) / len(w["links"])))
        self.con.execute("INSERT OR REPLACE INTO farm_meta (key, value) VALUES ('web_refs', ?)", (json.dumps({"trees": 1}),))
        self.assertEqual(self.node(W.web(self.con, DAY), "trees")["depth"], 1.0)

    def test_a_day_with_two_weather_records_counts_once(self):
        from farmstories import sightings
        for uid, mm in (("wx-2026-11-01", 10.0), ("htwx-2026-11-01", 9.9), ("htwx-2026-11-02", 4.0)):
            self.con.execute("INSERT INTO events (uid, kind, subject_type, at, origin, attrs, created_at, updated_at) "
                             "VALUES (?, 'weather', 'farm', ?, 'station', ?, 'x', 'x')",
                             (uid, uid.split("-", 1)[1] + "T00:00:00+05:30", json.dumps({"how": "measured", "rain_mm": mm})))
        self.con.commit()
        w = sightings.weather(self.con, "2026-11-01", "2026-11-03")
        self.assertEqual([(x["day"], x["rain_mm"]) for x in w], [("2026-11-01", 10.0), ("2026-11-02", 4.0)])  # the station's own first
        p = sightings.period(self.con, "2026-11-01", "2026-11-03")
        self.assertEqual(p["weather"]["rain_mm"], 14.0)
        self.assertEqual(p["weather"]["rain_days"], 2)
        rain = self.node(W.web(self.con, "2026-11-02"), "rain")
        self.assertEqual(rain["note"], "14 mm")

    def test_the_nature_score_is_the_average_of_its_parts(self):
        s = W.score(self.con, DAY)
        self.assertEqual([p["key"] for p in s["parts"]], ["biodiversity", "web", "positive"])
        got = [p["score"] for p in s["parts"] if p["score"] is not None]
        self.assertEqual(s["score"], round(sum(got) / len(got)))
        pos = s["parts"][2]
        self.assertIsNone(next(p for p in pos["parts"] if p["key"] == "direction")["score"])   # too early: left out
        self.assertIn("never a claim", W.positive(self.con, today=DAY)["wording"])


if __name__ == "__main__":
    unittest.main()
