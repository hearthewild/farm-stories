"""What the soil is likely to be where the farm is, from ISRIC SoilGrids 2.0 (CC BY 4.0), for farms with no soil test.

SoilGrids is a world map of soil made by ISRIC - World Soil Information from about 240 000 soil profiles and satellite
and climate layers, in 250 m cells. It is a model, not a test of the farm: it is often off by half a pH unit or more
on a single farm, which is why each value is kept with SoilGrids' own 5 % to 95 % range and every page that uses it
says it is an estimate.

What is asked for: a square of about 1 km around the farm's middle rounded to 0.01° (as the weather services get),
never the exact place, with a plain app User-Agent that names no person. The answer is kept in farm_meta
"soil_estimate" and fetched again only when the farm moves (location.PLACE_CACHES) or when asked to.

SoilGrids' quick REST lookup (rest.isric.org) has been unreliable, so the values are read from its map service (WCS at
maps.isric.org), which answers with a small GeoTIFF. The GeoTIFF is read here with the standard library alone.

Values, for the top 30 cm (0-5, 5-15 and 15-30 cm, weighted by thickness):
- ph: pH in water; oc_pct: organic carbon, %; n_total: total nitrogen, g/kg (NOT the "available N" labs print);
  clay, sand, silt: %; cec: cation exchange capacity, cmol(+)/kg. SoilGrids has no phosphorus or potash.
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import sqlite3
import struct
import time
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional, Tuple

from .sightings import farm_centre

UA = "FarmStories/0.1 (farm records app; https://hearthewild.org)"
WCS = "https://maps.isric.org/mapserv?map=/map/%s.map"
DEPTHS = (("0-5cm", 5), ("5-15cm", 10), ("15-30cm", 15))
# key: (SoilGrids name, divide by to get the unit, label, unit)
PROPS = {
    "ph": ("phh2o", 10.0, "pH", ""),
    "oc_pct": ("soc", 100.0, "Organic carbon", "%"),
    "n_total": ("nitrogen", 100.0, "Total nitrogen", "g/kg"),
    "clay": ("clay", 10.0, "Clay", "%"),
    "sand": ("sand", 10.0, "Sand", "%"),
    "cec": ("cec", 10.0, "Nutrient holding (CEC)", "cmol/kg"),
}
RANGED = ("ph", "oc_pct", "n_total", "cec")     # these also get SoilGrids' 5 % and 95 % values (at 5-15 cm)
HALF = 0.005                                     # half the square's side, in degrees
SOURCE = {"name": "ISRIC SoilGrids 2.0", "licence": "CC BY 4.0", "url": "https://soilgrids.org",
          "credit": "Soil estimate: ISRIC - World Soil Information, SoilGrids 2.0 (CC BY 4.0)"}

Fetch = Callable[[str], bytes]
# What the farmer reads. The app calls SoilGrids "the public soil map".
NO_PLACE = "The farm has no location yet. Set it in Settings › Location, or draw the farm on the map."
UNREACHABLE = "The public soil map could not be reached. Check this computer is online and try again."
DEADLINE_S = 240                                 # the whole estimate, all 26 small maps: 4 minutes at most
SLOW = ("The public soil map took more than 4 minutes to answer, so it was stopped. Try again later, or on a faster "
        "connection.")
NO_SOIL = "The public soil map has no soil here: water, rock or town."


class TooSlow(TimeoutError):
    """The whole estimate passed its deadline (not one request's own socket timeout, which is "could not be reached")."""


def http_bytes(url: str, tries: int = 2) -> bytes:
    """The map service is sometimes slow: one more try after a timeout."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except OSError:
            if i == tries - 1:
                raise
    raise OSError("unreachable")


# ------------------------------------------------------------------ a small GeoTIFF reader
def read_tiff(b: bytes) -> List[List[Optional[float]]]:
    """The pixels of a single-band GeoTIFF as rows (None where there is no data). Handles what SoilGrids sends:
    strips or tiles, no compression or deflate, horizontal predictor, 8/16/32-bit integers or 32-bit floats."""
    if b[:2] == b"II":
        e = "<"
    elif b[:2] == b"MM":
        e = ">"
    else:
        raise ValueError("not a TIFF")
    if struct.unpack(e + "H", b[2:4])[0] != 42:
        raise ValueError("not a classic TIFF")
    off = struct.unpack(e + "I", b[4:8])[0]
    n = struct.unpack(e + "H", b[off:off + 2])[0]
    size = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 16: 8}
    code = {1: "B", 3: "H", 4: "I", 6: "b", 8: "h", 9: "i", 11: "f", 12: "d", 16: "Q"}
    tags: Dict[int, Any] = {}
    for i in range(n):
        p = off + 2 + 12 * i
        tag, typ, count = struct.unpack(e + "HHI", b[p:p + 8])
        nbytes = size.get(typ, 1) * count
        at = p + 8 if nbytes <= 4 else struct.unpack(e + "I", b[p + 8:p + 12])[0]
        if typ == 2:
            tags[tag] = b[at:at + count].rstrip(b"\0").decode("latin-1")
        elif typ in code:
            vals = struct.unpack(e + code[typ] * count, b[at:at + nbytes])
            tags[tag] = vals[0] if count == 1 else list(vals)
    w, h = tags[256], tags[257]
    bits = tags.get(258, 8)
    bits = bits[0] if isinstance(bits, list) else bits
    fmt = tags.get(339, 1)
    fmt = fmt[0] if isinstance(fmt, list) else fmt
    comp, pred = tags.get(259, 1), tags.get(317, 1)
    if comp not in (1, 8, 32946):
        raise ValueError("unsupported TIFF compression %s" % comp)
    if tags.get(277, 1) != 1:
        raise ValueError("only single-band GeoTIFFs")
    ch = {(1, 8): "B", (2, 8): "b", (1, 16): "H", (2, 16): "h", (1, 32): "I", (2, 32): "i", (3, 32): "f"}[(fmt, bits)]
    bpp = bits // 8
    nodata = None
    if 42113 in tags:
        try:
            nodata = float(tags[42113])
        except ValueError:
            pass

    def chunk(o: int, c: int, cw: int, chh: int) -> List[List[Any]]:
        raw = b[o:o + c]
        if comp != 1:
            raw = zlib.decompress(raw)
        vals = list(struct.unpack(e + ch * (len(raw) // bpp), raw[:len(raw) // bpp * bpp]))
        rows = [vals[r * cw:(r + 1) * cw] for r in range(chh)]
        if pred == 2:
            mask = (1 << bits) - 1
            for row in rows:
                for x in range(1, len(row)):
                    v = (row[x] + row[x - 1]) & mask
                    if ch.islower() and v >= 1 << (bits - 1):  # signed
                        v -= 1 << bits
                    row[x] = v
        return rows

    grid: List[List[Any]] = [[None] * w for _ in range(h)]
    if 322 in tags:
        tw, th = tags[322], tags[323]
        offs, counts = tags[324], tags[325]
        offs = offs if isinstance(offs, list) else [offs]
        counts = counts if isinstance(counts, list) else [counts]
        across = (w + tw - 1) // tw
        for i, (o, c) in enumerate(zip(offs, counts)):
            ty, tx = divmod(i, across)
            rows = chunk(o, c, tw, th)
            for r in range(th):
                y = ty * th + r
                if y >= h:
                    break
                for x in range(tw):
                    if tx * tw + x < w and r < len(rows) and x < len(rows[r]):
                        grid[y][tx * tw + x] = rows[r][x]
    else:
        rps = tags.get(278, h)
        offs, counts = tags[273], tags[279]
        offs = offs if isinstance(offs, list) else [offs]
        counts = counts if isinstance(counts, list) else [counts]
        for i, (o, c) in enumerate(zip(offs, counts)):
            rows = chunk(o, c, w, min(rps, h - i * rps))
            for r, row in enumerate(rows):
                grid[i * rps + r] = row[:w]
    bad = {nodata, -32768, -32767} if nodata is not None else {-32768, -32767}
    return [[None if v is None or v in bad else float(v) for v in row] for row in grid]


def _median(xs: List[float]) -> Optional[float]:
    xs = sorted(xs)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


# ------------------------------------------------------------------ asking SoilGrids
def place(con: sqlite3.Connection) -> Optional[Dict[str, float]]:
    """The farm's middle, rounded to 0.01° (about a kilometre): all that is ever sent."""
    c = farm_centre(con)
    return {"lat": round(c[1], 2), "lon": round(c[0], 2)} if c else None


def coverage_url(prop: str, depth: str, stat: str, p: Dict[str, float]) -> str:
    q = [("SERVICE", "WCS"), ("VERSION", "2.0.1"), ("REQUEST", "GetCoverage"),
         ("COVERAGEID", "%s_%s_%s" % (prop, depth, stat)), ("FORMAT", "image/tiff"),
         ("SUBSET", "long(%.3f,%.3f)" % (p["lon"] - HALF, p["lon"] + HALF)),
         ("SUBSET", "lat(%.3f,%.3f)" % (p["lat"] - HALF, p["lat"] + HALF)),
         ("SUBSETTINGCRS", "http://www.opengis.net/def/crs/EPSG/0/4326"),
         ("OUTPUTCRS", "http://www.opengis.net/def/crs/EPSG/0/4326")]
    return WCS % prop + "&" + urllib.parse.urlencode(q)


def _cell(fetch: Fetch, prop: str, depth: str, stat: str, p: Dict[str, float]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(median, least, most) of the square's cells, in SoilGrids' own units."""
    px = [v for row in read_tiff(fetch(coverage_url(prop, depth, stat, p))) for v in row if v is not None and v > 0]
    if not px:
        return None, None, None
    return _median(px), min(px), max(px)


def estimate(p: Dict[str, float], fetch: Fetch = http_bytes, workers: int = 2,
             deadline_s: float = DEADLINE_S) -> Dict[str, Any]:
    """SoilGrids' estimate for the top 30 cm around the place. Raises TooSlow(SLOW) once `deadline_s` has passed:
    each request may take 90 s and try again, so without a limit a slow line could keep the farmer waiting far longer
    than anyone would (and than the computer copy forwards a request)."""
    jobs = [(k, d, "mean") for k in PROPS for d, _ in DEPTHS] + [(k, "5-15cm", q) for k in RANGED for q in ("Q0.05", "Q0.95")]
    end = time.monotonic() + deadline_s

    def one(j: Tuple[str, str, str]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        if time.monotonic() > end:                   # waited in the queue past the deadline: don't start it
            raise TooSlow(SLOW)
        try:
            return _cell(fetch, PROPS[j[0]][0], j[1], j[2], p)
        except TimeoutError as err:                 # one request's own socket timeout: the map could not be reached
            raise OSError("timed out") from err

    ex = ThreadPoolExecutor(max_workers=workers)
    try:
        futs = [ex.submit(one, j) for j in jobs]
        try:
            got = {j: f.result(timeout=max(0.0, end - time.monotonic())) for j, f in zip(jobs, futs)}
        except concurrent.futures.TimeoutError:   # waited until the deadline (or a job saw it passed)
            raise TooSlow(SLOW) from None
    finally:
        ex.shutdown(wait=False, cancel_futures=True)  # a request still running finishes on its own; it is not waited for
    values: Dict[str, Any] = {}
    for k, (name, div, label, unit) in PROPS.items():
        parts = [(got[(k, d, "mean")][0], thick) for d, thick in DEPTHS if got[(k, d, "mean")][0] is not None]
        if not parts:
            continue
        v = sum(x * t for x, t in parts) / sum(t for _, t in parts) / div
        lo_cells = [got[(k, d, "mean")][1] for d, _ in DEPTHS if got[(k, d, "mean")][1] is not None]
        hi_cells = [got[(k, d, "mean")][2] for d, _ in DEPTHS if got[(k, d, "mean")][2] is not None]
        item = {"key": k, "label": label, "unit": unit, "value": round(v, 2),
                "square": [round(min(lo_cells) / div, 2), round(max(hi_cells) / div, 2)]}
        if k in RANGED:
            lo, hi = got[(k, "5-15cm", "Q0.05")][0], got[(k, "5-15cm", "Q0.95")][0]
            if lo is not None and hi is not None:
                item["range90"] = [round(lo / div, 2), round(hi / div, 2)]
        values[k] = item
    if "clay" in values and "sand" in values:
        silt = max(0.0, 100 - values["clay"]["value"] - values["sand"]["value"])
        values["silt"] = {"key": "silt", "label": "Silt", "unit": "%", "value": round(silt, 1)}
    return {"values": values, "texture": texture(values.get("sand", {}).get("value"), values.get("clay", {}).get("value"))}


def texture(sand: Optional[float], clay: Optional[float]) -> Optional[str]:
    """The texture group crop needs speak in: sandy, loamy or clayey (from the USDA texture triangle, grouped)."""
    if sand is None or clay is None:
        return None
    if clay >= 40 or (clay >= 35 and sand < 45):
        return "clayey"
    if sand >= 70 and clay < 15:
        return "sandy"
    return "loamy"


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def kept(con: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    """The kept estimate, if it is for where the farm is now."""
    try:
        e = json.loads(_meta(con, "soil_estimate") or "null")
    except ValueError:
        return None
    return e if e and e.get("place") == place(con) else None


def save(con: sqlite3.Connection, p: Dict[str, float], e: Dict[str, Any],
         now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """Keep an estimate fetched for place p (fetched outside the farm file's lock: it can take half a minute)."""
    if not e.get("values"):
        raise ValueError(NO_SOIL)
    e = dict(e, place=p, fetched_at=(now or dt.datetime.now(dt.timezone.utc)).isoformat(), source=SOURCE)
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('soil_estimate', ?)", (json.dumps(e),))
    con.commit()
    return e
