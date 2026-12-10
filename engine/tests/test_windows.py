"""Running on Windows as well as a Mac: paths, keys, backups' drives, text files, and how the app stops the farm.

Windows-style paths are checked with ntpath, so these run on a Mac too. The GitHub Actions Windows build runs this
file with the Python bundled into the app (see .github/workflows/windows.yml)."""
import ast
import ntpath
import os
import queue
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request

from farmstories import backup, places, schema
from tests.helpers import OFFLINE_ENV, offline

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = os.path.join(ENGINE, "farmstories")


class PlacesTest(unittest.TestCase):
    def test_private_folders_stay_where_they_were_on_a_mac_and_go_to_appdata_on_windows(self):
        self.assertEqual(places.private_dir(".farmstories", "/h", windows=False), os.path.join("/h", ".farmstories"))
        self.assertEqual(places.private_dir(".config/farmstories", "/h", windows=False),
                         os.path.join("/h", ".config", "farmstories"))
        env = {"APPDATA": os.path.join("X", "Roaming")}
        self.assertEqual(places.private_dir(".farmstories", windows=True, env=env), os.path.join("X", "Roaming", "Farm Stories"))
        # a home given (the tests) wins over the real %APPDATA%, so tests never touch the person's own keys
        self.assertEqual(places.private_dir(".farmstories", "/h", windows=True, env=env),
                         os.path.join("/h", "AppData", "Roaming", "Farm Stories"))

    def test_backup_key_place_is_unchanged_on_a_mac(self):
        p = backup.key_path("/farms/a.gpkg", "/h")
        if places.IS_WINDOWS:
            self.assertTrue(p.startswith(os.path.join("/h", "AppData", "Roaming", "Farm Stories", "backup-keys")))
        else:
            self.assertRegex(p, r"^/h/\.config/farmstories/backup-keys/[0-9a-f]{16}\.key$")
        self.assertEqual(p, backup.key_path("/farms/./a.gpkg", "/h"))

    def test_sqlite_uri_for_windows_paths(self):
        u = places.sqlite_uri
        self.assertEqual(u(r"C:\Users\Asha\Documents\Farm Stories\farm.gpkg", windows=True),
                         "file:///C:/Users/Asha/Documents/Farm%20Stories/farm.gpkg?mode=ro")
        self.assertEqual(u(r"\\nas\farms\farm.gpkg", windows=True), "file:////nas/farms/farm.gpkg?mode=ro")
        self.assertEqual(u(r"D:\Farm #2\100% organic\ಕೃಷಿ.gpkg", windows=True),
                         "file:///D:/Farm%20%232/100%25%20organic/%E0%B2%95%E0%B3%83%E0%B2%B7%E0%B2%BF.gpkg?mode=ro")
        self.assertEqual(u("/Users/a/Farm Stories/farm.gpkg", windows=False),
                         "file:///Users/a/Farm%20Stories/farm.gpkg?mode=ro")

    def test_sqlite_uri_opens_awkward_paths_read_only(self):
        name = "Farm #1 100% ಕೃಷಿ" + ("" if places.IS_WINDOWS else " ?")   # Windows allows no ? in a name
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, name, "farm.gpkg")
            os.makedirs(os.path.dirname(path))
            con = sqlite3.connect(path)
            con.execute("CREATE TABLE t (x)")
            con.execute("INSERT INTO t VALUES (7)")
            con.commit()
            con.close()
            ro = sqlite3.connect(places.sqlite_uri(path), uri=True)
            try:
                self.assertEqual(ro.execute("SELECT x FROM t").fetchone(), (7,))
                with self.assertRaises(sqlite3.OperationalError):
                    ro.execute("INSERT INTO t VALUES (8)")
            finally:
                ro.close()
            self.assertEqual(os.listdir(os.path.dirname(path)), ["farm.gpkg"])   # no stray file beside it

    def test_inside_on_windows(self):
        ins = lambda a, b: places.inside(a, b, ntpath)  # noqa: E731
        self.assertTrue(ins(r"C:\R\farm.media\a.jpg", r"C:\R"))
        self.assertTrue(ins(r"c:\r\Farm.Media\a.jpg", r"C:\R"))                 # one folder, whatever the case
        self.assertFalse(ins(r"C:\R\farm.media\..\..\evil.txt", r"C:\R"))       # \ climbs out on Windows
        self.assertFalse(ins(ntpath.join(r"C:\R\farm.media", r"C:\Windows\evil.dll"), r"C:\R"))
        self.assertFalse(ins(r"D:\Backups", r"C:\Farm"))                         # another drive: outside, no error
        self.assertFalse(ins(r"C:\Rx\a", r"C:\R"))
        self.assertTrue(places.inside("/a/b/c", "/a/b"))
        self.assertFalse(places.inside("/a/bc", "/a/b"))

    def test_drive_root(self):
        self.assertEqual(places.drive_root(r"E:\Farm Stories backups"), "E:\\")
        self.assertEqual(places.drive_root(r"\\nas\share\backups"), "\\\\nas\\share\\")
        self.assertEqual(places.drive_root("/Volumes/Stick/backups"), "")
        if not places.IS_WINDOWS:
            self.assertEqual(places.windows_drives(), [])


