"""Groves suggested from what the farm already knows, for a farmer who doesn't know where to start drawing them.

Two ways, both only suggestions (nothing is saved until the farmer picks some and adds them on the map):

- **By the plants** (`by="plants"`): plants standing close together make one grove. "Close" comes from the farm's own
  spacing: GAP_X times the usual distance from a plant to its nearest neighbour, kept between GAP_MIN and GAP_MAX
  metres. On sloping land a group is then cut by height (bands of BAND_DRONE m on a drone survey, BAND_COARSE m on
  the 30 m public elevation), so a grove sits on about one level: one watering run, one mulch and swale line, one
  walk. A group bigger than MAX_M2 is cut into parts of about that size (a grove one person can look after in a
  morning). Groups of fewer than MIN_PLANTS stay on their own. Plants already in a grove, bed or nursery are left
  where they are.
- **By the lie of the land** (`by="land"`): for a farm with a boundary and elevation but few plants yet: the land
  cut into upper, middle and lower blocks by height, so each block can be planted and watered as one.

Shapes are drawn on a fine grid (CELL_MIN m or more) around the plants and traced, so suggested groves never overlap
each other, never leave the farm's boundary and keep out of water, buildings, roads, compost, wild patches and the
groves and beds already drawn.

Heights come from, best first: the newest drone survey's ground model, the Copernicus GLO-30 grid (both via
contours.py), or the AWS terrain tiles already kept for the Water page. Nothing is fetched here: with none of them,
groves are suggested from the plants alone."""
from __future__ import annotations

import glob
import math
import os
import sqlite3
from collections import Counter, deque
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .gpkg import blob_to_geojson, polygon_contains

GAP_X = 2.5
GAP_MIN, GAP_MAX = 10.0, 25.0
BAND_DRONE, BAND_COARSE = 3.0, 5.0
MAX_M2 = 8000.0          # about 2 acres
MIN_PLANTS = 3
CELL_MIN = 1.5
MAX_CELLS = 400_000
KEEP_OUT = ("water", "building", "road", "compost", "wild", "grove", "bed", "nursery")
HOLDS = ("grove", "bed", "nursery")      # a plant inside one of these is already grouped

Pt = Tuple[float, float]
Height = Callable[[float, float], Optional[float]]


