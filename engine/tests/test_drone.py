"""Drone photo maps: importing, cutting to the farm, the ground under a surface model, and the routes, with small
made-up GeoTIFFs. Needs rasterio and numpy (skipped without them)."""
import io
import json
import math
import os
import tempfile
import time
import unittest
from urllib.parse import urlsplit

from farmstories import contours as ct
from farmstories import drone
from farmstories import landroutes
from farmstories.satellite import utm, utm_inverse

try:
    import numpy as np
    import rasterio
    from affine import Affine
    from rasterio.enums import ColorInterp
    HAVE = True
except ImportError:                      # pragma: no cover - the engine runs without them
    HAVE = False

ZONE = 43
LON, LAT = 75.8, 12.9                     # a made-up place in zone 43
EPSG = "EPSG:%d" % (32600 + ZONE)
CX, CY = utm(LON, LAT, ZONE)


def ring(pts_m):
    """A ring in longitude/latitude from (east, north) metres off the made-up place."""
    pts = [utm_inverse(CX + x, CY + y, ZONE) for x, y in pts_m]
    return pts + [pts[0]]


# An L-shaped farm, 120 m across and 170 m tall, with the top right corner (60 x 80 m) not part of it.
L_FARM = [ring([(-60, -85), (60, -85), (60, 5), (0, 5), (0, 85), (-60, 85)])]


