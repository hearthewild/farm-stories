"""farmOS through its API: sign-in, every page, files, the key only ever sent to farmOS; and any farm's records landing
where they belong (log types, plant types, fields, harvests, to-dos, the farm's own time zone)."""
import io
import json
import os
import sqlite3
import tempfile
import unittest
import urllib.error

from farmstories.importers.farmos import import_farmos
from farmstories.importers.farmos_api import Client, FarmOSError, read
from farmstories.newfarm import new_farm

BASE = "https://farm.example"


def rel(t, *ids):
    return {"data": [{"type": t, "id": "u%d" % i, "meta": {"drupal_internal__target_id": i}} for i in ids]}


def asset(i, kind, name, **attrs):
    r = attrs.pop("rels", {})
    return {"type": "asset--" + kind, "id": "a%d" % i, "attributes": dict({
        "drupal_internal__id": i, "name": name, "status": "active", "notes": None, "created": "2024-01-01T00:00:00+00:00",
        "changed": "2024-01-01T00:00:00+00:00", "is_location": kind != "plant", "intrinsic_geometry": None,
        "geometry": None}, **attrs), "relationships": r}


def log(i, kind, name, ts, **attrs):
    r = attrs.pop("rels", {})
    return {"type": "log--" + kind, "id": "l%d" % i, "attributes": dict({
        "drupal_internal__id": i, "name": name, "status": "done", "notes": None, "timestamp": ts,
        "created": ts, "is_movement": False, "geometry": None}, **attrs), "relationships": r}


ASSETS = {
    "land": [asset(1, "land", "Home place", land_type="property"),
             asset(2, "land", "Bed 3", land_type="bed",
                   intrinsic_geometry={"value": "POLYGON ((10 50, 10.001 50, 10.001 50.001, 10 50))"})],
    "plant": [asset(3, "plant", "2025 Kale", rels={"plant_type": rel("taxonomy_term--plant_type", 30)}),
              asset(4, "plant", "Walnut by the gate", rels={"plant_type": rel("taxonomy_term--plant_type", 31),
                                                           "location": rel("asset--land", 2)},
                    geometry={"value": "POINT (10.0005 50.0005)"}, status="archived")],
}
LOGS = {
    "seeding": [log(10, "seeding", "Seed kale", "2025-03-30T23:30:00+00:00", rels={
        "asset": rel("asset--plant", 3), "location": rel("asset--land", 2)},
        geometry={"value": "POINT (10.0004 50.0004)"})],
    "harvest": [log(11, "harvest", "Harvest kale", "2025-06-01T08:00:00+00:00", rels={
        "asset": rel("asset--plant", 3), "quantity": rel("quantity--standard", 50, 51),
        "image": rel("file--file", 70)})],
    "input": [log(12, "input", "Compost on bed 3", "2025-02-01T08:00:00+00:00", rels={"location": rel("asset--land", 2)})],
    "activity": [log(13, "activity", "Pruning the walnut", "2025-01-10T08:00:00+00:00", rels={"asset": rel("asset--plant", 4)}),
                 log(14, "activity", "Mend the fence", "2027-01-10T08:00:00+00:00", status="pending")],
}
QTY = [{"type": "quantity--standard", "id": "q50", "attributes": {"drupal_internal__id": 50, "measure": "weight",
        "value": {"numerator": 15, "denominator": 1, "decimal": "15"}, "label": None, "inventory_adjustment": None},
        "relationships": {"units": {"data": {"type": "taxonomy_term--unit", "id": "t40",
                                             "meta": {"drupal_internal__target_id": 40}}}}},
       {"type": "quantity--standard", "id": "q51", "attributes": {"drupal_internal__id": 51, "measure": "count",
        "value": {"numerator": 12, "denominator": 1, "decimal": "12"}, "label": "bunches", "inventory_adjustment": None},
        "relationships": {}}]
TERMS = {"plant_type": [{"attributes": {"drupal_internal__tid": 30, "name": "Kale"}},
                        {"attributes": {"drupal_internal__tid": 31, "name": "Tree"}}],
         "unit": [{"attributes": {"drupal_internal__tid": 40, "name": "lbs"}}]}
