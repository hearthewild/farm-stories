"""Import a small made-up QGIS-style GeoPackage and check the clean-up."""
import json
import datetime
import os
import sqlite3
import struct
import tempfile
import unittest

from farmstories.export import export_geojson
from farmstories.gpkg import blob_to_geojson, init_geopackage, make_blob, register_table
from farmstories.importers.qgis_gpkg import import_gpkg


def pt(x, y, z=900.0):
    return make_blob(struct.pack("<BIddd", 1, 1001, x, y, z))


def poly(coords):
    ring = b"".join(struct.pack("<dd", x, y) for x, y in coords)
    return make_blob(struct.pack("<BII", 1, 3, 1) + struct.pack("<I", len(coords)) + ring)


SQUARE = [(76.0, 12.0), (76.01, 12.0), (76.01, 12.01), (76.0, 12.01), (76.0, 12.0)]


def build_source(path, photo_dir):
    con = sqlite3.connect(path)
    init_geopackage(con)
    con.executescript("""
      CREATE TABLE plots (fid INTEGER PRIMARY KEY, geom BLOB, name TEXT, survey_no TEXT, notes TEXT);
      CREATE TABLE groves (fid INTEGER PRIMARY KEY, geom BLOB, name TEXT, plot TEXT, grove_type TEXT, notes TEXT);
      CREATE TABLE plants (fid INTEGER PRIMARY KEY, geom BLOB, species TEXT, common_name TEXT, native_status TEXT,
        conservation_status TEXT, growth_form TEXT, layer_type TEXT, grove_fid INTEGER, grove_name TEXT, plot TEXT,
        planting_date TEXT, source TEXT, height_m REAL, health_status TEXT, count INTEGER, bf_shade_species TEXT,
        support_plant_fid INTEGER, water_fid INTEGER, planned_spacing_m REAL, notes TEXT, func_food INTEGER);
      CREATE TABLE plant_photos (fid INTEGER PRIMARY KEY, geom BLOB, plant_fid INTEGER, date TEXT, photo TEXT, caption TEXT);
      CREATE TABLE certifications (fid INTEGER PRIMARY KEY, geom BLOB, certification_name TEXT, scope TEXT, status TEXT,
        applied_date TEXT, certified_date TEXT, expiry_date TEXT, certifying_body TEXT, certificate_number TEXT, notes TEXT);
      CREATE TABLE frog_counts (fid INTEGER PRIMARY KEY, geom BLOB, pond TEXT, frogs INTEGER);
    """)
    for t, sp in (("plots", True), ("groves", True), ("plants", True), ("plant_photos", False),
                  ("certifications", False), ("frog_counts", True)):
        register_table(con, t, sp)
    con.execute("INSERT INTO plots VALUES (1, ?, 'Upper Plot', '12/3', NULL)", (poly(SQUARE),))
    con.execute("INSERT INTO groves VALUES (1, NULL, 'Mango Grove', 'Upper Plot', 'Existing', NULL)")
    rows = [
        (1, pt(76.005, 12.005), "Grevillea robusta", "Silver Oak 1", "Exotic", "Not Threatened", "Tree", "Canopy",
         None, None, "Upper Plot", "2018-06-01", "Nursery A", 10.0, "Healthy", 1, "Yes", None, None, None, None, 0),
        (2, pt(76.0051, 12.005), "Piper nigrum", "Black Pepper 1", "Native", "Not Threatened", "Climber/Vine",
         "Climber", None, None, "Upper Plot", "2024-06-10", "Mother plant", 0.5, "Healthy", 1, None, 1, None, None, None, 1),
        (3, pt(76.0052, 12.005), "Piper nigrum", "Black Pepper 2", "Native", "Not Threatened", "Climber/Vine",
         "Climber", None, None, "Upper Plot", "2024-07-01", "Cutting from mother plant FID 2", 0.2, "Stressed", 1,
         None, 1, None, None, None, 1),
        (4, pt(76.0052, 12.005), "Piper nigrum", "Black Pepper 2", "Native", "Not Threatened", "Climber/Vine",
         "Climber", None, None, "Upper Plot", "2024-07-01", "Cutting from mother plant FID 2", 0.2, "Stressed", 1,
         None, 1, None, None, None, 1),
        (5, pt(76.0053, 12.005), "Rare tree", "Rare 1", "Native", "Vulnerable", "Tree", "Canopy",
         None, None, "Upper Plot", None, None, None, None, 1, None, None, None, None, None, 0),
    ]
    con.executemany("INSERT INTO plants VALUES (%s)" % ",".join("?" * 22), rows)
    os.makedirs(os.path.join(photo_dir, "DCIM"))
    with open(os.path.join(photo_dir, "DCIM", "a.jpg"), "wb") as f:
        f.write(b"fake jpeg")
    con.execute("INSERT INTO plant_photos VALUES (1, NULL, 4, '2026-09-16', 'DCIM/a.jpg', 'new leaves')")
    con.execute("INSERT INTO plant_photos VALUES (2, NULL, 3, '2026-09-16', 'DCIM/a.jpg', 'new leaves')")
    con.execute("INSERT INTO certifications VALUES (1, NULL, 'PGS-Organic', 'Whole farm', 'In Progress', "
                "NULL, NULL, NULL, NULL, NULL, NULL)")
    con.execute("INSERT INTO frog_counts VALUES (1, ?, 'Pond 1', 12)", (pt(76.001, 12.001),))
    con.commit()
    con.close()


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(self.src))
        build_source(self.src, os.path.dirname(self.src))
        os.utime(self.src, (1789776000, 1789776000))  # the QGIS file was last saved on 19 Sep 2026
        self.out = os.path.join(self.tmp.name, "out", "farm.gpkg")
        os.makedirs(os.path.dirname(self.out))
        self.rep = import_gpkg(self.src, self.out, "Test farm")
        self.db = sqlite3.connect(self.out)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def q(self, sql, *a):
        return self.db.execute(sql, a).fetchall()

    def test_is_geopackage(self):
        self.assertEqual(self.q("PRAGMA application_id")[0][0], 0x47504B47)
        self.assertEqual(self.q("PRAGMA integrity_check")[0][0], "ok")

    def test_duplicates_merged_and_links(self):
        p = self.rep["plants"]
        self.assertEqual((p["rows"], p["kept"], p["duplicates_merged"]), (5, 4, 1))
        self.assertEqual(p["support_links"], 2)
        self.assertEqual(p["mother_links"], 1)
        self.assertEqual(p["linked_to_plot_only"], 4)
        child = self.q("SELECT mother_uid, support_uid FROM plantings WHERE label='Black Pepper' AND number=2")[0]
        mother = self.q("SELECT uid FROM plantings WHERE label='Black Pepper' AND number=1")[0][0]
        oak = self.q("SELECT uid FROM plantings WHERE label='Silver Oak' AND number=1")[0][0]
        self.assertEqual(child, (mother, oak))

    def test_photo_of_duplicate_goes_to_kept_plant(self):
        ev = self.q("SELECT e.subject_uid, m.path FROM events e JOIN media m ON m.event_uid=e.uid")
        self.assertEqual(len(ev), 1)  # same photo on both duplicate rows is kept once
        self.assertEqual(self.rep["duplicate_photos_skipped"], 1)
        kept = self.q("SELECT uid FROM plantings WHERE label='Black Pepper' AND number=2")[0][0]
        self.assertEqual(ev[0][0], kept)
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(self.out), ev[0][1])))

    def test_spot_and_story_events(self):
        kinds = dict(self.q("SELECT kind, count(*) FROM events GROUP BY kind"))
        self.assertEqual(kinds["planted"], 3)
        self.assertEqual(kinds["measured"], 3)
        # QGIS keeps no date for a height: it is dated the day the QGIS file was saved, never the import day
        saved = datetime.datetime.fromtimestamp(1789776000, datetime.timezone.utc).date().isoformat()
        self.assertEqual({r[0] for r in self.q("SELECT at FROM events WHERE kind='measured'")}, {saved})
        self.assertTrue(all(saved in r[0] for r in self.q("SELECT notes FROM events WHERE kind='measured'")))
        g = blob_to_geojson(self.q("SELECT geom FROM spots WHERE name='Silver Oak 1'")[0][0])
        self.assertEqual(g["type"], "Point")
        self.assertAlmostEqual(g["coordinates"][0], 76.005)

    def test_groves_without_shape_are_reported(self):
        self.assertIn("1 of 1 'groves' have no shape drawn on the map yet", self.rep["warnings"])

    def test_custom_layer_kept(self):
        self.assertEqual(self.q("SELECT origin FROM layer_defs WHERE uid='custom_frog_counts'")[0][0], "custom")
        attrs = json.loads(self.q("SELECT attrs FROM spots WHERE layer='custom_frog_counts'")[0][0])
        self.assertEqual(attrs, {"frogs": 12, "pond": "Pond 1"})

    def test_trees_and_vines_are_perennial(self):
        self.assertEqual(self.q("SELECT lifecycle FROM species WHERE scientific_name='Piper nigrum'")[0][0], "perennial")

    def test_qgis_ready_views(self):
        rows = self.q("SELECT label, climbs_on, cutting_from FROM plants_now ORDER BY label")
        self.assertIn(("Black Pepper", "Silver Oak #1", "Black Pepper #1"), rows)
        self.assertEqual(len(rows), 3)  # the threatened species is not in the view
        reg = dict(self.q("SELECT table_name, data_type FROM gpkg_contents WHERE table_name LIKE 'plant%'"))
        self.assertEqual(reg["plants_now"], "features")
        g = blob_to_geojson(self.q("SELECT geom FROM plants_now LIMIT 1")[0][0])
        self.assertEqual(g["type"], "Point")

    def test_certification_standard(self):
        self.assertEqual(self.q("SELECT standard FROM certifications")[0][0], "pgs-india")

    def test_export_hides_sensitive_species(self):
        d = os.path.join(self.tmp.name, "geo")
        export_geojson(self.out, d)
        with open(os.path.join(d, "spots.geojson")) as f:
            spots = json.load(f)["features"]
        # Not even a nameless dot: where a threatened plant grows is the secret.
        self.assertNotIn([76.0053, 12.005, 900.0], [f["geometry"]["coordinates"] for f in spots])
        self.assertNotIn("Rare", json.dumps(spots))
        export_geojson(self.out, d + "-all", include_sensitive=True)
        with open(os.path.join(d + "-all", "spots.geojson")) as f:
            self.assertIn("Rare", f.read())

    def test_refuses_to_overwrite(self):
        with self.assertRaises(FileExistsError):
            import_gpkg(self.src, self.out, "again")


if __name__ == "__main__":
    unittest.main()
