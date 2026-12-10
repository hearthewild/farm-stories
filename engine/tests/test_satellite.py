"""Satellite pictures over time, with a stand-in catalogue and stand-in picture files (no internet)."""
import json
import os
import struct
import tempfile
import unittest
import zlib
from datetime import date

from farmstories import satellite as sat

LON, LAT = 75.8, 12.9           # a made-up place in zone 43
ZONE = 43


def tiff(w, h, tile, spp, bits, value):
    """A tiled, deflate + predictor-2 GeoTIFF; value(col, row) gives each pixel (a tuple when spp > 1)."""
    typ = "B" if bits == 8 else "H"
    mask = 0xFF if bits == 8 else 0xFFFF
    across, down = (w + tile - 1) // tile, (h + tile - 1) // tile
    tiles = []
    for ty in range(down):
        for tx in range(across):
            raw = []
            for r in range(tile):
                row = []
                for c in range(tile):
                    x, y = tx * tile + c, ty * tile + r
                    v = value(x, y) if x < w and y < h else (0,) * spp if spp > 1 else 0
                    row += list(v) if spp > 1 else [v]
                diff = [row[k] if k < spp else (row[k] - row[k - spp]) & mask for k in range(len(row))]
                raw += diff
            tiles.append(zlib.compress(struct.pack("<%d%s" % (len(raw), typ), *raw)))
    n = len(tiles)
    entries = [(256, 3, 1, w), (257, 3, 1, h), (258, 3, 1, bits), (259, 3, 1, 8), (277, 3, 1, spp), (284, 3, 1, 1),
               (317, 3, 1, 2), (322, 3, 1, tile), (323, 3, 1, tile), (324, 4, n, None), (325, 4, n, None)]
    ifd_size = 2 + 12 * len(entries) + 4
    arrays_at = 8 + ifd_size
    data_at = arrays_at + 8 * n
    offs, o = [], data_at
    for t in tiles:
        offs.append(o)
        o += len(t)
    out = b"II" + struct.pack("<HI", 42, 8) + struct.pack("<H", len(entries))
    for tag, ty, count, val in entries:
        if tag == 324:
            out += struct.pack("<HHII", tag, ty, count, arrays_at)
        elif tag == 325:
            out += struct.pack("<HHII", tag, ty, count, arrays_at + 4 * n)
        else:
            out += struct.pack("<HHIHH", tag, ty, count, val, 0)
    out += b"\0\0\0\0" + struct.pack("<%dI" % n, *offs) + struct.pack("<%dI" % n, *[len(t) for t in tiles])
    return out + b"".join(tiles)


