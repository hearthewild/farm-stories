"""The 16 December bug round: protected names kept out of what leaves the farm, conversations that don't lose or mix
up drafts, certification notes, the journal's reading and the mail. Each test failed before its fix. No internet, no AI
model, and fixed dates."""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from unittest import mock

from farmstories import (assistant, birds, book, certplan, certs, connector, daybook, docread, docs, expenses,
                         inspection, journal, nature, schema, sightings, story, talk, tasks, whatsapp)
from farmstories import sync as S
from tests import test_journal as _tj

FakeReader, item = _tj.FakeReader, _tj.item

T = dt.date(2026, 12, 13)
RARE, RARE_NAME = "Columba elphinstonii", "Nilgiri Wood Pigeon"
COMMON, COMMON_NAME = "Pycnonotus cafer", "Red-vented Bulbul"


class Farm(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "farm.gpkg")
        self.con = sqlite3.connect(self.path)
        self.addCleanup(self.con.close)
        schema.create_farm_file(self.con, "Test Farm", "d", "2026-01-01T00:00:00Z")

    def event(self, uid, at, kind, notes, attrs=None):
        self.con.execute("INSERT INTO events (uid, created_at, updated_at, at, kind, subject_type, notes, origin, attrs) "
                         "VALUES (?, 'x', 'x', ?, ?, 'farm', ?, 'manual', ?)",
                         (uid, at + "T06:00:00Z", kind, notes, json.dumps(attrs or {})))
        self.con.commit()

    def species(self, name):
        self.con.execute("INSERT INTO species (uid, created_at, updated_at, common_name, sensitive) VALUES (?, 'x', 'x', ?, 1)",
                         ("sp-" + name, name))
        self.con.commit()


def call(sci, common, calls=9):
    return {"scientific": sci, "common": common, "hours": [0] * 7 + [calls] + [0] * 16, "best": .95}


def inat(sci, status=None):
    t = {"name": sci, "rank": "species", "threatened": bool(status)}
    if status:
        t["conservation_status"] = {"status": status}
    return {"results": [{"taxon": t}]}


class BirdsReadDirectly(Farm):
    def hear(self, day="2026-12-12"):
        birds.write_day(self.con, day, [call(RARE, RARE_NAME), call(COMMON, COMMON_NAME)], "birdnet-go")
        self.con.commit()

    def asked(self, url):
        return inat(RARE, "VU") if "elphinstonii" in url else inat(COMMON)

    def test_unchecked_birds_show_on_the_farms_screens_only(self):
        self.hear()
        p = sightings.period(self.con, "2026-12-12", "2026-12-13")
        self.assertEqual(p["species"], [])                                        # what a report prints
        self.assertEqual({k["what"] for k in p["unchecked"]}, {RARE_NAME, COMMON_NAME})
        self.assertEqual(p["kinds"], 2)
        self.assertNotIn("Pigeon", json.dumps(story.facts(self.con, T)))
        self.assertNotIn("Pigeon", json.dumps(story.pictures(self.con)))
        f = daybook.facts(self.con, "2026-12-12", "2026-12-12", ["birds"])
        self.assertNotIn("Pigeon", json.dumps(f))
        self.assertNotIn("Pigeon", daybook.text_of(f["2026-12-12"]))

    def test_looking_them_up_hides_the_threatened_and_names_the_rest(self):
        self.hear()
        urls = []
        n = sightings.check_names(self.con, lambda u: urls.append(u) or self.asked(u), T)
        self.assertEqual((n, len(urls)), (2, 2))
        p = sightings.period(self.con, "2026-12-12", "2026-12-13")
        self.assertEqual([k["what"] for k in p["species"]], [COMMON_NAME])
        self.assertEqual((p["unchecked"], p["unnamed"], p["calls"]), ([], 1, 18))   # counted still
        for table in ("sound_hours", "species_traits"):
            self.assertNotIn("olumba", json.dumps(self.con.execute("SELECT * FROM %s" % table).fetchall()))
        live = self.con.execute("SELECT notes, attrs FROM events WHERE deleted_at IS NULL").fetchall()
        self.assertNotIn("Pigeon", json.dumps(live))
        self.assertEqual(sightings.check_names(self.con, self.fail, T), 0)            # asked once

    def test_threatened_stays_so_whichever_recorder_hears_it(self):
        sightings._sound_day(self.con, "2026-12-11", {"hourly": [], "species": [
            {"scientific_name": RARE, "common_name": RARE_NAME, "group": "Aves", "hours": [5] * 24, "events": 120,
             "max_confidence": .9, "traits": {"status": "VU"}}]})
        self.hear()
        rows = self.con.execute("SELECT scientific FROM sound_hours ORDER BY day").fetchall()
        self.assertEqual([r[0] for r in rows if r[0]], [COMMON])
        self.assertEqual(len(rows), 3)

    def test_one_inaturalist_doesnt_know_is_asked_again_after_a_month(self):
        self.hear()
        none = mock.Mock(return_value={"results": []})
        sightings.check_names(self.con, none, T)
        sightings.check_names(self.con, none, T + dt.timedelta(days=5))
        self.assertEqual(none.call_count, 2)
        self.assertEqual(len(sightings.unchecked(self.con)), 2)
        sightings.check_names(self.con, none, T + dt.timedelta(days=40))
        self.assertEqual(none.call_count, 4)


    def test_a_farm_that_began_listening_on_a_leap_day(self):
        birds.write_day(self.con, "2028-02-29", [call(COMMON, COMMON_NAME)], "birdnet-go")
        self.con.commit()
        self.assertIn("2029-02", json.dumps(nature.scorecard(self.con, "2028-03-05")))


