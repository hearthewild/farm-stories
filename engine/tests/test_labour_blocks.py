"""Work days: several blocks shared fairly, each person's gender and year, and the day's photos in the farm's day."""
import os
import sqlite3
import tempfile
import unittest

from farmstories import book, daybook, expenses, farmwork, journal
from farmstories.importers.qgis_gpkg import import_gpkg
from tests.test_import import build_source


class LabourBlocksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.con = sqlite3.connect(self.farm)
        rows = self.con.execute("SELECT uid, name FROM areas WHERE deleted_at IS NULL AND name IS NOT NULL ORDER BY uid LIMIT 2").fetchall()
        self.assertEqual(len(rows), 2)
        (self.a1, self.n1), (self.a2, self.n2) = rows

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_a_day_on_two_blocks_is_shared_between_them(self):
        w = book.add(self.con, "work_days", {"day": "2026-12-01", "person": "A helper", "days": 1, "wage": 600, "task": "weeding",
                                             "attrs": {"areas": [self.a1, self.a2, self.a1]}})
        self.assertEqual(w["area_uid"], self.a1)                       # the first block is its block
        self.assertEqual(book.work_areas(w), [self.a1, self.a2])       # a block picked twice counts once
        book.add(self.con, "work_days", {"day": "2026-12-02", "person": "A helper", "days": 1, "wage": 600, "area_uid": self.a2})
        L = farmwork.labour(self.con, "2026-01-01", "2026-12-31")
        by = {x["name"]: x for x in L["by_area"]}
        self.assertEqual((by[self.n1]["days"], by[self.n1]["cost"]), (0.5, 300))
        self.assertEqual((by[self.n2]["days"], by[self.n2]["cost"]), (1.5, 900))   # half a day shared, one day of its own
        self.assertEqual(L["totals"]["register"], 1200)                             # the total is not doubled
        day = [d for d in L["days"] if d["uid"] == w["uid"]][0]
        self.assertEqual(day["areas"], [self.n1, self.n2])
        bill = [l for l in expenses.lines(self.con, "2026-01-01", "2026-12-31")["lines"] if l.get("work_uid") == w["uid"]][0]
        self.assertEqual(bill["amount"], 600)                                       # one labour line in the books

    def test_blocks_can_be_changed_or_cleared_and_must_be_on_the_map(self):
        w = book.add(self.con, "work_days", {"day": "2026-12-01", "person": "A helper", "attrs": {"areas": [self.a1, self.a2]}})
        w = book.update(self.con, "work_days", w["uid"], {"attrs": {"areas": [self.a2]}})
        self.assertEqual((w["area_uid"], book.work_areas(w)), (self.a2, [self.a2]))
        w = book.update(self.con, "work_days", w["uid"], {"attrs": {"areas": []}})
        self.assertIsNone(w["area_uid"])
        with self.assertRaises(ValueError):
            book.add(self.con, "work_days", {"day": "2026-12-01", "person": "A helper", "attrs": {"areas": ["notablock000000"]}})
        old = book.add(self.con, "work_days", {"day": "2026-12-03", "person": "A helper", "area_uid": self.a1})
        self.assertEqual(book.work_areas(old), [self.a1])                           # older days with one block still count

    def test_gender_people_and_fair_pay(self):
        w1 = book.add(self.con, "workers", {"name": "Worker one", "day_wage": 500, "attrs": {"gender": "woman"}})
        w2 = book.add(self.con, "workers", {"name": "Worker two", "day_wage": 700, "attrs": {"gender": "man"}})
        for day, w in (("2026-12-01", w1), ("2026-12-02", w1), ("2026-12-02", w2)):
            book.add(self.con, "work_days", {"day": day, "worker_uid": w["uid"], "task": "weeding"})
        book.add(self.con, "work_days", {"day": "2026-12-03", "person": "Came once", "days": 1, "wage": 400})
        L = farmwork.labour(self.con, "2026-01-01", "2026-12-31")
        g = {x["name"]: x for x in L["by_gender"]}
        self.assertEqual((g["Women"]["days"], g["Men"]["days"], g["Not said"]["days"]), (2, 1, 1))
        self.assertEqual(L["day_pay"], {"Women": 500, "Men": 700})
        one = [w for w in L["workers"] if w["uid"] == w1["uid"]][0]
        self.assertEqual((one["gender"], one["year"]["days"], one["year"]["paid"], one["year"]["last_day"], one["year"]["task"]),
                         ("woman", 2, 1000, "2026-12-02", "weeding"))

    def test_photos_of_the_work_go_into_the_farms_day(self):
        w = book.add(self.con, "workers", {"name": "Worker one", "day_wage": 500})
        d = book.add(self.con, "work_days", {"day": "2026-12-02", "worker_uid": w["uid"], "task": "pruning",
                                             "attrs": {"areas": [self.a1, self.a2]}})
        media = os.path.join(self.tmp.name, "farm.media")
        m = book.add_media(self.con, media, "work_days", d["uid"], "pruned.jpg", b"not really a jpeg")
        L = farmwork.labour(self.con, "2026-01-01", "2026-12-31")
        self.assertEqual([x["uid"] for x in L["days"][0]["media"]], [m["uid"]])
        daybook.fill(self.con, "2026-12-05")
        t = self.con.execute("SELECT text FROM journal WHERE uid=?", (daybook.uid_of("2026-12-02"),)).fetchone()[0]
        self.assertIn("**Work days** Worker one, pruning in %s and %s. 1 photo of the work." % (self.n1, self.n2), t)
        e = journal.entry(self.con, daybook.uid_of("2026-12-02"))
        self.assertEqual([(x["uid"], x["from"]) for x in e["media"]], [(m["uid"], "work")])
        book.remove_media(self.con, m["uid"])                    # a photo taken off the work day leaves the farm's day
        daybook.fill(self.con, "2026-12-05")
        self.assertEqual(journal.entry(self.con, daybook.uid_of("2026-12-02"))["media"], [])

    def test_a_raise_keeps_the_past_and_late_days_pay_what_was_agreed(self):
        w = book.add(self.con, "workers", {"name": "Worker one", "day_wage": 400})
        old = book.add(self.con, "work_days", {"day": "2025-06-10", "worker_uid": w["uid"]})
        self.assertEqual(old["wage"], 400)
        book.update(self.con, "workers", w["uid"], {"day_wage": 500, "attrs": {"rate_from": "2026-01-01"}})
        w2 = book.one(self.con, "workers", w["uid"])
        self.assertEqual(w2["attrs"]["rates"], [{"from": None, "wage": 400.0}, {"from": "2026-01-01", "wage": 500.0}])
        self.assertNotIn("rate_from", w2["attrs"])
        self.assertEqual(book.one(self.con, "work_days", old["uid"])["wage"], 400)          # the past is not rewritten
        late = book.add(self.con, "work_days", {"day": "2025-11-03", "worker_uid": w["uid"], "days": 0.5})
        new = book.add(self.con, "work_days", {"day": "2026-02-03", "worker_uid": w["uid"]})
        self.assertEqual((late["wage"], new["wage"]), (200, 500))                          # typed late: that day's wage
        book.update(self.con, "workers", w["uid"], {"name": "Worker one", "day_wage": 500})  # no change: no new rate
        self.assertEqual(len(book.one(self.con, "workers", w["uid"])["attrs"]["rates"]), 2)
        W = farmwork.wages(self.con)
        one = W["people"][0]
        self.assertEqual([(y["year"], y["days"], y["paid"], y["day_pay"]) for y in one["years"]],
                         [("2025", 1.5, 600, 400), ("2026", 1, 500, 500)])
        self.assertEqual(one["paid_rates"], [{"from": "2025-06-10", "wage": 400}, {"from": "2026-02-03", "wage": 500}])
        self.assertEqual(one["change_pct"], 25)
        self.assertEqual([m["month"] for m in W["months"]], ["2025-06", "2025-11", "2026-02"])

    def test_a_persons_photo_is_their_face(self):
        w = book.add(self.con, "workers", {"name": "Worker one", "day_wage": 500})
        book.add(self.con, "work_days", {"day": "2026-12-02", "worker_uid": w["uid"]})
        L = farmwork.labour(self.con, "2026-01-01", "2026-12-31")
        self.assertIsNone(L["workers"][0]["photo"])                       # none yet: the app draws a face
        media = os.path.join(self.tmp.name, "farm.media")
        m = book.add_media(self.con, media, "workers", w["uid"], "face.jpg", b"not really a jpeg")
        L = farmwork.labour(self.con, "2026-01-01", "2026-12-31")
        self.assertEqual(L["workers"][0]["photo"]["uid"], m["uid"])
        self.assertEqual(farmwork.wages(self.con)["people"][0]["photo"]["uid"], m["uid"])
        self.assertEqual(L["days"][0]["media"], [])                          # their face is not a photo of the work

    def test_a_new_persons_wage_holds_from_the_start(self):
        w = book.add(self.con, "workers", {"name": "Worker two", "day_wage": 650})
        self.assertEqual(w["attrs"]["rates"], [{"from": None, "wage": 650.0}])
        d = book.add(self.con, "work_days", {"day": "2024-03-01", "worker_uid": w["uid"]})
        self.assertEqual(d["wage"], 650)


if __name__ == "__main__":
    unittest.main()
