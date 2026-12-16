"""Snapshots of a served farm into a backup store (farmstories.snapshot, docs/SELF-HOSTING.md)."""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import snapshot as sn


def make_farm(path):
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE farm_meta (key TEXT PRIMARY KEY, value TEXT)")
    con.executemany("INSERT INTO farm_meta VALUES (?, ?)", [("n%d" % i, "x" * 500) for i in range(5000)])
    con.commit()
    return con  # kept open: the farm is in use while the snapshot is taken


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.farm = os.path.join(t, "my farm", "farm.gpkg")
        os.makedirs(os.path.join(t, "my farm", "farm.media", "docs"))
        os.makedirs(os.path.join(t, "my farm", "farm.vault"))
        self.con = make_farm(self.farm)
        with open(os.path.join(t, "my farm", "farm.media", "a1.jpg"), "wb") as f:
            f.write(os.urandom(3 * 1024 * 1024 + 17))  # more than one piece
        with open(os.path.join(t, "my farm", "farm.media", "docs", "b2.pdf"), "wb") as f:
            f.write(b"%PDF paper")
        with open(os.path.join(t, "my farm", "farm.vault", "secret.bin"), "wb") as f:
            f.write(b"never leaves")
        self.store = os.path.join(t, "store")
        self.key = os.path.join(t, "keys", "backup.key")
        self.env = {"FARM_FILE": self.farm, "FARM_BACKUP_TO": self.store, "FARM_BACKUP_KEY": self.key}

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def s(self, **kw):
        e = dict(self.env)
        e.update(kw)
        return sn.settings(e)

    def test_locked_round_trip(self):
        sn.new_key(self.key)
        if os.name != "nt":   # Windows has no Unix modes
            self.assertEqual(os.stat(self.key).st_mode & 0o777, 0o600)
        with self.assertRaises(sn.SnapshotError):
            sn.new_key(self.key)  # never replaced: older snapshots would stay locked for good
        out = sn.run(self.s())
        self.assertTrue(out["snapshot"].endswith(".gpkg.gz.fss"))
        self.assertEqual(out["media_sent"], 2)
        self.assertIn("monthly", out)
        kept = sn.FolderStore(self.store).keys("")
        self.assertFalse(any("vault" in k or "secret" in k for k in kept))  # the vault never goes
        for k in kept:
            with open(os.path.join(self.store, k), "rb") as f:
                self.assertEqual(f.read(4), sn.MAGIC)  # nothing leaves unlocked
        # a second run sends only what is new
        with open(os.path.join(os.path.dirname(self.farm), "farm.media", "c3.jpg"), "wb") as f:
            f.write(b"new photo")
        self.assertEqual(sn.run(self.s())["media_sent"], 1)
        # restore: a new, checked file; never over an existing one
        dest = os.path.join(self.tmp.name, "restored", "farm.gpkg")
        os.makedirs(os.path.dirname(dest))
        sn.get(self.s(), "latest", dest)
        c = sqlite3.connect(dest)
        self.assertEqual(c.execute("SELECT count(*) FROM farm_meta WHERE key != 'restored'").fetchone()[0], 5000)
        c.close()
        with self.assertRaises(sn.SnapshotError):
            sn.get(self.s(), "latest", dest)
        media = os.path.join(self.tmp.name, "restored", "farm.media")
        self.assertEqual(sn.get_media(self.s(), media), 3)
        with open(os.path.join(media, "a1.jpg"), "rb") as a, \
                open(os.path.join(os.path.dirname(self.farm), "farm.media", "a1.jpg"), "rb") as b:
            self.assertEqual(a.read(), b.read())

    def test_a_restored_snapshot_is_a_farm_of_its_own(self):
        self.con.execute("INSERT INTO farm_meta VALUES ('home', ?)", ('{"where": "server", "number": 2}',))
        self.con.commit()
        sn.run(self.s(FARM_BACKUP_KEY=""))
        ids = []
        for n in "ab":
            dest = os.path.join(self.tmp.name, n + ".gpkg")
            sn.get(self.s(FARM_BACKUP_KEY=""), "latest", dest)
            c = sqlite3.connect(dest)
            try:
                got = dict(c.execute("SELECT key, value FROM farm_meta WHERE key IN ('home', 'restored')"))
            finally:
                c.close()
            self.assertEqual(json.loads(got["home"]), {"number": 2})
            ids.append(json.loads(got["restored"])["id"])
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual([x for x in os.listdir(self.tmp.name) if "-wal" in x or ".part" in x], [])

    def test_tampered_or_cut_or_wrong_key(self):
        sn.new_key(self.key)
        src = os.path.join(self.tmp.name, "plain")
        with open(src, "wb") as f:
            f.write(os.urandom(2 * sn.PIECE + 5))
        locked = src + ".fss"
        sn.lock(src, locked, sn.load_key(self.key))
        back = src + ".back"
        sn.unlock(locked, back, sn.load_key(self.key))
        with open(src, "rb") as a, open(back, "rb") as b:
            self.assertEqual(a.read(), b.read())
        with open(locked, "rb") as f:
            data = f.read()
        bad = os.path.join(self.tmp.name, "bad")
        for broken in (data[:-1],                                  # cut inside the last piece
                       data[: len(data) - (5 + 16 + 12 + 4)],      # cut at a piece boundary
                       data[:200] + bytes([data[200] ^ 1]) + data[201:]):  # one bit changed
            with open(bad, "wb") as f:
                f.write(broken)
            with self.assertRaises(sn.SnapshotError):
                sn.unlock(bad, bad + ".out", sn.load_key(self.key))
        with open(self.key + "2", "w", encoding="utf-8") as f:
            f.write("00" * 32)
        with self.assertRaises(sn.SnapshotError):
            sn.unlock(locked, bad + ".out2", sn.load_key(self.key + "2"))

    def test_plain_store_and_prune(self):
        s = self.s(FARM_BACKUP_KEY="", FARM_KEEP_DAYS="30", FARM_KEEP_MONTHS="2")
        day = dt.datetime(2026, 1, 1, 6, tzinfo=dt.timezone.utc)
        for i in range(0, 120, 20):  # Jan to Apr
            sn.run(s, now=day + dt.timedelta(days=i))
        names = sn.listing(s)
        self.assertTrue(all(n.endswith(".gpkg.gz") for n in names))
        # each run also pruned: only the last 30 days (and always the newest), and 2 monthly copies
        newest = day + dt.timedelta(days=100)
        self.assertEqual(len(names), 2)  # day 100 and day 80 (within 30 days of day 100)
        self.assertIn(newest.strftime("%Y%m%d"), names[0])
        self.assertEqual(len(sn.listing(s, monthly=True)), 2)

    def test_thinning_after_a_week(self):
        s = self.s(FARM_BACKUP_KEY="", FARM_KEEP_ALL_DAYS="7", FARM_KEEP_DAYS="30")
        start = dt.datetime(2026, 3, 1, 0, 20, tzinfo=dt.timezone.utc)
        for h in range(0, 24 * 12, 6):  # 12 days, four a day
            sn.run(s, now=start + dt.timedelta(hours=h))
        names = sn.listing(s)
        days = [sn.SNAP_RE.search(n).group(1) for n in names]
        recent = [d for d in days if d >= "20260305"]  # within 7 days of the newest (12 Mar): all four kept
        older = [d for d in days if d < "20260305"]    # older: one a day, the day's last
        self.assertEqual(len(recent), 8 * 4)
        self.assertEqual(sorted(older), ["20260301", "20260302", "20260303", "20260304"])
        self.assertTrue(any(n.endswith("farm-20260304-182000.gpkg.gz") for n in names))

    def test_several_stores_one_down(self):
        t = self.tmp.name
        second = os.path.join(t, "offsite")
        blocked = os.path.join(t, "not-a-folder")
        with open(blocked, "w", encoding="utf-8") as f:
            f.write("a file, so this store fails")
        s = self.s(FARM_BACKUP_TO="%s %s/x %s" % (self.store, blocked, second))
        sn.new_key(self.key)
        out = sn.run(s)
        self.assertEqual(len(out["failed"]), 1)
        for root in (self.store, second):  # both good stores have everything
            got = sorted(sn.FolderStore(root).keys(""))
            self.assertEqual(len([k for k in got if k.startswith("media/")]), 2)
            self.assertEqual(len([k for k in got if k.startswith("snapshots/")]), 1)
        # restore falls back to the next store when the first has nothing
        import shutil
        shutil.rmtree(self.store)
        os.makedirs(self.store)
        out_file = os.path.join(t, "back.gpkg")
        sn.get(s, "latest", out_file)
        self.assertTrue(os.path.exists(out_file))
        with self.assertRaises(sn.SnapshotError):  # all stores down: an error, not silence
            sn.run(self.s(FARM_BACKUP_TO="%s/x" % blocked))

    @unittest.skipIf(os.name == "nt", "the fake rclone is a Python script, which Windows runs only as python script.py; snapshots are for Linux servers")
    def test_rclone_store(self):
        # a stand-in rclone that keeps "remote:path" in a folder, with the four commands the store uses
        t = self.tmp.name
        bindir = os.path.join(t, "bin")
        os.makedirs(bindir)
        remote_root = os.path.join(t, "remote")
        fake = os.path.join(bindir, "rclone")
        with open(fake, "w", encoding="utf-8") as f:
            f.write("""#!/usr/bin/env python3
import os, shutil, sys
ROOT = %r
def p(x):
    return os.path.join(ROOT, x.split(":", 1)[1]) if ":" in x and not os.path.isabs(x) else x
cmd, *a = sys.argv[1:]
if cmd == "copyto":
    os.makedirs(os.path.dirname(p(a[1])) or ".", exist_ok=True); shutil.copyfile(p(a[0]), p(a[1]))
elif cmd == "lsf":
    base = p(a[-1])
    if not os.path.isdir(base):
        sys.exit("directory not found")
    for d, _, fs in os.walk(base):
        for x in fs:
            print(os.path.relpath(os.path.join(d, x), base))
elif cmd == "deletefile":
    os.remove(p(a[0]))
""" % remote_root)
        os.chmod(fake, 0o755)
        old = os.environ["PATH"]
        os.environ["PATH"] = bindir + os.pathsep + old
        try:
            s = self.s(FARM_BACKUP_TO="rclone:gdrive:Farm Backups".replace(" ", "_"), FARM_PRUNE="1")
            sn.new_key(self.key)
            sn.run(s)
            self.assertEqual(len(sn.listing(s)), 1)
            out_file = os.path.join(t, "from-drive.gpkg")
            sn.get(s, "latest", out_file)
            self.assertEqual(sn.get_media(s, os.path.join(t, "media-back")), 2)
            for d, _, fs in os.walk(remote_root):  # the remote only ever holds locked files
                for x in fs:
                    with open(os.path.join(d, x), "rb") as fh:
                        self.assertEqual(fh.read(4), sn.MAGIC)
        finally:
            os.environ["PATH"] = old

    def test_vault_only_when_asked(self):
        t = self.tmp.name
        vdir = os.path.join(t, "my farm", "farm.vault")
        with open(os.path.join(vdir, "vault.json"), "w", encoding="utf-8") as f:
            f.write('{"wrapped": "v1"}')
        sn.new_key(self.key)
        sn.run(self.s())
        self.assertEqual(sn.FolderStore(self.store).keys("vault/"), [])  # off by default
        s = self.s(FARM_SEND_VAULT="1")
        sn.run(s)
        got = sorted(sn.FolderStore(self.store).keys("vault/"))
        self.assertEqual(got, ["vault/secret.bin.fss", "vault/vault.json.fss"])
        with open(os.path.join(vdir, "vault.json"), "w", encoding="utf-8") as f:
            f.write('{"wrapped": "v2"}')  # a new vault password: the newest wrapped keys go every time
        sn.run(s)
        back = os.path.join(t, "vault-back")
        self.assertEqual(sn.get_media(s, back, prefix="vault/"), 2)
        with open(os.path.join(back, "vault.json"), encoding="utf-8") as f:
            self.assertIn("v2", f.read())
        self.assertEqual(sn.get_media(s, back, prefix="vault/"), 0)  # never overwrites

    def test_no_store_set(self):
        with self.assertRaises(sn.SnapshotError):
            sn.run(self.s(FARM_BACKUP_TO=""))


if __name__ == "__main__":
    unittest.main()
