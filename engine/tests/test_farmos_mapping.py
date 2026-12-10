"""farmOS records land on the right things: numbered and lettered areas stay apart, species match by whole name, a
log's type decides before its name, every plant of a planting log is planted, and a second run finishes what the first
began (one plant, to-dos ticked off)."""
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

    # 2. species
    def species_of(self, planting):
        return self.one("SELECT s.common_name FROM plantings p JOIN species s ON s.uid=p.species_uid WHERE p.uid=?",
                        planting)[0]

    def test_species_by_whole_name_not_by_part_of_one(self):
        kinds = ["Melon", "Watermelon", "Pea", "Peach", "Bean", "Soybean", "Pepper", "Bell pepper", "Rose", "Rosemary"]
        r = self.bring([asset(i, "plant", k, plant_types=[k]) for i, k in enumerate(kinds, 1)], [])
        self.assertEqual(sorted(r["species_added"]), sorted(kinds))
        for i, k in enumerate(kinds, 1):
            self.assertEqual(self.species_of("farmos-planting-asset-%d" % i), k)

    def test_species_same_name_or_same_words(self):
        con = sqlite3.connect(self.farm)
        for uid, common in (("sp-mango", "Mango"), ("sp-pepper", "Black Pepper"), ("sp-ramphal", "Ramphal")):
            con.execute("INSERT INTO species (uid, common_name, created_at, updated_at, device_uid) "
                        "VALUES (?, ?, '2025-01-01T00:00:00Z', '2025-01-01T00:00:00Z', 'test')", (uid, common))
        con.commit()
        con.close()
        r = self.bring([asset(1, "plant", "Mango tree 1", plant_types=["Tree"]),       # the form says nothing: its name
                        asset(2, "plant", "By the well", plant_types=["Pepper, black"]),
                        asset(3, "plant", "Ram Phal", plant_types=["Tree"])], [])
        self.assertEqual(r["species_added"], [])
        self.assertEqual([self.species_of("farmos-planting-asset-%d" % i) for i in (1, 2, 3)],
                         ["Mango", "Black Pepper", "Ramphal"])

    # 3. a log's type before its name
    def test_a_log_named_plant_is_what_its_type_says(self):
        r = self.bring([asset(1, "plant", "Kale", plant_types=["Kale"])],
                       [log(10, "seeding", "Seed kale", assets=[1]),
                        log(11, "observation", "Plant health check", assets=[1], timestamp=T0 + 86400 * 30),
                        log(12, "input", "Plant feed (fish emulsion)", assets=[1], timestamp=T0 + 86400 * 40),
                        log(13, "activity", "Plant the hedge")])                   # an activity still goes by its name
        self.assertEqual(self.rows("SELECT p.uid FROM plantings p JOIN species s ON s.uid=p.species_uid "
                                   "WHERE s.common_name='Kale'"), [("farmos-planting-10",)])
        self.assertEqual(self.rows("SELECT uid FROM events WHERE kind='planted' ORDER BY uid"),
                         [("farmos-log-10",), ("farmos-log-13",)])
        self.assertEqual(self.one("SELECT kind, subject_type, subject_uid FROM events WHERE uid='farmos-log-11'"),
                         ("observation", "planting", "farmos-planting-10"))
        self.assertEqual(self.one("SELECT kind, subject_type, subject_uid FROM events WHERE uid='farmos-log-12'"),
                         ("input_applied", "planting", "farmos-planting-10"))
        self.assertEqual(r["plants_added"], ["Kale", "the hedge"])

    # 4. every plant a planting log names
    def test_a_planting_log_with_two_plants_plants_both(self):
        assets = [asset(1, "plant", "Kale", plant_types=["Kale"]), asset(2, "plant", "Chard", plant_types=["Chard"])]
        logs = [log(10, "seeding", "Seed kale and chard", assets=[1, 2]),
                log(11, "harvest", "Harvest chard", assets=[2], timestamp=T0 + 86400 * 60,
                    quantities=[{"measure": "weight", "value": 2.0, "unit": "kg", "label": None, "inventory": None}])]
        r = self.bring(assets, logs)
        self.assertEqual(sorted(r["plants_added"]), ["Chard", "Kale"])
        kale = self.one("SELECT uid, planted_on FROM plantings WHERE species_uid='farmos-species-kale'")
        chard = self.one("SELECT uid, planted_on FROM plantings WHERE species_uid='farmos-species-chard'")
        self.assertEqual(kale, ("farmos-planting-10", "2025-01-01"))      # the first keeps the uid it always had
        self.assertIsNotNone(chard)
        self.assertEqual(chard[1], "2025-01-01")                         # planted the day the seeding log says
        self.assertEqual(self.one("SELECT planting_uid FROM harvest_lots WHERE uid='farmos-log-11'")[0], chard[0])
        again = self.bring(assets, logs)
        self.assertEqual((again["plants_added"], again["events"], again["harvests"]), ([], 0, 0))

    # 5. a second run finishes what the first began
    def test_a_plant_farmos_plants_later_stays_one_plant(self):
        kg = [{"measure": "weight", "value": 3.0, "unit": "kg", "label": None, "inventory": None}]
        tomato = asset(7, "plant", "Tomato", plant_types=["Tomato"])
        first = [log(40, "harvest", "Harvest tomato", assets=[7], quantities=kg)]
        self.bring([tomato], first)                               # no planting log yet: a plant with no date
        self.assertEqual(self.rows("SELECT uid, planted_on FROM plantings"), [("farmos-planting-asset-7", None)])
        later = first + [log(31, "transplanting", "Transplant tomato", assets=[7], timestamp=T0 - 86400 * 30),
                         log(41, "harvest", "Harvest tomato", assets=[7], timestamp=T0 + 86400 * 20, quantities=kg)]
        r = self.bring([tomato], later)
        self.assertEqual(r["plants_added"], [])
        self.assertEqual(self.rows("SELECT uid, planted_on FROM plantings"), [("farmos-planting-asset-7", "2024-12-02")])
        self.assertEqual(self.one("SELECT kind, subject_uid FROM events WHERE uid='farmos-log-31'"),
                         ("planted", "farmos-planting-asset-7"))
        self.assertEqual(self.rows("SELECT uid, planting_uid FROM harvest_lots ORDER BY uid"),
                         [("farmos-log-40", "farmos-planting-asset-7"), ("farmos-log-41", "farmos-planting-asset-7")])
        again = self.bring([tomato], later)
        self.assertEqual((again["plants_added"], again["events"]), ([], 0))
        self.assertEqual(self.one("SELECT count(*) FROM plantings")[0], 1)

    def test_a_todo_done_in_farmos_is_done_here(self):
        fence = log(50, "activity", "Mend the fence", status="pending", timestamp=T0 + 86400 * 10)
        self.bring([], [fence])
        self.assertEqual(self.rows("SELECT status FROM tasks WHERE json_extract(attrs,'$.farmos_log')=50"), [("open",)])
        self.bring([], [dict(fence, status="done")])
        task = self.one("SELECT status, done_at, json_extract(attrs,'$.record_uid') FROM tasks "
                        "WHERE json_extract(attrs,'$.farmos_log')=50")
        self.assertEqual(task[0], "done")
        self.assertIsNotNone(task[1])
        self.assertEqual(task[2], "farmos-log-50")                       # its diary line is farmOS's own record
        self.assertEqual(self.rows("SELECT uid FROM events WHERE deleted_at IS NULL AND notes LIKE 'Mend the fence%'"),
                         [("farmos-log-50",)])                         # once, not twice
        again = self.bring([], [dict(fence, status="done")])
        self.assertEqual(again["events"], 0)
        self.assertEqual(self.rows("SELECT status FROM tasks"), [("done",)])


if __name__ == "__main__":
    unittest.main()
