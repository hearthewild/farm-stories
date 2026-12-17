"""Phone -> computer sync: merge logs and media into the farm file over HTTP."""
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error
import urllib.request

from farmstories.importers.qgis_gpkg import import_gpkg
from tests.helpers import serve
from tests.test_import import build_source

CODE = "1234-5678-9012"


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = os.path.join(self.tmp.name, "src", "farm.gpkg")
        os.makedirs(os.path.dirname(src))
        build_source(src, os.path.dirname(src))
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        import_gpkg(src, self.farm, "Test farm")
        self.srv = serve(self.farm)   # no background jobs: a test never reaches the internet
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def req(self, method, path, body=None, code=CODE, ctype="application/json"):
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        r = urllib.request.Request(self.base + path, data=data, method=method)
        if code:
            r.add_header("X-Farm-Code", code)
        if data is not None:
            r.add_header("Content-Type", ctype)
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def q(self, sql, *a):
        con = sqlite3.connect(self.farm)
        try:
            return con.execute(sql, a).fetchall()
        finally:
            con.close()

    def test_an_unexpected_fault_is_answered_not_dropped(self):
        from unittest import mock
        from farmstories import book
        with mock.patch("traceback.print_exc"), mock.patch.object(book, "add", side_effect=AttributeError("oops")):
            st, out = self.req("POST", "/book/workers", {"name": "Asha"})
            self.assertEqual(st, 422)            # refused: what waits behind it on a phone or a computer goes on
            self.assertIn("oops", out["error"])
        with mock.patch("traceback.print_exc"), mock.patch.object(book, "add", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(self.req("POST", "/book/workers", {"name": "Asha"})[0], 503)   # tried again
        self.assertEqual(self.req("POST", "/book/workers", {"name": "Asha"})[0], 200)

    def test_a_number_that_is_no_number_is_never_kept_or_sent(self):
        for bad in (b'{"name": "Asha", "day_wage": 1e400}', b'{"name": "Asha", "day_wage": NaN}'):
            self.assertEqual(self.req("POST", "/book/workers", bad)[0], 200)   # taken as not said
        for bad in ("nan", "1e400", "-inf"):
            self.assertEqual(self.req("POST", "/book/workers", {"name": "Asha", "day_wage": bad})[0], 400)
            self.assertEqual(self.req("POST", "/expenses", {"day": "2026-12-01", "amount": bad, "what": "x"})[0], 400)
        con = sqlite3.connect(self.farm)
        con.execute("UPDATE workers SET day_wage=9e999")   # one kept by an older version
        con.commit(); con.close()
        from farmstories import plainjson
        with urllib.request.urlopen(urllib.request.Request(self.base + "/work/labour", headers={"X-Farm-Code": CODE})) as r:
            out = json.loads(r.read(), parse_constant=lambda s: self.fail("sent " + s))
        self.assertEqual({w["day_wage"] for w in out["workers"]}, {None})
        self.assertEqual(plainjson.dumps({"a": [float("nan"), 1.5]}), '{"a": [null, 1.5]}')

    def test_roof_with_an_imported_uid_can_be_changed(self):
        from farmstories.gpkg import geojson_to_wkb, make_blob
        g = {"type": "Polygon", "coordinates": [[[77.0, 12.0], [77.0001, 12.0], [77.0001, 12.0001], [77.0, 12.0001], [77.0, 12.0]]]}
        con = sqlite3.connect(self.farm)
        con.execute("INSERT INTO areas (layer, name, attrs, geom, uid, created_at, updated_at, device_uid) "
                    "VALUES ('building', 'Shed', '{}', ?, 'farmos-asset-7', '2026-01-01', '2026-01-01', 'desktop')",
                    (make_blob(geojson_to_wkb(g)),))
        con.commit()
        con.close()
        code, w = self.req("PUT", "/water/works/farmos-asset-7", {"roof_surface": "metal", "harvest": True})
        self.assertEqual(code, 200, w)
        self.assertEqual(w["parts"][0]["surface"], "metal")
        self.assertTrue(w["harvest"])
        code, w = self.req("PUT", "/water/works/farmos-asset-7", {"roof_parts": [{"name": "Sheet", "m2": 12, "surface": "metal"}]})
        self.assertEqual(w["roof_m2"], 12)
        self.assertEqual(self.req("PUT", "/water/works/farmos-asset-7", {"roof_surface": "gold"})[0], 400)

    def test_map_editing_routes(self):
        sq = lambda lon, lat, w, h: {"type": "Polygon", "coordinates": [[[lon, lat], [lon + w, lat], [lon + w, lat + h], [lon, lat + h], [lon, lat]]]}  # noqa: E731
        code, a = self.req("POST", "/map/shapes", {"uid": "farmos-asset-9", "layer": "plot", "name": "Top", "geometry": sq(77.0, 12.0, 0.002, 0.001)})
        self.assertEqual(code, 200, a)
        code, r = self.req("POST", "/map/split", {"uid": "farmos-asset-9", "line": {"type": "LineString", "coordinates": [[77.0012, 11.999], [77.0012, 12.002]]}})
        self.assertEqual(code, 200, r)
        self.assertEqual(self.req("POST", "/map/split", {"uid": "farmos-asset-9", "line": {"type": "LineString", "coordinates": [[78, 1], [78, 2]]}})[0], 400)
        code, info = self.req("GET", "/map/shape/areas/farmos-asset-9")
        self.assertEqual(code, 200, info)
        self.assertEqual(info["history"][0]["why"], "split")
        code, back = self.req("POST", "/map/shapes/areas/farmos-asset-9/revert", {"version": info["history"][0]["uid"]})
        self.assertEqual(code, 200, back)
        code, m = self.req("POST", "/map/merge", {"uids": ["farmos-asset-9", r["new"]], "geometry": sq(77.0, 12.0, 0.002, 0.001)})
        self.assertEqual(code, 200, m)
        code, t = self.req("GET", "/map/areas")
        uids = [x["uid"] for x in t["areas"]]
        self.assertIn("farmos-asset-9", uids)
        self.assertNotIn(r["new"], uids)
        self.assertEqual(self.req("GET", "/map/timeline")[0], 200)
        code, f = self.req("PUT", "/map/fields/plot", {"fields": [{"label": "Soil"}]})
        self.assertEqual((code, f["fields"][0]["key"]), (200, "soil"))
        self.assertEqual(self.req("GET", "/map/fields/plot")[1]["fields"][0]["label"], "Soil")
        self.assertEqual(self.req("DELETE", "/map/shapes/areas/farmos-asset-9")[0], 200)
        self.assertEqual(self.req("GET", "/map/shape/areas/nothing-here")[0], 404)

    def payload(self):
        return {"device_uid": "phone-test", "events": [
            {"uid": "ev000000000001", "at": "2026-12-08T06:30:00Z", "kind": "mulched",
             "subject_label": "black pepper 2", "notes": "Mulched with banana leaves",
             "lat": 12.005, "lon": 76.0052, "accuracy_m": 4.2,
             "media": [{"uid": "md000000000001", "ext": "jpg"}]},
            {"uid": "ev000000000002", "at": "2026-12-08T07:00:00Z", "kind": "died",
             "subject_label": "Black Pepper 1", "notes": "Wilt after heavy rain", "media": []},
        ]}

    def test_hello_needs_no_code_but_plants_do(self):
        self.assertEqual(self.req("GET", "/sync/hello", code=None)[1]["farm"], "Test farm")
        self.assertEqual(self.req("GET", "/sync/plants", code=None)[0], 401)
        self.assertEqual(self.req("GET", "/sync/plants", code="0000-0000-0000")[0], 401)
        st, body = self.req("GET", "/sync/plants")
        labels = [p["label"] for p in body["plants"]]
        self.assertIn("Black Pepper #2", labels)  # the phone gets each plant's number with its name
        self.assertNotIn("Rare 1", labels)  # threatened species never leave the computer

    def test_the_code_typed_without_its_dashes(self):
        for c in (CODE.replace("-", ""), CODE.replace("-", " ")):
            self.assertEqual(self.req("GET", "/sync/plants", code=c)[0], 200)
        self.assertEqual(self.req("GET", "/sync/plants", code=CODE[:-1])[0], 401)

    def test_hello_tells_which_farm_and_which_backup(self):
        """A phone knows its farm by this and not by the name, and sends again what a restored backup is too old for."""
        from farmstories.backup import mark_restored
        a = self.req("GET", "/sync/hello", code=None)[1]
        self.assertRegex(a["farm_id"], "^[0-9a-f]{16}$")
        self.assertNotIn("restored", a)
        mark_restored(self.farm, "2026-12-10T09:30+05:30")
        b = self.req("GET", "/sync/hello", code=None)[1]
        self.assertEqual((b["farm_id"], b["restored"]["made"]), (a["farm_id"], "2026-12-10T04:00:00Z"))
        mark_restored(self.farm, "a-snapshot.gpkg.gz")
        c = self.req("GET", "/sync/hello", code=None)[1]["restored"]
        self.assertIsNone(c["made"])
        self.assertNotEqual(c["id"], b["restored"]["id"])

    def test_merge_events_media_and_death(self):
        st, body = self.req("POST", "/sync/events", self.payload())
        self.assertEqual(st, 200)
        self.assertEqual(body["need_media"], ["md000000000001.jpg"])
        ev = self.q("SELECT e.kind, e.subject_type, p.label || ' ' || p.number, e.geom IS NOT NULL, e.origin FROM events e "
                    "JOIN plantings p ON p.uid = e.subject_uid WHERE e.uid='ev000000000001'")
        self.assertEqual(ev, [("mulched", "planting", "Black Pepper 2", 1, "manual")])
        self.assertEqual(self.q("SELECT status, ended_on, end_reason FROM plantings WHERE label='Black Pepper' AND number=1"),
                         [("dead", "2026-12-08", "Wilt after heavy rain")])
        st, body = self.req("PUT", "/sync/media/md000000000001.jpg", b"jpegbytes", ctype="image/jpeg")
        self.assertEqual(st, 200)
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "farm.media", "md000000000001.jpg")))
        # Repeat sync: nothing duplicated, nothing more needed.
        st, body = self.req("POST", "/sync/events", self.payload())
        self.assertEqual(body["need_media"], [])
        self.assertEqual(self.q("SELECT count(*) FROM events WHERE device_uid='phone-test'")[0][0], 2)
        self.assertEqual(self.q("SELECT count(*) FROM media WHERE uid='md000000000001'")[0][0], 1)

    def test_rejects_bad_input(self):
        bad = {"events": [{"uid": "../../etc", "kind": "note"}]}
        self.assertEqual(self.req("POST", "/sync/events", bad)[0], 400)
        self.assertEqual(self.req("PUT", "/sync/media/..%2Fx.jpg", b"x")[0], 400)
        self.assertEqual(self.req("PUT", "/sync/media/md999999999999.exe", b"x")[0], 400)
        self.assertEqual(self.req("PUT", "/sync/media/md999999999999.jpg", b"x")[0], 400)  # unknown media

    def test_unknown_place_goes_to_farm_with_label_kept(self):
        p = {"device_uid": "phone-test", "events": [
            {"uid": "ev000000000009", "at": "2026-12-08T08:00:00Z", "kind": "observation",
             "subject_label": "Near the new pond", "notes": "Frogs calling", "media": []}]}
        self.req("POST", "/sync/events", p)
        row = self.q("SELECT subject_type, attrs FROM events WHERE uid='ev000000000009'")[0]
        self.assertEqual(row[0], "farm")
        self.assertEqual(json.loads(row[1])["subject_label"], "Near the new pond")


