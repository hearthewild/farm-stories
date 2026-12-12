"""Karnataka only: a survey number's outline from K-GIS, the Government of Karnataka's map service (KSRSAC).

K-GIS documents these Web API services for outside developers (https://kgis.ksrsac.in/kgis/webapi.aspx), with no
key. Its policy: free, not for commercial use by anyone, and not for legal purposes. Farm Stories is free and uses
it only for a farmer's own records, and never passes the data on (docs/LAND-RECORDS.md).

What leaves this computer, and only when the farmer presses the button that says so: the farm's place (to find its
village) and the survey number typed. Three calls:
  1. getlocationdetails?coordinates=lat,lon&type=dd    -> the village (and its LGD code); "202" outside Karnataka
  2. kgisadminhierarchy?code=<LGD>&type=lgd           -> K-GIS's own village id
  3. geomForSurveyNum/<village id>/<survey no>/DD      -> the outline, as WKT ("204": none)
The outline comes back in UTM zone 43 North (metres) even when asked for degrees; both are read. K-GIS keeps whole
survey numbers only, not subdivisions (hissa): "123/4A" gives all of 123, which the farmer can split on the map.
"""
from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from .shapes import clean_geometry, measure

BASE = "https://kgis.ksrsac.in:9000/genericwebservices/ws/"
UA = "FarmStories/0.9 (farm records app; https://github.com/hearthewild/farm-stories)"
TIMEOUT_S = 25
# Karnataka, a little wide: a place outside this box is never sent
BOX = (73.9, 11.4, 78.8, 18.6)   # west, south, east, north


class KgisError(Exception):
    """In plain words for the farmer. `reach`: K-GIS couldn't be reached (not the farmer's mistake)."""

    def __init__(self, msg: str, reach: bool = False) -> None:
        super().__init__(msg)
        self.reach = reach


def utm43n_to_lonlat(e: float, n: float) -> Tuple[float, float]:
    """UTM zone 43 North (WGS 84) to longitude and latitude."""
    return utm_to_lonlat(e, n, 43)


def utm_to_lonlat(e: float, n: float, zone: int, south: bool = False) -> Tuple[float, float]:
    """UTM (WGS 84) to longitude and latitude: the usual series, right to well under a metre."""
    a, f, k0 = 6378137.0, 1 / 298.257223563, 0.9996
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    x, m = e - 500000.0, (n - (10_000_000.0 if south else 0.0)) / k0
    mu = m / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    s, c, t = math.sin(p1), math.cos(p1), math.tan(p1)
    c1, t1 = ep2 * c * c, t * t
    n1 = a / math.sqrt(1 - e2 * s * s)
    r1 = a * (1 - e2) / (1 - e2 * s * s) ** 1.5
    d = x / (n1 * k0)
    lat = p1 - (n1 * t / r1) * (d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
                               + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2) * d ** 6 / 720)
    lon = zone * 6 - 183.0 + math.degrees((d - (1 + 2 * t1 + c1) * d ** 3 / 6
                               + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2) * d ** 5 / 120) / c)
    return lon, math.degrees(lat)


def wkt_rings(wkt: str) -> List[List[List[float]]]:
    """The outer ring of each polygon in a WKT POLYGON or MULTIPOLYGON, as [lon, lat] points (holes left out)."""
    kind = wkt.strip().split("(", 1)[0].strip().upper()
    if kind not in ("POLYGON", "MULTIPOLYGON"):
        raise ValueError("not a polygon")
    stack: List[List[Any]] = [[]]
    for tok in re.findall(r"\(|\)|[^(),]+", wkt[wkt.index("("):]):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif tok.strip():
            stack[-1].append([float(v) for v in tok.split()][:2])
    top = stack[0][0] if stack[0] else []
    polys = [top] if kind == "POLYGON" else top
    out = []
    for poly in polys:
        ring = poly[0] if poly else []
        if ring and any(abs(x) > 180 for x, _ in ring):
            ring = [list(utm43n_to_lonlat(x, y)) for x, y in ring]
        if ring:
            out.append(ring)
    return out


def survey_part(typed: str) -> Tuple[str, bool]:
    """The whole survey number in what was typed ("Sy. No. 123/4A" -> "123"), and whether a subdivision was dropped."""
    t = (typed or "").strip()
    m = re.search(r"\d+", t)
    if not m or len(t) > 40:
        raise KgisError("type the survey number, e.g. 123 or 123/4A")
    rest = t[m.end():].strip()
    return m.group(0).lstrip("0") or "0", bool(re.search(r"[0-9A-Za-z]", rest))