class ProtectedNames(Farm):
    def loris(self):
        self.con.execute("INSERT INTO species_traits VALUES ('Loris lydekkerianus', 'Slender Loris', '{\"status\": \"NT\"}', 'x')")
        self.con.commit()

    def test_story_pictures_leave_out_bills_and_threatened_kinds(self):
        media = os.path.join(self.dir, "farm.media")
        self.loris()
        u = expenses.add(self.con, {"day": "2026-12-10", "kind": "expense", "amount": 500, "category": "Labour", "what": "x"})["uid"]
        expenses.add_receipt(self.con, media, u, "bill.jpg", b"\xff\xd8\xff abc")
        for text, name in (("Saw a Slender Loris tonight", "a.jpg"), ("The new pond", "b.jpg")):
            j = journal.save_entry(self.con, text, "2026-12-10T20:00:00+05:30", photos=True)
            journal.add_media(self.con, media, j, name, b"\xff\xd8\xff " + name.encode(), caption=name)
        self.assertEqual([p["caption"] for p in story.pictures(self.con)[2026]["photos"]], ["b.jpg"])

    def test_the_farms_day_counts_a_threatened_kind_without_its_name(self):
        self.loris()
        self.event("e1", "2026-12-10", "observation", "s", {"what": "Slender Loris", "how": "said"})
        f = daybook.facts(self.con, "2026-12-10", "2026-12-10", ["wildlife"])
        self.assertNotIn("Loris", json.dumps(f) + daybook.text_of(f["2026-12-10"]))
        self.assertEqual(f["2026-12-10"]["wildlife"]["unnamed"], 1)

    def test_a_sighting_hidden_later_on_inaturalist_loses_its_name_and_place(self):
        rep = lambda: {k: 0 for k in ("hidden_place", "threatened", "too_far", "around", "added", "updated")}  # noqa: E731
        o = {"id": 5, "taxon": {"name": "Aus bus", "preferred_common_name": "Rare orchid", "rank": "species"},
             "geojson": {"coordinates": [77.0, 12.0]}, "time_observed_at": "2026-12-01T10:00:00+05:30"}
        read = lambda **k: sightings._inat_pages(self.con, {}, (77.0, 12.0), rep(), lambda u: {"results": [{**o, **k}]}, False)  # noqa: E731
        row = lambda: self.con.execute("SELECT notes, attrs, deleted_at IS NULL, geom IS NOT NULL FROM events").fetchone()  # noqa: E731
        read()
        self.assertEqual((row()[0], row()[2], row()[3]), ("Rare orchid", 1, 1))
        read(obscured=True)
        self.assertNotIn("orchid", row()[0] + row()[1])
        self.assertEqual(tuple(row()[2:]), (0, 0))
        read()                                             # shown again there: back here, place and all
        self.assertEqual((row()[0], row()[2], row()[3]), ("Rare orchid", 1, 1))

    def test_names_in_the_plural_in_brackets_and_in_indian_scripts(self):
        for n in ("Sandalwood", "Malabar Daffodil (wild)", "ಶ್ರೀಗಂಧ", "சந்தனம்", "Wild Cherry"):
            self.species(n)
        s = connector.scrubber(self.con)
        for text in ("two sandalwoods by the gate", "Malabar Daffodil (wild) seen", "ಶ್ರೀಗಂಧದ ಮರ", "சந்தனம் நட்டோம்", "wild cherries ripe"):
            self.assertIn("[protected plant]", s(text), text)
        self.assertEqual(s("sandalwoodworker"), "sandalwoodworker")

    def test_the_inspectors_diary_never_names_a_protected_plant(self):
        self.species("Sandalwood")
        self.event("e1", "2026-06-10", "work", "Watered the sandalwoods by the gate")
        d = json.dumps(inspection.diary(self.con, 2026, T))
        self.assertNotIn("andalwood", d)
        self.assertIn("[protected plant]", d)


