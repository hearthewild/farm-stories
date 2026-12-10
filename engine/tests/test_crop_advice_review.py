"""What to grow, after the review of 11 Dec 2026: a new farm with no numbers, tests reaching areas drawn inside a
same-named area, comparing with the public soil map, the estimate's statuses, the public soil map's waits and errors,
wording, privacy towards the planner, and the crop table's sources. No network: SoilGrids is faked."""
import datetime as dt
import json
import os
import struct
import sqlite3
import tempfile
import unittest

from farmstories import book, cropfit, soilgrids
from farmstories.gpkg import make_blob
from farmstories.newfarm import new_farm
from tests.test_cropfit import fake_fetch, tiff

TODAY = dt.date(2026, 12, 10)
NOW = "2026-12-10T00:00:00Z"


def square(x0, y0, d):
    pts = [(x0, y0), (x0 + d, y0), (x0 + d, y0 + d), (x0, y0 + d), (x0, y0)]
    return make_blob(struct.pack("<BII", 1, 3, 1) + struct.pack("<I", len(pts)) + b"".join(struct.pack("<dd", *p) for p in pts))


class NewFarm(unittest.TestCase):
    """A brand-new farm, as `farmstories new` makes it: no areas, no weather, no soil."""
    NAME = "Test"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = new_farm(os.path.join(self.tmp.name, "farm.gpkg"), self.NAME, "Europe/Berlin")["path"]
        self.path = path
        self.con = sqlite3.connect(path)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def area(self, uid, name, layer, geom=None, attrs="{}"):
        self.con.execute("INSERT INTO areas (uid, layer, name, attrs, geom, created_at, updated_at, device_uid) "
                         "VALUES (?,?,?,?,?,?,?,'x')", (uid, layer, name, attrs, geom, NOW, NOW))

    def nasa(self):
        rain = [2, 1, 3, 4, 6, 20, 25, 15, 9, 7, 3, 1]
        temp = [22, 24, 26, 27, 26, 23, 22, 22, 23, 23, 22, 21]
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('wx_area', ?)",
                         (json.dumps({"normal": {"rain_mm_per_day": rain, "t_mean": temp}}),))

    def station(self):
        """A whole year of the farm's own station: its numbers are the farm's own."""
        d0 = dt.date(2025, 1, 1)
        for i in range(365):
            d = (d0 + dt.timedelta(days=i)).isoformat()
            self.con.execute("INSERT INTO events (uid, at, kind, subject_type, attrs, origin, created_at, updated_at, "
                             "device_uid) VALUES (?,?,'weather','farm',?,'station','x','x','x')",
                             ("wx-" + d, d, json.dumps({"how": "measured", "rain_mm": 6.0, "t_min": 18, "t_max": 30})))

    def locate(self):
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('farm_location', ?)",
                         (json.dumps({"lat": 12.0, "lon": 76.0}),))

    def estimate(self, fetch=fake_fetch):
        self.locate()
        e = soilgrids.estimate({"lat": 12.0, "lon": 76.0}, fetch, workers=1)
        soilgrids.save(self.con, soilgrids.place(self.con), e)

    def fit(self, place, name):
        return next(f for f in place["fits"] if f["name"] == name)


class NoNumbersYetTest(NewFarm):
    """Issue 1: a new farm showed all 51 crops as a "Good fit", estimated from public maps that were never fetched."""

    def test_a_new_farm_judges_no_crop(self):
        a = cropfit.advice(self.con, TODAY)
        farm = a["areas"][0]
        self.assertIsNone(farm["soil"]["source"])
        self.assertIsNone(a["climate"]["source"])
        self.assertEqual({f["status"] for f in farm["fits"]}, {"unknown"})
        self.assertEqual(farm["counts"]["good"], 0)
        self.assertEqual(farm["trust"], "none")
        # nothing was fetched, so nothing speaks of the public map's guess
        self.assertNotIn("guess", " ".join(a["next"]))
        self.assertIn("soil pH", self.fit(farm, "Cowpea")["unknown"])

    def test_weather_alone_still_sorts_the_crops(self):
        self.nasa()
        farm = cropfit.advice(self.con, TODAY)["areas"][0]
        self.assertNotIn("unknown", {f["status"] for f in farm["fits"]})
        self.assertEqual(farm["trust"], "estimate")

    def test_judge_with_nothing_known(self):
        cow = next(c for c in cropfit.crops() if c["name"] == "Cowpea")
        r = cropfit.judge(cow, {"values": {}, "texture": None}, {"rain_mm": None}, None, [])
        self.assertEqual(r["status"], "unknown")


