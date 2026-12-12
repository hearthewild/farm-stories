"""The Claude Desktop connector (connector.py, `farmstories mcp`): what Claude is shown, and that a plan it proposes
goes in as drafts only."""
import asyncio
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import ai as A
from farmstories import connector as C
from farmstories import journal as J
from farmstories import planner as P
from farmstories import tasks as T
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.schema import upgrade
from tests import helpers
from tests.test_import import build_source

try:
    import mcp  # noqa: F401
    HAVE_MCP = True
except ImportError:
    HAVE_MCP = False

FARM = "Secret Valley Farm"
SECRET = re.compile(r"secret valley|malabar lily|lilium secretum|12\.91|75\.84|\b(7[0-9]|1[0-9])\.\d{4,}", re.I)

PLAN = {"overview": "Fill the gaps with natives.",
        "notes": [{"title": "Soil", "text": "Add compost."}],
        "years": [{"when": "Year 1", "steps": ["Plant the windbreak"]}],
        "months": [{"month": 6, "steps": ["Plant with the first rains"]}],
        "avoid": [{"plant": "Lantana", "why": "invasive"}],
        "items": [{"what": "Jamun (Syzygium cumini)", "count": 2, "layer": "canopy", "area": "", "spacing_m": 8,
                   "points": [{"x": 3, "y": 4}, {"x": 11, "y": 4}], "season": "with the first rains",
                   "why": "Fruit for birds.", "goal": "birds", "guild": "with pepper"},
                  {"what": "Gliricidia", "count": 1, "layer": "sub-canopy", "area": "", "spacing_m": 3,
                   "points": [{"x": 5, "y": 5}], "season": "now", "why": "Nitrogen.", "goal": "soil", "guild": "-"}]}


def counts(con):
    return {"planned": con.execute("SELECT count(*) FROM plantings WHERE status='planned' AND deleted_at IS NULL").fetchone()[0],
            "tasks": con.execute("SELECT count(*) FROM tasks WHERE deleted_at IS NULL").fetchone()[0],
            "spots": con.execute("SELECT count(*) FROM spots WHERE deleted_at IS NULL").fetchone()[0]}


class FarmCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"FARMSTORIES_KEYDIR": os.path.join(self.tmp.name, "keys")})
        env.start()
        self.addCleanup(env.stop)
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, FARM)
        con = sqlite3.connect(self.farm)
        upgrade(con)
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('farm_name', ?)", (FARM,))
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('wx_area', ?)", (json.dumps(
            {"place": {"lat": 12.91, "lon": 75.84}, "normal": {"t_mean": [22] * 12, "rain_mm_per_day": [3] * 12}}),))
        # a threatened plant growing on the farm, named in the journal and in a task
        sp = J._species(con, "Malabar lily", True, "test")
        con.execute("UPDATE species SET sensitive=1, scientific_name='Lilium secretum' WHERE uid=?", (sp,))
        con.execute("UPDATE plantings SET species_uid=? WHERE fid=(SELECT min(fid) FROM plantings)", (sp,))
        con.commit()
        J.save_entry(con, "Walked %s at 12.9123, 75.8456 this morning. The Malabar lily is flowering by the "
                          "stream. Mulched the young jamun." % FARM)
        T.add(con, {"title": "Fence the Malabar Lily patch at %s" % FARM, "notes": "Near 12.91234 N 75.84567 E"})
        T.add(con, {"title": "Mulch the coffee"})
        con.close()

    def con(self):
        c = sqlite3.connect(self.farm)
        self.addCleanup(c.close)
        return c

    def assertPrivate(self, out):
        text = json.dumps(out, ensure_ascii=False)
        self.assertFalse(SECRET.search(text), "leaked: %s" % (SECRET.search(text) and SECRET.search(text).group(0)))
        self.assertNotIn('"map"', text)


