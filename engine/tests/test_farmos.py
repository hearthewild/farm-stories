"""farmOS history into a farm file: plants matched by kind and place, groves by name, records private, run twice safe."""
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories.importers.farmos import import_farmos, wkt_points
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source

T0 = 1561939200  # 2019-07-01 00:00 UTC


def bundle(d):
    os.makedirs(os.path.join(d, "files", "farm"))
    for name, data in (("oak.jpg", b"\xff\xd8 oak"), ("Sale deed.pdf", b"%PDF deed"), ("chart.pdf", b"%PDF chart")):
        with open(os.path.join(d, "files", "farm", name), "wb") as f:
            f.write(data)
    asset = lambda i, t, n, **k: dict({"id": i, "type": t, "name": n, "status": "active", "notes": None, "created": T0,  # noqa: E731
                                       "changed": T0, "is_location": t != "plant", "geometry": None, "parents": [],
                                       "plant_types": [], "images": [], "files": []}, **k)
    log = lambda i, t, n, **k: dict({"id": i, "type": t, "name": n, "status": "done", "notes": None, "timestamp": T0,  # noqa: E731
                                     "created": T0, "is_movement": False, "geometry": None, "assets": [], "locations": [],
                                     "quantities": [], "categories": [], "images": [], "files": []}, **k)
    b = {"format": "farmos-bundle/1", "farmos": "3.x", "terms": {},
         "files": {"1": {"name": "oak.jpg", "path": "farm/oak.jpg", "mime": "image/jpeg"},
                   "2": {"name": "Sale deed.pdf", "path": "farm/Sale deed.pdf", "mime": "application/pdf"},
                   "3": {"name": "chart.pdf", "path": "farm/chart.pdf", "mime": "application/pdf"}},
         "assets": [asset(1, "land", "Home Farm", files=[2]),
                    asset(2, "group", "Mango Grove"),
                    asset(3, "group", "Lantana Grove", geometry="POLYGON ((76.001 12.001, 76.002 12.001, 76.002 12.002, 76.001 12.001))"),
                    asset(4, "plant", "Silver Oak", is_location=False, plant_types=["Tree"]),
                    asset(5, "plant", "Jackfruit", is_location=False, plant_types=["Tree"]),
                    asset(6, "equipment", "Weather station", files=[3])],
         "logs": [log(10, "activity", "Plant Silver Oak Sapling", assets=[4], locations=[2], images=[1],
                      geometry="POINT (76.00502 12.00501)", notes="Got this from Nursery A."),
                  log(11, "activity", "Plant Jackfruit Sapling", assets=[5], locations=[3],
                      geometry="GEOMETRYCOLLECTION (POINT (76.0015 12.0015), POINT (76.0016 12.0015))"),
                  log(12, "activity", "Distribute manure", locations=[2],
                      quantities=[{"measure": "weight", "value": 50.0, "unit": "kg", "label": None, "inventory": None}]),
                  log(13, "observation", "Butterflies by the pond", notes="Many blue tigers.")]}
    with open(os.path.join(d, "farmos.json"), "w") as f:
        json.dump(b, f)


class FarmOSTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        con = sqlite3.connect(self.farm)
        upgrade(con)
        con.close()
        self.b = os.path.join(self.tmp.name, "bundle")
        bundle(self.b)
        self.r = import_farmos(self.farm, self.b)
        self.con = sqlite3.connect(self.farm)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_points(self):
        self.assertEqual(len(wkt_points("GEOMETRYCOLLECTION (POINT (1 2), POINT (3 4))")), 2)
        self.assertEqual(len(wkt_points("POLYGON ((0 0, 1 0, 1 1, 0 0))")), 1)
        self.assertEqual(wkt_points(None), [])

    def test_plants_matched_and_added(self):
        self.assertEqual(self.r["plants_matched"], 1)                      # the oak on the map, 2 m away
        self.assertEqual(self.r["plants_added"], ["Jackfruit", "Jackfruit"])  # one log, two plants
        ev = self.con.execute("SELECT subject_type, attrs FROM events WHERE uid='farmos-log-10'").fetchone()
        self.assertEqual(ev[0], "planting")
        self.assertEqual(json.loads(ev[1])["from"], "Nursery A")
        self.assertEqual(self.r["date_differs"][0]["farmos"], "2019-07-01")
        planted = self.con.execute("SELECT planted_on FROM plantings p JOIN events e ON e.subject_uid=p.uid "
                                   "WHERE e.uid='farmos-log-10'").fetchone()[0]
        self.assertEqual(planted, "2018-06-01")                             # the map's date is never overwritten
        new = self.con.execute("SELECT attrs, area_uid FROM plantings WHERE uid='farmos-planting-11-2'").fetchone()
        self.assertTrue(json.loads(new[0])["check"])
        self.assertEqual(self.con.execute("SELECT name FROM areas WHERE uid=?", (new[1],)).fetchone()[0], "Lantana Grove")

    def test_groves_by_name_and_work(self):
        self.assertIn(["Mango Grove", "Mango Grove"], self.r["areas_matched"])
        ev = self.con.execute("SELECT kind, quantity, unit, subject_type FROM events WHERE uid='farmos-log-12'").fetchone()
        self.assertEqual(ev, ("input_applied", 50.0, "kg", "area"))
        self.assertEqual(self.con.execute("SELECT kind FROM events WHERE uid='farmos-log-13'").fetchone()[0], "observation")

    def test_records_stay_private_and_photos_copied(self):
        land = self.con.execute("SELECT json_extract(attrs,'$.land_record') FROM events WHERE uid='farmos-asset-1-record'").fetchone()[0]
        self.assertEqual(land, 1)
        self.assertEqual(self.r["private_documents"], 1)
        self.assertEqual(self.r["documents"], 2)
        path = self.con.execute("SELECT path FROM media WHERE event_uid='farmos-log-10'").fetchone()[0]
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, path)))

    def test_twice_adds_nothing(self):
        again = import_farmos(self.farm, self.b)
        self.assertEqual(again["events"], 0)
        self.assertEqual(again["plants_added"], [])


if __name__ == "__main__":
    unittest.main()