class InsideASameNamedAreaTest(NewFarm):
    """Issue 2: a test filed under a shapeless land record reaches the drawn area of the same name, but not the areas
    drawn inside that one."""

    def test_a_block_inside_the_same_named_plot_uses_the_test(self):
        self.area("record", "Upper", "land", None, '{"land_record": true}')
        self.area("plot", "Upper", "plot", square(76.0, 12.0, 0.01))
        self.area("mango", "Mango block", "grove", square(76.002, 12.002, 0.003))
        self.area("lower", "Lower", "grove", square(76.03, 12.03, 0.003))
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": "record", "ph": 5.2})
        by = {p["uid"]: p for p in cropfit.advice(self.con, TODAY)["areas"]}
        self.assertEqual(by["plot"]["soil"]["values"]["ph"]["value"], 5.2)
        self.assertEqual(by["mango"]["soil"]["source"], "test")
        self.assertEqual(by["mango"]["soil"]["values"]["ph"]["value"], 5.2)
        self.assertEqual(by["mango"]["soil"]["inside"], "Upper")
        self.assertNotEqual(by["lower"]["soil"]["source"], "test")


class CompareSaysWhatItChangesTest(NewFarm):
    """Issue 3: pressing Compare fetched the public soil map, whose texture then went into every card while the badge
    still said "From your own records", the note said "for comparing only", and Undo offered to take it back."""

    def setUp(self):
        super().setUp()
        self.station()
        self.area("field", "Field", "plot", square(76.0, 12.0, 0.01))
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": "field", "ph": 6.5, "oc_pct": 0.9})

    def field(self):
        return next(p for p in cropfit.advice(self.con, TODAY)["areas"] if p["uid"] == "field")

    def test_own_test_and_station_are_own(self):
        self.assertEqual(self.field()["trust"], "own")
        self.assertNotIn("texture_line", self.field()["soil"])

    def test_the_maps_texture_is_said_and_makes_it_partly(self):
        self.estimate()
        a = cropfit.advice(self.con, TODAY)
        f = next(p for p in a["areas"] if p["uid"] == "field")
        self.assertEqual(f["soil"]["texture_source"], "estimate")
        self.assertEqual(f["trust"], "partly")
        self.assertEqual(f["soil"]["texture_line"],
                         "Your test gives no texture, so the public map's is used: clayey (an estimate).")
        self.assertNotIn("never in place", a["compare"]["words"])

    def test_a_test_with_its_own_texture_stays_own(self):
        book.add(self.con, "soil_tests", {"day": "2026-04-01", "area_uid": "field", "ph": 6.5,
                                          "attrs": {"texture": "loamy"}})
        self.estimate()
        f = self.field()
        self.assertEqual((f["trust"], f["soil"]["texture"]), ("own", "loamy"))

    def test_fetching_the_map_is_not_an_undoable_change(self):
        from farmstories import changes as ch
        self.locate()
        self.con.commit()
        e = soilgrids.estimate({"lat": 12.0, "lon": 76.0}, fake_fetch, workers=1)
        ch.schema(self.con)                    # as the server makes it
        w = ch.watch(self.con)
        ch.start("desk", "test")
        try:
            ch.arm(self.con, ch.trigger_sql(w))
            soilgrids.save(self.con, soilgrids.place(self.con), e)
        finally:
            ch.stop()
        self.assertEqual(self.con.execute("SELECT count(*) FROM change_rows WHERE tbl='farm_meta'").fetchone()[0], 0)


