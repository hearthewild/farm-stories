"""A change sent with X-Id-Seed makes the same new rows, with the same ids, on any copy of the farm (ids.py).

A computer's copy makes a change at once and the server makes it again later from the outbox; a later change to
a row made then must find it on both."""
import http.client
import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from farmstories import book, ids, schema
from farmstories.gpkg import geojson_to_wkb, make_blob

from tests.helpers import CODE, serve


def square(lon, lat, d):
    return make_blob(geojson_to_wkb({"type": "Polygon", "coordinates": [[[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]]}))


TABLES = ("areas", "spots", "plantings", "work_days", "events", "expenses", "change_actions")


class SameIdsTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        a = os.path.join(d, "a.gpkg")
        con = sqlite3.connect(a)
        schema.create_farm_file(con, "Test", "d", "2026-12-09T00:00:00Z")
        con.execute("INSERT INTO areas (uid, created_at, updated_at, layer, name, attrs, geom) VALUES (?,?,?,?,?,?,?)",
                    ("blockA", "x", "x", "plot", "Block A", "{}", square(76.0, 10.0, 0.001)))
        con.commit()
        book.add(con, "workers", {"uid": "w1", "name": "Helper", "day_wage": 600})
        con.close()
        b = os.path.join(d, "b.gpkg")
        shutil.copy(a, b)
        self.farms = [a, b]
        self.ports = [serve(f, test=self).server_address[1] for f in self.farms]

    def send(self, port, method, path, body, seed):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        hd = {"Content-Type": "application/json", "X-Farm-Code": CODE}
        if seed:
            hd["X-Id-Seed"] = seed
        c.request(method, path, json.dumps(body), hd)
        r = c.getresponse()
        out = json.loads(r.read() or b"{}")
        self.assertLess(r.status, 300, out)
        return out

    def uids(self, farm):
        con = sqlite3.connect(farm)
        try:
            out = {}
            for t in TABLES:
                k = "key" if t == "change_actions" else "uid"
                try:
                    out[t] = sorted(r[0] for r in con.execute("SELECT %s FROM %s" % (k, t)))
                except sqlite3.OperationalError:
                    pass
            return out
        finally:
            con.close()

    def run_changes(self, seeds):
        steps = [
            ("POST", "/map/split", {"uid": "blockA", "line": {"type": "LineString", "coordinates": [[76.0005, 9.9995], [76.0005, 10.0015]]}}),
            ("POST", "/book/work_days", {"day": "2026-12-09", "worker_uid": "w1", "days": 1, "task": "weeding"}),
            ("POST", "/map/plant", {"lon": 76.0002, "lat": 10.0002, "what": "Mango", "planted_on": "2026-12-09"}),
        ]
        for port in self.ports:
            for (m, p, b), s in zip(steps, seeds):
                self.send(port, m, p, b, s)

    def test_the_same_seed_makes_the_same_rows_on_both_copies(self):
        self.run_changes(["outbox-0001-split", "outbox-0002-day", "outbox-0003-plant"])
        a, b = (self.uids(f) for f in self.farms)
        self.assertEqual(a, b)
        self.assertEqual(len(a["areas"]), 2)          # the split made a new area, with the same id on both
        self.assertTrue(a["work_days"] and a["plantings"] and a["change_actions"])

    def test_without_a_seed_ids_are_random(self):
        self.run_changes([None, None, None])
        a, b = (self.uids(f) for f in self.farms)
        self.assertNotEqual(a["areas"], b["areas"])

    def test_a_seed_is_only_for_its_own_request(self):
        ids.set_seed("outbox-0001-split")
        x, y = ids.uuid4(), ids.uuid4()
        ids.set_seed("outbox-0001-split")
        self.assertEqual([x, y], [ids.uuid4(), ids.uuid4()])
        self.assertNotEqual(x, y)
        ids.set_seed(None)
        self.assertNotEqual(ids.uuid4(), ids.uuid4())
        ids.set_seed("bad seed; drop table")       # not a plain id: random, as without one
        self.assertNotEqual(ids.uuid4(), ids.uuid4())
        ids.set_seed(None)


if __name__ == "__main__":
    unittest.main()
