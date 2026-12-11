import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import groves, schema, shapes
from farmstories.gpkg import polygon_contains

LON0, LAT0 = 76.0, 10.0
KX, KY = 111320.0 * 0.98481, 110540.0      # metres per degree near 10° N


def at(x, y):
    """Longitude and latitude of a point x m east and y m north of the farm's corner."""
    return LON0 + x / KX, LAT0 + y / KY


def box(x0, y0, x1, y1):
    return {"type": "Polygon", "coordinates": [[list(at(x0, y0)), list(at(x1, y0)), list(at(x1, y1)), list(at(x0, y1)), list(at(x0, y0))]]}


class GrovesTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.media = os.path.join(d, "farm.media")
        self.con = sqlite3.connect(os.path.join(d, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-11T00:00:00Z")
        shapes.save_shape(self.con, {"uid": "land-0000001", "layer": "land", "geometry": box(0, 0, 300, 200)})
        self.n = 0

    def plant(self, kind, x, y):
        self.n += 1
        lon, lat = at(x, y)
        shapes.plant_here(self.con, {"planting_uid": "p-%09d" % self.n, "species": kind, "lon": lon, "lat": lat, "planted_on": "2026-06-01"})

    def rows(self, kind, x0, y0, nx, ny, step=6):
        for i in range(nx):
            for j in range(ny):
                self.plant(kind, x0 + i * step, y0 + j * step)

    def test_plants_together_make_a_grove_inside_the_boundary_and_out_of_old_groves(self):
        self.rows("mango", 20, 20, 4, 3)                # 12 mangoes, 6 m apart
        self.rows("coconut", 200, 120, 5, 2)            # 10 coconuts in a grove already drawn
        self.plant("neem", 150, 180)                    # one on its own
        shapes.save_shape(self.con, {"uid": "grove-00001", "layer": "grove", "name": "Old coconut grove", "geometry": box(190, 110, 240, 140)})
        shapes.save_shape(self.con, {"uid": "grove-00002", "layer": "grove", "name": "Road", "geometry": box(0, 95, 300, 100)})
        r = groves.suggest(self.con, self.media)
        self.assertEqual(r["terrain"], None)            # no elevation kept: by the plants alone
        self.assertEqual((len(r["groves"]), r["grouped_already"], r["alone"]), (1, 10, 1))
        g = r["groves"][0]
        self.assertEqual((g["name"], g["count"]), ("Mango grove", 12))
        self.assertEqual(sorted(g["plant_uids"]), ["p-%09d" % i for i in range(1, 13)])   # every mango inside its outline
        land = box(0, 0, 300, 200)
        self.assertTrue(all(polygon_contains(land, *c) for c in g["geometry"]["coordinates"][0][:-1]))
        self.assertTrue(500 < g["m2"] < 1200, g["m2"])  # 18 x 12 m of trees with a few metres round them
        # the grove layer holds a road too: only the one called a grove is offered for redoing
        self.assertEqual({(o["name"], o["grove_like"]) for o in r["old_groves"]}, {("Old coconut grove", True), ("Road", False)})

        redo = groves.suggest(self.con, self.media, "plants", ["grove-00001"])
        self.assertEqual(sorted(x["name"] for x in redo["groves"]), ["Coconut grove", "Mango grove"])
        self.assertTrue(next(o for o in redo["old_groves"] if o["uid"] == "grove-00001")["replaced"])

    def test_a_slope_cuts_a_grove_by_height_and_the_land_into_blocks(self):
        # the land rises 1 m in every 5 m northwards: 40 m over the farm
        slope = lambda lon, lat: 900 + (lat - LAT0) * KY / 5
        self.rows("arecanut", 20, 10, 6, 30, step=6)    # 180 m up the slope, all within reach of each other
        shapes.save_shape(self.con, {"uid": "wild-000001", "layer": "wild", "name": "Wild corner", "geometry": box(250, 150, 300, 200)})
        self.rows("honge", 260, 160, 3, 3)              # in the wild patch: left wild
        with mock.patch.object(groves, "heights", return_value=(slope, "drone", groves.BAND_DRONE)):
            r = groves.suggest(self.con, self.media)
            self.assertEqual(len(r["groves"]), 3)       # about three levels, however steep
            self.assertEqual([g["name"].split()[0] for g in sorted(r["groves"], key=lambda g: g["low_m"])], ["Lower", "Middle", "Upper"])
            self.assertTrue(all(g["slope_pct"] == 20.0 and g["faces"] == "south" for g in r["groves"]))
            self.assertFalse(any("Honge" in g["name"] for g in r["groves"]))
            self.assertEqual(r["grouped_already"], 9)
            blocks = groves.suggest(self.con, self.media, "land")
        self.assertEqual([b["name"] for b in blocks["groves"]], ["Lower block", "Middle block", "Upper block"])
        # the blocks don't overlap: each one's middle is in it and in no other
        for b in blocks["groves"]:
            ring = b["geometry"]["coordinates"][0][:-1]
            mid = (sum(c[0] for c in ring) / len(ring), sum(c[1] for c in ring) / len(ring))
            self.assertEqual([o["name"] for o in blocks["groves"] if polygon_contains(o["geometry"], *mid)], [b["name"]])
        self.assertFalse(any(polygon_contains(b["geometry"], *at(275, 175)) for b in blocks["groves"]))   # not over the wild patch

    def test_nothing_to_group_says_why(self):
        self.assertIn("no plants", groves.suggest(self.con, self.media)["why"])
        self.assertIn("elevation", groves.suggest(self.con, self.media, "land")["why"])


if __name__ == "__main__":
    unittest.main()
