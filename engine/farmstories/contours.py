"""Contour lines for the farm map and the Water page, from the best elevation the farm has.

Two sources, best first:
1. A drone survey's surface model (imported with a drone photo map, see drone.py). The import turns it into a 1 m
   "ground" grid: a terrain model (DTM) is used as it is; a surface model (DSM) has trees and buildings taken out
   roughly first, so the lines follow the ground, not the canopy. Drone heights are shown above the survey's lowest
   point, because a drone without ground control points does not know sea level (it can be tens of metres out).
   Lines every 1 m, or every 2 m where the land falls more than RELIEF_FOR_2M.
2. Copernicus GLO-30, the free worldwide elevation model (TanDEM-X radar, 2011-2015, one height every 30 m), read
   once for a small window around the farm from the public copy on the AWS Open Data registry and kept in the
   farm's media folder. It is too coarse for a small farm (a 120 x 170 m farm is about 4 x 6 of its cells, and its
   heights are good to a couple of metres), so its lines are every 5 m and shown as a rough guide to the slope.
   Licence: Copernicus WorldDEM-30 licence (free, worldwide, any use including commercial; reproduce, distribute,
   adapt), with the credit line in GLO30_CREDIT and the no-liability sentence in GLO30_NO_LIABILITY.

Everything here is the standard library: a farm with no drone needs nothing installed.

A grid is kept as two files: NAME.json (where it is) and NAME.f32 (little-endian float32 heights, row by row from the
top, NaN where there is no data). Cell centres are at x0 + (c + 0.5) * dx, y0 + (r + 0.5) * dy (dy < 0), in
longitude/latitude (EPSG:4326) or web-mercator metres (EPSG:3857)."""
import json
import math
import os
import struct
import sys
import urllib.error
import urllib.request
import zlib
from array import array
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

GLO30_URL = "https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"
GLO30_CREDIT = ("produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
                "2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved")
GLO30_NO_LIABILITY = ("The organisations in charge of the Copernicus programme by law or by delegation do not incur "
                      "any liability for any use of the Copernicus WorldDEM-30")
GLO30_MARGIN_M = 400        # land around the farm to read, each side: the lines run on past the boundary
GLO30_EVERY = 5.0           # metres between lines from GLO-30
RELIEF_FOR_2M = 12.0        # drone ground falling more than this (metres) gets lines every 2 m, else every 1 m
LABEL_EVERY_M = 120.0       # one height label along each line per this many metres of it
R = 6378137.0
USER_AGENT = "FarmStories/1 (farm planning)"
GetRange = Callable[[str, int, int], bytes]


def http_range(url: str, start: int, end: int) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": "bytes=%d-%d" % (start, end)})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


# ------------------------------------------------------------------ grids
class Grid:
    """Heights on a regular grid. z is row-major from the top-left cell; NaN means no data."""

    def __init__(self, crs: str, x0: float, y0: float, dx: float, dy: float, w: int, h: int, z: Sequence[float]):
        if crs not in ("EPSG:4326", "EPSG:3857"):
            raise ValueError("grids are kept in EPSG:4326 or EPSG:3857, not %s" % crs)
        if len(z) != w * h:
            raise ValueError("grid has %d heights, expected %d" % (len(z), w * h))
        self.crs, self.x0, self.y0, self.dx, self.dy, self.w, self.h = crs, x0, y0, dx, dy, w, h
        self.z = array("f", z)

    def lonlat(self, c: float, r: float) -> Tuple[float, float]:
        """Longitude and latitude of a point in grid units (c, r = 0, 0 is the centre of the top-left cell)."""
        x, y = self.x0 + (c + 0.5) * self.dx, self.y0 + (r + 0.5) * self.dy
        if self.crs == "EPSG:4326":
            return x, y
        return math.degrees(x / R), math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2)

    def cell_m(self) -> float:
        """Ground size of a cell, in metres (east-west)."""
        _, lat = self.lonlat(self.w / 2, self.h / 2)
        if self.crs == "EPSG:4326":
            return abs(self.dx) * 111320 * math.cos(math.radians(lat))
        return abs(self.dx) * math.cos(math.radians(lat))

    def values(self) -> List[float]:
        return [v for v in self.z if v == v]

    def save(self, folder: str, name: str, extra: Optional[Dict[str, Any]] = None) -> None:
        os.makedirs(folder, exist_ok=True)
        z = array("f", self.z)
        if sys.byteorder != "little":
            z.byteswap()
        tmp = os.path.join(folder, name + ".f32.tmp")
        with open(tmp, "wb") as f:
            z.tofile(f)
        os.replace(tmp, os.path.join(folder, name + ".f32"))
        head = {"crs": self.crs, "x0": self.x0, "y0": self.y0, "dx": self.dx, "dy": self.dy, "w": self.w, "h": self.h,
                **(extra or {})}
        with open(os.path.join(folder, name + ".json.tmp"), "w", encoding="utf-8") as f:
            json.dump(head, f, indent=1)
        os.replace(os.path.join(folder, name + ".json.tmp"), os.path.join(folder, name + ".json"))


