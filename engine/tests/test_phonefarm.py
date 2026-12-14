"""The phone's farm (Simple mode): the empty-farm SQL the phone ships is current, a farm made from it is a farm the
engine opens, and the shared cases give the answers the phone must also give (mobile/tests/farm.test.ts)."""
import json
import os
import sqlite3
import tempfile
import unittest

from farmstories import phonefarm, schema

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIX = os.path.join(ROOT, "mobile", "tests", "fixtures")


def phone_farm(path):
    """A farm file made the way the phone makes one: the SQL, then its own name, day and time zone."""
    con = sqlite3.connect(path)
    con.executescript(phonefarm.schema_sql())
    con.executemany("INSERT INTO farm_meta VALUES (?, ?)", [("farm_name", "Test"), ("created_at", "2026-12-14T00:00:00Z"),
                                                            ("created_by_device", "phone-test"), ("timezone", "Asia/Kolkata")])
    con.commit()
    return con


def closing(t, con):
    t.addCleanup(con.close)
    return con


class PhoneFarm(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, "farm.gpkg")

    def test_the_phone_ships_the_current_schema(self):
        with open(os.path.join(ROOT, "mobile", "src", "farm", "schema.gen.ts"), encoding="utf-8") as f:
            self.assertEqual(f.read(), phonefarm.schema_ts(), "run: python -m farmstories phone-schema")

    def test_a_phone_farm_is_a_farm(self):
        con = closing(self, phone_farm(self.path))
        self.assertEqual(con.execute("PRAGMA application_id").fetchone()[0], 0x47504B47)   # "GPKG"
        schema.upgrade(con)                      # what a computer does when it opens it: nothing to do
        self.assertEqual(con.execute("SELECT value FROM farm_meta WHERE key='schema_version'").fetchone()[0],
                         str(schema.SCHEMA_VERSION))
        self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_shared_cases(self):
        with open(os.path.join(FIX, "simple-cases.json"), encoding="utf-8") as f:
            cases = json.load(f)
        con = closing(self, phone_farm(self.path))
        phonefarm.apply(con, cases["ops"])
        got = {k: phonefarm.simple_totals(con, *v) for k, v in cases["periods"].items()}
        out = os.path.join(FIX, "simple-expected.json")
        if os.environ.get("FARMSTORIES_REGEN") == "1" or not os.path.exists(out):
            with open(out, "w", encoding="utf-8") as f:
                json.dump(got, f, indent=1, ensure_ascii=False)
                f.write("\n")
        with open(out, encoding="utf-8") as f:
            self.assertEqual(got, json.load(f))
        # the checks a person would make by hand
        nov = got["november"]["work"]
        self.assertEqual(nov["pay"], 600 + 300 + 250 + 600 + 1400 + 450 + 550)   # Ravi's 8 Nov is at the old wage
        self.assertEqual(nov["unpaid"], 1400 + 450)
        self.assertEqual(got["all"]["harvest"]["kg"], 120.5 + 31.5 + 80 + 12.25)


    def test_both_ways(self):
        """A phone's records reach a computer's farm and back; the newer change wins; a removal travels."""
        import time
        with open(os.path.join(FIX, "simple-cases.json"), encoding="utf-8") as f:
            cases = json.load(f)
        phone = closing(self, phone_farm(self.path))
        pc = closing(self, phone_farm(os.path.join(self.d, "pc.gpkg")))
        phonefarm.apply(phone, cases["ops"])
        sent = phonefarm.changed_since(phone, "")
        self.assertEqual(phonefarm.take(pc, sent)["added"], sum(len(t["rows"]) for t in sent["tables"].values()))
        self.assertEqual(phonefarm.simple_totals(pc), phonefarm.simple_totals(phone))
        self.assertEqual(phonefarm.take(pc, sent), {"added": 0, "changed": 0, "kept": sum(len(t["rows"]) for t in sent["tables"].values())})
        time.sleep(1.1)                                   # stamps are whole seconds
        from farmstories import book
        book.update(pc, "work_days", "wd-05", {"paid": 1})   # Ravi paid, on the computer
        book.remove(pc, "harvest_lots", "h-04")
        back = phonefarm.changed_since(pc, sent["stamp"])
        phonefarm.take(phone, back)
        self.assertEqual(phonefarm.simple_totals(phone), phonefarm.simple_totals(pc))
        self.assertEqual(phonefarm.simple_totals(phone)["work"]["unpaid"], 450 + 500)
        self.assertEqual(phonefarm.simple_totals(phone)["harvest"]["lots"], 3)


if __name__ == "__main__":
    unittest.main()
