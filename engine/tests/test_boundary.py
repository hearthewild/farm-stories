"""A farm's boundary from a KML, KMZ or GeoJSON file (Google Earth, Bhuvan, QGIS, a state portal's export), with
small made-up files for the made-up demo farm, Sunbird Hollow. No internet."""
import io
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from farmstories import boundary, schema, shapes
from tests.helpers import CODE, serve

LON, LAT = 75.80, 12.90         # a made-up place


def ring(w=0.002, h=0.0015, lon=LON, lat=LAT, z=False):
    pts = [(lon, lat), (lon + w, lat), (lon + w, lat + h), (lon, lat + h), (lon, lat)]
    return " ".join("%.6f,%.6f%s" % (x, y, ",0" if z else "") for x, y in pts)


def kml(body, ns=True):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<kml%s><Document>%s</Document></kml>'
            % (' xmlns="http://www.opengis.net/kml/2.2"' if ns else "", body)).encode()


def placemark(name, inner):
    return "<Placemark><name>%s</name><description>&lt;b&gt;notes&lt;/b&gt;</description>%s</Placemark>" % (name, inner)


def polygon(outer, holes=()):
    return ("<Polygon><outerBoundaryIs><LinearRing><coordinates>%s</coordinates></LinearRing></outerBoundaryIs>%s</Polygon>"
            % (outer, "".join("<innerBoundaryIs><LinearRing><coordinates>%s</coordinates></LinearRing></innerBoundaryIs>" % h
                              for h in holes)))


def square(lon, lat, d):
    return [[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]


class ReadOutlinesTest(unittest.TestCase):
    def test_kml_polygon_from_google_earth_with_heights_and_a_hole(self):
        data = kml(placemark("Sunbird Hollow", polygon(ring(z=True), [ring(0.0002, 0.0002, LON + 0.0005, LAT + 0.0005)])))
        r = boundary.read_outlines(data, "Sunbird Hollow.kml")
        self.assertEqual(len(r["outlines"]), 1)
        o = r["outlines"][0]
        self.assertEqual(o["name"], "Sunbird Hollow")
        self.assertFalse(o["survey_like"])
        self.assertEqual(o["geometry"]["type"], "Polygon")
        self.assertEqual(len(o["geometry"]["coordinates"]), 1)            # the outer ring only
        self.assertEqual(o["geometry"]["coordinates"][0][0], o["geometry"]["coordinates"][0][-1])
        self.assertTrue(all(len(c) == 2 for c in o["geometry"]["coordinates"][0]))   # heights dropped
        self.assertAlmostEqual(o["area_m2"], 0.002 * 108_500 * 0.0015 * 110_540, delta=600)   # about 3.6 ha
        self.assertTrue(any("holes" in n for n in r["notes"]))

    def test_kml_without_a_namespace_and_a_closed_path(self):
        # Google Earth's "Add path" taken all the way round is a closed LineString, not a polygon
        data = kml(placemark("Walked round", "<LineString><coordinates>%s</coordinates></LineString>" % ring()), ns=False)
        o = boundary.read_outlines(data, "walk.kml")["outlines"][0]
        self.assertEqual(o["name"], "Walked round")
        self.assertGreater(o["area_m2"], 30_000)

    def test_an_open_path_or_a_point_is_not_an_outline(self):
        data = kml(placemark("Gate", "<Point><coordinates>75.8,12.9</coordinates></Point>")
                   + placemark("Path", "<LineString><coordinates>75.8,12.9 75.801,12.9 75.801,12.901</coordinates></LineString>"))
        with self.assertRaisesRegex(ValueError, "no outline"):
            boundary.read_outlines(data, "points.kml")

    def test_kmz_holds_several_outlines_largest_first(self):
        body = placemark("Small", polygon(ring(0.0005, 0.0005))) + placemark("Big", polygon(ring(0.003, 0.002, lon=LON + 0.01)))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("doc.kml", kml(body))
        r = boundary.read_outlines(buf.getvalue(), "export.kmz")
        self.assertEqual([o["name"] for o in r["outlines"]], ["Big", "Small"])

    def test_survey_numbers_in_names_are_flagged(self):
        for name in ("123/4A", "Sy. No. 45", "Survey No 12/1", "Gat 102", "R.S. 88", "Re-Sy 7", "45-2B"):
            self.assertTrue(boundary.looks_like_survey_number(name), name)
        for name in ("Sunbird Hollow", "Mango grove", "Top field", "Pond", None, ""):
            self.assertFalse(boundary.looks_like_survey_number(name), name)
        data = kml(placemark("Sy No 123/4A", polygon(ring())))
        self.assertTrue(boundary.read_outlines(data, "parcel.kml")["outlines"][0]["survey_like"])

    def test_geojson_feature_collection_with_a_multipolygon(self):
        gj = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"Name": "Sunbird Hollow"},
             "geometry": {"type": "MultiPolygon", "coordinates": [[square(LON, LAT, 0.001)], [square(LON + 0.01, LAT, 0.0005)]]}},
            {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [LON, LAT]}}]}
        r = boundary.read_outlines(json.dumps(gj).encode(), "farm.geojson")
        self.assertEqual(len(r["outlines"]), 2)
        self.assertEqual({o["name"] for o in r["outlines"]}, {"Sunbird Hollow"})
        self.assertGreater(r["outlines"][0]["area_m2"], r["outlines"][1]["area_m2"])

    def test_bare_geojson_geometry_with_a_bom_and_wgs84_crs(self):
        gj = {"type": "Polygon", "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
              "coordinates": [square(LON, LAT, 0.001)]}
        r = boundary.read_outlines(b"\xef\xbb\xbf" + json.dumps(gj).encode(), "shape.json")
        self.assertIsNone(r["outlines"][0]["name"])

    def test_a_map_grid_is_refused_in_plain_words(self):
        gj = {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::32643"}},
              "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [square(0, 0, 1)]}}]}
        with self.assertRaisesRegex(ValueError, "WGS 84"):
            boundary.read_outlines(json.dumps(gj).encode(), "utm.geojson")
        utm = {"type": "Polygon", "coordinates": [square(612000, 1426000, 200)]}     # UTM metres with no crs said
        with self.assertRaisesRegex(ValueError, "WGS 84"):
            boundary.read_outlines(json.dumps(utm).encode(), "utm.geojson")

    def test_tiny_and_broken_shapes_are_skipped_and_said(self):
        gj = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": "Field"}, "geometry": {"type": "Polygon", "coordinates": [square(LON, LAT, 0.001)]}},
            {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [square(LON, LAT, 0.000001)]}},
            {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [[[LON, LAT], [LON, LAT]]]}}]}
        r = boundary.read_outlines(json.dumps(gj).encode(), "f.geojson")
        self.assertEqual(len(r["outlines"]), 1)
        self.assertTrue(any("2 shapes" in n for n in r["notes"]))

    def test_unreadable_files(self):
        for data, name in ((b"", "x.kml"), (b"not a map", "x.geojson"), (b"PK\x03\x04broken", "x.kmz"),
                           (b"<kml><Document><Placemark>", "x.kml"), (b"[1, 2]", "x.json")):
            with self.assertRaises(ValueError, msg=name):
                boundary.read_outlines(data, name)

    def test_a_district_sized_outline_is_marked_huge(self):
        gj = {"type": "Polygon", "coordinates": [square(LON, LAT, 0.5)]}
        self.assertTrue(boundary.read_outlines(json.dumps(gj).encode(), "d.geojson")["outlines"][0]["huge"])