def load_grid(folder: str, name: str) -> Optional[Tuple["Grid", Dict[str, Any]]]:
    """A kept grid and its header (with whatever was kept beside it), or None if there is none."""
    try:
        with open(os.path.join(folder, name + ".json"), encoding="utf-8") as f:
            head = json.load(f)
        z = array("f")
        with open(os.path.join(folder, name + ".f32"), "rb") as f:
            z.frombytes(f.read())
    except (OSError, ValueError):
        return None
    if sys.byteorder != "little":
        z.byteswap()
    try:
        return Grid(head["crs"], head["x0"], head["y0"], head["dx"], head["dy"], head["w"], head["h"], z), head
    except (KeyError, ValueError):
        return None


def resample(g: Grid, k: int) -> Grid:
    """The grid with k times as many cells each way, by bilinear interpolation (smoother lines from coarse data)."""
    if k <= 1:
        return g
    w, h = (g.w - 1) * k + 1, (g.h - 1) * k + 1
    z = array("f", bytes(4 * w * h))
    src = g.z
    for r in range(h):
        fr = r / k
        r0 = min(int(fr), g.h - 2)
        tr = fr - r0
        for c in range(w):
            fc = c / k
            c0 = min(int(fc), g.w - 2)
            tc = fc - c0
            i = r0 * g.w + c0
            z[r * w + c] = (src[i] * (1 - tc) * (1 - tr) + src[i + 1] * tc * (1 - tr)
                            + src[i + g.w] * (1 - tc) * tr + src[i + g.w + 1] * tc * tr)
    # The first fine cell's centre sits on the first coarse cell's centre.
    return Grid(g.crs, g.x0 + 0.5 * g.dx - 0.5 * g.dx / k, g.y0 + 0.5 * g.dy - 0.5 * g.dy / k, g.dx / k, g.dy / k, w, h, z)


# ------------------------------------------------------------------ marching squares
def _chain(segs: List[Tuple[Tuple[float, float], Tuple[float, float]]]) -> List[List[Tuple[float, float]]]:
    """Joins segments that share ends into lines (closed lines end where they start)."""
    key = lambda p: (round(p[0], 5), round(p[1], 5))  # noqa: E731
    ends: Dict[Tuple[float, float], List[int]] = {}
    for i, (a, b) in enumerate(segs):
        ends.setdefault(key(a), []).append(i)
        ends.setdefault(key(b), []).append(i)
    used = bytearray(len(segs))
    lines = []
    for i in range(len(segs)):
        if used[i]:
            continue
        used[i] = 1
        line = [segs[i][0], segs[i][1]]
        for forward in (True, False):
            while True:
                tip = line[-1] if forward else line[0]
                nxt = next((j for j in ends.get(key(tip), []) if not used[j]), None)
                if nxt is None:
                    break
                used[nxt] = 1
                a, b = segs[nxt]
                p = b if key(a) == key(tip) else a
                if forward:
                    line.append(p)
                else:
                    line.insert(0, p)
        lines.append(line)
    return lines