class ConnectorTest(FarmCase):
    # ------------------------------------------------------------------ what Claude is shown
    def test_no_part_shows_the_farms_name_place_or_threatened_plants(self):
        con = self.con()
        for part in C.PARTS:
            out = C.read(con, part)
            self.assertPrivate(out)
        self.assertIn("plants", C.read(con, "layout")["layout"])
        self.assertTrue(C.read(con, "growing")["layers"])
        self.assertEqual(C.read(con, "weather")["climate"]["rain_mm_year"], 3 * 365)
        titles = [t["title"] for t in C.read(con, "tasks")["tasks"]]
        self.assertIn("Fence the [protected plant] patch at the farm", titles)
        self.assertIn("Mulch the coffee", titles)
        note = C.read(con, "journal")["notes"][0]["excerpt"]
        self.assertIn("Walked the farm at [place] this morning. The [protected plant] is flowering", note)

    def test_shorter_forms_of_the_farms_name_are_hidden_too(self):
        con = self.con()
        con.execute("UPDATE areas SET name='Secret Valley' WHERE fid=(SELECT min(fid) FROM areas)")
        con.execute("UPDATE farm_meta SET value='Secret Valley Farm (demo farm)' WHERE key='farm_name'")
        con.commit()
        self.assertEqual(C._name_forms("Secret Valley Farm (demo farm)"),
                         ["Secret Valley Farm (demo farm)", "Secret Valley Farm", "Secret Valley"])
        for part in C.PARTS:
            self.assertPrivate(C.read(con, part))

    def test_journal_gives_short_excerpts_of_recent_notes(self):
        con = self.con()
        J.save_entry(con, "word " * 200)
        J.save_entry(con, "An old note", at="2020-01-05T08:00:00")
        notes = C.read(con, "journal", days=30)["notes"]
        self.assertTrue(all(len(n["excerpt"]) <= C.EXCERPT + 1 for n in notes))
        self.assertNotIn("An old note", json.dumps(notes))

    # ------------------------------------------------------------------ proposing a plan
    def test_a_proposed_plan_is_drafts_only(self):
        con = self.con()
        before = counts(con)
        out = C.propose(con, json.loads(json.dumps(PLAN)), ["birds"], "more shade")
        self.assertPrivate(out)
        self.assertEqual(counts(con), before)            # no planned plants, spots or tasks
        self.assertEqual({l["status"] for l in out["lines"]}, {"draft"})
        plan = P.plans(con)["plans"][0]
        self.assertEqual(plan["by"], "claude-desktop")
        self.assertEqual(plan["summary"], "Fill the gaps with natives.")
        self.assertEqual(plan["avoid"][0]["plant"], "Lantana")
        self.assertEqual([i["status"] for i in plan["items"]], ["draft", "draft"])
        # the farmer's own button in the app is what adds the plants
        P.decide(con, plan["items"][0]["uid"], "accepted")
        self.assertEqual(counts(con)["planned"], before["planned"] + 2)

    def test_a_plan_needs_lines_and_is_named(self):
        con = self.con()
        with self.assertRaises(ValueError):
            C.propose(con, dict(PLAN, items=[]))
        with self.assertRaises(ValueError):
            C.propose(con, dict(PLAN, items=[{"count": 2}]))
        out = C.propose(con, json.loads(json.dumps(PLAN)))
        self.assertEqual(out["plan"], "Plan from Claude Desktop")
        out = C.propose(con, json.loads(json.dumps(PLAN)), name="Rains 2027")
        self.assertEqual(out["plan"], "Rains 2027")

    def test_ai_off_refuses_everything(self):
        con = self.con()
        A.set_on(con, False)
        for part in C.PARTS:
            with self.assertRaises(J.ReaderUnavailable):
                C.read(con, part)
        with self.assertRaises(J.ReaderUnavailable):
            C.propose(con, json.loads(json.dumps(PLAN)))
        self.assertEqual(P.plans(con)["plans"], [])

    # ------------------------------------------------------------------ where the farm runs
    def test_the_engine_note_is_private_and_goes_when_the_farm_stops(self):
        path = C.note_engine(8787, "1111-2222-3333")
        self.assertEqual(C.engine(), {"url": "http://127.0.0.1:8787", "code": "1111-2222-3333", "pid": os.getpid()})
        if os.name == "posix":
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        C.forget_engine()
        self.assertIsNone(C.engine())

    def test_desktop_config_starts_this_engine(self):
        cfg = C.desktop_config()["mcpServers"]["farm-stories"]
        self.assertEqual(cfg["args"][-2:], ["farmstories", "mcp"])
        self.assertTrue(os.path.isdir(os.path.join(cfg["env"]["PYTHONPATH"], "farmstories")))


@unittest.skipUnless(HAVE_MCP, "the mcp library is not installed")
class McpServerTest(FarmCase):
    """The tools themselves, through an MCP client, against the farm file and against the running engine."""

    def call(self, farm, tool, args=None):
        from mcp.client import Client
        from farmstories.mcp_server import build

        async def go():
            async with Client(build(farm)) as c:
                return await c.call_tool(tool, args or {})
        res = asyncio.run(go())
        text = "".join(getattr(b, "text", "") for b in res.content)
        return res, (json.loads(text) if not res.is_error else text)

    def test_tools_over_the_farm_file_read_only(self):
        from farmstories.mcp_server import FileFarm
        with open(self.farm, "rb") as f:
            before = hashlib.sha256(f.read()).hexdigest()
        farm = FileFarm(self.farm)
        for tool in ("farm_layout", "what_grows", "usual_weather", "open_tasks", "recent_journal"):
            res, out = self.call(farm, tool)
            self.assertFalse(res.is_error, out)
            self.assertPrivate(out)
        res, words = self.call(farm, "propose_plan", PLAN)
        self.assertTrue(res.is_error)
        self.assertIn("reading the farm file only", words)
        with open(self.farm, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), before)

    def test_tools_over_the_running_engine(self):
        from farmstories.mcp_server import EngineFarm
        srv = helpers.serve(self.farm, test=self)
        C.note_engine(srv.server_address[1], helpers.CODE)
        farm = EngineFarm()                               # finds the farm from the note, as Claude Desktop does
        res, out = self.call(farm, "farm_layout")
        self.assertFalse(res.is_error, out)
        self.assertPrivate(out)
        res, out = self.call(farm, "propose_plan", dict(PLAN, goals=["birds"], name="Shade"))
        self.assertFalse(res.is_error, out)
        self.assertPrivate(out)
        self.assertEqual(out["plan"], "Shade")
        con = self.con()
        self.assertEqual({i["status"] for i in P.plans(con)["plans"][0]["items"]}, {"draft"})
        A.set_on(con, False)
        res, words = self.call(farm, "open_tasks")
        self.assertTrue(res.is_error)
        self.assertIn("AI is turned off", words)
        C.forget_engine()
        res, words = self.call(farm, "what_grows")
        self.assertIn("isn't open on this computer", words)

    def test_a_wrong_pairing_code_says_so(self):
        from farmstories.mcp_server import EngineFarm
        srv = helpers.serve(self.farm, test=self)
        res, words = self.call(EngineFarm("http://127.0.0.1:%d" % srv.server_address[1], "0000-0000-0000"), "what_grows")
        self.assertTrue(res.is_error)
        self.assertIn("pairing code", words)


if __name__ == "__main__":
    unittest.main()
