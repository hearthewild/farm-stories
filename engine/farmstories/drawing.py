"""A surveyor's CAD drawing (DXF): the closed shapes in it, for the farm's boundary and plots.

Surveyors in India hand over a CAD file as often as a paper sketch. It is usually in one of two kinds of coordinates:

- **UTM** (the map grid, in metres): the shapes can go straight onto the map once the zone is known, and the farm's
  place (Settings › Location) tells it.
- **The surveyor's own grid**: metres (or feet, or millimetres) from a point they picked, often 0,0 or 1000,1000.
  Then the map can't know where the drawing belongs: it comes back as {"local": ...} with the shapes in metres, and
  the farmer places it on the map by two points (the map does that; nothing is sent anywhere).

Only the file's own computer reads it, and the file isn't kept. AutoCAD's own DWG format is closed; the farmer is asked
for a DXF instead (every CAD program saves one). ezdxf (MIT) does the reading.
"""
from __future__ import annotations

import io
import math
from collections import defaultdict
from typing import Any, Dict, Iterator, List, Optional, Tuple

from .boundary import finish_outlines

MAX_ENTITIES = 200_000
MAX_SHAPES = 200
MAX_LINE_POINTS = 40_000            # the drawing's other lines, shown while placing it
TINY_M2 = 1.0
NEAR_KM = 40.0                      # a drawing in a map grid must land this close to the farm's place to be believed

# $INSUNITS: the drawing's unit, in metres
_UNITS = {1: (0.0254, "inches"), 2: (0.3048, "feet"), 4: (0.001, "millimetres"), 5: (0.01, "centimetres"),
          6: (1.0, "metres"), 7: (1000.0, "kilometres"), 10: (0.9144, "yards"), 21: (1200 / 3937, "US survey feet")}

Pts = List[Tuple[float, float]]


