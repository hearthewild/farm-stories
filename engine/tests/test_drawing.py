"""A surveyor's CAD drawing (DXF) for the farm's boundary: in the surveyor's own grid (placed on the map by the
farmer), in UTM (straight to its place), or in latitude and longitude. Small made-up drawings; no internet."""
import io
import json
import unittest
import urllib.parse

import ezdxf

from farmstories import boundary, drawing, kgis
from tests.test_boundary import OutlinesRouteTest

FARM = (12.90, 75.80)                 # a made-up place (lat, lon)


def dxf(build, units=6):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = units
    build(doc.modelspace())
    s = io.StringIO()
    doc.write(s)
    return s.getvalue().encode()


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


class ReadDrawingTest(unittest.TestCase):
    def test_own_grid_in_metres_comes_back_to_be_placed(self):
        def b(m):
            m.add_lwpolyline(box(1000, 1000, 100, 80), close=True, dxfattribs={"layer": "BOUNDARY"})
            m.add_lwpolyline(box(1010, 1010, 40, 40), close=True, dxfattribs={"layer": "PLOT"})
            m.add_line((1000, 1040), (1100, 1040), dxfattribs={"layer": "ROAD"})
            m.add_lwpolyline(box(1050, 1050, 0.5, 0.5), close=True)     # a symbol: too small
        r = boundary.read_outlines(dxf(b), "survey.dxf", FARM)
        loc = r["local"]
        self.assertEqual([s["name"] for s in loc["shapes"]], ["BOUNDARY", "PLOT"])
        self.assertAlmostEqual(loc["shapes"][0]["area_m2"], 8000, delta=0.5)
        self.assertEqual(loc["shapes"][0]["ring"][0], [0.0, 0.0])        # from the drawing's corner
        self.assertEqual(loc["size_m"], [100.0, 80.0])
        self.assertEqual(len(loc["lines"]), 1)                           # the road, to see while placing
        self.assertEqual(loc["unit"], "metres")

    def test_a_boundary_drawn_as_separate_lines_is_joined(self):
        def b(m):
            pts = box(0, 0, 50, 30)
            for i in range(4):
                a, c = pts[i], pts[(i + 1) % 4]
                m.add_line(c, a) if i == 2 else m.add_line(a, c)          # one drawn backwards
        loc = drawing.read_drawing(dxf(b), None)["local"]
        self.assertEqual(len(loc["shapes"]), 1)
        self.assertAlmostEqual(loc["shapes"][0]["area_m2"], 1500, delta=0.5)
        self.assertEqual(loc["lines"], [])

    def test_feet_and_an_arc_corner(self):
        def b(m):
            m.add_lwpolyline([(0, 0, 0), (100, 0, 1), (100, 100, 0), (0, 100, 0)], format="xyb", close=True)
        loc = drawing.read_drawing(dxf(b, units=2), None)["local"]
        self.assertEqual(loc["unit"], "feet")
        # a square of 100 ft (929 m²) with a half circle of 50 ft radius bulging out of one side (+365 m²)
        self.assertAlmostEqual(loc["shapes"][0]["area_m2"], 929.03 + 364.8, delta=3)

    def test_no_unit_is_taken_as_metres_and_said(self):
        loc = drawing.read_drawing(dxf(lambda m: m.add_circle((5, 5), 20), units=0), None)
        self.assertEqual(loc["local"]["unit"], "metres (assumed)")
        self.assertTrue(any("metres are assumed" in n for n in loc["notes"]))
        self.assertTrue(any("Settings › Location" in n for n in loc["notes"]))

    def test_utm_goes_straight_to_the_farm(self):
        near = kgis.utm43n_to_lonlat(586_050, 1_426_050)[::-1]
        r = boundary.read_outlines(dxf(lambda m: m.add_lwpolyline(box(586_000, 1_426_000, 100, 100), close=True,
                                                                     dxfattribs={"layer": "Boundary"})), "s.dxf", near)
        self.assertEqual(r["crs"], "utm43")
        o = r["outlines"][0]
        self.assertEqual(o["name"], "Boundary")
        self.assertAlmostEqual(o["area_m2"], 10000, delta=20)
        lon, lat = o["geometry"]["coordinates"][0][0]
        self.assertAlmostEqual(lon, kgis.utm43n_to_lonlat(586_000, 1_426_000)[0], places=6)
        self.assertTrue(any("UTM zone 43N" in n for n in r["notes"]))

    def test_utm_in_the_next_zone_is_found(self):
        lon, lat = kgis.utm_to_lonlat(400_050, 1_400_050, 44)
        r = drawing.read_drawing(dxf(lambda m: m.add_lwpolyline(box(400_000, 1_400_000, 100, 100), close=True)),
                                 (lat, lon + 0.1))
        self.assertEqual(r["crs"], "utm44")

    def test_utm_far_from_the_farm_is_placed_by_hand(self):
        r = drawing.read_drawing(dxf(lambda m: m.add_lwpolyline(box(586_000, 2_426_000, 100, 100), close=True)), FARM)
        self.assertIn("local", r)

    def test_latitude_and_longitude_near_the_farm(self):
        r = drawing.read_drawing(dxf(lambda m: m.add_lwpolyline(box(75.80, 12.90, 0.001, 0.001), close=True), 0), FARM)
        self.assertEqual(r["crs"], "degrees")
        self.assertGreater(r["outlines"][0]["area_m2"], 10_000)

    def test_dwg_and_broken_files_get_plain_words(self):
        with self.assertRaisesRegex(ValueError, "ask the surveyor for a DXF"):
            boundary.read_outlines(b"AC1032\x00\x00rest", "plan.dwg")
        with self.assertRaisesRegex(ValueError, "isn't a DXF"):
            boundary.read_outlines(b"hello", "plan.dxf")
        with self.assertRaisesRegex(ValueError, "no closed shape"):
            drawing.read_drawing(dxf(lambda m: m.add_line((0, 0), (10, 0))), None)


class DrawingRouteTest(OutlinesRouteTest):
    def test_a_drawing_in_the_surveyors_grid(self):
        st, r = self.req("/map/outlines?name=" + urllib.parse.quote("Survey plan.dxf"),
                         dxf(lambda m: m.add_lwpolyline(box(0, 0, 60, 40), close=True)))
        self.assertEqual(st, 200, r)
        self.assertAlmostEqual(r["local"]["shapes"][0]["area_m2"], 2400, delta=0.5)
        self.assertEqual(self.count_areas(), 0)


del OutlinesRouteTest                 # imported for its set-up: its own tests run in test_boundary

if __name__ == "__main__":
    unittest.main()
