"""The journal: plain words in, the same records the forms make out.

The reader (Claude) is replaced by a stand-in that returns fixed findings, so
these tests need no internet and cost nothing.
"""
import json
import os
import sqlite3
import tempfile
import time
import unittest
import urllib.error
import urllib.request

from farmstories import journal
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.helpers import serve
from tests.test_import import build_source

CODE = "1234-5678-9012"
ENTRY = ("Today on the farm it's a warm day and we expect rain based on the forecast. So we decided to plant "
         "two pepper vines, P1 variety, against the silver oaks in the upper plot. In the evening we saw bees "
         "buzzing around the flowering trees. Mulched Black Pepper 2 with banana leaves.")


def item(**kw):
    base = {"type": "note", "summary": "", "when": "2026-12-09", "time_of_day": "unknown", "species": "",
            "variety": "", "count": 0, "work_kind": "none", "plants": [], "place": "", "support_species": "",
            "amount": "", "certain": True, "question": ""}
    base.update(kw)
    return base


FINDINGS = [
    item(type="weather", summary="Warm day, rain expected from the forecast."),
    item(type="planted", summary="Planted two P1 pepper vines on silver oaks.", species="Black Pepper",
         variety="P1", count=2, place="Upper Plot", support_species="Silver Oak", certain=False,
         question="Which two silver oaks?"),
    item(type="sighting", summary="Bees buzzing around the flowering trees.", species="bees", time_of_day="evening"),
    item(type="work", summary="Mulched Black Pepper 2 with banana leaves.", work_kind="mulched",
         plants=["Black Pepper 2"]),
    item(type="work", summary="Pruned the mystery tree.", work_kind="pruned", plants=["No Such Plant"]),
]


