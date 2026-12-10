import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from farmstories import certs, guidelines, mail, schema


class GuidelinesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test", "d", "2026-12-09T00:00:00Z")
        self.pages = {"https://a.example/rules": b"<html><nav>menu</nav><p>Buffer zone of 8 m.</p><p>Page 3</p><p>No urea.</p></html>"}
        self.src = mock.patch.object(certs, "SOURCES", {"pgs": [("Rules", "https://a.example/rules")],
                                                         "bf": [("Down", "https://down.example/x")]})
        self.src.start()
        self.addCleanup(self.src.stop)

    def fetch(self, url, headers):
        if "down" in url:
            raise OSError("no route")
        return 200, self.pages[url], {"content-type": "text/html"}

    def test_baseline_then_a_change(self):
        r = guidelines.check(self.con, self.dir, self.fetch, dt.date(2026, 12, 9))
        self.assertEqual([f["result"] for f in r["found"]], ["baseline", "not reached"])
        self.assertEqual(guidelines.status(self.con)["changes"], [])
        self.assertFalse(guidelines.due(self.con, dt.date(2026, 12, 12)))
        self.assertTrue(guidelines.due(self.con, dt.date(2026, 12, 16)))
        # Only page furniture moves: no change.
        self.pages["https://a.example/rules"] = b"<p>Buffer zone   of 8 m.</p><p>Page 4</p><p>No urea.</p>"
        self.assertEqual(guidelines.check(self.con, self.dir, self.fetch, dt.date(2026, 12, 16))["found"][0]["result"], "same")
        self.pages["https://a.example/rules"] = b"<p>Buffer zone of 10 m.</p><p>No urea.</p>"
        guidelines.check(self.con, self.dir, self.fetch, dt.date(2026, 12, 23))
        c = guidelines.status(self.con)["changes"][0]
        self.assertEqual((c["added"], c["gone"], c["sample_added"]), (1, 1, ["Buffer zone of 10 m."]))
        keys = [a["key"] for a in mail.alerts(self.con, dt.datetime(2026, 12, 23, 7))]
        self.assertIn("guide:pgs:2026-12-23", keys)
        guidelines.mark_seen(self.con, c["i"])
        self.assertEqual(guidelines.status(self.con)["changes"][0]["state"], "seen")

    def test_the_inspection_form_watched_on_its_own(self):
        form = ["Format -9", "Peer Inspection / Field Inspection Appraisal Worksheet", "1 Habitat", "1. No diversity plantations",
                "60 | P a g e", "2. Diversity 1. Only monocropping", "8 Pest", "1. Suspected use of chemical pesticide",
                "List of Non Compiling members", "Format -10", "Format for Physical Inspection of LG by RC"]
        url = "https://a.example/guide.pdf"
        doc = {"text": ["Contents", "Format-9 Peer Inspection 60"] + form + ["Annex"]}
        with mock.patch.object(certs, "SOURCES", {"pgs": [("Guide", url)]}), \
                mock.patch.object(guidelines, "text_of", lambda data, u, ct="": list(doc["text"])):
            f = lambda u, h: (200, b"%PDF-", {})
            r = guidelines.check(self.con, self.dir, f, dt.date(2026, 12, 9))
            self.assertEqual(r["found"][0]["sections"], ["format9 baseline"])
            src = guidelines.status(self.con)["sources"][0]["sections"][0]
            self.assertEqual((src["key"], src["lines"]), ("format9", 8))           # the page footer is not counted
            doc["text"] = doc["text"][:-1] + ["Annex, revised"]                      # an edit elsewhere in the document
            guidelines.check(self.con, self.dir, f, dt.date(2026, 12, 16))
            c = guidelines.status(self.con)["changes"][0]
            self.assertIn("inspection form (Format-9) is unchanged", c["summary"])
            doc["text"] = [x.replace("chemical pesticide", "chemical pesticide or herbicide") for x in doc["text"]]
            guidelines.check(self.con, self.dir, f, dt.date(2026, 12, 23))
            c = next(c for c in guidelines.status(self.con)["changes"] if c.get("section") == "format9")
            self.assertEqual((c["subjects"], c["added"], c["gone"]), (["8. Pest management"], 1, 1))
            keys = [a["key"] for a in mail.alerts(self.con, dt.datetime(2026, 12, 23, 7))]
            self.assertIn("guide:pgs:2026-12-23:format9", keys)
            self.assertIn("guide:pgs:2026-12-23", keys)

    def test_pdf_text(self):
        self.assertEqual(guidelines.text_of(b"<p>a  b c</p><p>12</p>", "x.html"), ["a b c"])


if __name__ == "__main__":
    unittest.main()