# ------------------------------------------------------------------ heights
def heights(media_dir: str) -> Tuple[Optional[Height], Optional[str], float]:
    """A height-at(lon, lat) function, where it comes from, and the band to cut groves by."""
    from . import contours as _ct, terrain as _tr
    try:
        b = _ct.best(media_dir)
    except Exception:  # noqa: BLE001 - a damaged survey folder must not stop the suggestion
        b = None
    if b:
        got = _ct.load_grid(b["folder"], "ground" if b["source"] == "drone" else "glo30")
        if got:
            g = got[0]
            return _grid_at(g), b["source"], BAND_DRONE if b["source"] == "drone" else BAND_COARSE
    tiles = glob.glob(os.path.join(media_dir, "water", "terrarium-*.png"))
    if tiles:
        try:
            z, x, y = (int(v) for v in os.path.basename(sorted(tiles)[len(tiles) // 2])[10:-4].split("-"))
            lon, lat = _tr._lonlat((x + 0.5) * 256, (y + 0.5) * 256, z)
            g2 = _tr.load_grid(lon, lat, os.path.join(media_dir, "water"), fetch=_no_fetch)
            return g2.at, "tiles", BAND_COARSE
        except Exception:  # noqa: BLE001 - a missing tile: go on without heights
            pass
    return None, None, BAND_COARSE


def _no_fetch(url: str) -> bytes:
    raise OSError("not kept on this computer")


def _grid_at(g: Any) -> Height:
    def at(lon: float, lat: float) -> Optional[float]:
        if g.crs == "EPSG:4326":
            x, y = lon, lat
        else:
            R = 6378137.0
            x, y = math.radians(lon) * R, math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * R
        c, r = (x - g.x0) / g.dx - 0.5, (y - g.y0) / g.dy - 0.5
        c0, r0 = int(math.floor(c)), int(math.floor(r))
        if not (0 <= c0 < g.w - 1 and 0 <= r0 < g.h - 1):
            return None
        fc, fr = c - c0, r - r0
        i = r0 * g.w + c0
        vs = (g.z[i], g.z[i + 1], g.z[i + g.w], g.z[i + g.w + 1])
        if any(v != v for v in vs):
            return None
        return vs[0] * (1 - fc) * (1 - fr) + vs[1] * fc * (1 - fr) + vs[2] * (1 - fc) * fr + vs[3] * fc * fr
    return at


# ------------------------------------------------------------------ the farm, in local metres
class Local:
    def __init__(self, lon0: float, lat0: float):
        self.lon0, self.lat0 = lon0, lat0
        self.kx, self.ky = 111320.0 * math.cos(math.radians(lat0)), 110540.0

    def xy(self, lon: float, lat: float) -> Pt:
        return (lon - self.lon0) * self.kx, (lat - self.lat0) * self.ky

    def ll(self, x: float, y: float) -> Pt:
        return self.lon0 + x / self.kx, self.lat0 + y / self.ky


def _read(con: sqlite3.Connection) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    areas = []
    for uid, layer, name, blob in con.execute("SELECT uid, layer, name, geom FROM areas WHERE deleted_at IS NULL AND geom IS NOT NULL"):
        g = blob_to_geojson(blob)
        if g and g["type"] in ("Polygon", "MultiPolygon"):
            areas.append({"uid": uid, "layer": layer, "name": name, "geometry": g})
    plants = []
    q = ("SELECT s.geom, p.uid, p.label, p.number, p.status, COALESCE(sp.common_name, sp.scientific_name, p.label), sp.sensitive "
         "FROM plantings p JOIN spots s ON s.uid = p.spot_uid LEFT JOIN species sp ON sp.uid = p.species_uid "
         "WHERE p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.status IN ('alive','planned')")
    for blob, uid, label, number, status, kind, sensitive in con.execute(q):
        g = blob_to_geojson(blob)
        if g and g["type"] == "Point":
            plants.append({"uid": uid, "lon": g["coordinates"][0], "lat": g["coordinates"][1], "status": status,
                           "kind": (label if sensitive else kind) or label or "plant"})
    return areas, plants


# ------------------------------------------------------------------ grouping
class _Hash:
    def __init__(self, pts: Sequence[Pt], size: float):
        self.size, self.pts, self.cells = size, pts, {}
        for i, (x, y) in enumerate(pts):
            self.cells.setdefault((int(math.floor(x / size)), int(math.floor(y / size))), []).append(i)

    def near(self, x: float, y: float, r: float) -> List[int]:
        k = int(math.ceil(r / self.size))
        cx, cy = int(math.floor(x / self.size)), int(math.floor(y / self.size))
        out = []
        for i in range(cx - k, cx + k + 1):
            for j in range(cy - k, cy + k + 1):
                for n in self.cells.get((i, j), ()):
                    px, py = self.pts[n]
                    if (px - x) ** 2 + (py - y) ** 2 <= r * r:
                        out.append(n)
        return out


def _spacing(pts: Sequence[Pt]) -> float:
    """The usual distance from a plant to its nearest neighbour (median), in metres. Plants sharing a spot (a pepper
    vine on its tree, a clump) count once."""
    one: Dict[Tuple[int, int], Pt] = {}
    for x, y in pts:
        one.setdefault((int(x // 0.5), int(y // 0.5)), (x, y))
    pts = list(one.values())
    if len(pts) < 2:
        return GAP_MIN
    h = _Hash(pts, 5.0)
    ds = []
    for i, (x, y) in enumerate(pts):
        r, best = 5.0, None
        while best is None and r <= 200:
            ns = [n for n in h.near(x, y, r) if n != i]
            if ns:
                best = min(math.hypot(pts[n][0] - x, pts[n][1] - y) for n in ns)
            r *= 2
        if best is not None:
            ds.append(best)
    ds.sort()
    return ds[len(ds) // 2] if ds else GAP_MIN


def _link(pts: Sequence[Pt], idx: Sequence[int], gap: float) -> List[List[int]]:
    """Groups of `idx` where each plant is within `gap` of another in its group (single linkage)."""
    sub = [pts[i] for i in idx]
    h = _Hash(sub, gap)
    seen = [False] * len(sub)
    out = []
    for s in range(len(sub)):
        if seen[s]:
            continue
        seen[s], q, grp = True, deque([s]), []
        while q:
            a = q.popleft()
            grp.append(idx[a])
            for b in h.near(sub[a][0], sub[a][1], gap):
                if not seen[b]:
                    seen[b] = True
                    q.append(b)
        out.append(grp)
    return out


def _kmeans(pts: Sequence[Pt], idx: List[int], k: int) -> List[List[int]]:
    """`idx` cut into k parts by place (farthest-point start, so the same farm always gets the same cut)."""
    cs = [pts[idx[0]]]
    while len(cs) < k:
        cs.append(max((pts[i] for i in idx), key=lambda p: min((p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 for c in cs)))
    parts: List[List[int]] = []
    for _ in range(25):
        parts = [[] for _ in cs]
        for i in idx:
            p = pts[i]
            parts[min(range(len(cs)), key=lambda j: (p[0] - cs[j][0]) ** 2 + (p[1] - cs[j][1]) ** 2)].append(i)
        new = [(sum(pts[i][0] for i in g) / len(g), sum(pts[i][1] for i in g) / len(g)) if g else cs[j] for j, g in enumerate(parts)]
        if new == cs:
            break
        cs = new
    return [g for g in parts if g]


def _hull_m2(pts: Sequence[Pt], pad: float) -> float:
    """Rough ground a group covers: its bounding box with half a gap all round."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (max(xs) - min(xs) + pad) * (max(ys) - min(ys) + pad)


# ------------------------------------------------------------------ outlines
def _trace(cells: set, x0: float, y0: float, s: float) -> List[Pt]:
    """The outer edge of a 4-connected set of grid cells, as a ring of points (cell corners)."""
    edges: Dict[Tuple[int, int], Tuple[int, int]] = {}
    for (i, j) in cells:
        # each edge with outside on its left, walking counter-clockwise round the cells
        if (i, j - 1) not in cells:
            edges[(i, j)] = (i + 1, j)
        if (i + 1, j) not in cells:
            edges[(i + 1, j)] = (i + 1, j + 1)
        if (i, j + 1) not in cells:
            edges[(i + 1, j + 1)] = (i, j + 1)
        if (i - 1, j) not in cells:
            edges[(i, j + 1)] = (i, j)
    if not edges:
        return []
    # the outer ring is the one through the lowest-left corner
    start = min(edges, key=lambda c: (c[1], c[0]))
    ring, cur = [start], edges[start]
    guard = len(edges) + 2
    while cur != start and guard:
        ring.append(cur)
        cur = edges.get(cur, start)
        guard -= 1
    return [(x0 + i * s, y0 + j * s) for i, j in ring]


def _dp(line: List[Pt], tol: float) -> List[Pt]:
    """Douglas-Peucker on an open line: its ends always stay."""
    keep = [False] * len(line)
    keep[0] = keep[-1] = True
    stack = [(0, len(line) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = line[a], line[b]
        L = math.hypot(bx - ax, by - ay) or 1e-9
        best, at = 0.0, -1
        for k in range(a + 1, b):
            px, py = line[k]
            d = abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / L
            if d > best:
                best, at = d, k
        if best > tol:
            keep[at] = True
            stack += [(a, at), (at, b)]
    return [p for p, k in zip(line, keep) if k]


def _simplify(ring: List[Pt], tol: float) -> List[Pt]:
    """A closed ring simplified: cut at its farthest point from the start, each half simplified."""
    if len(ring) < 5:
        return ring
    far = max(range(len(ring)), key=lambda k: (ring[k][0] - ring[0][0]) ** 2 + (ring[k][1] - ring[0][1]) ** 2)
    out = _dp(ring[:far + 1], tol)[:-1] + _dp(ring[far:] + [ring[0]], tol)[:-1]
    return out if len(out) >= 3 else ring


def _ring_m2(ring: Sequence[Pt]) -> float:
    return abs(sum(ring[i][0] * ring[i - 1][1] - ring[i - 1][0] * ring[i][1] for i in range(len(ring)))) / 2


# ------------------------------------------------------------------ words
COMPASS = ["east", "north-east", "north", "north-west", "west", "south-west", "south", "south-east"]


def _facing(dzdx: float, dzdy: float) -> Optional[str]:
    if math.hypot(dzdx, dzdy) < 0.02:
        return None
    a = math.degrees(math.atan2(-dzdy, -dzdx)) % 360      # downhill
    return COMPASS[int((a + 22.5) // 45) % 8]


def _where(x: float, y: float) -> str:
    a = math.degrees(math.atan2(y, x)) % 360
    return COMPASS[int((a + 22.5) // 45) % 8]


def _kinds_name(kinds: Counter) -> str:
    top = kinds.most_common(2)
    n = sum(kinds.values())
    if not top:
        return "Grove"
    if top[0][1] >= 0.6 * n or len(top) == 1:
        return "%s grove" % top[0][0]
    return "%s and %s grove" % (top[0][0], top[1][0])


# ------------------------------------------------------------------ the suggestion
def suggest(con: sqlite3.Connection, media_dir: str, by: str = "plants", replace: Sequence[str] = ()) -> Dict[str, Any]:
    """Groves to add. `replace`: uids of groves drawn before that are being redone: they are set aside here (their
    plants are free to group again) and the map removes them in the same step as it adds the new ones. Everything
    else (plots, beds, the groves not named) stays. `old_groves` lists every grove drawn, for the farmer to choose:
    the grove layer often holds a road or a pond zone too, so only those called a grove are offered ticked."""
    areas, plants = _read(con)
    old = [a for a in areas if a["layer"] == "grove"]
    gone = set(replace) & {a["uid"] for a in old}
    areas = [a for a in areas if a["uid"] not in gone]
    land = [a for a in areas if a["layer"] == "land"] or [a for a in areas if a["layer"] == "plot"]   # plots stand in for a boundary not drawn
    out_of = [a for a in areas if a["layer"] in KEEP_OUT]
    holders = [a for a in areas if a["layer"] in HOLDS or a["layer"] in KEEP_OUT]   # a wild patch's plants stay wild
    free = [p for p in plants if not any(polygon_contains(a["geometry"], p["lon"], p["lat"]) for a in holders)]
    height, source, band = heights(media_dir)
    res: Dict[str, Any] = {"by": by, "terrain": source, "band_m": band if source else None, "groves": [],
                           "plants": len(plants), "grouped_already": len(plants) - len(free), "alone": 0,
                           "can_by_land": bool(land and source),
                           "old_groves": [{"uid": a["uid"], "name": a["name"], "grove_like": "grove" in (a["name"] or "grove").lower(),
                                           "replaced": a["uid"] in gone} for a in old]}
    # the farm's middle, from its boundary, else its plants
    ref = [c for a in land for c in _outer(a["geometry"])] or [(p["lon"], p["lat"]) for p in plants]
    if not ref:
        res["why"] = "There are no plants or boundary on the map yet: add a few plants, or draw the farm's boundary."
        return res
    loc = Local(sum(c[0] for c in ref) / len(ref), sum(c[1] for c in ref) / len(ref))

    if by == "land":
        return _by_land(res, land, out_of, loc, height, band)

    if len(free) < MIN_PLANTS:
        res["why"] = ("Every plant is already in a grove or bed." if plants else "There are no plants on the map yet.") + \
                     (" Try “By the lie of the land”." if res["can_by_land"] else "")
        return res
    pts = [loc.xy(p["lon"], p["lat"]) for p in free]
    zs = [height(p["lon"], p["lat"]) if height else None for p in free]
    spacing = _spacing(pts)
    gap = max(GAP_MIN, min(GAP_MAX, GAP_X * spacing))
    groups = _link(pts, list(range(len(pts))), gap)
    # cut by height, then by size
    cut: List[List[int]] = []
    zmin = min((z for z in zs if z is not None), default=0.0)
    zmax = max((z for z in zs if z is not None), default=0.0)
    band = max(band, (zmax - zmin) / 3)     # at most about three levels (upper, middle, lower), however steep
    res["band_m"] = round(band, 1) if source else None
    for g in groups:
        gz = [zs[i] for i in g if zs[i] is not None]
        if gz and max(gz) - min(gz) > band:
            bands: Dict[int, List[int]] = {}
            for i in g:
                top = max(0, math.ceil((zmax - zmin) / band - 1e-9) - 1)     # the highest plant is in the top band, not one of its own
                bands.setdefault(min(int((zs[i] - zmin) // band), top) if zs[i] is not None else -1, []).append(i)
            for b in bands.values():
                cut.extend(_link(pts, b, gap))
        else:
            cut.append(g)
    final: List[List[int]] = []
    for g in cut:
        m2 = _hull_m2([pts[i] for i in g], gap)
        if m2 > MAX_M2 * 1.5 and len(g) >= 2 * MIN_PLANTS:
            final.extend(_kmeans(pts, g, min(len(g) // MIN_PLANTS, int(math.ceil(m2 / MAX_M2)))))
        else:
            final.append(g)
    keep = [g for g in final if len(g) >= MIN_PLANTS]
    res["alone"] = sum(len(g) for g in final if len(g) < MIN_PLANTS)
    res["gap_m"] = round(gap, 1)
    res["spacing_m"] = round(spacing, 1)
    if not keep:
        res["why"] = "The plants stand too far apart to group (usually %.0f m to the nearest one)." % spacing
        return res

    # draw: each grid cell near a plant takes the group of its nearest plant
    reach = max(3.0, 0.5 * gap)
    xs = [pts[i][0] for g in keep for i in g]
    ys = [pts[i][1] for g in keep for i in g]
    x0, y0 = min(xs) - reach, min(ys) - reach
    s = max(CELL_MIN, math.sqrt((max(xs) - x0 + reach) * (max(ys) - y0 + reach) / MAX_CELLS))
    owner = {i: n for n, g in enumerate(keep) for i in g}
    hp = _Hash(pts, reach)
    land_xy = [[loc.xy(*c) for c in _outer(a["geometry"])] for a in land]
    cells: Dict[int, set] = {n: set() for n in range(len(keep))}
    nx, ny = int((max(xs) + reach - x0) / s) + 1, int((max(ys) + reach - y0) / s) + 1
    for j in range(ny):
        cy = y0 + (j + 0.5) * s
        for i in range(nx):
            cx = x0 + (i + 0.5) * s
            ns = [n for n in hp.near(cx, cy, reach) if n in owner]
            if not ns:
                continue
            n = min(ns, key=lambda k: (pts[k][0] - cx) ** 2 + (pts[k][1] - cy) ** 2)
            lon, lat = loc.ll(cx, cy)
            if land_xy and not any(polygon_contains(a["geometry"], lon, lat) for a in land):
                continue
            if any(polygon_contains(a["geometry"], lon, lat) for a in out_of):
                continue
            cells[owner[n]].add((i, j))
    groves = []
    for n, g in enumerate(keep):
        ring = _shape(cells[n], x0, y0, s)
        if len(ring) < 3:
            continue
        d = _describe(free, pts, zs, g, ring, loc, height, s)
        if d["count"] >= MIN_PLANTS:
            groves.append(d)
        else:
            res["alone"] += d["count"]
    _name(groves, height)
    res["groves"] = groves
    res["why"] = ("Plants within %.0f m of each other are grouped (they usually stand %.0f m apart)%s; groups bigger than "
                  "about %s are cut in parts; fewer than %d plants stay on their own." % (
                      gap, spacing, (", then cut where they rise more than %.0f m" % band) if source else
                      " (no elevation on this computer, so not by height)", "2 acres", MIN_PLANTS))
    return res


def _outer(g: Dict[str, Any]) -> List[Pt]:
    if g["type"] == "Polygon":
        return [(c[0], c[1]) for c in g["coordinates"][0]]
    return [(c[0], c[1]) for poly in g["coordinates"] for c in poly[0]]


def _shape(cells: set, x0: float, y0: float, s: float) -> List[Pt]:
    """The largest connected patch of cells, holes filled, traced and simplified."""
    if not cells:
        return []
    left, best = set(cells), set()
    while left:
        a = left.pop()
        comp, q = {a}, deque([a])
        while q:
            i, j = q.popleft()
            for b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if b in left:
                    left.discard(b)
                    comp.add(b)
                    q.append(b)
        if len(comp) > len(best):
            best = comp
    # fill holes: everything in its box not reachable from the box's edge
    i0, i1 = min(c[0] for c in best) - 1, max(c[0] for c in best) + 1
    j0, j1 = min(c[1] for c in best) - 1, max(c[1] for c in best) + 1
    out, q = {(i0, j0)}, deque([(i0, j0)])
    while q:
        i, j = q.popleft()
        for b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if i0 <= b[0] <= i1 and j0 <= b[1] <= j1 and b not in best and b not in out:
                out.add(b)
                q.append(b)
    filled = {(i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1) if (i, j) not in out}
    return _simplify(_trace(filled, x0, y0, s), s * 1.6)


def _describe(free: List[Dict[str, Any]], pts: List[Pt], zs: List[Optional[float]], g: List[int], ring: List[Pt],
              loc: Local, height: Optional[Height], s: float) -> Dict[str, Any]:
    ll = [list(loc.ll(x, y)) for x, y in ring]
    ll.append(ll[0])
    geom = {"type": "Polygon", "coordinates": [ll]}
    inside = [i for i in g if polygon_contains(geom, free[i]["lon"], free[i]["lat"])] or g
    kinds = Counter(free[i]["kind"] for i in inside)
    cx = sum(pts[i][0] for i in inside) / len(inside)
    cy = sum(pts[i][1] for i in inside) / len(inside)
    gz = [zs[i] for i in inside if zs[i] is not None]
    d: Dict[str, Any] = {"geometry": geom, "plant_uids": [free[i]["uid"] for i in inside], "count": len(inside),
                         "kinds": [[k, n] for k, n in kinds.most_common()], "m2": round(_ring_m2(ring)),
                         "x": cx, "y": cy, "low_m": None, "high_m": None, "slope_pct": None, "faces": None}
    if gz:
        d["low_m"], d["high_m"] = round(min(gz), 1), round(max(gz), 1)
    if height:
        lon, lat = loc.ll(cx, cy)
        e, w = height(*loc.ll(cx + 10, cy)), height(*loc.ll(cx - 10, cy))
        nn, ss = height(*loc.ll(cx, cy + 10)), height(*loc.ll(cx, cy - 10))
        if None not in (e, w, nn, ss):
            dzdx, dzdy = (e - w) / 20, (nn - ss) / 20  # type: ignore[operator]
            d["slope_pct"] = round(100 * math.hypot(dzdx, dzdy), 1)
            d["faces"] = _facing(dzdx, dzdy)
        d["mid_m"] = height(lon, lat)
    return d


def _name(groves: List[Dict[str, Any]], height: Optional[Height]) -> None:
    """Names from the main kinds, with upper/lower or a compass word where two would read the same."""
    mids = sorted(g.get("mid_m") for g in groves if g.get("mid_m") is not None)
    spread = (mids[-1] - mids[0]) if len(mids) > 1 else 0.0
    for g in groves:
        g["name"] = _kinds_name(Counter({k: n for k, n in g["kinds"]}))
    seen = Counter(g["name"] for g in groves)
    for g in groves:
        if seen[g["name"]] > 1 or len(groves) > 1 and spread >= 4 and g.get("mid_m") is not None:
            if spread >= 4 and g.get("mid_m") is not None:
                t = (g["mid_m"] - mids[0]) / spread
                word = "Upper" if t > 0.66 else "Lower" if t < 0.34 else "Middle"
            else:
                word = _where(g["x"], g["y"]).capitalize()
            g["name"] = "%s %s" % (word, g["name"])
    counts = Counter(g["name"] for g in groves)
    n: Counter = Counter()
    for g in groves:
        if counts[g["name"]] > 1:
            n[g["name"]] += 1
            g["name"] = "%s %d" % (g["name"], n[g["name"]])
    for g in groves:
        bits = ["%d plants: %s" % (g["count"], ", ".join("%s %d" % (k, c) for k, c in g["kinds"][:5]) + ("…" if len(g["kinds"]) > 5 else ""))]
        if g["low_m"] is not None:
            bits.append("%.0f–%.0f m above sea" % (g["low_m"], g["high_m"]) if g["high_m"] - g["low_m"] >= 1 else "about %.0f m above sea" % g["low_m"])
        if g["slope_pct"] is not None:
            bits.append("level" if g["slope_pct"] < 2 else "slope about %.0f%%%s" % (g["slope_pct"], ", falling to the %s" % g["faces"] if g["faces"] else ""))
        g["notes"] = "Suggested by Farm Stories from the plants standing together. " + "; ".join(bits) + "."
        for k in ("x", "y", "mid_m"):
            g.pop(k, None)


def _by_land(res: Dict[str, Any], land: List[Dict[str, Any]], out_of: List[Dict[str, Any]], loc: Local,
             height: Optional[Height], band: float) -> Dict[str, Any]:
    if not land:
        res["why"] = "Draw the farm's boundary first: the blocks are cut from it."
        return res
    if not height:
        res["why"] = "There's no elevation for this farm on this computer yet: open the Water page once to fetch it."
        return res
    ring_xy = [loc.xy(*c) for a in land for c in _outer(a["geometry"])]
    xs, ys = [p[0] for p in ring_xy], [p[1] for p in ring_xy]
    x0, y0 = min(xs), min(ys)
    s = max(CELL_MIN * 2, math.sqrt((max(xs) - x0) * (max(ys) - y0) / 100_000))
    nx, ny = int((max(xs) - x0) / s) + 1, int((max(ys) - y0) / s) + 1
    zc: Dict[Tuple[int, int], float] = {}
    for j in range(ny):
        for i in range(nx):
            lon, lat = loc.ll(x0 + (i + 0.5) * s, y0 + (j + 0.5) * s)
            if not any(polygon_contains(a["geometry"], lon, lat) for a in land):
                continue
            if any(polygon_contains(a["geometry"], lon, lat) for a in out_of):
                continue
            z = height(lon, lat)
            if z is not None:
                zc[(i, j)] = z
    if not zc:
        res["why"] = "The elevation on this computer doesn't cover the farm's boundary."
        return res
    vals = sorted(zc.values())
    relief = vals[-1] - vals[0]
    if relief < band:
        res["why"] = "The land is nearly level (it rises about %.0f m in all), so there are no upper and lower blocks to cut. Try “By the plants”." % relief
        return res
    k = 3 if relief >= 2 * band else 2
    cuts = [vals[int(len(vals) * q / k)] for q in range(1, k)]
    words = ["Lower", "Middle", "Upper"] if k == 3 else ["Lower", "Upper"]
    groves = []
    for b in range(k):
        cells = {c for c, z in zc.items() if (b == 0 or z >= cuts[b - 1]) and (b == k - 1 or z < cuts[b])}
        ring = _shape(cells, x0, y0, s)
        if len(ring) < 3:
            continue
        ll = [list(loc.ll(x, y)) for x, y in ring]
        ll.append(ll[0])
        zs = [zc[c] for c in cells]
        lo, hi = min(zs), max(zs)
        groves.append({"name": "%s block" % words[b], "geometry": {"type": "Polygon", "coordinates": [ll]},
                       "plant_uids": [], "count": 0, "kinds": [], "m2": round(_ring_m2(ring)), "low_m": round(lo, 1),
                       "high_m": round(hi, 1), "slope_pct": None, "faces": None,
                       "notes": "Suggested by Farm Stories from the lie of the land: %.0f–%.0f m above sea. Plants that need "
                                "the most water do best in the lowest block, where water gathers; the upper block drains "
                                "fastest." % (lo, hi)})
    res["groves"] = groves
    res["why"] = "The land within the boundary cut into %d blocks of about equal size by height (it rises about %.0f m in all)." % (k, relief)
    return res