class FakeReader:
    def __init__(self, findings=FINDINGS):
        self.findings = findings
        self.seen = []

    def __call__(self, text, date, ctx):
        self.seen.append((text, date, ctx))
        return self.findings


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.con = sqlite3.connect(self.farm)
        upgrade(self.con)
        journal.set_ai_reads(self.con, True)        # off by default for a new farm; these tests are about reading
        # Two more oaks with nothing climbing them, so "which oaks?" has an answer.
        oak = self.con.execute("SELECT uid, spot_uid, species_uid, area_uid FROM plantings "
                               "WHERE label='Silver Oak' AND number=1").fetchone()
        geom = self.con.execute("SELECT geom FROM spots WHERE uid=?", (oak[1],)).fetchone()[0]
        for n in (2, 10):
            self.con.execute("INSERT INTO spots (uid, created_at, updated_at, layer, geom) VALUES (?,?,?,?,?)",
                             ("spot-oak-%d" % n, "x", "x", "plant_spot", geom))
            self.con.execute("INSERT INTO plantings (uid, created_at, updated_at, spot_uid, species_uid, area_uid, "
                             "label, number, planted_on) VALUES (?,?,?,?,?,?,?,?,?)",
                             ("oak-%d" % n, "x", "x", "spot-oak-%d" % n, oak[2], oak[3], "Silver Oak", n, "2018-06-01"))
        self.con.commit()

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def q(self, sql, *a):
        return self.con.execute(sql, a).fetchall()

    def test_words_are_kept_even_before_reading(self):
        uid = journal.save_entry(self.con, ENTRY, "2026-12-09T05:00:00Z")
        e = journal.entry(self.con, uid)
        self.assertEqual(e["text"], ENTRY)
        self.assertEqual(e["status"], "waiting")
        self.assertEqual(journal.waiting(self.con), [uid])

    def test_offline_entry_waits_and_keeps_its_words(self):
        uid = journal.save_entry(self.con, ENTRY)

        def offline(*a):
            raise journal.ReaderUnavailable("no internet connection")
        with self.assertRaises(journal.ReaderUnavailable):
            journal.read_entry(self.con, uid, offline)
        e = journal.entry(self.con, uid)
        self.assertEqual((e["status"], e["error"]), ("waiting", "no internet connection"))

    def test_reader_never_sees_land_records_or_threatened_plants(self):
        self.con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name) VALUES "
                         "('land1','x','x','land','Survey 12/3 owner R. Kumar')")
        self.con.execute("UPDATE species SET sensitive=1 WHERE common_name LIKE 'Black Pepper%'")
        self.con.commit()
        ctx = json.dumps(journal.farm_context(self.con))
        self.assertNotIn("Survey", ctx)
        self.assertNotIn("Black Pepper", ctx)
        self.assertNotIn("Test farm", ctx)
        self.assertIn("Silver Oak #1", ctx)

    def test_clear_facts_are_saved_and_unsure_ones_asked(self):
        uid = journal.save_entry(self.con, ENTRY, "2026-12-09T05:00:00Z")
        e = journal.read_entry(self.con, uid, FakeReader())
        self.assertEqual(e["status"], "read")
        by = {i["summary"]: i for i in e["items"]}
        self.assertEqual(by["Warm day, rain expected from the forecast."]["status"], "saved")
        self.assertEqual(by["Bees buzzing around the flowering trees."]["status"], "saved")
        mulch = by["Mulched Black Pepper 2 with banana leaves."]
        self.assertEqual((mulch["status"], mulch["plants"]), ("saved", ["Black Pepper #2"]))
        ev = self.q("SELECT e.kind, p.label || ' ' || p.number, e.attrs FROM events e JOIN plantings p ON p.uid=e.subject_uid "
                    "WHERE e.kind='mulched' AND e.attrs LIKE '%journal_uid%'")
        self.assertEqual(ev[0][:2], ("mulched", "Black Pepper 2"))
        self.assertEqual(json.loads(ev[0][2])["journal_uid"], uid)
        bees = self.q("SELECT attrs FROM events WHERE kind='observation' AND notes LIKE 'Bees%'")
        self.assertEqual(json.loads(bees[0][0])["how"], "seen")
        # An unknown plant is not guessed: the work is kept on the farm as a whole.
        self.assertEqual(self.q("SELECT subject_type FROM events WHERE notes='Pruned the mystery tree.'"), [("farm",)])
        plant = by["Planted two P1 pepper vines on silver oaks."]
        self.assertEqual(plant["status"], "question")
        self.assertEqual(plant["question"], "Which two silver oaks?")
        self.assertEqual([o["id"] for o in plant["options"]], ["free", "pick", "no_place", "skip"])
        self.assertIn("first 2 silver oak", plant["options"][0]["label"])
        self.assertEqual(self.q("SELECT count(*) FROM plantings WHERE variety='P1'"), [(0,)])

    def test_answering_plants_on_the_free_trees(self):
        uid = journal.save_entry(self.con, ENTRY, "2026-12-09T05:00:00Z")
        e = journal.read_entry(self.con, uid, FakeReader())
        q = [i for i in e["items"] if i["status"] == "question"][0]
        e = journal.answer(self.con, q["uid"], "free")
        self.assertEqual([i["status"] for i in e["items"] if i["uid"] == q["uid"]], ["answered"])
        rows = self.q("SELECT p.label || ' ' || p.number, p.variety, p.planted_on, sup.label || ' ' || sup.number FROM plantings p "
                      "JOIN plantings sup ON sup.uid=p.support_uid WHERE p.variety='P1' ORDER BY p.label")
        # Oaks in number order (2 before 10); labels carry on from the farm's own numbering.
        self.assertEqual(rows, [("Black Pepper 3", "P1", "2026-12-09", "Silver Oak 2"),
                                ("Black Pepper 4", "P1", "2026-12-09", "Silver Oak 10")])
        planted = self.q("SELECT count(*) FROM events WHERE kind='planted' AND attrs LIKE ?", '%' + uid + '%')
        self.assertEqual(planted, [(2,)])
        # Asking again changes nothing.
        journal.answer(self.con, q["uid"], "free")
        self.assertEqual(self.q("SELECT count(*) FROM plantings WHERE variety='P1'"), [(2,)])

    def test_deleting_an_entry_undoes_what_it_filed(self):
        keep = journal.save_entry(self.con, "A quiet day.", "2026-12-08T05:00:00Z")
        uid = journal.save_entry(self.con, ENTRY, "2026-12-09T05:00:00Z")
        e = journal.read_entry(self.con, uid, FakeReader())
        q = [i for i in e["items"] if i["status"] == "question"][0]
        journal.answer(self.con, q["uid"], "free")
        self.assertEqual(self.q("SELECT count(*) FROM plantings WHERE variety='P1' AND deleted_at IS NULL"), [(2,)])
        out = journal.delete_entry(self.con, uid)
        self.assertEqual(out["plantings"], 2)
        self.assertEqual(self.q("SELECT count(*) FROM plantings WHERE variety='P1' AND deleted_at IS NULL"), [(0,)])
        self.assertEqual(self.q("SELECT count(*) FROM events WHERE deleted_at IS NULL AND attrs LIKE ?", '%' + uid + '%'), [(0,)])
        self.assertEqual([x["uid"] for x in journal.recent(self.con)], [keep])
        with self.assertRaises(KeyError):
            journal.delete_entry(self.con, uid)

    def test_answering_with_trees_picked_on_the_map(self):
        uid = journal.save_entry(self.con, ENTRY, "2026-12-09T05:00:00Z")
        e = journal.read_entry(self.con, uid, FakeReader())
        q = [i for i in e["items"] if i["status"] == "question"][0]
        busy = self.q("SELECT uid FROM plantings WHERE label='Silver Oak' AND number=1")[0][0]  # has a pepper already
        with self.assertRaises(ValueError):
            journal.answer(self.con, q["uid"], "pick", plants=["oak-10", busy])
        with self.assertRaises(ValueError):
            journal.answer(self.con, q["uid"], "pick", plants=["oak-10"])  # entry said two
        journal.answer(self.con, q["uid"], "pick", plants=["oak-10", "oak-2"])
        rows = self.q("SELECT sup.label || ' ' || sup.number FROM plantings p JOIN plantings sup ON sup.uid=p.support_uid "
                      "WHERE p.variety='P1' ORDER BY sup.number")
        self.assertEqual(rows, [("Silver Oak 2",), ("Silver Oak 10",)])

    def test_laptop_model_reads_when_claude_cannot(self):
        uid = journal.save_entry(self.con, ENTRY)
        real_c, real_l = journal.claude_reader, journal.local_reader

        def offline(model):
            def read(*a):
                raise journal.ReaderUnavailable("no internet connection")
            return read
        journal.claude_reader = offline
        journal.local_reader = lambda model: FakeReader(FINDINGS[:1])
        journal.set_model(self.con, "claude-opus-5-5")
        journal.set_local_model(self.con, "")
        try:
            with self.assertRaises(journal.ReaderUnavailable):
                journal.read_entry(self.con, uid)  # no computer model set: it waits
            self.assertEqual(journal.entry(self.con, uid)["status"], "waiting")
            journal.set_local_model(self.con, "qwen3:4b")
            e = journal.read_entry(self.con, uid)
            self.assertEqual((e["status"], e["reader"]), ("read", "local:qwen3:4b"))
        finally:
            journal.claude_reader, journal.local_reader = real_c, real_l

    def test_skip_saves_nothing(self):
        uid = journal.save_entry(self.con, ENTRY)
        e = journal.read_entry(self.con, uid, FakeReader())
        q = [i for i in e["items"] if i["status"] == "question"][0]
        e = journal.answer(self.con, q["uid"], "skip")
        self.assertEqual(self.q("SELECT count(*) FROM plantings WHERE variety='P1'"), [(0,)])
        self.assertIn("skipped", [i["status"] for i in e["items"]])

    def test_laptop_reads_by_default_once_ai_is_on(self):
        uid = journal.save_entry(self.con, ENTRY)
        real_c, real_l = journal.claude_reader, journal.local_reader
        def never(model):
            raise AssertionError("Claude must not be asked unless chosen")
        journal.claude_reader = never
        journal.local_reader = lambda model: FakeReader(FINDINGS[:1])
        journal.set_local_model(self.con, "qwen3:14b")
        try:
            e = journal.read_entry(self.con, uid)
            self.assertEqual(e["reader"], "local:qwen3:14b")
        finally:
            journal.claude_reader, journal.local_reader = real_c, real_l

    def test_model_setting(self):
        self.assertEqual(journal.get_model(self.con), "local")
        journal.set_model(self.con, "claude-haiku-5-5")
        self.assertEqual(journal.get_model(self.con), "claude-haiku-5-5")
        with self.assertRaises(ValueError):
            journal.set_model(self.con, "some-other-model")


class JournalServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        c = sqlite3.connect(self.farm)
        upgrade(c)
        journal.set_ai_reads(c, True)
        c.close()
        self.fake = FakeReader(FINDINGS[:1])
        self._real = journal.claude_reader, journal.local_reader, journal.local_models
        journal.claude_reader = journal.local_reader = lambda model: self.fake
        journal.local_models = lambda: []          # never reach a real Ollama in tests
        self.srv = serve(self.farm)   # no background jobs: a test never reaches the internet
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        journal.claude_reader, journal.local_reader, journal.local_models = self._real
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def req(self, method, path, body=None, code=CODE):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method)
        r.add_header("X-Farm-Code", code)
        if data is not None:
            r.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_save_then_read_in_background(self):
        self.req("PUT", "/journal/model", {"model": "claude-opus-5-5"})
        st, e = self.req("POST", "/journal", {"text": "Warm today, rain later.", "at": "2026-12-09T05:00:00Z"})
        self.assertEqual((st, e["status"], e["text"]), (200, "waiting", "Warm today, rain later."))
        for _ in range(50):
            st, j = self.req("GET", "/journal")
            if j["entries"][0]["status"] == "read":
                break
            time.sleep(0.05)
        self.assertEqual(j["entries"][0]["status"], "read")
        self.assertEqual(j["entries"][0]["items"][0]["kind"], "weather")
        self.assertEqual(j["model"], "claude-opus-5-5")

    def test_needs_the_code_and_words(self):
        self.assertEqual(self.req("GET", "/journal", code="wrong")[0], 401)
        self.assertEqual(self.req("POST", "/journal", {"text": "   "})[0], 400)
        self.assertEqual(self.req("PUT", "/journal/model", {"model": "gpt"})[0], 400)
        self.assertEqual(self.req("PUT", "/journal/model", {"model": "claude-haiku-5-5"}),
                         (200, {"model": "claude-haiku-5-5", "local_model": "", "ai": True}))
        self.assertEqual(self.req("PUT", "/journal/model", {"local_model": "qwen3:4b"})[1]["local_model"], "qwen3:4b")
        self.assertEqual(self.req("PUT", "/journal/model", {"local_model": "bad name; rm"})[0], 400)


if __name__ == "__main__":
    unittest.main()
