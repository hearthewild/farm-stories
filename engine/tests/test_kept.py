"""FarmSync.kept: heavy read-only answers are kept until the farm file changes."""
import os
import sqlite3
import tempfile
import unittest

from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.sync import FarmSync
from tests.test_import import build_source

calls = []


def count_people(con, extra=0):
    calls.append(1)
    return con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] + extra


class KeptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.sync = FarmSync(self.farm)
        calls.clear()

    def tearDown(self):
        self.sync.stop()
        self.tmp.cleanup()

    def test_kept_until_the_file_changes(self):
        a = self.sync.kept(count_people)
        self.assertEqual(self.sync.kept(count_people), a)
        self.assertEqual(len(calls), 1, "a second ask is answered from what was kept")
        self.sync.kept(count_people, 5)
        self.assertEqual(len(calls), 2, "different arguments are a different answer")
        con = sqlite3.connect(self.farm)
        con.execute("CREATE TABLE kept_probe (x)")
        con.commit()
        con.close()
        b = self.sync.kept(count_people)
        self.assertEqual(len(calls), 3, "a change to the farm is worked out again")
        self.assertEqual(b, a + 1)


if __name__ == "__main__":
    unittest.main()
