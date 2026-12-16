"""Plan my farm: what the planner is shown, storing a draft, accepting and undoing lines."""
import json
import os
import re
import sqlite3
import tempfile
import unittest

from farmstories import planner as P
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source


class PlannerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Secret Valley Farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('wx_area', ?)", (json.dumps(
            {"place": {"lat": 12.91, "lon": 75.84}, "normal": {"t_mean": [22] * 12, "rain_mm_per_day": [3] * 12}}),))
        self.seen = {}

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_claude_only_with_the_computer_model_chosen_asks_a_real_claude_model(self):
        # Settings' reader is "this computer" (stored as "local"); "Claude only" must not send "local" to Claude
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('journal_model', 'local')")
        asked = []
        real = P._claude
        P._claude = lambda model, *a, **k: (asked.append(model), self.fake)[1]
        try:
            plan = P.draft(self.con, ["birds"], use="claude")["plans"][0]
        finally:
            P._claude = real
        self.assertEqual(asked, ["claude-opus-5-5"])
        self.assertTrue(plan["items"])

    def test_plan_parts_are_kept_tidy(self):
        def ask(system, user):
            out = self.fake(system, user)
            out.pop("summary")
            return dict(out, overview="Young food forest; fill the gaps.",
                        notes=[{"title": "Soil", "text": "Sandy; add compost."}, {"title": "x", "text": ""}],
                        years=[{"when": "Year 1", "steps": ["Plant the windbreak", ""]}],
                        months=[{"month": 6, "steps": ["Plant trees"]}, {"month": 1, "steps": ["Harvest pepper"]},
                                {"month": 13, "steps": ["never"]}],
                        avoid=[{"plant": "Lantana", "why": "invasive"}])
        plan = P.draft(self.con, ["birds"], ask=ask)["plans"][0]
        self.assertEqual(plan["summary"], "Young food forest; fill the gaps.")
        self.assertEqual(plan["notes"], [{"title": "Soil", "text": "Sandy; add compost."}])
        self.assertEqual(plan["years"], [{"when": "Year 1", "steps": ["Plant the windbreak"]}])
        self.assertEqual([m["month"] for m in plan["months"]], [1, 6])
        self.assertEqual(plan["avoid"][0]["plant"], "Lantana")

    def fake(self, system, user):
        self.seen = {"system": system, "user": user}
        return {"summary": "Fill the gaps.", "items": [
            {"what": "Jamun (Syzygium cumini)", "count": 2, "layer": "canopy", "area": "", "spacing_m": 8,
             "points": [{"x": 3, "y": 4}, {"x": 11, "y": 4}, {"x": 9999, "y": 4}], "season": "with the first rains",
             "why": "Fruit for birds.", "goal": "birds", "guild": "with pepper"},
            {"what": "Gliricidia", "count": 1, "layer": "sub-canopy", "area": "", "spacing_m": 3,
             "points": [{"x": 5, "y": 5}], "season": "now", "why": "Nitrogen.", "goal": "soil", "guild": "-"}]}

    def test_planner_sees_metres_not_places_or_names(self):
        P.draft(self.con, ["birds"], "more shade please", ask=self.fake)
        u = self.seen["user"]
        self.assertNotIn("Secret Valley", u)
        self.assertNotIn("75.84", u)
        self.assertNotIn("12.91", u)
        self.assertFalse(re.search(r"\b(7[0-9]|1[0-9])\.\d{4,}", u), "looks like a map coordinate")
        ctx = json.loads(u.split("The farm (metres from one corner):\n")[1].split("\n\nGoals")[0])
        self.assertIn("plants", ctx["layout"])
        self.assertEqual(ctx["climate"]["rain_mm_year"], 3 * 365)
        self.assertNotIn("Permaculture", self.seen["system"])

    def test_pdc_changes_the_language(self):
        P.set_designer(self.con, {"pdc": True, "pdc_year": "2023"})
        P.draft(self.con, ["soil"], ask=self.fake)
        self.assertIn("Permaculture Design Certificate", self.seen["system"])

    def test_accept_adds_planned_plants_and_undo_removes_them(self):
        plan = P.draft(self.con, ["birds"], ask=self.fake)["plans"][0]
        jamun = plan["items"][0]
        self.assertEqual(len(jamun["points"]), 2)          # the point off the farm is dropped
        P.decide(self.con, jamun["uid"], "accepted")
        n = self.con.execute("SELECT count(*) FROM plantings WHERE status='planned' AND deleted_at IS NULL").fetchone()[0]
        self.assertEqual(n, 2)
        sci = self.con.execute("SELECT s.scientific_name FROM plantings p JOIN species s ON s.uid=p.species_uid "
                               "WHERE p.status='planned' LIMIT 1").fetchone()[0]
        self.assertEqual(sci, "Syzygium cumini")
        P.decide(self.con, jamun["uid"], "accepted")       # twice changes nothing
        self.assertEqual(self.con.execute("SELECT count(*) FROM plantings WHERE status='planned' AND deleted_at IS NULL").fetchone()[0], 2)
        out = P.decide(self.con, jamun["uid"], "draft")
        self.assertEqual(self.con.execute("SELECT count(*) FROM plantings WHERE status='planned' AND deleted_at IS NULL").fetchone()[0], 0)
        self.assertEqual(out["plans"][0]["items"][0]["status"], "draft")

    def test_plans_are_named_copied_and_deleted(self):
        first = P.draft(self.con, ["birds", "soil"], ask=self.fake)["plans"][0]
        self.assertEqual(first["name"], "Birds & Soil plan")
        out = P.rename(self.con, first["uid"], "  Rains   2027 ")
        self.assertEqual(out["plans"][0]["name"], "Rains 2027")
        with self.assertRaises(ValueError):
            P.rename(self.con, first["uid"], "  ")
        P.decide(self.con, first["items"][0]["uid"], "accepted")
        P.decide(self.con, first["items"][1]["uid"], "declined")
        out = P.copy(self.con, first["uid"])
        cp = next(p for p in out["plans"] if p["uid"] == out["made"])
        self.assertEqual(cp["name"], "Rains 2027 (copy)")
        self.assertEqual([i["status"] for i in cp["items"]], ["draft", "declined"])   # added lines are to decide again
        self.assertEqual(cp["items"][0]["plantings"], [])
        self.assertEqual(len(out["plans"]), 2)
        out = P.remove(self.con, first["uid"])
        self.assertEqual([p["uid"] for p in out["plans"]], [cp["uid"]])
        # the plants the deleted plan added stay on the farm
        self.assertEqual(self.con.execute("SELECT count(*) FROM plantings WHERE status='planned' AND deleted_at IS NULL").fetchone()[0], 2)
        with self.assertRaises(ValueError):
            P.rename(self.con, first["uid"], "gone")

    def test_lines_go_to_the_planner_once_with_season_days(self):
        import datetime as dt
        from farmstories import tasks as T
        plan = P.draft(self.con, ["birds"], ask=self.fake)["plans"][0]
        P.decide(self.con, plan["items"][0]["uid"], "accepted")
        today = dt.date(2026, 12, 10)
        out = P.to_planner(self.con, plan["uid"], today=today)
        self.assertEqual(out["added"], 2)
        rows = self.con.execute("SELECT title, due, list_uid, notes, attrs FROM tasks WHERE deleted_at IS NULL ORDER BY title").fetchall()
        self.assertEqual([r[0] for r in rows], ["Plant 1 × Gliricidia", "Plant 2 × Jamun (Syzygium cumini)"])
        self.assertEqual(rows[0][1], "2026-12-10")                       # "now"
        self.assertEqual(rows[1][1][5:], "06-01")                        # the first rains: next June (no weather here)
        self.assertEqual(rows[1][1][:4], "2027")
        self.assertIn("Fruit for birds.", rows[1][3])
        self.assertIn("8 m apart", rows[1][3])
        lst = [l for l in T.lists(self.con) if l["uid"] == rows[0][2]][0]
        self.assertEqual(lst["name"], "🌱 Birds plan")
        self.assertEqual(len(json.loads(rows[1][4])["steps"]), 4)
        P.rename(self.con, plan["uid"], "Rains 2027")
        self.assertIn("🌱 Rains 2027", [l["name"] for l in T.lists(self.con)])
        self.assertNotIn("🌱 Birds plan", [l["name"] for l in T.lists(self.con)])
        again = P.to_planner(self.con, plan["uid"], today=today)
        self.assertEqual(again["added"], 0)                              # not twice
        self.assertEqual(self.con.execute("SELECT count(*) FROM tasks WHERE deleted_at IS NULL").fetchone()[0], 2)
        line = next(p for p in again["plans"] if p["uid"] == plan["uid"])["items"][0]
        self.assertEqual(line["task"]["status"], "open")
        # a line left out stays out; one whose task was deleted can go again
        T.remove(self.con, line["task"]["uid"])
        self.assertEqual(P.to_planner(self.con, plan["uid"], [line["uid"]], today=today)["added"], 1)
        self.assertEqual(P._season_due(self.con, "after the monsoon", today), "2027-10-01")
        self.assertEqual(P._season_due(self.con, "winter", today), "2026-12-10")
        self.assertIsNone(P._season_due(self.con, "next year", today))

    def test_metres_round_trip(self):
        g = P.Grid(75.84, 12.92)
        lon, lat = g.ll(30, 40)
        x, y = g.m(lon, lat)
        self.assertAlmostEqual(x, 30, places=0)
        self.assertAlmostEqual(y, 40, places=0)


    def test_undo_leaves_planted_plants_their_spot_and_adding_again_fills_only_the_rest(self):
        jamun = P.draft(self.con, ["birds"], ask=self.fake)["plans"][0]["items"][0]
        P.decide(self.con, jamun["uid"], "accepted")
        pl, spot = self.con.execute("SELECT uid, spot_uid FROM plantings WHERE status='planned' AND deleted_at IS NULL ORDER BY fid").fetchall()[0]
        self.con.execute("UPDATE plantings SET status='alive', planted_on='2026-06-01' WHERE uid=?", (pl,))
        P.decide(self.con, jamun["uid"], "draft")
        self.assertIsNone(self.con.execute("SELECT deleted_at FROM spots WHERE uid=?", (spot,)).fetchone()[0])
        P.decide(self.con, jamun["uid"], "accepted")
        rows = self.con.execute("SELECT p.status, s.geom FROM plantings p JOIN spots s ON s.uid=p.spot_uid WHERE p.deleted_at IS NULL "
                                "AND s.deleted_at IS NULL AND json_extract(s.attrs,'$.from')='plan'").fetchall()
        self.assertEqual(sorted(r[0] for r in rows), ["alive", "planned"])
        self.assertEqual(len({bytes(r[1]) for r in rows}), 2)      # at the two points of the plan, one each

if __name__ == "__main__":
    unittest.main()
