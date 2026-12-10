"""Records made on the phone and sent at sync: sending one again (a retried sync) never makes a second; photos can
come as a smaller copy."""
import os
import sqlite3
import tempfile
import unittest

from farmstories import book, expenses, smallphoto, tasks
from farmstories.importers.qgis_gpkg import import_gpkg
from tests.test_import import build_source

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


class PhoneRecordsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.con = sqlite3.connect(self.farm)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_a_work_day_sent_twice_is_kept_once(self):
        body = {"uid": "phone-wd-0001", "day": "2026-12-03", "person": "A helper", "days": 1, "wage": 500, "task": "weeding"}
        a = book.add(self.con, "work_days", body, "phone-1")
        b = book.add(self.con, "work_days", body, "phone-1")
        self.assertEqual(a["uid"], b["uid"])
        n = self.con.execute("SELECT COUNT(*) FROM work_days WHERE uid='phone-wd-0001'").fetchone()[0]
        self.assertEqual(n, 1)
        # its pay line is made once too
        paid = self.con.execute("SELECT COUNT(*) FROM expenses WHERE deleted_at IS NULL AND attrs LIKE '%phone-wd-0001%'").fetchone()[0]
        self.assertLessEqual(paid, 1)

    def test_a_harvest_sent_twice_is_kept_once(self):
        body = {"uid": "phone-hl-0001", "day": "2026-12-03", "crop": "Pepper", "weight_kg": 2}
        book.add(self.con, "harvest_lots", body)
        book.add(self.con, "harvest_lots", body)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM harvest_lots WHERE uid='phone-hl-0001'").fetchone()[0], 1)

    def test_a_bad_record_id_is_refused(self):
        with self.assertRaises(ValueError):
            book.add(self.con, "work_days", {"uid": "x'; drop", "day": "2026-12-03", "person": "A helper"})

    def test_an_expense_keeps_the_phones_id_and_is_kept_once(self):
        body = {"uid": "phone-ex-0001", "day": "2026-12-03", "kind": "expense", "amount": 250, "currency": "INR",
                "category": "Tools", "what": "A sickle"}
        a = expenses.add(self.con, body)
        b = expenses.add(self.con, body)
        self.assertEqual(a["uid"], "phone-ex-0001")
        self.assertEqual(b["uid"], "phone-ex-0001")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM expenses WHERE uid='phone-ex-0001'").fetchone()[0], 1)

    def test_a_repeating_task_ticked_twice_comes_back_once(self):
        t = tasks.add(self.con, {"title": "Check the drip lines", "due": "2026-12-01", "repeat": "weekly"})
        a = tasks.done(self.con, t["uid"])
        b = tasks.done(self.con, t["uid"])
        self.assertEqual(a["next"]["uid"], b["next"]["uid"])
        n = self.con.execute("SELECT COUNT(*) FROM tasks WHERE title='Check the drip lines' AND deleted_at IS NULL").fetchone()[0]
        self.assertEqual(n, 2)

    def test_a_small_photo_or_the_full_one(self):
        media = os.path.join(self.tmp.name, "media")
        os.makedirs(media)
        name = "abc123.jpg"
        if not HAVE_PIL:
            with open(os.path.join(media, name), "wb") as f:
                f.write(b"not really a jpeg")
            self.assertIsNone(smallphoto.small(media, name, 480))     # no Pillow: the full photo is sent
            return
        from PIL import Image
        Image.new("RGB", (2000, 1500), (40, 120, 60)).save(os.path.join(media, name), "JPEG")
        out = smallphoto.small(media, name, 480)
        self.assertTrue(out and os.path.isfile(out))
        with Image.open(out) as im:
            self.assertEqual(im.width, 480)
        self.assertEqual(smallphoto.small(media, name, 500), out)     # snapped to 480 and made once
        self.assertIsNone(smallphoto.small(media, "../x.jpg", 480))


if __name__ == "__main__":
    unittest.main()
