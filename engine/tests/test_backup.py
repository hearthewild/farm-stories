import datetime as dt
import os
import sqlite3
import tempfile
import unittest

from farmstories import backup, schema

NOW = dt.datetime(2026, 12, 9, 13, 5)


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.home = os.path.join(self.root, "home")
        self.cloud = os.path.join(self.home, "Library", "CloudStorage", "GoogleDrive-x", "My Drive")
        os.makedirs(self.cloud)
        self.farm = os.path.join(self.root, "farm", "my farm.gpkg")
        os.makedirs(os.path.dirname(self.farm))
        self.con = sqlite3.connect(self.farm)
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        self.con.commit()
        for rel, data in (("a.jpg", b"photo" * 1000), ("b.mov", b"video" * 300000), ("docs/c.pdf", b"%PDF paper"),
                          ("bills/d.pdf", b"%PDF bill")):
            p = os.path.join(self.root, "farm", "my farm.media", rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(data)
        os.makedirs(os.path.join(self.root, "farm", "my farm.vault"))
        open(os.path.join(self.root, "farm", "my farm.vault", "x.fsv"), "wb").write(b"FSV1sealed")

    def tearDown(self):
        self.con.close()

    def test_backup_restore_and_choices(self):
        s = backup.settings(self.con, self.farm, self.home)
        self.assertEqual(s["suggested"][0]["name"], "Google Drive (x)")
        self.assertEqual((s["sizes"]["photos"]["files"], s["sizes"]["videos"]["files"], s["sizes"]["docs"]["files"],
                          s["sizes"]["vault"]["files"]), (1, 1, 2, 1))
        with self.assertRaises(backup.BackupError):
            backup.run(self.farm, self.home, NOW)                                  # no folder or password yet
        with self.assertRaises(backup.BackupError):
            backup.save(self.con, self.farm, {"folder": os.path.join(self.root, "farm", "x")}, self.home)  # inside the farm
        folder = s["suggested"][0]["path"]
        backup.save(self.con, self.farm, {"folder": folder, "password": "a long backup pass", "videos": False}, self.home)
        self.assertTrue(backup.due(self.con, self.farm, NOW, self.home))
        out = backup.run(self.farm, self.home, NOW)
        self.assertEqual(out["has"], ["farm", "photos", "docs", "vault"])
        self.assertEqual(out["counts"], {"farm": 1, "photos": 1, "docs": 2, "vault": 1})
        path = os.path.join(folder, out["file"])
        raw = open(path, "rb").read()
        self.assertNotIn(b"my farm", raw)                                          # the name is only inside
        self.assertNotIn(b"%PDF paper", raw)
        self.assertFalse(backup.due(self.con, self.farm, NOW + dt.timedelta(hours=2), self.home))
        self.assertTrue(backup.due(self.con, self.farm, NOW + dt.timedelta(days=1, minutes=1), self.home))
        self.assertTrue(backup.check(path, farm_path=self.farm, home=self.home)["ok"])
        with self.assertRaises(backup.BackupError):
            backup.check(path, "the wrong password")
        r = backup.restore(path, self.root, "a long backup pass", now=NOW)
        self.assertTrue(os.path.exists(os.path.join(r["folder"], "my farm.gpkg")))
        self.assertEqual(open(os.path.join(r["folder"], "my farm.media", "docs", "c.pdf"), "rb").read(), b"%PDF paper")
        self.assertFalse(os.path.exists(os.path.join(r["folder"], "my farm.media", "b.mov")))     # videos left out
        self.assertTrue(os.path.exists(os.path.join(r["folder"], "my farm.vault", "x.fsv")))

        bad = path + ".bad"                                                         # one byte changed
        b = bytearray(raw)
        b[-5] ^= 1
        open(bad, "wb").write(bytes(b))
        with self.assertRaises(backup.BackupError):
            backup.check(bad, "a long backup pass")
        open(bad, "wb").write(raw[: len(raw) // 2])                                 # cut short
        with self.assertRaises(backup.BackupError):
            backup.check(bad, "a long backup pass")

    def test_keeps_only_the_newest(self):
        folder = os.path.join(self.cloud, "b")
        backup.save(self.con, self.farm, {"folder": folder, "password": "a long backup pass", "keep": 2,
                                          "photos": False, "videos": False, "docs": False, "vault": False}, self.home)
        for h in range(3):
            backup.run(self.farm, self.home, NOW + dt.timedelta(hours=h))
        self.assertEqual([b["file"][:26] for b in backup.listing(folder)],
                         ["farm-stories-20261209-1505", "farm-stories-20261209-1405"])
        self.assertEqual(backup.listing(folder)[0]["has"], ["farm"])

    def test_two_farms_in_one_folder(self):
        """Another farm backed up to the same folder (the folder every farm is offered) never removes, or overwrites,
        this farm's backups, even made in the same minute."""
        folder = os.path.join(self.cloud, "Farm Stories backups")
        other = os.path.join(self.root, "farm", "demo.gpkg")
        oc = sqlite3.connect(other)
        schema.create_farm_file(oc, "Demo", "d", "2026-12-09T00:00:00Z")
        oc.commit()
        try:
            for farm, con, pw in ((self.farm, self.con, "a long backup pass"), (other, oc, "another long pass")):
                backup.save(con, farm, {"folder": folder, "password": pw, "keep": 2, "photos": False, "videos": False,
                                        "docs": False, "vault": False}, self.home)
            for h in range(3):
                backup.run(self.farm, self.home, NOW + dt.timedelta(hours=h))
                backup.run(other, self.home, NOW + dt.timedelta(hours=h))
        finally:
            oc.close()
        files = [b["file"] for b in backup.listing(folder)]
        self.assertEqual(len(files), 4)                                              # two each
        mine = [f for f in files if backup.read_header(os.path.join(folder, f))["salt"] ==
                backup.read_header(os.path.join(folder, files[0]))["salt"]]
        self.assertEqual(len(mine), 2)


if __name__ == "__main__":
    unittest.main()
