"""farmOS records land on the right things: numbered and lettered areas stay apart."""
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories.importers.farmos import import_farmos
from farmstories.newfarm import new_farm

T0 = 1735732800  # 2025-01-01 12:00 UTC


def asset(i, t, n, **k):
    return dict({"id": i, "type": t, "name": n, "status": "active", "notes": None, "created": T0, "changed": T0,
                 "is_location": t != "plant", "geometry": None, "parents": [], "plant_types": [], "images": [],
                 "files": [], "land_type": None, "now_geometry": None, "now_locations": []}, **k)


def log(i, t, n, **k):
    return dict({"id": i, "type": t, "name": n, "status": "done", "notes": None, "timestamp": T0, "created": T0,
                 "is_movement": False, "geometry": None, "assets": [], "locations": [], "quantities": [],
                 "categories": [], "images": [], "files": []}, **k)


class MappingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        new_farm(self.farm, "Test farm", "Europe/Berlin")
        self.bundle = os.path.join(self.tmp.name, "bundle")
        os.makedirs(self.bundle)

    def tearDown(self):
        self.tmp.cleanup()

    def bring(self, assets, logs):
        with open(os.path.join(self.bundle, "farmos.json"), "w") as f:
            json.dump({"format": "farmos-bundle/1", "farmos": "3.x", "terms": {}, "files": {},
                       "assets": assets, "logs": logs}, f)
        return import_farmos(self.farm, self.bundle)

    def rows(self, sql, *args):
        con = sqlite3.connect(self.farm)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def one(self, sql, *args):
        r = self.rows(sql, *args)
        return r[0] if r else None

    # 1. areas
    def test_numbered_and_lettered_areas_stay_apart(self):
        lands = [asset(1, "land", "Bed 1", land_type="bed"), asset(2, "land", "Bed 2", land_type="bed"),
                 asset(3, "land", "Field A", land_type="field"), asset(4, "land", "Field B", land_type="field"),
                 asset(5, "land", "Kitchen garden", land_type="field"),
                 asset(6, "land", "Kitchen garden north", land_type="field")]
        r = self.bring(lands, [log(10 + i, "activity", "Weeding", locations=[i]) for i in range(1, 7)])
        self.assertEqual(sorted(r["areas_added"]),
                         ["Bed 1", "Bed 2", "Field A", "Field B", "Kitchen garden", "Kitchen garden north"])
        self.assertEqual(r["areas_matched"], [])
        for i in range(1, 7):
            self.assertEqual(self.one("SELECT subject_uid FROM events WHERE uid=?", "farmos-log-%d" % (10 + i))[0],
                             "farmos-asset-%d" % i)

    def test_farm_area_differing_by_a_number_is_not_matched(self):
        con = sqlite3.connect(self.farm)
        for uid, name in (("own-1", "North Bed 1"), ("own-2", "Mango grove")):
            con.execute("INSERT INTO areas (uid, layer, name, created_at, updated_at, device_uid) "
                        "VALUES (?, 'plot', ?, '2025-01-01T00:00:00Z', '2025-01-01T00:00:00Z', 'test')", (uid, name))
        con.commit()
        con.close()
        r = self.bring([asset(1, "land", "North Bed 2", land_type="bed"), asset(2, "group", "Mango Grove"),
                        asset(3, "land", "Mango Grove 2", land_type="field")], [])
        self.assertEqual(r["areas_matched"], [["Mango Grove", "Mango grove"]])        # the same name still matches
        self.assertEqual(sorted(r["areas_added"]), ["Mango Grove 2", "North Bed 2"])


if __name__ == "__main__":
    unittest.main()
