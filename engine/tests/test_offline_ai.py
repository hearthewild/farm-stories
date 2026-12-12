"""Offline AI setup (#42): the system check with made-up computers, the asked-only download, and a journal that waits
quietly until a model is there."""
import os
import sqlite3
import tempfile
import threading
import unittest

from farmstories import journal, offline_ai
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.test_import import build_source


def computer(ram, disk, gpu=None):
    return {"ram_gb": ram, "disk_free_gb": disk, "gpu_gb": gpu, "apple_silicon": False, "models_dir": "/x"}


def fits(sysinfo):
    return {f["model"]: f for f in (offline_ai.fit(m, sysinfo) for m in offline_ai.MODELS)}


class SystemCheckTest(unittest.TestCase):
    def test_the_table_is_complete(self):
        for m in offline_ai.MODELS:
            self.assertTrue({"model", "download_gb", "ram_min_gb", "ram_good_gb", "about"} <= set(m))
            self.assertLessEqual(m["ram_min_gb"], m["ram_good_gb"])
        sizes = [m["download_gb"] for m in offline_ai.MODELS]
        self.assertEqual(sizes, sorted(sizes))     # smallest first: suggest() relies on it

    def test_a_big_computer_gets_the_big_model(self):
        f = fits(computer(32, 200))
        self.assertEqual(f["qwen3:14b"]["level"], "good")
        self.assertTrue(f["qwen3:14b"]["can_download"])
        self.assertEqual(offline_ai.suggest(list(f.values())), "qwen3:14b")

    def test_eight_gigabytes_says_it_plainly_and_suggests_smaller(self):
        f = fits(computer(8, 200))
        self.assertEqual(f["qwen3:14b"]["level"], "no")
        self.assertIn("probably can't run this model well", f["qwen3:14b"]["words"])
        self.assertFalse(f["qwen3:14b"]["can_download"])
        self.assertEqual(f["qwen3:8b"]["level"], "slow")
        self.assertEqual(offline_ai.suggest(list(f.values())), "qwen3:4b")

    def test_too_little_memory_for_any_means_claude(self):
        f = fits(computer(4, 200))
        self.assertTrue(all(x["level"] == "no" for x in f.values()))
        self.assertIsNone(offline_ai.suggest(list(f.values())))

    def test_too_little_disk_means_no_download(self):
        f = fits(computer(32, 6))
        self.assertFalse(f["qwen3:14b"]["disk_ok"])
        self.assertFalse(f["qwen3:14b"]["can_download"])
        self.assertIn("Not enough free disk", f["qwen3:14b"]["words"])
        self.assertTrue(f["qwen3:4b"]["can_download"])
        self.assertEqual(offline_ai.suggest(list(f.values())), "qwen3:4b")

    def test_a_graphics_card_with_its_own_memory_counts(self):
        self.assertEqual(fits(computer(8, 200, gpu=24))["qwen3:14b"]["level"], "good")

    def test_unknown_memory_is_said_not_guessed(self):
        f = fits(computer(None, None))["qwen3:14b"]
        self.assertEqual(f["level"], "slow")
        self.assertIn("Couldn't read", f["words"])

    def test_this_computer_reads(self):
        s = offline_ai.system()
        self.assertGreater(s["ram_gb"] or 1, 0)
        self.assertIn("models_dir", s)


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.pull = offline_ai.Pull()
        self.ran = threading.Event()

    def _run(self, model):
        self.pull._set(running=False, done=True, status="success")
        self.ran.set()

    def test_never_without_a_yes(self):
        with self.assertRaisesRegex(ValueError, "without your yes"):
            self.pull.start("qwen3:4b", False, computer(32, 200), run=self._run)
        self.assertFalse(self.ran.is_set())

    def test_only_models_in_the_table(self):
        with self.assertRaises(ValueError):
            self.pull.start("someone/else:70b", True, computer(32, 200), run=self._run)

    def test_not_when_the_disk_is_short(self):
        with self.assertRaisesRegex(ValueError, "Not enough free disk"):
            self.pull.start("qwen3:14b", True, computer(32, 5), run=self._run)

    def test_with_a_yes_it_starts(self):
        st = self.pull.start("qwen3:4b", True, computer(32, 200), run=self._run)
        self.assertEqual(st["model"], "qwen3:4b")
        self.assertTrue(self.ran.wait(5))
        self.assertTrue(self.pull.status()["done"])


class WaitsQuietlyTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        src = os.path.join(d.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        farm = os.path.join(d.name, "farm.gpkg")
        import_gpkg(src, farm, "Test farm")
        self.con = sqlite3.connect(farm)
        self.addCleanup(self.con.close)
        upgrade(self.con)
        journal.set_ai_reads(self.con, True)
        self._real = journal.local_models
        self.addCleanup(setattr, journal, "local_models", self._real)
        self.have = []
        journal.local_models = lambda: list(self.have)

    def test_a_new_farm_is_not_set_up_and_its_first_entry_waits_without_failing(self):
        self.assertEqual(journal.ai_state(self.con), "not_set_up")
        uid = journal.save_entry(self.con, "Mulched the young mangoes")
        self.assertEqual(journal.entry(self.con, uid)["status"], "waiting")
        self.assertIsNone(journal.ai_notice(self.con, "not_set_up"))

    def test_a_model_turns_up_once_with_a_notice(self):
        journal.save_entry(self.con, "Mulched the young mangoes")
        journal.ai_notice(self.con, journal.ai_state(self.con))
        self.have = ["qwen3:8b"]
        state = journal.ai_state(self.con)
        self.assertEqual(state, "on")
        note = journal.ai_notice(self.con, state)
        self.assertIn("qwen3:8b", note)
        self.assertIn("1 entry that waited", note)
        self.assertIsNone(journal.ai_notice(self.con, state))   # once

    def test_a_new_farm_has_ai_off_until_the_farmer_switches_it_on(self):
        self.con.execute("DELETE FROM farm_meta WHERE key='journal_ai'")
        self.con.commit()
        self.assertFalse(journal.ai_reads(self.con))
        uid = journal.save_entry(self.con, "Mulched the young mangoes")
        self.assertEqual(journal.entry(self.con, uid)["reader"], "none")    # kept as written, nothing sent anywhere
        self.assertEqual(journal.ai_state(self.con), "off")

    def test_a_farm_an_ai_already_read_keeps_reading(self):
        self.con.execute("DELETE FROM farm_meta WHERE key='journal_ai'")
        uid = journal.save_entry(self.con, "Mulched the young mangoes")
        self.con.execute("UPDATE journal SET status='read', reader='local:qwen3:14b' WHERE uid=?", (uid,))
        self.con.commit()
        self.assertTrue(journal.ai_reads(self.con))

    def test_choosing_claude_or_switching_off_is_not_not_set_up(self):
        journal.set_model(self.con, "claude-opus-5-5")
        self.assertEqual(journal.ai_state(self.con), "on")
        journal.set_ai_reads(self.con, False)
        self.assertEqual(journal.ai_state(self.con), "off")


    def test_only_the_farms_computers_see_it_and_a_download_needs_a_yes(self):
        import json
        import urllib.error
        import urllib.request
        from unittest import mock
        from farmstories import homecopy as hc
        from farmstories.sync import FarmSync, make_server
        farm = self.con.execute("PRAGMA database_list").fetchone()[2]
        for n in ("watch_station", "watch_mail", "watch_backup", "watch_satellite", "watch_birds", "watch_daybook",
                  "watch_inat", "read_waiting"):
            p = mock.patch.object(FarmSync, n)
            p.start()
            self.addCleanup(p.stop)
        srv = make_server(farm, "1234-5678-9012", "127.0.0.1", 0, remote=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = "http://127.0.0.1:%d/journal/offline-ai" % srv.server_address[1]

        def ask(code, path="", body=None):
            r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                       headers={"X-Farm-Code": code, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(r, timeout=15) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")
        computer = hc.computer_code(farm)
        self.assertEqual(ask("1234-5678-9012")[0], 403)                            # a phone can't
        self.assertEqual(ask("1234-5678-9012", "/pull", {"model": "qwen3:4b", "confirm": True})[0], 403)
        status, got = ask(computer)
        self.assertEqual(status, 200)
        self.assertTrue({"ollama", "system", "models", "suggest", "heavy", "pull"} <= set(got))
        self.assertTrue(got["on_server"])
        status, got = ask(computer, "/pull", {"model": "qwen3:4b"})                # no yes: nothing starts
        self.assertEqual(status, 400)
        self.assertIn("without your yes", got["error"])


if __name__ == "__main__":
    unittest.main()


class InstalledModelsTest(unittest.TestCase):
    """Deleting a model and looking for newer versions: only on a yes, and nothing downloads by itself unless chosen."""

    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.execute("CREATE TABLE farm_meta (key TEXT PRIMARY KEY, value TEXT)")
        offline_ai.UPDATES = offline_ai.Updates()

    def test_library_address(self):
        self.assertEqual(offline_ai._manifest_url("qwen3:14b"), offline_ai.REGISTRY + "library/qwen3/manifests/14b")
        self.assertEqual(offline_ai._manifest_url("llama3.2"), offline_ai.REGISTRY + "library/llama3.2/manifests/latest")
        self.assertEqual(offline_ai._manifest_url("someone/model:7b"), offline_ai.REGISTRY + "someone/model/manifests/7b")
        self.assertIsNone(offline_ai._manifest_url("hf.co/x/y:q4"))

    def test_newer_version_is_a_different_fingerprint(self):
        have = [{"name": "qwen3:14b", "digest": "aaa", "size_gb": 9.3}, {"name": "llama3.2:latest", "digest": "bbb", "size_gb": 2}]
        newer = offline_ai.UPDATES.check(force=True, have=have, fetch=lambda url: "aaa" if "qwen3" in url else "ccc")
        self.assertEqual(newer, {"qwen3:14b": False, "llama3.2:latest": True})
        st = offline_ai.UPDATES.state()
        self.assertTrue(st["checked"])
        self.assertEqual(st["error"], "")
        # within a day nothing is asked again
        self.assertEqual(offline_ai.UPDATES.check(have=have, fetch=lambda url: self.fail("asked again")), newer)

    def test_library_unreachable_says_so(self):
        have = [{"name": "qwen3:14b", "digest": "aaa", "size_gb": 9.3}]
        offline_ai.UPDATES.check(force=True, have=have, fetch=lambda url: None)
        self.assertIn("Couldn't reach", offline_ai.UPDATES.state()["error"])
        self.assertIsNone(offline_ai.UPDATES.state()["checked"])

    def test_automatic_updates_are_off_unless_chosen(self):
        self.assertFalse(offline_ai.auto_updates(self.con))
        offline_ai.set_auto_updates(self.con, True)
        self.assertTrue(offline_ai.auto_updates(self.con))
        offline_ai.set_auto_updates(self.con, False)
        self.assertFalse(offline_ai.auto_updates(self.con))

    def test_delete_needs_a_yes_and_unchooses_the_model(self):
        gone = []
        with self.assertRaises(ValueError):
            offline_ai.delete(self.con, "qwen3:14b", False, run=gone.append)
        self.assertEqual(gone, [])
        journal.set_local_model(self.con, "qwen3:14b")
        offline_ai.delete(self.con, "qwen3:14b", True, run=gone.append)
        self.assertEqual(gone, ["qwen3:14b"])
        self.assertIsNone(self.con.execute("SELECT 1 FROM farm_meta WHERE key='journal_local_model'").fetchone())

    def test_update_of_an_installed_model(self):
        ran = threading.Event()
        st = offline_ai.Pull().start("llama3.2:latest", True, sysinfo={"ram_gb": 32, "disk_free_gb": 100},
                                     run=lambda m: ran.set(), update=True)
        self.assertEqual(st["model"], "llama3.2:latest")
        self.assertTrue(ran.wait(2))
