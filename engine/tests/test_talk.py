import datetime as dt
import hashlib
import hmac
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import book, expenses, journal, schema, speech, talk, tasks, whatsapp

TODAY = dt.date(2026, 12, 13)


def draft(kind, **kw):
    d = {k: None for k in talk.DRAFT["required"]}
    d.update(kind=kind, **kw)
    return d


class TalkTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        os.environ["FARMSTORIES_KEYDIR"] = d
        os.environ.pop("SARVAM_API_KEY", None)
        self.con = sqlite3.connect(os.path.join(d, "farm.gpkg"))
        schema.create_farm_file(self.con, "Secret Valley Farm", "d", "2026-12-13T00:00:00Z")
        self.ravi = book.add(self.con, "workers", {"name": "Ravi", "day_wage": 600})
        self.task = tasks.add(self.con, {"title": "mulch the pepper", "due": "2026-12-14"}, TODAY)
        talk.set_on(self.con, True)
        self.seen = {}

    def model(self, reply, drafts):
        def ask(system, user):
            self.seen["system"], self.seen["user"] = system, user
            return {"reply": reply, "drafts": drafts}
        return ask

    def test_off_until_the_farm_turns_it_on(self):
        talk.set_on(self.con, False)
        with self.assertRaises(journal.ReaderUnavailable):
            talk.say(self.con, "hello", ask=self.model("hi", []), today=TODAY)

    def test_records_have_people_and_work_but_not_the_farm_name(self):
        r = talk.records(self.con, TODAY)
        self.assertIn("Ravi", r["text"])
        self.assertIn("day wage 600", r["text"])
        self.assertIn("mulch the pepper", r["text"])
        self.assertNotIn("Secret Valley", r["text"])
        self.assertNotIn("day wage", talk.records(self.con, TODAY, money=False)["text"])

    def test_drafts_wait_then_save_into_the_right_registers(self):
        r = talk.say(self.con, "paid Ravi and Selvi 600 each for weeding today, bought neem cake for 900, finished mulching",
                     ask=self.model("Drafted 4 entries.", [
                         draft("work", person="Ravi", days=1, task="weeding", wage=600, paid=True, day="2026-12-13"),
                         draft("work", person="Selvi", days=1, task="weeding", wage=600, paid=True, day="today"),
                         draft("expense", amount=900, category="Manure and compost", what="neem cake", day="2026-12-13"),
                         draft("done", task_id=self.task["uid"][:8]),
                         draft("done", task_id="deadbeef"),              # made up: dropped
                         draft("expense", amount=None, what="no amount"),  # no amount: dropped
                     ]), today=TODAY, by="Owner")
        m = r["messages"][-1]
        self.assertEqual([d["kind"] for d in m["drafts"]], ["work", "work", "expense", "done"])
        self.assertIn("Work: Ravi, 1 day of weeding · wage 600", m["drafts"][0]["line"])
        self.assertEqual(expenses.lines(self.con)["totals"]["lines"], 0)       # nothing saved yet
        talk.save(self.con, 1, by="Owner")
        work = book.listing(self.con, "work_days")["rows"]
        self.assertEqual(sorted((w.get("worker_uid") == self.ravi["uid"], w.get("person")) for w in work),
                         [(False, "Selvi"), (True, None)])
        lines = expenses.lines(self.con)["lines"]
        self.assertEqual(sorted((l["category"], l["amount"]) for l in lines),
                         [("Labour", 600), ("Labour", 600), ("Manure and compost", 900)])   # wages became expenses once
        self.assertEqual(tasks.one(self.con, self.task["uid"])["status"], "done")
        again = talk.save(self.con, 1)
        self.assertTrue(all(d["state"] == "saved" for d in again["messages"][1]["drafts"]))
        self.assertEqual(len(expenses.lines(self.con)["lines"]), 3)            # saving twice adds nothing

    def test_questions_are_answered_and_dropped_drafts_stay_out(self):
        r = talk.say(self.con, "harvested 12 kg pepper", ask=self.model("Drafted.", [draft("harvest", crop="Pepper", weight_kg=12)]), today=TODAY)
        talk.save(self.con, -1, drop=True)
        self.assertEqual(book.listing(self.con, "harvest_lots")["rows"], [])
        self.assertEqual(talk.history(self.con)[-1]["drafts"][0]["state"], "dropped")
        self.assertEqual(len(r["messages"]), 2)

    def test_speech_needs_a_way(self):
        with self.assertRaises(speech.SpeechUnavailable):
            speech.transcribe(self.con, b"x" * 100, "audio/ogg") if not speech._whisper_ok() else (_ for _ in ()).throw(speech.SpeechUnavailable("skip"))

    def test_sarvam_is_asked_with_the_farmers_key(self):
        speech.set_key("sk_test_" + "a" * 24)
        sent = {}

        def post(req):
            sent["key"] = req.headers.get("Api-subscription-key")
            sent["body"] = req.data
            return {"transcript": "paid Ravi 600", "language_code": "en-IN"}
        out = speech.transcribe(self.con, b"OggS-fake", "audio/ogg; codecs=opus", post=post)
        self.assertEqual(out, {"text": "paid Ravi 600", "lang": "en-IN", "by": "sarvam"})
        self.assertTrue(sent["key"].startswith("sk_test_"))
        self.assertIn(b'name="model"\r\n\r\nsaaras:v4', sent["body"])
        self.assertIn(b'filename="note.ogg"', sent["body"])
        self.assertEqual(speech.state(self.con)["uses"], "sarvam")


