"""The land's shape from public elevation data: contours, where water flows, and what drains into a spot.

Elevation comes from AWS Terrain Tiles (the open "terrarium" tiles on the AWS Open Data registry, built from SRTM,
GMTED, ETOPO1 and others; free to use with attribution). In India they carry SRTM's 30 m grid, so they show the
lie of the land (slopes, valleys, which way water runs), not a bund or a pit. The farm's own surveyed contour maps
are finer and are drawn on top when imported.

Nine tiles at zoom 14 around the farm (about 7 km across, ~9.5 m cells) are fetched once and kept in the farm's
media folder. From them:
- the depressions are filled (priority flood), each cell drains to its steepest neighbour (D8), and the area draining
  through each cell is added up: cells draining more than STREAM_HA are where water gathers and runs;
- contours by marching squares;
- a level line through any spot (for a swale or trench on contour);
- the catchment of any spot (every cell whose water passes through it)."""
import heapq
import json
import math
import os
import struct
import urllib.request
import zlib
from array import array
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
ZOOM = 14
SPAN = 3            # tiles a side
STREAM_HA = 1.0     # area draining through a cell before it is drawn as a flow line
ATTRIBUTION = "Elevation: AWS Terrain Tiles (SRTM, GMTED, ETOPO1 and others), via the AWS Open Data registry"
Fetch = Callable[[str], bytes]


def http_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "FarmStories/1 (farm planning)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


# ------------------------------------------------------------------ PNG (8-bit RGB / RGBA, not interlaced)
def png_rgb(data: bytes) -> Tuple[int, int, bytes]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    o, idat, h = 8, [], 0
    w = 0
    ctype = 2
    while o < len(data):
        n, typ = struct.unpack(">I4s", data[o:o + 8])
        body = data[o + 8:o + 8 + n]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or inter:
                raise ValueError("unexpected PNG kind")
        elif typ == b"IDAT":
            idat.append(body)
        elif typ == b"IEND":
            break
        o += 12 + n
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(b"".join(idat))
    stride = w * bpp
    out = bytearray(h * w * 3)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        f = raw[p]
        line = bytearray(raw[p + 1:p + 1 + stride])
        p += 1 + stride
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        if bpp == 3:
            out[y * w * 3:(y + 1) * w * 3] = line
        else:
            out[y * w * 3:(y + 1) * w * 3] = bytes(b for i, b in enumerate(line) if i % 4 != 3)
    return w, h, bytes(out)


# ------------------------------------------------------------------ the grid
def _tile_of(lon: float, lat: float, z: int) -> Tuple[float, float]:
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def _lonlat(px: float, py: float, z: int) -> Tuple[float, float]:
    n = 2 ** z * 256
    lon = px / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * py / n))))
    return lon, lat


class Grid:
    """Elevation in metres on a pixel grid; (c, r) is column and row, origin top left at global pixel (x0, y0)."""

    def __init__(self, x0: int, y0: int, w: int, h: int, z: List[float], zoom: int = ZOOM):
        self.x0, self.y0, self.w, self.h, self.z, self.zoom = x0, y0, w, h, z, zoom
        lat = _lonlat(x0 + w / 2, y0 + h / 2, zoom)[1]
        self.cell_m = 40075016.686 * math.cos(math.radians(lat)) / (2 ** zoom * 256)
        self.cell_ha = self.cell_m ** 2 / 10000

    def lonlat(self, c: float, r: float) -> Tuple[float, float]:
        return _lonlat(self.x0 + c + 0.5, self.y0 + r + 0.5, self.zoom)

    def cr(self, lon: float, lat: float) -> Tuple[float, float]:
        x, y = _tile_of(lon, lat, self.zoom)
        return x * 256 - self.x0 - 0.5, y * 256 - self.y0 - 0.5

    def at(self, lon: float, lat: float) -> Optional[float]:
        c, r = self.cr(lon, lat)
        c0, r0 = int(math.floor(c)), int(math.floor(r))
        if not (0 <= c0 < self.w - 1 and 0 <= r0 < self.h - 1):
            return None
        fc, fr = c - c0, r - r0
        z = self.z
        i = r0 * self.w + c0
        return (z[i] * (1 - fc) * (1 - fr) + z[i + 1] * fc * (1 - fr) + z[i + self.w] * (1 - fc) * fr + z[i + self.w + 1] * fc * fr)