if __name__ == "__main__":
    unittest.main()


class SaveWhileReadingTest(SyncTest):
    def test_a_long_save_does_not_block_reads(self):
        """A save holding the farm file (a long import) must not make a page's read fail with "database is locked"."""
        import time
        con = sqlite3.connect(self.farm)
        self.assertEqual(con.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT OR REPLACE INTO farm_meta (key, value) VALUES ('test_long_save', 'x')")
        try:
            t = time.time()
            status, _ = self.req("GET", "/station/live")
            self.assertEqual(status, 200)
            self.assertLess(time.time() - t, 5)        # answered at once, not after the 60 s wait
        finally:
            con.commit()
            con.close()
        self.srv.farm_sync.close()
        self.assertFalse(os.path.exists(self.farm + "-wal") and os.path.getsize(self.farm + "-wal") > 0)


class NamesAndDesktopTest(SyncTest):
    def uid_of(self, label):
        return self.q("SELECT uid FROM plantings WHERE label || ' ' || number=?", label)[0][0]

    def test_naming_is_a_story_event_and_sets_nickname(self):
        pepper = self.uid_of("Black Pepper 2")
        st, body = self.req("POST", "/sync/events", {"device_uid": "desk", "events": [
            {"uid": "nm000000000001", "kind": "named", "subject_uid": pepper, "name": "  Wren\n<b>"}]})
        self.assertEqual(st, 200, body)
        self.assertEqual(self.q("SELECT nickname FROM plantings WHERE uid=?", pepper)[0][0], "Wrenb")
        story = self.req("GET", "/farm/all.json")[1]["plantings.json"][pepper]
        self.assertEqual(story["nickname"], "Wrenb")
        self.assertEqual(story["events"][-1]["kind"], "named")
        self.assertEqual(story["events"][-1]["attrs"]["name"], "Wrenb")
        # The QGIS-ready view shows it too
        self.assertIn(("Wrenb",), self.q("SELECT nickname FROM plants_now"))

    def test_naming_needs_a_plant_and_text(self):
        st, _ = self.req("POST", "/sync/events", {"events": [
            {"uid": "nm000000000002", "kind": "named", "subject_label": "Nowhere", "name": "Wren"}]})
        self.assertEqual(st, 400)
        st, _ = self.req("POST", "/sync/events", {"events": [
            {"uid": "nm000000000003", "kind": "named", "subject_uid": self.uid_of("Black Pepper 2"), "name": " "}]})
        self.assertEqual(st, 400)

    def test_name_ideas_skip_used_names_and_pair_climbers(self):
        pepper = self.uid_of("Black Pepper 2")
        st, body = self.req("GET", "/sync/names?planting=%s" % pepper)
        self.assertEqual(st, 200)
        self.assertEqual(len(body["ideas"]), 4)
        self.assertTrue(any("pair_with" in i for i in body["ideas"]))  # it climbs a tree
        self.assertIn("tales", [t["id"] for t in body["themes"]])
        st, body = self.req("GET", "/sync/names?planting=%s&theme=stars" % pepper)
        self.assertEqual(st, 200)
        self.assertEqual(self.req("GET", "/sync/names?planting=%s&theme=nope" % pepper)[0], 400)
        rare = self.uid_of("Rare 1")
        self.assertEqual(self.req("GET", "/sync/names?planting=%s" % rare)[0], 400)

    def test_farm_data_needs_code_and_hides_threatened(self):
        self.assertEqual(self.req("GET", "/farm/all.json", code=None)[0], 401)
        st, data = self.req("GET", "/farm/all.json")
        self.assertEqual(st, 200)
        self.assertEqual(data["farm"], "Test farm")
        text = json.dumps(data)
        self.assertNotIn("Rare 1", text)
        self.assertNotIn(self.uid_of("Rare 1"), text)

    def test_media_route_is_safe(self):
        self.assertEqual(self.req("GET", "/farm/media/..%2Ffarm.gpkg")[0], 404)
        self.assertEqual(self.req("GET", "/farm/media/../farm.gpkg")[0], 404)
        self.assertEqual(self.req("GET", "/farm/media/nothere.jpg")[0], 404)
        path = self.q("SELECT path FROM media LIMIT 1")[0][0]
        r = urllib.request.Request(self.base + "/farm/media/" + os.path.basename(path))
        r.add_header("X-Farm-Code", CODE)
        with urllib.request.urlopen(r) as resp:
            self.assertEqual(resp.headers["Content-Type"], "image/jpeg")
            self.assertTrue(resp.read())

    def test_cors_only_for_the_desktop_app(self):
        for origin, allowed in (("tauri://localhost", True), ("https://evil.example", False)):
            r = urllib.request.Request(self.base + "/sync/hello", method="OPTIONS")
            r.add_header("Origin", origin)
            with urllib.request.urlopen(r) as resp:
                got = resp.headers.get("Access-Control-Allow-Origin")
                self.assertEqual(got, origin if allowed else None)

    def test_old_farm_files_are_upgraded(self):
        con = sqlite3.connect(self.farm)
        con.execute("UPDATE farm_meta SET value='1' WHERE key='schema_version'")
        con.commit()
        con.close()
        from farmstories.schema import upgrade
        con = sqlite3.connect(self.farm)
        self.assertTrue(upgrade(con))
        self.assertFalse(upgrade(con))
        con.close()
