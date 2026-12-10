"""Pipelines, zones and valves added on the Watering page: a placeholder on the map, marked, until drawn."""
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import farmwork, shapes
from farmstories.importers.qgis_gpkg import import_gpkg
from tests.test_import import build_source


class PipePlaceholderTest(unittest.TestCase):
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

    def test_each_kind_gets_a_marked_placeholder(self):
        p = farmwork.add_pipe(self.con, {"kind": "pipe", "name": "Tank to the grove", "diameter_mm": 32})
        z = farmwork.add_pipe(self.con, {"kind": "zone", "name": "Grove drip", "valve": "V9", "flow_lph": 400})
        v = farmwork.add_pipe(self.con, {"kind": "valve", "name": "V9"})
        pipe = next(x for x in v["pipes"] if x["uid"] == p["added"])
        self.assertTrue(pipe["placeholder"])
        self.assertEqual(pipe["state"], "planned")
        self.assertEqual(pipe["diameter_mm"], 32)
        zone = next(x for x in v["zones"] if x["uid"] == z["added"])
        self.assertTrue(zone["placeholder"])
        self.assertEqual(zone["valve"], "V9")
        self.assertTrue(any(x["uid"] == v["added"] and x["placeholder"] for x in v["valves"]))

    def test_drawing_it_clears_the_mark(self):
        p = farmwork.add_pipe(self.con, {"kind": "pipe", "name": "Tank to the grove"})
        row = shapes._row(self.con, "lines", p["added"])
        line = row["geometry"]
        moved = {"type": "LineString", "coordinates": [line["coordinates"][0], [line["coordinates"][1][0] + 0.0002, line["coordinates"][1][1]]]}
        shapes.save_shape(self.con, {"uid": p["added"], "table": "lines", "layer": "irrigation_line", "geometry": moved})
        a = json.loads(self.con.execute("SELECT attrs FROM lines WHERE uid=?", (p["added"],)).fetchone()[0])
        self.assertNotIn("placeholder", a)

    def test_a_name_and_a_kind_are_needed(self):
        with self.assertRaises(ValueError):
            farmwork.add_pipe(self.con, {"kind": "pipe"})
        with self.assertRaises(ValueError):
            farmwork.add_pipe(self.con, {"kind": "tap", "name": "x"})


if __name__ == "__main__":
    unittest.main()