def load_grid(lon: float, lat: float, cache_dir: str, fetch: Fetch = http_bytes) -> Grid:
    os.makedirs(cache_dir, exist_ok=True)
    tx, ty = _tile_of(lon, lat, ZOOM)
    cx, cy = int(tx), int(ty)
    half = SPAN // 2
    w = h = SPAN * 256
    z = [0.0] * (w * h)
    for j in range(SPAN):
        for i in range(SPAN):
            x, y = cx - half + i, cy - half + j
            path = os.path.join(cache_dir, "terrarium-%d-%d-%d.png" % (ZOOM, x, y))
            if os.path.exists(path):
                with open(path, "rb") as f:
                    data = f.read()
            else:
                data = fetch(TILES.format(z=ZOOM, x=x, y=y))
                with open(path, "wb") as f:
                    f.write(data)
            tw, th, rgb = png_rgb(data)
            for r in range(th):
                base = (j * 256 + r) * w + i * 256
                row = rgb[r * tw * 3:(r + 1) * tw * 3]
                for c in range(tw):
                    k = c * 3
                    z[base + c] = row[k] * 256 + row[k + 1] + row[k + 2] / 256 - 32768
    return Grid((cx - half) * 256, (cy - half) * 256, w, h, z)


# ------------------------------------------------------------------ flow
NB = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]


def flow(g: Grid) -> Tuple[bytearray, array]:
    """D8 direction (0-7, 255 = leaves the grid) of every cell after filling pits, and the cells draining through each."""
    w, h, z = g.w, g.h, g.z
    n = w * h
    filled = array("d", z)
    done = bytearray(n)
    pq: List[Tuple[float, int]] = []
    for c in range(w):
        for r in (0, h - 1):
            i = r * w + c
            if not done[i]:
                done[i] = 1
                heapq.heappush(pq, (filled[i], i))
    for r in range(1, h - 1):
        for c in (0, w - 1):
            i = r * w + c
            done[i] = 1
            heapq.heappush(pq, (filled[i], i))
    d = bytearray(b"\xff") * n
    order = array("i")
    eps = 1e-4
    while pq:
        e, i = heapq.heappop(pq)
        order.append(i)
        r, c = divmod(i, w)
        for k, (dc, dr) in enumerate(NB):
            cc, rr = c + dc, r + dr
            if 0 <= cc < w and 0 <= rr < h:
                j = rr * w + cc
                if not done[j]:
                    done[j] = 1
                    if filled[j] <= e:
                        filled[j] = e + eps
                    d[j] = (k + 4) % 8          # j drains back towards i
                    heapq.heappush(pq, (filled[j], j))
    # Steepest descent on the filled surface where it is clear; the flood's direction keeps flats draining.
    s2 = math.sqrt(2)
    for i in range(n):
        r, c = divmod(i, w)
        if r in (0, h - 1) or c in (0, w - 1):
            continue
        best, bk, e = 0.0, -1, filled[i]
        for k, (dc, dr) in enumerate(NB):
            drop = (e - filled[(r + dr) * w + c + dc]) / (s2 if k % 2 else 1.0)
            if drop > best + 1e-9:
                best, bk = drop, k
        if bk >= 0 and best > 1e-3:
            d[i] = bk
    acc = array("i", [1]) * n
    for i in reversed(order):           # highest first
        k = d[i]
        if k != 255:
            r, c = divmod(i, w)
            dc, dr = NB[k]
            acc[(r + dr) * w + c + dc] += acc[i]
    return d, acc


# ------------------------------------------------------------------ marching squares
def _chain(segs: List[Tuple[Tuple[float, float], Tuple[float, float]]]) -> List[List[Tuple[float, float]]]:
    key = lambda p: (round(p[0], 4), round(p[1], 4))  # noqa: E731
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


def iso_lines(z: Sequence[float], w: int, h: int, level: float, c0: int = 0, r0: int = 0,
              c1: Optional[int] = None, r1: Optional[int] = None) -> List[List[Tuple[float, float]]]:
    """Lines where the surface crosses `level`, in grid (column, row) coordinates."""
    c1 = min(w - 1, c1 if c1 is not None else w - 1)
    r1 = min(h - 1, r1 if r1 is not None else h - 1)
    segs = []
    for r in range(max(0, r0), r1):
        for c in range(max(0, c0), c1):
            i = r * w + c
            a, b, cc, d = z[i], z[i + 1], z[i + w + 1], z[i + w]      # tl, tr, br, bl
            idx = (a > level) * 8 + (b > level) * 4 + (cc > level) * 2 + (d > level)
            if idx in (0, 15):
                continue
            t = lambda p, q: 0.5 if p == q else (level - p) / (q - p)  # noqa: E731
            top = (c + t(a, b), r)
            right = (c + 1, r + t(b, cc))
            bottom = (c + t(d, cc), r + 1)
            left = (c, r + t(a, d))
            pairs = {1: [(left, bottom)], 2: [(bottom, right)], 3: [(left, right)], 4: [(top, right)],
                     5: [(left, top), (bottom, right)], 6: [(top, bottom)], 7: [(left, top)], 8: [(left, top)],
                     9: [(top, bottom)], 10: [(left, bottom), (top, right)], 11: [(top, right)], 12: [(left, right)],
                     13: [(bottom, right)], 14: [(left, bottom)]}[idx]
            segs.extend(pairs)
    return _chain(segs)


