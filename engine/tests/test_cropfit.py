"""Soil and water, area by area, and what to grow: water tests, feeding the soil, the SoilGrids reader (no network),
the crop fits and where each number came from."""
import datetime as dt
import json
import os
import re
import sqlite3
import struct
import tempfile
import unittest
import zlib

from farmstories import book, cropfit, planner, soil, soilgrids
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import SCHEMA_VERSION, upgrade
from tests.test_import import build_source

TODAY = dt.date(2026, 12, 10)


def tiff(rows, tiled=True, predictor=2):
    """A small single-band int16 GeoTIFF like SoilGrids sends: 256-pixel tiles (or one strip), deflate, predictor."""
    h, w = len(rows), len(rows[0])
    tw = th = 256 if tiled else None
    if tiled:
        grid = [[(rows[y][x] if y < h and x < w else -32768) for x in range(tw)] for y in range(th)]
    else:
        grid = rows
    data = []
    for row in grid:
        out = list(row)
        if predictor == 2:
            out = [row[0]] + [((row[x] - row[x - 1]) + 32768) % 65536 - 32768 for x in range(1, len(row))]
        data.append(struct.pack("<%dh" % len(out), *out))
    blob = zlib.compress(b"".join(data))
    tags = [(256, 3, 1, w), (257, 3, 1, h), (258, 3, 1, 16), (259, 3, 1, 8), (262, 3, 1, 1), (277, 3, 1, 1),
            (317, 3, 1, predictor), (339, 3, 1, 2)]
    head = 8
    ifd = 2 + 12 * (len(tags) + 3) + 4
    data_at = head + ifd
    if tiled:
        tags += [(322, 3, 1, tw), (323, 3, 1, th), (324, 4, 1, data_at), (325, 4, 1, len(blob))]
        tags = tags[:-1] + [tags[-1]]
    else:
        tags += [(273, 4, 1, data_at), (278, 3, 1, h), (279, 4, 1, len(blob))]
    ifd = 2 + 12 * len(tags) + 4
    data_at = head + ifd
    tags = [(t, ty, c, data_at if t in (273, 324) else v) for t, ty, c, v in tags]
    out = b"II*\0" + struct.pack("<I", head) + struct.pack("<H", len(tags))
    for t, ty, c, v in sorted(tags):
        out += struct.pack("<HHI", t, ty, c) + (struct.pack("<HH", v, 0) if ty == 3 else struct.pack("<I", v))
    return out + struct.pack("<I", 0) + blob


# What the fake SoilGrids answers, in its own units, by property and statistic.
FAKE = {"phh2o": 55, "soc": 120, "nitrogen": 150, "clay": 450, "sand": 300, "cec": 200}


def fake_fetch(url):
    prop = re.search(r"COVERAGEID=([a-z0-9]+)_", url).group(1)
    v = FAKE[prop]
    if "Q0.05" in url:
        v = int(v * 0.7)
    elif "Q0.95" in url:
        v = int(v * 1.3)
    return tiff([[v, v + 2, -32768], [v - 2, v, v]])


class TiffTest(unittest.TestCase):
    def test_tiled_deflate_predictor_signed(self):
        rows = [[57, 58, -5, 60], [300, -32768, 299, 1]]
        got = soilgrids.read_tiff(tiff(rows))
        self.assertEqual(got[0], [57.0, 58.0, -5.0, 60.0])
        self.assertEqual(got[1], [300.0, None, 299.0, 1.0])

    def test_strip_without_predictor(self):
        rows = [[10, 20], [30, 40]]
        self.assertEqual(soilgrids.read_tiff(tiff(rows, tiled=False, predictor=1)), [[10.0, 20.0], [30.0, 40.0]])

    def test_not_a_tiff(self):
        with self.assertRaises(ValueError):
            soilgrids.read_tiff(b"<html>down</html>")

    def test_estimate_units_and_ranges(self):
        e = soilgrids.estimate({"lat": 12.0, "lon": 76.0}, fake_fetch, workers=1)
        v = e["values"]
        self.assertAlmostEqual(v["ph"]["value"], 5.5)
        self.assertEqual(v["ph"]["range90"], [3.8, 7.1])
        self.assertAlmostEqual(v["oc_pct"]["value"], 1.2)
        self.assertAlmostEqual(v["clay"]["value"], 45.0)
        self.assertAlmostEqual(v["silt"]["value"], 25.0)
        self.assertEqual(e["texture"], "clayey")
        self.assertEqual(soilgrids.texture(80, 5), "sandy")
        self.assertEqual(soilgrids.texture(40, 20), "loamy")

    def test_only_the_rounded_square_is_asked_for(self):
        url = soilgrids.coverage_url("phh2o", "0-5cm", "mean", {"lat": 12.34, "lon": 76.12})
        self.assertIn("long%2876.115%2C76.125%29", url)
        self.assertIn("lat%2812.335%2C12.345%29", url)


class CropFitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        upgrade(self.con)
        self.areas = [r for r in self.con.execute("SELECT uid, name, layer FROM areas WHERE deleted_at IS NULL "
                                                  "AND geom IS NOT NULL")
                      if (r[2] or "").lower() not in cropfit.NOT_GROWING]
        # A monsoon farm's normal, as the weather pages keep it (NASA POWER).
        rain = [2, 1, 3, 4, 6, 20, 25, 15, 9, 7, 3, 1]
        temp = [22, 24, 26, 27, 26, 23, 22, 22, 23, 23, 22, 21]
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('wx_area', ?)",
                         (json.dumps({"normal": {"rain_mm_per_day": rain, "t_mean": temp}}),))

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def fit(self, place, name):
        return next(f for f in place["fits"] if f["name"] == name)

    def test_schema_has_the_new_registers(self):
        self.assertEqual(self.con.execute("SELECT value FROM farm_meta WHERE key='schema_version'").fetchone()[0],
                         str(SCHEMA_VERSION))
        for t in ("water_tests", "fertility_inputs"):
            self.assertTrue(self.con.execute("SELECT 1 FROM gpkg_contents WHERE table_name=?", (t,)).fetchone())

    def test_no_numbers_says_so(self):
        a = cropfit.advice(self.con, TODAY)
        farm = a["areas"][0]
        self.assertIsNone(farm["soil"]["source"])
        self.assertIn("Fetch an estimate", farm["soil"]["line"])
        self.assertEqual(a["climate"]["source"], "nasa")
        self.assertIn("not your own", a["climate"]["line"])
        self.assertIn("Get a soil test", " ".join(a["next"]))
        # without soil numbers a crop is judged on the weather alone, and says what is unknown
        self.assertIn("soil pH", self.fit(farm, "Rice")["unknown"])

    def test_estimate_is_marked_everywhere(self):
        e = soilgrids.estimate({"lat": 12.0, "lon": 76.0}, fake_fetch, workers=1)
        soilgrids.save(self.con, soilgrids.place(self.con), e)
        a = cropfit.advice(self.con, TODAY)
        farm = a["areas"][0]
        self.assertEqual(farm["soil"]["source"], "estimate")
        self.assertEqual(farm["trust"], "estimate")
        self.assertIn("not a test of your land", farm["soil"]["line"])
        self.assertIn("pH 3.8 to 7.1", farm["soil"]["line"])
        self.assertIn("phosphorus or potash", farm["soil"]["nutrients_line"])
        ph = next(x for x in self.fit(farm, "Black pepper")["factors"] if x["key"] == "ph")
        self.assertEqual(ph["source"], "estimate")
        self.assertIn("CC BY 4.0", a["estimate_credit"])
        # the estimate is for this place only: a farm that moves loses it
        self.con.execute("UPDATE farm_meta SET value=json_set(value, '$.place.lat', 1.0) WHERE key='soil_estimate'")
        self.assertIsNone(soilgrids.kept(self.con))

    def test_own_test_wins_area_by_area(self):
        e = soilgrids.estimate({"lat": 12.0, "lon": 76.0}, fake_fetch, workers=1)
        soilgrids.save(self.con, soilgrids.place(self.con), e)
        a1 = self.areas[0][0]
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": a1, "ph": 4.6, "oc_pct": 0.3, "n": 80, "p": 5,
                                          "k": 50, "attrs": {"texture": "sandy", "npk_unit": "kg/acre"}})
        a = cropfit.advice(self.con, TODAY)
        mine = next(p for p in a["areas"] if p["uid"] == a1)
        self.assertEqual(mine["soil"]["source"], "test")
        self.assertEqual(mine["trust"], "partly")              # own soil, NASA's weather
        self.assertEqual(mine["soil"]["texture"], "sandy")
        rice = self.fit(mine, "Rice")
        self.assertEqual(rice["status"], "poor")               # sandy soil can't hold standing water
        tex = next(x for x in rice["factors"] if x["key"] == "texture")
        self.assertEqual(tex["source"], "test")
        ph = next(x for x in self.fit(mine, "Chickpea")["factors"] if x["key"] == "ph")
        self.assertEqual(ph["status"], "poor")
        self.assertIn("lime", ph["fix"])
        maize = self.fit(mine, "Maize")
        feed = next(x for x in maize["factors"] if x["key"] == "feed")
        self.assertEqual(feed["status"], "care")
        others = [p for p in a["areas"][1:] if p["uid"] != a1]
        if others:
            self.assertEqual(others[0]["soil"]["source"], "estimate")
        # a farm-wide test (no area) takes over from the estimate for the rest
        book.add(self.con, "soil_tests", {"day": "2026-04-01", "ph": 6.5, "oc_pct": 0.8})
        a = cropfit.advice(self.con, TODAY)
        self.assertEqual(a["areas"][0]["soil"]["source"], "farm_test")
        self.assertEqual(next(p for p in a["areas"] if p["uid"] == a1)["soil"]["source"], "test")
        # the farm test has no texture: the map's is used, and marked as an estimate
        self.assertEqual(a["areas"][0]["soil"]["texture_source"], "estimate")

    def test_feeding_and_water_close_the_loop(self):
        a1 = self.areas[0][0]
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": a1, "ph": 6.0, "oc_pct": 0.3,
                                          "attrs": {"texture": "loamy"}})
        book.add(self.con, "fertility_inputs", {"day": "2026-09-01", "what": "bird droppings", "area_uid": a1,
                                                "notes": "under the jamun perch"})
        book.add(self.con, "fertility_inputs", {"day": "2026-10-01", "what": "compost", "area_uid": a1, "qty": 200, "unit": "kg"})
        book.add(self.con, "fertility_inputs", {"day": "2024-01-01", "what": "manure", "area_uid": a1})   # too long ago
        with self.assertRaises(ValueError):
            book.add(self.con, "fertility_inputs", {"day": "2026-10-01", "what": "magic dust"})
        book.add(self.con, "water_tests", {"day": "2026-05-01", "source": "borewell", "area_uid": a1, "ec": 2.5,
                                           "attrs": {"boron": 1.2}})
        a = cropfit.advice(self.con, TODAY)
        mine = next(p for p in a["areas"] if p["uid"] == a1)
        self.assertEqual(mine["fed_words"], "compost, bird droppings")
        self.assertEqual(mine["water"]["ec"], 2.5)
        onion = self.fit(mine, "Onion")
        w = next(x for x in onion["factors"] if x["key"] == "water")
        self.assertEqual((w["status"], w["source"]), ("poor", "water_test"))
        self.assertIn("bird droppings", next(x for x in self.fit(mine, "Maize")["factors"] if x["key"] == "feed")["fix"])
        wt = soil.water_tests(self.con)["tests"][0]
        self.assertEqual(set(wt["flags"]), {"Salts (EC)", "Boron"})
        # a seasonal crop gets the month to sow it; a legume is marked as feeding the next one
        cow = self.fit(mine, "Cowpea")
        self.assertTrue(cow["sow"] in cropfit.MONTHS and cow["legume"])

    def test_station_takes_over_when_it_has_every_month(self):
        def day(d, rain, t):
            self.con.execute("INSERT INTO events (uid, at, kind, subject_type, attrs, origin, created_at, updated_at, device_uid) "
                             "VALUES (?,?,'weather','farm',?,'station','x','x','x')",
                             ("wx-" + d, d, json.dumps({"how": "measured", "rain_mm": rain, "t_min": t - 5, "t_max": t + 5})))
        d0 = dt.date(2025, 1, 1)
        for i in range(330):
            day((d0 + dt.timedelta(days=i)).isoformat(), 3.0, 24)
        self.assertEqual(cropfit.climate(self.con)["source"], "nasa")
        self.assertIn("10 of the 12 months", cropfit.climate(self.con)["line"])
        for i in range(330, 365):
            day((d0 + dt.timedelta(days=i)).isoformat(), 3.0, 24)
        c = cropfit.climate(self.con)
        self.assertEqual(c["source"], "station")
        self.assertEqual(c["rain_mm"][0], 93)
        self.assertEqual(c["temp_c"][5], 24.0)

    def test_planner_sees_soil_and_fits_but_no_place(self):
        _, ctx = planner.context(self.con)
        fit = ctx["soil_and_crop_fit"]
        self.assertEqual(fit["areas"][0]["area"], "The whole farm")
        self.assertIn("good_fits", fit["areas"][0])
        text = json.dumps(fit)
        self.assertNotIn("lat", text)
        self.assertNotIn("lon", text)
        self.assertIn("soil_and_crop_fit", planner.SYSTEM)

    def test_every_crop_is_well_formed(self):
        for c in cropfit.crops():
            for k in ("ph", "rain_mm", "temp_c"):
                self.assertEqual(c[k], sorted(c[k]), c["name"] + " " + k)
            self.assertTrue(set(c["textures"]) <= {"sandy", "loamy", "clayey"}, c["name"])
            self.assertIn(c["season"], ("perennial", "warm", "cool"))


if __name__ == "__main__":
    unittest.main()
