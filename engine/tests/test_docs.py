import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import docs, schema, sightings


class DocsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.media = os.path.join(self.dir, "farm.media")
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test farm", "test-device", "2026-12-09T00:00:00Z")

    def test_keep_list_change_remove(self):
        pdf = b"%PDF-1.4 a certificate"
        d = docs.add(self.con, self.media, {"title": "PGS scope certificate", "day": "2026-03-01"}, "PGS certificate 2026.pdf", pdf)
        self.assertEqual((d["kind"], d["vault"], d["status"]), ("certificate", False, "new"))
        self.assertTrue(os.path.isfile(docs.path_of(self.media, d)))
        self.assertTrue(docs.add(self.con, self.media, {}, "copy.pdf", pdf)["duplicate"])
        docs.add(self.con, self.media, {"folder": "Site Analysis"}, "lab results.xlsx", b"PK\x03\x04")
        out = docs.listing(self.con)
        self.assertEqual(out["counts"], {"certificate": 1, "soil_report": 1})
        c = docs.change(self.con, d["uid"], {"expires_on": "2027-03-01", "status": "checked", "extracted": {"number": "X1"}})
        self.assertEqual((c["expires_on"], c["extracted"]["number"]), ("2027-03-01", "X1"))
        with self.assertRaises(ValueError):
            docs.change(self.con, d["uid"], {"kind": "land_paper"})
        docs.remove(self.con, d["uid"])
        self.assertEqual(len(docs.listing(self.con)["docs"]), 1)

    def test_farm_name_kept_out(self):
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('farm_name', 'Sunny Acres')")
        d = docs.add(self.con, self.media, {"tags": ["QGIS", "Sunny Acres QGIS v3"]}, "sunny_acres.gpkg", b"SQLite format 3\0")
        self.assertNotIn("sunny", json.dumps(d).lower())

    def test_guess_by_folder(self):
        self.assertEqual(docs.guess_kind("x.pdf", "Farm/Valley Plot"), "land_paper")
        self.assertEqual(docs.guess_kind("Road Work 2026.docx", "Farm"), "community")
        self.assertEqual(docs.guess_kind("quote.pdf", "Farm/Drip"), "manual")

    def test_land_papers_need_the_vault(self):
        with self.assertRaises(PermissionError):
            docs.add(self.con, self.media, {"folder": "Patta Transfer"}, "patta.pdf", b"%PDF-1.4 patta")

    def test_refused(self):
        for name, data in (("x.exe", b"MZ"), ("x.pdf", b""), ("x.pdf", b"not a pdf")):
            with self.assertRaises(ValueError):
                docs.add(self.con, self.media, {}, name, data)

    def test_htw_card(self):
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('htw_link', 'https://hearthewild.org/share/abcDEF123')")
        calls = []

        def fetch(url):
            calls.append(url)
            if url.endswith("/about"):
                return {"extract": "A small barbet.", "wikipedia": "https://en.wikipedia.org/wiki/Coppersmith_barbet", "ebird": "copbar1"}
            return {"common_name": "Coppersmith Barbet", "scientific_name": "Psilopogon haemacephalus", "events_total": 9,
                    "events_by_day": {"2026-12-08": 4}, "photo": {"url": "/api/photos/BN08311.jpg", "credit": "J.M.Garg"},
                    "traits": {"status": "LC", "status_text": "Least Concern", "eats": "Fruit", "india": {"x": 1}}}
        c = sightings.htw_card(self.con, "BN08311", fetch)
        self.assertEqual(calls[0], "https://hearthewild.org/api/public/abcDEF123/species/BN08311")
        self.assertEqual(c["photo"]["url"], "https://hearthewild.org/api/photos/BN08311.jpg")
        self.assertEqual(c["page"], "https://hearthewild.org/share/abcDEF123/bird/BN08311")
        self.assertNotIn("india", c["traits"])
        sightings.htw_card(self.con, "BN08311", fetch)
        self.assertEqual(len(calls), 2)  # kept, not asked again
        with self.assertRaises(ValueError):
            sightings.htw_card(self.con, "../x", fetch)
        with self.assertRaises(PermissionError):
            sightings.htw_card(self.con, "BN00001", lambda u: {"traits": {"status": "EN"}})
