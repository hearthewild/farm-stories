"""A phone's change or delete never overwrites a newer change made elsewhere (laptop, server, another phone).

The phone sends back the entry's `rev` it last saw; if the entry is different now the engine answers 409 and keeps
what it has. A device that sends no `rev` (the desktop app, an older phone) works as before.
"""
import json
import unittest
import urllib.error
import urllib.request
import uuid

from tests.test_remote import CODE, RemoteTest


class StaleEditTest(RemoteTest):
    def req(self, base, method, path, body=None, headers=None, code=CODE):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(base + path, data=data, method=method)
        r.add_header("X-Farm-Code", code)
        r.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            r.add_header(k, v)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            return ex.code, json.loads(ex.read() or b"{}")

    def new_entry(self, base, text):
        st, e = self.req(base, "POST", "/journal", {"uid": str(uuid.uuid4()), "text": text, "at": "2026-12-10T08:00:00"})
        self.assertEqual(st, 200, e)
        self.assertTrue(e["rev"])
        return e

    def test_change_on_top_of_a_newer_change_is_refused(self):
        base, _ = self.start(remote=True)
        e = self.new_entry(base, "Watered the mango row")
        seen = e["rev"]  # what the phone saw at its last sync
        st, now = self.req(base, "PUT", "/journal/" + e["uid"], {"text": "Watered the mango row, 2 hours"})  # the laptop
        self.assertEqual(st, 200)
        self.assertNotEqual(now["rev"], seen)
        st, _ = self.req(base, "PUT", "/journal/" + e["uid"], {"text": "Watered mangoes", "base": seen})  # the phone
        self.assertEqual(st, 409)
        st, got = self.req(base, "GET", "/journal?from=2026-12-01&limit=50")
        mine = [x for x in got["entries"] if x["uid"] == e["uid"]][0]
        self.assertEqual(mine["text"], "Watered the mango row, 2 hours")  # the newer words stay

    def test_change_from_the_version_seen_goes_through(self):
        base, _ = self.start(remote=True)
        e = self.new_entry(base, "Pruned the guava")
        st, out = self.req(base, "PUT", "/journal/" + e["uid"], {"text": "Pruned the guava trees", "base": e["rev"]})
        self.assertEqual(st, 200)
        st, out2 = self.req(base, "PUT", "/journal/" + e["uid"], {"starred": True, "base": out["rev"]})
        self.assertEqual(st, 200)
        self.assertTrue(out2["starred"])

    def test_delete_of_a_changed_entry_is_refused(self):
        base, _ = self.start(remote=True)
        e = self.new_entry(base, "Fence post down")
        self.req(base, "PUT", "/journal/" + e["uid"], {"text": "Fence post down near the gate"})
        st, _ = self.req(base, "DELETE", "/journal/" + e["uid"], headers={"X-Base-Rev": e["rev"]})
        self.assertEqual(st, 409)
        st, now = self.req(base, "GET", "/journal?from=2026-12-01&limit=50")
        self.assertIn(e["uid"], [x["uid"] for x in now["entries"]])
        st, _ = self.req(base, "DELETE", "/journal/" + e["uid"],
                         headers={"X-Base-Rev": [x for x in now["entries"] if x["uid"] == e["uid"]][0]["rev"]})
        self.assertEqual(st, 200)

    def test_without_a_rev_it_works_as_before(self):
        base, _ = self.start(remote=False)
        e = self.new_entry(base, "Old phone entry")
        self.req(base, "PUT", "/journal/" + e["uid"], {"text": "changed on the laptop"})
        self.assertEqual(self.req(base, "PUT", "/journal/" + e["uid"], {"text": "older phone, no rev"})[0], 200)
        self.assertEqual(self.req(base, "DELETE", "/journal/" + e["uid"])[0], 200)


del RemoteTest  # don't run its tests twice

if __name__ == "__main__":
    unittest.main()