def iso_lines(g: Grid, levels: Sequence[float]) -> Dict[float, List[List[Tuple[float, float]]]]:
    """For each level, the lines where the ground crosses it, in grid units. Cells with a missing corner are skipped,
    so lines stop at the edge of the data instead of running into it."""
    z, w, h = g.z, g.w, g.h
    lv = sorted(levels)
    segs: Dict[float, List[Tuple[Tuple[float, float], Tuple[float, float]]]] = {x: [] for x in lv}
    t = lambda p, q, level: 0.5 if p == q else (level - p) / (q - p)  # noqa: E731
    for r in range(h - 1):
        for c in range(w - 1):
            i = r * w + c
            a, b, cc, d = z[i], z[i + 1], z[i + w + 1], z[i + w]      # top left, top right, bottom right, bottom left
            if a != a or b != b or cc != cc or d != d:
                continue
            lo, hi = min(a, b, cc, d), max(a, b, cc, d)
            if hi - lo < 1e-9:
                continue
            for level in lv:
                if level < lo or level >= hi:
                    continue
                idx = (a > level) * 8 + (b > level) * 4 + (cc > level) * 2 + (d > level)
                if idx in (0, 15):
                    continue
                top = (c + t(a, b, level), r)
                right = (c + 1, r + t(b, cc, level))
                bottom = (c + t(d, cc, level), r + 1)
                left = (c, r + t(a, d, level))
                if idx in (5, 10):          # a saddle: the middle decides which way the lines bend
                    high_mid = (a + b + cc + d) / 4 > level
                    if idx == 5:
                        pairs = [(left, bottom), (top, right)] if high_mid else [(left, top), (bottom, right)]
                    else:
                        pairs = [(left, top), (bottom, right)] if high_mid else [(left, bottom), (top, right)]
                else:
                    pairs = {1: [(left, bottom)], 2: [(bottom, right)], 3: [(left, right)], 4: [(top, right)],
                             6: [(top, bottom)], 7: [(left, top)], 8: [(left, top)], 9: [(top, bottom)],
                             11: [(top, right)], 12: [(left, right)], 13: [(bottom, right)], 14: [(left, bottom)]}[idx]
                segs[level].extend(pairs)
    return {level: _chain(s) for level, s in segs.items()}


def smooth(line: List[Tuple[float, float]], rounds: int = 2) -> List[Tuple[float, float]]:
    """Chaikin's corner cutting: rounder lines without moving them off the heights much. Ends stay put."""
    closed = len(line) > 3 and line[0] == line[-1]
    pts = line[:-1] if closed else line
    for _ in range(rounds):
        if len(pts) < 3:
            break
        out: List[Tuple[float, float]] = [] if closed else [pts[0]]
        n = len(pts)
        for k in range(n if closed else n - 1):
            (x0, y0), (x1, y1) = pts[k], pts[(k + 1) % n]
            out.append((0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1))
            out.append((0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1))
        if not closed:
            out.append(pts[-1])
        pts = out
    return pts + [pts[0]] if closed else pts


# ------------------------------------------------------------------ lines and labels as GeoJSON
def _metres(a: Tuple[float, float], b: Tuple[float, float]) -> Tuple[float, float]:
    """East and north metres from a to b (both longitude, latitude); fine over a farm."""
    k = math.cos(math.radians((a[1] + b[1]) / 2))
    return (b[0] - a[0]) * 111320 * k, (b[1] - a[1]) * 110540


def _labels(line: List[Tuple[float, float]], text: str, elev: float, every_m: float) -> List[Dict[str, Any]]:
    """Points along a line for its height label, with the line's direction there (degrees clockwise from east, kept
    between -90 and 90 so the text never reads upside down)."""
    steps = [_metres(line[k], line[k + 1]) for k in range(len(line) - 1)]
    lens = [math.hypot(e, n) for e, n in steps]
    total = sum(lens)
    if total < 30:
        return []
    count = max(1, int(total // every_m))
    out = []
    for j in range(count):
        want = total * (j + 0.5) / count
        run = 0.0
        for k, seg in enumerate(lens):
            if run + seg >= want and seg > 0:
                f = (want - run) / seg
                (x0, y0), (x1, y1) = line[k], line[k + 1]
                e, n = steps[k]
                ang = -math.degrees(math.atan2(n, e))
                if ang > 90:
                    ang -= 180
                elif ang <= -90:
                    ang += 180
                out.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [
                    round(x0 + (x1 - x0) * f, 7), round(y0 + (y1 - y0) * f, 7)]},
                    "properties": {"text": text, "elev_m": elev, "angle": round(ang, 1)}})
                break
            run += seg
    return out


