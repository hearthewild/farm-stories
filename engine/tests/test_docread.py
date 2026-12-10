import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import docread, docs, schema, vault

FAST = {"n": 2 ** 10, "r": 8, "p": 1}


class DocReadTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.media = os.path.join(self.dir, "farm.media")
        self.vd = os.path.join(self.dir, "farm.vault")
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test farm", "test-device", "2026-12-09T00:00:00Z")

    def _vault(self):
        with mock.patch.object(vault, "SCRYPT", FAST):
            vault.set_up(self.con, self.vd, "a long test password")

    def test_soil_report_waits_then_files(self):
        d = docs.add(self.con, self.media, {"kind": "soil_report"}, "soil.csv", b"sample,pH,EC\nA,6.4,0.3\n")
        seen = {}

        def ask(system, blocks):
            seen["blocks"] = blocks
            return {"lab": "Lab", "day": "2020-02-01", "notes": None, "samples": [
                {"sample": "A", "ph": 6.4, "ec": 0.3, "oc_pct": None, "n": None, "p": None, "k": None, "units": None,
                 "others": [{"name": "Zn", "value": "1.2"}]}]}
        out = docread.read(self.con, d["uid"], self.media, None, ask=ask)
        self.assertIn("6.4", seen["blocks"][0]["text"])
        self.assertEqual(out["status"], "read")
        self.assertEqual(docread.soil(self.con), [])                       # nothing filed unseen
        self.assertEqual(len(docread.to_check(self.con, None)), 1)
        data = out["reading"]["data"]
        data["samples"][0]["ph"] = 6.5                                     # the farmer corrects it
        docread.accept(self.con, d["uid"], data, None)
        rows = docread.soil(self.con)
        self.assertEqual((rows[0]["ph"], rows[0]["attrs"]["values"]["zn"]), (6.5, 1.2))
        docread.accept(self.con, d["uid"], data, None)                     # filing again replaces, never doubles
        self.assertEqual(len(docread.soil(self.con)), 1)
        self.assertEqual(docread.to_check(self.con, None), [])

    def test_certificate_dates(self):
        self.con.execute("INSERT INTO certifications (uid, name, standard, status, created_at, updated_at, device_uid) VALUES "
                         "('c1','PGS','pgs','active','x','x','d')")
        d = docs.add(self.con, self.media, {"kind": "certificate", "cert_uid": "c1"}, "c.pdf", b"%PDF-1.4 x")
        ask = lambda s, b: {"body": "PGS", "standard": None, "number": "1", "issued": "2026-01-10", "expires": "2027-01-09",
                            "scope": [], "notes": None}
        self.assertEqual(ask("", docread._blocks(b"%PDF", "pdf", "", "q"))["number"], "1")
        docread.read(self.con, d["uid"], self.media, None, ask=ask)
        docread.accept(self.con, d["uid"], None, None)
        self.assertEqual(self.con.execute("SELECT expires_on FROM certifications").fetchone()[0], "2027-01-09")

    def test_certificate_links_and_fills_its_certification(self):
        self.con.execute("INSERT INTO certifications (uid, name, standard, status, created_at, updated_at, device_uid) VALUES "
                         "('c2','PGS-Organic','pgs-india','In Progress','x','x','d')")
        d = docs.add(self.con, self.media, {"kind": "certificate", "folder": "Farm/PGS Organic", "tags": ["Farm", "PGS Organic"]}, "scope.pdf", b"%PDF-1.4 y")
        self.assertEqual(d["cert_uid"], "c2")
        r = docs.add(self.con, self.media, {"kind": "cert_record", "tags": ["Farm", "Bird Friendly Certification"]}, "m.pdf", b"%PDF-1.4 z")
        self.assertIsNone(r["cert_uid"])                                  # no Bird Friendly certification here
        self.con.execute("UPDATE docs SET cert_uid=NULL WHERE uid=?", (d["uid"],))
        self.assertEqual(docs.link_to_certs(self.con), 1)                 # papers kept earlier are linked later
        e = docs.add(self.con, self.media, {"kind": "certificate", "tags": ["PGS Organic"]}, "old.pdf", b"%PDF-1.4 old")
        self.con.execute("UPDATE docs SET cert_uid=NULL WHERE uid=?", (e["uid"],))
        docread.read(self.con, e["uid"], self.media, None, ask=lambda s, b: {"body": "PGS-India", "standard": None, "number": "N0",
                     "issued": "2025-01-01", "expires": "2026-01-01", "scope": [], "notes": None})
        docread.accept(self.con, e["uid"], None, None)                    # checked before it was linked
        docs.link_to_certs(self.con)
        self.assertEqual(self.con.execute("SELECT number FROM certifications WHERE uid='c2'").fetchone()[0], "N0")
        ask = lambda s, b: {"body": "PGS-India", "standard": None, "number": "N1", "issued": "2026-09-24",
                            "expires": "2099-09-24", "scope": [], "notes": None}
        docread.read(self.con, d["uid"], self.media, None, ask=ask)
        docread.accept(self.con, d["uid"], None, None)
        self.assertEqual(self.con.execute("SELECT status, number, certified_on, expires_on FROM certifications WHERE uid='c2'").fetchone(),
                         ("Certified", "N1", "2026-09-24", "2099-09-24"))

    def test_community_never_read_and_land_kept_sealed(self):
        self._vault()
        c = docs.add(self.con, self.media, {"kind": "community"}, "owners.csv", b"name,phone\nA,1\n", self.vd)
        with self.assertRaises(PermissionError):
            docread.read(self.con, c["uid"], self.media, self.vd, ask=lambda s, b: {})
        land = docs.add(self.con, self.media, {"kind": "land_paper"}, "patta.txt", b"Patta: S.No 12/3 0.40 ha Village X", self.vd)
        reading = {"paper": "patta", "day": None, "village": "Xvillage", "taluk": None, "district": None,
                   "parcels": [{"survey_no": "12/3", "extent_ha": 0.4, "extent_acres": None, "notes": None}],
                   "owners": ["Someone"], "encumbrances": [], "notes": None}
        docread.read(self.con, land["uid"], self.media, self.vd, ask=lambda s, b: reading)
        docread.accept(self.con, land["uid"], None, self.vd)
        dump = "\n".join(str(r) for r in self.con.execute("SELECT * FROM land_parcels UNION ALL SELECT extracted, '', '', '', '', '', '', '', '', '', '', '', '' FROM docs"))
        for secret in ("Xvillage", "12/3", "Someone"):
            self.assertNotIn(secret, dump)
        got = docread.parcels(self.con, self.vd)
        self.assertEqual((got["parcels"][0]["survey_no"], got["parcels"][0]["owners"], got["total_ha"]), ("12/3", ["Someone"], 0.4))
        vault.lock(self.con, self.vd)
        got = docread.parcels(self.con, self.vd)
        self.assertEqual((got["locked"], got["total_ha"], "survey_no" in got["parcels"][0]), (True, 0.4, False))

    def test_move_into_the_vault(self):
        self._vault()
        d = docs.add(self.con, self.media, {"kind": "survey_map"}, "Owner details.csv", b"name,phone\nA,1\n")
        plain = docs.path_of(self.media, d)
        out = docs.change(self.con, d["uid"], {"kind": "community"}, self.vd, self.media)
        self.assertEqual((out["kind"], out["vault"]), ("community", 1))
        self.assertFalse(os.path.exists(plain))
        self.assertEqual(docs.vault_bytes(self.vd, docs.one(self.con, d["uid"], self.vd)), b"name,phone\nA,1\n")
        self.assertNotIn("Owner", json.dumps(self.con.execute("SELECT title, name FROM docs").fetchall()))


if __name__ == "__main__":
    unittest.main()
