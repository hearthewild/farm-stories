"""The made-up demo farm builds from nothing, and the main pages' engine calls work on it."""
import contextlib
import datetime as dt
import io
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import biodiversity, certs, controls, daybook, demo, farmwork, nature, schema, solar, web
from farmstories.__main__ import main
from farmstories.sightings import THREAT

T = dt.date(2026, 12, 10)
YDAY = "2026-12-09"


class DemoFarmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.path = os.path.join(cls.dir, demo.FILE_NAME)
        cls.made = demo.build(cls.path, T)
        cls.con = sqlite3.connect(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def q(self, sql, *args):
        return self.con.execute(sql, args).fetchall()

    def test_a_whole_farm_file_at_the_current_schema(self):
        self.assertTrue(os.path.exists(self.path))
        self.assertFalse(os.path.exists(self.path + ".building"))
        self.assertFalse(os.path.exists(self.path + "-wal"))       # complete on its own: can be copied or opened in QGIS
        meta = dict(self.q("SELECT key, value FROM farm_meta"))
        self.assertEqual(meta["schema_version"], str(schema.SCHEMA_VERSION))
        self.assertIn("demo", meta["farm_name"])
        self.assertIn("made-up", json.loads(meta["demo"])["note"])
        self.assertFalse(schema.upgrade(self.con))                  # nothing left to upgrade
        self.assertGreater(self.made["plants"], 300)
        self.assertGreater(self.made["work_days"], 1000)

    def test_nothing_is_dated_after_yesterday(self):
        for table in ("work_days", "harvest_lots", "expenses", "irrigation_runs", "stock_moves", "compost_logs"):
            last = self.q("SELECT max(day) FROM %s WHERE deleted_at IS NULL" % table)[0][0]
            self.assertLessEqual(last, YDAY, table)
        self.assertLessEqual(self.q("SELECT max(substr(at,1,10)) FROM events WHERE kind IN ('weather','observation','harvest')")[0][0],
                             YDAY)
        self.assertLessEqual(self.q("SELECT max(planted_on) FROM plantings")[0][0], YDAY)

    def test_only_common_wild_species(self):
        bad = self.q("SELECT scientific FROM species_traits WHERE json_extract(traits, '$.status') IN (%s)"
                     % ",".join("'%s'" % s for s in THREAT))
        self.assertEqual(bad, [])
        self.assertEqual(self.q("SELECT common_name FROM species WHERE sensitive = 1"), [])
        self.assertEqual(self.q("SELECT common_name FROM species WHERE COALESCE(scientific_name, '') = ''"), [])

    def test_the_map_has_blocks_beds_water_and_pipes(self):
        layers = dict(self.q("SELECT layer, count(*) FROM areas WHERE deleted_at IS NULL GROUP BY layer"))
        for layer in ("land", "grove", "bed", "wild", "irrigation_zone", "water", "building"):
            self.assertIn(layer, layers)
        pipes = farmwork.pipes(self.con)
        self.assertGreaterEqual(len(pipes["zones"]), 3)
        self.assertGreater(pipes["totals"]["built_m"], 300)
        # pepper climbs its shade trees
        self.assertGreater(self.q("SELECT count(*) FROM plantings p JOIN species s ON s.uid=p.species_uid "
                                  "WHERE s.common_name='Black Pepper' AND p.support_uid IS NOT NULL")[0][0], 50)

    def test_labour_by_person_gender_and_block(self):
        l = farmwork.labour(self.con, "2026-01-01", YDAY)
        genders = {g["name"] for g in l["by_gender"] if g["days"] > 0}
        self.assertTrue({"Women", "Men"} <= genders, l["by_gender"])
        self.assertGreater(len(l["by_area"]), 3)
        self.assertGreater(l["totals"]["days"], 300)

    def test_wages_change_over_time_and_are_equal_from_april(self):
        w = farmwork.wages(self.con)
        people = {p["name"]: p for p in w["people"]}
        self.assertEqual([r["wage"] for r in people["Lakshmi"]["rates"]], [400, 450, 600])
        self.assertEqual(people["Lakshmi"]["day_wage"], people["Ravi"]["day_wage"])   # the same pay from April this year
        self.assertFalse(people["Ramesh"]["active"])

    def test_harvests_dried_and_still_drying(self):
        h = farmwork.harvests(self.con, "2024-01-01", YDAY)
        self.assertGreater(h["total_dry_kg"], 100)
        self.assertTrue(h["drying"])                                # the latest coffee is still on the yard
        crops = {c["crop"] for c in h["by_crop"]}
        self.assertTrue({"Black Pepper", "Robusta Coffee", "Cardamom", "Mango"} <= crops, crops)
        self.assertTrue(h["by_plant"])                              # fruit lots know the trees they came from
        p = farmwork.profit(self.con, "2026-01-01", YDAY)
        self.assertTrue(any(b["income"] > 0 for b in p["blocks"]))

    def test_the_farm_day_journal_is_full_and_filling_again_changes_nothing(self):
        n = self.q("SELECT count(*) FROM journal WHERE kind='farm' AND deleted_at IS NULL")[0][0]
        self.assertGreater(n, 600)
        again = daybook.fill(self.con, YDAY)
        self.assertEqual((again["made"], again["changed"]), (0, 0))
        mine = self.q("SELECT count(*) FROM journal WHERE kind IS NULL AND status='read'")[0][0]
        self.assertGreater(mine, 25)
        self.assertEqual(self.q("SELECT count(*) FROM journal_items WHERE status='question'")[0][0], 1)

    def test_nature_score_and_biodiversity(self):
        s = web.score(self.con, YDAY)
        self.assertGreater(s["score"], 40)
        o = nature.overview(self.con, YDAY)
        self.assertIsNotNone(o["scorecard"])
        b = biodiversity.history(self.con)
        self.assertGreater(b["now"]["index"], 40)
        self.assertGreater(len(b["points"]), 10)

    def test_pretend_switches_certifications_solar_and_map_history(self):
        o = controls.overview(self.con)
        self.assertTrue(o["pretend"])
        self.assertGreater(self.made["satellite"], 40)
        w = controls.watering(self.con, T)
        self.assertEqual([z["valve"] for z in w["zones"]], ["Valve A", "Valve B", "Valve C"])
        self.assertTrue(all(z["linked"] and 5 <= z["minutes"] <= 240 for z in w["zones"]))
        self.assertEqual((w["zones"][0]["soil_pct"], w["zones"][0]["skip"]), (21.0, False))    # the coffee probe
        self.assertEqual([x["at"] for x in controls.schedules(self.con)], ["05:30", "06:30"])
        self.assertTrue(controls._fills(self.con, next(d["uid"] for d in controls.overview(self.con)["devices"]
                                                       if d["layer"] == "borewell")))      # the land over time, shipped with the engine
        self.assertEqual({d["name"] for d in o["devices"]}, {"Valve A", "Valve B", "Valve C", "Well pump", "Shed light",
                                                            "Header tank", "Soil moisture, coffee"})
        self.assertGreater(len(o["log"]), 10)
        self.assertLessEqual(max(x["at"] for x in o["log"])[:10], YDAY)
        self.assertEqual({c["status"] for c in certs.overview(self.con, T.isoformat())["certs"]}, {"Certified", "In Progress"})
        days = solar.days(self.con)
        self.assertEqual(len(days), 45)
        self.assertLessEqual(max(d["day"] for d in days), YDAY)
        self.assertEqual(self.q("SELECT COUNT(*) FROM shape_versions")[0][0], 2)
        self.assertLessEqual(self.q("SELECT max(substr(at,1,10)) FROM shape_versions")[0][0], YDAY)

    def test_the_command_line_does_not_overwrite_a_farm(self):
        there = os.path.join(self.dir, "there.gpkg")
        open(there, "w").close()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(main(["demo", there]), 1)
            self.assertEqual(main(["demo", there, "--refresh", "0"]), 1)      # not a demo farm: never replaced
            self.assertEqual(os.path.getsize(there), 0)
            self.assertEqual(demo.made_on(self.path), T)
            before = os.path.getmtime(self.path)
            self.assertEqual(main(["demo", self.path, "--refresh", "30", "--today", "2026-12-20"]), 0)   # still fresh
            self.assertEqual(os.path.getmtime(self.path), before)
        self.assertIn("not a demo farm", err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["made_on"], T.isoformat())


if __name__ == "__main__":
    unittest.main()