class Inspection(Farm):
    def setUp(self):
        super().setUp()
        self.con.execute("INSERT INTO certifications (uid, created_at, updated_at, name, standard) "
                         "VALUES ('c1', 'x', 'x', 'PGS-India Organic', 'PGS-India')")
        self.con.commit()

    def items(self, key):
        return self.con.execute("SELECT status, evidence, notes FROM cert_items WHERE item_key=? AND deleted_at IS NULL", (key,)).fetchone()

    def test_untreated_seed_is_no_fault_and_treated_is(self):
        self.event("e1", "2026-12-01", "work", "Sowed untreated seed of ragi")
        self.assertNotEqual(inspection._auto(self.con, "treated_seed", 2026, T)[0], "fault")
        self.event("e2", "2026-12-02", "work", "Sowed treated seed of maize")
        self.assertEqual(inspection._auto(self.con, "treated_seed", 2026, T)[0], "fault")

    def test_the_apps_own_to_dos_ticked_off_never_raise_the_fault_again(self):
        for i, title in enumerate(sorted(inspection.own_steps())):
            self.event("s%d" % i, "2026-12-01", "work", title)
        for check in ("treated_seed", "burning", "gmo", "chem_fert", "chem_pest"):
            self.assertNotEqual(inspection._auto(self.con, check, 2026, T)[0], "fault", check)

    def test_a_note_of_spaces_doesnt_stop_the_diary(self):
        self.event("e1", "2026-12-10", "work", "   ")
        self.assertEqual(inspection.diary(self.con, 2026, T)["year"], 2026)

    def test_clearing_the_signature_puts_the_step_back(self):
        certs.mark(self.con, {"cert": "c1", "key": "appraisal", "status": "going", "evidence": "Asked for a visit", "notes": "call first"})
        inspection.sign(self.con, {"year": 2026, "inspector": "Asha", "on": "2026-12-12"}, T)
        self.assertEqual(self.items("appraisal")[0], "done")
        inspection.sign(self.con, {"year": 2026, "inspector": "Asha K", "on": "2026-12-12"}, T)      # corrected
        inspection.sign(self.con, {"year": 2026, "clear": True}, T)
        self.assertEqual(tuple(self.items("appraisal")), ("going", "Asked for a visit", "call first"))

    def test_marking_a_step_and_planning_it_keep_its_notes(self):
        certs.mark(self.con, {"cert": "c1", "key": "buffer", "status": "todo", "notes": "8 m agreed on the east side", "evidence": "letter"})
        certs.mark(self.con, {"cert": "c1", "key": "buffer", "status": "going"})
        self.assertEqual(tuple(self.items("buffer")), ("going", "letter", "8 m agreed on the east side"))
        p = certplan.adopt(self.con, "c1", "buffer", ["neighbours"], T)
        self.assertEqual(self.items("buffer")[2], "8 m agreed on the east side")
        for t in p["tasks"]:
            tasks.done(self.con, t["uid"], today=T)
        self.assertEqual((self.items("buffer")[0], self.items("buffer")[2]), ("done", "8 m agreed on the east side"))
        certs.mark(self.con, {"cert": "c1", "key": "buffer", "status": "done", "notes": ""})           # emptied on purpose
        self.assertIsNone(self.items("buffer")[2])

    def test_a_to_do_ticked_before_dawn_is_recorded_on_the_farms_day(self):
        t = tasks.add(self.con, {"title": "dig a pit"}, T)
        self.con.execute("UPDATE tasks SET created_at='2026-12-01T06:00:00Z'")
        with mock.patch("farmstories.counts.tz_minutes", lambda con: 330), \
                mock.patch("farmstories.counts.offset_text", lambda con: "+05:30"):
            tasks.done(self.con, t["uid"], today=T, body={"made_at": "2026-12-12T20:00:00Z"})          # 01:30 on the 13th in India
        self.assertEqual(self.con.execute("SELECT at FROM events WHERE kind='work'").fetchone()[0], "2026-12-13T12:00:00+05:30")

    def test_a_day_that_isnt_there_is_not_kept(self):
        self.assertIsNone(docs._date("2026-02-30"))
        self.assertEqual(docs._date("2026-02-28"), "2026-02-28")
        self.assertEqual(journal._date({"when": "2026-06-31"}, "2026-07-01"), "2026-07-01")
        certs.set_cert(self.con, {"uid": "c1", "expires_on": "2027-02-30"})
        self.assertIsNone(self.con.execute("SELECT expires_on FROM certifications").fetchone()[0])


