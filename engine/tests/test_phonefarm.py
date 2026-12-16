"""The phone's farm (Simple mode): the empty-farm SQL the phone ships is current, a farm made from it is a farm the
engine opens, and the shared cases give the answers the phone must also give (mobile/tests/farm.test.ts)."""
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.request
from unittest import mock

from farmstories import phonefarm, schema, sync
from tests.helpers import CODE, serve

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

    def test_plants_both_ways(self):
        """Lite's plants travel both ways with their point; the computer's valves and weather days stay on it."""
        from farmstories import gpkg
        phone = closing(self, phone_farm(self.path))
        pc = closing(self, phone_farm(os.path.join(self.d, "pc.gpkg")))
        t0 = "2026-12-14T10:00:00Z"
        row = lambda **k: dict(dict(created_at=t0, updated_at=t0, device_uid="phone-test", attrs="{}"), **k)
        def put(con, table, **k):
            k = row(**k)
            con.execute('INSERT INTO "%s" (%s) VALUES (%s)' % (table, ",".join(k), ",".join("?" * len(k))), list(k.values()))
        pt = gpkg.make_blob(gpkg.geojson_to_wkb({"type": "Point", "coordinates": [77.59, 12.97]}))
        put(phone, "species", uid="sp-teak", common_name="Teak", growth_form="Tree")
        put(phone, "areas", uid="ar-lower", layer="plot", name="Lower")
        put(phone, "spots", uid="sp-1", layer="plant_spot", area_uid="ar-lower", geom=pt)
        put(phone, "plantings", uid="pl-1", spot_uid="sp-1", area_uid="ar-lower", species_uid="sp-teak", count=1, planted_on="2026-12-14", status="alive")
        put(phone, "plantings", uid="pl-2", area_uid="ar-lower", species_uid="sp-teak", count=200, planted_on="2026-12-01", status="alive")
        put(phone, "events", uid="ev-1", at=t0, kind="note", subject_type="planting", subject_uid="pl-1", notes="new leaves")
        phone.commit()
        put(pc, "spots", uid="valve-1", layer="valve", geom=pt)
        put(pc, "events", uid="wx-2026-12-14", at=t0, kind="weather", subject_type="farm", notes="rain")
        pc.commit()
        sent = phonefarm.changed_since(phone, "")
        self.assertEqual(sent["tables"]["spots"]["rows"][0][sent["tables"]["spots"]["cols"].index("geom")]["type"], "Point")
        json.dumps(sent)                                   # it goes as JSON: no bytes in it
        phonefarm.take(pc, sent)
        self.assertEqual(pc.execute("SELECT SUM(count) FROM plantings WHERE status='alive'").fetchone()[0], 201)
        g = gpkg.blob_to_geojson(pc.execute("SELECT geom FROM spots WHERE uid='sp-1'").fetchone()[0])
        self.assertEqual([round(x, 2) for x in g["coordinates"][:2]], [77.59, 12.97])
        back = phonefarm.changed_since(pc, "")
        self.assertIn("valve-1", json.dumps(back))           # sent for Lite's map, to look at
        self.assertNotIn("wx-2026-12-14", json.dumps(back))
        bad = {"tables": {"spots": {"cols": ["uid", "layer", "updated_at", "created_at"], "rows": [["v-2", "valve", t0, t0]]}}}
        self.assertEqual(phonefarm.take(phone, bad)["added"], 1)   # Lite's map draws points too: a valve comes
        line = {"tables": {"lines": {"cols": ["uid", "layer", "attrs", "geom", "updated_at", "created_at"],
                                     "rows": [["fence-1", "fence", "{}", {"type": "LineString", "coordinates": [[77.59, 12.97], [77.6, 12.97]]}, t0, t0]]}}}
        self.assertEqual(phonefarm.take(pc, line)["added"], 1)     # and a fence walked on a Lite phone

    # -------------------------------------------------- clocks, backups and big farms (mobile/tests/clocks.test.ts has the phone's side)
    def pc(self):
        return closing(self, phone_farm(os.path.join(self.d, "pc.gpkg")))

    @staticmethod
    def at(hm):
        """The computer's clock says this (made-up day)."""
        return mock.patch.object(phonefarm, "_now", lambda: "2026-03-10T%s:00Z" % hm)

    @staticmethod
    def worker(name, stamp, uid="worker-0001-aaaa", **more):
        return dict({"tables": {"workers": {"cols": ["uid", "created_at", "updated_at", "deleted_at", "name"],
                                            "rows": [[uid, stamp, stamp, more.pop("deleted", None), name]]}}}, **more)

    def said(self, con, uid="worker-0001-aaaa"):
        return con.execute("SELECT name, updated_at, deleted_at FROM workers WHERE uid=?", (uid,)).fetchone()

    def test_a_phone_a_day_ahead_hides_nothing(self):
        """A phone up to 0.9.10 whose clock is a day ahead: its rows come in at the farm's time, so what the computer
        changes after them is sent on and stays."""
        pc, t = self.pc(), "2026-03-11T10:00:00Z"
        with self.at("10:00"):
            self.assertEqual(phonefarm.take(pc, self.worker("Person one", t))["added"], 1)
            self.assertEqual(self.said(pc)[1], "2026-03-10T10:00:00Z")
            got = phonefarm.changed_since(pc, "")
        self.assertEqual(got["stamp"], "2026-03-10T10:00:00Z")                # what the phone asks from next
        with self.at("10:05"):
            pc.execute("UPDATE workers SET name='Put right', updated_at='2026-03-10T10:05:00Z'")
            # the phone sends its last row again at each sync (its stamp is the newest it knows)
            self.assertEqual(phonefarm.take(pc, self.worker("Person one", t))["kept"], 1)
            self.assertEqual(self.said(pc)[0], "Put right")
            self.assertEqual(phonefarm.changed_since(pc, t)["tables"]["workers"]["rows"][0][0], "Put right")
        with self.at("10:10"):                                                # removed on that phone: a new stamp, so it counts
            gone = "2026-03-11T10:10:00Z"
            self.assertEqual(phonefarm.take(pc, self.worker("Person one", gone, deleted=gone))["changed"], 1)
            self.assertTrue(self.said(pc)[2])
            self.assertEqual(self.said(pc)[1], "2026-03-10T10:10:00Z")
            self.assertEqual(phonefarm.take(pc, self.worker("Person one", gone, deleted=gone))["kept"], 1)   # and once only

    def test_a_change_from_a_fast_clock_is_never_older_than_what_it_changed(self):
        pc = self.pc()
        with self.at("10:00"):
            phonefarm.take(pc, self.worker("one", "2026-03-10T10:00:00Z"))
            phonefarm.take(pc, self.worker("two", "2026-03-11T00:00:00Z"))    # within the same second here
        self.assertEqual(self.said(pc)[:2], ("two", "2026-03-10T10:00:01Z"))

    def test_rows_already_stamped_ahead_do_not_hide_later_changes(self):
        """A farm that took a fast phone's rows before this version keeps their stamps."""
        pc = self.pc()
        pc.execute("INSERT INTO workers (uid, created_at, updated_at, name) VALUES ('worker-0001-aaaa', '2026-03-11T10:00:00Z', '2026-03-11T10:00:00Z', 'x')")
        with self.at("10:00"):
            self.assertEqual(phonefarm.changed_since(pc, "")["stamp"], "2026-03-10T10:00:00Z")
            self.assertIn("workers", phonefarm.changed_since(pc, "2026-03-12T00:00:00Z")["tables"])   # an impossible question: everything
            self.assertEqual(phonefarm.changed_since(pc, "9999-01-01T00:00:00Z")["tables"], {})       # only asking if it shares

    def test_rows_sent_again_only_fill_gaps(self):
        pc = self.pc()
        with self.at("10:00"):
            phonefarm.take(pc, self.worker("Put right", "2026-03-10T09:00:00Z"))
            self.assertEqual(phonefarm.take(pc, self.worker("old", "2026-03-11T09:00:00Z", again=True))["kept"], 1)
            self.assertEqual(phonefarm.take(pc, self.worker("lost", "2026-03-11T09:00:00Z", uid="worker-0002-bbbb", again=True))["added"], 1)
        self.assertEqual(self.said(pc)[0], "Put right")

    def test_the_restored_id_is_said_only_after_a_restore(self):
        pc = self.pc()
        self.assertEqual(phonefarm.changed_since(pc)["restored"], "")
        pc.execute("INSERT INTO farm_meta VALUES ('restored', '{\"id\": \"abc\"}')")
        self.assertEqual(phonefarm.changed_since(pc)["restored"], "abc")

    def test_a_whole_big_farm_in_one_piece_is_taken(self):
        """Phones up to 0.9.10 send a big farm back whole: more than any other request may hold."""
        closing(self, phone_farm(self.path))
        srv = serve(self.path, test=self)
        rows = [["worker-%05d" % i, "2026-03-10T09:00:00Z", "2026-03-10T09:00:00Z", None, "x" * 1000] for i in range(6000)]
        body = json.dumps({"since": "", "stamp": "", "tables": {"workers": {"cols": ["uid", "created_at", "updated_at", "deleted_at", "name"], "rows": rows}}}).encode()
        self.assertGreater(len(body), sync.MAX_JSON)

        def post(path):
            r = urllib.request.Request("http://127.0.0.1:%d%s" % (srv.server_address[1], path), data=body,
                                       headers={"X-Farm-Code": CODE, "X-Device": "phone-1234-abcd", "X-Device-Kind": "phone", "Content-Type": "application/json"})
            with urllib.request.urlopen(r, timeout=60) as a:
                return json.loads(a.read())
        self.assertEqual(post("/phone/farm")["added"], 6000)
        with self.assertRaises(OSError):
            post("/tasks")                                                    # the others keep their limit


if __name__ == "__main__":
    unittest.main()