JPEG = b"\xff\xd8\xff\xe0 a picture of kale \xff\xd9"
FILES = [{"type": "file--file", "id": "f70", "attributes": {
    "drupal_internal__fid": 70, "filename": "kale.jpg", "filemime": "image/jpeg", "filesize": len(JPEG),
    "created": "2025-06-01T08:00:00+00:00",
    "uri": {"value": "private://farm/log/2025-06/kale.jpg", "url": "/system/files/farm/log/2025-06/kale.jpg"}}}]


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeFarmOS:
    """Answers like farmOS 3 does, one record to a page so paging is used."""

    def __init__(self, password="pw", next_elsewhere=False, next_host=None):
        self.password, self.next_elsewhere, self.next_host = password, next_elsewhere, next_host
        self.seen = []

    def __call__(self, req, timeout=None):
        url = req.full_url
        self.seen.append((url, req.headers.get("Authorization")))
        if url == BASE + "/oauth/token":
            form = dict(p.split("=", 1) for p in req.data.decode().split("&"))
            if form.get("password") != self.password:
                raise urllib.error.HTTPError(url, 400, "bad", {}, io.BytesIO(b'{"error":"invalid_grant"}'))
            return Resp(json.dumps({"access_token": "KEY", "token_type": "Bearer"}).encode())
        assert req.headers.get("Authorization") == "Bearer KEY"
        path = url[len(BASE):]
        if path == "/api":
            links = {"asset--" + k: {"href": BASE + "/api/asset/" + k} for k in ASSETS}
            links.update({"log--" + k: {"href": BASE + "/api/log/" + k} for k in LOGS})
            links.update({"taxonomy_term--" + k: {"href": BASE + "/api/taxonomy_term/" + k} for k in TERMS})
            links.update({"quantity--standard": {"href": BASE + "/api/quantity/standard"},
                          "file--file": {"href": BASE + "/api/file/file"}})
            return Resp(json.dumps({"links": links}).encode())
        if path.startswith("/system/files/"):
            return Resp(JPEG)
        kind, _, q = path.partition("?")
        offset = int(q.split("page%5Boffset%5D=")[1].split("&")[0]) if "offset" in q else 0
        parts = kind.strip("/").split("/")
        rows = {"asset": ASSETS, "log": LOGS, "taxonomy_term": TERMS}.get(parts[1], {}).get(parts[2]) if len(parts) == 3 else None
        if parts[1:] == ["quantity", "standard"]:
            rows = QTY
        if parts[1:] == ["file", "file"]:
            rows = FILES
        page = rows[offset:offset + 1]
        links = {}
        if offset + 1 < len(rows):
            host = "https://elsewhere.example" if self.next_elsewhere else self.next_host or BASE
            links["next"] = {"href": "%s%s?page%%5Boffset%%5D=%d&page%%5Blimit%%5D=1" % (host, kind, offset + 1)}
        return Resp(json.dumps({"data": page, "links": links}).encode())


