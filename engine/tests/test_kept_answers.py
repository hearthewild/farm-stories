"""The farm's big answers (all.json, /sync/plants) travel only when they changed, and gzipped; /sync/stamp moves with
every change. A phone or a computer's copy then asks often without waiting on a download."""
import gzip
import http.client
import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from farmstories import schema

from tests.helpers import CODE, serve


class KeptAnswersTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.farm = os.path.join(d, "farm.gpkg")
        con = sqlite3.connect(self.farm)
        schema.create_farm_file(con, "Test", "d", "2026-12-09T00:00:00Z")
        con.close()
        self.port = serve(self.farm, test=self).server_address[1]

    def ask(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        hd = {"X-Farm-Code": CODE, **(headers or {})}
        if body is not None:
            hd["Content-Type"] = "application/json"
        c.request(method, path, json.dumps(body) if body is not None else None, hd)
        r = c.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()

    def test_unchanged_answers_are_not_sent_again(self):
        for path in ("/farm/all.json", "/sync/plants"):
            st, hd, data = self.ask("GET", path)
            self.assertEqual(st, 200)
            tag = hd["etag"]
            st, hd, data = self.ask("GET", path, {"If-None-Match": tag})
            self.assertEqual((st, data), (304, b""))
            st, _hd, _d = self.ask("GET", path, {"If-None-Match": '"something-else"'})
            self.assertEqual(st, 200)
        _st, hd, _d = self.ask("GET", "/farm/all.json")
        tag = hd["etag"]
        st, _o, _d = self.ask("POST", "/map/plant", body={"lon": 76.0, "lat": 10.0, "what": "Mango", "planted_on": "2026-12-09"})
        self.assertLess(st, 300)
        st, hd, _d = self.ask("GET", "/farm/all.json", {"If-None-Match": tag})
        self.assertEqual(st, 200)            # a new plant: the answer changed, so it travels
        self.assertNotEqual(hd["etag"], tag)

    def test_big_answers_travel_gzipped_when_asked(self):
        for i in range(12):   # enough to be worth zipping
            self.ask("POST", "/map/plant", body={"lon": 76.0 + i / 1e4, "lat": 10.0, "what": "Mango", "planted_on": "2026-12-09"})
        phone = {"Accept-Encoding": "gzip", "X-Device-Kind": "phone"}
        for path in ("/farm/all.json", "/phone/farm?since="):
            st, hd, data = self.ask("GET", path, phone)
            self.assertEqual((st, hd.get("content-encoding")), (200, "gzip"))
            plain = json.loads(gzip.decompress(data))
            st, hd, data = self.ask("GET", path)
            self.assertIsNone(hd.get("content-encoding"))
            self.assertEqual(plain, json.loads(data))
            # this computer's own window: nothing travels, so nothing is packed
            self.assertIsNone(self.ask("GET", path, {"Accept-Encoding": "gzip"})[1].get("content-encoding"))

    def test_the_stamp_moves_with_a_change(self):
        a = json.loads(self.ask("GET", "/sync/stamp")[2])["stamp"]
        self.assertEqual(a, json.loads(self.ask("GET", "/sync/stamp")[2])["stamp"])
        self.ask("POST", "/map/plant", body={"lon": 76.0, "lat": 10.0, "what": "Mango", "planted_on": "2026-12-09"})
        self.assertNotEqual(a, json.loads(self.ask("GET", "/sync/stamp")[2])["stamp"])

    def test_a_device_checking_in_does_not_move_the_stamp(self):
        st = lambda: json.loads(self.ask("GET", "/sync/stamp")[2])["stamp"]  # noqa: E731
        a = st()
        for n in range(3):   # new devices: each sighting is written to the farm file
            self.ask("GET", "/sync/stamp", {"X-Device": "phone-%016d" % n, "X-Device-Name": "Phone %d" % n})
        self.assertEqual(a, st())
        self.ask("POST", "/journal", None, {"text": "real"})
        self.assertNotEqual(a, st())

    def test_hello_says_this_engine_makes_the_same_ids(self):
        out = json.loads(self.ask("GET", "/sync/hello")[2])
        self.assertEqual(out.get("same_ids"), 1)
        self.assertTrue(out.get("engine"))


if __name__ == "__main__":
    unittest.main()