def photo(path, gsd=0.2, half=150.0, bands=4, dtype="uint8", crs=EPSG, nodata=None, tags=None, centre=(CX, CY)):
    """A made-up photo map, `half` metres each side of the centre: a checker of colours, see-through on its west edge."""
    n = int(2 * half / gsd)
    if crs == "EPSG:4326":
        lon, lat = utm_inverse(*centre, ZONE)
        d = gsd / (111320 * math.cos(math.radians(lat)))
        tr = Affine(d, 0, lon - n * d / 2, 0, -gsd / 110540, lat + n * gsd / 110540 / 2)
    else:
        tr = Affine(gsd, 0, centre[0] - half, 0, -gsd, centre[1] + half)
    yy, xx = np.mgrid[0:n, 0:n]
    top = 255 if dtype == "uint8" else 4000
    rgb = np.stack([(xx * 7) % 200 + 20, (yy * 5) % 200 + 20, ((xx // 25 + yy // 25) % 2) * 150 + 50]).astype(dtype)
    if dtype != "uint8":
        rgb = (rgb.astype("float32") / 255 * top).astype(dtype)
    data = rgb if bands == 3 else np.concatenate([rgb, np.where(xx < n // 10, 0, top).astype(dtype)[None]])
    with rasterio.open(path, "w", driver="GTiff", width=n, height=n, count=bands, dtype=dtype, crs=crs, transform=tr,
                       nodata=nodata, tiled=True, compress="DEFLATE") as d:
        d.write(data)
        d.colorinterp = [ColorInterp.red, ColorInterp.green, ColorInterp.blue] + ([ColorInterp.alpha] if bands == 4 else [])
        if tags:
            d.update_tags(**tags)
    return path


def surface(path, gsd=0.25, half=150.0, tree=True, nodata=-9999.0):
    """A made-up surface model: land rising 8 m over 300 m eastwards, with an 8 m tree 6 m across in the middle."""
    n = int(2 * half / gsd)
    yy, xx = np.mgrid[0:n, 0:n]
    x, y = xx * gsd - half + gsd / 2, half - yy * gsd - gsd / 2
    z = (500 + x * 8 / 300).astype("float32")
    if tree:
        z[x ** 2 + y ** 2 < 9] += 8
    z[:8, :] = nodata                                       # a strip with no heights
    with rasterio.open(path, "w", driver="GTiff", width=n, height=n, count=1, dtype="float32", crs=EPSG,
                       transform=Affine(gsd, 0, CX - half, 0, -gsd, CY + half), nodata=nodata, tiled=True, compress="DEFLATE") as d:
        d.write(z, 1)
    return path


@unittest.skipUnless(HAVE, "rasterio and numpy are not installed")
class InspectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_tells_a_photo_map_from_a_surface_model(self):
        p = photo(os.path.join(self.d, "odm_orthophoto.tif"), tags={"TIFFTAG_DATETIME": "2026:11:03 10:20:00"})
        i = drone.inspect(p, L_FARM)
        self.assertEqual((i["kind"], i["gsd_cm"], i["date"], i["covers"]), ("photo", 20.0, "2026-11-03", 1.0))
        s = drone.inspect(surface(os.path.join(self.d, "dsm.tif")), L_FARM)
        self.assertEqual((s["kind"], s["gsd_cm"]), ("dsm", 25.0))
        t = drone.inspect(surface(os.path.join(self.d, "flight_dtm.tif")), L_FARM)
        self.assertEqual(t["kind"], "dtm")

    def test_finds_the_day_in_the_file_name_and_how_much_of_the_farm_is_covered(self):
        p = photo(os.path.join(self.d, "farm_2026-10-28_ortho.tif"), half=40, centre=(CX - 80, CY))
        i = drone.inspect(p, L_FARM)
        self.assertEqual(i["date"], "2026-10-28")
        self.assertGreater(i["covers"], 0)
        self.assertLess(i["covers"], 0.5)
        far = photo(os.path.join(self.d, "elsewhere.tif"), half=40, centre=(CX + 5000, CY))
        self.assertEqual(drone.inspect(far, L_FARM)["covers"], 0.0)

    def test_a_plain_picture_or_other_file_is_refused_clearly(self):
        p = os.path.join(self.d, "plain.tif")
        with rasterio.open(p, "w", driver="GTiff", width=8, height=8, count=3, dtype="uint8") as d:
            d.write(np.zeros((3, 8, 8), "uint8"))
        with self.assertRaises(ValueError) as e:
            drone.inspect(p)
        self.assertIn("no map position", str(e.exception))
        junk = os.path.join(self.d, "junk.tif")
        with open(junk, "wb") as f:
            f.write(b"not a tiff at all")
        with self.assertRaises(ValueError):
            drone.inspect(junk)


@unittest.skipUnless(HAVE, "rasterio and numpy are not installed")
class ImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.media = os.path.join(self.d, "farm.media")

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_flight_is_cut_to_the_farm_and_shown_on_the_map_grid(self):
        p = photo(os.path.join(self.d, "odm_orthophoto.tif"))
        fl = drone.import_flight([p], L_FARM, self.media, "2026-11-03")
        folder = drone.flight_dir(self.media, fl["id"])
        self.assertEqual(fl["id"], "2026-11-03")
        self.assertEqual(sorted(os.listdir(folder)), ["flight.json", "photo.tif", "photo.webp"])
        self.assertIsNone(fl["ground"])
        # the map picture covers the farm's box and the margin, and no more
        w, s, e, n = ct.farm_box(L_FARM, drone.MARGIN_M)
        tl, tr, br, bl = fl["corners"]
        self.assertAlmostEqual(tl[0], w, 6)
        self.assertAlmostEqual(tl[1], n, 6)
        self.assertAlmostEqual(br[0], e, 6)
        self.assertAlmostEqual(br[1], s, 6)
        self.assertEqual((tl[1], tr[0]), (tr[1], br[0]))
        with rasterio.open(os.path.join(folder, "photo.webp")) as pic:
            a = pic.read()
        self.assertEqual(a.shape[0], 4)
        self.assertEqual(list(a.shape[1:][::-1]), fl["px"])
        h, wpx = a.shape[1:]
        # see-through in the notch (top right, well away from the farm's edges), solid on the farm
        self.assertEqual(a[3, int(h * 0.15), int(wpx * 0.85)], 0)
        self.assertEqual(a[3, int(h * 0.75), int(wpx * 0.3)], 255)
        # the archive keeps the drone's sharpness, on its own grid, cut to the box
        with rasterio.open(os.path.join(folder, "photo.tif")) as arc:
            self.assertEqual(arc.crs.to_string(), EPSG)
            self.assertEqual(arc.res, (0.2, 0.2))
            # (a little wider than the farm's box: grid north and true north differ by about half a degree here)
            self.assertLess(abs(arc.width * 0.2 - (120 + 2 * drone.MARGIN_M)), 5)
            self.assertLess(abs(arc.height * 0.2 - (170 + 2 * drone.MARGIN_M)), 5)
            self.assertEqual(arc.profile["compress"], "jpeg")

    def test_the_map_picture_is_never_too_big_for_the_screen(self):
        old = drone.MAX_PX
        drone.MAX_PX = 300
        try:
            fl = drone.import_flight([photo(os.path.join(self.d, "o.tif"), gsd=0.1)], L_FARM, self.media, "2026-11-03")
        finally:
            drone.MAX_PX = old
        self.assertEqual(max(fl["px"]), 300)
        self.assertGreater(fl["shown_cm"], 10)

    def test_the_ground_under_a_surface_model_leaves_out_the_trees(self):
        fl = drone.import_flight([photo(os.path.join(self.d, "o.tif")), surface(os.path.join(self.d, "dsm.tif"))],
                                 L_FARM, self.media, "2026-11-03")
        self.assertEqual(fl["ground"], {"kind": "dsm", "cell_m": 1.0})
        self.assertEqual(fl["surface"]["kind"], "dsm")
        g, head = ct.load_grid(drone.flight_dir(self.media, fl["id"]), "ground")
        self.assertEqual(head["kind"], "dsm")
        # middle of the grid: where the tree stands, the ground is the slope (500 m), not the treetop (508 m)
        mid = g.z[(g.h // 2) * g.w + g.w // 2]
        self.assertLess(abs(mid - 500), 0.3)
        out = ct.contours(self.media)
        self.assertEqual((out["source"], out["every_m"]), ("drone", 1.0))
        # with the tree gone, each line is one straight north-south run, not rings round the tree
        for f in out["lines"]["features"]:
            self.assertEqual(len(f["geometry"]["coordinates"]), 1)
            lons = [p[0] for p in f["geometry"]["coordinates"][0]]
            self.assertLess(max(lons) - min(lons), 2e-5)
        # cut to the farm like the photo: the 501 m and 502 m lines stop short of the notch, not run up through it
        inside = 0
        for f in out["lines"]["features"]:
            for lon, lat in f["geometry"]["coordinates"][0]:
                x, y = utm(lon, lat, ZONE)
                self.assertFalse(x - CX > 24 and y - CY > 29, (round(x - CX), round(y - CY)))
                inside += x - CX > 24
        self.assertGreater(inside, 0)
        with rasterio.open(os.path.join(drone.flight_dir(self.media, fl["id"]), "surface.tif")) as s:
            self.assertEqual(s.res, (0.25, 0.25))               # as the drone made it: coarser than ARCHIVE_DEM_M

    def test_a_terrain_model_is_used_as_it_is(self):
        z = np.full((40, 40), 10.0, "float32")
        z[18:22, 18:22] = 14                                   # a 4 m bund: real ground, kept
        g = drone.ground_from(z, "dtm", 1.0)
        self.assertGreater(g[20, 20], 11)
        g2 = drone.ground_from(z, "dsm", 1.0)                  # read as a surface model it would go
        self.assertLess(g2[20, 20], 10.1)
        z[0, :] = np.nan
        self.assertTrue(np.isnan(drone.ground_from(z, "dsm", 1.0)[0]).all())

    def test_photos_in_longitude_and_latitude_with_no_data_value_and_16_bit(self):
        p = photo(os.path.join(self.d, "rgb.tif"), bands=3, crs="EPSG:4326", nodata=0)
        fl = drone.import_flight([p], L_FARM, self.media, "2026-10-01")
        self.assertEqual(fl["photo"]["gsd_cm"], 20.0)
        p16 = photo(os.path.join(self.d, "multi.tif"), dtype="uint16")
        fl16 = drone.import_flight([p16], L_FARM, self.media, "2026-10-02")
        with rasterio.open(os.path.join(drone.flight_dir(self.media, fl16["id"]), "photo.webp")) as pic:
            a = pic.read()
        self.assertGreater(a[:3][:, a[3] > 0].max(), 200)       # stretched to the full 8-bit range

    def test_earlier_flights_are_kept_and_can_be_corrected_or_taken_off(self):
        p = photo(os.path.join(self.d, "o.tif"))
        a = drone.import_flight([p], L_FARM, self.media, "2026-11-03")
        b = drone.import_flight([p], L_FARM, self.media, "2026-11-03")
        c = drone.import_flight([p], L_FARM, self.media, "2025-11-20")
        self.assertEqual((a["id"], b["id"], c["id"]), ("2026-11-03", "2026-11-03-2", "2025-11-20"))
        self.assertEqual([f["id"] for f in drone.flights(self.media)], ["2025-11-20", "2026-11-03", "2026-11-03-2"])
        drone.set_date(self.media, "2026-11-03-2", "2026-11-04")
        self.assertEqual(drone.flights(self.media)[-1]["date"], "2026-11-04")
        drone.remove(self.media, "2026-11-03")
        self.assertEqual([f["id"] for f in drone.flights(self.media)], ["2025-11-20", "2026-11-03-2"])
        kept = os.listdir(os.path.join(drone.drone_dir(self.media), "removed"))
        self.assertEqual(len(kept), 1)
        self.assertTrue(kept[0].startswith("2026-11-03-removed-"))
        with self.assertRaises(ValueError):
            drone.set_date(self.media, "2026-11-03-2", "2999-01-01")
        with self.assertRaises(ValueError):
            drone.flight_dir(self.media, "../escape")

    def test_what_can_go_wrong_is_said_plainly(self):
        p = photo(os.path.join(self.d, "o.tif"))
        cases = [
            ([p], L_FARM, None, "the day the drone flew"),
            ([p, photo(os.path.join(self.d, "o2.tif"))], L_FARM, "2026-11-03", "just one photo map"),
            ([surface(os.path.join(self.d, "dsm.tif"))], L_FARM, "2026-11-03", "choose one photo map"),
            ([photo(os.path.join(self.d, "far.tif"), half=30, centre=(CX + 9000, CY))], L_FARM, "2026-11-03", "doesn't cover the farm"),
            ([p], [], "2026-11-03", "draw the farm's boundary"),
        ]
        for paths, rings, day, words in cases:
            with self.assertRaises(ValueError) as e:
                drone.import_flight(paths, rings, self.media, day)
            self.assertIn(words, str(e.exception))
        self.assertEqual(drone.flights(self.media), [])
        left = os.listdir(drone.drone_dir(self.media)) if os.path.isdir(drone.drone_dir(self.media)) else []
        self.assertEqual([n for n in left if n.endswith(".part")], [])


@unittest.skipUnless(HAVE, "rasterio and numpy are not installed")
class Glo30AsMadeByGdalTest(unittest.TestCase):
    def test_reads_a_tile_written_by_gdal_the_way_copernicus_writes_them(self):
        d = 1 / 3600
        z = (np.arange(300 * 260, dtype="float32").reshape(260, 300) * 0.01 + 120).astype("float32")
        for point in ("Point", "Area"):
            with tempfile.TemporaryDirectory() as tmp:
                p = os.path.join(tmp, "t.tif")
                tr = Affine(d, 0, 77.4, 0, -d, 12.6)
                with rasterio.open(p, "w", driver="GTiff", width=300, height=260, count=1, dtype="float32", crs="EPSG:4326",
                                   transform=tr, tiled=True, blockxsize=128, blockysize=128, compress="DEFLATE", predictor=3) as f:
                    f.update_tags(AREA_OR_POINT=point)
                    f.write(z, 1)
                with rasterio.open(p) as f:
                    gdal_x0, gdal_y0 = f.transform.c, f.transform.f
                data = open(p, "rb").read()
                cog = ct.FloatCog("t", lambda url, a, b: data[a:b + 1])
                self.assertAlmostEqual(cog.x0, gdal_x0, 9)
                self.assertAlmostEqual(cog.y0, gdal_y0, 9)
                got = cog.window(120, 100, 20, 40)
                self.assertEqual(got, [float(v) for v in z[100:140, 120:140].ravel()])


class FakeSync:
    def __init__(self, media, rings):
        self.media_dir, self.rings = media, rings

    def read(self, fn, *a):
        return self.rings


class FakeHandler:
    """Stands in for the engine's request handler: records what would be sent."""

    def __init__(self, path, body=b"", json_body=None):
        self.path = path
        self.rfile = io.BytesIO(body)
        self.headers = {"Content-Length": str(len(body))}
        self.json_body = json_body
        self.sent = None

    def _send(self, status, body):
        self.sent = (status, body)

    def _send_file(self, path, ctype):
        self.sent = (200, {"file": path, "type": ctype})

    def _json(self):
        return self.json_body if self.json_body is not None else {}


@unittest.skipUnless(HAVE, "rasterio and numpy are not installed")
class RoutesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sync = FakeSync(os.path.join(self.tmp.name, "farm.media"), L_FARM)

    def tearDown(self):
        self.tmp.cleanup()

    def get(self, path):
        h = FakeHandler(path)
        self.assertTrue(landroutes.handle_get(self.sync, h, urlsplit(path)))
        return h.sent

    def post(self, path, body=b"", json_body=None):
        h = FakeHandler(path, body, json_body)
        self.assertTrue(landroutes.handle_post(self.sync, h))
        return h.sent

    def test_upload_import_show_and_draw(self):
        self.assertEqual(self.get("/map/contours")[1]["source"], None)
        self.assertEqual(self.get("/map/drone")[1]["flights"], [])
        with open(photo(os.path.join(self.tmp.name, "orthophoto_2026-11-03.tif")), "rb") as f:
            st, up = self.post("/map/drone/upload?name=orthophoto_2026-11-03.tif", f.read())
        self.assertEqual(st, 200)
        self.assertEqual((up["kind"], up["date"], up["covers"]), ("photo", "2026-11-03", 1.0))
        with open(surface(os.path.join(self.tmp.name, "dsm.tif")), "rb") as f:
            st, up2 = self.post("/map/drone/upload?name=dsm.tif", f.read())
        self.assertEqual(up2["kind"], "dsm")
        st, body = self.post("/map/drone/import", json_body={"files": [up["token"], up2["token"]], "date": "2026-11-03"})
        self.assertEqual(st, 202)
        for _ in range(200):
            state = self.get("/map/drone")[1]
            if not state["state"]["busy"]:
                break
            time.sleep(0.05)
        self.assertIsNone(state["state"]["problem"])
        self.assertEqual([f["id"] for f in state["flights"]], ["2026-11-03"])
        self.assertEqual(os.listdir(os.path.join(drone.drone_dir(self.sync.media_dir), "incoming")), [])
        st, f = self.get("/map/drone/2026-11-03/photo.webp")
        self.assertEqual((st, f["type"]), (200, "image/webp"))
        self.assertEqual(self.get("/map/drone/2026-01-01/photo.webp")[0], 404)
        c = self.get("/map/contours?every=2")[1]
        self.assertEqual((c["source"], c["every_m"]), ("drone", 2.0))
        self.assertFalse(c["elevation"]["glo30"])
        self.assertEqual(self.post("/map/drone/2026-11-03", json_body={"date": "2026-11-02"})[1]["date"], "2026-11-02")
        self.assertEqual(self.post("/map/drone/2026-11-03/remove")[1], {"removed": "2026-11-03"})
        self.assertEqual(self.get("/map/drone")[1]["flights"], [])

    def test_refuses_what_it_cannot_use(self):
        self.assertEqual(self.post("/map/drone/upload?name=photo.jpg", b"x")[0], 400)
        st, body = self.post("/map/drone/upload?name=fake.tif", b"not a tiff")
        self.assertEqual(st, 400)
        self.assertEqual(os.listdir(os.path.join(drone.drone_dir(self.sync.media_dir), "incoming")), [])
        self.assertEqual(self.post("/map/drone/import", json_body={"files": ["../../x"]})[0], 400)
        self.assertEqual(self.post("/map/drone/import", json_body={"files": ["0" * 32]})[0], 400)
        self.assertEqual(self.post("/map/drone/9999-99-99", json_body={"date": "2026-01-01"})[0], 400)

    def test_leaves_other_paths_alone(self):
        h = FakeHandler("/water")
        self.assertFalse(landroutes.handle_get(self.sync, h, urlsplit("/water")))
        self.assertFalse(landroutes.handle_post(self.sync, FakeHandler("/map/shapes")))
        self.assertIsNone(h.sent)


if __name__ == "__main__":
    unittest.main()
