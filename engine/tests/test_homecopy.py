"""The server is the farm's home; each computer keeps a copy (homecopy.py, docs/SELF-HOSTING.md).

All on a made-up farm: a --remote engine stands in for the server, the front engine for a computer. "Offline" is the
computer's front pointed at a port where nothing answers.
"""
import json
import os
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from farmstories import homecopy as hc
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.sync import FarmSync
from tests.helpers import CODE, no_jobs, serve
from tests.test_import import build_source

FRONT = "2222-3333-4444"
PASSWORD = "a long test password"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class HomeCopyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        os.makedirs(os.path.join(self.tmp.name, "server"))
        self.farm = os.path.join(self.tmp.name, "server", "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        os.makedirs(self.farm[:-5] + ".media", exist_ok=True)
        with open(os.path.join(self.farm[:-5] + ".media", "photo-one.jpg"), "wb") as f:
            f.write(b"\xff\xd8 a made-up photo" * 500)
        # no background jobs, nor the journal's reader, for the whole test: a test never reaches the internet
        self.enterContext(no_jobs(also=("read_waiting",)))
        self.patches = [mock.patch.object(hc, "COPY_MIN_AGE", 0)]
        for p in self.patches:
            p.start()
        self.servers = []
        self.fronts = []
        self.server = self.serve(self.farm, remote=True)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.cc = hc.computer_code(self.farm)   # the farm's computer code: what a computer uses with the server

    def tearDown(self):
        for f in self.fronts:
            f.stopping.set()
            f.stop_inner()
        for s in self.servers:
            s.shutdown()
            s.server_close()
            if hasattr(s, "farm_sync"):
                s.farm_sync.close()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def serve(self, farm, remote):
        srv = serve(farm, CODE, remote=remote)
        self.servers.append(srv)
        return srv

    def front(self, name="mac"):
        f = hc.Front(os.path.join(self.tmp.name, name), self.url, self.cc)
        self.fronts.append(f)
        srv = hc.make_front(f, FRONT, "127.0.0.1", 0)
        self.servers.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return f, "http://127.0.0.1:%d" % srv.server_address[1]

    def req(self, base, method, path, body=None, code=None, raw=None, headers=None):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        r = urllib.request.Request(base + path, data=data, method=method)
        r.add_header("X-Farm-Code", code or (FRONT if "front" in base or base != self.url else CODE))
        r.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            r.add_header(k, v)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read() or b"{}"), dict(resp.headers)
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}"), dict(ex.headers)

    def server_req(self, method, path, body=None, **kw):
        return self.req(self.url, method, path, body, code=self.cc, **kw)

    def journal_texts(self, farm):
        c = sqlite3.connect(farm)
        try:
            return {r[0]: r[1] for r in c.execute("SELECT uid, text FROM journal")}
        finally:
            c.close()

    def offline(self, f):
        f.remote.port = free_port()
        f.tick()
        self.assertFalse(f.online)

    def online(self, f):
        f.remote.port = self.server.server_address[1]
        f.tick()
        self.assertTrue(f.online)

    # ------------------------------------------------------------------ tests
    def test_first_questions_wait_for_the_first_check(self):
        """serve_copy asks the server once before answering the app: its first question is answered from the server
        (not "no copy, can't be reached"), and a wrong code says so."""
        srv = hc.serve_copy(os.path.join(self.tmp.name, "laptop"), self.url, self.cc, FRONT, "127.0.0.1", 0)
        self.servers.append(srv)
        self.fronts.append(srv.front)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        st, body, _h = self.req(base, "GET", "/journal")
        self.assertEqual(st, 200, body)
        f = hc.Front(os.path.join(self.tmp.name, "wrong"), self.url, "0000-0000-0000")
        self.fronts.append(f)
        f.check()
        self.assertFalse(f.online)
        st, _h, body = f.local("GET", "/journal", None, {})
        self.assertEqual(st, 503)
        self.assertIn("code is not right", body.decode())

    def test_a_phone_code_cannot_carry_off_or_replace_the_farm(self):
        """The pairing code (any phone) reads and logs; only the farm's computer code copies, moves or overwrites it."""
        for m, path, body in (("GET", "/sync/home", None), ("GET", "/sync/copy/pieces", None),
                              ("GET", "/sync/copy/files?set=media", None), ("GET", "/sync/home/since?t=2020-01-01T00", None),
                              ("POST", "/sync/vault/meta", {"old": None, "new": "{}"}),
                              ("POST", "/sync/home/release", {"device": "x", "name": "x"}),
                              ("POST", "/sync/home/receive/start", {})):
            st, out, _h = self.req(self.url, m, path, body, code=CODE)
            self.assertEqual(st, 403, path)
            self.assertTrue(out.get("computer_code_needed"), path)
        st, _o, _h = self.req(self.url, "PUT", "/sync/copy/file?set=media&name=x.jpg", raw=b"x", code=CODE)
        self.assertEqual(st, 403)
        self.assertEqual(self.req(self.url, "GET", "/journal", code=CODE)[0], 200)        # a phone still reads
        self.assertEqual(self.server_req("GET", "/sync/copy/pieces")[0], 200)              # the computer code copies
        self.assertEqual(self.req(self.url, "GET", "/sync/computer-code", code=CODE)[0], 403)   # never from a server
        self.assertNotEqual(self.cc, CODE)
        # a computer holding a copy of the farm (or a file it left from) finds the code there, whatever was typed
        f, _base = self.front("typed-the-pairing-code")
        f.refresh()
        g = hc.Front(os.path.join(self.tmp.name, "typed-the-pairing-code"), self.url, CODE)
        self.fronts.append(g)
        self.assertEqual(g.remote.code, self.cc)

    def test_copy_by_pieces_and_files(self):
        f, _base = self.front()
        f.tick()   # online: first copy
        self.assertTrue(os.path.isfile(f.copy.farm))
        self.assertTrue(os.path.isfile(os.path.join(f.copy.root("media"), "photo-one.jpg")))
        c = sqlite3.connect(f.copy.farm)
        n = c.execute("SELECT count(*) FROM plantings").fetchone()[0]
        c.close()
        c = sqlite3.connect(self.farm)
        self.assertEqual(n, c.execute("SELECT count(*) FROM plantings").fetchone()[0])
        c.close()
        # a change on the server: only some pieces travel the next time
        self.server_req("POST", "/journal", {"text": "Rain in the night"})
        f.copy.state["want"] = True
        f.tick()
        self.assertIn("Rain in the night", self.journal_texts(f.copy.farm).values())

    def test_online_through_offline_outbox_and_back(self):
        f, base = self.front()
        f.tick()
        self.assertTrue(f.local_first)          # this server makes the same ids: changes are made here first
        st, _out, _h = self.req(base, "POST", "/journal", {"text": "Online words"})
        self.assertEqual(st, 200)
        self.assertIn("Online words", self.journal_texts(f.copy.farm).values())   # at once, on the copy
        f.tick()                                                                   # behind the scenes
        self.assertIn("Online words", self.journal_texts(self.farm).values())
        self.offline(f)
        # reads come from the copy
        self.assertEqual(self.req(base, "GET", "/sync/plants")[0], 200)
        # a field change is kept and shown
        st, out, hd = self.req(base, "POST", "/journal", {"text": "Written offline"})
        self.assertEqual(st, 200)
        self.assertEqual(hd.get("X-Waiting-To-Send"), "1")
        self.assertIn("Written offline", self.journal_texts(f.copy.farm).values())
        self.assertNotIn("Written offline", self.journal_texts(self.farm).values())
        uid = out["uid"]
        # anything else waits for the farm
        st, out, _h = self.req(base, "POST", "/plants/kinds/merge", {"keep": "a", "drop": "b"})
        self.assertEqual(st, 503)
        self.assertTrue(out.get("offline"))
        # back online: sent once, with the id it had here
        self.online(f)
        self.assertEqual(self.journal_texts(self.farm).get(uid), "Written offline")
        self.assertEqual(f.outbox.waiting(), 0)

    # ------------------------------------------------------------------ local-first (the server makes the same ids)
    def rows(self, farm, sql):
        c = sqlite3.connect(farm)
        try:
            return sorted(tuple(r) for r in c.execute(sql))
        finally:
            c.close()

    def test_local_first_changes_show_at_once_and_reach_the_farm_the_same(self):
        f, base = self.front()
        f.tick()
        self.assertTrue(f.local_first)
        st, out, hd = self.req(base, "POST", "/map/plant", {"lon": 76.0, "lat": 10.0, "what": "Jackfruit", "planted_on": "2026-12-09"})
        self.assertEqual((st, hd.get("X-Offline")), (200, "0"))
        puid = out.get("planting_uid") or out.get("uid")
        q = "SELECT uid FROM plantings WHERE uid='%s'" % puid
        self.assertTrue(self.rows(f.copy.farm, q))
        self.assertFalse(self.rows(self.farm, q))
        # a change to what is there (not allowed offline before): made here, then on the farm
        st, _o, _h = self.req(base, "PUT", "/plants/%s" % puid, {"nickname": "Big one"})
        self.assertEqual(st, 200, _o)
        q3 = "SELECT uid FROM events WHERE subject_uid='%s'" % puid
        q4 = "SELECT key, label FROM change_actions"
        made_here = (self.rows(f.copy.farm, q3), self.rows(f.copy.farm, q4))   # before the farm has them
        self.assertTrue(made_here[0] and made_here[1])
        f.tick()
        self.assertEqual(f.outbox.waiting(), 0)
        q2 = "SELECT uid, spot_uid, species_uid, nickname FROM plantings WHERE uid='%s'" % puid
        self.assertEqual(self.rows(f.copy.farm, q2), self.rows(self.farm, q2))
        self.assertEqual(self.rows(self.farm, q2)[0][3], "Big one")
        # the event rows made by the engine itself carry the same ids on both
        self.assertEqual(made_here, (self.rows(self.farm, q3), self.rows(self.farm, q4)))

    def test_undo_on_the_copy_reaches_the_farm_by_key(self):
        f, base = self.front()
        f.tick()
        st, out, hd = self.req(base, "POST", "/journal", {"text": "To be undone"})
        self.assertEqual(st, 200)
        cid = {k.lower(): v for k, v in hd.items()}.get("x-change")
        self.assertTrue(cid and int(cid) >= hc.TOKEN_BASE)   # the app's number, not the copy's
        f.tick()                                               # sent and copied again: the copy's numbers change
        self.assertIn("To be undone", self.journal_texts(self.farm).values())
        st, o, _h = self.req(base, "POST", "/changes/%s/undo" % cid)
        self.assertEqual(st, 200, o)
        live = "SELECT text FROM journal WHERE deleted_at IS NULL"
        self.assertNotIn(("To be undone",), self.rows(f.copy.farm, live))
        f.tick()
        self.assertEqual(f.outbox.failed_count(), 0, f.outbox.items())
        self.assertNotIn(("To be undone",), self.rows(self.farm, live))

    def test_a_change_made_while_copying_is_not_lost(self):
        f, base = self.front()
        f.tick()
        real = f.copy.fetch_farm

        def slow_fetch(remote, seeds):
            got = real(remote, seeds)
            self.req(base, "POST", "/journal", {"text": "Made while copying"})   # lands on the old copy
            return got
        with mock.patch.object(f.copy, "fetch_farm", slow_fetch):
            f.refresh()
        self.assertIn("Made while copying", self.journal_texts(f.copy.farm).values())   # not swapped away
        f.tick()   # sent, then copied again
        self.assertIn("Made while copying", self.journal_texts(self.farm).values())
        self.assertIn("Made while copying", self.journal_texts(f.copy.farm).values())

    def test_a_save_stays_on_screen_while_the_servers_copy_is_a_minute_old(self):
        f, base = self.front()
        f.tick()
        with mock.patch.object(hc, "COPY_MIN_AGE", 60):
            self.req(base, "POST", "/journal", {"text": "First"})
            f.tick()                                       # sent; the server's copy is from before it
            self.req(base, "POST", "/journal", {"text": "Second"})
            for _ in range(3):
                self.assertIn("Second", self.journal_texts(f.copy.farm).values())
                f.tick()
            self.assertIn("Second", self.journal_texts(self.farm).values())
            self.assertIn("Second", self.journal_texts(f.copy.farm).values())
            f.copy.state["copied_ts"] = time.time()        # only the stamp can say there is more
            self.server.farm_sync.server_copy.made -= 61   # a minute later
            f.tick()
            self.assertTrue({"First", "Second"} <= set(self.journal_texts(f.copy.farm).values()))
            self.assertEqual(f.sent, {})
            with mock.patch.object(f, "refresh") as again:  # up to date: not copied over and over
                f.tick()
                f.tick()
            again.assert_not_called()

    def test_a_copy_goes_with_its_own_stamp(self):
        f, base = self.front()
        self.server_req("POST", "/journal", {"text": "One"})
        f.tick()
        with mock.patch.object(hc, "COPY_MIN_AGE", 60):
            self.server_req("POST", "/journal", {"text": "From a phone"})
            f.tick()                                       # still the copy from before
            self.assertNotIn("From a phone", self.journal_texts(f.copy.farm).values())
            self.server.farm_sync.server_copy.made -= 61
            f.tick()                                       # the stamp kept is that copy's, so it looks again
            self.assertIn("From a phone", self.journal_texts(f.copy.farm).values())

    def test_an_older_servers_minute_old_copy_is_looked_at_again(self):
        f, base = self.front()
        f.tick()
        copy, real = self.server.farm_sync.server_copy, hc.ServerCopy.current
        with mock.patch.object(hc, "COPY_MIN_AGE", 60), \
                mock.patch.object(copy, "current", lambda force=False, stamp=None: real(copy, force)):   # says no stamp
            copy.made -= 61
            self.server_req("POST", "/journal", {"text": "One"})
            f.tick()
            self.server_req("POST", "/journal", {"text": "Two"})
            f.tick()
            self.assertNotIn("Two", self.journal_texts(f.copy.farm).values())
            copy.made -= 61
            f.again -= 71
            f.tick()
            self.assertIn("Two", self.journal_texts(f.copy.farm).values())

    def test_taking_the_home_keeps_what_the_farm_refused(self):
        f, base = self.front()
        f.tick()
        f.outbox.add("POST", "/expenses", {"Content-Type": "application/json"}, b'{"day":"x"}', "Money and bills")
        f.tick()
        self.assertEqual([x["state"] for x in f.outbox.items()], ["failed"])
        self.offline(f)
        self.assertEqual(self.req(base, "POST", "/journal", {"text": "Made offline"})[0], 200)
        out = f.take_home(os.path.join(self.tmp.name, "home"))
        self.assertIn("Made offline", self.journal_texts(out["farm"]).values())
        self.assertEqual(out["failed"], 1)
        self.assertEqual([(x["state"], x["label"]) for x in f.state()["outbox"]], [("failed", "Money and bills")])

    def test_a_takeover_brings_what_waits_late_phone_rows_and_what_came_while_copying(self):
        from farmstories import approvals, phonefarm
        f, base = self.front()
        real, late = f.copy.fetch_files, []

        def slow(remote, which, seeds):
            if not late:    # the farm file is here; the photos are still on their way
                late.append(self.server_req("POST", "/journal", {"text": "While the photos came"})[1]["uid"])
            return real(remote, which, seeds)
        with mock.patch.object(f.copy, "fetch_files", slow):
            f.tick()
        f.copy.state["copied_at"] = "2099-01-01T00:00:00Z"      # and this computer's clock is wrong
        c = sqlite3.connect(self.farm)
        approvals.hold(c, "expenses", {"uid": "bill-0001-aaaa", "day": "2026-03-01", "amount": 500, "category": "seeds",
                                       "what": "seeds"}, "phone-worker-1", "A worker")
        phonefarm.take(c, {"tables": {"workers": {"cols": ["uid", "created_at", "updated_at", "name"], "rows": [
            ["worker-0001-aaaa", "2020-01-01T00:00:00Z", "2020-01-01T00:00:00Z", "Person one"]]}}})   # written long before
        c.commit()
        c.close()
        self.offline(f)
        out = f.take_home(os.path.join(self.tmp.name, "home"))
        s = FarmSync(out["farm"])
        try:
            got = hc.step_down_old_server(s, hc.Remote(self.url, self.cc, f.remote.device, "mac"))
            self.assertIn(late[0], self.journal_texts(out["farm"]))
            self.assertEqual((got["added"].get("held_entries"), got["added"].get("workers")), (1, 1))
            c = sqlite3.connect(out["farm"])
            try:
                self.assertEqual(approvals.state(c)["waiting"][0]["uid"], "bill-0001-aaaa")
                since = (hc.dt.datetime.now(hc.dt.timezone.utc) - hc.dt.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
                self.assertIn("workers", phonefarm.changed_since(c, since)["tables"])   # the other phones get it too
            finally:
                c.close()
        finally:
            s.close()

    def test_a_phone_entry_on_the_farm_reaches_the_copy(self):
        f, base = self.front()
        f.tick()
        f.copy.state["news_at"] = None
        self.req(base, "POST", "/journal", {"text": "Mine"})
        f.tick()   # sent and copied: only this computer's own change, nothing new to show
        self.assertIn("Mine", self.journal_texts(f.copy.farm).values())
        self.assertIsNone(f.state()["news_at"])
        news = None
        self.server_req("POST", "/journal", {"text": "From the phone"})
        f.tick()   # the stamp moved: copy again
        self.assertIn("From the phone", self.journal_texts(f.copy.farm).values())
        self.assertNotEqual(f.state()["news_at"], news)   # the app reloads its pages

    def test_an_older_server_is_used_as_before(self):
        f, base = self.front()
        real = f.remote.json

        def old_hello(method, path, *a, **k):
            if path == "/sync/hello":
                return 200, {"app": "Farm Stories", "farm": "x"}
            return real(method, path, *a, **k)
        with mock.patch.object(f.remote, "json", old_hello):
            f.tick()
            self.assertFalse(f.local_first)
            st, _o, _h = self.req(base, "POST", "/journal", {"text": "Straight to the farm"})
            self.assertEqual(st, 200)
            self.assertIn("Straight to the farm", self.journal_texts(self.farm).values())

    def test_outbox_id_is_answered_once(self):
        h = {"X-Outbox-Id": "0f0f0f0f-1111-2222-3333-444444444444"}
        a = self.server_req("POST", "/journal", {"text": "Once"}, headers=h)
        b = self.server_req("POST", "/journal", {"text": "Once"}, headers=h)
        self.assertEqual(a[1]["uid"], b[1]["uid"])
        self.assertEqual(list(self.journal_texts(self.farm).values()).count("Once"), 1)

    def test_vault_opens_on_the_computer_and_goes_up_locked(self):
        f, base = self.front()
        f.tick()
        self.assertEqual(self.req(base, "POST", "/vault/setup", {"password": PASSWORD})[0], 200)
        f.tick()
        c = sqlite3.connect(self.farm)
        meta = c.execute("SELECT value FROM farm_meta WHERE key='vault'").fetchone()
        c.close()
        self.assertIsNotNone(meta)   # the wrapped key went up
        st, out, _h = self.req(base, "PUT", "/docs/upload?kind=land_paper&name=deed.pdf&title=Old%20deed",
                               raw=b"%PDF-1.4 made up", headers={"Content-Type": "application/pdf"})
        self.assertEqual(st, 200, out)
        uid = out["uid"]
        f.tick()
        c = sqlite3.connect(self.farm)
        row = c.execute("SELECT vault, title, file FROM docs WHERE uid=?", (uid,)).fetchone()
        c.close()
        self.assertEqual(row[0], 1)
        self.assertNotEqual(row[1], "Old deed")   # sealed: the server can't read it
        self.assertTrue(os.path.isfile(os.path.join(self.farm[:-5] + ".vault", row[2])))
        self.assertEqual(self.server_req("POST", "/vault/open", {"password": PASSWORD})[0], 403)
        # a second computer gets the locked files and opens the vault with the password
        g, base2 = self.front("windows")
        g.tick()
        self.assertEqual(self.req(base2, "POST", "/vault/open", {"password": PASSWORD})[0], 200)
        docs = self.req(base2, "GET", "/docs")[1]
        self.assertIn("Old deed", json.dumps(docs))

    def test_move_home_here_and_send_back(self):
        f, base = self.front()
        f.tick()
        dest = os.path.join(self.tmp.name, "home")
        st, out, _h = self.req(base, "POST", "/sync/home/take", {"folder": dest})
        self.assertEqual(st, 200, out)
        self.assertEqual(out["how"], "moved")
        farm2 = out["farm"]
        st, out, _h = self.server_req("POST", "/journal", {"text": "To the old home"})
        self.assertEqual(st, 409)
        self.assertEqual(out["home"]["where"], "computer")
        # the computer is the home: it works there, then sends the farm back
        os.environ["FARMSTORIES_SERVER_URL"], os.environ["FARMSTORIES_SERVER_CODE"] = self.url, CODE
        try:
            local = self.serve(farm2, remote=False)
            lbase = "http://127.0.0.1:%d" % local.server_address[1]
            self.assertEqual(self.req(lbase, "POST", "/journal", {"text": "Written at home"}, code=CODE)[0], 200)
            st, out, _h = self.req(lbase, "POST", "/sync/home/send", {}, code=CODE)
            self.assertEqual(st, 200, out)
        finally:
            del os.environ["FARMSTORIES_SERVER_URL"], os.environ["FARMSTORIES_SERVER_CODE"]
        self.assertIn("Written at home", self.journal_texts(self.farm).values())
        self.assertEqual(self.server_req("POST", "/journal", {"text": "Server again"})[0], 200)
        self.assertEqual(self.req(lbase, "POST", "/journal", {"text": "Not here now"}, code=CODE)[0], 409)
        home = self.server_req("GET", "/sync/home")[1]
        self.assertEqual(home["where"], "server")
        self.assertEqual(home["number"], 2)

    def test_takeover_then_old_server_steps_down(self):
        f, base = self.front()
        f.tick()
        self.offline(f)
        self.req(base, "POST", "/journal", {"text": "Offline, then home"})
        # the server took a phone entry after this computer's copy
        time.sleep(1.1)
        self.server_req("POST", "/sync/events", {"device_uid": "phone-test-1", "events": []})
        late = self.server_req("POST", "/journal", {"text": "Late phone words"})[1]["uid"]
        dest = os.path.join(self.tmp.name, "home")
        out = f.take_home(dest)
        self.assertEqual(out["how"], "took over")
        self.assertTrue(out["home"]["old_server_pending"])
        self.assertIn("Offline, then home", self.journal_texts(out["farm"]).values())
        self.assertNotIn(late, self.journal_texts(out["farm"]))
        # the old server answers again
        sync = FarmSync(out["farm"])
        try:
            r = hc.step_down_old_server(sync, hc.Remote(self.url, self.cc, "computer-test", "test"))
        finally:
            sync.close()
        self.assertTrue(r["stepped_down"])
        self.assertEqual(self.journal_texts(out["farm"]).get(late), "Late phone words")
        self.assertEqual(self.server_req("POST", "/journal", {"text": "x"})[0], 409)
        c = sqlite3.connect(out["farm"])
        self.assertNotIn("old_server_pending", hc.home_of(c, "computer"))
        c.close()


if __name__ == "__main__":
    unittest.main()
