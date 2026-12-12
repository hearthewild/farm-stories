"""Settings › AI: the farm's AI switch and the farmer's own Claude API key (kept on the computer, never in the farm)."""
import json
import os
import sqlite3
import stat
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest import mock

from farmstories import ai, journal, planner, schema
from tests.helpers import CODE, serve

KEY = "sk-ant-api03-" + "x" * 40 + "AbCd"


class KeyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {"FARMSTORIES_KEYDIR": self.tmp.name, "ANTHROPIC_CONFIG_DIR": os.path.join(self.tmp.name, "anthropic")}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ANTHROPIC_API_KEY", None)

    def test_nothing_set_on_a_new_computer(self):
        self.assertEqual(ai.key_state(), {"set": False, "source": "none", "last4": "", "signin": False})

    def test_saved_key_is_private_and_shown_only_by_its_last_four(self):
        st = ai.set_key("  " + KEY + "\n")
        self.assertEqual(st, {"set": True, "source": "settings", "last4": "AbCd", "signin": False})
        self.assertNotIn(KEY, json.dumps(st))
        mode = stat.S_IMODE(os.stat(ai.key_file()).st_mode)
        if os.name != "nt":
            self.assertEqual(mode, 0o600)
        self.assertEqual(ai.api_key(), KEY)
        self.assertEqual(ai.forget_key(), {"set": False, "source": "none", "last4": "", "signin": False})

    def test_environment_key_is_used_when_none_saved(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": KEY}):
            self.assertEqual(ai.key_state()["source"], "environment")
            ai.set_key(KEY.replace("AbCd", "WxYz"))
            self.assertEqual(ai.key_state()["last4"], "WxYz")          # the one saved in Settings wins

    def test_a_claude_signin_is_shown_but_never_read(self):
        d = os.path.join(self.tmp.name, "anthropic", "credentials")
        os.makedirs(d)
        with open(os.path.join(d, "default.json"), "w") as f:
            f.write("{}")
        self.assertEqual(ai.key_state(), {"set": True, "source": "signin", "last4": "", "signin": True})
        ai.set_key(KEY)                                   # a key saved in Settings wins over the sign-in
        st = ai.key_state()
        self.assertEqual((st["source"], st["signin"]), ("settings", True))

    def test_not_a_key(self):
        for bad in ("", "hello", "sk-ant-short", "sk-ant-api03-" + "x" * 30 + " y"):
            with self.assertRaises(ValueError):
                ai.set_key(bad)


class SwitchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.con = sqlite3.connect(os.path.join(self.tmp.name, "farm.gpkg"))
        self.addCleanup(self.con.close)
        schema.create_farm_file(self.con, "Sunbird Hollow (demo farm)", "d", "2026-12-12T00:00:00Z")

    def test_on_unless_turned_off(self):
        self.assertTrue(ai.on(self.con))
        ai.set_on(self.con, False)
        self.assertFalse(ai.on(self.con))

    def test_off_stops_the_planner_and_the_journal_reader(self):
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('journal_ai', 'on')")
        self.assertTrue(journal.ai_reads(self.con))
        ai.set_on(self.con, False)
        self.assertFalse(journal.ai_reads(self.con))
        asked = []
        with mock.patch.object(planner, "_claude", lambda *a, **k: asked.append(a)), \
                mock.patch.object(planner, "_local", lambda *a, **k: asked.append(a)):
            with self.assertRaises(journal.ReaderUnavailable) as e:
                planner.draft(self.con, ["birds"], use="claude")
        self.assertIn("Settings › AI", str(e.exception))
        self.assertEqual(asked, [])                                     # nothing was sent anywhere


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"FARMSTORIES_KEYDIR": self.tmp.name, "ANTHROPIC_CONFIG_DIR": os.path.join(self.tmp.name, "anthropic")})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ANTHROPIC_API_KEY", None)
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Sunbird Hollow (demo farm)", "d", "2026-12-12T00:00:00Z")
        con.close()
        self.srv = serve(self.farm, test=self)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def req(self, method, path, body=None):
        r = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, method=method)
        r.add_header("X-Farm-Code", CODE)
        r.add_header("Content-Type", "application/json")
        r.add_header("Origin", "tauri://localhost")
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}")

    def test_switch_and_key(self):
        st, r = self.req("GET", "/ai")
        self.assertEqual(st, 200, r)
        self.assertTrue(r["on"])
        self.assertFalse(r["key"]["set"])
        st, r = self.req("PUT", "/ai", {"on": False})
        self.assertEqual((st, r["on"]), (200, False))
        st, r = self.req("PUT", "/ai/key", {"key": KEY})
        self.assertEqual(st, 200, r)
        self.assertEqual(r["key"]["last4"], "AbCd")
        self.assertNotIn(KEY, json.dumps(r))
        st, r = self.req("PUT", "/ai/key", {"key": "nope"})
        self.assertEqual(st, 400)
        st, r = self.req("DELETE", "/ai/key")
        self.assertEqual((st, r["key"]["set"]), (200, False))
        st, r = self.req("POST", "/plan/draft", {"goals": ["birds"], "use": "claude"})
        self.assertEqual(st, 400)
        self.assertIn("Settings › AI", r["error"])


if __name__ == "__main__":
    unittest.main()