class BackupPlacesOnWindowsTest(unittest.TestCase):
    def test_a_folder_on_a_missing_drive_waits_for_it(self):
        with self.assertRaises(backup.BackupError) as e:
            backup.drive_ready(r"Q:\Farm Stories backups", windows=True)
        self.assertIn("Q:", str(e.exception))
        if not places.IS_WINDOWS:   # on Windows looking for a share that isn't there can take a while
            with self.assertRaises(backup.BackupError) as e:
                backup.drive_ready(r"\\nas-not-here\share\backups", windows=True)
            self.assertIn("can't be reached", str(e.exception))
        backup.drive_ready(tempfile.gettempdir(), windows=True)   # on this computer's own disk: fine

    def test_windows_cloud_folders_and_drives_are_offered(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, od, work, g, e = (os.path.join(tmp, n) for n in ("home", "OneDrive", "OneDrive - Farm Co", "G", "E"))
            for d in (os.path.join(home, "iCloudDrive"), os.path.join(home, "Dropbox"), od, work,
                      os.path.join(g, "My Drive"), e):
                os.makedirs(d)
            found = backup.cloud_folders(home, volumes=os.path.join(tmp, "no-volumes"),
                                         env={"OneDrive": od, "OneDriveConsumer": od, "OneDriveCommercial": work},
                                         drives=[{"root": g, "kind": "fixed"}, {"root": e, "kind": "removable"}])
            self.assertEqual([f["name"] for f in found],
                             ["OneDrive", "OneDrive (work)", "iCloud Drive", "Dropbox", "Google Drive (%s)" % g, "%s (drive)" % e])
            self.assertEqual(found[0]["path"], os.path.join(od, "Farm Stories backups"))
            self.assertEqual(found[4]["path"], os.path.join(g, "My Drive", "Farm Stories backups"))
            self.assertEqual(found[5].get("drive"), "1")
            self.assertNotIn("drive", found[4])


def _calls(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            yield node, (f.id if isinstance(f, ast.Name) else None), (f.attr if isinstance(f, ast.Attribute) else None), f


class SourceRulesTest(unittest.TestCase):
    """Rules a Mac never trips over and Windows does, checked in the engine's source."""

    def sources(self):
        for root, _, files in os.walk(PACKAGE):
            for n in files:
                if n.endswith(".py"):
                    p = os.path.join(root, n)
                    with open(p, encoding="utf-8") as f:
                        text = f.read()
                    yield os.path.relpath(p, ENGINE), text, ast.parse(text, p)

    def test_text_files_say_their_encoding(self):
        # Windows opens text as cp1252 unless told: a farm name in Kannada or Tamil would not save or read back
        bad = []
        for rel, _, tree in self.sources():
            for node, name, attr, f in _calls(tree):
                kws = {k.arg for k in node.keywords}
                if name == "open" or (attr == "fdopen" and isinstance(f.value, ast.Name) and f.value.id == "os"):
                    mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
                    text = mode is None or (isinstance(mode, ast.Constant) and "b" not in mode.value)
                    if text and "encoding" not in kws:
                        bad.append("%s:%d" % (rel, node.lineno))
                elif attr in ("read_text", "write_text") and "encoding" not in kws:
                    bad.append("%s:%d" % (rel, node.lineno))
        self.assertEqual(bad, [], "open these with encoding=\"utf-8\"")

    def test_files_written_byte_for_byte(self):
        # os.open without O_BINARY turns \n into \r\n on Windows (a 32-byte key would come back longer)
        bad = []
        for rel, _, tree in self.sources():
            for node, _, attr, f in _calls(tree):
                if attr == "open" and isinstance(f.value, ast.Name) and f.value.id == "os" and len(node.args) > 1:
                    flags = ast.unparse(node.args[1])
                    if "O_WRONLY" in flags and "O_BINARY" not in flags:
                        bad.append("%s:%d" % (rel, node.lineno))
        self.assertEqual(bad, [])

    def test_sqlite_uris_come_from_places(self):
        bad = ["%s:%d" % (rel, i + 1) for rel, text, _ in self.sources()
               for i, line in enumerate(text.splitlines()) if re.search(r"[\"']file:%s", line)]
        self.assertEqual(bad, [], "use places.sqlite_uri(path)")

    def test_no_unix_only_calls(self):
        bad = []
        for rel, text, _ in self.sources():
            for i, line in enumerate(text.splitlines()):
                if re.search(r"\b(os\.fork|os\.getuid|os\.killpg|signal\.SIGKILL|signal\.alarm|import fcntl|import pwd|osascript)\b|strftime\([^)]*%-", line):
                    bad.append("%s:%d" % (rel, i + 1))
        self.assertEqual(bad, [])


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class StopWhenStdinClosesTest(unittest.TestCase):
    """The desktop app runs `python -m farmstories serve` with its input on a pipe and closes the pipe to stop it:
    the only clean way on Windows, and it also stops the farm if the app crashes."""

    def test_closing_the_input_stops_the_farm_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            farm = os.path.join(tmp, "Farm Stories ಕೃಷಿ #1", "farm.gpkg")
            os.makedirs(os.path.dirname(farm))
            con = sqlite3.connect(farm)
            schema.create_farm_file(con, "Test ಕೃಷಿ", "d", "2026-12-10T00:00:00Z")
            con.commit()
            con.close()
            port = _free_port()
            env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "FARMSTORIES_SERVER_"))}
            env.update(PYTHONUTF8="1", FARMSTORIES_STOP_ON_EOF="1", FARMSTORIES_KEYDIR=os.path.join(tmp, "keys"))
            env.update(OFFLINE_ENV)   # its background jobs run, as in the app, but never reach the internet
            # as the app starts it (farm.rs); the bundled Python ignores PYTHON* settings, hence -X utf8 as well
            p = subprocess.Popen([sys.executable, "-X", "utf8", "-u", "-m", "farmstories", "serve", farm, "--host", "127.0.0.1",
                                  "--port", str(port)], cwd=ENGINE, env=env, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            lines: "queue.Queue[str]" = queue.Queue()
            threading.Thread(target=lambda: [lines.put(b.decode("utf-8", "replace")) for b in p.stdout], daemon=True).start()
            try:
                out, code = [], None
                while code is None:
                    line = lines.get(timeout=60)
                    out.append(line)
                    m = re.search(r"Pairing code:\s*(\S+)", line)
                    code = m.group(1) if m else None
                r = urllib.request.Request("http://127.0.0.1:%d/sync/hello" % port, headers={"X-Farm-Code": code})
                with urllib.request.urlopen(r, timeout=10) as resp:
                    self.assertIn("Test ಕೃಷಿ", resp.read().decode("utf-8"))
                p.stdin.close()
                self.assertEqual(p.wait(timeout=30), 0, "".join(out))
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
            # wal_checkpoint(TRUNCATE) folds the log into the farm file and leaves it empty (as the SIGTERM stop does)
            wal = farm + "-wal"
            self.assertEqual(os.path.getsize(wal) if os.path.exists(wal) else 0, 0, "the log was not folded back")


if __name__ == "__main__":
    unittest.main()


class WatchersStopWithTheFarmTest(unittest.TestCase):
    """The background watchers (station, birds, mail, backups and the rest) end when the server closes, so nothing
    opens the farm file afterwards: Windows can't move or delete a file that is open."""

    def test_closing_the_server_ends_every_watcher_and_frees_the_file(self):
        from farmstories.sync import make_server
        tmp = tempfile.mkdtemp()
        farm = os.path.join(tmp, "farm.gpkg")
        con = sqlite3.connect(farm)
        schema.create_farm_file(con, "Test", "d", "2026-12-10T00:00:00Z")
        con.commit()
        con.close()
        old = os.environ.get("FARMSTORIES_KEYDIR")
        os.environ["FARMSTORIES_KEYDIR"] = os.path.join(tmp, "keys")
        try:
            with offline():   # the real watchers run, but never reach the internet
                srv = make_server(farm, "1234-5678-9012", "127.0.0.1", 0)
                t = threading.Thread(target=srv.serve_forever, daemon=True)
                t.start()
                self.assertTrue(srv.farm_sync.watchers)
                done = []
                srv.farm_sync._watch(lambda: (srv.farm_sync.stopping.wait(0.5), done.append(1)))  # a job a request starts
                srv.shutdown()
                srv.server_close()
            self.assertEqual([w for w in srv.farm_sync.watchers if w.is_alive()], [])
            self.assertEqual(done, [1])
            import shutil
            shutil.rmtree(tmp)   # fails on Windows while anything still has the farm file open
        finally:
            if old is None:
                os.environ.pop("FARMSTORIES_KEYDIR", None)
            else:
                os.environ["FARMSTORIES_KEYDIR"] = old


class StandardsLookKeepsTheFileClosedTest(unittest.TestCase):
    """The weekly look at the organic standards downloads for up to 90 s a document; the farm file is open only to
    read the last look and to save this one, so a farm closing meanwhile can be moved or deleted (Windows)."""

    def test_the_farm_file_is_closed_during_downloads(self):
        from farmstories import guidelines
        with tempfile.TemporaryDirectory() as tmp:
            farm = os.path.join(tmp, "farm.gpkg")
            con = sqlite3.connect(farm)
            schema.create_farm_file(con, "Test", "d", "2026-12-10T00:00:00Z")
            con.commit()
            con.close()
            opened, closed = [], []

            class Watched(sqlite3.Connection):
                def close(self):
                    closed.append(1)
                    super().close()

            def open_farm():
                opened.append(1)
                return sqlite3.connect(farm, factory=Watched)

            def fetch(url, head):
                self.assertEqual(len(opened), len(closed))   # nothing open while downloading
                raise OSError("offline")

            r = guidelines.check(open_farm, os.path.join(tmp, "farm.media"), fetch=fetch)
            self.assertEqual(len(opened), 2)   # once to read, once to save
            self.assertEqual(len(opened), len(closed))
            self.assertTrue(r["found"])
            stop = guidelines.check(open_farm, os.path.join(tmp, "farm.media"), fetch=fetch, stop=lambda: True)
            self.assertTrue(stop["stopped"])
            self.assertEqual(len(opened), 3)   # read only: a stopped look saves nothing
