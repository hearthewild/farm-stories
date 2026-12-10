import datetime as dt
import os
import sqlite3
import tempfile
import unittest

from farmstories import assistant, schema, tasks

TODAY = dt.date(2026, 12, 9)


class AssistantTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Secret Valley Farm", "d", "2026-12-09T00:00:00Z")
        self.t = tasks.add(self.con, {"title": "mulch the pepper", "due": "2026-12-10"}, TODAY)

    def test_context_has_work_not_the_farm_name(self):
        c = assistant.context(self.con, TODAY)
        self.assertIn("mulch the pepper", c)
        self.assertIn("[%s]" % self.t["uid"][:8], c)
        self.assertNotIn("Secret Valley", c)

    def test_proposals_wait_for_the_farmer(self):
        seen = {}

        def model(system, user):
            seen["system"], seen["user"] = system, user
            return {"reply": "Move the mulching and get pits ready.", "proposals": [
                {"action": "move", "task": self.t["uid"][:8], "title": "mulch the pepper", "due": "2026-12-14", "why": "rain"},
                {"action": "add", "task": None, "title": "Dig pits", "due": "2027-04-13", "why": "before the rains"},
                {"action": "done", "task": "deadbeef", "title": "made up", "due": None, "why": "x"}]}
        r = assistant.chat(self.con, "plan my week", ask=model, today=TODAY)
        m = r["messages"][-1]
        self.assertEqual([p["action"] for p in m["proposals"]], ["move", "add"])      # the made-up id is dropped
        self.assertEqual(tasks.one(self.con, self.t["uid"])["due"], "2026-12-10")     # nothing changed yet
        assistant.apply(self.con, 1, 0)
        self.assertEqual(tasks.one(self.con, self.t["uid"])["due"], "2026-12-14")
        r = assistant.apply(self.con, 1, 1, accept=False)
        self.assertEqual(r["messages"][1]["proposals"][1]["state"], "declined")
        self.assertEqual(len(tasks.listing(self.con, today=TODAY)["tasks"]), 1)
        with self.assertRaises(ValueError):
            assistant.apply(self.con, 1, 0)
        assistant.chat(self.con, "thanks", ask=lambda s, u: {"reply": "ok", "proposals": []}, today=TODAY)
        self.assertEqual(len(assistant.history(self.con)), 4)


if __name__ == "__main__":
    unittest.main()