class EstimateStatusTest(NewFarm):
    """Issue 4: the estimate's organic carbon tile always said "good": its values had no status, though judge()
    counts an estimate under 0.5 % as low."""

    def test_low_organic_carbon_on_the_map_is_low(self):
        def poor_fetch(url):                     # 0.3 % organic carbon, the rest as usual
            return tiff([[30, 30], [30, 30]]) if "COVERAGEID=soc_" in url else fake_fetch(url)
        self.nasa()
        self.estimate(poor_fetch)
        farm = cropfit.advice(self.con, TODAY)["areas"][0]
        oc = farm["soil"]["values"]["oc_pct"]
        self.assertAlmostEqual(oc["value"], 0.3)
        self.assertEqual(oc["status"], "low")
        feed = next(x for x in self.fit(farm, "Maize")["factors"] if x["key"] == "feed")
        self.assertEqual(feed["said"].lower().count("organic carbon"), 1)

    def test_enough_organic_carbon_on_the_map_is_ok(self):
        self.estimate()
        oc = cropfit.advice(self.con, TODAY)["areas"][0]["soil"]["values"]["oc_pct"]
        self.assertAlmostEqual(oc["value"], 1.2)
        self.assertEqual(oc["status"], "ok")


class CardRowsTest(NewFarm):
    """Issue 5: a card row is its label and what was said, shown whole: "Soil pH 5.9 · likes 6–7.5", never
    "Soil pH pH 5.9", and nothing after a ";" is lost."""

    def test_rows_read_whole_and_once(self):
        self.nasa()
        self.area("field", "Field", "plot", square(76.0, 12.0, 0.01))
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": "field", "ph": 5.9,
                                          "attrs": {"texture": "sandy"}})
        f = next(p for p in cropfit.advice(self.con, TODAY)["areas"] if p["uid"] == "field")
        maize = next(c for c in cropfit.crops() if c["name"] == "Maize")
        rows = {x["key"]: "%s %s" % (x["label"], x["said"]) for x in self.fit(f, "Maize")["factors"]}
        self.assertEqual(rows["ph"], "Soil pH 5.9 · likes %g–%g" % (maize["ph"][1], maize["ph"][2]))
        for row in rows.values():
            self.assertNotIn(";", row)
            self.assertNotIn("pH pH", row)
        self.assertIn("· likes", rows["texture"])
        self.assertIn("· likes", rows["rain"])
        self.assertIn("· likes", rows["warmth"])