def _get(path: str, fetch: Optional[Callable[[str], bytes]] = None) -> Any:
    url = BASE + path
    try:
        if fetch:
            raw = fetch(url)
        else:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                raw = r.read(5_000_000)
        return json.loads(raw.decode("utf-8", "replace") or "null")
    except (urllib.error.URLError, OSError, TimeoutError):
        raise KgisError("K-GIS couldn't be reached just now (it needs the internet): try again later", reach=True)
    except ValueError:
        raise KgisError("K-GIS gave an answer that couldn't be read: try again later", reach=True)


def _first(x: Any) -> Dict[str, Any]:
    return x[0] if isinstance(x, list) and x and isinstance(x[0], dict) else (x if isinstance(x, dict) else {})


def find_parcel(lat: float, lon: float, survey: str, fetch: Optional[Callable[[str], bytes]] = None) -> Dict[str, Any]:
    """The outline of a survey number in the Karnataka village at (lat, lon), from K-GIS, in the same shape as
    boundary.read_outlines gives, plus the village's names."""
    sno, dropped = survey_part(survey)
    if not (BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]):
        raise KgisError("the farm's place isn't in Karnataka: K-GIS covers Karnataka only")
    loc = _first(_get("getlocationdetails?" + urllib.parse.urlencode({"coordinates": "%.6f,%.6f" % (lat, lon), "type": "dd"}), fetch))
    msg = str(loc.get("message") or "")
    if msg.startswith("202") or "outside" in msg.lower():
        raise KgisError("the farm's place isn't in Karnataka: K-GIS covers Karnataka only")
    if loc.get("type") == "Urban":
        raise KgisError("K-GIS puts the farm's place inside a town (%s), where it has no survey numbers: move the map to "
                        "the farm and use the middle of the map" % (loc.get("townName") or "a town"))
    lgd = str(loc.get("LGD_VillageCode") or "").strip()
    if not msg.startswith("200") or not lgd.isdigit():
        raise KgisError("K-GIS didn't find a village at the farm's place: move the map to the farm and use the middle "
                        "of the map")
    village = {"village": loc.get("villageName"), "hobli": loc.get("hobliName"), "taluk": loc.get("talukName"),
               "district": loc.get("districtName")}
    vid = str(_first(_get("kgisadminhierarchy?" + urllib.parse.urlencode(
        {"deptcode": "01", "applncode": "0102", "code": lgd, "type": "lgd"}), fetch)).get("kgisvillageid") or "").strip()
    if not vid.isdigit():
        raise KgisError("K-GIS has no map for %s village yet: get the village map (KMZ) from Revenue Maps Online and "
                        "bring it in with File, or draw the boundary" % (village["village"] or "this"))
    g = _first(_get("geomForSurveyNum/%s/%s/DD" % (vid, urllib.parse.quote(sno)), fetch))
    wkt = str(g.get("geom") or "")
    if not str(g.get("message") or "").startswith("200") or not wkt:
        raise KgisError("K-GIS has no outline for survey number %s in %s village: check the number, or get the village "
                        "map (KMZ) from Revenue Maps Online and bring it in with File, or draw it" % (sno, village["village"] or "this"))
    outs = []
    try:
        rings = wkt_rings(wkt)
    except (ValueError, IndexError):
        rings = []
    for ring in rings:
        try:
            geom = clean_geometry("areas", {"type": "Polygon", "coordinates": [ring]})
        except ValueError:
            continue
        size = measure(geom)
        outs.append({"name": None, "survey_like": True, "geometry": geom, "area_m2": size["area_m2"],
                     "perimeter_m": size["perimeter_m"], "huge": size["area_m2"] > 100_000_000})
    if not outs:
        raise KgisError("K-GIS's outline for survey number %s couldn't be read" % sno)
    outs.sort(key=lambda o: -o["area_m2"])
    notes = ["from K-GIS (Government of Karnataka): for the farm's records, not for legal use"]
    if dropped:
        notes.append("K-GIS has whole survey numbers only: this is all of survey number %s; if yours is a part of it, "
                     "split it on the map" % sno)
    return {"outlines": outs, "notes": notes, "village": village, "survey": sno}