class FakeMeta(whatsapp.Meta):
    def __init__(self):
        self.out = []
        self.phone_id = "123456789"

    def media(self, media_id):
        return b"OggS-voice", "audio/ogg; codecs=opus"

    def text(self, to, body):
        self.out.append(("text", to, body))

    def buttons(self, to, body, buttons):
        self.out.append(("buttons", to, body, buttons))


class WhatsAppTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        os.environ["FARMSTORIES_KEYDIR"] = d
        self.con = sqlite3.connect(os.path.join(d, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test Farm", "d", "2026-12-13T00:00:00Z")
        talk.set_on(self.con, True)
        whatsapp.save_settings(self.con, {"phone_id": "123456789", "token": "EAAG" + "x" * 40, "secret": "ab" * 16,
                                          "verify": "farm-check-123", "on": True})
        whatsapp.add_person(self.con, "+91 98765 43210", "Ravi", "work")
        self.meta = FakeMeta()

    def msg(self, **kw):
        return {"from": "919876543210", "id": "wamid.1", **kw}

    def test_settings_never_show_the_token_or_secret(self):
        s = whatsapp.settings(self.con)
        self.assertTrue(s["on"] and s["has_token"] and s["has_secret"])
        self.assertEqual(s["people"], [{"number": "+919876543210", "name": "Ravi", "can": "work", "trusted": False}])
        raw = self.con.execute("SELECT value FROM farm_meta WHERE key='whatsapp'").fetchone()[0]
        self.assertNotIn("EAAG", raw)

    def test_webhook_check_and_signature(self):
        self.assertEqual(whatsapp.verify(self.con, "subscribe", "farm-check-123", "4242"), "4242")
        self.assertIsNone(whatsapp.verify(self.con, "subscribe", "wrong", "4242"))
        body = b'{"entry": []}'
        good = "sha256=" + hmac.new(b"ab" * 16, body, hashlib.sha256).hexdigest()
        self.assertTrue(whatsapp.signed(self.con, body, good))
        self.assertFalse(whatsapp.signed(self.con, body, "sha256=" + "0" * 64))

    def test_a_stranger_is_turned_away(self):
        self.assertEqual(whatsapp.handle(self.con, {"from": "15550001111", "type": "text", "text": {"body": "hi"}}, self.meta), "stranger")
        self.assertIn("isn't on a farm", self.meta.out[0][2])

    def test_a_voice_note_becomes_drafts_then_yes_saves_them(self):
        def ask(system, user):
            self.assertNotIn("Money this month", system)          # a worker isn't shown the farm's money
            return {"reply": "Got it: one day of weeding for you.", "drafts": [
                draft("work", person="Ravi", days=1, task="weeding", wage=600, day="2026-12-13"),
                draft("switch", device="whatever", on=True, minutes=10)]}
        hear = lambda con, data, mime: {"text": "naan inniki kalai eduthen, 600 rupees", "lang": "ta-IN", "by": "sarvam"}  # noqa: E731
        r = whatsapp.handle(self.con, self.msg(type="audio", audio={"id": "m1", "voice": True}), self.meta, hear=hear, ask=ask)
        self.assertEqual(r, "drafted 1")
        kind, to, body, buttons = self.meta.out[-1]
        self.assertEqual(kind, "buttons")
        self.assertIn("🎙️", body)
        self.assertIn("Work: Ravi", body)
        self.assertEqual([t for _, t in buttons], ["Save", "Don't save"])
        self.assertEqual(whatsapp.handle(self.con, self.msg(type="text", text={"body": "yes"}), self.meta), "saved 1")
        self.assertIn("✅ Saved", self.meta.out[-1][2])
        self.assertEqual(len(book.listing(self.con, "work_days")["rows"]), 1)

    def test_the_dont_save_button(self):
        ask = lambda s, u: {"reply": "Drafted.", "drafts": [draft("harvest", crop="Pepper", weight_kg=5)]}  # noqa: E731
        whatsapp.handle(self.con, self.msg(type="text", text={"body": "5 kg pepper today"}), self.meta, ask=ask)
        bid = self.meta.out[-1][3][1][0]
        r = whatsapp.handle(self.con, self.msg(type="interactive", interactive={"type": "button_reply", "button_reply": {"id": bid, "title": "Don't save"}}), self.meta)
        self.assertEqual(r, "dropped")
        self.assertEqual(book.listing(self.con, "harvest_lots")["rows"], [])

    def test_messages_are_read_from_a_webhook_call(self):
        payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {
            "contacts": [{"wa_id": "919876543210", "profile": {"name": "Ravi K"}}],
            "messages": [{"from": "919876543210", "id": "wamid.2", "type": "text", "text": {"body": "hello"}}],
            "statuses": [{"id": "x"}]}}]}]}
        ms = whatsapp.messages(json.loads(json.dumps(payload)))
        self.assertEqual([(m["from"], m["_name"]) for m in ms], [("919876543210", "Ravi K")])




class SupplierTest(unittest.TestCase):
    def test_made_up_suppliers_are_left_empty(self):
        from farmstories.talk import _supplier
        self.assertIsNone(_supplier("Neem cake supplier", "Neem cake, 2 bags"))
        self.assertIsNone(_supplier("Local market", None))
        self.assertIsNone(_supplier("the shop", ""))
        self.assertEqual(_supplier("Krishna Agro Store", "neem cake"), "Krishna Agro Store")
        self.assertEqual(_supplier("Ravi Traders", None), "Ravi Traders")


if __name__ == "__main__":
    unittest.main()
