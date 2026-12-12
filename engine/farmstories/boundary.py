"""A boundary from a file: the outlines in a KML, KMZ or GeoJSON, offered to the map as areas.

Drawing a farm's boundary by hand is slow, and many places can already give it as a file: Google Earth and Bhuvan save
a drawn shape as KML or KMZ, QGIS and most state GIS portals save GeoJSON or KML. This only reads the file and hands
back the outlines found in it; nothing is kept until the farmer picks one on the map and saves it (/map/shapes), and
the file itself is never stored.

Names in such files are often a survey number ("Sy. No. 123/4A"). A survey number is private (it lives in the
vault's Farm papers), so a name that looks like one is flagged, and the map leaves it out unless the farmer types it.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple
from xml.etree import ElementTree as ET
from xml.etree.ElementTree import ParseError

from .shapes import clean_geometry, measure
from .water import _kml_text

MAX_FILE = 60 * 1024 * 1024
MAX_OUTLINES = 200
TINY_M2 = 1.0                       # smaller than this is a stray click, not a piece of land
HUGE_M2 = 100_000_000.0             # 10,000 ha: a taluk or district outline, not a farm

# "123/4A", "Sy No 45", "S.No.12", "survey 7/1", "R.S. 88", "Gat 102", "Khasra 55": how survey numbers are written
_SURVEY = re.compile(r"\d+\s*[/-]\s*\d*\s*[A-Za-z]?\b|\b(?:sy|s|r\s*\.?\s*s|re\s*-?\s*sy|survey|gat|khasra)\s*\.?\s*(?:no\.?|number)?\s*[:.]?\s*\d+",
                     re.I)


def looks_like_survey_number(name: Optional[str]) -> bool:
    return bool(name and _SURVEY.search(name))


def _tag(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _coords(txt: Optional[str]) -> List[List[float]]:
    out = []
    for p in (txt or "").split():
        c = p.split(",")
        if len(c) >= 2:
            try:
                out.append([float(c[0]), float(c[1])])
            except ValueError:
                continue
    return out


def _kml_outlines(data: bytes, name: str) -> Iterator[Tuple[Optional[str], List[List[float]], int]]:
    """(name, outer ring, holes dropped) for each polygon in the KML, and each closed line (a path drawn all the
    way round, as Google Earth's "Add path" makes)."""
    try:
        root = ET.fromstring(_kml_text(data, name).encode())
    except ParseError:
        raise ValueError("that file isn't a KML the map can read")
    for pm in root.iter():
        if _tag(pm) != "Placemark":
            continue
        label = next((c.text.strip() for c in pm if _tag(c) == "name" and c.text and c.text.strip()), None)
        found = False
        for el in pm.iter():
            if _tag(el) == "Polygon":
                outer = next((b for b in el.iter() if _tag(b) == "outerBoundaryIs"), None)
                ring = next((r for r in (outer if outer is not None else el).iter() if _tag(r) == "coordinates"), None)
                holes = sum(1 for b in el.iter() if _tag(b) == "innerBoundaryIs")
                if ring is not None:
                    found = True
                    yield label, _coords(ring.text), holes
        if found:
            continue
        for el in pm.iter():
            if _tag(el) in ("LineString", "LinearRing"):
                pts = _coords(next((c.text for c in el if _tag(c) == "coordinates"), ""))
                if len(pts) >= 4 and pts[0] == pts[-1]:
                    yield label, pts, 0


_NAME_KEYS = ("name", "Name", "NAME", "title", "Title", "label", "Label")
_WGS84 = re.compile(r"CRS84|4326|WGS\s*_?84", re.I)


def _geojson_outlines(data: bytes) -> Iterator[Tuple[Optional[str], List[List[float]], int]]:
    if len(data) > MAX_FILE:
        raise ValueError("that file is too big for a farm's outline")
    try:
        gj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("that file isn't a KML, KMZ or GeoJSON the map can read")
    if not isinstance(gj, dict):
        raise ValueError("that file isn't GeoJSON")
    crs = str((((gj.get("crs") or {}).get("properties") or {}) if isinstance(gj.get("crs"), dict) else {}).get("name") or "")
    if crs and not _WGS84.search(crs):
        raise ValueError("that GeoJSON is in a map grid (%s), not latitude and longitude: save it again as "
                         "WGS 84 (EPSG:4326), e.g. in QGIS with Export › Save Features As" % crs[:60])
    if gj.get("type") == "FeatureCollection":
        feats = gj.get("features") or []
    elif gj.get("type") == "Feature":
        feats = [gj]
    else:
        feats = [{"type": "Feature", "properties": {}, "geometry": gj}]

    def polys(g: Any) -> Iterator[Any]:
        if not isinstance(g, dict):
            return
        if g.get("type") == "Polygon":
            yield g.get("coordinates")
        elif g.get("type") == "MultiPolygon":
            yield from g.get("coordinates") or []
        elif g.get("type") == "GeometryCollection":
            for x in g.get("geometries") or []:
                yield from polys(x)

    for f in feats:
        if not isinstance(f, dict):
            continue
        props = f.get("properties") or {}
        label = next((str(props[k]).strip() for k in _NAME_KEYS if props.get(k) not in (None, "")), None)
        for rings in polys(f.get("geometry")):
            if rings and isinstance(rings, list) and isinstance(rings[0], list):
                yield label, rings[0], len(rings) - 1


def is_kml(data: bytes, name: str) -> bool:
    n = name.lower()
    if n.endswith((".kml", ".kmz")) or data[:2] == b"PK":
        return True
    if n.endswith((".geojson", ".json")):
        return False
    return b"<kml" in data[:4096] or data.lstrip()[:1] == b"<"


def read_outlines(data: bytes, name: str, near: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
    """The outlines in a KML, KMZ, GeoJSON or DXF file, each with its size, largest first. Raises ValueError, in
    plain words, when the file can't be read or holds no outline. A DXF in a surveyor's own grid comes back as
    {"local": ...} instead, for the map to place (see drawing.py); `near` is the farm's (lat, lon), to tell."""
    if not data:
        raise ValueError("that file is empty")
    low = name.lower()
    if low.endswith(".dwg") or data[:4] in (b"AC10", b"AC15", b"AC18", b"AC21", b"AC24", b"AC27", b"AC32"):
        raise ValueError("that's AutoCAD's own DWG format, which the app can't read: ask the surveyor for a DXF "
                         "(every CAD program saves one: File › Save As › DXF)")
    if data[:5] == b"%PDF-" or low.endswith((".pdf", ".jpg", ".jpeg", ".png", ".webp", ".heic")) or \
            data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":
        raise ValueError("that's a picture of the land (a PDF or a photo), not a map file: use Sketch on the map to "
                         "put it in its place and trace the boundary over it")
    if low.endswith(".dxf"):
        from . import drawing
        return drawing.read_drawing(data, near)
    try:
        found = list(_kml_outlines(data, name) if is_kml(data, name) else _geojson_outlines(data))
    except ValueError:
        raise                       # already in plain words
    except Exception:  # noqa: BLE001 - a broken zip, a strange encoding: say so plainly
        raise ValueError("that file couldn't be read: is it a KML, KMZ, GeoJSON or DXF?")
    return finish_outlines(found)


def finish_outlines(found: List[Tuple[Optional[str], List[List[float]], int]], extra: Optional[List[str]] = None) -> Dict[str, Any]:
    """(name, ring in longitude and latitude, holes) to the list the map offers: checked, measured, largest first."""
    outs: List[Dict[str, Any]] = []
    skipped = holes = 0
    for label, ring, h in found:
        if any(isinstance(c, (list, tuple)) and len(c) >= 2 and isinstance(c[0], (int, float)) and abs(c[0]) > 180
               for c in ring or []):
            raise ValueError("those points aren't latitude and longitude (they look like a map grid such as UTM): "
                             "save the file again as WGS 84 (EPSG:4326)")
        try:
            g = clean_geometry("areas", {"type": "Polygon", "coordinates": [ring]})
        except ValueError:
            skipped += 1
            continue
        size = measure(g)
        if size["area_m2"] < TINY_M2:
            skipped += 1
            continue
        holes += h
        outs.append({"name": label, "survey_like": looks_like_survey_number(label), "geometry": g,
                     "area_m2": size["area_m2"], "perimeter_m": size["perimeter_m"], "huge": size["area_m2"] > HUGE_M2})
    if not outs:
        raise ValueError("no outline (a closed shape, all the way round) was found in that file")
    outs.sort(key=lambda o: -o["area_m2"])
    notes = []
    if len(outs) > MAX_OUTLINES:
        notes.append("the file has %d outlines: the %d largest are shown" % (len(outs), MAX_OUTLINES))
        outs = outs[:MAX_OUTLINES]
    if skipped:
        notes.append("%d shape%s too small or broken to use" % (skipped, "" if skipped == 1 else "s"))
    if holes:
        notes.append("holes inside an outline aren't kept: draw them as their own areas")
    return {"outlines": outs, "notes": (extra or []) + notes}
