"""The journal as a diary: change an entry (its earlier words kept), write for any day, photos, a star and #tags,
the calendar, counts and "on this day", no AI at all, and the farm's own day written from its records.

All data is made up in the test; the reader is a stand-in, so nothing reaches the internet.
"""
import json
import os
import sqlite3
import tempfile
import time
import unittest
import urllib.error
import urllib.request

from farmstories import daybook, journal
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests.helpers import serve
from tests.test_journal import FakeReader, item
from tests.test_import import build_source

CODE = "1234-5678-9012"
WORK = [item(type="work", summary="Mulched Black Pepper 2.", work_kind="mulched", plants=["Black Pepper 2"])]


def farm(tmp):
    src = os.path.join(tmp, "src", "farm.gpkg")
    os.makedirs(os.path.dirname(src))
    build_source(src, os.path.dirname(src))
    path = os.path.join(tmp, "farm.gpkg")
    import_gpkg(src, path, "Test farm")
    con = sqlite3.connect(path)
    upgrade(con)
    return path, con


class IndiaTime:
    """Run with the farm's clock in India (UTC+05:30), whatever the machine's own zone is."""
    def __enter__(self):
        if not hasattr(time, "tzset"):   # Windows: the machine's zone can't be changed from inside Python
            raise unittest.SkipTest("needs time.tzset (Mac and Linux) to run with the clock in India")
        self.old = os.environ.get("TZ")
        os.environ["TZ"] = "Asia/Kolkata"
        time.tzset()

    def __exit__(self, *a):
        if self.old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.old
        time.tzset()


class DiaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path, self.con = farm(self.tmp.name)
        self.con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('journal_auto', ?)", (json.dumps({"on": False}),))
        self.con.commit()
        journal.set_ai_reads(self.con, True)        # off by default for a new farm

    def words(self):
        return sorted(r[0] for r in self.con.execute("SELECT text FROM journal WHERE deleted_at IS NULL"))

    def test_two_phones_with_one_name_for_an_entry_lose_no_words(self):
        journal.save_entry(self.con, "The well ran dry", device="p1", uid="dup00001")
        for _ in range(2):       # sent again when the answer is lost: still one entry
            journal.save_entry(self.con, "The well ran dry. A new one is drilled", device="p2", uid="dup00001")
        self.assertEqual(self.words(), ["The well ran dry", "The well ran dry. A new one is drilled"])
        journal.update_entry(self.con, "dup00001", "The well is fine")
        journal.save_entry(self.con, "The well ran dry", device="p1", uid="dup00001")        # an old copy of it
        self.assertEqual(self.words()[0], "The well is fine")

    def test_words_written_while_the_entry_was_deleted_are_kept(self):
        journal.save_entry(self.con, "Rain", device="p1", uid="gone0001")
        self.con.execute("UPDATE journal SET deleted_at='x' WHERE uid='gone0001'")
        journal.save_entry(self.con, "Rain", device="p1", uid="gone0001")
        self.assertEqual(self.words(), [])
        journal.save_entry(self.con, "Rain all night, the bund held", device="p1", uid="gone0001")
        self.assertEqual(self.words(), ["Rain all night, the bund held"])

    def test_a_photo_alone_may_be_starred_before_the_photo_comes(self):
        journal.save_entry(self.con, "", device="p1", uid="photo001", photos=True)
        self.assertTrue(journal.update_entry(self.con, "photo001", "", starred=True)["starred"])
        journal.save_entry(self.con, "Words", device="p1", uid="words001")
        with self.assertRaises(ValueError):
            journal.update_entry(self.con, "words001", "")

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def q(self, sql, *a):
        return self.con.execute(sql, a).fetchall()

    def test_changing_words_keeps_the_old_ones_and_reads_again(self):
        uid = journal.save_entry(self.con, "Mulched pepper two.", "2026-12-09T09:00:00+05:30")
        journal.read_entry(self.con, uid, FakeReader(WORK))
        made = journal.entry(self.con, uid)["items"][0]["made"]
        self.assertTrue(made)
        e = journal.update_entry(self.con, uid, text="Mulched pepper two with banana leaves.")
        self.assertEqual((e["text"], e["status"], e["versions"], e["items"]),
                         ("Mulched pepper two with banana leaves.", "waiting", 1, []))
        self.assertEqual(self.q("SELECT deleted_at IS NOT NULL FROM events WHERE uid=?", made[0]), [(1,)])
        self.assertEqual(journal.versions(self.con, uid)[0]["text"], "Mulched pepper two.")
        journal.read_entry(self.con, uid, FakeReader(WORK))
        self.assertEqual(journal.entry(self.con, uid)["status"], "read")

    def test_words_changed_while_it_was_being_read_are_read_again(self):
        uid = journal.save_entry(self.con, "Mulched pepper two.", "2026-12-09T09:00:00+05:30")

        def slow_reader(text, day, context):
            # the person changes the entry while the model is still thinking
            journal.update_entry(self.con, uid, text="Mulched pepper three.")
            return FakeReader(WORK)(text, day, context)

        e = journal.read_entry(self.con, uid, slow_reader)
        self.assertEqual((e["status"], e["items"], e["text"]), ("waiting", [], "Mulched pepper three."))
        self.assertEqual(self.q("SELECT count(*) FROM events WHERE kind='mulched' AND deleted_at IS NULL"), [(0,)])
        self.assertEqual(journal.read_entry(self.con, uid, FakeReader(WORK))["status"], "read")

    def test_a_star_alone_changes_nothing_else(self):
        uid = journal.save_entry(self.con, "Quiet day.", "2026-12-09T09:00:00+05:30")
        journal.read_entry(self.con, uid, FakeReader([]))
        e = journal.update_entry(self.con, uid, starred=True)
        self.assertEqual((e["starred"], e["status"], e["versions"]), (True, "read", 0))
        self.assertEqual([x["uid"] for x in journal.entries(self.con, starred=True)], [uid])

    def test_no_ai_reads_nothing(self):
        waiting = journal.save_entry(self.con, "Written before.")
        journal.set_ai_reads(self.con, False)
        self.assertEqual(journal.entry(self.con, waiting)["reader"], "none")
        uid = journal.save_entry(self.con, "Planted twelve pepper vines.")
        e = journal.entry(self.con, uid)
        self.assertEqual((e["status"], e["reader"]), ("read", "none"))
        self.assertEqual(journal.waiting(self.con), [])
        self.assertEqual(journal.read_entry(self.con, uid, FakeReader(WORK))["items"], [])   # even if asked
        journal.update_entry(self.con, uid, text="Planted thirteen pepper vines.")
        self.assertEqual(journal.entry(self.con, uid)["reader"], "none")                     # still unread
        with self.assertRaises(ValueError):
            journal.read_again(self.con, uid)
        journal.set_ai_reads(self.con, True)
        self.assertEqual(journal.read_again(self.con, uid)["status"], "waiting")

    def test_any_day_and_the_farms_clock(self):
        with IndiaTime():
            uid = journal.save_entry(self.con, "Written up later.", "2026-11-02")
            self.assertEqual(journal.entry(self.con, uid)["day"], "2026-11-02")
            # stored in UTC before this change: 20:00 UTC is 01:30 the next morning in India
            early = journal.save_entry(self.con, "Up before dawn.", "2026-12-09T20:00:00Z")
            self.assertEqual(journal.entry(self.con, early)["day"], "2026-12-10")
            self.assertEqual([e["uid"] for e in journal.entries(self.con, "2026-12-10", "2026-12-10")], [early])
            cal = journal.calendar(self.con, "2026-11-01", "2026-11-30")
            self.assertEqual(list(cal), ["2026-11-02"])
            self.assertEqual(cal["2026-11-02"]["first"], "Written up later.")
        with self.assertRaises(ValueError):
            journal.save_entry(self.con, "x", "last tuesday")

    def test_photos(self):
        media = os.path.join(self.tmp.name, "media")
        uid = journal.save_entry(self.con, "", "2026-12-09T09:00:00+05:30", photos=True)
        m = journal.add_media(self.con, media, uid, "IMG_1.jpg", b"\xff\xd8 a photo", "The new bed")
        self.assertTrue(os.path.exists(os.path.join(media, m["name"])))
        e = journal.entry(self.con, uid)
        self.assertEqual([(x["kind"], x["caption"]) for x in e["media"]], [("photo", "The new bed")])
        again = journal.add_media(self.con, media, uid, "IMG_1.jpg", b"\xff\xd8 a photo")   # a phone sending it twice
        self.assertEqual((again["uid"], len(journal.entry(self.con, uid)["media"])), (m["uid"], 1))
        with self.assertRaises(ValueError):
            journal.add_media(self.con, media, uid, "notes.pdf", b"%PDF")
        with self.assertRaises(ValueError):
            journal.save_entry(self.con, "")                       # nothing at all
        journal.delete_entry(self.con, uid)
        self.assertEqual(self.q("SELECT deleted_at IS NOT NULL FROM media WHERE uid=?", m["uid"]), [(1,)])

    def test_tags_search_counts_and_on_this_day(self):
        with IndiaTime():
            for day, text in (("2026-12-08", "Rain at last #monsoon"), ("2026-12-09", "Pepper flowering #pepper"),
                              ("2026-12-10", "More #pepper spikes"), ("2025-12-10", "A year ago today")):
                journal.save_entry(self.con, text, day)
            s = journal.stats(self.con, "2026-12-10")
            self.assertEqual((s["entries"], s["streak"], s["best_streak"]), (4, 3, 3))
            self.assertEqual(s["tags"][0], {"tag": "pepper", "n": 2})
            self.assertEqual(len(journal.entries(self.con, q="#pepper")), 2)
            self.assertEqual([e["text"] for e in journal.on_this_day(self.con, "2026-12-10")], ["A year ago today"])
            self.assertEqual(journal.tags_in("Rain #monsoon, #Monsoon and a&#39;s"), ["monsoon"])


