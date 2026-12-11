"""Karnataka's K-GIS: a survey number's outline, with a made-up K-GIS answering (no internet)."""
import io
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest import mock

from farmstories import kgis, schema
from tests.helpers import CODE, serve

LAT, LON = 12.90, 75.80          # a made-up place in Karnataka
# a made-up square, about 100 m a side, in UTM zone 43 North as K-GIS sends it
E0, N0 = 586_000.0, 1_426_000.0
SQ_UTM = "POLYGON ((%s))" % ", ".join("%f %f" % p for p in [(E0, N0), (E0 + 100, N0), (E0 + 100, N0 + 100), (E0, N0 + 100), (E0, N0)])


def fake(answers, seen=None):
    """A K-GIS that answers by the start of the path."""
    def fetch(url):
        path = url[len(kgis.BASE):]
        if seen is not None:
            seen.append(path)
        for k, v in answers.items():
            if path.startswith(k):
                if isinstance(v, Exception):
                    raise v
                return json.dumps(v).encode()
        raise AssertionError("unexpected call " + path)
    return fetch


RURAL = [{"message": "200", "type": "Rural", "districtName": "Made-up", "talukName": "Sample", "hobliName": "Kasaba",
          "villageCode": "0101010001_1", "villageName": "Sunbird Halli", "surveynum": "12", "LGD_VillageCode": "999001"}]
HIER = [{"message": "Data Available", "villageName": "Sunbird Halli", "kgisvillageid": "4242"}]


class GeometryTest(unittest.TestCase):
    def test_utm_43n_to_degrees(self):
        lon, lat = kgis.utm43n_to_lonlat(500000, 0)            # the zone's middle line on the equator
        self.assertAlmostEqual(lon, 75.0, places=7)
        self.assertAlmostEqual(lat, 0.0, places=7)
        lon, lat = kgis.utm43n_to_lonlat(586_000, 1_426_000)
        self.assertTrue(75.79 < lon < 75.81 and 12.89 < lat < 12.91, (lon, lat))
        # 100 m east is about 0.00092 degrees of longitude at 12.9 N
        lon2, _ = kgis.utm43n_to_lonlat(586_100, 1_426_000)
        self.assertAlmostEqual((lon2 - lon) * 111_320 * 0.9748, 100, delta=1.5)

    def test_wkt_polygon_multipolygon_and_degrees(self):
        r = kgis.wkt_rings(SQ_UTM)
        self.assertEqual(len(r), 1)
        self.assertTrue(all(75 < x < 76 and 12 < y < 13 for x, y in r[0]))
        multi = "MULTIPOLYGON (((75.8 12.9, 75.801 12.9, 75.801 12.901, 75.8 12.9)), ((75.81 12.9, 75.811 12.9, 75.811 12.901, 75.81 12.9), (1 1, 2 2, 3 3)))"
        r = kgis.wkt_rings(multi)
        self.assertEqual([len(x) for x in r], [4, 4])          # holes left out
        self.assertEqual(r[0][0], [75.8, 12.9])
        with self.assertRaises(ValueError):
            kgis.wkt_rings("POINT (75.8 12.9)")

    def test_survey_part(self):
        self.assertEqual(kgis.survey_part("123"), ("123", False))
        self.assertEqual(kgis.survey_part("Sy. No. 123/4A"), ("123", True))
        self.assertEqual(kgis.survey_part(" 045 "), ("45", False))
        for bad in ("", "abc", "1" * 50):
            with self.assertRaises(kgis.KgisError):
                kgis.survey_part(bad)