def draft(kind, **k):
    return {**{a: None for a in talk.DRAFT["required"]}, "kind": kind, **k}


def paid(n):
    return lambda s, u: {"reply": "Drafted %d for you." % n, "drafts": [draft("expense", amount=n, category="Labour", what="work %d" % n, day="2026-12-13")]}


def chat(s, u):
    return {"reply": "Nothing to save there.", "drafts": []}


class Conversations(Farm):
    def setUp(self):
        super().setUp()
        os.environ["FARMSTORIES_KEYDIR"] = self.dir
        talk.set_on(self.con, True)

    def spent(self):
        return [r[0] for r in self.con.execute("SELECT amount FROM expenses WHERE deleted_at IS NULL ORDER BY amount")]

    def test_a_save_while_the_next_answer_is_thought_of_is_kept(self):
        talk.say(self.con, "paid 600", ask=paid(600), today=T)
        r = talk.say(self.con, "hello", ask=lambda s, u: talk.save(self.con, 1) and chat(s, u), today=T)
        self.assertEqual(r["messages"][1]["drafts"][0]["state"], "saved")
        talk.save(self.con, 1)
        self.assertEqual(self.spent(), [600])

    def test_a_cleared_conversation_stays_cleared(self):
        talk.say(self.con, "paid 600", ask=paid(600), today=T)
        r = talk.say(self.con, "hello", ask=lambda s, u: talk.forget(self.con) and chat(s, u), today=T)
        self.assertEqual([m["text"] for m in r["messages"]], ["hello", "Nothing to save there."])

    def test_ids_name_the_same_message_however_long_the_talk(self):
        a = talk.say(self.con, "A", ask=paid(100), today=T)["messages"][-1]["id"]
        for i in range(44):
            talk.say(self.con, "hi %d" % i, ask=chat, today=T)
        b = talk.say(self.con, "B", ask=paid(999), today=T)["messages"]
        self.assertEqual(len(b), talk.KEEP)
        with self.assertRaises(KeyError):                  # cut off the list: refused, never another's
            talk.save(self.con, a)
        self.assertEqual(self.spent(), [])
        talk.save(self.con, b[-1]["id"])
        self.assertEqual(self.spent(), [999])

    def test_places_hold_while_a_talk_passes_its_old_length(self):
        for i in range(14):
            talk.say(self.con, "hi %d" % i, ask=chat, today=T)
        place = len(talk.say(self.con, "A", ask=paid(100), today=T)["messages"]) - 1       # what the phone sends
        talk.say(self.con, "B", ask=paid(999), today=T)
        talk.save(self.con, place)
        self.assertEqual(self.spent(), [100])

    def test_the_phones_place_is_refused_once_the_list_it_had_was_cut(self):
        class Phone:
            headers = {"X-Device": "phone-1"}
            out = []

            def _send(self, code, body):
                self.out.append((code, body))

            def _json(self):
                return {"msg": self.msg}
        con = self.con

        class Farmed:
            farm_path = self.path
            read_waiting = mock.Mock()

            def read(self, fn, *a):
                return fn(con, *a)
            write = read
        h, fs = Phone(), Farmed()
        with mock.patch.object(talk, "_who", lambda h: "app"), mock.patch.object(talk, "_by", lambda h: "a phone"), \
                mock.patch.dict(talk._GIVEN, clear=True):
            talk.say(con, "A", ask=paid(100), today=T)
            talk.handle_get(fs, h, "/talk")
            for i in range(44):                            # said from another device meanwhile
                talk.say(con, "hi %d" % i, ask=paid(5000 + i), today=T)
            talk.say(con, "B", ask=paid(6000), today=T)
            h.msg = 1
            talk.handle_post(fs, h, "/talk/save", False)
            self.assertEqual((h.out[-1][0], self.spent()), (400, []))
            talk.handle_get(fs, h, "/talk")                # opened again: places count from this list
            h.msg = 29
            talk.handle_post(fs, h, "/talk/save", False)
        self.assertEqual((h.out[-1][0], self.spent()), (200, [6000]))
        fs.read_waiting.assert_called()

    def old(self, who, n, amount_at):
        """A conversation kept before messages had ids."""
        ms = [{"role": "person" if i % 2 == 0 else "assistant", "text": "m%d" % i, "at": "2026-12-01T10:00:00Z",
               **({"drafts": [dict(draft("expense", amount=i, category="Labour", what="w", day="2026-12-01"), line="w", state="draft")]}
                  if i in amount_at else {"drafts": []} if i % 2 else {})} for i in range(n)]
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (talk._key(who), json.dumps(ms)))
        self.con.commit()

    def press(self, button):
        out = []

        class Meta(whatsapp.Meta):
            def __init__(self):
                pass

            def text(self, to, body):
                out.append(body)
        r = whatsapp.handle(self.con, {"from": "919876543210", "type": "interactive", "interactive": {
            "type": "button_reply", "button_reply": {"id": button, "title": "Save"}}}, Meta())
        return r, out

    def test_old_whatsapp_buttons(self):
        whatsapp.add_person(self.con, "+91 98765 43210", "Asha", "all")
        who = "wa:919876543210"
        self.old(who, 10, (5,))
        self.assertEqual(self.press("save:5")[0], "saved 1")       # never cut: the place is the message
        self.assertEqual(self.spent(), [5])
        self.old(who, 30, (5, 29))                                 # may have been cut: which message it was is unknown
        r, out = self.press("save:5")
        self.assertEqual((r, self.spent()), ("gone", [5]))
        self.assertIn("nothing was saved", out[0])

    def test_an_old_talk_keeps_working(self):
        self.old("app", 30, (29,))
        r = talk.say(self.con, "more", ask=chat, today=T)
        self.assertEqual(len({m["id"] for m in r["messages"]}), 32)
        talk.save(self.con, r["messages"][29]["id"])
        self.assertEqual(self.spent(), [29])

    def test_a_proposal_accepted_while_the_next_answer_is_thought_of(self):
        add = {"action": "add", "task": None, "title": "Buy neem cake", "due": None, "why": "w"}
        assistant.chat(self.con, "plan", ask=lambda s, u: {"reply": "Here is one idea for you.", "proposals": [add]}, today=T)

        def slow(s, u):
            assistant.apply(self.con, 1, 0)
            return {"reply": "Another answer for you.", "proposals": []}
        r = assistant.chat(self.con, "more?", ask=slow, today=T)
        self.assertEqual(r["messages"][1]["proposals"][0]["state"], "accepted")
        with self.assertRaises(ValueError):
            assistant.apply(self.con, r["messages"][1]["id"], 0)
        self.assertEqual(self.con.execute("SELECT count(*) FROM tasks").fetchone()[0], 1)