class FarmDayTest(unittest.TestCase):
    """The farm's own day, from made-up records."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path, self.con = farm(self.tmp.name)
        c = self.con
        c.executescript("""
          CREATE TABLE IF NOT EXISTS sound_hours (day TEXT NOT NULL, bid TEXT NOT NULL, scientific TEXT, common TEXT,
            grp TEXT, hours TEXT NOT NULL, calls INTEGER NOT NULL, best REAL, source TEXT, PRIMARY KEY (day, bid));
          CREATE TABLE IF NOT EXISTS species_traits (scientific TEXT PRIMARY KEY, common TEXT, traits TEXT NOT NULL,
            fetched_at TEXT);""")
        rows = [("2026-12-01", "b1", "Turdus testus", "Test Thrush", "Aves", 40, 0.9),
                ("2026-12-02", "b1", "Turdus testus", "Test Thrush", "Aves", 10, 0.9),
                ("2026-12-02", "b2", "Pica nova", "New Magpie", "Aves", 25, 0.95),
                ("2026-12-02", "b3", None, None, "Aves", 6, 0.9),                    # threatened: no name in the file
                ("2026-12-02", "b4", "Dubia dubia", "Unsure Warbler", "Aves", 1, 0.3)]  # too unsure to count
        c.executemany("INSERT INTO sound_hours VALUES (?,?,?,?,?,'6',?,?,'test')", rows)
        ev = "INSERT INTO events (uid, created_at, updated_at, at, kind, subject_type, origin, attrs) VALUES (?,?,?,?,?,?,?,?)"
        c.execute(ev, ("wx-2026-12-02", "x", "x", "2026-12-02T00:00:00", "weather", "farm", "station",
                       json.dumps({"rain_mm": 4.2, "t_min": 18.0, "t_max": 27.5})))
        c.execute(ev, ("inat-1", "x", "x", "2026-12-02T10:00:00", "observation", "farm", "import",
                       json.dumps({"what": "Test Butterfly", "scientific": "Papilio testus", "rank": "species"})))
        c.execute(ev, ("inat-2", "x", "x", "2026-12-02T11:00:00", "observation", "farm", "import",
                       json.dumps({"what": "Flies", "scientific": "Diptera", "rank": "order"})))
        c.execute(ev, ("inat-3", "x", "x", "2026-12-02T11:00:00", "observation", "farm", "import",
                       json.dumps({"what": "Neighbour Owl", "scientific": "Strix near", "where": "around"})))
        c.execute(ev, ("w-1", "x", "x", "2026-12-02T08:00:00+05:30", "mulched", "farm", "manual", "{}"))
        c.execute(ev, ("w-2", "x", "x", "2026-12-02T09:00:00+05:30", "photo", "farm", "manual", "{}"))
        c.execute(ev, ("w-3", "x", "x", "2026-12-02T09:10:00+05:30", "photo", "farm", "manual", "{}"))
        c.execute(ev, ("wx-2026-12-03", "x", "x", "2026-12-03T00:00:00", "weather", "farm", "station",
                       json.dumps({"rain_mm": 0, "t_min": 17.0, "t_max": 28.0})))   # weather alone: no entry
        c.commit()

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def text(self, day):
        r = self.con.execute("SELECT text FROM journal WHERE uid=? AND deleted_at IS NULL", (daybook.uid_of(day),)).fetchone()
        return r[0] if r else None

    def test_the_day_in_plain_words(self):
        with IndiaTime():
            r = daybook.fill(self.con, "2026-12-05")
        t = self.text("2026-12-02")
        self.assertIn("**Weather** 4.2 mm of rain, 18 to 27.5 °C.", t)
        self.assertIn("**Heard** 3 kinds of bird, most of all New Magpie and Test Thrush. "
                      "New to the farm: New Magpie and 1 protected species (not named).", t)
        self.assertIn("**Seen** 1 kind: Test Butterfly.", t)        # not "Flies", not the owl around the farm
        self.assertIn("**Work** Mulched and took 2 photos.", t)
        self.assertNotIn("Unsure Warbler", t)
        self.assertIsNone(self.text("2026-12-03"))                    # only the weather
        self.assertIn("Test Thrush", self.text("2026-12-01"))       # the made-up farm has other days too
        self.assertGreaterEqual(r["made"], 2)
        e = journal.entry(self.con, daybook.uid_of("2026-12-02"))
        self.assertEqual((e["kind"], e["status"], e["reader"]), ("farm", "read", "farm"))
        self.assertEqual(journal.waiting(self.con), [])               # never read for records

    def test_a_sighting_that_cant_be_read_takes_nothing_out_of_the_diary(self):
        with IndiaTime():
            daybook.fill(self.con, "2026-12-05")
            self.con.execute("UPDATE events SET attrs='{broken' WHERE rowid IN (SELECT rowid FROM events "
                             "WHERE kind='observation' AND at LIKE '2026-12-02%' LIMIT 1)")
            self.con.commit()
            with self.assertRaises((ValueError, sqlite3.Error)):
                daybook.fill(self.con, "2026-12-05")
            self.con.rollback()
        self.assertIn("**Seen** 1 kind: Test Butterfly.", self.text("2026-12-02"))

    def test_late_records_are_filled_in_and_people_keep_theirs(self):
        with IndiaTime():
            daybook.fill(self.con, "2026-12-05")
            self.con.execute("INSERT INTO sound_hours VALUES ('2026-12-04','b2','Pica nova','New Magpie','Aves','6',30,0.9,'t')")
            self.con.commit()
            self.assertEqual(daybook.fill(self.con, "2026-12-05")["made"], 1)      # the feed came back
            uid = daybook.uid_of("2026-12-04")
            journal.update_entry(self.con, uid, text="My own words about the magpie.")
            self.con.execute("INSERT INTO sound_hours VALUES ('2026-12-04','b1','Turdus testus','Test Thrush','Aves','6',30,0.9,'t')")
            self.con.commit()
            daybook.fill(self.con, "2026-12-05")
            self.assertEqual(self.text("2026-12-04"), "My own words about the magpie.")
            journal.delete_entry(self.con, daybook.uid_of("2026-12-01"))
            daybook.fill(self.con, "2026-12-05")
            self.assertIsNone(self.text("2026-12-01"))                              # deleted stays deleted

    def test_parts_and_the_switch(self):
        with IndiaTime():
            daybook.fill(self.con, "2026-12-05")
            daybook.set_settings(self.con, {"parts": [p for p in daybook.PARTS if p != "birds"]})
            daybook.fill(self.con, "2026-12-05")
            self.assertNotIn("Heard", self.text("2026-12-02"))
            self.assertIsNone(self.text("2026-12-01"))                              # birds only: put away
            daybook.set_settings(self.con, {"parts": list(daybook.PARTS)})
            daybook.fill(self.con, "2026-12-05")
            self.assertIn("Test Thrush", self.text("2026-12-01"))                   # and back again
            daybook.set_settings(self.con, {"on": False})
            self.assertEqual(journal.entries(self.con, kind="farm"), [])
            self.assertEqual(daybook.fill(self.con, "2026-12-06")["made"], 0)
            with self.assertRaises(ValueError):
                daybook.set_settings(self.con, {"parts": ["gossip"]})


class JournalRoutesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.farm, con = farm(self.tmp.name)
        con.close()
        self._real = journal.claude_reader, journal.local_reader, journal.local_models
        journal.claude_reader = journal.local_reader = lambda model: FakeReader([])
        journal.local_models = lambda: []
        self.srv = serve(self.farm)   # no background jobs: a test never reaches the internet
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        journal.claude_reader, journal.local_reader, journal.local_models = self._real
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def req(self, method, path, body=None, raw=None):
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method)
        r.add_header("X-Farm-Code", CODE)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_write_change_photo_and_calendar(self):
        st, r = self.req("PUT", "/journal/model", {"ai": False})
        self.assertEqual((st, r["ai"]), (200, False))
        st, e = self.req("POST", "/journal", {"uid": "entry-0001", "text": "Rain all day #monsoon", "at": "2026-11-20"})
        self.assertEqual((st, e["reader"]), (200, "none"))
        st, e = self.req("PUT", "/journal/entry-0001", {"text": "Rain all day and night #monsoon", "starred": True})
        self.assertEqual((st, e["versions"], e["starred"]), (200, 1, True))
        st, m = self.req("PUT", "/journal/entry-0001/media?name=bed.jpg&caption=Wet%20bed", raw=b"\xff\xd8jpeg")
        self.assertEqual((st, m["caption"]), (200, "Wet bed"))
        st, j = self.req("GET", "/journal?month=2026-11&q=%23monsoon")
        self.assertEqual((st, len(j["entries"]), j["calendar"]["2026-11-20"]["photos"]), (200, 1, 1))
        self.assertEqual(j["entries"][0]["media"][0]["caption"], "Wet bed")
        self.assertEqual(self.req("GET", "/journal/entry-0001/versions")[1]["versions"][0]["text"], "Rain all day #monsoon")
        self.assertEqual(self.req("GET", "/journal?month=26-11")[0], 400)
        st, a = self.req("PUT", "/journal/auto", {"on": False})
        self.assertEqual((st, a["on"]), (200, False))
        self.assertEqual(self.req("POST", "/journal/fill")[0], 200)


if __name__ == "__main__":
    unittest.main()
