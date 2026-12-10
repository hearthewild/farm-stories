import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import history, schema, seasons, weather

TODAY = dt.date(2026, 12, 9)


class SeasonsTest(unittest.TestCase):
    """Three made-up years: dry to mid-May, then 8 mm a day; plantings each 1 July."""

    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        kept = {"place": {"lat": 10.0, "lon": 76.0}, "start": "2023-01-01", "fetched_at": TODAY.isoformat(), "rain": [], "tmax": [], "tmin": []}
        d = dt.date(2023, 1, 1)
        while d < TODAY:
            wet = (5, 16) <= (d.month, d.day) <= (11, 30)
            kept["rain"].append(8.0 if wet else 0.0)
            kept["tmax"].append(31.0)
            kept["tmin"].append(19.0)
            d += dt.timedelta(days=1)
        self.con.execute("INSERT INTO farm_meta VALUES ('wx_history', ?)", (json.dumps(kept),))
        self.con.commit()
        self.p = mock.patch.object(weather, "_place", return_value={"lat": 10.0, "lon": 76.0})
        self.p.start()
        self.addCleanup(self.p.stop)
        self.plantings = mock.patch.object(seasons, "_plantings", return_value=[dt.date(y, 7, 1) for y in (2023, 2024, 2025) for _ in range(4)])
        self.plantings.start()
        self.addCleanup(self.plantings.stop)

    def test_finds_the_rains_and_a_late_planting(self):
        s = seasons.insight(self.con, TODAY)
        self.assertEqual([o["on"][5:] for o in s["onset"]], ["05-16"] * 4)
        self.assertEqual(s["usual_onset_label"], "16 May")
        self.assertEqual(s["best_from_label"], "16 May")
        self.assertEqual(s["usual_planting_label"], "1 Jul")
        self.assertIn("46 days after the rains usually begin", s["findings"][2])
        self.assertIn("46 more days of moist soil", s["findings"][2])

    def test_suggests_before_the_next_rains(self):
        keys = [x["key"] for x in seasons.suggestions(self.con, TODAY)]
        self.assertEqual(keys, ["season:2027:pits", "season:2027:saplings", "season:2027:plant"])

    def test_without_nasa_there_is_nothing_to_say(self):
        history.set_use_online(self.con, False)
        self.assertEqual(seasons.insight(self.con, TODAY)["findings"], [])


if __name__ == "__main__":
    unittest.main()