# ------------------------------------------------------------------ what the farm asks for
class Land:
    """The grid and its flow, kept for the life of the server."""

    def __init__(self, g: Grid):
        self.g = g
        self.dirs, self.acc = flow(g)

    def window(self, bbox: Tuple[float, float, float, float], pad_m: float = 400) -> Tuple[int, int, int, int]:
        g = self.g
        pad = int(pad_m / g.cell_m) + 1
        ca, ra = g.cr(bbox[0], bbox[3])
        cb, rb = g.cr(bbox[2], bbox[1])
        return (max(1, int(ca) - pad), max(1, int(ra) - pad), min(g.w - 2, int(cb) + pad + 1), min(g.h - 2, int(rb) + pad + 1))

    def _ll(self, pts: List[Tuple[float, float]]) -> List[List[float]]:
        return [[round(v, 7) for v in self.g.lonlat(c, r)] for c, r in pts]

    def contours(self, bbox: Tuple[float, float, float, float], every_m: float = 2.0) -> Dict[str, Any]:
        g = self.g
        c0, r0, c1, r1 = self.window(bbox)
        vals = [g.z[r * g.w + c] for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
        lo, hi = math.floor(min(vals) / every_m) * every_m, math.ceil(max(vals) / every_m) * every_m
        feats = []
        lvl = lo
        while lvl <= hi:
            lines = [ln for ln in iso_lines(g.z, g.w, g.h, lvl + 1e-6, c0, r0, c1, r1) if len(ln) > 2]
            if lines:
                major = abs(lvl / (every_m * 5) - round(lvl / (every_m * 5))) < 1e-6
                feats.append({"type": "Feature", "properties": {"elev_m": round(lvl, 1), "major": major},
                              "geometry": {"type": "MultiLineString", "coordinates": [self._ll(ln) for ln in lines]}})
            lvl += every_m
        return {"type": "FeatureCollection", "features": feats, "meta": {"every_m": every_m, "low": lo, "high": hi}}

    def streams(self, bbox: Tuple[float, float, float, float], min_ha: float = STREAM_HA) -> Dict[str, Any]:
        g = self.g
        c0, r0, c1, r1 = self.window(bbox, 800)
        need = max(2, int(min_ha / g.cell_ha))
        w = g.w
        inside = lambda i: c0 <= i % w <= c1 and r0 <= i // w <= r1  # noqa: E731
        ups: Dict[int, int] = {}
        cells = [r * w + c for r in range(r0, r1 + 1) for c in range(c0, c1 + 1) if self.acc[r * w + c] >= need]
        cellset = set(cells)
        for i in cells:
            k = self.dirs[i]
            if k != 255:
                dc, dr = NB[k]
                j = i + dr * w + dc
                ups[j] = ups.get(j, 0) + 1
        feats = []
        for i in cells:
            if ups.get(i, 0) == 1:
                continue                      # not a head or a joining point
            line, j = [i], i
            while True:
                k = self.dirs[j]
                if k == 255:
                    break
                dc, dr = NB[k]
                j = j + dr * w + dc
                if not inside(j) or j not in cellset:
                    break
                line.append(j)
                if ups.get(j, 0) != 1:
                    break
            if len(line) > 1:
                feats.append({"type": "Feature", "properties": {"drains_ha": round(self.acc[line[-1]] * g.cell_ha, 1)},
                              "geometry": {"type": "LineString", "coordinates": self._ll([(x % w, x // w) for x in line])}})
        return {"type": "FeatureCollection", "features": feats, "meta": {"min_ha": min_ha, "cell_m": round(g.cell_m, 1)}}

    def _snap(self, lon: float, lat: float, radius: int = 2) -> int:
        g = self.g
        c, r = g.cr(lon, lat)
        c, r = int(round(c)), int(round(r))
        best = None
        for rr in range(r - radius, r + radius + 1):
            for cc in range(c - radius, c + radius + 1):
                if 0 <= cc < g.w and 0 <= rr < g.h:
                    i = rr * g.w + cc
                    if best is None or self.acc[i] > self.acc[best]:
                        best = i
        if best is None:
            raise ValueError("that spot is outside the land the farm has elevation for")
        return best

    def _upstream(self, starts: Sequence[int]) -> bytearray:
        g = self.g
        w, n = g.w, g.w * g.h
        mask = bytearray(n)
        stack = list(starts)
        for s in starts:
            mask[s] = 1
        while stack:
            i = stack.pop()
            r, c = divmod(i, w)
            for k, (dc, dr) in enumerate(NB):
                cc, rr = c - dc, r - dr            # a neighbour that drains into i points the other way
                if 0 <= cc < w and 0 <= rr < g.h:
                    j = rr * w + cc
                    if not mask[j] and self.dirs[j] == k:
                        mask[j] = 1
                        stack.append(j)
        return mask

    def _outline(self, mask: bytearray) -> List[List[List[float]]]:
        g = self.g
        idx = [i for i in range(len(mask)) if mask[i]]
        rs, cs = [i // g.w for i in idx], [i % g.w for i in idx]
        c0, c1, r0, r1 = max(0, min(cs) - 1), min(g.w - 1, max(cs) + 1), max(0, min(rs) - 1), min(g.h - 1, max(rs) + 1)
        sub_w = c1 - c0 + 1
        z = [float(mask[(r) * g.w + c]) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
        lines = iso_lines(z, sub_w, r1 - r0 + 1, 0.5)
        rings = sorted(lines, key=len, reverse=True)[:1]
        return [self._ll([(c + c0, r + r0) for c, r in ring]) for ring in rings]

    def catchment(self, lon: float, lat: float) -> Dict[str, Any]:
        i = self._snap(lon, lat)
        mask = self._upstream([i])
        cells = sum(mask)
        return {"ha": round(cells * self.g.cell_ha, 2), "elev_m": round(self.g.z[i], 1),
                "outline": {"type": "Polygon", "coordinates": self._outline(mask)} if cells > 2 else None,
                "edge": any(mask[r * self.g.w + c] for r in (0, self.g.h - 1) for c in range(self.g.w))}

    def drains_onto(self, inside: Callable[[float, float], bool], bbox: Tuple[float, float, float, float]) -> Dict[str, Any]:
        """All the land whose water runs onto the farm."""
        g = self.g
        c0, r0, c1, r1 = self.window(bbox, 0)
        farm = [r * g.w + c for r in range(r0, r1 + 1) for c in range(c0, c1 + 1) if inside(*g.lonlat(c, r))]
        if not farm:
            return {"ha": 0, "farm_ha": 0, "outline": None}
        mask = self._upstream(farm)
        total = sum(mask)
        return {"ha": round((total - len(farm)) * g.cell_ha, 2), "farm_ha": round(len(farm) * g.cell_ha, 2),
                "outline": {"type": "Polygon", "coordinates": self._outline(mask)}}

    def level_line(self, lon: float, lat: float, length_m: float = 30.0) -> Dict[str, Any]:
        """A line on contour through the spot, length_m long (half each way)."""
        g = self.g
        level = g.at(lon, lat)
        if level is None:
            raise ValueError("that spot is outside the land the farm has elevation for")
        c, r = g.cr(lon, lat)
        span = int(length_m / g.cell_m) + 6
        lines = iso_lines(g.z, g.w, g.h, level, int(c) - span, int(r) - span, int(c) + span + 1, int(r) + span + 1)
        if not lines:
            raise ValueError("the ground is too flat there to find a level line")
        best = min(lines, key=lambda ln: min((p[0] - c) ** 2 + (p[1] - r) ** 2 for p in ln))
        k = min(range(len(best)), key=lambda j: (best[j][0] - c) ** 2 + (best[j][1] - r) ** 2)
        def walk(step: int) -> List[Tuple[float, float]]:
            out, left, j = [], length_m / 2 / g.cell_m, k
            while 0 <= j + step < len(best) and left > 0:
                a, b = best[j], best[j + step]
                seg = math.hypot(b[0] - a[0], b[1] - a[1])
                if seg >= left:
                    f = left / seg
                    out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
                    break
                out.append(b)
                left -= seg
                j += step
            return out
        pts = list(reversed(walk(-1))) + [(c, r)] + walk(1)
        return {"type": "LineString", "coordinates": self._ll(pts), "elev_m": round(level, 1)}

    def slope_pct(self, lon: float, lat: float) -> Optional[float]:
        g = self.g
        d = g.cell_m
        dx = g.at(*_shift(lon, lat, d, 0))
        wx = g.at(*_shift(lon, lat, -d, 0))
        ny = g.at(*_shift(lon, lat, 0, d))
        sy = g.at(*_shift(lon, lat, 0, -d))
        if None in (dx, wx, ny, sy):
            return None
        return round(100 * math.hypot((dx - wx) / (2 * d), (ny - sy) / (2 * d)), 1)


def _shift(lon: float, lat: float, east_m: float, north_m: float) -> Tuple[float, float]:
    return lon + east_m / (111320 * math.cos(math.radians(lat))), lat + north_m / 110574
