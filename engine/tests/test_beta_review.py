"""What the review before the public beta fixed (Dec 2026): each a way the farm could be hurt by a paired device,
a shared file or a retry."""
import io
import os
import sqlite3
import tempfile
import unittest
import zipfile

from farmstories import expenses, mail, schema, sync, water
from farmstories.importers.qgis_gpkg import import_gpkg


class BetaReviewTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.con = sqlite3.connect(os.path.join(self.dir, "farm.gpkg"))
        schema.create_farm_file(self.con, "Test farm", "test-device", "2026-12-09T00:00:00Z")
        self.con.commit()

    def tearDown(self):
        self.con.close()

    def test_mail_password_stays_with_its_server(self):
        mail.save_settings(self.con, {"host": "smtp.example.org", "user": "me", "port": 465, "security": "ssl",
                                      "password": "the farm's mail password"})
        self.assertTrue(mail.settings(self.con)["has_password"])
        mail.save_settings(self.con, {"hour": 7})                                     # nothing about the server: kept
        self.assertTrue(mail.settings(self.con)["has_password"])
        mail.save_settings(self.con, {"host": "smtp.elsewhere.example"})              # another server: typed again
        self.assertFalse(mail.settings(self.con)["has_password"])

    def test_a_receipt_sent_twice_is_kept_once(self):
        e = expenses.add(self.con, {"day": "2026-11-02", "amount": 120, "category": "Seeds", "what": "Beans"})
        media = os.path.join(self.dir, "farm.media")
        a = expenses.add_receipt(self.con, media, e["uid"], "bill.jpg", b"\xff\xd8 a photo of a bill")
        b = expenses.add_receipt(self.con, media, e["uid"], "bill.jpg", b"\xff\xd8 a photo of a bill")
        self.assertEqual(a["uid"], b["uid"])
        self.assertEqual(self.con.execute("SELECT count(*) FROM media WHERE event_uid=?", (e["uid"],)).fetchone()[0], 1)

    def test_spreadsheet_keeps_formulas_as_words(self):
        expenses.add(self.con, {"day": "2026-11-02", "amount": 5, "category": "Seeds", "what": "=HYPERLINK(\"x\")",
                                "supplier": "@evil", "notes": "-2 bags, +1 free"})
        text = expenses.csv_text(self.con)
        self.assertIn("'=HYPERLINK", text)
        self.assertIn("'@evil", text)
        self.assertIn("'-2 bags", text)
        self.assertIn(",5.00,", text)                                                  # a number stays a number

    def test_a_kmz_without_a_kml_or_too_big(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("readme.txt", "no map here")
        with self.assertRaises(ValueError):
            water.kml_contours(buf.getvalue(), "contours.kmz")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("doc.kml", b" " * (water.MAX_KML + 10))
        with self.assertRaises(ValueError):                                            # refused before it is unpacked
            water.kml_contours(buf.getvalue(), "contours.kmz")

    def test_farm_numbers_refuse_nan(self):
        with self.assertRaises(ValueError):
            sync._set_farm_numbers(self.con, {"acres": float("nan")})

    def test_qgis_layers_in_another_projection_are_refused(self):
        src = os.path.join(self.dir, "project.gpkg")
        c = sqlite3.connect(src)
        c.executescript("""
            CREATE TABLE gpkg_contents (table_name TEXT PRIMARY KEY, data_type TEXT, identifier TEXT, srs_id INTEGER);
            CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT, geometry_type_name TEXT,
                                                srs_id INTEGER, z INTEGER, m INTEGER);
            CREATE TABLE plots (fid INTEGER PRIMARY KEY, geom BLOB, name TEXT);
            INSERT INTO gpkg_contents VALUES ('plots', 'features', 'plots', 32643);
            INSERT INTO gpkg_geometry_columns VALUES ('plots', 'geom', 'POLYGON', 32643, 0, 0);
        """)
        c.commit()
        c.close()
        out = os.path.join(self.dir, "imported.gpkg")
        with self.assertRaises(ValueError) as e:
            import_gpkg(src, out, "Imported")
        self.assertIn("EPSG:32643", str(e.exception))
        self.assertFalse(os.path.exists(out))


    def test_a_new_empty_farm(self):
        from farmstories.newfarm import new_farm
        out = new_farm(os.path.join(self.dir, "Hill Plot"), "  Hill   Plot ")
        self.assertTrue(out["path"].endswith("Hill Plot.gpkg"))
        self.assertTrue(os.path.isdir(out["path"][:-5] + ".media"))
        c = sqlite3.connect(out["path"])
        self.assertEqual(c.execute("SELECT value FROM farm_meta WHERE key='farm_name'").fetchone()[0], "Hill Plot")
        self.assertEqual(c.execute("SELECT count(*) FROM plantings").fetchone()[0], 0)
        c.close()
        with self.assertRaises(FileExistsError):                                     # never over a farm
            new_farm(out["path"], "Another")
        with self.assertRaises(ValueError):
            new_farm(os.path.join(self.dir, "x"), "   ")

    def test_the_computer_code_is_shown_only_on_this_computer(self):
        import json as _json
        import threading
        import urllib.request
        from farmstories import homecopy
        from farmstories.sync import make_server
        farm = os.path.join(self.dir, "farm.gpkg")
        srv = make_server(farm, "1234-5678-9012", "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = urllib.request.Request("http://127.0.0.1:%d/sync/computer-code" % srv.server_address[1],
                                       headers={"X-Farm-Code": "1234-5678-9012"})
            with urllib.request.urlopen(r) as resp:
                got = _json.loads(resp.read())["computer_code"]
            self.assertEqual(got, homecopy.computer_code(farm))
            self.assertNotEqual(got, "1234-5678-9012")
        finally:
            srv.shutdown()
            srv.server_close()
            srv.farm_sync.close()


    def test_the_farm_keeps_its_own_clock(self):
        import datetime as dt
        from farmstories import counts, forecast, location
        self.assertIsNone(location.get(self.con)["timezone"])                          # unset: India's, as before
        self.assertEqual(counts.offset_text(self.con), "+05:30")
        location.save(self.con, {"timezone": "-04:00"})
        early = dt.datetime(2026, 12, 10, 2, 0, tzinfo=dt.timezone.utc)                # 10 Dec in UTC, 9 Dec there
        self.assertEqual(counts.today(self.con, early).isoformat(), "2026-12-09")
        self.assertEqual(forecast._days([{"time": "2026-12-10T02:00:00Z", "t": 20}], counts.farm_tz(self.con))[0]["date"],
                         "2026-12-09")
        with self.assertRaises(ValueError):
            location.save(self.con, {"timezone": "Somewhere/Else"})
        self.assertIsNone(location.get(self.con)["typed"])                             # the place was left alone


    def test_wrong_codes_lock_the_door_for_a_minute(self):
        import threading
        import urllib.error
        import urllib.request
        from unittest import mock
        from farmstories import sync as _s
        farm = os.path.join(self.dir, "farm.gpkg")
        few = mock.patch.object(_s, "MAX_WRONG_CODES", 3)
        few.start()
        self.addCleanup(few.stop)
        srv = _s.make_server(farm, "1234-5678-9012", "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def ask(code):
            r = urllib.request.Request("http://127.0.0.1:%d/journal" % srv.server_address[1], headers={"X-Farm-Code": code})
            try:
                with urllib.request.urlopen(r) as resp:
                    return resp.status
            except urllib.error.HTTPError as ex:
                return ex.code
        try:
            self.assertEqual(ask("1234-5678-9012"), 200)
            self.assertEqual([ask("0000-0000-0000") for _ in range(3)], [401, 401, 401])
            self.assertEqual(ask("1234-5678-9012"), 429)                        # the right code waits too
        finally:
            srv.shutdown()
            srv.server_close()
            srv.farm_sync.close()


if __name__ == "__main__":
    unittest.main()
