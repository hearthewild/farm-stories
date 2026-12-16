"""The Survival report: plants that died or were taken out still count, by year, by year planted, by kind."""
import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.request
import uuid

from farmstories import plants, survival
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.plants import GONE_REASON
from tests.helpers import serve
from tests.test_import import build_source

CODE = "1234-5678-9012"
TODAY = dt.date(2026, 12, 10)


class SurvivalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.con = sqlite3.connect(self.farm)
        self.oak = self.con.execute("SELECT uid FROM plantings WHERE label='Silver Oak'").fetchone()[0]
        # Planted in 2020: a row of 10 still growing; one that died within the year; one that died after nearly three
        # years and was then taken out; one not found on the ground. Planted 2024: one taken out living, to move it.
        self.add("2020-07-01", "alive", count=10)
        self.add("2020-07-01", "dead", ended="2021-05-03", reason="Termites")
        self.add("2020-07-01", "removed", ended="2023-06-01", died="2023-04-10")
        self.add("2020-07-01", "removed", ended="2025-01-01", reason=GONE_REASON)
        self.add("2024-06-01", "removed", ended="2026-03-01", reason="Moved to the nursery")
        self.add("2025-01-01", "planned")                    # not planted yet: left out
        self.add("2020-07-01", "alive", deleted=True)        # deleted as a mistake: left out
        self.con.commit()

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def add(self, planted, status, count=1, ended=None, reason=None, died=None, deleted=False):
        uid = uuid.uuid4().hex
        cols = [r[1] for r in self.con.execute("PRAGMA table_info(plantings)") if r[1] not in ("fid", "uid", "number")]
        self.con.execute("INSERT INTO plantings (uid, %s) SELECT ?, %s FROM plantings WHERE uid=?"
                         % (", ".join(cols), ", ".join(cols)), (uid, self.oak))
        self.con.execute("UPDATE plantings SET planted_on=?, status=?, count=?, ended_on=?, end_reason=?, deleted_at=? "
                         "WHERE uid=?", (planted, status, count, ended, reason, "2026-01-01" if deleted else None, uid))
        if died:
            self.con.execute("INSERT INTO events (uid, created_at, updated_at, at, kind, subject_type, subject_uid, origin) "
                             "VALUES (?, ?, ?, ?, 'died', 'planting', ?, 'manual')", (uuid.uuid4().hex, died, died, died, uid))

    def test_lost_plants_still_count(self):
        r = survival.report(self.con, today=TODAY)
        t = r["totals"]
        # the fixture's three plants (the threatened one is never on a report) and the 14 above
        self.assertEqual((t["planted"], t["growing"], t["died"], t["taken_out"], t["not_found"]), (17, 13, 2, 2, 1))
        self.assertEqual(t["survival"], round(100 * 13 / 17, 1))
        years = {y["year"]: y for y in r["years"]}
        self.assertEqual(years[2018]["growing"], 1)
        self.assertEqual(years[2020]["growing"], 14)
        self.assertEqual((years[2021]["died"], years[2021]["growing"]), (1, 13))
        self.assertEqual((years[2023]["died"], years[2023]["growing"]), (1, 12))   # died on its "died" day, not when taken out
        self.assertEqual((years[2024]["planted"], years[2024]["growing"]), (3, 15))
        self.assertEqual((years[2025]["taken_out"], years[2026]["taken_out"], years[2026]["growing"]), (1, 1, 13))

    def test_by_year_planted(self):
        c = {x["year"]: x for x in survival.report(self.con, today=TODAY)["cohorts"]}[2020]
        self.assertEqual((c["planted"], c["growing"]), (13, 10))
        self.assertEqual((c["after_1"], c["after_2"], c["after_3"], c["after_5"]),
                         (round(1200 / 13, 1), round(1200 / 13, 1), round(1100 / 13, 1), round(1000 / 13, 1)))
        c24 = {x["year"]: x for x in survival.report(self.con, today=TODAY)["cohorts"]}[2024]
        self.assertIsNone(c24["after_3"])  # three years haven't passed yet

    def test_reasons_months_and_filters(self):
        r = survival.report(self.con, today=TODAY)
        self.assertEqual({(x["how"], x["reason"]): x["count"] for x in r["reasons"]},
                         {("died", "Termites"): 1, ("died", survival.NO_REASON): 1,
                          ("not found", "Not found on the ground"): 1, ("taken out", "Moved to the nursery"): 1})
        self.assertEqual((r["died_by_month"][3], r["died_by_month"][4], sum(r["died_by_month"])), (1, 1, 2))
        oak = {k["name"]: k for k in r["by_kind"]}["Silver Oak"]
        self.assertEqual((oak["planted"], oak["growing"], oak["first_year"]), (15, 11, round(1400 / 15, 1)))
        self.assertNotIn("Rare", r["kinds"])
        only = survival.report(self.con, kind="Black Pepper", today=TODAY)["totals"]
        self.assertEqual((only["planted"], only["growing"]), (2, 2))

    def test_route(self):
        srv = serve(self.farm)   # no background jobs: a test never reaches the internet
        try:
            req = urllib.request.Request("http://127.0.0.1:%d/plants/survival?kind=Silver%%20Oak" % srv.server_address[1])
            req.add_header("X-Farm-Code", CODE)
            with urllib.request.urlopen(req) as resp:
                body = json.loads(resp.read())
            self.assertEqual((body["kind"], body["totals"]["planted"]), ("Silver Oak", 15))
        finally:
            srv.shutdown()
            srv.server_close()


    def died_moment(self, uid, at, made, kind="died", attrs="{}"):
        self.con.execute("INSERT INTO events (uid, created_at, updated_at, at, kind, subject_type, subject_uid, origin, attrs) "
                         "VALUES (?, ?, ?, ?, ?, 'planting', ?, 'manual', ?)", (uuid.uuid4().hex, made, made, at, kind, uid, attrs))

    def lost(self, uid):
        r = next(r for r in survival.records(self.con, today=TODAY) if r["uid"] == uid)
        return r["how"], str(r["lost_on"])

    def test_a_death_put_right_counts_on_its_new_day(self):
        self.con.execute("UPDATE plantings SET status='dead', planted_on='2018-01-01', ended_on='2022-05-01' WHERE uid=?", (self.oak,))
        self.died_moment(self.oak, "2022-05-01", "2022-05-01T08:00:00Z")
        self.con.commit()
        plants.edit(self.con, self.oak, {"ended_on": "2021-03-04"}, "test")
        self.con.row_factory = None
        self.assertEqual(self.lost(self.oak), ("died", "2021-03-04"))
        at = self.con.execute("SELECT at FROM events WHERE subject_uid=? AND kind='died' AND deleted_at IS NULL", (self.oak,)).fetchall()
        self.assertEqual(at, [("2021-03-04",)])
        changed = [json.loads(a)["changes"] for (a,) in self.con.execute("SELECT attrs FROM events WHERE subject_uid=? AND kind='changed'", (self.oak,))]
        self.assertIn({"ended_on": ["2022-05-01", "2021-03-04"]}, changed)      # its story keeps the day it had

    def test_marked_died_by_mistake_then_taken_out_is_not_a_death(self):
        self.con.execute("UPDATE plantings SET status='removed', planted_on='2018-01-01', ended_on='2024-02-02', end_reason='Moved' WHERE uid=?", (self.oak,))
        self.died_moment(self.oak, "2022-05-01", "2022-05-01T08:00:00Z")
        self.died_moment(self.oak, "2022-05-02", "2022-05-02T08:00:00Z", "changed", '{"changes": {"status": ["dead", "alive"]}}')
        self.assertEqual(self.lost(self.oak), ("taken out", "2024-02-02"))

if __name__ == "__main__":
    unittest.main()
