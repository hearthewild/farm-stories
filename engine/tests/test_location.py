import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import location, schema, sightings, weather


class LocationTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")

    def test_ways_of_writing_it(self):
        self.assertEqual(location.parse("10.5, 76.25"), (10.5, 76.25))
        self.assertEqual(location.parse("10.5 N 76.25 E"), (10.5, 76.25))
        self.assertEqual(location.parse("10°30'0\"N 76°15'0\"E"), (10.5, 76.25))
        self.assertEqual(location.parse("10°30'S 76°15'W"), (-10.5, -76.25))
        self.assertEqual(location.parse("https://www.google.com/maps/place/x/@10.5,76.25,15z"), (10.5, 76.25))
        self.assertEqual(location.parse("https://www.openstreetmap.org/?mlat=10.5&mlon=76.25#map=15"), (10.5, 76.25))
        for bad in ("", "near the river", "100, 76"):
            with self.assertRaises(ValueError):
                location.parse(bad)

    def test_typed_wins_and_old_place_data_goes(self):
        self.assertEqual(location.get(self.con)["source"], None)
        self.con.execute("INSERT INTO farm_meta VALUES ('wx_area', '{}'), ('wx_history', '{}'), ('wx_online', '\"1\"')")
        r = location.save(self.con, {"text": "10.5, 76.25", "alt_m": "900"})
        self.assertEqual((r["source"], r["lat"], r["alt_m"], r.get("refetch")), ("typed", 10.5, 900, True))
        self.assertEqual(sightings.farm_centre(self.con), (76.25, 10.5))
        self.assertEqual(weather._place(self.con), {"lat": 10.5, "lon": 76.25})
        keys = {k for (k,) in self.con.execute("SELECT key FROM farm_meta")}
        self.assertNotIn("wx_area", keys)
        self.assertIn("wx_online", keys)                      # the farmer's own choices stay
        self.con.execute("INSERT INTO farm_meta VALUES ('wx_area', '{}')")
        self.assertFalse(location.save(self.con, {"lat": 10.501, "lon": 76.25}).get("refetch"))   # a few metres: keep
        with self.assertRaises(ValueError):
            location.save(self.con, {"text": "10.5, 76.25", "alt_m": "high"})
        self.assertEqual(location.save(self.con, {"clear": True})["source"], None)


if __name__ == "__main__":
    unittest.main()
