"""The land over time, from Sentinel-2 satellite pictures (2016 to now).

Sentinel-2 is the European Union's Copernicus earth-watching pair of satellites. Its pictures are free, full and open
for any use, commercial included, with the credit line in ATTRIBUTION. Each pixel is 10 m: you see fields, groves,
tanks and how green the land is, not single trees. A new picture comes about every 5 days; clouds hide many of them,
so for each year we keep the clearest one in each season.

The pictures are read from the public copies on the AWS Open Data registry (cloud-optimised GeoTIFFs), found through
Element 84's free Earth Search catalogue. No account or key. Only a small window around the farm is read (by HTTP
range requests), with nothing but the standard library:
- TCI: the ready-made true-colour picture;
- B04 (red) and B08 (near infrared): greenness (NDVI = (nir - red) / (nir + red));
- SCL: ESA's per-pixel classes, to skip cloud, cloud shadow and gaps over the farm.

Everything is kept in the farm's media folder (satellite/): the PNG pictures and index.json, so each scene is read
once."""
import json
import math
import os
import struct
import urllib.request
import zlib
from array import array
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

STAC = "https://earth-search.aws.element84.com/v1/search"
COLLECTION = "sentinel-2-l2a"
ATTRIBUTION = "Contains modified Copernicus Sentinel data (2016 to now), from Earth Search by Element 84 on the AWS Open Data registry"
FIRST_YEAR = 2016
MARGIN_M = 1200            # how much of the surroundings to show around the farm, each side
RES = 10                   # metres a pixel
MAX_CLOUD = 40             # whole-scene cloud % worth looking at
SEASONS = (("dry", "Jan to Mar", (1, 3)), ("after_rains", "Oct to Dec", (10, 12)))
MONTHLY_DAYS = 400         # from a year back onwards, keep one picture a month as well as one a season
TRIES = 3                  # candidates tried per season before giving up on it
CLOUDY = {3, 8, 9, 10}     # SCL: cloud shadow, cloud medium, cloud high, thin cirrus
GREEN = 0.4                # NDVI above which land counts as green cover
USER_AGENT = "FarmStories/1 (farm planning)"

GetJSON = Callable[[str, Optional[Dict[str, Any]]], Dict[str, Any]]
GetRange = Callable[[str, int, int], bytes]


def http_json(url: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def http_range(url: str, start: int, end: int) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": "bytes=%d-%d" % (start, end)})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


# ------------------------------------------------------------------ UTM (WGS 84), forward only
def utm(lon: float, lat: float, zone: int, south: bool = False) -> Tuple[float, float]:
    a, f, k0 = 6378137.0, 1 / 298.257223563, 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    p, l = math.radians(lat), math.radians(lon)
    l0 = math.radians((zone - 1) * 6 - 180 + 3)
    s, c, t = math.sin(p), math.cos(p), math.tan(p)
    N = a / math.sqrt(1 - e2 * s * s)
    T, C, A = t * t, ep2 * c * c, c * (l - l0)
    M = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * p
             - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * math.sin(2 * p)
             + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * math.sin(4 * p)
             - (35 * e2 ** 3 / 3072) * math.sin(6 * p))
    x = k0 * N * (A + (1 - T + C) * A ** 3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * A ** 5 / 120) + 500000
    y = k0 * (M + N * t * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A ** 4 / 24
                           + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * A ** 6 / 720))
    return x, (y + 10000000 if south else y)


def utm_inverse(x: float, y: float, zone: int, south: bool = False) -> Tuple[float, float]:
    """UTM metres back to (longitude, latitude): to place a kept picture on the map by its corners."""
    a, f, k0 = 6378137.0, 1 / 298.257223563, 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    x -= 500000.0
    if south:
        y -= 10000000.0
    mu = y / k0 / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    s1, c1, t1 = math.sin(p1), math.cos(p1), math.tan(p1)
    N1 = a / math.sqrt(1 - e2 * s1 * s1)
    T1, C1 = t1 * t1, ep2 * c1 * c1
    R1 = a * (1 - e2) / (1 - e2 * s1 * s1) ** 1.5
    D = x / (N1 * k0)
    lat = p1 - (N1 * t1 / R1) * (D * D / 2 - (5 + 3 * T1 + 10 * C1 - 4 * C1 * C1 - 9 * ep2) * D ** 4 / 24
                                 + (61 + 90 * T1 + 298 * C1 + 45 * T1 * T1 - 252 * ep2 - 3 * C1 * C1) * D ** 6 / 720)
    lon = (D - (1 + 2 * T1 + C1) * D ** 3 / 6 + (5 - 2 * C1 + 28 * T1 - 3 * C1 * C1 + 8 * ep2 + 24 * T1 * T1) * D ** 5 / 120) / c1
    return math.degrees(math.radians((zone - 1) * 6 - 180 + 3) + lon), math.degrees(lat)