class JournalReading(_tj.JournalTest):
    """test_journal's farm, without running its tests again."""
    def planted(self, **k):
        return item(type="planted", summary="Planted a pepper", species="Black Pepper", count=1, support_species="Silver Oak", **k)

    def test_a_support_tree_without_a_place(self):
        sp, area = self.con.execute("SELECT species_uid, area_uid FROM plantings WHERE label='Silver Oak' LIMIT 1").fetchone()
        self.con.execute("INSERT INTO plantings (uid, created_at, updated_at, species_uid, area_uid, label, number) "
                         "VALUES ('oakx', 'x', 'x', ?, ?, 'Silver Oak', 77)", (sp, area))
        self.con.commit()
        a = journal.save_entry(self.con, "planted", "2026-12-09T05:00:00Z")
        e = journal.read_entry(self.con, a, FakeReader([self.planted(plants=["Silver Oak 77"])]))
        self.assertEqual(e["status"], "read")
        self.assertEqual(tuple(self.con.execute("SELECT support_uid, spot_uid FROM plantings WHERE uid=?", (e["items"][0]["made"][0],)).fetchone()),
                         ("oakx", None))

    def test_a_reading_that_stops_half_way_files_nothing(self):
        work = item(type="work", summary="Mulched the pepper", work_kind="mulched", plants=["Black Pepper 2"])
        a = journal.save_entry(self.con, "mulched; planted", "2026-12-09T05:00:00Z")
        with mock.patch.object(journal, "_planted", side_effect=TypeError("broken")):
            with self.assertRaises(TypeError):
                journal.read_entry(self.con, a, FakeReader([work, self.planted()]))
        self.con.commit()
        n = lambda: self.con.execute("SELECT count(*) FROM events WHERE notes='Mulched the pepper' AND deleted_at IS NULL").fetchone()[0]  # noqa: E731
        self.assertEqual(n(), 0)
        journal.read_entry(self.con, a, FakeReader([work]))
        self.assertEqual(n(), 1)

    def test_the_free_trees_offered_again_after_the_climber_was_undone(self):
        f = FakeReader([self.planted(certain=False)])
        a = journal.save_entry(self.con, "planted one", "2026-12-09T05:00:00Z")
        for text in ("planted one vine", None):
            e = journal.read_entry(self.con, a, f)
            q = next(i for i in e["items"] if i["status"] == "question")
            e = journal.answer(self.con, q["uid"], "free")
            self.assertIn("answered", [i["status"] for i in e["items"]])
            if text:
                journal.update_entry(self.con, a, text)

    def farm_sync(self):
        fs = S.FarmSync(self.farm)
        self.addCleanup(fs.stop)
        return fs

    def test_an_entry_saved_while_another_is_read_is_read_too(self):
        fs = self.farm_sync()
        started, go, done, both = threading.Event(), threading.Event(), [], threading.Event()

        def slow(con, uid, *a):
            started.set()
            go.wait(10)
            con.execute("UPDATE journal SET status='read' WHERE uid=?", (uid,))
            con.commit()
            done.append(uid)
            if len(done) == 2:
                both.set()
        with mock.patch.object(journal, "ai_state", lambda c: "ready"), mock.patch.object(journal, "read_entry", slow):
            fs.journal_save({"text": "first"}, "d")
            self.assertTrue(started.wait(10))
            fs.journal_save({"text": "second"}, "d")
            go.set()
            self.assertTrue(both.wait(10))
            for t in fs.watchers:
                t.join(10)

    def test_mail_goes_out_without_holding_the_farm(self):
        fs = self.farm_sync()
        free = []

        def run(con, *a):
            free.append(fs.lock.acquire(timeout=1))
            if free[-1]:
                fs.lock.release()
            fs.stopping.set()
            return []
        with mock.patch("farmstories.mail.run", run), mock.patch("farmstories.inspection.watch", lambda con: []), \
                mock.patch("farmstories.guidelines.due", lambda con: False):
            fs.mail_after = 0
            fs.watch_mail()
            for t in fs.watchers:
                t.join(10)
        self.assertEqual(free, [True])


