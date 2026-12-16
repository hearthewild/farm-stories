import datetime as dt
import io
import json
import math
import os
import sqlite3
import struct
import tempfile
import unittest
import zipfile
import zlib

from farmstories import schema, terrain, water

TODAY = dt.date(2026, 12, 9)
SQ = [[77.0, 12.0], [77.0003, 12.0], [77.0003, 12.0003], [77.0, 12.0003], [77.0, 12.0]]   # about 33 m a side


def png(w, h, rgb_of):
    rows = b"".join(b"\x00" + b"".join(bytes(rgb_of(x, y)) for x in range(w)) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class WaterTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")

    def test_capacity_rules(self):
        cap = lambda k, a, g=None: water.capacity(k, a, g)[0]  # noqa: E731
        self.assertEqual(cap("tank", {"capacity_liters": 8000}), 8000)
        self.assertAlmostEqual(cap("well", {"diameter_m": 2, "water_depth_m": 3}), math.pi * 3 * 1000)
        self.assertAlmostEqual(cap("pond", {"depth_m": 2, "area_m2": 100}), 100 * 2 * 0.6 * 1000)
        self.assertAlmostEqual(cap("swale", {"length_m": 30, "width_m": 1.5, "depth_m": 0.5}), 30 * 1.5 * 0.5 * 2 / 3 * 1000)
        self.assertAlmostEqual(cap("check_dam", {"length_m": 6, "height_m": 0.5, "bed_slope_pct": 5}), 6 * 0.5 * 10 / 3 * 1000)
        self.assertIsNone(cap("pond", {}, None))
        a = water.area_m2({"type": "Polygon", "coordinates": [SQ]})
        self.assertTrue(1000 < a < 1200, a)

    def test_works_states_and_readings(self):
        self.assertEqual(water.save_work(self.con, {"kind": "tank", "geometry": {"type": "Point", "coordinates": [77, 12]},
                                                    "capacity_liters": 5000, "state": "built"})["capacity_l"], 5000)
        p = water.save_work(self.con, {"kind": "pond", "geometry": {"type": "Polygon", "coordinates": [SQ]}, "depth_m": 1.5})
        self.assertEqual(p["state"], "planned")
        s = water.summary(self.con, TODAY)
        self.assertEqual(s["storage"]["built_l"], 5000)
        self.assertGreater(s["storage"]["planned_l"], 900000)
        p = water.save_work(self.con, {"uid": p["uid"], "state": "built"})
        self.assertEqual((p["state"], p["built_on"]), ("built", dt.date.today().isoformat()))
        r = water.add_reading(self.con, p["uid"], {"metric": "water_level_m", "value": 0.75, "at": "2026-12-01"})
        self.assertEqual(r["readings"][0]["value"], 0.75)
        w = water.summary(self.con, TODAY)["watering"]
        self.assertIn("50% full", w["store_notes"][0])
        with self.assertRaises(ValueError):
            water.save_work(self.con, {"kind": "volcano", "geometry": {"type": "Point", "coordinates": [77, 12]}})
        with self.assertRaises(ValueError):
            water.save_work(self.con, {"uid": p["uid"], "depth_m": -1})
        water.remove_work(self.con, p["uid"])
        self.assertEqual(len(water.works(self.con)), 1)

    def test_runoff_curve_number(self):
        self.assertEqual(water.runoff_mm(10, 73), 0.0)                     # small rain soaks in
        self.assertGreater(water.runoff_mm(100, 87), water.runoff_mm(100, 70))   # bare land sheds more

    def test_kml_contours_in_feet(self):
        kml = ('<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
               '<Placemark><name>3728</name><LineString><coordinates>77.1,12.1,0 77.2,12.2,0</coordinates></LineString></Placemark>'
               '<Placemark><ExtendedData><Data name="elevation"><value>3730</value></Data></ExtendedData>'
               '<Polygon><outerBoundaryIs><LinearRing><coordinates>77.1,12.1 77.2,12.1 77.2,12.2 77.1,12.1</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>'
               '</Document></kml>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("doc.kml", kml)
        gj = water.kml_contours(buf.getvalue(), "Farm 2ft.kmz")
        self.assertEqual((gj["meta"]["lines"], gj["meta"]["unit"], gj["meta"]["interval"]), (2, "ft", 2.0))
        self.assertAlmostEqual(gj["features"][0]["properties"]["elev_m"], 1136.3, 1)


    def test_a_name_with_ft_inside_a_word_is_not_feet(self):
        kml = (b"<kml><Placemark><name>900</name><LineString><coordinates>77,12 77.1,12.1</coordinates></LineString>"
               b"</Placemark></kml>")
        unit = lambda name: water.kml_contours(kml, name)["meta"]["unit"]  # noqa: E731
        self.assertEqual([unit(n) for n in ("Draft.kml", "after the swale.kml", "Contours.kml")], ["m"] * 3)
        self.assertEqual([unit(n) for n in ("contours_ft.kml", "Survey 5ft.kml", "in feet.kml", "FT.kml")], ["ft"] * 4)

    def test_pump_hours_are_kept_and_nought_is_nought(self):
        at = {"kind": "borewell", "geometry": {"type": "Point", "coordinates": [77, 12]}, "state": "built", "yield_lph": 1000}
        w = water.save_work(self.con, dict(at, pump_hours=6))
        self.assertEqual(w["attrs"]["pump_hours"], 6)
        inflow = lambda: self.season([x for x in water.works(self.con)])["inflow_l_day"]  # noqa: E731
        self.assertEqual(inflow(), 6000)
        water.save_work(self.con, {"uid": w["uid"], "pump_hours": 0})
        self.assertEqual(inflow(), 0)
        water.save_work(self.con, {"uid": w["uid"], "pump_hours": None})
        self.assertEqual(inflow(), 2000)                                   # not known: 2 hours

    def season(self, ws):
        """Dry from October to May, 5 mm of evaporation a day; June's rains end it."""
        return water._watering(self.con, ws, water.settings(self.con), TODAY, [5.0] * 12, "made up",
                               [0, 0, 0, 0, 0, 6, 6, 6, 6, 0, 0, 0])

    def test_short_is_all_that_is_missing_before_the_rains(self):
        self.con.execute("INSERT INTO plantings (uid, planted_on, status, count, created_at, updated_at) "
                         "VALUES ('p', '2026-06-01', 'alive', 500, 'x', 'x')")
        store = lambda l, **k: [dict({"kind": "tank", "state": "built", "capacity_l": l, "readings": {}, "attrs": {},  # noqa: E731
                                      "name": "t", "area_m2": None}, **k)]
        s = self.season(store(20000))
        days = (dt.date(2027, 6, 1) - TODAY).days
        self.assertEqual(s["rains_month"], 6)
        self.assertLess(s["lasts_days"], 60)
        self.assertEqual(s["enough_until"], s["runs_out_on"])
        self.assertAlmostEqual(s["need_until_rains_l"], s["need_l_day_now"] * days, delta=days)
        self.assertAlmostEqual(s["short_l"], s["need_until_rains_l"] - 20000, delta=2)
        plenty = self.season(store(10 ** 7))
        self.assertEqual((plenty["lasts_days"], plenty["short_l"], plenty["enough_until"]), (None, 0, "2027-06-01"))
        dry = self.season(store(20000, kind="pond", area_m2=100))          # an empty pond loses nothing more to the sun
        self.assertLess(dry["pond_evap_l"], 20000)
        self.assertGreater(dry["short_l"], s["short_l"])


class TerrainTest(unittest.TestCase):
    def test_png_decoding(self):
        w, h, rgb = terrain.png_rgb(png(3, 2, lambda x, y: (128, x, y)))
        self.assertEqual((w, h, rgb[:6]), (3, 2, bytes([128, 0, 0, 128, 1, 0])))

    def test_valley_flow_catchment_and_level_line(self):
        # A valley running south: the ground rises 1 m a cell east and west of the middle column, and falls to the south.
        def rgb(x, y):
            e = 1000 + abs(x - 128) * 1.0 + (255 - y) * 0.5
            v = e + 32768
            return (int(v // 256), int(v % 256), int((v * 256) % 256))
        tile = png(256, 256, rgb)
        calls = []
        def fetch(url):
            calls.append(url)
            return tile
        lon, lat = 75.8, 12.9
        g = terrain.load_grid(lon, lat, tempfile.mkdtemp(), fetch)
        self.assertEqual(len(calls), 9)
        land = terrain.Land(g)
        c, r = g.cr(lon, lat)
        mid_c = int(c) - int(c) % 256 + 128
        lo, la = g.lonlat(mid_c, int(r))
        cat = land.catchment(lo, la)
        self.assertGreater(cat["ha"], 1)                         # the valley gathers water from upstream
        side = land.catchment(*g.lonlat(mid_c + 60, int(r)))
        self.assertGreater(cat["ha"], side["ha"])                 # the valley floor gathers more than the hillside
        ln = land.level_line(*g.lonlat(mid_c + 20, int(r)), length_m=40)
        es = [g.at(x, y) for x, y in ln["coordinates"]]
        self.assertLess(max(es) - min(es), 0.2)                   # a level line stays level
        st = land.streams((lo - 0.001, la - 0.001, lo + 0.001, la + 0.001))
        self.assertTrue(st["features"])


if __name__ == "__main__":
    unittest.main()