def corners(win: Optional[Dict[str, Any]]) -> Optional[List[List[float]]]:
    """The picture's corners as [lon, lat]: top left, top right, bottom right, bottom left (as the map wants them)."""
    if not win:
        return None
    zone, south = epsg_zone(win["epsg"])
    x0, y0, x1, y1 = win["x0"], win["y0"], win["x0"] + win["w"] * win["res"], win["y0"] - win["h"] * win["res"]
    return [[round(v, 7) for v in utm_inverse(x, y, zone, south)] for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]


def epsg_zone(epsg: int) -> Tuple[int, bool]:
    if 32601 <= epsg <= 32660:
        return epsg - 32600, False
    if 32701 <= epsg <= 32760:
        return epsg - 32700, True
    raise ValueError("not a UTM grid: EPSG %s" % epsg)


# ------------------------------------------------------------------ cloud-optimised GeoTIFF, just enough
class Cog:
    """A tiled, deflate-compressed GeoTIFF read over HTTP, one window at a time."""

    def __init__(self, url: str, get: GetRange):
        self.url, self.get = url, get
        head = get(url, 0, 65535)
        self.head = head
        e = "<" if head[:2] == b"II" else ">"
        self.e = e
        if struct.unpack(e + "H", head[2:4])[0] != 42:
            raise ValueError("BigTIFF is not handled")
        off = struct.unpack(e + "I", head[4:8])[0]
        n = struct.unpack(e + "H", self._bytes(off, 2))[0]
        raw = self._bytes(off + 2, n * 12)
        tags: Dict[int, List[int]] = {}
        for i in range(n):
            tag, typ, count = struct.unpack(e + "HHI", raw[i * 12:i * 12 + 8])
            size = {1: 1, 3: 2, 4: 4, 16: 8}.get(typ)
            if not size or tag not in (256, 257, 258, 259, 277, 284, 317, 322, 323, 324, 325, 339):
                continue
            body = raw[i * 12 + 8:i * 12 + 12]
            if size * count > 4:
                body = self._bytes(struct.unpack(e + "I", body)[0], size * count)
            fmt = {1: "B", 3: "H", 4: "I", 16: "Q"}[typ]
            tags[tag] = list(struct.unpack(e + fmt * count, body[:size * count]))
        self.width, self.height = tags[256][0], tags[257][0]
        self.bits = tags[258][0]
        self.spp = tags.get(277, [1])[0]
        if tags.get(259, [1])[0] not in (8, 32946):
            raise ValueError("only deflate-compressed pictures are handled")
        if tags.get(284, [1])[0] != 1 or self.bits not in (8, 16):
            raise ValueError("unexpected picture layout")
        self.predictor = tags.get(317, [1])[0]
        self.tw, self.th = tags[322][0], tags[323][0]
        self.offsets, self.counts = tags[324], tags[325]
        self.across = (self.width + self.tw - 1) // self.tw

    def _bytes(self, start: int, n: int) -> bytes:
        if start + n <= len(self.head):
            return self.head[start:start + n]
        return self.get(self.url, start, start + n - 1)

    def window(self, col0: int, row0: int, w: int, h: int) -> List[array]:
        """Rows of the window, each an array of w * spp values (0 outside the picture)."""
        typ = "B" if self.bits == 8 else "H"
        mask = 0xFF if self.bits == 8 else 0xFFFF
        spp = self.spp
        out = [array(typ, bytes(w * spp * (self.bits // 8))) for _ in range(h)]
        for ty in range(max(0, row0 // self.th), min((self.height - 1) // self.th, (row0 + h - 1) // self.th) + 1):
            for tx in range(max(0, col0 // self.tw), min((self.width - 1) // self.tw, (col0 + w - 1) // self.tw) + 1):
                i = ty * self.across + tx
                if not self.counts[i]:
                    continue
                tile = array(typ, zlib.decompress(self.get(self.url, self.offsets[i], self.offsets[i] + self.counts[i] - 1)))
                if typ == "H" and (self.e == ">") != (struct.pack("=H", 1) == b"\x00\x01"):
                    tile.byteswap()
                r_lo, r_hi = max(row0, ty * self.th), min(row0 + h, (ty + 1) * self.th)
                c_lo, c_hi = max(col0, tx * self.tw), min(col0 + w, (tx + 1) * self.tw)
                for r in range(r_lo, r_hi):
                    base = (r - ty * self.th) * self.tw * spp
                    end = (c_hi - tx * self.tw) * spp
                    row = tile[base:base + end]
                    if self.predictor == 2:
                        for k in range(spp, end):
                            row[k] = (row[k] + row[k - spp]) & mask
                    a = (c_lo - tx * self.tw) * spp
                    out[r - row0][(c_lo - col0) * spp:(c_hi - col0) * spp] = row[a:end]
        return out


# ------------------------------------------------------------------ PNG writer
def png(w: int, h: int, rgb_rows: Sequence[bytes]) -> bytes:
    def chunk(t: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + t + body + struct.pack(">I", zlib.crc32(t + body) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(r) for r in rgb_rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


RAMP = ((-0.1, (150, 110, 70)), (0.15, (205, 180, 120)), (0.3, (220, 215, 120)), (0.45, (140, 190, 90)),
        (0.6, (60, 150, 60)), (0.8, (20, 90, 40)))


def ramp(v: float) -> Tuple[int, int, int]:
    if v <= RAMP[0][0]:
        return RAMP[0][1]
    for (a, ca), (b, cb) in zip(RAMP, RAMP[1:]):
        if v <= b:
            t = (v - a) / (b - a)
            return tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))  # type: ignore[return-value]
    return RAMP[-1][1]


# ------------------------------------------------------------------ the farm's outline
def outline(con: Any) -> List[List[Tuple[float, float]]]:
    """Outer rings of the farm: its land boundary if drawn, else its plots, else everything mapped."""
    from .gpkg import blob_to_geojson
    for layers in (("land",), ("plot",), ("grove", "water", "building", "compost", "road", "bed")):
        q = "SELECT geom FROM areas WHERE deleted_at IS NULL AND layer IN (%s)" % ",".join("?" * len(layers))
        rings: List[List[Tuple[float, float]]] = []
        for (b,) in con.execute(q, layers):
            g = blob_to_geojson(b)
            if not g:
                continue
            for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []):
                rings.append([(float(p[0]), float(p[1])) for p in poly[0]])
        if rings:
            return rings
    return []


def _inside(x: float, y: float, ring: Sequence[Tuple[float, float]]) -> bool:
    hit = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


# ------------------------------------------------------------------ choosing scenes
def _epsg(item: Dict[str, Any]) -> int:
    p = item["properties"]
    if p.get("proj:epsg"):
        return int(p["proj:epsg"])
    return int(str(p.get("proj:code", "")).split(":")[-1])


def search(lon: float, lat: float, start: str, end: str, get: GetJSON = http_json) -> List[Dict[str, Any]]:
    body: Optional[Dict[str, Any]] = {
        "collections": [COLLECTION], "intersects": {"type": "Point", "coordinates": [lon, lat]},
        "datetime": "%sT00:00:00Z/%sT23:59:59Z" % (start, end), "query": {"eo:cloud_cover": {"lt": MAX_CLOUD}}, "limit": 200}
    items: List[Dict[str, Any]] = []
    url = STAC
    for _ in range(40):
        page = get(url, body)
        items += page.get("features") or []
        nxt = next((l for l in page.get("links") or [] if l.get("rel") == "next"), None)
        if not nxt or not page.get("features"):
            break
        url, body = nxt["href"], (nxt.get("body") or None)
        if nxt.get("merge") and body is not None:
            pass
    return items


def _window_for(item: Dict[str, Any], rings: List[List[Tuple[float, float]]]) -> Optional[Dict[str, Any]]:
    """The 10 m pixel window (in this scene's grid) around the farm, or None if the farm is not wholly in it."""
    epsg = _epsg(item)
    zone, south = epsg_zone(epsg)
    pts = [utm(x, y, zone, south) for r in rings for x, y in r]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    a = item["assets"]["red"]
    t, shape = a["proj:transform"], a["proj:shape"]
    x0, y0 = t[2], t[5]
    col0 = int(math.floor((min(xs) - MARGIN_M - x0) / RES))
    row0 = int(math.floor((y0 - max(ys) - MARGIN_M) / RES))
    col1 = int(math.ceil((max(xs) + MARGIN_M - x0) / RES))
    row1 = int(math.ceil((y0 - min(ys) + MARGIN_M) / RES))
    if col0 < 0 or row0 < 0 or col1 > shape[1] or row1 > shape[0]:
        return None
    return {"epsg": epsg, "grid": item["properties"].get("grid:code") or item["id"].split("_")[1],
            "x0": x0 + col0 * RES, "y0": y0 - row0 * RES, "col0": col0, "row0": row0,
            "w": col1 - col0, "h": row1 - row0, "res": RES}


def season_of(d: date) -> Optional[str]:
    for key, _, (m0, m1) in SEASONS:
        if m0 <= d.month <= m1:
            return key
    return None


# ------------------------------------------------------------------ one scene
def read_scene(item: Dict[str, Any], win: Dict[str, Any], rings_px: List[List[Tuple[float, float]]],
               get: GetRange = http_range) -> Optional[Dict[str, Any]]:
    """Reads the window; None if cloud, shadow or a gap covers more than 5% of the farm."""
    w, h, c0, r0 = win["w"], win["h"], win["col0"], win["row0"]
    A = item["assets"]
    scl = Cog(A["scl"]["href"], get).window(c0 // 2, r0 // 2, (c0 + w - 1) // 2 - c0 // 2 + 1, (r0 + h - 1) // 2 - r0 // 2 + 1)
    farm = [[any(_inside(c + 0.5, r + 0.5, ring) for ring in rings_px) for c in range(w)] for r in range(h)]
    n_farm = sum(map(sum, farm)) or 1
    bad = sum(1 for r in range(h) for c in range(w) if farm[r][c]
              and scl[(r0 + r) // 2 - r0 // 2][(c0 + c) // 2 - c0 // 2] in CLOUDY | {0})
    if bad > 0.05 * n_farm:
        return None
    band = lambda k: (A[k].get("raster:bands") or [{}])[0]  # noqa: E731
    sr, orr = band("red").get("scale", 1e-4), band("red").get("offset", 0.0)
    sn, on = band("nir").get("scale", 1e-4), band("nir").get("offset", 0.0)
    red = Cog(A["red"]["href"], get).window(c0, r0, w, h)
    nir = Cog(A["nir"]["href"], get).window(c0, r0, w, h)
    # Since 2022 ESA adds 1000 to every value (the offset). Earth Search has taken it off some scenes already, and its
    # labels do not always say which; real land is never that dark in red, so values under 1000 mean it is gone.
    if orr or on:
        low = sorted(v for row in red for v in row if v)[:max(1, w * h // 100)]
        if low and low[-1] < 1000:
            orr = on = 0.0
    tci = Cog(A["visual"]["href"], get).window(c0, r0, w, h)
    sums = {"farm": [0.0, 0, 0], "around": [0.0, 0, 0]}     # NDVI total, pixels, green pixels
    ndvi_rows, gaps = [], 0
    for r in range(h):
        line = bytearray()
        for c in range(w):
            dr, dn = red[r][c], nir[r][c]
            s = scl[(r0 + r) // 2 - r0 // 2][(c0 + c) // 2 - c0 // 2]
            if not dr or not dn or s == 0:
                gaps += 1
                line += b"\xdd\xdd\xdd"
                continue
            R, N = dr * sr + orr, dn * sn + on
            v = (N - R) / (N + R) if N + R > 0 else 0.0
            line += bytes(ramp(v))
            if s in CLOUDY:
                continue
            k = sums["farm" if farm[r][c] else "around"]
            k[0] += v
            k[1] += 1
            k[2] += v > GREEN
        ndvi_rows.append(line)
    if gaps > 0.02 * w * h:
        return None
    avg = lambda k: round(sums[k][0] / sums[k][1], 3) if sums[k][1] else None  # noqa: E731
    share = lambda k: round(100 * sums[k][2] / sums[k][1]) if sums[k][1] else None  # noqa: E731
    return {"ndvi": avg("farm"), "ndvi_around": avg("around"), "green": share("farm"), "green_around": share("around"),
            "picture": png(w, h, [bytes(t) for t in tci]), "greenness": png(w, h, ndvi_rows)}


# ------------------------------------------------------------------ keeping the set up to date
def load_index(folder: str) -> Dict[str, Any]:
    try:
        with open(os.path.join(folder, "index.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_index(folder: str, idx: Dict[str, Any]) -> None:
    tmp = os.path.join(folder, "index.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1)
    os.replace(tmp, os.path.join(folder, "index.json"))


def update(rings: List[List[Tuple[float, float]]], folder: str, today: Optional[date] = None,
           get_json: GetJSON = http_json, get_range: GetRange = http_range,
           progress: Callable[[str], None] = lambda s: None) -> Dict[str, Any]:
    """Finds the clearest scene for each season of each year, and for each month of the last year onwards, and reads any
    not yet kept. Kept pictures are never replaced or removed, so the set stays usable offline even if the service goes."""
    if not rings:
        raise ValueError("draw the farm's boundary or plots on the map first, so the satellite knows where to look")
    today = today or date.today()
    os.makedirs(folder, exist_ok=True)
    lon = sum(x for r in rings for x, _ in r) / sum(len(r) for r in rings)
    lat = sum(y for r in rings for _, y in r) / sum(len(r) for r in rings)
    progress("Looking up pictures since %d" % FIRST_YEAR)
    items = search(lon, lat, "%d-01-01" % FIRST_YEAR, today.isoformat(), get_json)
    # One grid for every picture, so they line up: the one (holding the whole window) with most scenes.
    wins: Dict[str, Dict[str, Any]] = {}
    count: Dict[str, int] = {}
    for it in items:
        try:
            w = _window_for(it, rings)
        except (KeyError, ValueError, IndexError):
            continue
        if w:
            key = "%s:%s" % (w["grid"], w["epsg"])
            wins.setdefault(key, w)
            count[key] = count.get(key, 0) + 1
            it["_grid"] = key
    if not count:
        raise ValueError("no Sentinel-2 pictures cover the whole farm and its surroundings")
    idx = load_index(folder)
    old = idx.get("window") or {}
    key = "%s:%s" % (old.get("grid"), old.get("epsg"))
    if key in wins and all(wins[key][k] == old[k] for k in ("x0", "y0", "w", "h")):
        pass                            # keep the grid the kept pictures are on
    else:
        key = max(count, key=lambda k: count[k])
    win = wins[key]
    sig = {k: win[k] for k in ("epsg", "grid", "x0", "y0", "w", "h", "res")}
    zone, south = epsg_zone(win["epsg"])
    rings_px = [[((utm(x, y, zone, south)[0] - win["x0"]) / RES, (win["y0"] - utm(x, y, zone, south)[1]) / RES) for x, y in r]
                for r in rings]
    if idx.get("scenes") and idx.get("window") != sig:
        # The farm grew past the old window: the old set is kept as it was (files and its own index), a new one starts.
        os.replace(os.path.join(folder, "index.json"), os.path.join(folder, "index-until-%s.json" % today.isoformat()))
        idx = {}
    idx.setdefault("scenes", [])
    idx["window"] = sig
    idx["outline"] = [[[round(x, 2), round(y, 2)] for x, y in r] for r in rings_px]
    have = {s["key"] for s in idx["scenes"]}
    tried = set(idx.get("tried") or [])
    mine = sorted((it for it in items if it.get("_grid") == key), key=lambda it: it["properties"].get("eo:cloud_cover", 100))
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for it in mine:
        d = datetime.fromisoformat(it["properties"]["datetime"].replace("Z", "+00:00")).date()
        it["_date"] = d
        s = season_of(d)
        if s:
            groups.setdefault("%d-%s" % (d.year, s), []).append(it)
        if (today - d).days <= MONTHLY_DAYS:     # recent months: one clear picture a month, kept for good
            groups.setdefault("m-%04d-%02d" % (d.year, d.month), []).append(it)
    todo = [k for k in sorted(groups) if k not in have]
    added = 0
    for n, gk in enumerate(todo):
        for it in groups[gk][:TRIES]:
            if any(s["id"] == it["id"] for s in idx["scenes"]):
                break                   # the same scene already kept for its season
            if it["id"] in tried:
                continue
            progress("Reading %s (%d of %d)" % (it["_date"].isoformat(), n + 1, len(todo)))
            try:
                got = read_scene(it, win, rings_px, get_range)
            except (OSError, ValueError, KeyError, zlib.error) as ex:
                progress("Skipped %s: %s" % (it["id"], ex))
                continue
            tried.add(it["id"])
            if not got:
                continue
            ds = it["_date"].isoformat()
            for kind in ("picture", "greenness"):
                with open(os.path.join(folder, "%s-%s.png" % (kind, ds)), "wb") as f:
                    f.write(got.pop(kind))
            idx["scenes"].append({"key": gk, "date": ds, "id": it["id"], "season": season_of(it["_date"]), "monthly": gk.startswith("m-"),
                                  "cloud": round(it["properties"].get("eo:cloud_cover", 0), 1), **got,
                                  "picture": "picture-%s.png" % ds, "greenness": "greenness-%s.png" % ds})
            idx["scenes"].sort(key=lambda s: s["date"])
            idx["tried"] = sorted(tried)
            _save_index(folder, idx)
            added += 1
            break
    idx["tried"] = sorted(tried)
    idx["checked"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _save_index(folder, idx)
    return {"added": added, "scenes": len(idx["scenes"])}


def summary(folder: str) -> Dict[str, Any]:
    """What the app shows: the scenes kept, the farm's outline on them, and the greenness trend in words."""
    idx = load_index(folder)
    scenes = idx.get("scenes") or []
    out: Dict[str, Any] = {"scenes": [{k: v for k, v in s.items() if k != "id"} | {"scene": s["id"]} for s in scenes],
                           "window": idx.get("window"), "corners": corners(idx.get("window")),
                           "outline": idx.get("outline") or [], "checked": idx.get("checked"),
                           "attribution": ATTRIBUTION, "seasons": {k: label for k, label, _ in SEASONS}, "findings": []}
    for key, label, _ in SEASONS:
        ss = [s for s in scenes if s["key"].endswith("-" + key) and s.get("green") is not None and s.get("green_around") is not None]
        if len(ss) < 2:
            continue
        n = min(3, len(ss) // 2)                     # first and last few years, so one odd picture does not decide it
        early, late = ss[:n], ss[-n:]
        mean = lambda xs, k: round(sum(x[k] for x in xs) / len(xs))  # noqa: E731
        f0, f1, a0, a1 = mean(early, "green"), mean(late, "green"), mean(early, "green_around"), mean(late, "green_around")
        years = lambda xs: xs[0]["date"][:4] if len(xs) == 1 else "%s to %s" % (xs[0]["date"][:4], xs[-1]["date"][:4])  # noqa: E731
        gap0, gap1 = f0 - a0, f1 - a1
        now = ("The farm is now greener than the land around it." if gap1 > 5 else
               "The farm is now less green than the land around it." if gap1 < -5 else
               "The farm is now about as green as the land around it.")
        trend = (" It has gained on its surroundings." if gap1 - gap0 > 5 else
                 " It has fallen behind its surroundings." if gap1 - gap0 < -5 else "")
        out["findings"].append({
            "season": label, "first": years(early), "last": years(late), "green_from": f0, "green_to": f1,
            "around_from": a0, "around_to": a1,
            "text": "%s: green cover on the farm averaged %d%% in %s and %d%% in %s; the land around it, %d%% and %d%%. %s%s" % (
                label, f0, years(early), f1, years(late), a0, a1, now, trend)})
    return out
