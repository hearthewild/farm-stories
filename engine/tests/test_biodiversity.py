"""The biodiversity meter: parts not measured are left out, never counted as zero; history and its change."""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import biodiversity as B
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source

BIRDS = [("Dicrurus macrocercus", "insects"), ("Psittacula krameri", "fruit"), ("Dicaeum erythrorhynchos", "nectar"),
         ("Lonchura punctulata", "seeds"), ("Elanus caeruleus", "hunters"), ("Ardeola grayii", "wetland"),
         ("Pycnonotus jocosus", "fruit"), ("Orthotomus sutorius", "insects")]


class BiodiversityTest(unittest.TestCase):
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

    def listen(self, first: dt.date, days: int):
        c = self.con
        for sci, job in BIRDS:
            c.execute("INSERT OR IGNORE INTO species_traits (scientific, common, traits, fetched_at) VALUES (?,?,?, 'x')",
                      (sci, sci, json.dumps({"job": job})))
        for i in range(days):
            d = (first + dt.timedelta(days=i)).isoformat()
            c.execute("INSERT INTO listening (day, hours_heard, audio_hours, how, source) VALUES (?, 20, 20, 'measured', 't')", (d,))
            for j, (sci, _) in enumerate(BIRDS):
                if (i + j) % (1 + j % 3) == 0:       # some birds every day, some every second or third day
                    hours = [0] * 24
                    hours[7] = 5
                    c.execute("INSERT INTO sound_hours (day, bid, scientific, common, grp, hours, calls, best, source) "
                              "VALUES (?,?,?,?, 'Aves', ?, 5, 0.9, 't')", (d, sci, sci, sci, json.dumps(hours)))
        c.commit()

    def test_history_past_today_is_each_days_own_meter(self):
        # asked from a day after today: the points run past today, and count what is dated there
        self.con.execute("INSERT INTO events (uid, at, kind, subject_type, origin, attrs, created_at, updated_at) VALUES "
                         "('inat-9', '2026-12-20', 'observation', 'farm', 'import', ?, 'x', 'x')",
                         (json.dumps({"what": "Plain Tiger", "scientific": "Danaus chrysippus", "group": "Insecta"}),))
        self.con.commit()
        h = B.history(self.con, "2026-12-25", "2026-12-25", dt.date(2026, 12, 10))
        for p in h["points"]:
            m = B.meter(self.con, dt.date.fromisoformat(p["day"]))
            self.assertEqual(p["index"], m["index"], p["day"])
        self.assertIsNotNone(h["points"][-1]["wildlife"])

    def test_parts_not_measured_are_left_out(self):
        m = B.meter(self.con, dt.date(2026, 12, 1))
        sound = {p["key"]: p for p in m["parts"]}
        for k in ("birds", "roles", "balance"):
            self.assertIsNone(sound[k]["score"])
            self.assertIn("listening days", sound[k]["why"])
        got = [p["score"] for p in m["parts"] if p.get("score") is not None]
        self.assertEqual(m["measured"], len(got))
        if got:
            self.assertAlmostEqual(m["index"], round(sum(got) / len(got), 1))
        else:
            self.assertIsNone(m["index"])

    def test_listening_scores_and_history(self):
        self.listen(dt.date(2026, 11, 1), 30)
        m = B.meter(self.con, dt.date(2026, 11, 30))
        p = {x["key"]: x for x in m["parts"]}
        self.assertGreater(p["birds"]["score"], 0)
        self.assertLessEqual(p["birds"]["score"], 100)
        roles = {r["role"]: r["species"] for r in p["roles"]["roles"]}
        self.assertEqual(roles["fruit"], 2)
        self.assertEqual(roles["wetland"], 1)
        self.assertTrue(0 < p["balance"]["score"] <= 100)
        self.assertEqual(m["band"], B.band(m["index"]))

        h = B.history(self.con, "2026-10-01", "2026-11-30", today=dt.date(2026, 12, 9))
        self.assertEqual(h["points"][-1]["day"], "2026-11-30")
        self.assertIsNone(h["points"][0]["birds"])          # no listening yet in October
        if h["change"]:
            # compared only on parts measured at both ends: listening starting is not counted as a gain
            self.assertNotIn("birds", h["change"]["on"])

        # references can be changed per farm
        self.con.execute("INSERT INTO farm_meta (key, value) VALUES ('biodiversity_refs', ?)", (json.dumps({"birds": 4}),))
        self.assertEqual(B.meter(self.con, dt.date(2026, 11, 30))["parts"][0]["score"], 100.0)

    def test_inaturalist_sightings_count(self):
        self.listen(dt.date(2026, 11, 1), 30)
        before = {p["key"]: p for p in B.meter(self.con, dt.date(2026, 11, 30))["parts"]}
        def seen(uid, sci, group, where="farm", at="2026-11-20T08:00:00Z"):
            self.con.execute("INSERT INTO events (uid, kind, subject_type, at, attrs, created_at, updated_at) VALUES (?, 'observation', 'farm', ?, ?, 'x', 'x')",
                             (uid, at, json.dumps({"scientific": sci, "group": group, "where": where})))
        self.con.execute("INSERT INTO species_traits (scientific, common, traits, fetched_at) VALUES ('Ocyceros griseus', 'x', ?, 'x')",
                         (json.dumps({"job": "fruit"}),))
        seen("inat-1", "Ocyceros griseus", "Aves")                    # seen, not heard: adds a bird and a fruit eater
        seen("inat-2", "Dicrurus macrocercus", "Aves")                # heard already: no change
        seen("inat-3", "Halcyon smyrnensis", "Aves", where="around")  # around the farm: not counted
        seen("inat-4", "Euploea core", "Insecta")
        seen("inat-5", "Ficus racemosa", "Plantae", at="2025-01-01T08:00:00Z")   # more than a year before
        self.con.commit()
        after = {p["key"]: p for p in B.meter(self.con, dt.date(2026, 11, 30))["parts"]}
        self.assertAlmostEqual(after["birds"]["value"], before["birds"]["value"] + 1, places=1)
        self.assertIn("1 more seen", after["birds"]["detail"])
        fruit = {r["role"]: r["species"] for r in after["roles"]["roles"]}["fruit"]
        self.assertEqual(fruit, 3)
        self.assertEqual(after["wildlife"]["value"], 1)
        self.assertIn("1 insects", after["wildlife"]["detail"])

    def test_steps(self):
        s = B._steps(dt.date(2026, 1, 15), dt.date(2026, 12, 9))
        self.assertEqual(s[0], dt.date(2026, 1, 31))
        self.assertEqual(s[-1], dt.date(2026, 12, 9))
        self.assertEqual(len(B._steps(dt.date(2026, 11, 1), dt.date(2026, 11, 30))), 6)


if __name__ == "__main__":
    unittest.main()