class FarmOSAPITest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        new_farm(self.farm, "Test farm", "Europe/Berlin")
        self.bundle = os.path.join(self.tmp.name, "bundle")
        self.fake = FakeFarmOS()
        self.b = read(Client.sign_in(BASE, "me", "pw", opener=self.fake), self.bundle)
        self.r = import_farmos(self.farm, self.bundle)
        self.con = sqlite3.connect(self.farm)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def test_sign_in_needs_the_right_password_and_https(self):
        with self.assertRaisesRegex(FarmOSError, "did not accept"):
            Client.sign_in(BASE, "me", "wrong", opener=FakeFarmOS())
        with self.assertRaisesRegex(FarmOSError, "https"):
            Client.sign_in("http://farm.example", "me", "pw", opener=FakeFarmOS())

    def test_reads_every_page_and_the_photo(self):
        self.assertEqual(sorted(a["id"] for a in self.b["assets"]), [1, 2, 3, 4])
        self.assertEqual(sorted(l["id"] for l in self.b["logs"]), [10, 11, 12, 13, 14])
        self.assertEqual(self.b["assets"][[a["id"] for a in self.b["assets"]].index(3)]["plant_types"], ["Kale"])
        with open(os.path.join(self.bundle, "files", "70.jpg"), "rb") as f:
            self.assertEqual(f.read(), JPEG)
        self.assertTrue(any("page%5Boffset%5D=1" in u for u, _ in self.fake.seen))   # the second page was asked for

    def test_key_never_sent_elsewhere(self):
        with self.assertRaisesRegex(FarmOSError, "another site"):
            read(Client.sign_in(BASE, "me", "pw", opener=FakeFarmOS(next_elsewhere=True)), self.bundle + "2")

    def test_plants_fields_and_the_whole_farm(self):
        kale = self.con.execute("SELECT label, planted_on, area_uid, spot_uid FROM plantings WHERE uid='farmos-planting-10'").fetchone()
        self.assertEqual(kale[0], "2025 Kale")
        self.assertEqual(kale[1], "2025-03-31")                      # 23:30 UTC is the next morning in Berlin
        self.assertEqual(kale[2], "farmos-asset-2")
        self.assertIsNotNone(kale[3])
        self.assertEqual(self.con.execute("SELECT common_name FROM species s JOIN plantings p ON p.species_uid=s.uid "
                                          "WHERE p.uid='farmos-planting-10'").fetchone()[0], "Kale")
        walnut = self.con.execute("SELECT label, planted_on, status, area_uid FROM plantings "
                                  "WHERE uid='farmos-planting-asset-4'").fetchone()
        self.assertEqual(walnut, ("Walnut by the gate", None, "finished", "farmos-asset-2"))  # its kind is its name: "Tree" is a form
        self.assertEqual(self.con.execute("SELECT layer, name FROM areas WHERE uid='farmos-asset-2'").fetchone(), ("plot", "Bed 3"))
        self.assertIsNone(self.con.execute("SELECT 1 FROM areas WHERE uid='farmos-asset-1'").fetchone())   # property: the farm

    def test_log_types(self):
        lot = self.con.execute("SELECT crop, planting_uid, weight_kg, count, day FROM harvest_lots WHERE uid='farmos-log-11'").fetchone()
        self.assertEqual(lot, ("Kale", "farmos-planting-10", 6.804, 12, "2025-06-01"))
        self.assertEqual(self.con.execute("SELECT count(*) FROM media WHERE event_uid='farmos-log-11'").fetchone()[0], 1)
        self.assertEqual(self.con.execute("SELECT kind, subject_uid FROM events WHERE uid='farmos-log-12'").fetchone(),
                         ("input_applied", "farmos-asset-2"))
        self.assertEqual(self.con.execute("SELECT kind, subject_type FROM events WHERE uid='farmos-log-13'").fetchone(),
                         ("pruned", "planting"))
        self.assertIsNone(self.con.execute("SELECT 1 FROM events WHERE uid='farmos-log-14'").fetchone())
        todo = self.con.execute("SELECT title, due FROM tasks WHERE json_extract(attrs,'$.farmos_log')=14").fetchone()
        self.assertEqual(todo, ("Mend the fence", "2027-01-10"))

    def test_again_adds_nothing(self):
        before = [self.con.execute("SELECT count(*) FROM %s" % t).fetchone()[0]
                  for t in ("plantings", "events", "harvest_lots", "tasks", "media", "areas")]
        again = import_farmos(self.farm, self.bundle)
        after = [self.con.execute("SELECT count(*) FROM %s" % t).fetchone()[0]
                 for t in ("plantings", "events", "harvest_lots", "tasks", "media", "areas")]
        self.assertEqual(before, after)
        self.assertEqual(again["plants_added"], [])


class KeyStaysHomeTest(unittest.TestCase):
    """The farmOS sign-in key goes only to the farmOS signed in to, the same way it was reached (#8)."""

    def test_a_plain_http_link_on_the_same_host_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(FarmOSError, "plain http"):
                read(Client.sign_in(BASE, "me", "pw", opener=FakeFarmOS(next_host="http://farm.example")), d)

    def test_the_host_in_other_letters_is_the_same_farmos(self):
        with tempfile.TemporaryDirectory() as d:
            b = read(Client.sign_in("https://Farm.Example", "me", "pw", opener=FakeFarmOS(next_host=BASE)), d)
            self.assertEqual(len(b["assets"]), 4)

    def test_local_means_a_real_local_address(self):
        from farmstories.importers.farmos_api import is_local
        for u in ("http://localhost:8080", "http://127.0.0.1", "http://192.168.1.5", "http://10.0.0.2", "http://farm.local",
                  "http://[::1]:8080", "http://172.16.0.4"):
            self.assertTrue(is_local(u), u)
        for u in ("http://10.attacker.example", "http://192.168.attacker.com", "http://farm.example", "http://8.8.8.8"):
            self.assertFalse(is_local(u), u)
        with self.assertRaisesRegex(FarmOSError, "https"):
            Client.sign_in("http://10.attacker.example", "me", "pw", opener=FakeFarmOS())

    def test_a_redirect_to_another_site_takes_no_key(self):
        import http.server
        import threading
        got = []

        class Other(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                got.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(JPEG)

            def log_message(self, *a):
                pass
        other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Other)

        class Farm(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", "http://localhost:%d/x.jpg" % other.server_address[1])
                self.end_headers()

            def log_message(self, *a):
                pass
        farm = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Farm)
        for srv in (other, farm):
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            c = Client("http://127.0.0.1:%d" % farm.server_address[1], "KEY")
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaisesRegex(FarmOSError, "another site"):
                    c.download("/system/files/a.jpg", os.path.join(d, "a.jpg"))
            self.assertEqual(got, [])                                       # the other site was never even asked
        finally:
            for srv in (other, farm):
                srv.shutdown()
                srv.server_close()


