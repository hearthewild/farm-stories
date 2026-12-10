import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import docs, schema, vault

FAST = {"n": 2 ** 10, "r": 8, "p": 1}  # quick key-making for tests only


@mock.patch.object(vault, "SCRYPT", FAST)
class VaultTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.media = os.path.join(self.dir, "farm.media")
        self.path = os.path.join(self.dir, "farm.vault")
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test farm", "test-device", "2026-12-09T00:00:00Z")

    def tearDown(self):
        vault.lock(self.con, self.path)

    def test_round_trip_and_nothing_readable_on_disk(self):
        with self.assertRaises(ValueError):
            vault.set_up(self.con, self.path, "short")
        out = vault.set_up(self.con, self.path, "a long farm password")
        self.assertEqual(len(out["recovery_key"].split("-")), 8)
        self.assertTrue(out["open"])
        secret = b"%PDF-1.4 Patta No. 1234, survey 56/7, owner A. Person"
        d = docs.add(self.con, self.media, {"title": "Patta 1234 for survey 56/7", "notes": "from the taluk office"},
                     "patta 1234.pdf", secret, self.path)
        self.assertTrue(d["vault"])
        self.assertEqual((d["title"], d["name"], d["notes"]), ("Patta 1234 for survey 56/7", "patta 1234.pdf", "from the taluk office"))
        # On disk: neither the paper, its title, its notes nor its name can be read.
        raw = open(os.path.join(self.path, d["file"]), "rb").read()
        self.assertNotIn(b"1234", raw)
        row = self.con.execute("SELECT title, notes, name, file FROM docs WHERE uid=?", (d["uid"],)).fetchone()
        self.assertTrue(row[0].startswith("vault:") and row[1].startswith("vault:"))
        self.assertIsNone(row[2])
        self.assertNotIn("1234", row[3])
        self.assertEqual(docs.vault_bytes(self.path, docs.one(self.con, d["uid"], self.path)), secret)
        # Locked: listed with a plain placeholder, and nothing opens.
        vault.lock(self.con, self.path)
        shown = docs.listing(self.con, vault_dir=self.path)["docs"][0]
        self.assertEqual((shown["title"], shown["locked"]), ("Locked: Land paper", True))
        with self.assertRaises(vault.Locked):
            docs.vault_bytes(self.path, shown)
        with self.assertRaises(PermissionError):
            docs.add(self.con, self.media, {}, "chitta.pdf", b"%PDF-1.4 chitta", self.path)
        with self.assertRaises(PermissionError):
            vault.open_vault(self.con, self.path, "not the password")
        vault.open_vault(self.con, self.path, "a long farm password")
        self.assertEqual(docs.change(self.con, d["uid"], {"title": "Patta, new"}, self.path)["title"], "Patta, new")

    def test_recovery_key_sets_a_new_password(self):
        rec = vault.set_up(self.con, self.path, "a long farm password")["recovery_key"]
        d = docs.add(self.con, self.media, {}, "fmb.pdf", b"%PDF-1.4 fmb sketch", self.path)
        vault.lock(self.con, self.path)
        with self.assertRaises(PermissionError):
            vault.recover(self.con, self.path, "AAAA-" * 7 + "AAAA", "another long password")
        vault.recover(self.con, self.path, rec.lower().replace("-", " "), "another long password")
        vault.lock(self.con, self.path)
        with self.assertRaises(PermissionError):
            vault.open_vault(self.con, self.path, "a long farm password")
        vault.open_vault(self.con, self.path, "another long password")
        self.assertEqual(docs.vault_bytes(self.path, docs.one(self.con, d["uid"], self.path)), b"%PDF-1.4 fmb sketch")
        vault.change_password(self.con, self.path, "another long password", "a third long password")
        vault.lock(self.con, self.path)
        vault.open_vault(self.con, self.path, "a third long password")

    def test_a_swapped_file_is_refused(self):
        vault.set_up(self.con, self.path, "a long farm password")
        a = docs.add(self.con, self.media, {}, "ec.pdf", b"%PDF-1.4 one", self.path)
        b = docs.add(self.con, self.media, {}, "deed.pdf", b"%PDF-1.4 two", self.path)
        os.replace(os.path.join(self.path, b["file"]), os.path.join(self.path, a["file"]))
        with self.assertRaises(Exception):
            docs.vault_bytes(self.path, docs.one(self.con, a["uid"], self.path))