def contour_geojson(g: Grid, every: float, base: float = 0.0, label: Callable[[float], str] = lambda v: "%g m" % v,
                    major_every: int = 5, smooth_rounds: int = 2) -> Dict[str, Any]:
    """Lines every `every` metres (heights counted from `base`), every major_every-th one marked major, and label
    points along them."""
    vals = g.values()
    if not vals:
        return {"lines": {"type": "FeatureCollection", "features": []}, "labels": {"type": "FeatureCollection", "features": []}}
    lo, hi = min(vals), max(vals)
    first = math.ceil((lo - base) / every - 1e-9)
    last = math.floor((hi - base) / every + 1e-9)
    # A hair above the round height, so a flat stretch exactly at a line's height does not split into specks.
    levels = {base + k * every + 1e-4: k for k in range(first, last + 1)}
    found = iso_lines(g, list(levels))
    lines, labels = [], []
    for lvl in sorted(found):
        k = levels[lvl]
        ls = [smooth(ln, smooth_rounds) for ln in found[lvl] if len(ln) > 2]
        if not ls:
            continue
        height = round(k * every, 2)
        major = k % major_every == 0
        coords = [[[round(v, 7) for v in g.lonlat(c, r)] for c, r in ln] for ln in ls]
        lines.append({"type": "Feature", "properties": {"elev_m": height, "major": major, "text": label(height)},
                      "geometry": {"type": "MultiLineString", "coordinates": coords}})
        for ln in coords:
            labels += _labels([(p[0], p[1]) for p in ln], label(height), height, LABEL_EVERY_M)
    return {"lines": {"type": "FeatureCollection", "features": lines}, "labels": {"type": "FeatureCollection", "features": labels}}


def choose_every(g: Grid) -> float:
    """1 m lines, or 2 m where the land falls more than RELIEF_FOR_2M (robust to a few odd cells)."""
    vals = sorted(g.values())
    if not vals:
        return 1.0
    lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    return 2.0 if hi - lo > RELIEF_FOR_2M else 1.0