class FindParcelTest(unittest.TestCase):
    def test_finds_the_outline_through_the_three_calls(self):
        seen = []
        r = kgis.find_parcel(LAT, LON, "12/3B", fake({"getlocationdetails": RURAL, "kgisadminhierarchy": HIER,
                                                       "geomForSurveyNum/4242/12/DD": [{"message": "200", "geom": SQ_UTM}]}, seen))
        self.assertEqual([p.split("?")[0].split("/")[0] for p in seen], ["getlocationdetails", "kgisadminhierarchy", "geomForSurveyNum"])
        self.assertIn("coordinates=12.900000%2C75.800000", seen[0])
        self.assertIn("code=999001", seen[1])
        self.assertEqual(r["survey"], "12")
        self.assertEqual(r["village"]["village"], "Sunbird Halli")
        o = r["outlines"][0]
        self.assertIsNone(o["name"])                            # a survey number is never offered as a name
        self.assertTrue(o["survey_like"])
        self.assertAlmostEqual(o["area_m2"], 10_000, delta=150)
        self.assertTrue(any("whole survey numbers" in n for n in r["notes"]))
        self.assertTrue(any("not for legal use" in n for n in r["notes"]))

    def test_outside_karnataka_is_never_sent(self):
        with self.assertRaisesRegex(kgis.KgisError, "Karnataka only"):
            kgis.find_parcel(10.0, 76.3, "12", fake({}))      # Kerala: nothing asked
        with self.assertRaisesRegex(kgis.KgisError, "Karnataka only"):
            kgis.find_parcel(LAT, LON, "12", fake({"getlocationdetails": [{"message": "204:co ordinates lie outside Karnataka boundary"}]}))

    def test_town_no_village_no_outline(self):
        with self.assertRaisesRegex(kgis.KgisError, "inside a town"):
            kgis.find_parcel(LAT, LON, "12", fake({"getlocationdetails": [{"message": "200", "type": "Urban", "townName": "Sample"}]}))
        with self.assertRaisesRegex(kgis.KgisError, "no map for Sunbird Halli"):
            kgis.find_parcel(LAT, LON, "12", fake({"getlocationdetails": RURAL, "kgisadminhierarchy": [{"message": "No data"}]}))
        with self.assertRaisesRegex(kgis.KgisError, "no outline for survey number 12 in Sunbird Halli"):
            kgis.find_parcel(LAT, LON, "12", fake({"getlocationdetails": RURAL, "kgisadminhierarchy": HIER,
                                                   "geomForSurveyNum": [{"message": "204", "geom": ""}]}))

    def test_cannot_reach(self):
        with self.assertRaises(kgis.KgisError) as cm:
            kgis.find_parcel(LAT, LON, "12", fake({"getlocationdetails": urllib.error.URLError("offline")}))
        self.assertTrue(cm.exception.reach)
        with self.assertRaises(kgis.KgisError) as cm:
            kgis.find_parcel(LAT, LON, "12", lambda url: b"<html>busy</html>")
        self.assertTrue(cm.exception.reach)


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Sunbird Hollow (demo farm)", "d", "2026-12-11T00:00:00Z")
        con.close()
        self.srv = serve(self.farm, test=self)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def req(self, body):
        r = urllib.request.Request(self.base + "/map/kgis", data=json.dumps(body).encode(), method="POST")
        r.add_header("X-Farm-Code", CODE)
        r.add_header("Content-Type", "application/json")
        r.add_header("Origin", "tauri://localhost")
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}")

    def test_no_place_known_sends_nothing(self):
        with mock.patch.object(kgis, "_get") as g:
            st, r = self.req({"survey": "12"})
        self.assertEqual(st, 400)
        self.assertIn("Settings", r["error"])
        g.assert_not_called()

    def test_middle_of_the_map(self):
        answers = fake({"getlocationdetails": RURAL, "kgisadminhierarchy": HIER, "geomForSurveyNum": [{"message": "200", "geom": SQ_UTM}]})
        with mock.patch.object(kgis, "_get", lambda path, fetch=None: json.loads(answers(kgis.BASE + path))):
            st, r = self.req({"survey": "12", "lat": LAT, "lon": LON})
        self.assertEqual(st, 200, r)
        self.assertEqual(r["village"]["village"], "Sunbird Halli")

    def test_unreachable_is_502(self):
        real = urllib.request.urlopen

        def down(req, *a, **k):                 # K-GIS is offline; this test's own requests still go through
            if kgis.BASE in getattr(req, "full_url", str(req)):
                raise urllib.error.URLError("offline")
            return real(req, *a, **k)
        with mock.patch.object(urllib.request, "urlopen", down):
            st, r = self.req({"survey": "12", "lat": LAT, "lon": LON})
        self.assertEqual(st, 502)
        self.assertIn("couldn't be reached", r["error"])


if __name__ == "__main__":
    unittest.main()
