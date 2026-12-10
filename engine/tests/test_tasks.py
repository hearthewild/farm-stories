import datetime as dt
import os
import sqlite3
import tempfile
import unittest

from farmstories import schema, tasks as T

TODAY = dt.date(2026, 12, 9)   # a Wednesday


class ParseTest(unittest.TestCase):
    def p(self, s):
        return T.parse(s, TODAY)

    def test_dates(self):
        self.assertEqual(self.p("order mulch tomorrow")["due"], "2026-12-10")
        self.assertEqual(self.p("order mulch tomorrow")["title"], "order mulch")
        self.assertEqual(self.p("plant pepper 20 May")["due"], "2027-05-20")        # a passed date means next year
        self.assertEqual(self.p("plant pepper May 20 2026")["due"], "2026-05-20")
        self.assertEqual(self.p("check traps in 3 days")["due"], "2026-12-12")
        self.assertEqual(self.p("call the lab fri")["due"], "2026-12-11")
        self.assertEqual(self.p("call the lab wed")["due"], "2026-12-16")             # a weekday is the next one, not today
        self.assertEqual(self.p("sow beans today")["due"], "2026-12-09")

    def test_repeat_time_priority_list(self):
        x = self.p("water the nursery every tue at 7am !1 #Farm-work")
        self.assertEqual((x["title"], x["repeat"], x["due"], x["due_time"], x["priority"], x["list"]),
                         ("water the nursery", "weekly", "2026-12-15", "07:00", 3, "Farm work"))
        self.assertEqual(self.p("check drip every 3 days")["repeat"], "days:3")
        self.assertEqual(self.p("mulch beds monthly")["repeat"], "monthly")
        self.assertEqual(self.p("feed hens 5:30pm")["due_time"], "17:30")
        self.assertEqual(self.p("just a thought")["due"], None)

    def test_next_due(self):
        self.assertEqual(T.next_due("2026-01-31", "monthly"), "2026-02-28")
        self.assertEqual(T.next_due("2026-12-31", "monthly"), "2027-01-31")
        self.assertEqual(T.next_due("2026-12-09", "days:10"), "2026-12-19")
        with self.assertRaises(ValueError):
            T.next_due("2026-12-09", "sometimes")


class TasksTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")

    def test_add_repeat_done_undo(self):
        t = T.add(self.con, {"text": "water nursery every day #planting", "steps": ["fill can", "check seedlings"]}, TODAY)
        self.assertEqual((t["repeat"], t["due"]), ("daily", "2026-12-09"))
        self.assertEqual(next(l["name"] for l in T.lists(self.con) if l["uid"] == t["list_uid"]), "Planting")
        out = T.done(self.con, t["uid"], today=TODAY)
        self.assertEqual((out["task"]["status"], out["next"]["due"], out["next"]["attrs"]["steps"][0]["done"]), ("done", "2026-12-10", False))
        T.done(self.con, t["uid"], undo=True)
        l = T.listing(self.con, today=TODAY)
        self.assertEqual([x["title"] for x in l["tasks"]], ["water nursery"])          # the next one went with the undo
        self.assertEqual(l["counts"]["today"], 1)

    def test_missed_repeats_catch_up(self):
        t = T.add(self.con, {"title": "check traps", "due": "2026-11-01", "repeat": "weekly"}, TODAY)
        self.assertEqual(T.done(self.con, t["uid"], today=TODAY)["next"]["due"], "2026-12-13")

    def test_lists_and_change(self):
        ls = T.save_list(self.con, {"name": "Bees"})
        self.assertIn("Bees", [l["name"] for l in ls])
        t = T.add(self.con, {"title": "x"}, TODAY)
        t = T.change(self.con, t["uid"], {"due": "2026-12-20", "priority": 9, "steps": [{"text": "a", "done": True}]})
        self.assertEqual((t["due"], t["priority"], t["attrs"]["steps"][0]["done"]), ("2026-12-20", 3, True))
        T.remove(self.con, t["uid"])
        self.assertEqual(T.listing(self.con, today=TODAY)["tasks"], [])

    def test_suggestions_are_offered_once(self):
        self.con.execute("INSERT INTO certifications (uid, name, standard, status, expires_on, created_at, updated_at, device_uid) "
                         "VALUES ('c1','PGS','pgs-india','Certified','2027-01-20','x','x','d')")
        s = T.suggestions(self.con, TODAY)
        self.assertEqual([x["title"] for x in s], ["Start renewing PGS"])
        self.assertEqual(s[0]["due"], "2026-12-21")
        t = T.take_suggestion(self.con, s[0]["key"], TODAY)
        self.assertEqual((t["source"], t["reason"][:12]), ("system", "It runs out "))
        self.assertEqual(T.suggestions(self.con, TODAY), [])                          # taken: not offered again
        self.con.execute("UPDATE certifications SET expires_on='2027-02-01'")
        k = T.suggestions(self.con, TODAY)[0]["key"]
        T.dismiss(self.con, k)
        self.assertEqual(T.suggestions(self.con, TODAY), [])                          # dismissed: not offered again


if __name__ == "__main__":
    unittest.main()
