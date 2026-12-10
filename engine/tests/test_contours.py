"""Contours from a kept elevation grid, and reading GLO-30 tiles, with small made-up grids (no internet)."""
import json
import math
import os
import struct
import tempfile
import unittest
import urllib.error
import zlib

from farmstories import contours as ct

LON, LAT = 75.8, 12.9           # a made-up place
NAN = float("nan")


def plane(w, h, f):
    return [f(c, r) for r in range(h) for c in range(w)]


def float_tiff(w, h, tile, value, x0, y0, d, point=True, nodata=None):
    """A tiled float32 GeoTIFF the way the Copernicus DEM tiles are made: deflate, predictor 3 (bytes split into
    planes, most significant first, then differenced along the row), longitude/latitude, PixelIsPoint."""
    across, down = (w + tile - 1) // tile, (h + tile - 1) // tile
    tiles = []
    for ty in range(down):
        for tx in range(across):
            raw = bytearray()
            for r in range(tile):
                vals = [value(tx * tile + c, ty * tile + r) if tx * tile + c < w and ty * tile + r < h else 0.0 for c in range(tile)]
                be = struct.pack(">%df" % tile, *vals)
                planes = bytes(be[4 * j + p] for p in range(4) for j in range(tile))
                raw += bytes([planes[0]] + [(planes[i] - planes[i - 1]) & 0xFF for i in range(1, len(planes))])
            tiles.append(zlib.compress(bytes(raw)))
    n = len(tiles)
    keys = [1, 1, 0, 3, 1024, 0, 1, 2, 1025, 0, 1, 2 if point else 1, 2048, 0, 1, 4326]
    # the tie point is the first value's place: its centre for PixelIsPoint, its top-left corner otherwise
    tie = (x0 + d / 2, y0 - d / 2) if point else (x0, y0)
    entries = [(256, 4, [w]), (257, 4, [h]), (258, 3, [32]), (259, 3, [8]), (277, 3, [1]), (284, 3, [1]), (317, 3, [3]),
               (322, 3, [tile]), (323, 3, [tile]), (324, 4, [0] * n), (325, 4, [len(t) for t in tiles]), (339, 3, [3]),
               (33550, 12, [d, d, 0.0]), (33922, 12, [0.0, 0.0, 0.0, tie[0], tie[1], 0.0]), (34735, 3, keys)]
    if nodata is not None:
        entries.append((42113, 2, (str(nodata) + "\x00").encode()))
    fmt = {3: "H", 4: "I", 12: "d"}
    size = {2: 1, 3: 2, 4: 4, 12: 8}
    ifd_at = 8
    extra_at = ifd_at + 2 + 12 * len(entries) + 4

    def blob(typ, vals):
        return vals if typ == 2 else struct.pack("<%d%s" % (len(vals), fmt[typ]), *vals)
    extra = bytearray()
    placed = {}
    for tag, typ, vals in entries:
        b = blob(typ, vals)
        if len(b) > 4:
            placed[tag] = extra_at + len(extra)
            extra += b + (b"\x00" if len(b) % 2 else b"")
    data_at = extra_at + len(extra)
    offs, o = [], data_at
    for t in tiles:
        offs.append(o)
        o += len(t)
    # now that the tiles' places are known, write their offsets in
    entries = [(tag, typ, offs if tag == 324 else vals) for tag, typ, vals in entries]
    extra = bytearray()
    for tag, typ, vals in entries:
        b = blob(typ, vals)
        if len(b) > 4:
            extra += b + (b"\x00" if len(b) % 2 else b"")
    ifd = struct.pack("<H", len(entries))
    for tag, typ, vals in entries:
        b = blob(typ, vals)
        count = len(vals)
        ifd += struct.pack("<HHI", tag, typ, count) + (struct.pack("<I", placed[tag]) if len(b) > 4 else b.ljust(4, b"\x00"))
    ifd += struct.pack("<I", 0)
    return b"II*\x00" + struct.pack("<I", ifd_at) + ifd + bytes(extra) + b"".join(tiles)


def getter(files):
    def get(url, a, b):
        if url not in files:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return files[url][a:b + 1]
    return get


