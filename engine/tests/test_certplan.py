import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import certplan, certs, schema, tasks

TODAY = dt.date(2026, 12, 9)


class CertPlanTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        self.con.execute("INSERT INTO certifications (uid, standard, name, status, certified_on, created_at, updated_at, device_uid) "
                         "VALUES ('c1', 'PGS-India', 'PGS-India Organic', 'Certified', '2026-09-24', 'x', 'x', 'd')")
        self.con.commit()

    def item(self, key):
        return next(i for c in certs.overview(self.con, "2026-12-09")["certs"] for i in c["items"] if i["key"] == key)

    def test_conversion_counts_from_the_scope_certificate(self):
        it = self.item("conversion")
        self.assertEqual((it["status"], it["start"], it["due"]), ("going", "2026-09-24", "2029-09-24"))
        self.assertIn("scope certificate", it["says"])

    def test_options_todos_records_and_done(self):
        p = certplan.plan(self.con, "c1", "buffer", TODAY)
        self.assertEqual([o["key"] for o in p["options"]][:2], ["hedge", "trench"])
        self.assertTrue(all(s["due"] >= "2026-12-16" for o in p["options"] for s in o["steps"]))
        p = certplan.adopt(self.con, "c1", "buffer", ["neighbours"], TODAY)
        self.assertEqual((p["added"], len(p["tasks"])), (3, 3))
        self.assertEqual(self.item("buffer")["status"], "going")
        names = {l["uid"]: l["name"] for l in tasks.lists(self.con)}
        self.assertEqual(names[tasks.one(self.con, p["tasks"][0]["uid"])["list_uid"]], "Certification")
        for t in p["tasks"]:
            tasks.done(self.con, t["uid"], today=TODAY)
        works = self.con.execute("SELECT notes FROM events WHERE kind='work' AND deleted_at IS NULL").fetchall()
        self.assertEqual(len(works), 3)
        self.assertEqual(self.item("buffer")["status"], "done")
        self.assertIn("Talk to each neighbour", self.item("buffer")["evidence"])
        tasks.done(self.con, p["tasks"][0]["uid"], undo=True)
        self.assertEqual(self.con.execute("SELECT count(*) FROM events WHERE kind='work' AND deleted_at IS NULL").fetchone()[0], 2)
        self.assertEqual(self.item("buffer")["status"], "going")
        self.assertEqual(certplan.adopt(self.con, "c1", "buffer", ["neighbours"], TODAY)["added"], 0)   # not twice

    def test_any_done_task_becomes_a_record(self):
        t = tasks.add(self.con, {"title": "mulch the pepper"}, TODAY)
        tasks.done(self.con, t["uid"], today=TODAY)
        self.assertEqual(self.con.execute("SELECT notes FROM events WHERE kind='work'").fetchone()[0], "mulch the pepper")

    def test_ideas_from_a_stand_in_model(self):
        out = {"options": [{"title": "Sugarcane screen", "why": "fast", "plants": [], "steps": [{"title": "Plant cane", "days_from_rains": 0}]}]}
        p = certplan.ideas(self.con, "c1", "buffer", ask=lambda s, u: out)
        ai = [o for o in p["options"] if o["source"] == "ai"]
        self.assertEqual((ai[0]["title"], ai[0]["steps"][0]["title"]), ("Sugarcane screen", "Plant cane"))
        self.assertEqual(len(certplan.forget_idea(self.con, "c1", "buffer", ai[0]["key"])["options"]), 4)


if __name__ == "__main__":
    unittest.main()
