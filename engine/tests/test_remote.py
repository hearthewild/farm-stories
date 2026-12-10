"""serve --remote: the farm on a server behind a private network and a proxy (docs/SELF-HOSTING.md).

Behind a proxy every request comes from 127.0.0.1, so a remote server must never treat it as "this computer": the
vault is refused, as it is for a phone on the farm Wi-Fi. (Undo and the list of changes do work there, for the
computers that use the server as the farm's home.) The jobs that need the farm's own network or a computer don't
start there.
"""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.sync import FarmSync, make_server
from tests.test_import import build_source

CODE = "1234-5678-9012"
LAPTOP_ONLY = ("watch_station", "watch_mail", "watch_backup", "watch_satellite")
EVERYWHERE = ("watch_birds", "watch_daybook", "watch_inat")


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()
            s.farm_sync.close()
        self.tmp.cleanup()

    def start(self, remote):
        patches = {n: mock.patch.object(FarmSync, n) for n in LAPTOP_ONLY + EVERYWHERE}
        started = {n: p.start() for n, p in patches.items()}
        try:
            srv = make_server(self.farm, CODE, "127.0.0.1", 0, remote=remote)
        finally:
            for p in patches.values():
                p.stop()
        self.servers.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return "http://127.0.0.1:%d" % srv.server_address[1], started

    def req(self, base, method, path, body=None, code=CODE):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(base + path, data=data, method=method)
        r.add_header("X-Farm-Code", code)
        r.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}")

    def test_remote_has_no_this_computer(self):
        base, _ = self.start(remote=True)
        # undo works on a server for a computer using it (with the farm's computer code), never a phone; the vault
        # never opens there
        from farmstories.homecopy import computer_code
        self.assertEqual(self.req(base, "GET", "/changes", code=computer_code(self.farm))[0], 200)
        self.assertEqual(self.req(base, "GET", "/changes")[0], 403)
        self.assertEqual(self.req(base, "POST", "/changes/undo", {})[0], 403)
        self.assertEqual(self.req(base, "POST", "/vault/setup", {"password": "a long test password"})[0], 403)
        self.assertEqual(self.req(base, "POST", "/vault/open", {"password": "a long test password"})[0], 403)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "farm.vault", "vault.json")))
        # the farm itself still answers, with the code
        self.assertEqual(self.req(base, "GET", "/sync/plants")[0], 200)

    def test_laptop_keeps_this_computer(self):
        base, _ = self.start(remote=False)
        self.assertEqual(self.req(base, "GET", "/changes")[0], 200)

    def test_remote_skips_laptop_jobs(self):
        _, started = self.start(remote=True)
        for n in LAPTOP_ONLY:
            self.assertFalse(started[n].called, n)
        for n in EVERYWHERE:
            self.assertTrue(started[n].called, n)

    def test_laptop_runs_every_job(self):
        _, started = self.start(remote=False)
        for n in LAPTOP_ONLY + EVERYWHERE:
            self.assertTrue(started[n].called, n)



class AwayTest(unittest.TestCase):
    def test_serve_refuses_while_the_farm_is_on_the_server(self):
        from farmstories.__main__ import main
        with tempfile.TemporaryDirectory() as t:
            farm = os.path.join(t, "farm.gpkg")
            with open(farm + ".on-server", "wb") as f:
                f.write(b"the farm as it left")
            self.assertEqual(main(["serve", farm, "--host", "127.0.0.1", "--port", "0"]), 3)
            self.assertFalse(os.path.exists(farm))  # no empty farm made beside the real one

if __name__ == "__main__":
    unittest.main()