def square(lon, lat, half_m):
    dx = half_m / (111320 * math.cos(math.radians(lat)))
    dy = half_m / 110540
    return [[(lon - dx, lat - dy), (lon + dx, lat - dy), (lon + dx, lat + dy), (lon - dx, lat + dy), (lon - dx, lat - dy)]]


class GridTest(unittest.TestCase):
    def test_keeps_heights_and_gaps(self):
        with tempfile.TemporaryDirectory() as d:
            g = ct.Grid("EPSG:4326", 77.0, 13.0, 0.001, -0.001, 3, 2, [1, 2, NAN, 4, 5, 6.5])
            g.save(d, "g", {"source": "test"})
            back, head = ct.load_grid(d, "g")
            self.assertEqual((back.w, back.h, back.crs), (3, 2, "EPSG:4326"))
            self.assertEqual(head["source"], "test")
            self.assertTrue(math.isnan(back.z[2]))
            self.assertEqual(list(back.z)[3:], [4, 5, 6.5])
            self.assertIsNone(ct.load_grid(d, "nothing"))

    def test_places_cells_by_their_centres(self):
        g = ct.Grid("EPSG:4326", 77.0, 13.0, 0.01, -0.01, 2, 2, [0, 0, 0, 0])
        self.assertEqual(g.lonlat(0, 0), (77.005, 12.995))
        m = ct.Grid("EPSG:3857", 0.0, 0.0, 10.0, -10.0, 2, 2, [0, 0, 0, 0])
        lon, lat = m.lonlat(0, 0)
        self.assertAlmostEqual(lon, math.degrees(5 / ct.R), 9)
        self.assertLess(lat, 0)
        with self.assertRaises(ValueError):
            ct.Grid("EPSG:32643", 0, 0, 1, -1, 1, 1, [0])

    def test_resampling_keeps_the_heights_where_they_were(self):
        g = ct.Grid("EPSG:4326", 0.0, 3.0, 1.0, -1.0, 3, 3, plane(3, 3, lambda c, r: 10 * c + r))
        f = ct.resample(g, 3)
        self.assertEqual((f.w, f.h), (7, 7))
        self.assertEqual(f.lonlat(0, 0), g.lonlat(0, 0))
        self.assertEqual(f.lonlat(6, 6), g.lonlat(2, 2))
        self.assertAlmostEqual(f.z[3 * 7 + 3], g.z[4], 4)          # the middle
        self.assertAlmostEqual(f.z[1], 10 / 3, 4)


