import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request

from farmstories import roles, schema
from tests.helpers import CODE, serve

PHONE = "phone-1234-abcd"
BOSS = "phone-boss-9999"


class RolesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Test farm", "d", "2026-12-13T00:00:00Z")
        con.close()
        self.srv = serve(self.farm, test=self, remote=True)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def ask(self, path, device=PHONE, body=None, method=None):
        h = {"X-Farm-Code": CODE, "X-Device": device, "X-Device-Kind": "phone"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def make_worker(self, device=PHONE):
        con = sqlite3.connect(self.farm)
        try:
            roles.set_role(con, device, "worker")
        finally:
            con.close()

    def test_nothing_changes_until_roles_are_set(self):
        self.assertEqual(self.ask("/sync/role"), (200, {"role": "owner"}))
        self.assertEqual(self.ask("/money")[0], 200)

    def test_a_worker_is_not_sent_money_but_can_record(self):
        self.make_worker()
        self.assertEqual(self.ask("/sync/role"), (200, {"role": "worker"}))
        for path in ("/money", "/expenses?from=2026-01-01&to=2026-12-31", "/work/labour?from=2026-12-01&to=2026-12-31",
                     "/controls", "/sync/status", "/farm/costs"):
            st, body = self.ask(path)
            self.assertEqual(st, 403, path)
            self.assertEqual(body.get("role"), "worker")
        q = urllib.parse.quote(json.dumps({"series": [{"key": "money.spent"}], "period": "30d"}))
        self.assertEqual(self.ask("/series/data?q=" + q)[0], 403)
        q = urllib.parse.quote(json.dumps({"series": [{"key": "station.rain"}], "period": "30d"}))
        self.assertEqual(self.ask("/series/data?q=" + q)[0], 200)
        for path in ("/farm/score", "/tasks", "/boards", "/farm/about"):
            self.assertEqual(self.ask(path)[0], 200, path)
        # a bill can be sent, though the money pages aren't shown
        st, _ = self.ask("/expenses", body={"day": "2026-12-13", "amount": 120, "category": "labour", "what": "tea"})
        self.assertLess(st, 403)
        # the farm's own layout is the owner's to change; the phone's own order isn't
        self.assertEqual(self.ask("/boards/layout", body={"screen": "phone", "cards": []})[0], 403)
        self.assertEqual(self.ask("/boards/layout", body={"screen": "phone", "own": True, "cards": []})[0], 200)

    def test_people_come_without_wages_to_a_worker(self):
        st, body = self.ask("/work/places")
        self.assertEqual(st, 200)
        self.make_worker()
        st, body = self.ask("/work/places")
        self.assertEqual(st, 200)
        self.assertTrue(all("day_wage" not in w for w in body.get("workers") or []))

    def test_only_the_owner_sets_roles(self):
        self.make_worker()
        self.assertEqual(self.ask("/sync/devices/%s/role" % BOSS, body={"role": "worker"})[0], 403)
        con = sqlite3.connect(self.farm)
        try:
            roles.set_role(con, BOSS, "manager")
        finally:
            con.close()
        self.assertEqual(self.ask("/sync/roles/new", device=BOSS, body={"role": "worker"})[0], 403)
        con = sqlite3.connect(self.farm)
        try:
            roles.set_role(con, BOSS, "owner")
        finally:
            con.close()
        st, body = self.ask("/sync/roles/new", device=BOSS, body={"role": "worker"})
        self.assertEqual((st, body["new"]), (200, "worker"))
        # now a phone nobody has given a role is a worker's
        self.assertEqual(self.ask("/sync/role", device="phone-new-0001")[1]["role"], "worker")
        st, body = self.ask("/sync/devices/%s/role" % PHONE, device=BOSS, body={"role": "manager"})
        self.assertEqual(body["devices"][PHONE], "manager")
        self.assertEqual(self.ask("/money")[0], 200)

    def test_the_farms_computer_is_always_the_owner(self):
        self.make_worker()
        con = sqlite3.connect(self.farm)
        try:
            roles.set_new(con, "worker")
        finally:
            con.close()
        # a request with the computer code is the farm's own computer
        con = sqlite3.connect(self.farm)
        try:
            ccode = con.execute("SELECT value FROM farm_meta WHERE key='computer_code'").fetchone()
        finally:
            con.close()
        if ccode and ccode[0]:
            req = urllib.request.Request(self.base + "/money", headers={"X-Farm-Code": ccode[0], "X-Device": PHONE})
            with urllib.request.urlopen(req, timeout=20) as r:
                self.assertEqual(r.status, 200)

    def test_a_worker_changes_only_its_own_journal_entries(self):
        def write(uid, device):
            self.assertEqual(self.ask("/journal", device=device, body={"uid": uid, "text": "Mulched the beds", "at": "2026-12-13T09:00:00Z"})[0], 200)
        write("entry-own-0001", PHONE)
        write("entry-boss-0001", BOSS)
        self.make_worker()
        st, body = self.ask("/journal/entry-boss-0001", body={"text": "Not mine"}, method="PUT")
        self.assertEqual((st, "home" in body), (409, False))     # a phone takes 409 as an answer; 403 would stop its sync
        self.assertEqual(self.ask("/journal/entry-boss-0001", method="DELETE")[0], 409)
        self.assertEqual(self.ask("/journal/entry-boss-0001/media?name=a.jpg", body={}, method="PUT")[0], 409)
        for method, path in (("PUT", "/journal/auto"), ("PUT", "/journal/model"), ("POST", "/journal/fill"), ("POST", "/journal/read"),
                             ("POST", "/journal/answer"), ("POST", "/journal/entry-own-0001/read")):
            self.assertEqual(self.ask(path, body={"on": False}, method=method)[0], 403, path)
        self.assertEqual([e["text"] for e in self.ask("/journal")[1]["entries"]], ["Mulched the beds"] * 2)
        write("entry-own-0002", PHONE)
        self.assertEqual(self.ask("/journal/entry-own-0001", body={"text": "Mulched all beds"}, method="PUT")[1]["text"], "Mulched all beds")
        self.assertEqual(self.ask("/journal/entry-own-0001", method="DELETE")[0], 200)
        self.assertEqual(self.ask("/journal/entry-none-0001", method="DELETE")[0], 404)
        # the owner's phone may change anyone's
        self.assertEqual(self.ask("/journal/entry-own-0002", device=BOSS, body={"text": "Put right"}, method="PUT")[0], 200)
        self.assertEqual(self.ask("/journal/entry-own-0002", device=BOSS, method="DELETE")[0], 200)

    def test_a_journal_change_sent_again_is_not_a_clash(self):
        e = self.ask("/journal", body={"uid": "entry-own-0001", "text": "Rain", "at": "2026-12-13T09:00:00Z"})[1]
        change = {"text": " Rain, 12 mm ", "at": "2026-12-13T10:00:00Z", "starred": True, "base": e["rev"]}
        first = self.ask("/journal/entry-own-0001", body=change, method="PUT")
        again = self.ask("/journal/entry-own-0001", body=change, method="PUT")    # its answer was lost
        self.assertEqual((first[0], again[0], again[1]["rev"], again[1]["versions"]), (200, 200, first[1]["rev"], 1))
        self.assertEqual(self.ask("/journal/entry-own-0001", body=dict(change, text="Dry"), method="PUT")[0], 409)
        self.assertEqual(self.ask("/journal/entry-own-0001", body=dict(change, starred=False), method="PUT")[0], 409)

    def test_worker_allow_list(self):
        self.assertTrue(roles.worker_may("POST", "/sync/events"))
        self.assertTrue(roles.worker_may("GET", "/farm/media/abc.jpg"))
        self.assertTrue(roles.worker_may("POST", "/book/work_days"))
        self.assertFalse(roles.worker_may("POST", "/book/workers"))
        self.assertFalse(roles.worker_may("GET", "/money"))
        self.assertFalse(roles.worker_may("POST", "/controls/switch"))
        self.assertFalse(roles.worker_may("POST", "/talk/settings"))


if __name__ == "__main__":
    unittest.main()
