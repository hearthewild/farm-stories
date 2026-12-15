"""A kind typed on the phone is that kind, not one whose name hides inside it (15 Dec: Himalaya Mulberry became Ber);
Recent changes names the plant and opens it."""
import os
import sqlite3
import tempfile
import unittest

from farmstories import changes, journal, schema, shapes


class KindNamesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.con = sqlite3.connect(os.path.join(self.tmp.name, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test farm", "d", "2026-12-15T00:00:00Z")
        self.ber = journal._species(self.con, "Ber", True, "t")
        self.oak = journal._species(self.con, "Silver Oak", True, "t")

    def test_typed_kind_is_its_own(self):
        mul = journal._species(self.con, "Himalaya Mulberry", True, "t", loose=False)
        self.assertNotEqual(mul, self.ber)
        self.assertEqual(journal._species(self.con, "himalaya mulberry", True, "t", loose=False), mul)

    def test_loose_matches_whole_words_only(self):
        self.assertIsNone(journal._species(self.con, "Himalaya Mulberry", False, "t"))
        self.assertEqual(journal._species(self.con, "two young silver oak", False, "t"), self.oak)
        self.assertEqual(journal._species(self.con, "silver", False, "t"), self.oak)

    def test_phone_plant_keeps_its_kind(self):
        r = shapes.plant_here(self.con, {"planting_uid": "p-0001-aaaa", "species": "Himalaya Mulberry", "lat": 15.5,
                                         "lon": 74.0, "planted_on": "2026-12-15"}, "phone-x")
        kind = self.con.execute("SELECT sp.common_name FROM plantings p JOIN species sp ON sp.uid=p.species_uid "
                                "WHERE p.uid=?", (r["planting_uid"],)).fetchone()[0]
        self.assertEqual(kind, "Himalaya Mulberry")

    def test_recent_changes_names_and_opens_the_plant(self):
        rows = [("spots", "s1", "i", None, '{"uid": "s1", "layer": "plant_spot"}'),
                ("species", "k1", "i", None, '{"uid": "k1", "common_name": "Israel Orange"}'),
                ("plantings", "p1", "i", None, '{"uid": "p1", "label": "Israel Orange", "number": 1, "spot_uid": "s1"}'),
                ("events", "e1", "i", None, '{"uid": "e1", "kind": "planted", "subject_type": "planting", "subject_uid": "p1"}')]
        self.assertEqual(changes.describe(rows), "Added plant “Israel Orange #1”")
        self.assertEqual(changes.target(rows), {"open": "plant", "uid": "p1"})
        self.assertEqual(changes.target([("expenses", "x1", "i", None, '{"what": "Weeding", "kind": "expense"}')]),
                         {"open": "page", "page": "money", "uid": "x1"})
        self.assertEqual(changes.describe([("expenses", "x1", "i", None, '{"what": "Weeding", "kind": "expense"}')]),
                         "Added expense “Weeding”")
        self.assertEqual(changes.target([("areas", "a1", "u", '{"name": "A"}', '{"name": "B"}')]),
                         {"open": "shape", "table": "areas", "uid": "a1"})


if __name__ == "__main__":
    unittest.main()