# ------------------------------------------------------------------ GLO-30: a float GeoTIFF read over HTTP
class FloatCog:
    """A tiled float32 GeoTIFF (deflate, predictor 1 or 3) read over HTTP one window at a time: just enough for
    the Copernicus DEM's cloud-optimised tiles."""

    TAGS = (256, 257, 258, 259, 277, 284, 317, 322, 323, 324, 325, 339, 33550, 33922, 34735, 42113)

    def __init__(self, url: str, get: GetRange):
        self.url, self.get = url, get
        head = get(url, 0, 65535)
        self.head = head
        e = "<" if head[:2] == b"II" else ">"
        if head[:2] not in (b"II", b"MM"):
            raise ValueError("not a TIFF")
        self.e = e
        if struct.unpack(e + "H", head[2:4])[0] != 42:
            raise ValueError("BigTIFF is not handled")
        off = struct.unpack(e + "I", head[4:8])[0]
        n = struct.unpack(e + "H", self._bytes(off, 2))[0]
        raw = self._bytes(off + 2, n * 12)
        tags: Dict[int, Any] = {}
        sizes = {1: 1, 2: 1, 3: 2, 4: 4, 12: 8, 16: 8}
        fmts = {1: "B", 3: "H", 4: "I", 12: "d", 16: "Q"}
        for i in range(n):
            tag, typ, count = struct.unpack(e + "HHI", raw[i * 12:i * 12 + 8])
            size = sizes.get(typ)
            if not size or tag not in self.TAGS:
                continue
            body = raw[i * 12 + 8:i * 12 + 12]
            if size * count > 4:
                body = self._bytes(struct.unpack(e + "I", body)[0], size * count)
            if typ == 2:
                tags[tag] = body[:count].rstrip(b"\x00").decode("ascii", "replace")
            else:
                tags[tag] = list(struct.unpack(e + fmts[typ] * count, body[:size * count]))
        self.width, self.height = tags[256][0], tags[257][0]
        if tags.get(258, [0])[0] != 32 or tags.get(339, [1])[0] != 3 or tags.get(277, [1])[0] != 1:
            raise ValueError("expected one band of 32-bit floats")
        if tags.get(259, [1])[0] not in (1, 8, 32946):
            raise ValueError("only deflate-compressed or plain tiles are handled")
        if 322 not in tags:
            raise ValueError("expected a tiled GeoTIFF")
        self.compressed = tags.get(259, [1])[0] != 1
        self.predictor = tags.get(317, [1])[0]
        if self.predictor not in (1, 3):
            raise ValueError("unexpected predictor %s" % self.predictor)
        self.tw, self.th = tags[322][0], tags[323][0]
        self.offsets, self.counts = tags[324], tags[325]
        self.across = (self.width + self.tw - 1) // self.tw
        sx, sy = tags[33550][0], tags[33550][1]
        ti, tj, _, tx, ty, _ = tags[33922][:6]
        point = False
        keys = tags.get(34735) or []
        for k in range(4, len(keys) - 3, 4):           # GeoKey 1025 (raster type): 2 means each value is a point
            if keys[k] == 1025 and keys[k + 1] == 0:
                point = keys[k + 3] == 2
        # Top-left corner of the top-left cell, in longitude and latitude.
        self.x0 = tx - ti * sx - (sx / 2 if point else 0)
        self.y0 = ty + tj * sy + (sy / 2 if point else 0)
        self.dx, self.dy = sx, -sy
        nod = tags.get(42113)
        try:
            self.nodata = float(nod) if nod else None
        except ValueError:
            self.nodata = None

    def _bytes(self, start: int, n: int) -> bytes:
        if start + n <= len(self.head):
            return self.head[start:start + n]
        return self.get(self.url, start, start + n - 1)

    def _row(self, raw: bytes, k: int) -> List[float]:
        """Row k of a decoded tile, as floats."""
        n = self.tw * 4
        b = bytearray(raw[k * n:(k + 1) * n])
        if self.predictor == 3:
            acc = 0
            for i in range(n):                  # undo the byte-by-byte differences along the row
                acc = (acc + b[i]) & 0xFF
                b[i] = acc
            w = self.tw                         # then the bytes of each value, most significant first, in planes
            b = bytearray(v for quad in zip(b[0:w], b[w:2 * w], b[2 * w:3 * w], b[3 * w:4 * w]) for v in quad)
            return list(struct.unpack(">%df" % w, bytes(b)))
        return list(struct.unpack(self.e + "%df" % self.tw, bytes(b)))

    def window(self, col0: int, row0: int, w: int, h: int) -> List[float]:
        """Heights of the window, row by row (NaN outside the picture or where it has no data)."""
        nan = float("nan")
        out = [nan] * (w * h)
        for ty in range(max(0, row0 // self.th), min((self.height - 1) // self.th, (row0 + h - 1) // self.th) + 1):
            for tx in range(max(0, col0 // self.tw), min((self.width - 1) // self.tw, (col0 + w - 1) // self.tw) + 1):
                i = ty * self.across + tx
                if not self.counts[i]:
                    continue
                data = self.get(self.url, self.offsets[i], self.offsets[i] + self.counts[i] - 1)
                raw = zlib.decompress(data) if self.compressed else data
                r_lo, r_hi = max(row0, ty * self.th), min(row0 + h, (ty + 1) * self.th, self.height)
                c_lo, c_hi = max(col0, tx * self.tw), min(col0 + w, (tx + 1) * self.tw, self.width)
                for r in range(r_lo, r_hi):
                    row = self._row(raw, r - ty * self.th)
                    for c in range(c_lo, c_hi):
                        v = row[c - tx * self.tw]
                        if self.nodata is not None and v == self.nodata or v < -1000:
                            v = nan
                        out[(r - row0) * w + (c - col0)] = v
        return out


def glo30_name(lon: float, lat: float) -> str:
    """The Copernicus DEM tile holding a place, named by its south-west corner."""
    la, lo = math.floor(lat), math.floor(lon)
    return "Copernicus_DSM_COG_10_%s%02d_00_%s%03d_00_DEM" % ("N" if la >= 0 else "S", abs(la), "E" if lo >= 0 else "W", abs(lo))


def farm_box(rings: Sequence[Sequence[Tuple[float, float]]], margin_m: float) -> Tuple[float, float, float, float]:
    """West, south, east, north of the farm's outline, widened by margin_m each side."""
    xs = [x for r in rings for x, _ in r]
    ys = [y for r in rings for _, y in r]
    if not xs:
        raise ValueError("draw the farm's boundary or plots on the map first, so we know where the farm is")
    lat = (min(ys) + max(ys)) / 2
    mx = margin_m / (111320 * math.cos(math.radians(lat)))
    my = margin_m / 110540
    return min(xs) - mx, min(ys) - my, max(xs) + mx, max(ys) + my


def fetch_glo30(rings: Sequence[Sequence[Tuple[float, float]]], folder: str, get: GetRange = http_range,
                today: Optional[date] = None) -> Dict[str, Any]:
    """Reads GLO-30 around the farm (once) and keeps it as the grid "glo30" in folder."""
    w_, s_, e_, n_ = farm_box(rings, GLO30_MARGIN_M)
    names = sorted({glo30_name(x, y) for x in (w_, e_) for y in (s_, n_)})
    cogs = []
    for name in names:
        try:
            cogs.append(FloatCog(GLO30_URL.format(name=name), get))
        except urllib.error.HTTPError as ex:
            if ex.code in (403, 404):
                raise ValueError("there is no public GLO-30 elevation for this place (sea, or a tile not released)")
            raise
    dx = cogs[0].dx
    dy = cogs[0].dy
    if any(abs(c.dx - dx) > 1e-12 or abs(c.dy - dy) > 1e-12 for c in cogs):
        raise ValueError("the farm straddles GLO-30 tiles of different sizes")
    # One grid snapped to GLO-30's cells, covering the window.
    gx0 = cogs[0].x0 + math.floor((w_ - cogs[0].x0) / dx) * dx
    gy0 = cogs[0].y0 + math.floor((n_ - cogs[0].y0) / dy) * dy
    w = int(math.ceil((e_ - gx0) / dx))
    h = int(math.ceil((s_ - gy0) / dy))
    nan = float("nan")
    z = [nan] * (w * h)
    for cog in cogs:
        c0 = int(round((gx0 - cog.x0) / dx))
        r0 = int(round((gy0 - cog.y0) / dy))
        vals = cog.window(c0, r0, w, h)
        for i, v in enumerate(vals):
            if v == v:
                z[i] = v
    if not any(v == v for v in z):
        raise ValueError("GLO-30 has no heights around the farm")
    g = Grid("EPSG:4326", gx0, gy0, dx, dy, w, h, z)
    g.save(folder, "glo30", {"source": "glo30", "tiles": names, "fetched": (today or date.today()).isoformat()})
    return {"cells": w * h, "tiles": names}


# ------------------------------------------------------------------ the best contours the farm has
def best(media_dir: str) -> Optional[Dict[str, Any]]:
    """Where the farm's contours come from: the newest drone survey with a surface model, else GLO-30, else None."""
    from . import drone
    for f in reversed(drone.flights(media_dir)):
        if f.get("ground"):
            return {"source": "drone", "folder": drone.flight_dir(media_dir, f["id"]), "flight": f}
    if os.path.exists(os.path.join(media_dir, "elevation", "glo30.json")):
        return {"source": "glo30", "folder": os.path.join(media_dir, "elevation")}
    return None


_cache: Dict[Tuple[str, str, float, float], Dict[str, Any]] = {}


def contours(media_dir: str, every: Optional[float] = None) -> Dict[str, Any]:
    """The contour lines and their labels, with where they come from and how to credit it."""
    b = best(media_dir)
    if not b:
        return {"source": None, "lines": None, "labels": None}
    if b["source"] == "drone":
        got = load_grid(b["folder"], "ground")
        if not got:
            return {"source": None, "lines": None, "labels": None}
        g, head = got
        f = b["flight"]
        auto = choose_every(g)
        every = auto if not every else max(0.5, min(10.0, every))
        vals = sorted(g.values())
        base = math.floor(vals[int(0.01 * (len(vals) - 1))] * 2) / 2      # the survey's lowest ground, to half a metre
        key = (b["folder"], str(head.get("made")), every, base)
        if key not in _cache:
            _cache.clear()
            _cache[key] = contour_geojson(g, every, base, smooth_rounds=1)
        kind = head.get("kind", "dsm")
        return {"source": "drone", "flight": f["id"], "date": f["date"], "every_m": every, "auto_every_m": auto,
                "choices": [0.5, 1, 2, 5], "datum": "survey",
                "about": ("Heights above the lowest ground in the drone survey of %s, from its %s." % (
                    f["date"], "terrain model" if kind == "dtm" else "surface model, with trees and buildings taken out roughly")),
                "attribution": "Contours: your drone survey, %s" % f["date"], **_cache[key]}
    got = load_grid(b["folder"], "glo30")
    if not got:
        return {"source": None, "lines": None, "labels": None}
    g, head = got
    every = GLO30_EVERY if not every else max(1.0, min(20.0, every))
    key = (b["folder"], str(head.get("fetched")), every, 0.0)
    if key not in _cache:
        _cache.clear()
        _cache[key] = contour_geojson(resample(g, 3), every, 0.0)
    return {"source": "glo30", "every_m": every, "auto_every_m": GLO30_EVERY, "choices": [5, 10], "datum": "sea",
            "about": "Rough: heights above sea level from Copernicus GLO-30, one height every 30 m, good to a couple of "
                     "metres. It shows which way the land slopes, not a bund or a pit. Import a drone survey for 1 m lines.",
            "attribution": "Contours " + GLO30_CREDIT, "no_liability": GLO30_NO_LIABILITY, **_cache[key]}
