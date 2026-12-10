"""A harvest from particular plants: which plants, their photos, the harvest by plant, and the plant's own story."""
import os
import sqlite3
import tempfile
import unittest

from farmstories import book, export, farmwork
from farmstories.importers.qgis_gpkg import import_gpkg
from tests.test_import import build_source


class HarvestPlantsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.con = sqlite3.connect(self.farm)
        # two plants of kinds that may be named (the test farm's threatened tree never shows in plantings.json)
        ok = "deleted_at IS NULL AND species_uid NOT IN (SELECT uid FROM species WHERE sensitive=1)"
        self.p1, self.area = self.con.execute(
            "SELECT uid, area_uid FROM plantings WHERE %s ORDER BY uid LIMIT 1" % ok).fetchone()
        self.p2 = self.con.execute("SELECT uid FROM plantings WHERE %s AND uid != ? ORDER BY uid LIMIT 1" % ok,
                                   (self.p1,)).fetchone()[0]

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_one_plant_fills_its_place_and_is_the_planting(self):
        lot = book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "weight_kg": 3,
                                                  "attrs": {"plants": [self.p1]}})
        self.assertEqual(lot["planting_uid"], self.p1)
        self.assertEqual(lot["area_uid"], self.area)
        self.assertEqual(book.lot_plants(lot), [self.p1])

    def test_several_plants_share_the_lot_in_the_harvest_by_plant(self):
        book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "weight_kg": 4,
                                            "attrs": {"plants": [self.p1, self.p2]}})
        book.add(self.con, "harvest_lots", {"day": "2026-12-05", "crop": "Pepper", "weight_kg": 1,
                                            "attrs": {"plants": [self.p1]}})
        h = farmwork.harvests(self.con, "2026-01-01", "2026-12-31")
        two = [l for l in h["lots"] if l["day"] == "2026-12-01"][0]
        self.assertIsNone(two["planting_uid"])
        self.assertEqual([p["uid"] for p in two["plants"]], [self.p1, self.p2])
        by = {g["uid"]: g for g in h["by_plant"]}
        self.assertEqual((by[self.p1]["kg"], by[self.p1]["lots"], by[self.p1]["last"]), (3.0, 2, "2026-12-05"))
        self.assertEqual(by[self.p2]["kg"], 2.0)
        self.assertEqual(h["by_plant"][0]["uid"], self.p1)

    def test_wet_and_dry_weight(self):
        # the schema gives a new farm file both weights; a lot of pepper dries, a lot of avocado doesn't
        wet = book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "weight_kg": 3})
        book.add(self.con, "harvest_lots", {"day": "2026-12-02", "crop": "Avocado", "weight_kg": 5})
        h = farmwork.harvests(self.con, "2026-01-01", "2026-12-31")
        self.assertEqual(([l["code"] for l in h["drying"]["lots"]], h["drying"]["kg"], h["drying"]["kept"], h["total_dry_kg"]),
                         ([wet["code"]], 3.0, [], 0))
        with self.assertRaises(ValueError):          # heavier when dry than when picked
            book.update(self.con, "harvest_lots", wet["uid"], {"dry_kg": 3.5})
        with self.assertRaises(ValueError):          # dried before it was picked
            book.update(self.con, "harvest_lots", wet["uid"], {"dry_kg": 1, "dried_on": "2026-11-30"})
        lot = book.update(self.con, "harvest_lots", wet["uid"], {"dry_kg": 1.05, "dried_on": "2026-12-09"})
        self.assertEqual((lot["dry_kg"], lot["dried_on"], lot["weight_kg"]), (1.05, "2026-12-09", 3))
        h = farmwork.harvests(self.con, "2026-01-01", "2026-12-31")
        self.assertEqual((h["drying"]["lots"], h["total_kg"], h["total_dry_kg"]), ([], 8.0, 1.05))
        self.assertEqual(h["drying"]["kept"], [{"crop": "Pepper", "lots": 1, "fresh_kg": 3.0, "dry_kg": 1.05, "kept_pct": 35}])
        self.assertEqual({c["crop"]: c["dry_kg"] for c in h["by_crop"]}, {"Pepper": 1.05, "Avocado": None})

    def test_an_unknown_plant_is_refused_and_changing_other_attrs_keeps_the_plant(self):
        with self.assertRaises(ValueError):
            book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "attrs": {"plants": ["nope"]}})
        lot = book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "planting_uid": self.p2})
        lot = book.update(self.con, "harvest_lots", lot["uid"], {"attrs": {"buyer_note": "dry"}})
        self.assertEqual(lot["planting_uid"], self.p2)
        self.assertEqual(book.lot_plants(lot), [self.p2])

    def test_photos_show_on_the_lot_and_in_the_plants_story(self):
        lot = book.add(self.con, "harvest_lots", {"day": "2026-12-01", "crop": "Pepper", "weight_kg": 2.5, "fate": "sold",
                                                  "attrs": {"plants": [self.p1]}})
        m = book.add_media(self.con, os.path.join(self.tmp.name, "media"), "harvest_lots", lot["uid"], "pick.jpg", b"\xff\xd8x")
        h = farmwork.harvests(self.con, "2026-01-01", "2026-12-31")
        self.assertEqual([x["name"] for x in h["lots"][0]["media"]], [m["name"]])
        story = export.build_all(self.con)["plantings.json"][self.p1]["events"]
        ev = [e for e in story if e["kind"] == "harvest"]
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["origin"], ev[0]["attrs"]["lot"], ev[0]["attrs"]["weight_kg"], ev[0]["media"]),
                         ("harvests", lot["code"], 2.5, [m["name"]]))
        self.assertIsNone(ev[0]["uid"])    # not a moment that can be taken out of the story: it belongs to the lot
        self.assertEqual([e["at"] for e in story], sorted(e["at"] for e in story))
        book.remove(self.con, "harvest_lots", lot["uid"])
        story = export.build_all(self.con)["plantings.json"][self.p1]["events"]
        self.assertFalse([e for e in story if e["kind"] == "harvest"])


if __name__ == "__main__":
    unittest.main()