for _n in [n for n in dir(_tj.JournalTest) if n.startswith("test_") and n not in JournalReading.__dict__]:
    setattr(JournalReading, _n, None)        # only its farm is borrowed


class Papers(Farm):
    def test_throwing_away_a_second_reading_keeps_the_first_filed(self):
        d = docs.add(self.con, os.path.join(self.dir, "farm.media"), {"kind": "soil_report"}, "soil.csv", b"sample,pH\nA,6.4\n")
        read = lambda ph: docread.read(self.con, d["uid"], os.path.join(self.dir, "farm.media"), None,  # noqa: E731
                                       ask=lambda s, b: {"lab": None, "day": "2026-12-01", "samples": [{"sample": "A", "ph": ph}]})
        read(6.4)
        docread.accept(self.con, d["uid"], None, None)
        read(9.9)
        read(8.8)
        out = docread.throw_away(self.con, d["uid"], None)
        self.assertEqual(out["status"], "checked")
        self.assertEqual(docread.reading(out, None)["data"]["samples"][0]["ph"], 6.4)
        self.assertEqual([s["ph"] for s in docread.soil(self.con)], [6.4])
        n = docs.add(self.con, os.path.join(self.dir, "farm.media"), {"kind": "soil_report"}, "b.csv", b"sample,pH\nB,7\n")
        docread.read(self.con, n["uid"], os.path.join(self.dir, "farm.media"), None, ask=lambda s, b: {"samples": []})
        self.assertEqual(docread.throw_away(self.con, n["uid"], None)["status"], "new")


if __name__ == "__main__":
    unittest.main()
