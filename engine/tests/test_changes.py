"""Undo for the whole app: every save is recorded and can be undone, redone, and is refused when a later change is in
the way; rows taken out come back; map shapes come back exactly; secrets and other programs' writes are never logged."""
import json
import time
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from farmstories import changes as ch
from farmstories.importers.qgis_gpkg import import_gpkg
from farmstories.sync import make_server
from tests.test_import import build_source

CODE = "1234-5678-9012"
SQUARE = {"type": "Polygon", "coordinates": [[[76.0, 12.0], [76.0005, 12.0], [76.0005, 12.0005], [76.0, 12.0005], [76.0, 12.0]]]}


class UndoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.srv = make_server(self.farm, CODE, "127.0.0.1", 0)
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.uid = self.q("SELECT uid FROM plantings WHERE label='Black Pepper' AND number=2")[0][0]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method)
        r.add_header("X-Farm-Code", CODE)
        r.add_header("Content-Type", "application/json")
        r.add_header("Origin", "tauri://localhost")
        try:
            with urllib.request.urlopen(r) as resp:
                self.last_headers = resp.headers
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as ex:
            self.last_headers = ex.headers
            return ex.code, json.loads(ex.read() or b"{}")

    def q(self, sql, *a):
        con = sqlite3.connect(self.farm)
        try:
            return con.execute(sql, a).fetchall()
        finally:
            con.close()

    def notes(self):
        return self.q("SELECT notes FROM plantings WHERE uid=?", self.uid)[0][0]

    def listed(self):
        st, r = self.req("GET", "/changes")
        self.assertEqual(st, 200)
        return r

    def test_a_save_is_recorded_undone_and_redone(self):
        before = self.notes()
        st, _ = self.req("PUT", "/plants/%s" % self.uid, {"notes": "climbing well"})
        self.assertEqual(st, 200)
        cid = int(self.last_headers["X-Change"])
        self.assertIn("Changed plant", urllib.parse.unquote(self.last_headers["X-Change-Label"]))
        top = self.listed()["changes"][0]
        self.assertEqual((top["id"], top["state"], top["can"]), (cid, "done", "undo"))
        self.assertIn("notes", top["label"])
        st, r = self.req("POST", "/changes/%d/undo" % cid)
        self.assertEqual(st, 200, r)
        self.assertEqual(self.notes(), before)
        # its "changed" moment, added by the same save, is taken back out too
        self.assertEqual(self.q("SELECT count(*) FROM events WHERE subject_uid=? AND kind='changed' AND deleted_at IS NULL",
                                self.uid)[0][0], 0)
        top = self.listed()["changes"][0]
        self.assertEqual((top["state"], top["can"]), ("undone", "redo"))
        st, r = self.req("POST", "/changes/%d/redo" % cid)
        self.assertEqual(st, 200, r)
        self.assertEqual(self.notes(), "climbing well")
        self.assertEqual(self.listed()["changes"][0]["state"], "redone")

    def test_a_later_change_must_be_undone_first(self):
        self.req("PUT", "/plants/%s" % self.uid, {"notes": "one"})
        first = int(self.last_headers["X-Change"])
        time.sleep(1.1)  # the later saves and the undo stamp a new second: undo must still work
        self.req("PUT", "/plants/%s" % self.uid, {"notes": "two"})
        st, r = self.req("POST", "/changes/%d/undo" % first)
        self.assertEqual(st, 409)
        self.assertIn("changed again", r["error"])
        self.assertEqual(self.notes(), "two")  # nothing changed by the refusal
        self.assertEqual(self.req("POST", "/changes/undo")[0], 200)   # the latest: "two" -> "one"
        self.assertEqual(self.notes(), "one")
        self.assertEqual(self.req("POST", "/changes/%d/undo" % first)[0], 200)
        self.assertNotIn(self.notes(), ("one", "two"))

    def test_latest_undo_and_redo_and_a_new_change_clears_redo(self):
        self.req("PUT", "/plants/%s" % self.uid, {"notes": "a"})
        self.assertEqual(self.req("POST", "/changes/undo")[0], 200)
        self.assertIsNotNone(self.listed()["redo"])
        self.assertEqual(self.req("POST", "/changes/redo")[0], 200)
        self.assertEqual(self.notes(), "a")
        self.assertEqual(self.req("POST", "/changes/undo")[0], 200)
        self.req("PUT", "/plants/%s" % self.uid, {"notes": "b"})
        self.assertIsNone(self.listed()["redo"])
        self.assertEqual(self.req("POST", "/changes/redo")[0], 409)

    def test_a_moment_added_or_taken_out_comes_and_goes(self):
        ev = {"uid": "undo%012d" % 1, "at": "2026-11-01T08:00:00Z", "kind": "note", "subject_uid": self.uid, "notes": "flowering"}
        self.assertEqual(self.req("POST", "/sync/events", {"device_uid": "desk", "events": [ev]})[0], 200)
        live = lambda: self.q("SELECT deleted_at IS NULL FROM events WHERE uid=?", ev["uid"])[0][0]
        self.assertEqual(live(), 1)
        self.assertEqual(self.req("POST", "/changes/undo")[0], 200)
        self.assertEqual(live(), 0)   # added, so undo marks it deleted
        self.assertEqual(self.req("POST", "/changes/redo")[0], 200)
        self.assertEqual(live(), 1)
        self.assertEqual(self.req("DELETE", "/plants/%s/moments/%s" % (self.uid, ev["uid"]))[0], 200)
        self.assertEqual(live(), 0)
        self.assertEqual(self.req("POST", "/changes/undo")[0], 200)
        self.assertEqual(live(), 1)   # taken out by mistake: back

    def test_a_map_shape_comes_back_exactly(self):
        st, r = self.req("POST", "/map/shapes", {"table": "areas", "layer": "bed", "name": "Undo bed", "geometry": SQUARE})
        self.assertEqual(st, 200, r)
        uid = self.q("SELECT uid FROM areas WHERE name='Undo bed'")[0][0]
        geom = self.q("SELECT geom FROM areas WHERE uid=?", uid)[0][0]
        bigger = json.loads(json.dumps(SQUARE))
        bigger["coordinates"][0][2] = [76.001, 12.001]
        st, r = self.req("POST", "/map/shapes", {"table": "areas", "uid": uid, "layer": "bed", "name": "Undo bed", "geometry": bigger})
        self.assertEqual(st, 200, r)
        self.assertNotEqual(self.q("SELECT geom FROM areas WHERE uid=?", uid)[0][0], geom)
        self.assertEqual(self.req("POST", "/changes/undo")[0], 200)
        self.assertEqual(self.q("SELECT geom FROM areas WHERE uid=?", uid)[0][0], geom)

    def test_secrets_and_other_programs_are_never_logged(self):
        n = lambda: self.q("SELECT count(*) FROM change_rows")[0][0]
        start = n()
        con = sqlite3.connect(self.farm)   # QGIS, a script, the farm's own imports: not recorded
        con.execute("UPDATE plantings SET notes='from qgis' WHERE uid=?", (self.uid,))
        con.commit()
        self.assertEqual(n(), start)
        w = ch.watch(con)
        ch.start("desk", "test")
        try:
            ch.arm(con, ch.trigger_sql(w))
            con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('mail_password', 'hunter2')")
            con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('farm_numbers', '{\"workers\": 2}')")
            con.commit()
        finally:
            ch.stop()
            con.close()
        logged = self.q("SELECT k FROM change_rows WHERE tbl='farm_meta'")
        self.assertEqual([k for (k,) in logged], ["farm_numbers"])
        self.assertFalse(any("hunter2" in (b or "") + (a or "") for b, a in self.q("SELECT before, after FROM change_rows")))

    def test_labels_read_well(self):
        row = lambda **kw: json.dumps(dict({"uid": "u1", "deleted_at": None}, **kw))
        self.assertEqual(ch.describe([("plantings", "u1", "u", row(label="Mango 3", notes="a"), row(label="Mango 3", notes="b"))]),
                         "Changed plant “Mango 3”: notes")
        self.assertEqual(ch.describe([("tasks", "u1", "u", row(title="Mulch"), json.dumps({"uid": "u1", "title": "Mulch", "deleted_at": "x"})),
                                      ("events", "e1", "i", None, row(kind="note"))]),
                         "Removed task “Mulch” and 1 more change")
        # a photo's file arriving for a moment is the photo being added, not a change to a checksum
        self.assertEqual(ch.describe([("media", "m1", "u", row(kind="photo", sha256=None), row(kind="photo", sha256="ab12"))]), "Added a photo")


if __name__ == "__main__":
    unittest.main()
