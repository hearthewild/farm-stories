import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import certs, inspection, mail, schema, tasks

TODAY = dt.date(2026, 12, 9)


class InspectionTest(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(os.path.join(tempfile.mkdtemp(), "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        self.con.execute("INSERT INTO certifications (uid, standard, name, status, certified_on, created_at, updated_at, device_uid) "
                         "VALUES ('c1', 'PGS-India', 'PGS-India Organic', 'Certified', '2026-09-24', 'x', 'x', 'd')")
        self.con.commit()

    def note(self, at, kind, text):
        self.con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, notes, origin) "
                         "VALUES (?, 'x', 'x', 'd', ?, ?, 'farm', ?, 'manual')", (at + kind, at + "T09:00:00Z", kind, text))
        self.con.commit()

    def subject(self, r, key):
        return next(s for s in r["subjects"] if s["key"] == key)

    def test_the_form_as_data(self):
        r = inspection.year_status(self.con, 2026, TODAY)
        self.assertEqual([s["n"] for s in r["subjects"]], list(range(1, 11)))
        self.assertEqual((self.subject(r, "habitat")["level"], self.subject(r, "fertility")["level"]), ("minor", "major"))
        self.assertEqual(r["verdict"], "confirm")         # an empty farm: nothing either way yet

    def test_january_opens_on_the_year_just_finished(self):
        self.assertEqual(inspection.year_status(self.con, None, dt.date(2027, 1, 1))["year"], 2027)      # no records last year
        self.note("2026-03-02", "note", "Weeded the beds")
        self.assertEqual(inspection.year_status(self.con, None, dt.date(2027, 1, 1))["year"], 2026)
        self.assertEqual(inspection.year_status(self.con, None, dt.date(2027, 2, 1))["year"], 2027)
        self.assertEqual(inspection.year_status(self.con, 2027, dt.date(2027, 1, 1))["year"], 2027)      # a year asked for

    def test_a_fault_in_the_diary_makes_a_plan_and_an_alert(self):
        self.note("2026-03-02", "input_applied", "Put urea on the banana patch")
        self.note("2026-04-02", "compost_made", "Prepare manure")
        r = inspection.year_status(self.con, 2026, TODAY)
        f = self.subject(r, "fertility")
        self.assertEqual((f["state"], f["worst"]), ("fault", "major"))
        self.assertIn("urea", next(i for i in f["items"] if i["key"] == "chemical_fert")["evidence"])
        self.assertEqual(self.subject(r, "pests")["state"], "ok")           # urea is a fertiliser, not a pesticide
        self.assertEqual(r["verdict"], "major")
        new = inspection.watch(self.con, TODAY)
        self.assertEqual([(a["subject"], a["level"]) for a in new], [("fertility", "major")])
        self.assertEqual(inspection.watch(self.con, TODAY), [])            # once only
        plan = self.subject(inspection.year_status(self.con, 2026, TODAY), "fertility")["plan"]
        self.assertEqual(len(plan), 4)
        self.assertTrue(all(t["status"] == "open" for t in plan))
        keys = [a["key"] for a in mail.alerts(self.con, dt.datetime(2026, 12, 9, 7))]
        self.assertIn("insp:2026:fertility:2026-12-09", keys)
        # The farmer says it wasn't a fault (a neighbour's field): their mark wins.
        r = inspection.mark(self.con, {"year": 2026, "subject": "fertility", "fault": "chemical_fert", "found": False}, TODAY)
        self.assertEqual(self.subject(r, "fertility")["state"], "ok")

    def test_marks_other_faults_and_signing(self):
        r = inspection.mark(self.con, {"year": 2026, "subject": "storage", "fault": "together", "found": True}, TODAY)
        self.assertEqual(self.subject(r, "storage")["state"], "fault")
        self.assertTrue(self.subject(r, "storage")["plan"])                 # the plan is made straight away
        r = inspection.mark(self.con, {"year": 2026, "subject": "cleaning", "status": "ok"}, TODAY)
        self.assertEqual(self.subject(r, "cleaning")["state"], "ok")
        with self.assertRaises(ValueError):
            inspection.sign(self.con, {"year": 2026}, TODAY)
        r = inspection.sign(self.con, {"year": 2026, "inspector": "A. Inspector", "org": "Regional Council", "on": "2026-12-08"}, TODAY)
        self.assertEqual(r["signed"]["inspector"], "A. Inspector")
        it = next(i for c in certs.overview(self.con, "2026-12-09")["certs"] for i in c["items"] if i["key"] == "appraisal")
        self.assertEqual(it["status"], "done")

    def test_every_fault_cleared_is_fine(self):
        keys = [i["key"] for i in self.subject(inspection.year_status(self.con, 2026, TODAY), "storage")["items"]]
        for k in keys[:-1]:
            r = inspection.mark(self.con, {"year": 2026, "subject": "storage", "fault": k, "found": False}, TODAY)
        self.assertEqual(self.subject(r, "storage")["state"], "check")             # one still to say
        r = inspection.mark(self.con, {"year": 2026, "subject": "storage", "fault": keys[-1], "found": False}, TODAY)
        self.assertEqual(self.subject(r, "storage")["state"], "ok")

    def test_diary(self):
        self.note("2026-03-02", "mulched", "Mulched with leaves")
        self.note("2026-05-20", "harvest", "Pepper 4 kg")
        self.note("2025-05-20", "harvest", "Last year")
        d = inspection.diary(self.con, 2026, TODAY)
        self.assertEqual((d["entries"], [m["month"] for m in d["months"]]), (2, ["2026-03", "2026-05"]))
        self.assertEqual(len(d["harvests"]), 1)
        self.assertEqual(d["cert"]["name"], "PGS-India Organic")


if __name__ == "__main__":
    unittest.main()
