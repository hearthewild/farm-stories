import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request

from farmstories import approvals, changes, roles, schema, talk, whatsapp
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
        approvals.schema(con)   # as on a farm that has used it: Recent changes watches the tables it finds at the start
        con.commit()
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

    def test_the_owner_sees_the_photo_and_what_was_entered_before_deciding(self):
        self.turn_on()
        self.ask("/sync/shapes", body={"device_uid": PHONE, "shapes": [], "plants": [{**self.plant(), "variety": "Long", "notes": "By the wall"}]})
        self.ask("/sync/events", body={"device_uid": PHONE, "events": [
            {"uid": "evt-0001-aaaa", "at": "2026-12-15T12:00:00Z", "kind": "observation", "subject_uid": "plant-0001-aaaa",
             "media": [{"uid": "pic-0001-aaaa", "ext": "jpg"}]}]})
        self.ask("/sync/media/pic-0001-aaaa.jpg", raw=b"\xff\xd8 a plant", method="PUT")
        e = self.ask("/approvals", device=BOSS)[1]["waiting"][0]
        self.assertEqual((e["body"]["variety"], e["body"]["notes"], e["body"]["lat"]), ("Long", "By the wall", 15.5))
        self.assertNotIn("file", e["media"][0])
        path = "/approvals/plant-0001-aaaa/photo/"

        def get(name, device):
            req = urllib.request.Request(self.base + path + name, headers={"X-Farm-Code": CODE, "X-Device": device, "X-Device-Kind": "phone"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    return r.status, r.headers["Content-Type"], r.read()
            except urllib.error.HTTPError as x:
                return x.code, None, b""
        self.assertEqual(get(e["media"][0]["name"], BOSS), (200, "image/jpeg", b"\xff\xd8 a plant"))
        self.assertEqual(get(e["media"][0]["name"], PHONE)[0], 403)
        self.assertEqual(get("..%2F..%2Ffarm.gpkg", BOSS)[0], 404)
        self.assertEqual(get("other.jpg", BOSS)[0], 404)

    def test_a_plant_declined_is_discarded(self):
        self.turn_on()
        for uid in ("plant-0001-aaaa", "plant-0002-bbbb"):
            self.ask("/sync/shapes", body={"device_uid": PHONE, "shapes": [], "plants": [self.plant(uid)]})
        self.ask("/sync/events", body={"device_uid": PHONE, "events": [
            {"uid": "evt-0001-aaaa", "at": "2026-12-15T12:00:00Z", "kind": "observation", "subject_uid": "plant-0001-aaaa",
             "media": [{"uid": "pic-0001-aaaa", "ext": "jpg"}]}]})
        self.ask("/sync/media/pic-0001-aaaa.jpg", raw=b"\xff\xd8 a plant", method="PUT")
        held = os.path.join(self.tmp.name, "farm.media", "held")
        self.assertEqual(len(os.listdir(held)), 1)
        self.assertEqual(self.ask("/approvals/plant-0001-aaaa/decline", body={})[0], 403)      # not the worker's to decide
        st, s = self.ask("/approvals/plant-0001-aaaa/decline", device=BOSS, body={})
        self.assertEqual((st, len(s["waiting"])), (200, 1))
        self.assertEqual(len(os.listdir(held)), 1)   # still there for an Undo; _sweep takes it away later
        self.assertEqual(self.ask("/approvals/plant-0002-bbbb/decline", device=BOSS, body={"reason": "entered twice"})[0], 200)
        mine = self.ask("/approvals/mine")[1]
        self.assertEqual((mine["waiting"], sorted(e["reason"] for e in mine["sent_back"])),
                         ([], ["Declined. Nothing to do again.", "Declined: entered twice"]))
        self.assertEqual(self.ask("/approvals/plant-0001-aaaa/approve", device=BOSS, body={})[0], 400)
        self.assertEqual((self.count("plantings"), self.count("events")), (0, 0))

    def test_a_plant_sent_back(self):
        self.turn_on()
        self.ask("/sync/shapes", body={"device_uid": PHONE, "plants": [self.plant()]})
        st, s = self.ask("/approvals/plant-0001-aaaa/send-back", device=BOSS, body={"reason": "That is a Ber"})
        self.assertEqual(st, 200)
        self.assertEqual(self.count("plantings"), 0)
        self.assertEqual(self.ask("/approvals/mine")[1]["sent_back"][0]["reason"], "That is a Ber")

    def field(self, col, uid="plant-0001-aaaa"):
        con = sqlite3.connect(self.farm)
        try:
            return con.execute("SELECT %s FROM plantings WHERE uid=?" % col, (uid,)).fetchone()[0]
        finally:
            con.close()

    def recent(self):
        con = sqlite3.connect(self.farm)
        try:
            return changes.listing(con, 3)["changes"]
        finally:
            con.close()

    def test_a_workers_change_to_a_plant_waits(self):
        self.ask("/sync/shapes", device=BOSS, body={"device_uid": BOSS, "plants": [self.plant(kind="Breadfruit")]})
        self.turn_on()
        kinds, events = self.count("species"), self.count("events")
        change = {"edit_uid": "edit-0001-aaaa", "variety": "Seedless", "count": 2, "kind": "Jackfruit", "health": "Stressed"}
        for _ in range(2):      # sent again after a lost answer: still one
            st, r = self.ask("/plants/plant-0001-aaaa", body=change, method="PUT")
            self.assertEqual((st, r["held"]), (200, True))
        self.assertEqual((self.field("variety"), self.count("species"), self.count("events")), (None, kinds, events))
        w = self.ask("/approvals", device=BOSS)[1]["waiting"]
        self.assertEqual(len(w), 1)
        for x in ("Change Breadfruit #1", "kind Jackfruit (was Breadfruit)", "variety Seedless", "how many 2 (was 1)", "health Stressed"):
            self.assertIn(x, w[0]["line"])
        self.assertEqual(len(self.ask("/approvals/mine")[1]["waiting"]), 1)
        self.assertEqual(self.ask("/approvals/edit-0001-aaaa/approve", device=BOSS, body={})[0], 200)
        self.assertEqual((self.field("variety"), self.field("count"), self.field("label")), ("Seedless", 2, "Jackfruit"))
        said = self.recent()[0]
        self.assertTrue(said["label"].startswith("Approved: Change Breadfruit #1: kind Jackfruit"), said["label"])
        self.assertEqual(said["go"], {"open": "plant", "uid": "plant-0001-aaaa"})

    def test_a_second_change_before_the_ok_joins_the_first(self):
        self.ask("/sync/shapes", device=BOSS, body={"device_uid": BOSS, "plants": [self.plant(kind="Breadfruit")]})
        self.turn_on()
        put = lambda **b: self.ask("/plants/plant-0001-aaaa", body=b, method="PUT")
        put(edit_uid="edit-0001-aaaa", kind="Jakfrut", variety="Seedless")
        put(edit_uid="edit-0002-bbbb", kind="Jackfruit")
        w = self.ask("/approvals", device=BOSS)[1]["waiting"]
        self.assertEqual([e["uid"] for e in w], ["edit-0002-bbbb"])
        self.assertIn("kind Jackfruit (was Breadfruit)", w[0]["line"])
        self.assertIn("variety Seedless", w[0]["line"])
        said = self.recent()
        self.assertTrue(said[0]["label"].startswith("Sent for the OK: Change Breadfruit #1: kind Jackfruit"), said[0]["label"])
        self.assertEqual(self.ask("/approvals/edit-0001-aaaa/approve", device=BOSS, body={})[0], 404)
        self.assertEqual(put(edit_uid="edit-0003-cccc", kind="Breadfruit", variety="")[1]["held"], False)   # as it was
        self.assertEqual(len(self.ask("/approvals", device=BOSS)[1]["waiting"]), 0)

    def test_a_worker_moves_a_plant(self):
        self.ask("/sync/shapes", device=BOSS, body={"device_uid": BOSS, "plants": [self.plant(kind="Breadfruit")]})
        self.turn_on()
        p = self.plant()
        to = {"lon": p["lon"], "lat": p["lat"] + 20 / 110540, "how": "tapped"}
        r = self.ask("/plants/plant-0001-aaaa", body={"edit_uid": "edit-0001-aaaa", "move": to}, method="PUT")[1]
        self.assertEqual((r["held"], r["moves"]), (True, True))
        w = self.ask("/approvals", device=BOSS)[1]["waiting"]
        self.assertEqual(w[0]["line"], "Change Breadfruit #1: place moved 20 m north")
        self.assertEqual(self.ask("/approvals/edit-0001-aaaa/approve", device=BOSS, body={})[0], 200)
        spots = self.ask("/farm/all.json", device=BOSS)[1]["spots.geojson"]["features"]
        self.assertEqual(len(spots), 1)
        self.assertAlmostEqual(spots[0]["geometry"]["coordinates"][1], to["lat"], 7)

    def test_a_worker_moves_a_plant_that_still_waits(self):
        self.turn_on()
        p = self.plant()
        self.ask("/sync/shapes", body={"device_uid": PHONE, "plants": [p]})
        to = {"lon": p["lon"], "lat": p["lat"] + 20 / 110540, "how": "tapped"}
        self.assertEqual(self.ask("/plants/plant-0001-aaaa", body={"move": to}, method="PUT")[0], 200)
        self.assertEqual(len(self.ask("/approvals", device=BOSS)[1]["waiting"]), 1)
        self.assertEqual(self.ask("/plants/plant-0001-aaaa", body={"move": {"lon": 1}}, method="PUT")[0], 400)
        self.ask("/approvals/plant-0001-aaaa/approve", device=BOSS, body={})
        spots = self.ask("/farm/all.json", device=BOSS)[1]["spots.geojson"]["features"]
        self.assertAlmostEqual(spots[0]["geometry"]["coordinates"][1], to["lat"], 7)

    def test_a_workers_change_is_checked_and_limited(self):
        self.ask("/sync/shapes", device=BOSS, body={"device_uid": BOSS, "plants": [self.plant(kind="Breadfruit")]})
        put = lambda **b: self.ask("/plants/plant-0001-aaaa", body=b, method="PUT")
        self.turn_on()
        self.assertEqual(put(count=0)[0], 400)                                   # told at once
        self.assertEqual(put(layer="Canopy")[1]["held"], False)                  # the whole kind's: left alone
        self.assertEqual(self.ask("/plants/plant-9999-zzzz", body={"count": 2}, method="PUT")[0], 404)
        self.assertEqual(len(self.ask("/approvals", device=BOSS)[1]["waiting"]), 0)
        self.assertEqual(self.ask("/plants/plant-0001-aaaa", method="DELETE")[0], 403)
        put(edit_uid="edit-0002-bbbb", notes="By the gate")
        self.ask("/plants/plant-0001-aaaa", device=BOSS, method="DELETE")
        self.assertEqual(self.ask("/approvals/edit-0002-bbbb/approve", device=BOSS, body={})[0], 400)

    def test_a_trusted_workers_change_is_made_at_once(self):
        self.ask("/sync/shapes", device=BOSS, body={"device_uid": BOSS, "plants": [self.plant(kind="Breadfruit")]})
        self.turn_on(device=PHONE, trusted=True)
        self.assertEqual(self.ask("/plants/plant-0001-aaaa", body={"notes": "By the gate", "layer": "Canopy"}, method="PUT")[1]["changed"], ["notes"])
        self.assertEqual(self.field("notes"), "By the gate")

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

    def undo_last(self):
        self.srv.farm_sync.undo_change(None, "undo", "desktop")   # the owner's computer

    def test_undo_of_a_decision_has_the_photo_again(self):
        self.turn_on()
        uid = self.ask("/book/harvest_lots", body={"day": "2026-12-13", "crop": "Pepper", "weight_kg": 12})[1]["uid"]
        self.ask("/book/harvest_lots/%s/media?name=sack.jpg" % uid, raw=b"\xff\xd8 a sack", method="PUT")

        def photo_is_there():
            e = self.ask("/approvals", device=BOSS)[1]["waiting"][0]
            self.assertEqual([m["name"] for m in e["media"]], ["sack.jpg"])
            with open(os.path.join(self.tmp.name, "farm.media", "held", uid + "-sack.jpg"), "rb") as f:
                self.assertEqual(f.read(), b"\xff\xd8 a sack")
        photo_is_there()
        for how in ("send-back", "decline", "approve"):
            self.assertEqual(self.ask("/approvals/%s/%s" % (uid, how), device=BOSS, body={"reason": "which sack?"})[0], 200, how)
            self.undo_last()
            photo_is_there()
        self.assertEqual(self.ask("/approvals/%s/approve" % uid, device=BOSS, body={})[0], 200)
        con = sqlite3.connect(self.farm)
        try:
            self.assertEqual(con.execute("SELECT count(*) FROM media WHERE deleted_at IS NULL").fetchone()[0], 1)   # not twice
        finally:
            con.close()

    def test_a_decided_entrys_photo_goes_in_the_end(self):
        self.turn_on()
        uids = [self.ask("/book/harvest_lots", body={"day": "2026-12-13", "crop": "Pepper", "weight_kg": n})[1]["uid"] for n in (1, 2)]
        for u in uids:
            self.ask("/book/harvest_lots/%s/media?name=a.jpg" % u, raw=b"\xff\xd8 " + u.encode(), method="PUT")
        held = os.path.join(self.tmp.name, "farm.media", "held")
        for f in os.listdir(held):
            os.utime(os.path.join(held, f), (1e9, 1e9))      # sent long ago
        self.ask("/approvals/%s/decline" % uids[0], device=BOSS, body={})
        self.assertEqual(len(os.listdir(held)), 2)           # decided just now
        con = sqlite3.connect(self.farm)
        try:
            con.execute("UPDATE held_entries SET decided_at='2001-01-01T00:00:00Z' WHERE uid=?", (uids[0],))
            con.commit()
            approvals._sweep(con, os.path.join(self.tmp.name, "farm.media"))
        finally:
            con.close()
        self.assertEqual(os.listdir(held), [uids[1] + "-a.jpg"])   # the one that waits stays, however old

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
