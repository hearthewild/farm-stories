import os
import sqlite3
import tempfile
import unittest

from farmstories import schema, shapes


def ring(lon, lat, d):
    return [[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d]]


class ShapesTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")

    def test_walked_area_is_closed_measured_and_editable(self):
        a = shapes.save_shape(self.con, {"uid": "plotA-0001", "layer": "plot", "name": "Top plot", "how": "walked", "accuracy_m": 4,
                                         "geometry": {"type": "Polygon", "coordinates": [ring(76.0, 10.0, 0.001)]}}, "phone")
        self.assertEqual(a["table"], "areas")
        self.assertEqual(a["geometry"]["coordinates"][0][0], a["geometry"]["coordinates"][0][-1])  # ring closed
        self.assertAlmostEqual(a["attrs"]["area_m2"], 12000, delta=400)  # ~110 m x 109 m near 10 N
        self.assertEqual(a["attrs"]["how"], "walked")
        b = shapes.save_shape(self.con, {"uid": "plotA-0001", "name": "Upper plot", "table": "areas"})
        self.assertEqual(b["name"], "Upper plot")
        self.assertEqual(b["layer"], "plot")  # kept
        with self.assertRaises(ValueError):
            shapes.save_shape(self.con, {"layer": "plot", "geometry": {"type": "Polygon", "coordinates": [[[76, 10], [76.001, 10]]]}})
        with self.assertRaises(ValueError):
            shapes.save_shape(self.con, {"layer": "fence", "table": "areas", "geometry": {"type": "LineString", "coordinates": [[76, 10], [76.1, 10]]}})

    def test_plant_here_makes_a_spot_inside_the_right_area_and_repeats_safely(self):
        shapes.save_shape(self.con, {"uid": "land-0000001", "layer": "land", "geometry": {"type": "Polygon", "coordinates": [ring(75.99, 9.99, 0.05)]}})
        shapes.save_shape(self.con, {"uid": "grove-000001", "layer": "grove", "geometry": {"type": "Polygon", "coordinates": [ring(76.0, 10.0, 0.001)]}})
        body = {"planting_uid": "p-000000001", "species": "black pepper", "lat": 10.0005, "lon": 76.0005, "accuracy_m": 3, "planted_on": "2026-06-20"}
        r = shapes.plant_here(self.con, body, "phone")
        self.assertEqual(r["area_uid"], "grove-000001")  # the grove, not the whole farm
        self.assertEqual((r["label"], r["number"]), ("Black Pepper", 1))  # named as the plant list has it; the farm file numbers it
        self.assertTrue(shapes.plant_here(self.con, body, "phone")["repeat"])
        self.assertEqual(self.con.execute("SELECT count(*) FROM plantings").fetchone()[0], 1)
        self.assertEqual(self.con.execute("SELECT kind, at FROM events WHERE subject_uid='p-000000001'").fetchone(), ("planted", "2026-06-20"))
        # a spot with a living plant can't be removed; an empty one can, and a late phone copy doesn't bring it back
        with self.assertRaises(ValueError):
            shapes.remove_shape(self.con, "spots", r["spot_uid"])
        t = shapes.save_shape(self.con, {"uid": "tank-0000001", "layer": "tank", "geometry": {"type": "Point", "coordinates": [76.0002, 10.0002]}})
        self.assertEqual(t["area_uid"], "grove-000001")
        shapes.remove_shape(self.con, "spots", "tank-0000001")
        again = shapes.save_shape(self.con, {"uid": "tank-0000001", "layer": "tank", "geometry": {"type": "Point", "coordinates": [76.0002, 10.0002]}})
        self.assertIsNotNone(again["deleted_at"])

    def test_phone_batch_keeps_good_items_and_says_why_others_were_refused(self):
        r = shapes.take_batch(self.con, {"shapes": [
            {"uid": "fence-000001", "layer": "fence", "geometry": {"type": "LineString", "coordinates": [[76, 10], [76.001, 10]]}},
            {"uid": "bad-00000001", "layer": "path", "geometry": {"type": "LineString", "coordinates": [[76, 10]]}},
        ], "plants": [{"planting_uid": "p-000000002", "species": "", "lat": 10, "lon": 76}]}, "phone")
        self.assertEqual(r["accepted"], ["fence-000001"])
        self.assertIn("bad-00000001", r["refused"])
        self.assertIn("p-000000002", r["refused"])
        f = shapes.save_shape(self.con, {"uid": "fence-000001", "table": "lines"})
        self.assertAlmostEqual(f["attrs"]["length_m"], 109.6, delta=1)


    def test_phone_plant_with_the_desktops_details_and_a_refused_one_leaves_nothing(self):
        ok = {"planting_uid": "p-000000010", "spot_uid": "s-000000010", "species": "jackfruit", "lat": 10.0, "lon": 76.0,
              "accuracy_m": None, "how": "tapped", "source": "A nursery", "height_m": 0.6, "health": "Healthy",
              "nickname": "Big Jack", "planted_on": "2026-12-01"}
        bad = {"planting_uid": "p-000000011", "spot_uid": "s-000000011", "species": "black pepper", "lat": 10.0, "lon": 76.0,
               "support_uid": "no-such-tree-0001", "planted_on": "2026-12-01"}
        r = shapes.take_batch(self.con, {"plants": [ok, bad]}, "phone")
        self.assertEqual(r["accepted"], ["p-000000010"])
        self.assertIn("p-000000011", r["refused"])
        self.assertIsNone(self.con.execute("SELECT 1 FROM spots WHERE uid='s-000000011'").fetchone())  # no spot left behind
        row = self.con.execute("SELECT source, nickname FROM plantings WHERE uid='p-000000010'").fetchone()
        self.assertEqual(row, ("A nursery", "Big Jack"))
        hows = [r[0] for r in self.con.execute("SELECT json_extract(attrs,'$.how') FROM events WHERE subject_uid='p-000000010' AND kind='planted'")]
        self.assertEqual(hows, ["tapped"])
        self.assertEqual(self.con.execute("SELECT json_extract(attrs,'$.height_m') FROM events WHERE subject_uid='p-000000010' AND kind='measured'").fetchone()[0], 0.6)

    def test_phone_puts_a_plant_the_farm_had_with_no_place_on_the_map(self):
        shapes.take_batch(self.con, {"plants": [{"planting_uid": "p-fig-000001", "spot_uid": "s-fig-000001", "species": "fig",
                                                  "lat": 10.0, "lon": 76.0, "planted_on": "2021-06-01"}]}, "phone")
        self.con.execute("UPDATE plantings SET spot_uid=NULL WHERE uid='p-fig-000001'")   # as a farmOS import comes in
        self.con.commit()
        put = {"planting_uid": "p-fig-000001", "place": True, "spot_uid": "s-fig-000002", "species": "fig", "lat": 10.001,
               "lon": 76.001, "how": "tapped", "planted_on": "2026-12-11"}
        r = shapes.take_batch(self.con, {"plants": [put]}, "phone")
        self.assertEqual(r["accepted"], ["p-fig-000001"])
        self.assertEqual(self.con.execute("SELECT spot_uid, planted_on FROM plantings WHERE uid='p-fig-000001'").fetchone(),
                         ("s-fig-000002", "2021-06-01"))   # placed, its own day kept, nothing new made
        self.assertEqual(self.con.execute("SELECT count(*) FROM plantings").fetchone()[0], 1)
        self.assertEqual(shapes.take_batch(self.con, {"plants": [put]}, "phone")["accepted"], ["p-fig-000001"])  # sent again
        self.assertEqual(self.con.execute("SELECT count(*) FROM spots WHERE layer='plant_spot'").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
