"""The desktop's "Where is my farm" strip: /sync/status, the devices that synced, and the last backup."""
import json
import os
import unittest
import urllib.error
import urllib.request

from farmstories import devices as dv
from farmstories import snapshot as sn
from tests.test_remote import CODE, RemoteTest

PHONE = {"X-Device": "phone-1234abcd", "X-Device-Name": "Asha%E2%80%99s%20iPhone", "X-Device-Kind": "phone", "X-App-Version": "1.2.0",
         "X-Waiting": "3"}


class DevicesTest(RemoteTest):
    def setUp(self):
        super().setUp()
        dv._last.clear()

    def call(self, base, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(base + path, data=data, method=method)
        r.add_header("X-Farm-Code", CODE)
        r.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            r.add_header(k, v)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}")

    def test_phone_seen_on_the_server_and_renamed(self):
        base, _ = self.start(remote=True)
        self.assertEqual(self.call(base, "GET", "/sync/plants", headers=PHONE)[0], 200)
        st, s = self.call(base, "GET", "/sync/status")
        self.assertEqual(s["where"], "server")
        [d] = s["devices"]
        self.assertEqual((d["uid"], d["name"], d["where"], d["waiting"], d["app_version"]),
                         ("phone-1234abcd", "Asha\u2019s iPhone", "server", 3, "1.2.0"))
        self.assertTrue(d["last_sync"])
        self.assertEqual(self.call(base, "POST", "/sync/devices/phone-1234abcd/name", {"name": "Asha's phone"})[0], 200)
        dv._last.clear()
        self.call(base, "GET", "/sync/plants", headers=dict(PHONE, **{"X-Waiting": "0"}))
        d = self.call(base, "GET", "/sync/status")[1]["devices"][0]
        self.assertEqual((d["name"], d["waiting"]), ("Asha's phone", 0))  # the farmer's name stays
        self.assertEqual(self.call(base, "POST", "/sync/devices/phone-1234abcd/forget", {})[0], 200)
        self.assertEqual(self.call(base, "GET", "/sync/status")[1]["devices"], [])

    def test_the_desktop_itself_is_not_a_device(self):
        base, _ = self.start(remote=False)
        self.call(base, "GET", "/sync/plants")  # no X-Device: the desktop app
        s = self.call(base, "GET", "/sync/status")[1]
        self.assertEqual((s["where"], s["devices"]), ("computer", []))

    def test_status_shows_the_last_backup_and_hand_over(self):
        import sqlite3
        con = sqlite3.connect(self.farm)
        con.executemany("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)",
                        [("server_url", "https://farm-server.example.ts.net:8787"), ("handed_at", "2026-12-10T08:00:00Z")])
        con.commit()
        con.close()
        store = os.path.join(self.tmp.name, "store")
        out = sn.run(sn.settings({"FARM_FILE": self.farm, "FARM_BACKUP_TO": store}))
        self.assertEqual(out["stores"], ["folder on this server"])
        base, _ = self.start(remote=True)
        s = self.call(base, "GET", "/sync/status")[1]
        self.assertEqual(s["server_url"], "https://farm-server.example.ts.net:8787")
        self.assertTrue(s["backup"]["ok"])
        self.assertNotIn(store, json.dumps(s))  # no paths or bucket names shown

    def test_a_client_that_left_is_one_line(self):
        import contextlib
        import io
        self.start(remote=True)
        srv = self.servers[-1]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                raise BrokenPipeError(32, "Broken pipe")
            except BrokenPipeError:
                srv.handle_error(None, ("127.0.0.1", 1234))
        self.assertIn("left before the answer", out.getvalue())
        self.assertEqual(err.getvalue(), "")


del RemoteTest

if __name__ == "__main__":
    unittest.main()

