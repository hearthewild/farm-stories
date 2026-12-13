"""Talking a plan over with the planner: answers, changes to the open lines, added lines kept, one step back."""
import json
import re
import unittest

from farmstories import planner as P
from tests.test_planner import PlannerTest


class PlanTalkTest(unittest.TestCase):
    setUp, tearDown, fake = PlannerTest.setUp, PlannerTest.tearDown, PlannerTest.fake

    def _plan(self):
        return P.draft(self.con, ["birds"], ask=self.fake)["plans"][0]

    def _turn(self, plan, text, out, by="claude-opus-5-5"):
        system, user, where = P.refine_question(self.con, plan["uid"], text)
        self.seen = {"system": system, "user": user}
        return P.refine_store(self.con, plan["uid"], text, out, by, where)["plans"][0]

    def test_a_question_keeps_the_plan(self):
        plan = self._plan()
        after = self._turn(plan, "Why jamun?", {"reply": "Birds love its fruit.", "changed": False, "items": []})
        self.assertEqual([i["uid"] for i in after["items"]], [i["uid"] for i in plan["items"]])
        self.assertEqual([m["role"] for m in after["chat"]], ["person", "planner"])
        self.assertEqual(after["chat"][1]["text"], "Birds love its fruit.")
        self.assertFalse(after["can_undo"])

    def test_the_planner_sees_the_plan_and_the_talk_but_no_places(self):
        plan = self._plan()
        P.decide(self.con, plan["items"][1]["uid"], "accepted")
        self._turn(plan, "Why jamun?", {"reply": "Birds.", "changed": False, "items": []})
        self._turn(plan, "More shade near the house", {"reply": "Ok.", "changed": False, "items": []})
        u = self.seen["user"]
        self.assertIn("talking this plan over", self.seen["system"])
        self.assertIn("Why jamun?", u)
        self.assertIn("More shade near the house", u)
        now = json.loads(u.split("The plan as it stands:\n")[1].split("\n\nSaid so far")[0])
        self.assertEqual([l["what"] for l in now["lines_to_decide"]], ["Jamun (Syzygium cumini)"])
        self.assertEqual([l["what"] for l in now["lines_added_already"]], ["Gliricidia"])
        self.assertNotIn("Secret Valley", u)
        self.assertFalse(re.search(r"\b(7[0-9]|1[0-9])\.\d{4,}", u), "looks like a map coordinate")

    def test_a_change_replaces_open_lines_keeps_added_ones_and_can_be_undone(self):
        plan = self._plan()
        jamun, glir = plan["items"]
        P.decide(self.con, glir["uid"], "accepted")
        out = {"reply": "Swapped jamun for fig.", "changed": True, "overview": "Figs for birds.",
               "notes": [{"title": "Birds", "text": "Figs fruit all year."}], "years": [], "months": [], "avoid": [],
               "items": [{"what": "Fig (Ficus racemosa)", "count": 1, "layer": "canopy", "area": "", "spacing_m": 10,
                          "points": [{"x": 4, "y": 6}], "season": "now", "why": "Fruit.", "goal": "birds", "guild": "-"}]}
        after = self._turn(plan, "Use a fig instead of jamun", out)
        names = [(i["what"], i["status"]) for i in after["items"]]
        self.assertEqual(names, [("Gliricidia", "accepted"), ("Fig (Ficus racemosa)", "draft")])
        self.assertEqual(after["summary"], "Figs for birds.")
        self.assertTrue(after["can_undo"])
        self.assertEqual(len(after["items"][1]["map"]), 1)
        self.assertNotIn("before", after)
        back = P.refine_undo(self.con, plan["uid"])["plans"][0]
        self.assertEqual([(i["uid"], i["status"]) for i in back["items"]],
                         [(jamun["uid"], "draft"), (glir["uid"], "accepted")])
        self.assertEqual(back["summary"], "Fill the gaps.")
        self.assertFalse(back["can_undo"])
        with self.assertRaises(ValueError):
            P.refine_undo(self.con, plan["uid"])

    def test_lines_added_or_left_out_are_not_sent_back(self):
        plan = self._plan()
        jamun, glir = plan["items"]
        P.decide(self.con, glir["uid"], "accepted")
        line = lambda w: {"what": w, "count": 1, "layer": "canopy", "area": "", "spacing_m": 5, "points": [{"x": 4, "y": 6}],
                          "season": "now", "why": "-", "goal": "birds", "guild": "-"}
        out = {"reply": "Ok.", "changed": True, "overview": "", "notes": [], "years": [], "months": [], "avoid": [],
               "items": [line("Jamun (Syzygium cumini)"), line("Gliricidia (Gliricidia sepium)"), line("Fig")]}
        after = self._turn(plan, "Add a fig", out)
        self.assertEqual([(i["what"], i["status"]) for i in after["items"]],
                         [("Gliricidia", "accepted"), ("Jamun (Syzygium cumini)", "draft"), ("Fig", "draft")])
        P.decide(self.con, after["items"][1]["uid"], "declined")
        again = self._turn(plan, "Add a mango", dict(out, items=[line("Jamun"), line("Mango")]))
        self.assertEqual([i["what"] for i in again["items"] if i["status"] == "draft"], ["Mango"])
        back = self._turn(plan, "Bring the jamun back", dict(out, items=[line("Jamun")]))
        self.assertEqual([i["what"] for i in back["items"] if i["status"] == "draft"], ["Jamun"])

    def test_a_copy_starts_without_the_talk(self):
        plan = self._plan()
        self._turn(plan, "Why?", {"reply": "Because.", "changed": False, "items": []})
        made = P.copy(self.con, plan["uid"])["made"]
        c = P.plans(self.con, made)["plans"][0]
        self.assertNotIn("chat", c)

    def test_nothing_said_is_refused(self):
        with self.assertRaises(ValueError):
            P.refine_question(self.con, self._plan()["uid"], "  ")


if __name__ == "__main__":
    unittest.main()
