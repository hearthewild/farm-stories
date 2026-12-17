"""What a worker's phone goes through on a real farm: the signal drops half way, the owner answers before the photo has
come, a height is measured wrong, an approval is undone. Nothing is lost, nothing lands on the wrong plant, and one
record the farm can't take never holds back the rest (the bug check of 16 Dec 2026)."""
import datetime as dt
import sqlite3
from unittest import mock

from farmstories import phonefarm, plants, roles
from tests.test_approvals import BOSS, PHONE, ApprovalsTest as _Base

JPG = b"\xff\xd8 a photo"
REC = "11111111-1111-4111-8111-111111111111"
BILLS = (("/expenses", {"day": "2026-12-13", "amount": 5, "what": "Twine"}, "receipt", "expenses"),
         ("/book/harvest_lots", {"day": "2026-12-13", "crop": "Pepper", "weight_kg": 1}, "media", "harvest_lots"),
         ("/book/work_days", {"day": "2026-12-13", "person": "Ravi"}, "media", "work_days"))


class PhoneTroubleTest(_Base):
    def q(self, sql, *a):
        con = sqlite3.connect(self.farm)
        try:
            return con.execute(sql, a).fetchall()
        finally:
            con.close()

    def send(self, *plants, dev=PHONE):
        return self.ask("/sync/shapes", device=dev, body={"device_uid": dev, "shapes": [], "plants": list(plants)})

    def moment(self, uid="evt-0001-aaaa", about="plant-0001-aaaa", pic="pic-0001-aaaa", **x):
        return {"uid": uid, "at": "2026-12-15T12:00:00Z", "kind": "observation", "notes": "When it was planted",
                "subject_label": "Mango", "subject_uid": about, "media": [{"uid": pic, "ext": "jpg"}] if pic else [], **x}

    def log(self, *events):
        return self.ask("/sync/events", body={"device_uid": PHONE, "each": True, "events": list(events)})

    def pic(self):
        return self.ask("/sync/media/pic-0001-aaaa.jpg", raw=JPG, method="PUT")

    def ok(self, uid="plant-0001-aaaa"):
        return self.ask("/approvals/%s/approve" % uid, device=BOSS, body={})

    def back(self, uid="plant-0001-aaaa"):
        return self.ask("/approvals/%s/send-back" % uid, device=BOSS, body={"reason": "Wrong"})

    def undo(self):
        return self.srv.farm_sync.undo_change(None, "undo", "desktop")

    def test_the_photo_comes_after_the_owner_approved(self):
        self.turn_on()
        self.send(self.plant())
        self.log(self.moment())
        self.assertEqual(self.ok()[0], 200)
        self.assertEqual(self.pic()[0], 200)
        self.assertEqual(self.q("SELECT event_uid, sha256 IS NOT NULL FROM media"), [("evt-0001-aaaa", 1)])

    def test_the_photo_comes_after_it_was_sent_back(self):
        self.turn_on()
        self.send(self.plant())
        self.log(self.moment())
        self.back()
        self.assertEqual(self.pic(), (200, {"dropped": True}))

    def test_a_moment_never_lands_on_another_plant_of_the_kind(self):
        self.send(self.plant("plant-old-mango", "Mango"), dev=BOSS)
        self.turn_on()
        self.send(self.plant(kind="Mango"))
        self.back()
        st, r = self.log(self.moment(), self.moment("evt-0002-bbbb", about="plant-nobody-knows", pic=None))
        self.assertEqual((st, sorted(r["accepted"])), (200, ["evt-0001-aaaa", "evt-0002-bbbb"]))
        self.assertEqual(self.q("SELECT uid, subject_type, subject_uid FROM events WHERE uid LIKE 'evt%'"), [("evt-0002-bbbb", "farm", None)])

    def test_photos_of_a_bill_after_the_answer_or_a_new_role(self):
        self.turn_on()
        for path, body, media, _ in BILLS:
            for what in ("sent back", "made a manager"):
                with self.subTest(path=path, what=what):
                    uid = REC[:-1] + ("2" if what == "sent back" else "3")
                    self.assertEqual(self.ask(path, body={**body, "uid": uid})[1]["held"], True)
                    if what == "sent back":
                        self.back(uid)
                    else:
                        con = sqlite3.connect(self.farm)
                        roles.set_role(con, PHONE, "manager")
                        con.close()
                    self.assertEqual(self.ask("%s/%s/%s?name=phone.jpg" % (path, uid, media), raw=JPG, method="PUT")[0], 200)
                    con = sqlite3.connect(self.farm)
                    roles.set_role(con, PHONE, "worker")
                    con.execute("DELETE FROM held_entries")
                    con.commit()
                    con.close()

    def test_one_bad_record_does_not_hold_back_the_rest(self):
        st, r = self.log({"uid": "evt-0001-aaaa", "kind": "measured", "height_m": 85}, {"uid": "evt-0002-aaaa", "kind": "note", "notes": "Good"})
        self.assertEqual((st, r["accepted"], list(r["refused"])), (200, ["evt-0002-aaaa"], ["evt-0001-aaaa"]))
        self.assertIn("80 m", r["refused"]["evt-0001-aaaa"])
        self.assertEqual(self.count("events"), 1)

    def test_put_right_on_the_phone_while_the_answer_was_lost(self):
        self.send(self.plant("plant-mine-0001"), dev=BOSS)
        self.send({**self.plant("plant-mine-0001"), "lat": 15.6}, dev=BOSS)
        lat = [f["geometry"]["coordinates"][1] for f in self.ask("/farm/all.json", device=BOSS)[1]["spots.geojson"]["features"]]
        self.assertEqual([round(x, 4) for x in lat], [15.6])
        self.turn_on()
        self.send(self.plant())
        self.log(self.moment())
        self.send({**self.plant(), "lat": 15.7})
        w = self.ask("/approvals", device=BOSS)[1]["waiting"][0]["body"]
        self.assertEqual((w["lat"], len(w["moments"])), (15.7, 1))

    def test_a_worker_says_it_died(self):
        self.send(self.plant(kind="Mango"), dev=BOSS)
        self.turn_on()
        st, r = self.log(self.moment(kind="died", notes="Dried up", at="2026-12-15T23:00:00Z"))
        self.assertEqual((st, r["accepted"]), (200, ["evt-0001-aaaa"]))
        self.assertEqual(self.field("status"), "alive")
        self.assertEqual(self.q("SELECT kind, notes FROM events WHERE uid='evt-0001-aaaa'"), [("observation", "Looks dead: Dried up")])
        self.assertEqual(self.pic()[0], 200)
        self.assertEqual(self.ok("evt-0001-aaaa")[0], 200)
        # 23:00 UTC is already the next day on an Indian farm
        self.assertEqual((self.field("status"), self.field("ended_on"), self.field("end_reason")), ("dead", "2026-12-16", "Dried up"))

    def test_an_owners_log_of_a_death_has_the_farms_day(self):
        self.send(self.plant(kind="Mango"), dev=BOSS)
        self.ask("/sync/events", device=BOSS, body={"device_uid": "phone-boss", "events": [self.moment(kind="died", pic=None, at="2026-12-15T23:00:00Z")]})
        self.assertEqual((self.field("status"), self.field("ended_on")), ("dead", "2026-12-16"))

    def test_the_day_it_ended_is_the_day_it_was_said(self):
        self.send(self.plant(), dev=BOSS)
        self.turn_on()
        self.ask("/plants/plant-0001-aaaa", body={"edit_uid": "edit-0001-aaaa", "status": "dead"}, method="PUT")
        said = dt.date.today().isoformat()

        class Later(dt.date):
            @classmethod
            def today(cls):
                return dt.date(2030, 1, 1)
        with mock.patch.object(plants.dt, "date", Later):
            self.assertEqual(self.ok("edit-0001-aaaa")[0], 200)
        self.assertEqual(self.field("ended_on"), said)

    def test_what_can_never_be_approved_is_told_at_once(self):
        self.turn_on()
        r = self.send({**self.plant(), "height_m": 100})[1]
        self.assertIn("80 m", r["refused"]["plant-0001-aaaa"])
        self.assertEqual((self.count("held_entries"), self.count("species"), self.count("spots")), (0, 0, 0))

    def test_the_tree_it_climbs_goes_while_it_waits(self):
        self.send(self.plant("plant-tree-0001", "Teak"), dev=BOSS)
        self.turn_on()
        self.send({**self.plant(kind="Black Pepper"), "support_uid": "plant-tree-0001"})
        self.assertEqual(self.ask("/plants/plant-tree-0001", device=BOSS, method="DELETE")[0], 200)
        self.assertEqual(self.ok()[0], 200)
        self.assertEqual(self.field("status"), "alive")

    def test_undo_an_approval_then_approve_again(self):
        self.turn_on()
        self.send(self.plant())
        self.log(self.moment())
        self.pic()
        self.ok()
        self.undo()
        self.assertEqual(self.q("SELECT state FROM held_entries"), [("waiting",)])
        self.assertEqual(self.ok()[0], 200)
        for t in ("plantings", "spots", "events", "media", "species"):
            self.assertEqual(self.q("SELECT count(*) FROM %s WHERE deleted_at IS NOT NULL" % t), [(0,)], t)
        for path, body, media, table in BILLS:
            with self.subTest(path=path):
                self.ask(path, body={**body, "uid": REC})
                self.ask("%s/%s/%s?name=phone.jpg" % (path, REC, media), raw=JPG, method="PUT")
                self.ok(REC)
                self.undo()
                self.assertEqual(self.ok(REC)[0], 200)
                self.assertEqual(self.q("SELECT count(*) FROM %s WHERE deleted_at IS NULL" % table), [(1,)])
                con = sqlite3.connect(self.farm)
                con.execute("DELETE FROM held_entries")
                con.commit()
                con.close()

    def test_undo_works_on_a_farm_that_never_used_approvals(self):
        con = sqlite3.connect(self.farm)
        con.execute("DROP TABLE held_entries")
        con.commit()
        con.close()
        from tests.helpers import serve
        self.srv = serve(self.farm, test=self, remote=True)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.turn_on()
        self.send(self.plant())
        self.ok()
        self.undo()
        self.assertEqual(self.q("SELECT state FROM held_entries"), [("waiting",)])

    def test_more_written_in_the_diary_while_the_answer_was_lost(self):
        b = {"uid": "jour-0001-aaaa", "text": "Rain", "at": "2026-12-15T07:00:00+05:30"}
        self.ask("/journal", body=b)
        self.assertEqual(self.ask("/journal", body={**b, "text": "Rain, 12 mm"})[1]["text"], "Rain, 12 mm")
        # another phone's words under the same name never touch these, and are not lost either: an entry of their own
        self.assertNotEqual(self.ask("/journal", device=BOSS, body={**b, "text": "Not mine to change"})[1]["uid"], b["uid"])
        self.assertEqual({e["uid"]: e["text"] for e in self.ask("/journal?from=2026-12-15")[1]["entries"] if e["kind"] != "farm"}[b["uid"]], "Rain, 12 mm")

    def test_two_phones_and_one_was_away(self):
        con = sqlite3.connect(self.farm)
        self.addCleanup(con.close)

        def row(uid, at):
            return {"tables": {"workers": {"cols": ["uid", "created_at", "updated_at", "name"], "rows": [[uid, at, at, uid]]}}}
        with mock.patch.object(phonefarm, "_now", return_value="2026-12-16T10:00:00Z"):   # never the real clock: it passes
            phonefarm.take(con, row("here-person", "2026-12-16T10:00:00Z"))
        stamp = phonefarm.changed_since(con, "")["stamp"]
        with mock.patch.object(phonefarm, "_now", return_value="2026-12-16T12:00:00Z"):
            phonefarm.take(con, row("away-person", "2026-12-15T10:00:00Z"))
        got = phonefarm.changed_since(con, stamp)
        self.assertIn("away-person", [r[0] for r in got["tables"]["workers"]["rows"]])
        self.assertEqual(phonefarm.changed_since(con, "2026-12-16T12:00:01Z")["tables"], {})


for _n in [n for n in dir(_Base) if n.startswith("test_")]:   # the base's own tests run where they are written
    setattr(PhoneTroubleTest, _n, None)
del _Base