class OutlinesRouteTest(unittest.TestCase):
    """The map sends the file; the engine answers with its outlines and keeps nothing until one is saved."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)          # runs last: after the server has stopped
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Sunbird Hollow (demo farm)", "d", "2026-12-11T00:00:00Z")
        con.close()
        self.srv = serve(self.farm, test=self)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def req(self, path, data, ctype="application/octet-stream"):
        r = urllib.request.Request(self.base + path, data=data, method="POST")
        r.add_header("X-Farm-Code", CODE)
        r.add_header("Content-Type", ctype)
        r.add_header("Origin", "tauri://localhost")
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}")

    def count_areas(self):
        con = sqlite3.connect(self.farm)
        try:
            return con.execute("SELECT count(*) FROM areas").fetchone()[0]
        finally:
            con.close()

    def test_read_then_save_as_the_farm_boundary(self):
        st, r = self.req("/map/outlines?name=" + urllib.parse.quote("Sunbird Hollow.kml"),
                         kml(placemark("Sunbird Hollow", polygon(ring()))))
        self.assertEqual(st, 200, r)
        self.assertEqual(r["outlines"][0]["name"], "Sunbird Hollow")
        self.assertEqual(self.count_areas(), 0)                       # reading keeps nothing
        st, s = self.req("/map/shapes", json.dumps({"table": "areas", "layer": "land", "name": "Sunbird Hollow",
                                                    "how": "imported", "geometry": r["outlines"][0]["geometry"]}).encode(),
                         "application/json")
        self.assertEqual(st, 200, s)
        self.assertEqual(s["layer"], "land")
        self.assertEqual(s["attrs"]["how"], "imported")
        self.assertAlmostEqual(s["attrs"]["area_m2"], r["outlines"][0]["area_m2"], delta=1)
        self.assertEqual(self.count_areas(), 1)

    def test_a_bad_file_gets_a_plain_answer(self):
        st, r = self.req("/map/outlines?name=x.geojson", b"hello")
        self.assertEqual(st, 400)
        self.assertIn("KML, KMZ or GeoJSON", r["error"])

    def test_needs_the_farm_code(self):
        r = urllib.request.Request(self.base + "/map/outlines?name=x.kml", data=kml(""), method="POST")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(r)
        self.assertEqual(cm.exception.code, 401)


if __name__ == "__main__":
    unittest.main()
