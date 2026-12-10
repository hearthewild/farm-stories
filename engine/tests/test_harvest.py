"""Rainwater harvesting: the day-by-day tank, the first flush, and tank sizing."""
import datetime as dt
import unittest

from farmstories import harvest as h


def year(rains, y=2025):
    """A year of days with rain only on the given (month, day): mm days."""
    d0 = dt.date(y, 1, 1)
    days = [((d0 + dt.timedelta(i)).isoformat(), 0.0) for i in range(365)]
    for (m, d), mm in rains.items():
        i = (dt.date(y, m, d) - d0).days
        days[i] = (days[i][0], mm)
    return days


class HarvestTest(unittest.TestCase):
    def test_first_flush_and_overflow(self):
        days = [("2025-06-01", 11.0), ("2025-06-02", 10.0)]
        r = h.simulate(days, area_m2=100, coeff=0.9, tank_l=1500, use_l_day=0)
        # day 1: (11 - 1 mm flush) × 100 × 0.9 = 900 L; day 2 (no flush, rained yesterday): 900 L, only 600 fits
        self.assertEqual(r["caught_l"], 1500)
        self.assertEqual(r["overflow_l"], 300)

    def test_use_drains_the_tank_and_counts_short_days(self):
        days = [("2025-06-01", 21.0)] + [("2025-06-%02d" % d, 0.0) for d in range(2, 11)]
        r = h.simulate(days, area_m2=10, coeff=1.0, tank_l=10000, use_l_day=50)
        # 200 L caught: covers 4 days of 50 L, the rest are short
        self.assertEqual(r["used_l"], 200)
        self.assertEqual(r["covered_pct"], 40.0)

    def test_sizing_and_a_roof_too_small(self):
        rains = {(m, 10): 60.0 for m in (6, 7, 8, 9, 10)}          # 300 mm in the rains, nothing else
        days = year(rains) + year(rains, 2026)
        r = h.calculate(days, area_m2=200, surface="metal", tank_l=5000, use_l_day=100)
        sizes = {s["target"]: s["tank_l"] for s in r["sizes"]}
        self.assertTrue(sizes[80])
        self.assertLessEqual(sizes[80], sizes[90] or 10 ** 9)
        self.assertEqual(r["steady_l_day"], round(300 * 200 * 0.9 / 365))
        self.assertEqual(len(r["years"]), 2)
        self.assertEqual(r["monthly"][5]["rain_mm"], 60)
        big = h.calculate(days, area_m2=20, surface="metal", tank_l=5000, use_l_day=1000)
        self.assertIsNone(big["sizes"][-1]["tank_l"])            # no tank can make a small roof cover that much
        with self.assertRaises(ValueError):
            h.calculate(days, area_m2=20, surface="gold", tank_l=1, use_l_day=1)
        with self.assertRaises(ValueError):
            h.calculate(days[:10], area_m2=20, surface="metal", tank_l=1, use_l_day=1)

    def test_parts_and_first_flush(self):
        rains = {(m, 10): 60.0 for m in (6, 7, 8, 9, 10)}
        days = year(rains) + year(rains, 2026)
        one = h.calculate(days, area_m2=100, surface="tile", tank_l=5000, use_l_day=50)
        two = h.calculate(days, 0, "metal", 5000, 50, parts=[{"name": "Tiles", "m2": 80, "surface": "tile"},
                                                             {"name": "Pergola", "m2": 20, "surface": "glass"}])
        self.assertEqual(two["area_m2"], 100)
        self.assertAlmostEqual(two["coeff"], (80 * 0.75 + 20 * 0.9) / 100, places=3)
        self.assertGreater(two["could_catch_year_l"], one["could_catch_year_l"])
        self.assertEqual(len(two["parts"]), 2)
        with self.assertRaises(ValueError):
            h.calculate(days, 0, "metal", 1, 1, parts=[{"m2": 5, "surface": "gold"}])
        f = h.flushed([("2025-06-01", 5.0), ("2025-06-02", 4.0), ("2025-06-03", 0.0), ("2025-06-04", 0.0),
                       ("2025-06-05", 0.0), ("2025-06-06", 3.0)])
        self.assertEqual([mm for _, mm in f], [4.0, 4.0, 0.0, 0.0, 0.0, 2.0])

    def test_roof_info(self):
        from farmstories import water
        mapped = water.roof_info({}, 50.0)
        self.assertEqual(mapped["parts"][0]["from"], "map")
        self.assertEqual(mapped["shed_m2"], 40.0)                    # material not set: taken as 0.80
        self.assertFalse(mapped["material_set"])
        self.assertEqual(water.roof_info({"roof_surface": "metal"}, 50.0)["shed_m2"], 45.0)
        measured = water.roof_info({"roof_parts": [{"name": "Tiles", "m2": 100, "surface": "tile"}, {"m2": 0, "surface": "tile"}],
                                    "roof_same_as": "x"}, 120.0)
        self.assertEqual(measured["roof_m2"], 100)                   # the drawing wins over the map; empty parts dropped
        self.assertEqual(measured["same_as"], "x")


if __name__ == "__main__":
    unittest.main()
