import os
import sqlite3
import tempfile
import unittest

from farmstories import boards, changes, schema

NOW = "2026-12-13T00:00:00Z"


class BoardsTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        os.environ["FARMSTORIES_KEYDIR"] = d
        self.con = sqlite3.connect(os.path.join(d, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test Farm", "d", NOW)

    def tearDown(self):
        self.con.close()

    def test_nothing_saved_is_todays_order(self):
        g = boards.get(self.con, "dev-1")
        self.assertEqual([c["name"] for c in g["home"]["cards"]], list(boards.HOME))
        self.assertEqual([c["name"] for c in g["phone"]["cards"]], list(boards.PHONE))
        self.assertFalse(g["home"]["own"] or g["home"]["farm_set"])
        self.assertEqual(g["about"], {"title": "", "text": "", "show": True})

    def test_the_farm_layout_and_a_devices_own(self):
        cards = [{"kind": "chart", "series": [{"key": "station.rain", "how": "sum"}], "period": "this_year",
                  "step": "month", "chart": "bar", "size": 2},
                 {"kind": "builtin", "name": "about"},
                 {"kind": "number", "series": [{"key": "money.spent", "filters": {"category": "Labour"}}],
                  "period": "12m"}]
        g = boards.save_layout(self.con, {"screen": "home", "cards": cards}, "dev-1")
        self.assertTrue(g["home"]["farm_set"])
        self.assertEqual([c["kind"] for c in g["home"]["cards"]], ["chart", "builtin", "number"])
        self.assertEqual(g["home"]["cards"][0]["chart"], "bar")
        # this computer's own: the farm's stays as it was
        g = boards.save_layout(self.con, {"screen": "home", "cards": cards[:1], "own": True}, "dev-1")
        self.assertTrue(g["home"]["own"])
        self.assertEqual(len(g["home"]["cards"]), 1)
        self.assertEqual(len(boards.get(self.con, "dev-2")["home"]["cards"]), 3)
        g = boards.save_layout(self.con, {"screen": "home", "cards": None, "own": True}, "dev-1")   # back to the farm's
        self.assertFalse(g["home"]["own"])
        self.assertEqual(len(g["home"]["cards"]), 3)
        g = boards.save_layout(self.con, {"screen": "home", "cards": None}, "dev-1")              # back to the built-in
        self.assertEqual([c["name"] for c in g["home"]["cards"]], list(boards.HOME))

    def test_refusals(self):
        for card, words in (({"kind": "chart", "series": [{"key": "nope"}]}, "no series"),
                            ({"kind": "rainbow"}, "a card is one of"),
                            ({"kind": "chart", "series": []}, "at least one"),
                            ({"kind": "number", "series": [{"key": "station.rain"}, {"key": "station.temp"}]}, "one series"),
                            ({"kind": "chart", "series": [{"key": "station.rain"}], "period": "forever"}, "a period"),
                            ({"kind": "builtin", "name": "nope"}, "no built-in"),
                            ({"kind": "heading", "text": "x"}, "a card is one of")):
            with self.assertRaises(ValueError) as e:
                boards.save_layout(self.con, {"screen": "home", "cards": [card]})
            self.assertIn(words, str(e.exception))
        with self.assertRaises(ValueError):
            boards.save_layout(self.con, {"screen": "home", "cards": [], "own": True}, "")

    def test_about(self):
        a = boards.save_about(self.con, {"title": "Our farm", "text": "Shade coffee and pepper."})
        self.assertEqual(a, {"title": "Our farm", "text": "Shade coffee and pepper.", "show": True})
        self.assertFalse(boards.save_about(self.con, {"show": False})["show"])
        self.assertEqual(boards.about(self.con)["text"], "Shade coffee and pepper.")   # hiding keeps the words
        with self.assertRaises(ValueError):
            boards.save_about(self.con, {"text": "x" * 4000})

    def test_reports(self):
        r = boards.save_report(self.con, {"title": "Rain and money", "period": "last_year", "blocks": [
            {"kind": "heading", "text": "The rains"},
            {"kind": "chart", "series": [{"key": "station.rain"}], "step": "month"},
            {"kind": "builtin", "name": "story.what_we_did"}]})["reports"]
        self.assertEqual(len(r), 1)
        uid = r[0]["uid"]
        self.assertEqual([b["kind"] for b in r[0]["blocks"]], ["heading", "chart", "builtin"])
        r = boards.save_report(self.con, {"uid": uid, "title": "Rain", "blocks": []})["reports"]
        self.assertEqual((len(r), r[0]["title"], r[0]["period"]), (1, "Rain", "this_year"))
        self.assertEqual(boards.save_report(self.con, {"uid": uid, "delete": True})["reports"], [])
        with self.assertRaises(ValueError):
            boards.save_report(self.con, {"title": ""})

    def test_a_layout_change_is_logged_for_undo(self):
        changes.schema(self.con)
        w = changes.watch(self.con)
        changes.start("desk", "test")
        try:
            changes.arm(self.con, changes.trigger_sql(w))
            boards.save_layout(self.con, {"screen": "home", "cards": [{"kind": "builtin", "name": "about"}]})
            boards.save_about(self.con, {"text": "Coffee under shade."})
        finally:
            changes.stop()
        logged = {k for (k,) in self.con.execute("SELECT k FROM change_rows WHERE tbl='farm_meta'")}
        self.assertEqual(logged, {"boards", "farm_about"})


if __name__ == "__main__":
    unittest.main()