def _km(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    """Great-circle distance between two (lat, lon), in km."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(h)))


def _area(r: Pts) -> float:
    return abs(sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1))) / 2


def _entities(msp: Any) -> Iterator[Any]:
    """The drawing's entities, with blocks (INSERT) opened up, three levels deep."""
    def walk(es: Any, depth: int) -> Iterator[Any]:
        for e in es:
            if e.dxftype() == "INSERT":
                if depth < 3:
                    try:
                        yield from walk(e.virtual_entities(), depth + 1)
                    except Exception:  # noqa: BLE001 - a broken block: leave it out
                        continue
            else:
                yield e
    yield from walk(msp, 0)


_CLOSED_KINDS = ("CIRCLE", "ELLIPSE")
_KINDS = ("LWPOLYLINE", "POLYLINE", "LINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE")


def _layer(e: Any) -> Optional[str]:
    n = str(e.dxf.get("layer", "") or "").strip()
    return None if n in ("", "0") else n[:60]


def _chain(pieces: List[Tuple[Optional[str], Pts]], tol: float) -> Tuple[List[Tuple[Optional[str], Pts]], List[Pts]]:
    """Open pieces (LINEs, ARCs, open polylines) joined end to end, layer by layer: the loops they close, and what is
    left open. Surveyors often draw a boundary as separate lines."""
    def key(p: Tuple[float, float]) -> Tuple[int, int]:
        return (round(p[0] / tol), round(p[1] / tol))
    loops: List[Tuple[Optional[str], Pts]] = []
    left: List[Pts] = []
    by_layer: Dict[Optional[str], List[Pts]] = defaultdict(list)
    for lay, pts in pieces:
        by_layer[lay].append(pts)
    for lay, ps in by_layer.items():
        ends: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        for i, p in enumerate(ps):
            ends[key(p[0])].append(i)
            ends[key(p[-1])].append(i)
        used = [False] * len(ps)
        for i in range(len(ps)):
            if used[i]:
                continue
            used[i] = True
            path = list(ps[i])
            while key(path[-1]) != key(path[0]):
                nxt = next((j for j in ends[key(path[-1])] if not used[j]), None)
                if nxt is None:
                    break
                used[nxt] = True
                q = ps[nxt]
                path.extend(q[1:] if key(q[0]) == key(path[-1]) else list(reversed(q))[1:])
            if len(path) >= 4 and key(path[-1]) == key(path[0]):
                path[-1] = path[0]
                loops.append((lay, path))
            else:
                left.append(path)
    return loops, left


def read_drawing(data: bytes, near: Optional[Tuple[float, float]] = None) -> Dict[str, Any]:
    """The closed shapes in a DXF. In a map grid near the farm: the same as boundary.read_outlines. Otherwise
    {"local": {...}, "notes": [...]}: shapes in metres, for the map to place."""
    try:
        import ezdxf
        from ezdxf import bbox, recover
        from ezdxf import path as dpath
    except ImportError:
        raise ValueError("this copy of the app can't read CAD drawings (ezdxf is missing): save it as KML instead")
    try:
        doc, _ = recover.read(io.BytesIO(data))
    except Exception:  # noqa: BLE001 - not a DXF, or too broken to mend
        raise ValueError("that file isn't a DXF the app can read: ask for it saved again as DXF (2000 or later)")
    try:
        code = int(doc.header.get("$INSUNITS", 0) or 0)
    except (TypeError, ValueError):
        code = 0
    factor, unit = _UNITS.get(code, (1.0, ""))
    notes: List[str] = []

    ents = []
    for e in _entities(doc.modelspace()):
        if e.dxftype() in _KINDS:
            ents.append(e)
            if len(ents) > MAX_ENTITIES:
                raise ValueError("that drawing is too big (over %d lines): ask for just the land's sheet" % MAX_ENTITIES)
    if not ents:
        raise ValueError("no lines were found in that drawing")
    try:
        box = bbox.extents(ents, fast=True)
        diag = math.hypot(box.size.x, box.size.y) if box.has_data else 0.0
    except Exception:  # noqa: BLE001
        diag = 0.0
    if not diag:
        raise ValueError("no lines were found in that drawing")
    flat = diag * 2e-4                       # how closely arcs are followed: a 0.02% of the drawing's size
    tol = diag * 1e-6                        # ends this close are joined

    closed: List[Tuple[Optional[str], Pts]] = []
    pieces: List[Tuple[Optional[str], Pts]] = []
    for e in ents:
        kind = e.dxftype()
        if kind == "POLYLINE" and not (e.is_2d_polyline or e.is_3d_polyline):
            continue                         # meshes and polyface: not outlines
        try:
            pts = [(float(v.x), float(v.y)) for v in dpath.make_path(e).flattening(flat)]
        except Exception:  # noqa: BLE001 - an entity ezdxf can't follow: leave it out
            continue
        if len(pts) < 2:
            continue
        is_closed = kind in _CLOSED_KINDS or (kind in ("LWPOLYLINE", "POLYLINE") and e.is_closed) \
            or (len(pts) >= 4 and math.dist(pts[0], pts[-1]) <= tol)
        if is_closed:
            if pts[0] != pts[-1]:
                pts.append(pts[0])
            if len(pts) >= 4:
                closed.append((_layer(e), pts))
        else:
            pieces.append((_layer(e), pts))
    loops, left = _chain(pieces, tol)
    closed += loops

    allpts = [p for _, r in closed for p in r] or [p for r in left for p in r]
    xs = [p[0] for p in allpts]
    ys = [p[1] for p in allpts]
    mid = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)

    # 1. already latitude and longitude, near the farm
    if near and all(-180 <= x <= 180 for x in xs) and all(-90 <= y <= 90 for y in ys) \
            and _km(near, (mid[1], mid[0])) <= NEAR_KM:
        if not closed:
            raise ValueError("no closed shape (a line all the way round) was found in that drawing")
        return dict(finish_outlines([(lay, [list(p) for p in r], 0) for lay, r in closed]), crs="degrees")

    # 2. UTM, the zone the farm is in or one either side
    if near and 100_000 <= mid[0] * factor <= 900_000 and 0 <= mid[1] * factor <= 10_000_000:
        from .kgis import utm_to_lonlat
        z0 = int((near[1] + 180) // 6) + 1
        south = near[0] < 0
        best = None
        for z in (z0, z0 - 1, z0 + 1):
            lon, lat = utm_to_lonlat(mid[0] * factor, mid[1] * factor, z, south)
            d = _km(near, (lat, lon))
            if d <= NEAR_KM and (best is None or d < best[1]):
                best = (z, d)
        if best:
            if not closed:
                raise ValueError("no closed shape (a line all the way round) was found in that drawing")
            z = best[0]
            found = [(lay, [list(utm_to_lonlat(x * factor, y * factor, z, south)) for x, y in r], 0) for lay, r in closed]
            return dict(finish_outlines(found, ["the drawing is in UTM zone %d%s, so it went straight to its place"
                                                % (z, "S" if south else "N")]), crs="utm%d" % z)

    # 3. the surveyor's own grid: metres from the drawing's corner, for the map to place
    if not closed:
        raise ValueError("no closed shape (a line all the way round) was found in that drawing")
    if not unit:
        notes.append("the drawing doesn't say its unit, so metres are assumed: check its size once it's placed")
    if not near:
        notes.append("set the farm's place in Settings › Location, and a drawing in UTM will find its own place")
    x0, y0 = min(xs), min(ys)

    def m(r: Pts) -> List[List[float]]:
        return [[round((x - x0) * factor, 3), round((y - y0) * factor, 3)] for x, y in r]

    shapes = []
    for lay, r in closed:
        mr = m(r)
        a = _area([(p[0], p[1]) for p in mr])
        if a >= TINY_M2:
            shapes.append({"name": lay, "ring": mr, "area_m2": round(a, 1)})
    if not shapes:
        raise ValueError("the closed shapes in that drawing are all tiny: is its unit right?")
    shapes.sort(key=lambda s: -s["area_m2"])
    if len(shapes) > MAX_SHAPES:
        notes.append("the drawing has %d closed shapes: the %d largest are offered" % (len(shapes), MAX_SHAPES))
        shapes = shapes[:MAX_SHAPES]
    lines, n = [], 0
    for r in left:
        if n + len(r) > MAX_LINE_POINTS:
            break
        lines.append(m(r))
        n += len(r)
    return {"local": {"unit": unit or "metres (assumed)", "shapes": shapes, "lines": lines,
                      "size_m": [round((max(xs) - x0) * factor, 2), round((max(ys) - y0) * factor, 2)]},
            "notes": notes}