class PlainMessagesTest(unittest.TestCase):
    """Each way it can go wrong says what to do next, in plain words (#17)."""

    def says(self, opener, pattern, url=BASE):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(FarmOSError, pattern):
                read(Client.sign_in(url, "me", "pw", opener=opener), d)

    def test_a_web_page_that_is_not_farmos(self):
        def page(req, timeout=None):
            return Resp(b"<html><body>Welcome to my blog</body></html>")
        self.says(page, "not like farmOS")

    def test_a_site_that_signs_in_but_is_not_farmos(self):
        class Odd(FakeFarmOS):
            def __call__(self, req, timeout=None):
                if req.full_url.endswith("/api"):
                    return Resp(b"<html>not here</html>")
                return super().__call__(req, timeout)
        self.says(Odd(), "not like farmOS")

    def test_farmos_had_a_problem(self):
        def broken(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 500, "oops", {}, io.BytesIO(b"<html>Error</html>"))
        self.says(broken, r"farmOS had a problem \(error 500\)")

    def test_unreachable_and_too_slow(self):
        def nowhere(req, timeout=None):
            raise urllib.error.URLError(OSError(8, "nodename nor servname provided"))
        self.says(nowhere, "Could not reach https://farm.example. Check the address")

        def slow(req, timeout=None):
            raise urllib.error.URLError(TimeoutError("timed out"))
        self.says(slow, "too slow or dropped")

        def refused(req, timeout=None):
            raise urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))
        self.says(refused, "Could not reach")

    def test_the_key_running_out_partway(self):
        class Expiring(FakeFarmOS):
            def __call__(self, req, timeout=None):
                if "/api/log/" in req.full_url:
                    raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b"{}"))
                return super().__call__(req, timeout)
        self.says(Expiring(), "partway through")

    def test_an_account_that_cannot_read(self):
        class Locked(FakeFarmOS):
            def __call__(self, req, timeout=None):
                if req.full_url.endswith("/api"):
                    raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b"{}"))
                return super().__call__(req, timeout)
        self.says(Locked(), "manager or owner account")

    def test_wrong_password_says_what_to_do(self):
        with self.assertRaisesRegex(FarmOSError, "Check them and try again"):
            Client.sign_in(BASE, "me", "wrong", opener=FakeFarmOS())


class SummaryTest(unittest.TestCase):
    """The summary says what didn't come in, and gives true totals (#18)."""

    def test_a_photo_that_could_not_be_fetched_is_counted(self):
        from farmstories.importers.farmos import FarmOSImport, summary

        class NoPhotos(FakeFarmOS):
            def __call__(self, req, timeout=None):
                if "/system/files/" in req.full_url:
                    raise urllib.error.HTTPError(req.full_url, 404, "gone", {}, io.BytesIO(b""))
                return super().__call__(req, timeout)
        with tempfile.TemporaryDirectory() as d:
            farm = os.path.join(d, "farm.gpkg")
            new_farm(farm, "Test farm", "Europe/Berlin")
            read(Client.sign_in(BASE, "me", "pw", opener=NoPhotos()), os.path.join(d, "b"))
            con = sqlite3.connect(farm)
            sm = summary(FarmOSImport(con, os.path.join(d, "b"), farm).run())
            con.close()
        self.assertIn([1, "photo or document could not be fetched: run it again to try it"], sm["lines"])
        self.assertEqual(sm["files_missing"], 1)
        self.assertIn([3, "entries in the journal and plant stories"], sm["lines"])

    def test_totals_are_not_cut_at_fifty(self):
        from farmstories.importers.farmos import summary
        sm = summary({"plants_added": ["Kale %d" % i for i in range(200)],
                      "date_differs": [{"kind": "Mango", "label": "Mango #%d" % i, "map": "2024-01-01", "farmos": "2024-02-01"}
                                       for i in range(70)]})
        self.assertEqual((len(sm["new_plants"]), sm["new_plants_total"]), (50, 200))
        self.assertEqual((len(sm["date_differs"]), sm["date_differs_total"]), (50, 70))
        self.assertEqual(sm["date_differs"][3]["plant"], "Mango #3")