class LinesTest(unittest.TestCase):
    def test_a_slope_gives_straight_lines_where_they_should_be(self):
        g = ct.Grid("EPSG:4326", 0.0, 10.0, 1.0, -1.0, 10, 10, plane(10, 10, lambda c, r: float(c)))
        out = ct.iso_lines(g, [2.5, 7.25])
        self.assertEqual(len(out[2.5]), 1)
        self.assertTrue(all(abs(c - 2.5) < 1e-9 for c, _ in out[2.5][0]))
        self.assertTrue(all(abs(c - 7.25) < 1e-9 for c, _ in out[7.25][0]))
        self.assertEqual(sorted(r for _, r in out[2.5][0])[::9], [0, 9])

    def test_lines_stop_at_gaps_in_the_data(self):
        z = plane(10, 10, lambda c, r: float(c))
        for c in range(10):
            z[5 * 10 + c] = NAN                                   # a row with no heights
        g = ct.Grid("EPSG:4326", 0.0, 10.0, 1.0, -1.0, 10, 10, z)
        lines = ct.iso_lines(g, [4.5])[4.5]
        self.assertEqual(len(lines), 2)
        for ln in lines:
            self.assertTrue(all(not math.isnan(c) and not math.isnan(r) for c, r in ln))

    def test_a_hill_gives_closed_rings_with_labels_that_read_upright(self):
        n = 41
        g = ct.Grid("EPSG:3857", 0.0, 1000.0, 5.0, -5.0, n, n,
                    plane(n, n, lambda c, r: 20 - math.hypot(c - 20, r - 20) * 0.5))
        out = ct.contour_geojson(g, 2.0, 0.0)
        lines = {f["properties"]["elev_m"]: f for f in out["lines"]["features"]}
        self.assertEqual(sorted(lines), [8.0, 10.0, 12.0, 14.0, 16.0, 18.0])   # 6 m only clips the corners: specks, dropped
        ring = lines[12.0]["geometry"]["coordinates"]
        self.assertEqual(len(ring), 1)
        self.assertEqual(ring[0][0], ring[0][-1])                  # closed round the top
        self.assertEqual(lines[12.0]["properties"]["text"], "12 m")
        self.assertEqual([k for k, f in lines.items() if f["properties"]["major"]], [10.0])
        labels = out["labels"]["features"]
        self.assertTrue(labels)
        self.assertTrue(all(-90 < f["properties"]["angle"] <= 90 for f in labels))

    def test_major_lines_and_heights_counted_from_a_base(self):
        g = ct.Grid("EPSG:4326", 0.0, 10.0, 1e-4, -1e-4, 30, 5, plane(30, 5, lambda c, r: 100.0 + c))
        out = ct.contour_geojson(g, 1.0, base=100.0)
        props = [f["properties"] for f in out["lines"]["features"]]
        self.assertEqual(props[0]["elev_m"], 0.0)
        self.assertEqual([p["elev_m"] for p in props if p["major"]], [0.0, 5.0, 10.0, 15.0, 20.0, 25.0])

    def test_smoothing_keeps_ends_and_closes_rings(self):
        open_line = [(0, 0), (1, 1), (2, 0), (3, 1)]
        s = ct.smooth(open_line)
        self.assertEqual((s[0], s[-1]), ((0, 0), (3, 1)))
        self.assertGreater(len(s), len(open_line))
        ring = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
        sr = ct.smooth(ring)
        self.assertEqual(sr[0], sr[-1])

    def test_line_spacing_depends_on_the_fall_of_the_land(self):
        flat = ct.Grid("EPSG:4326", 0, 1, 1, -1, 20, 2, plane(20, 2, lambda c, r: c * 0.4))
        steep = ct.Grid("EPSG:4326", 0, 1, 1, -1, 20, 2, plane(20, 2, lambda c, r: c * 2.0))
        self.assertEqual(ct.choose_every(flat), 1.0)
        self.assertEqual(ct.choose_every(steep), 2.0)


