"""Certifications: rules as data, checks from the farm's records, prohibited-input questions, the farmer's own marks."""
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import certs as C
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source


class CertsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        self.pgs = self.con.execute("SELECT uid FROM certifications").fetchone()[0]
        self.con.execute("INSERT INTO certifications (uid, standard, name, status, created_at, updated_at, device_uid) "
                         "VALUES ('bees', 'apiculture', 'Apiculture - PGS or Organic', 'Planned', 'x', 'x', 'x')")

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def note(self, uid, at, kind, text):
        self.con.execute("INSERT INTO events (uid, at, kind, subject_type, notes, origin, created_at, updated_at, device_uid) "
                         "VALUES (?,?,?, 'farm', ?, 'manual', 'x', 'x', 'x')", (uid, at, kind, text))

    def item(self, o, cert, key):
        c = next(c for c in o["certs"] if c["uid"] == cert)
        return next(i for i in c["items"] if i["key"] == key)

    def test_standards_matched_by_name(self):
        o = C.overview(self.con)
        self.assertEqual({c["uid"]: c["std"] for c in o["certs"]}, {self.pgs: "pgs-india", "bees": "apiculture"})
        self.assertTrue(all(c["sources"] for c in o["certs"]))

    def test_conversion_counts_months(self):
        C.set_cert(self.con, {"uid": self.pgs, "organic_since": "2024-06-15"})
        it = self.item(C.overview(self.con, today="2026-12-09"), self.pgs, "conversion")
        self.assertEqual((it["status"], it["due"]), ("going", "2027-06-15"))
        self.assertIn("29 of 36 months", it["says"])

    def test_prohibited_inputs_are_questions(self):
        self.note("a", "2026-11-02", "input_applied", "Put 2 bags of urea on the pepper")
        self.note("b", "2026-11-03", "input_applied", "Neem cake and jeevamrutha around the avocados")
        self.note("c", "2026-11-04", "work", "Neighbour sprayed Roundup on his side of the fence")
        f = C.flags(self.con)
        self.assertEqual([(x["uid"], x["word"]) for x in f], [("c", "roundup"), ("a", "urea")])
        it = self.item(C.overview(self.con), self.pgs, "inputs")
        self.assertEqual(it["status"], "warn")
        self.assertNotIn("dap", [x["word"] for x in C.flags(self.con)])  # 'adapted' is not DAP
        self.note("d", "2026-11-05", "work", "We adapted the drip lines")
        self.assertEqual(len(C.flags(self.con)), 2)

    def test_farmer_mark_wins_and_can_be_undone(self):
        C.mark(self.con, {"cert": self.pgs, "key": "group", "status": "done", "evidence": "Group registered 2025"})
        it = self.item(C.overview(self.con), self.pgs, "group")
        self.assertEqual((it["status"], it["mine"], it["evidence"]), ("done", True, "Group registered 2025"))
        C.mark(self.con, {"cert": self.pgs, "key": "group", "status": "auto"})
        self.assertEqual(self.item(C.overview(self.con), self.pgs, "group")["status"], "todo")
        with self.assertRaises(ValueError):
            C.mark(self.con, {"cert": "nope", "key": "group", "status": "done"})


if __name__ == "__main__":
    unittest.main()