class CommandLineTest(unittest.TestCase):
    """The command line takes the app's path, and never imports into a computer's copy of a server farm (#19)."""

    def run_cli(self, farm, opener):
        from unittest import mock
        from farmstories.__main__ import main
        import warnings
        err = io.StringIO()
        # Only the command's own messages: a connection another test left behind, closed by the garbage collector
        # meanwhile, would add Python 3.13's ResourceWarning to what is captured here.
        with warnings.catch_warnings(), mock.patch("farmstories.importers.farmos_api._opener", return_value=opener), \
                mock.patch.dict(os.environ, {"FARMOS_PASSWORD": "pw"}), mock.patch("sys.stderr", err), \
                mock.patch("sys.stdout", io.StringIO()):
            warnings.simplefilter("ignore", ResourceWarning)
            code = main(["farmos", farm, "--url", BASE, "--user", "me"])
        return code, err.getvalue()

    def test_it_brings_the_farm_in_like_the_app(self):
        from farmstories.importers.farmos_job import download_dir
        with tempfile.TemporaryDirectory() as d:
            farm = os.path.join(d, "farm.gpkg")
            new_farm(farm, "Test farm", "Europe/Berlin")
            code, err = self.run_cli(farm, FakeFarmOS())
            self.assertEqual((code, err), (0, ""))
            con = sqlite3.connect(farm)
            self.assertEqual(con.execute("SELECT value FROM farm_meta WHERE key='farmos_user'").fetchone()[0], "me")
            self.assertGreater(con.execute("SELECT count(*) FROM plantings").fetchone()[0], 0)
            con.close()
            self.assertFalse(os.path.exists(download_dir(farm)))          # the download goes once it is in
            self.assertTrue(os.listdir(os.path.join(d, "farm.media")))     # its photo is in the farm's media

    def test_it_refuses_a_computers_copy(self):
        with tempfile.TemporaryDirectory() as d:
            farm = os.path.join(d, "farm.gpkg")
            new_farm(farm, "Test farm", "Europe/Berlin")
            with open(os.path.join(d, "copy.json"), "w") as f:
                f.write("{}")
            code, err = self.run_cli(farm, FakeFarmOS())
            self.assertEqual(code, 1)
            self.assertIn("copy of a farm kept on a server", err)
            con = sqlite3.connect(farm)
            self.assertEqual(con.execute("SELECT count(*) FROM plantings").fetchone()[0], 0)
            con.close()

    def test_an_unexpected_error_is_a_sentence(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            farm = os.path.join(d, "farm.gpkg")
            new_farm(farm, "Test farm", "Europe/Berlin")
            with mock.patch("farmstories.importers.farmos_job._fo.stage_files", side_effect=KeyError("x")):
                code, err = self.run_cli(farm, FakeFarmOS())
            self.assertEqual(code, 1)
            self.assertIn("stopped unexpectedly", err)
            self.assertNotIn("Traceback", err)


class LimitsTest(unittest.TestCase):
    """What a farmOS sends is limited: no endless pages, no page or file beyond reason, no import without end (#9)."""

    def test_a_next_link_back_to_the_same_page_stops(self):
        class Loop(FakeFarmOS):
            def __call__(self, req, timeout=None):
                if "/api/asset/" in req.full_url:
                    return Resp(json.dumps({"data": [], "links": {"next": {"href": req.full_url}}}).encode())
                return super().__call__(req, timeout)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(FarmOSError, "kept sending"):
                read(Client.sign_in(BASE, "me", "pw", opener=Loop()), d)

    def test_a_page_far_too_big_stops(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d, mock.patch("farmstories.importers.farmos_api.MAX_PAGE", 200):
            with self.assertRaisesRegex(FarmOSError, "too big"):
                read(Client.sign_in(BASE, "me", "pw", opener=FakeFarmOS()), d)

    def test_a_file_bigger_than_farmos_said_is_left_out(self):
        class Big(FakeFarmOS):
            def __call__(self, req, timeout=None):
                if "/system/files/" in req.full_url:
                    return Resp(JPEG * 200000)                       # about 6 MB, said to be a few bytes
                return super().__call__(req, timeout)
        with tempfile.TemporaryDirectory() as d:
            notes = []
            read(Client.sign_in(BASE, "me", "pw", opener=Big()), d, notes.append)
            self.assertEqual(os.listdir(os.path.join(d, "files")), [])     # nothing kept, no .part left
            self.assertTrue(any("bigger than farmOS said" in n for n in notes), notes)

    def test_out_of_time_stops(self):
        with tempfile.TemporaryDirectory() as d:
            c = Client.sign_in(BASE, "me", "pw", opener=FakeFarmOS())
            c.deadline = 0
            with self.assertRaisesRegex(FarmOSError, "more than"):
                read(c, d)


class FileNamesTest(unittest.TestCase):
    """farmOS chooses its files' names; the import never lets one reach outside its folder (#7)."""

    def test_names_from_farmos_are_not_used(self):
        from farmstories.importers.farmos_api import file_name
        self.assertEqual(file_name(70, "kale.jpg", "private://farm/log/kale.jpg"), "70.jpg")
        self.assertEqual(file_name(71, None, "private://..\\..\\..\\Startup\\evil.bat"), "71.bat")
        self.assertEqual(file_name(72, "x", "public://C:\\Windows\\Temp\\x.dll"), "72.dll")
        self.assertEqual(file_name(73, "notes.tar.gz", None), "73.gz")
        self.assertEqual(file_name(74, "odd.j p g", "private://a/b"), "74")
        for n in ("70.jpg", "71.bat", "72.dll", "74"):
            self.assertNotIn("/", n)
            self.assertNotIn("\\", n)
            self.assertNotIn(":", n)

    def test_a_bundle_file_outside_its_folder_is_left_out(self):
        from farmstories.importers.farmos import FarmOSImport
        with tempfile.TemporaryDirectory() as d:
            farm = os.path.join(d, "farm.gpkg")
            new_farm(farm, "Test farm", "Europe/Berlin")
            secret = os.path.join(d, "secret.jpg")
            with open(secret, "wb") as f:
                f.write(JPEG)
            os.makedirs(os.path.join(d, "bundle", "files"))
            with open(os.path.join(d, "bundle", "farmos.json"), "w") as f:
                json.dump({"format": "farmos-bundle/1", "terms": {}, "assets": [{"id": 1, "type": "plant", "name": "Kale",
                           "status": "active", "notes": None, "created": 0, "changed": 0, "is_location": False,
                           "geometry": "POINT (10 50)", "parents": [], "plant_types": [], "images": [9], "files": []}],
                           "logs": [], "files": {"9": {"name": "a.jpg", "path": "../../secret.jpg", "mime": "image/jpeg",
                                                       "size": len(JPEG), "created": 0}}}, f)
            con = sqlite3.connect(farm)
            FarmOSImport(con, os.path.join(d, "bundle"), farm).run()
            self.assertEqual(con.execute("SELECT count(*) FROM media").fetchone()[0], 0)
            con.close()


class FromTheAppTest(unittest.TestCase):
    """The app's way: the engine signs in and imports in the background; the app asks how it is going (#15)."""

    def setUp(self):
        from farmstories.sync import FarmSync
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)                 # last, after any server a test started has stopped
        self.farm = os.path.join(self.tmp.name, "farm.gpkg")
        new_farm(self.farm, "Test farm", "Europe/Berlin")
        self.sync = FarmSync(self.farm)

    def tearDown(self):
        self.sync.stop()

    def wait(self):
        import time
        from farmstories.importers import farmos_job
        for _ in range(600):                              # 30 s: GitHub's runners can be slow (14 Dec 2026)
            if not farmos_job.busy(self.sync):
                break
            time.sleep(0.05)
        return farmos_job.status(self.sync)

    def test_start_progress_result(self):
        from farmstories.importers import farmos_job
        from farmstories.sync import SyncError
        with self.assertRaises(SyncError):
            farmos_job.start(self.sync, BASE, "me", "", opener=FakeFarmOS())        # a password is needed
        st = farmos_job.start(self.sync, BASE, "me", "pw", opener=FakeFarmOS())
        self.assertEqual(st["state"], "running")
        st = self.wait()
        self.assertEqual(st["state"], "done", st)
        self.assertIn([1, "harvest lot"], st["report"]["lines"])
        self.assertEqual(st["previous"], {"url": BASE, "user": "me"})            # filled in next time
        self.assertNotIn("pw", json.dumps(st))                                   # the password is not kept
        self.assertFalse(os.path.exists(farmos_job.download_dir(self.farm)))     # the download goes once it is in
        farmos_job.start(self.sync, BASE, "me", "wrong", opener=FakeFarmOS())
        st = self.wait()
        self.assertEqual(st["state"], "failed")
        self.assertIn("did not accept", st["error"])

    def test_one_at_a_time(self):
        import threading
        from farmstories.importers import farmos_job
        from farmstories.sync import SyncError
        gate = threading.Event()

        class Slow(FakeFarmOS):
            def __call__(self, req, timeout=None):
                gate.wait(5)
                return super().__call__(req, timeout)
        farmos_job.start(self.sync, BASE, "me", "pw", opener=Slow())
        with self.assertRaisesRegex(SyncError, "already running"):
            farmos_job.start(self.sync, BASE, "me", "pw", opener=Slow())
        gate.set()
        self.assertEqual(self.wait()["state"], "done")

    def test_closing_the_engine_stops_the_import(self):
        from farmstories.importers import farmos_job
        self.sync.stopping.set()
        farmos_job.start(self.sync, BASE, "me", "pw", opener=FakeFarmOS())
        st = self.wait()
        self.assertEqual(st["state"], "failed")
        self.assertIn("was closing", st["error"])

    def test_after_a_restart_a_running_import_says_it_stopped(self):
        from farmstories.importers import farmos_job
        con = sqlite3.connect(self.farm)
        con.execute("INSERT INTO farm_meta (key, value) VALUES (?, ?)", (farmos_job.KEY, json.dumps(
            {"state": "running", "started": "2026-12-11T10:00:00+00:00"})))
        con.commit()
        con.close()
        st = farmos_job.status(self.sync)
        self.assertEqual(st["state"], "failed")
        self.assertIn("stopped when Farm Stories closed", st["error"])

    def test_photos_are_in_the_media_folder_before_the_farm_is_locked(self):
        from farmstories.importers import farmos_job
        seen = {}
        real_write = self.sync.write

        def write(fn, *a):
            seen["media"] = sorted(os.listdir(self.sync.media_dir)) if os.path.isdir(self.sync.media_dir) else []
            return real_write(fn, *a)
        self.sync.write = write
        farmos_job.start(self.sync, BASE, "me", "pw", opener=FakeFarmOS())
        self.assertEqual(self.wait()["state"], "done")
        self.assertEqual(len(seen["media"]), 1)                                  # the kale photo was already there

    def test_only_the_farms_computers_see_it(self):
        import threading
        import urllib.request
        from unittest import mock
        from farmstories import homecopy as hc
        from farmstories.sync import FarmSync, make_server
        jobs = ("watch_station", "watch_mail", "watch_backup", "watch_satellite", "watch_birds", "watch_daybook",
                "watch_inat", "read_waiting")
        for n in jobs:
            p = mock.patch.object(FarmSync, n)
            p.start()
            self.addCleanup(p.stop)
        srv = make_server(self.farm, "1234-5678-9012", "127.0.0.1", 0, remote=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = "http://127.0.0.1:%d/import/farmos" % srv.server_address[1]

        def ask(code, body=None):
            r = urllib.request.Request(base, data=json.dumps(body).encode() if body is not None else None,
                                       headers={"X-Farm-Code": code, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(r, timeout=10) as resp:
                    return resp.status
            except urllib.error.HTTPError as e:
                return e.code
        self.assertEqual(ask("1234-5678-9012"), 403)                               # a phone can't see it
        self.assertEqual(ask("1234-5678-9012", {"url": BASE, "username": "me", "password": "pw"}), 403)
        self.assertEqual(ask(hc.computer_code(self.farm)), 200)                    # the farm's computer can
        self.assertEqual(ask(hc.computer_code(self.farm), {"url": BASE, "username": "me", "password": ""}), 400)


if __name__ == "__main__":
    unittest.main()
