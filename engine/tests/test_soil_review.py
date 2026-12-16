"""Soil tests read from a report: a cleared value stays cleared, and ranges are in the same unit as the values."""
import os
import sqlite3
import tempfile
import unittest

from farmstories import book, schema, soil


class SoilReportTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        self.addCleanup(self.con.close)
        schema.create_farm_file(self.con, "Test farm", "d", "2026-12-09T00:00:00Z")
        f = soil.from_reading({"sample": "A", "others": [
            {"name": "Available Nitrogen", "value": 300, "range": "280 - 560"},
            {"name": "Available Potassium", "value": 100, "range": "> 120"}, {"name": "Zinc", "value": 2.5, "range": "> 1"}]})
        attrs = {"values": f.pop("values"), "ranges": f.pop("ranges"), "npk_unit": "kg/ha"}
        self.uid = book.add(self.con, "soil_tests", {"day": "2026-12-01", "attrs": attrs, **f})["uid"]

    def one(self):
        return soil.tests(self.con)["tests"][0]

    def values(self):
        return {v["key"]: v for v in self.one()["values"]}

    def test_ranges_per_hectare_are_turned_with_the_values(self):
        n, k = self.values()["n"], self.values()["k"]
        self.assertEqual((n["value"], n["low"], n["high"], n["status"]), (121.4, 113.31, 226.62, "ok"))
        self.assertEqual((k["low"], k["high"], k["status"]), (48.56, None, "low"))
        self.assertEqual(self.values()["zn"]["low"], 1)                    # ppm is ppm

    def test_the_form_gets_the_reports_own_unit(self):
        t = self.one()
        self.assertEqual((t["npk_unit"], t["npk"]), ("kg/ha", {"n": 300, "p": None, "k": 100}))
        book.update(self.con, "soil_tests", self.uid, {**t["npk"], "attrs": {"npk_unit": t["npk_unit"]}})   # saved as shown
        self.assertEqual(self.values()["n"]["status"], "ok")

    def test_a_cleared_value_stays_cleared(self):
        book.update(self.con, "soil_tests", self.uid, {"attrs": {"zn": None}})
        self.assertNotIn("zn", self.values())
        self.assertIn("Zinc", " ".join(self.one()["missing"]))


if __name__ == "__main__":
    unittest.main()
