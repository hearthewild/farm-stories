import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request

from farmstories import approvals, roles, schema, talk, whatsapp
from tests.helpers import CODE, serve

PHONE = "phone-1234-abcd"
BOSS = "phone-boss-9999"


class ApprovalsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Test farm", "d", "2026-12-13T00:00:00Z")
        roles.set_role(con, PHONE, "worker")
        con.close()
        self.srv = serve(self.farm, test=self, remote=True)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def ask(self, path, device=PHONE, body=None, method=None, raw=None):
        h = {"X-Farm-Code": CODE, "X-Device": device, "X-Device-Kind": "phone", "X-Device-Name": "Ravi's phone"}
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def count(self, table):
        con = sqlite3.connect(self.farm)
        try:
            return con.execute("SELECT count(*) FROM %s" % table).fetchone()[0]
        finally:
            con.close()

    def turn_on(self, **more):
        st, _ = self.ask("/approvals/settings", device=BOSS, body={"on": True, **more})
        self.assertEqual(st, 200)

    def test_off_by_default_saves_straight_away(self):
        st, body = self.ask("/book/harvest_lots", body={"day": "2026-12-13", "crop": "Pepper", "weight_kg": 12})
        self.assertEqual(st, 200)
        self.assertNotIn("held", body)
        self.assertEqual(self.count("harvest_lots"), 1)

    def plant(self, uid="plant-0001-aaaa", kind="Himalaya Mulberry"):
        return {"planting_uid": uid, "spot_uid": "spot-" + uid[6:], "species": kind, "count": 1,
                "planted_on": "2026-12-15", "lat": 15.5, "lon": 74.0, "accuracy_m": 3, "how": "gps"}

    def test_a_workers_plant_waits_with_its_photo(self):
        self.turn_on()
        moment = {"uid": "evt-0001-aaaa", "at": "2026-12-15T12:00:00Z", "kind": "observation", "notes": "When it was planted",
                  "subject_label": "Himalaya Mulberry", "subject_uid": "plant-0001-aaaa", "lat": 15.5, "lon": 74.0,
                  "media": [{"uid": "pic-0001-aaaa", "ext": "jpg"}]}
        other = {"uid": "evt-0002-bbbb", "at": "2026-12-15T12:00:00Z", "kind": "observation", "notes": "A bird"}
        st, r = self.ask("/sync/shapes", body={"device_uid": PHONE, "shapes": [], "plants": [self.plant()]})
        self.assertEqual((st, r["accepted"], r["held"]), (200, ["plant-0001-aaaa"], ["plant-0001-aaaa"]))
        st, r = self.ask("/sync/events", body={"device_uid": PHONE, "events": [moment, other]})
        self.assertEqual((st, sorted(r["accepted"])), (200, ["evt-0001-aaaa", "evt-0002-bbbb"]))
        st, _ = self.ask("/sync/media/pic-0001-aaaa.jpg", raw=b"\xff\xd8 a plant", method="PUT")
        self.assertEqual(st, 200)
        self.assertEqual((self.count("plantings"), self.count("events")), (0, 1))   # only the bird
        st, s = self.ask("/approvals", device=BOSS)
        self.assertIn("Plant: Himalaya Mulberry", s["waiting"][0]["line"])
        self.assertIn("with a photo", s["waiting"][0]["line"])
        self.assertIn("Himalaya Mulberry", self.ask("/approvals/mine")[1]["waiting"][0]["line"])
        st, s = self.ask("/approvals/plant-0001-aaaa/approve", device=BOSS, body={})
        self.assertEqual((st, len(s["waiting"])), (200, 0))
        con = sqlite3.connect(self.farm)
        try:
            kind = con.execute("SELECT sp.common_name FROM plantings p JOIN species sp ON sp.uid=p.species_uid "
                               "WHERE p.uid='plant-0001-aaaa'").fetchone()[0]
            self.assertEqual(kind, "Himalaya Mulberry")
            ev = con.execute("SELECT subject_uid FROM events WHERE uid='evt-0001-aaaa'").fetchone()
            self.assertEqual(ev[0], "plant-0001-aaaa")
            path, sha = con.execute("SELECT path, sha256 FROM media WHERE uid='pic-0001-aaaa'").fetchone()
            self.assertTrue(sha)
        finally:
            con.close()
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, path)))

    def test_a_plant_sent_back(self):
        self.turn_on()
        self.ask("/sync/shapes", body={"device_uid": PHONE, "plants": [self.plant()]})
        st, s = self.ask("/approvals/plant-0001-aaaa/send-back", device=BOSS, body={"reason": "That is a Ber"})
        self.assertEqual(st, 200)
        self.assertEqual(self.count("plantings"), 0)
        self.assertEqual(self.ask("/approvals/mine")[1]["sent_back"][0]["reason"], "That is a Ber")

    def test_owners_plants_are_saved_straight_away(self):
        self.turn_on()
        st, r = self.ask("/sync/shapes", device=BOSS, body={"device_uid": BOSS, "plants": [self.plant()]})
        self.assertEqual((st, r["accepted"]), (200, ["plant-0001-aaaa"]))
        self.assertEqual(self.count("plantings"), 1)

    def test_held_then_approved_with_its_photo(self):
        self.turn_on()
        bill = {"uid": "bill-0001-aaaa", "day": "2026-12-13", "amount": 450, "category": "labour", "what": "Weeding"}
        st, body = self.ask("/expenses", body=bill)
        self.assertEqual((st, body.get("held")), (200, True))
        self.assertEqual(self.count("expenses"), 0)
        st, _ = self.ask("/expenses/bill-0001-aaaa/receipt?name=bill.jpg", raw=b"\xff\xd8 a photo", method="PUT")
        self.assertEqual(st, 200)
        # sent again by the phone (it lost the answer): still one
        self.assertEqual(self.ask("/expenses", body=bill)[1].get("state"), "waiting")
        # the worker sees it waiting; the owner sees it with the count
        self.assertEqual(len(self.ask("/approvals/mine")[1]["waiting"]), 1)
        self.assertEqual(self.ask("/approvals")[0], 403)          # not the worker's to decide
        st, s = self.ask("/approvals", device=BOSS)
        self.assertEqual(len(s["waiting"]), 1)
        self.assertIn("450", s["waiting"][0]["line"])
        self.assertEqual(self.ask("/sync/status", device=BOSS)[1]["waiting_ok"], 1)
        self.assertEqual(self.ask("/approvals/bill-0001-aaaa/approve", body={})[0], 403)
        st, s = self.ask("/approvals/bill-0001-aaaa/approve", device=BOSS, body={})
        self.assertEqual((st, len(s["waiting"])), (200, 0))
        self.assertEqual(self.count("expenses"), 1)
        con = sqlite3.connect(self.farm)
        try:
            self.assertEqual(con.execute("SELECT count(*) FROM media WHERE event_uid='bill-0001-aaaa'").fetchone()[0], 1)
        finally:
            con.close()
        self.assertEqual(self.ask("/approvals/bill-0001-aaaa/approve", device=BOSS, body={})[0], 400)

    def test_sent_back_with_a_reason(self):
        self.turn_on()
        st, body = self.ask("/book/work_days", body={"day": "2026-12-13", "person": "Ravi", "days": 2})
        uid = body["uid"]
        self.assertEqual(self.ask("/approvals/%s/send-back" % uid, device=BOSS, body={})[0], 400)   # say why
        st, _ = self.ask("/approvals/%s/send-back" % uid, device=BOSS, body={"reason": "It was one day, not two"})
        self.assertEqual(st, 200)
        self.assertEqual(self.count("work_days"), 0)
        mine = self.ask("/approvals/mine")[1]
        self.assertEqual(mine["sent_back"][0]["reason"], "It was one day, not two")
        self.assertEqual(self.ask("/approvals/%s/forget" % uid, body={})[0], 200)
        self.assertEqual(self.ask("/approvals/mine")[1]["sent_back"], [])

    def test_a_trusted_phone_saves_straight_away(self):
        self.turn_on(device=PHONE, trusted=True)
        st, body = self.ask("/book/harvest_lots", body={"day": "2026-12-13", "crop": "Pepper", "weight_kg": 3})
        self.assertNotIn("held", body)
        self.assertEqual(self.count("harvest_lots"), 1)

    def test_a_mistake_is_told_at_once(self):
        self.turn_on()
        st, body = self.ask("/expenses", body={"day": "2026-12-13", "amount": "lots"})
        self.assertEqual(st, 400)

    def test_the_assistant_holds_a_workers_drafts(self):
        con = sqlite3.connect(self.farm)
        try:
            approvals.set_settings(con, {"on": True})
            past = [{"role": "user", "text": "picked 20 kg pepper"},
                    {"role": "farm", "text": "Shall I save it?", "drafts": [
                        {"kind": "harvest", "day": "2026-12-13", "crop": "Pepper", "weight_kg": 20, "state": "draft"},
                        {"kind": "note", "text": "rain in the evening", "state": "draft"}]}]
            con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (talk._key("dev:" + PHONE), json.dumps(past)))
            con.commit()
            held = lambda d: approvals.hold_draft(con, d, PHONE, "Ravi")   # noqa: E731
            r = talk.save(con, 1, who="dev:" + PHONE, by="Ravi", hold=held)
            states = [d["state"] for d in r["messages"][-1]["drafts"]]
            self.assertEqual(states[0], "held")
            self.assertEqual(con.execute("SELECT count(*) FROM harvest_lots").fetchone()[0], 0)
            uid = approvals.state(con)["waiting"][0]["uid"]
            approvals.approve(con, self.tmp.name, uid, "owner")
            self.assertEqual(con.execute("SELECT count(*) FROM harvest_lots").fetchone()[0], 1)
        finally:
            con.close()

    def test_whatsapp_people_can_be_trusted(self):
        con = sqlite3.connect(self.farm)
        try:
            s = whatsapp.add_person(con, "+91 98765 43210", "Ravi", "work", trusted=True)
            self.assertTrue(s["people"][0]["trusted"])
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main()