class Glo30Test(unittest.TestCase):
    D = 1 / 3600                                  # one GLO-30 cell, in degrees
    X0, Y0 = LON - 128 / 3600, LAT + 128 / 3600   # a made-up tile of 256 x 256 cells around the place

    def tile(self, point=True, nodata=None):
        return float_tiff(256, 256, 128, lambda c, r: 300.0 + c * 1.0 - r * 0.1, self.X0, self.Y0, self.D, point, nodata)

    def test_tile_names(self):
        self.assertEqual(ct.glo30_name(75.8, 12.9), "Copernicus_DSM_COG_10_N12_00_E075_00_DEM")
        self.assertEqual(ct.glo30_name(-0.2, -0.1), "Copernicus_DSM_COG_10_S01_00_W001_00_DEM")

    def test_reads_heights_and_their_place(self):
        for point in (True, False):
            cog = ct.FloatCog("t", getter({"t": self.tile(point)}))
            self.assertAlmostEqual(cog.x0, self.X0, 9)
            self.assertAlmostEqual(cog.y0, self.Y0, 9)
            win = cog.window(126, 3, 4, 2)                         # across two tiles
            self.assertEqual(len(win), 8)
            for k, (c, r) in enumerate((c, r) for r in (3, 4) for c in (126, 127, 128, 129)):
                self.assertAlmostEqual(win[k], 300.0 + c - r * 0.1, 3)
            self.assertTrue(math.isnan(cog.window(254, 0, 4, 1)[3]))  # past the edge

    def test_no_data_is_a_gap(self):
        cog = ct.FloatCog("t", getter({"t": float_tiff(4, 4, 16, lambda c, r: -32767.0 if c == 0 else 5.0,
                                                       self.X0, self.Y0, self.D, nodata=-32767)}))
        row = cog.window(0, 0, 4, 1)
        self.assertTrue(math.isnan(row[0]))
        self.assertEqual(row[1:], [5.0, 5.0, 5.0])

    def test_fetches_once_and_draws_rough_lines_with_the_credit(self):
        name = ct.glo30_name(LON, LAT)
        files = {ct.GLO30_URL.format(name=name): self.tile()}
        with tempfile.TemporaryDirectory() as media:
            r = ct.fetch_glo30(square(LON, LAT, 70), os.path.join(media, "elevation"), getter(files))
            self.assertEqual(r["tiles"], [name])
            g, head = ct.load_grid(os.path.join(media, "elevation"), "glo30")
            self.assertEqual(g.crs, "EPSG:4326")
            self.assertGreaterEqual(g.w * g.cell_m(), 2 * (70 + ct.GLO30_MARGIN_M))
            self.assertFalse(any(math.isnan(v) for v in g.z))
            out = ct.contours(media)
            self.assertEqual(out["source"], "glo30")
            self.assertEqual(out["every_m"], 5.0)
            self.assertIn("Copernicus WorldDEM-30", out["attribution"])
            self.assertIn("do not incur any liability", out["no_liability"])
            lines = out["lines"]["features"]
            self.assertTrue(lines)
            self.assertTrue(all(f["properties"]["elev_m"] % 5 == 0 for f in lines))
            # the land rises eastwards, so the lines run about north to south
            pts = lines[0]["geometry"]["coordinates"][0]
            lons = [p[0] for p in pts]
            lats = [p[1] for p in pts]
            self.assertLess(max(lons) - min(lons), (max(lats) - min(lats)) / 2)
            self.assertEqual(ct.contours(media, every=10)["every_m"], 10.0)

    def test_sea_or_unreleased_tiles_say_so(self):
        with tempfile.TemporaryDirectory() as media:
            with self.assertRaises(ValueError) as e:
                ct.fetch_glo30(square(LON, LAT, 70), media, getter({}))
            self.assertIn("no public GLO-30", str(e.exception))

    def test_nothing_mapped_is_a_clear_message(self):
        with self.assertRaises(ValueError):
            ct.fetch_glo30([], tempfile.gettempdir(), getter({}))


class BestSourceTest(unittest.TestCase):
    def test_a_drone_survey_wins_over_glo30_and_counts_from_its_lowest_ground(self):
        with tempfile.TemporaryDirectory() as media:
            ct.Grid("EPSG:4326", LON, LAT, 1e-3, -1e-3, 5, 5, plane(5, 5, lambda c, r: 400.0 + c * 10)).save(
                os.path.join(media, "elevation"), "glo30", {"fetched": "2026-12-01"})
            self.assertEqual(ct.contours(media)["source"], "glo30")
            fl = os.path.join(media, "drone", "2026-11-03")
            os.makedirs(fl)
            with open(os.path.join(fl, "flight.json"), "w") as f:
                json.dump({"id": "2026-11-03", "date": "2026-11-03", "ground": {"kind": "dtm", "cell_m": 1.0}}, f)
            x0, y0 = 8627000.0, 1400000.0
            ct.Grid("EPSG:3857", x0, y0, 1.0, -1.0, 40, 40, plane(40, 40, lambda c, r: 87.3 + c * 0.2)).save(
                fl, "ground", {"kind": "dtm", "made": "now"})
            out = ct.contours(media)
            self.assertEqual(out["source"], "drone")
            self.assertEqual(out["date"], "2026-11-03")
            self.assertEqual(out["every_m"], 1.0)
            self.assertEqual(out["datum"], "survey")
            heights = [f["properties"]["elev_m"] for f in out["lines"]["features"]]
            self.assertEqual(heights[0], 1.0)                   # counted from 87 m, the lowest ground, not sea level
            self.assertEqual(ct.contours(media, every=2)["every_m"], 2.0)

    def test_nothing_yet(self):
        with tempfile.TemporaryDirectory() as media:
            self.assertEqual(ct.contours(media)["source"], None)


if __name__ == "__main__":
    unittest.main()