class Fake:
    """A pretend Earth Search: scenes over the farm, two clear and one cloudy over the farm in each season."""

    def __init__(self, rings):
        x, y = sat.utm(LON, LAT, ZONE)
        self.x0, self.y0 = (x // 10) * 10 - 2000, (y // 10) * 10 + 2000     # the scene's top-left corner
        self.size = 400                                                     # 4 km scene, 10 m pixels
        self.files = {}
        self.ranges = 0
        cx, cy = (x - self.x0) / 10, (self.y0 - y) / 10                       # farm centre in pixels

        def on_farm(c, r):
            return abs(c - cx) < 15 and abs(r - cy) < 15
        for name, green in (("bare", False), ("green", True)):
            red = lambda c, r, g=green: 300 + 1000 if (g and on_farm(c, r)) else 1100 + 1000          # noqa: E731
            nir = lambda c, r, g=green: 3000 + 1000 if (g and on_farm(c, r)) else 1600 + 1000         # noqa: E731
            self.files[name + "/B04.tif"] = tiff(self.size, self.size, 128, 1, 16, red)
            self.files[name + "/B08.tif"] = tiff(self.size, self.size, 128, 1, 16, nir)
            self.files[name + "/TCI.tif"] = tiff(self.size, self.size, 128, 3, 8, lambda c, r: (90, 120, 60))
            self.files[name + "/SCL.tif"] = tiff(self.size // 2, self.size // 2, 64, 1, 8, lambda c, r: 4)
        self.files["cloud/SCL.tif"] = tiff(self.size // 2, self.size // 2, 64, 1, 8, lambda c, r: 9)
        for b in ("B04", "B08", "TCI"):
            self.files["cloud/%s.tif" % b] = self.files["bare/%s.tif" % b]
        self.items = []
        for year, kind in ((2017, "bare"), (2024, "green")):
            for d, cc, k in (("%d-02-10" % year, 1.0, "cloud"), ("%d-02-20" % year, 5.0, kind), ("%d-11-05" % year, 8.0, kind)):
                self.items.append(self.item(d, cc, k))
        self.items.append(self.item("2026-11-20", 2.0, "green"))

    def item(self, d, cc, kind):
        base = "https://example.test/%s/" % kind
        t = [10, 0, self.x0, 0, -10, self.y0]
        a = lambda f, res, bands: {"href": base + f, "proj:transform": [res, 0, self.x0, 0, -res, self.y0],   # noqa: E731
                                   "proj:shape": [self.size * 10 // res] * 2, "raster:bands": bands}
        sb = [{"scale": 0.0001, "offset": -0.1}]
        return {"id": "S2X_%s_%s" % (d, kind), "properties": {"datetime": d + "T05:00:00Z", "eo:cloud_cover": cc,
                "proj:epsg": 32600 + ZONE, "grid:code": "MGRS-43TST"},
                "assets": {"red": a("B04.tif", 10, sb), "nir": a("B08.tif", 10, sb), "visual": a("TCI.tif", 10, []),
                           "scl": a("SCL.tif", 20, [])}, "_t": t}

    def get_json(self, url, body):
        assert url == sat.STAC and body["intersects"]["type"] == "Point"
        return {"features": [dict(i) for i in self.items], "links": []}

    def get_range(self, url, a, b):
        self.ranges += 1
        f = self.files[url.split("example.test/")[1]]
        return f[a:b + 1]


def farm_rings():
    # a 200 m square round (LON, LAT), drawn in degrees
    d = 0.0009
    return [[(LON - d, LAT - d), (LON + d, LAT - d), (LON + d, LAT + d), (LON - d, LAT + d), (LON - d, LAT - d)]]


class SatelliteTest(unittest.TestCase):
    def test_utm_matches_a_known_point(self):
        x, y = sat.utm(75.0, 0.0, 43)          # zone 43's central meridian on the equator
        self.assertAlmostEqual(x, 500000, places=3)
        self.assertAlmostEqual(y, 0, places=3)
        x, y = sat.utm(75.0, 45.0, 43)         # the meridian arc to 45 degrees is 4 984 944.4 m; times the 0.9996 scale
        self.assertAlmostEqual(y, 4982950.4, delta=0.5)
        x, y = sat.utm(77.5946, 12.9716, 43)   # 2.59 degrees east of the zone's centre: about 281 km, a little stretched
        self.assertAlmostEqual(x - 500000, 2.5946 * 111320 * 0.97448 * 0.9996, delta=600)

    def test_utm_inverse_round_trips_and_gives_picture_corners(self):
        for lon, lat, z, s in ((75.8, 12.4, 43, False), (76.1, 10.2, 43, False), (-70.3, -33.4, 19, True)):
            back = sat.utm_inverse(*sat.utm(lon, lat, z, s), z, s)
            self.assertAlmostEqual(back[0], lon, places=7)
            self.assertAlmostEqual(back[1], lat, places=7)
        x0, y0 = sat.utm(76.0, 10.0, 43)
        c = sat.corners({"epsg": 32643, "x0": x0, "y0": y0, "w": 100, "h": 50, "res": 10})
        self.assertAlmostEqual(c[0][0], 76.0, places=6)          # top left is where the window starts
        self.assertGreater(c[1][0], c[0][0])                     # then east
        self.assertLess(c[2][1], c[1][1])                        # then south
        self.assertAlmostEqual((c[1][0] - c[0][0]) * 111320 * 0.985, 1000, delta=15)   # 100 pixels of 10 m

    def test_cog_window_reads_across_tiles(self):
        data = tiff(300, 300, 128, 1, 16, lambda c, r: c * 7 + r)
        cog = sat.Cog("x", lambda u, a, b: data[a:b + 1])
        rows = cog.window(120, 125, 20, 10)     # straddles four tiles
        self.assertEqual(rows[0][0], 120 * 7 + 125)
        self.assertEqual(rows[9][19], 139 * 7 + 134)
        rgb = tiff(50, 50, 32, 3, 8, lambda c, r: (c, r, 7))
        rows = sat.Cog("x", lambda u, a, b: rgb[a:b + 1]).window(30, 30, 4, 4)
        self.assertEqual(list(rows[1][:3]), [30, 31, 7])

    def test_update_keeps_clear_scenes_and_never_redoes_them(self):
        fake = Fake(farm_rings())
        with tempfile.TemporaryDirectory() as d:
            r = sat.update(farm_rings(), d, date(2026, 12, 9), fake.get_json, fake.get_range)
            idx = sat.load_index(d)
            dates = [s["date"] for s in idx["scenes"]]
            self.assertNotIn("2017-02-10", dates)            # cloud over the farm: skipped
            self.assertIn("2017-02-20", dates)
            self.assertIn("2024-11-05", dates)
            self.assertIn("2026-11-20", dates)               # kept as November's monthly picture
            self.assertEqual(r["added"], len(dates))
            for s in idx["scenes"]:
                self.assertTrue(os.path.exists(os.path.join(d, s["picture"])))
                with open(os.path.join(d, s["greenness"]), "rb") as f:
                    self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
            bare = next(s for s in idx["scenes"] if s["date"] == "2017-02-20")
            green = next(s for s in idx["scenes"] if s["date"] == "2024-02-20")
            self.assertLess(bare["ndvi"], 0.3)
            self.assertGreater(green["ndvi"], 0.7)
            self.assertGreater(green["green"], green["green_around"])
            # A second run reads nothing again, and keeps everything.
            before = fake.ranges
            r2 = sat.update(farm_rings(), d, date(2026, 12, 16), fake.get_json, fake.get_range)
            self.assertEqual(r2["added"], 0)
            self.assertEqual(fake.ranges, before)
            self.assertEqual(len(sat.load_index(d)["scenes"]), len(dates))
            out = sat.summary(d)
            self.assertTrue(out["findings"])
            self.assertIn("greener than the land around it", out["findings"][0]["text"])
            self.assertTrue(out["outline"] and out["window"]["w"] > 200)
            self.assertIn("Copernicus", out["attribution"])

    def test_offset_is_taken_off_only_when_still_there(self):
        fake = Fake(farm_rings())
        # make the green scene look like one whose offset was already removed (values well under 1000)
        fake.files["green/B04.tif"] = tiff(fake.size, fake.size, 128, 1, 16, lambda c, r: 300)
        fake.files["green/B08.tif"] = tiff(fake.size, fake.size, 128, 1, 16, lambda c, r: 3000)
        it = fake.items[-1]
        rings = farm_rings()
        win = sat._window_for(it, rings)
        z, so = sat.epsg_zone(win["epsg"])
        px = [[((sat.utm(x, y, z, so)[0] - win["x0"]) / 10, (win["y0"] - sat.utm(x, y, z, so)[1]) / 10) for x, y in r] for r in rings]
        got = sat.read_scene(it, win, px, fake.get_range)
        self.assertAlmostEqual(got["ndvi"], (3000 - 300) / 3300, places=3)

    def test_no_outline_says_what_to_do(self):
        with self.assertRaises(ValueError) as e:
            sat.update([], tempfile.mkdtemp())
        self.assertIn("map", str(e.exception))


if __name__ == "__main__":
    unittest.main()


class BackupDrivesTest(unittest.TestCase):
    def test_drives_are_offered_and_an_absent_drive_refused(self):
        from farmstories import backup
        with tempfile.TemporaryDirectory() as vol:
            os.mkdir(os.path.join(vol, "Backups"))
            found = backup.cloud_folders(home=tempfile.mkdtemp(), volumes=vol)
            self.assertEqual(found[0]["name"], "Backups (drive)")
            # a folder under a "drive" that is not mounted is refused, not written to the computer's own disk
            with self.assertRaises(backup.BackupError):
                backup.drive_ready(os.path.join(vol, "Gone", "Farm Stories backups"), volumes=vol)
            backup.drive_ready("/tmp/anything", volumes=vol)   # not on a drive: fine
