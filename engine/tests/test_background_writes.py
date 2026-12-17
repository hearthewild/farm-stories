"""The background jobs read for seconds on a big farm: no save waits for them, and nothing saved meanwhile is lost
(FarmSync.write_late, write_if_needed). And the indexes an older farm file gets when it is opened."""
import os
import shutil
import sqlite3
import tempfile
import unittest

from farmstories import homecopy as hc, schema
from farmstories.sync import FarmSync


class BackgroundWriteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.farm = os.path.join(self.dir, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Test", "d", "2026-12-09T00:00:00Z")
        con.execute("INSERT INTO farm_meta VALUES ('n', '1')")
        con.commit()
        con.close()
        self.fs = FarmSync(self.farm)
        self.addCleanup(self.fs.close)

    def n(self):
        return self.fs.read(lambda c: c.execute("SELECT value FROM farm_meta WHERE key='n'").fetchone()[0])

    def job(self, meanwhile=lambda: None):
        def add_one(con):
            self.ran += 1
            had = int(con.execute("SELECT value FROM farm_meta WHERE key='n'").fetchone()[0])
            if self.ran == 1:
                self.free = self.fs.lock.acquire(timeout=1)
                if self.free:
                    self.fs.lock.release()
                meanwhile()
            con.execute("UPDATE farm_meta SET value=? WHERE key='n'", (str(had + 1),))
            con.commit()
            return had + 1
        self.ran = 0
        return add_one

    def save(self):
        self.fs.write(lambda c: (c.execute("UPDATE farm_meta SET value='10' WHERE key='n'"), c.commit()))

    def test_the_lock_is_free_while_it_reads(self):
        self.assertEqual(self.fs.write_late(self.job()), 2)
        self.assertEqual((self.ran, self.free, self.n(), self.fs.lock.locked()), (1, True, "2", False))

    def test_a_save_meanwhile_is_not_written_over(self):
        self.assertEqual(self.fs.write_late(self.job(self.save)), 11)   # started again from what was saved
        self.assertEqual((self.ran, self.n(), self.fs.lock.locked()), (2, "11", False))

    def test_a_fault_leaves_nothing_half_written(self):
        def bad(con):
            con.execute("UPDATE farm_meta SET value='99' WHERE key='n'")
            raise ValueError("no")
        with self.assertRaises(ValueError):
            self.fs.write_late(bad)
        self.assertEqual((self.n(), self.fs.lock.locked()), ("1", False))

    def test_without_the_write_ahead_log_a_save_and_the_job_do_not_wait_for_each_other(self):
        con = sqlite3.connect(self.farm)
        self.assertEqual(con.execute("PRAGMA journal_mode=DELETE").fetchone()[0], "delete")
        con.close()
        self.assertEqual(self.fs.write_late(self.job()), 2)
        self.assertEqual((self.ran, self.free), (1, False))   # its lock first, so no save is half way meanwhile

    def test_a_job_with_nothing_to_write_never_takes_the_lock(self):
        with self.fs.lock:
            self.assertEqual(self.fs.write_if_needed(lambda c: c.execute("SELECT 5").fetchone()[0]), 5)
        self.assertEqual(self.fs.write_if_needed(self.job(self.save)), 11)
        self.assertEqual((self.ran, self.n()), (2, "11"))

    def test_an_older_farm_gets_the_indexes(self):
        con = sqlite3.connect(self.farm)
        self.addCleanup(con.close)
        have = lambda: {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}   # noqa: E731
        new = {"ix_plantings_support", "ix_events_weather"}
        self.assertLessEqual(new, have())
        for x in new:
            con.execute("DROP INDEX " + x)
        con.commit()
        self.assertFalse(schema.upgrade(con))
        self.assertLessEqual(new, have())

    def test_a_farm_that_can_only_be_read_still_opens(self):
        con = sqlite3.connect(self.farm)
        for x in ("ix_plantings_support", "ix_events_weather"):
            con.execute("DROP INDEX " + x)
        con.commit()
        con.close()
        con = sqlite3.connect("file:%s?mode=ro" % self.farm, uri=True)
        self.addCleanup(con.close)
        self.assertFalse(schema.upgrade(con))


class OutboxTest(unittest.TestCase):
    def test_the_list_leaves_the_photos_on_the_disk(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        box = hc.Outbox(os.path.join(d, "outbox.sqlite"))
        a = box.add("PUT", "/sync/media/x.jpg", {}, b"photo", "A photo")
        box.failed(box.add("POST", "/journal", {}, b"{}", "Journal"), "no")
        self.assertEqual(set(box.items()[0]), {"id", "at", "method", "path", "state", "error", "label"})
        self.assertEqual((box.waiting(), box.failed_count(), box.one(a)["body"], box.one("none")), (1, 1, b"photo", None))


if __name__ == "__main__":
    unittest.main()