class PublicSoilMapWaitsTest(NewFarm):
    """Issue 6: 26 requests, two at a time, each allowed 90 s and a retry, with no overall limit; errors that read
    "SoilGrids could not be reached (URLError)"; and an unused refresh()."""

    def test_the_estimate_stops_at_its_deadline(self):
        import time

        def slow(url):
            time.sleep(0.3)
            return fake_fetch(url)
        t0 = time.monotonic()
        with self.assertRaises(soilgrids.TooSlow) as cm:
            soilgrids.estimate({"lat": 12.0, "lon": 76.0}, slow, workers=2, deadline_s=0.5)
        self.assertLess(time.monotonic() - t0, 2.0)          # 26 requests would take about 4 s
        self.assertEqual(str(cm.exception), soilgrids.SLOW)
        self.assertNotIn("SoilGrids", soilgrids.SLOW)

    def test_one_request_timing_out_is_not_the_deadline(self):
        def stuck(url):
            raise TimeoutError("timed out")       # a socket's own timeout, well before the 4 minutes
        with self.assertRaises(OSError) as cm:
            soilgrids.estimate({"lat": 12.0, "lon": 76.0}, stuck, workers=1)
        self.assertNotIsInstance(cm.exception, soilgrids.TooSlow)

    def test_errors_are_plain(self):
        self.assertEqual(soilgrids.UNREACHABLE,
                         "The public soil map could not be reached. Check this computer is online and try again.")
        self.assertEqual(soilgrids.NO_PLACE,
                         "The farm has no location yet. Set it in Settings › Location, or draw the farm on the map.")
        with self.assertRaises(ValueError) as cm:
            soilgrids.save(self.con, {"lat": 12.0, "lon": 76.0}, {"values": {}})
        self.assertNotIn("SoilGrids", str(cm.exception))
        self.assertFalse(hasattr(soilgrids, "refresh"))       # nothing called it

    def test_the_route_says_so_plainly(self):
        import threading
        import urllib.error
        import urllib.request
        from unittest import mock
        from farmstories.sync import make_server
        self.con.commit()
        srv = make_server(self.path, "1234-5678-9012", "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def post():
            r = urllib.request.Request("http://127.0.0.1:%d/soil/estimate" % srv.server_address[1], data=b"{}",
                                       method="POST")
            for k, v in (("X-Farm-Code", "1234-5678-9012"), ("Content-Type", "application/json"),
                         ("Origin", "tauri://localhost")):
                r.add_header(k, v)
            try:
                with urllib.request.urlopen(r) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as ex:
                return ex.code, json.loads(ex.read() or b"{}")
        try:
            self.assertEqual(post(), (400, {"error": soilgrids.NO_PLACE}))
            self.locate()
            self.con.commit()
            with mock.patch("farmstories.soilgrids.estimate", side_effect=OSError("URLError")):
                self.assertEqual(post(), (502, {"error": soilgrids.UNREACHABLE}))
            with mock.patch("farmstories.soilgrids.estimate", side_effect=TimeoutError("timed out")):
                self.assertEqual(post(), (502, {"error": soilgrids.UNREACHABLE}))
            with mock.patch("farmstories.soilgrids.estimate", side_effect=soilgrids.TooSlow(soilgrids.SLOW)):
                self.assertEqual(post(), (504, {"error": soilgrids.SLOW}))
        finally:
            srv.shutdown()
            srv.server_close()


class WordingTest(NewFarm):
    """Issue 8: the smaller wording."""

    def setUp(self):
        super().setUp()
        self.nasa()
        self.area("field", "Field", "plot", square(76.0, 12.0, 0.01))

    def field(self):
        a = cropfit.advice(self.con, TODAY)
        return a, next(p for p in a["areas"] if p["uid"] == "field")

    def test_lower_case_mid_sentence_and_the_last_12_months(self):
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": "field", "ph": 6.5, "p": 4, "oc_pct": 0.2})
        book.add(self.con, "fertility_inputs", {"day": "2026-10-01", "what": "compost", "area_uid": "field"})
        _, f = self.field()
        feed = next(x for x in self.fit(f, "Maize")["factors"] if x["key"] == "feed")
        self.assertIn("phosphorus (P₂O₅)", feed["said"])
        self.assertIn("organic carbon", feed["said"])
        self.assertNotIn("Phosphorus", feed["said"])
        self.assertIn("in the last 12 months", feed["fix"])
        self.assertNotIn("this year", feed["fix"])
        from farmstories import planner
        fit = planner.context(self.con)[1]["soil_and_crop_fit"]
        self.assertIn("fed_last_12_months", fit["areas"][0])
        self.assertNotIn("fed_this_year", json.dumps(fit))

    def test_the_last_test_day_is_left_to_the_app(self):
        book.add(self.con, "soil_tests", {"day": "2025-03-14", "area_uid": "field", "ph": 6.5})
        a, _ = self.field()
        dated = [n for n in a["next"] if isinstance(n, dict)]
        self.assertEqual(len(dated), 1)
        self.assertEqual(dated[0]["day"], "2025-03-14")
        self.assertIn("{day}", dated[0]["text"])
        self.assertNotIn("2025-03-14", " ".join(n["text"] if isinstance(n, dict) else n for n in a["next"]))

    def test_rows_carry_their_numbers(self):
        """So the app formats "2,322 mm" in a row as it does on the tile."""
        _, f = self.field()
        rain = next(x for x in self.fit(f, "Coconut")["factors"] if x["key"] == "rain")
        coconut = next(c for c in cropfit.crops() if c["name"] == "Coconut")
        self.assertEqual(rain["n"]["value"], sum(cropfit.climate(self.con)["rain_mm"]))
        self.assertEqual((rain["n"]["lo"], rain["n"]["hi"], rain["n"]["unit"]),
                         (coconut["rain_mm"][1], coconut["rain_mm"][2], "mm"))
        self.assertEqual(rain["n"]["when"], "in a year")
        warm = next(x for x in self.fit(f, "Coconut")["factors"] if x["key"] == "warmth")
        self.assertEqual(warm["n"]["unit"], "°C")

    def test_the_estimate_line(self):
        self.estimate()
        _, f = self.field()
        self.assertTrue(f["soil"]["line"].startswith("There is no soil test for this area"), f["soil"]["line"])
        self.assertNotIn("SoilGrids", f["soil"]["line"] + f["soil"]["nutrients_line"])


class PlannerPrivacyTest(NewFarm):
    """Issue 9: land-record names and the farm's own name reached the AI planner through soil_and_crop_fit (the area
    labels of land records, and soil_from words naming where a test is filed)."""
    NAME = "Madeup Farm"

    def test_no_land_record_or_farm_name_reaches_the_planner(self):
        from farmstories import planner
        self.nasa()
        self.area("rec", "Survey 99-1 Madeupvillage", "land", None, '{"land_record": true}')
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": "rec", "ph": 5.4})
        self.area("edge", "Madeup Farm", "boundary", square(76.0, 12.0, 0.01))
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": "edge", "ph": 6.1})
        self.area("north", "North field", "plot", square(76.002, 12.002, 0.003))
        # what cropfit itself shows the farmer still names them
        by = {p["uid"]: p for p in cropfit.advice(self.con, TODAY)["areas"]}
        self.assertIn("rec", by)
        self.assertIn("Madeup Farm", by["north"]["soil"]["words"])
        text = json.dumps(planner.context(self.con)[1], ensure_ascii=False).lower()
        for secret in ("survey 99-1", "madeupvillage", "madeup farm"):
            self.assertNotIn(secret, text)
        fit = planner.context(self.con)[1]["soil_and_crop_fit"]
        north = next(a for a in fit["areas"] if a["area"] == "North field")
        self.assertEqual(north["soil_from"], "test_of_area_around")
        self.assertEqual(north["soil"]["ph"], 6.1)


class UnitsTest(NewFarm):
    """Issue 11: the app writes each row in the units chosen in Settings, so every row with a number sends it."""

    def test_every_numbered_row_sends_its_numbers(self):
        self.nasa()
        self.area("field", "Field", "plot", square(76.0, 12.0, 0.01))
        book.add(self.con, "soil_tests", {"day": "2026-03-01", "area_uid": "field", "ph": 6.5, "ec": 1.2,
                                          "attrs": {"texture": "loamy"}})
        book.add(self.con, "water_tests", {"day": "2026-05-01", "source": "borewell", "area_uid": "field", "ec": 0.9})
        f = next(p for p in cropfit.advice(self.con, TODAY)["areas"] if p["uid"] == "field")
        units = {"ph": "", "rain": "mm", "warmth": "°C", "salt": "dS/m", "water": "dS/m", "cold": "°C"}
        seen = set()
        for fit in f["fits"]:
            for x in fit["factors"]:
                if x["key"] in units:
                    self.assertEqual(x["n"]["unit"], units[x["key"]], x)
                    self.assertIsInstance(x["n"]["value"], (int, float))
                    seen.add(x["key"])
                else:
                    self.assertNotIn("n", x)
        self.assertTrue({"ph", "rain", "warmth", "salt", "water"} <= seen)


if __name__ == "__main__":
    unittest.main()
