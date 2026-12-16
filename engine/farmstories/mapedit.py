"""Editing the farm map on the computer, like a small GIS: split an area with a line, merge areas, see and undo every
change, the areas held in each other with their sizes, what is inside each, and the owner's own fields per kind.

Shapes are saved through shapes.save_shape / remove_shape, which keep each shape's earlier version in shape_versions,
so nothing drawn is ever lost. Geometry is GeoJSON in WGS84, worked on as a flat plane: right at farm size.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .gpkg import blob_to_geojson, geojson_to_wkb, make_blob, polygon_contains
from . import shapes as _s
from . import ids as _ids

Pt = Tuple[float, float]
EPS = 1e-12
FIELD_TYPES = ("text", "number", "choice", "date", "yesno")
# Which kinds sit above which when two are the same size (a plot drawn exactly on the land's boundary).
RANK = {"land": 0, "plot": 1}


# ------------------------------------------------------------------ geometry helpers
def _polys(g: Optional[Dict[str, Any]]) -> List[List[List[Any]]]:
    if not g:
        return []
    return [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []


def _cross(p1: Pt, p2: Pt, q1: Pt, q2: Pt) -> Optional[Tuple[float, float, Pt]]:
    """Where segments p1-p2 and q1-q2 meet: (t along p, u along q, point), or None."""
    d = (p2[0] - p1[0]) * (q2[1] - q1[1]) - (p2[1] - p1[1]) * (q2[0] - q1[0])
    if abs(d) < 1e-20:
        return None
    t = ((q1[0] - p1[0]) * (q2[1] - q1[1]) - (q1[1] - p1[1]) * (q2[0] - q1[0])) / d
    u = ((q1[0] - p1[0]) * (p2[1] - p1[1]) - (q1[1] - p1[1]) * (p2[0] - p1[0])) / d
    if -EPS <= t <= 1 + EPS and -EPS <= u <= 1 + EPS:
        return t, u, (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))
    return None


def inner_point(g: Dict[str, Any]) -> Optional[Pt]:
    """A point inside the area (its middle if that is inside, else the middle of a line across it, clear of any hole)."""
    ps = _polys(g)
    if not ps:
        return None
    rings = max(ps, key=lambda r: _s.measure({"type": "Polygon", "coordinates": r}).get("area_m2", 0))
    ring = rings[0]
    n = len(ring) - 1 or 1
    cx, cy = sum(p[0] for p in ring[:n]) / n, sum(p[1] for p in ring[:n]) / n
    if polygon_contains(g, cx, cy):
        return cx, cy
    ys = sorted({p[1] for r in rings for p in r})
    for y in [cy] + [(a + b) / 2 for a, b in zip(ys, ys[1:])]:
        xs = sorted(x1 + (y - y1) * (x2 - x1) / (y2 - y1) for r in rings for (x1, y1, *_), (x2, y2, *_) in zip(r, r[1:])
                    if (y1 > y) != (y2 > y))
        for a, b in zip(xs[::2], xs[1::2]):
            if polygon_contains(g, (a + b) / 2, y):
                return (a + b) / 2, y
    return None


def _m2(g: Optional[Dict[str, Any]]) -> float:
    return _s.measure(g).get("area_m2", 0.0) if g and g["type"] in ("Polygon", "MultiPolygon") else 0.0


def _rings_cross(a: List[Any], b: List[Any]) -> bool:
    """True if two rings' edges properly cross (sharing an edge or a corner doesn't count)."""
    for p1, p2 in zip(a, a[1:]):
        for q1, q2 in zip(b, b[1:]):
            x = _cross((p1[0], p1[1]), (p2[0], p2[1]), (q1[0], q1[1]), (q2[0], q2[1]))
            if x and 1e-6 < x[0] < 1 - 1e-6 and 1e-6 < x[1] < 1 - 1e-6:
                return True
    return False


def overlaps(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    pa, pb = _polys(a), _polys(b)
    if not pa or not pb:
        return False
    if any(_rings_cross(x[0], y[0]) for x in pa for y in pb):
        return True
    ia, ib = inner_point(a), inner_point(b)
    return bool((ia and polygon_contains(b, *ia)) or (ib and polygon_contains(a, *ib)))


# ------------------------------------------------------------------ split and merge
def split_ring(ring: List[Any], line: List[Any]) -> Tuple[List[List[float]], List[List[float]]]:
    """Cuts a closed ring with a line drawn right across it. The line must cross the edge exactly twice."""
    vs = [(p[0], p[1]) for p in ring[:-1]] if ring[0][:2] == ring[-1][:2] else [(p[0], p[1]) for p in ring]
    n = len(vs)
    ln = [(p[0], p[1]) for p in line]
    hits: List[Tuple[float, float, Pt]] = []            # (position along the line, position along the ring, point)
    for j, (q1, q2) in enumerate(zip(ln, ln[1:])):
        for i in range(n):
            x = _cross(vs[i], vs[(i + 1) % n], q1, q2)
            if x:
                lp, rp = j + x[1], (i + x[0]) % n
                if not any(abs(lp - h[0]) < 1e-9 or (abs(x[2][0] - h[2][0]) < 1e-12 and abs(x[2][1] - h[2][1]) < 1e-12) for h in hits):
                    hits.append((lp, rp, x[2]))
    if len(hits) != 2:
        raise ValueError("draw the line from outside the area, right across it, to outside again: it should cross the edge "
                         "twice (this one crosses it %d time%s)" % (len(hits), "" if len(hits) == 1 else "s"))
    hits.sort()
    (la, ra, A), (lb, rb, B) = hits
    inner = [p for k, p in enumerate(ln) if la < k < lb]
    if not inner:
        mid = ((A[0] + B[0]) / 2, (A[1] + B[1]) / 2)
    else:
        mid = ((A[0] + inner[0][0]) / 2, (A[1] + inner[0][1]) / 2)
    if not polygon_contains({"type": "Polygon", "coordinates": [list(vs) + [vs[0]]]}, *mid):
        raise ValueError("the line goes outside the area between where it crosses the edge: draw it inside the area")

    def walk(frm: float, to: float) -> List[Pt]:
        span = (to - frm) % n
        ks = sorted(((k - frm) % n, k) for k in range(n))
        return [vs[k] for d, k in ks if 1e-9 < d < span - 1e-9]

    one = [A] + walk(ra, rb) + [B] + inner[::-1]
    two = [B] + walk(rb, ra) + [A] + inner
    out = []
    for r in (one, two):
        poly = {"type": "Polygon", "coordinates": [[list(p) for p in r] + [list(r[0])]]}
        if len(r) < 3 or _m2(poly) < 0.5:
            raise ValueError("one side of the line would be almost nothing: draw it further in")
        out.append(poly["coordinates"][0])
    return out[0], out[1]


def split_area(con: sqlite3.Connection, uid: str, line: Dict[str, Any], device: str = "") -> Dict[str, Any]:
    """Splits an area in two along a drawn line. The bigger part keeps the area (its name, details and history); the
    other is a new area of the same kind, named after it. Plants are filed under whichever part holds them."""
    old = _s._row(con, "areas", uid)
    if not old or old.get("deleted_at"):
        raise KeyError(uid)
    g = old.get("geometry")
    if not g:
        raise ValueError("this area isn't drawn yet: draw its outline first")
    if _s.in_pieces(g):     # a cut follows the outer edge only: the hole would be filled in
        raise ValueError("%s, so it can't be split here: split it in QGIS" % _s.in_pieces(g))
    if not isinstance(line, dict) or line.get("type") != "LineString" or len(line.get("coordinates") or []) < 2:
        raise ValueError("draw a line across the area")
    a, b = split_ring(g["coordinates"][0], _s.clean_geometry("lines", line)["coordinates"])
    pa, pb = {"type": "Polygon", "coordinates": [a]}, {"type": "Polygon", "coordinates": [b]}
    if _m2(pb) > _m2(pa):
        pa, pb = pb, pa
    kept = _s.save_shape(con, {"table": "areas", "uid": uid, "geometry": pa, "why": "split", "how": "drawn"}, device, commit=False)
    attrs = {k: v for k, v in (old.get("attrs") or {}).items() if k not in ("area_m2", "perimeter_m")}
    new = _s.save_shape(con, {"table": "areas", "layer": old["layer"], "geometry": pb, "how": "drawn",
                              "name": "%s, part 2" % (old.get("name") or "Area"), "parent_uid": old.get("parent_uid"),
                              "planned": bool(attrs.get("planned"))}, device, commit=False)
    extra = dict(new["attrs"])
    extra["split_from"] = uid
    if attrs.get("fields"):
        extra["fields"] = attrs["fields"]
    con.execute("UPDATE areas SET attrs=? WHERE uid=?", (json.dumps(extra), new["uid"]))
    # Plants filed under the old area that are now in the new part (save_shape only moves plants into smaller areas).
    for s_uid, blob in con.execute("SELECT uid, geom FROM spots WHERE area_uid=? AND deleted_at IS NULL", (uid,)).fetchall():
        p = blob_to_geojson(blob)
        if p and p["type"] == "Point" and polygon_contains(pb, p["coordinates"][0], p["coordinates"][1]):
            con.execute("UPDATE spots SET area_uid=? WHERE uid=?", (new["uid"], s_uid))
            con.execute("UPDATE plantings SET area_uid=? WHERE spot_uid=? AND deleted_at IS NULL AND status IN ('alive','planned')",
                        (new["uid"], s_uid))
    con.commit()
    return {"kept": kept["uid"], "new": new["uid"], "kept_m2": _m2(pa), "new_m2": _m2(pb)}


def merge_areas(con: sqlite3.Connection, uids: List[str], geometry: Dict[str, Any], device: str = "") -> Dict[str, Any]:
    """Joins touching areas into one. The app works out the joined outline; this checks it covers them all. The biggest
    area keeps its name and history and takes the new outline; the others are removed (and can be put back)."""
    uids = list(dict.fromkeys(str(u) for u in uids or []))
    if len(uids) < 2:
        raise ValueError("choose two or more areas to join")
    if not isinstance(geometry, dict) or geometry.get("type") != "Polygon":
        raise ValueError("these areas don't touch, so they can't become one area: draw them so they share an edge")
    g = _s.clean_geometry("areas", geometry)
    rows = []
    for u in uids:
        r = _s._row(con, "areas", u)
        if not r or r.get("deleted_at") or not r.get("geometry"):
            raise KeyError(u)
        if r["geometry"]["type"] != "Polygon":
            raise ValueError("%s is in several separate pieces, so it can't be joined here: join it in QGIS" % (r.get("name") or "one of the areas"))
        rows.append(r)
    total, joined = sum(_m2(r["geometry"]) for r in rows), _m2(g)
    for r in rows:
        ip = inner_point(r["geometry"])
        if not ip or not polygon_contains(g, *ip):
            raise ValueError("the joined outline leaves out %s" % (r.get("name") or "one of the areas"))
    if joined < max(_m2(r["geometry"]) for r in rows) * 0.98 or joined > total * 1.02 + 1:
        raise ValueError("the joined outline isn't the size of the areas put together")
    rows.sort(key=lambda r: -_m2(r["geometry"]))
    keep, rest = rows[0], rows[1:]
    for r in rest:
        _s.remove_shape(con, "areas", r["uid"], device, why="merged into %s" % keep["uid"], commit=False, into=keep["uid"])
        attrs = dict(r.get("attrs") or {})
        attrs["merged_into"] = keep["uid"]
        con.execute("UPDATE areas SET attrs=? WHERE uid=?", (json.dumps(attrs), r["uid"]))
    _s.save_shape(con, {"table": "areas", "uid": keep["uid"], "geometry": g, "why": "merged", "how": "drawn"}, device, commit=False)
    con.commit()
    return {"kept": keep["uid"], "removed": [r["uid"] for r in rest], "m2": joined}


# ------------------------------------------------------------------ history
def history(con: sqlite3.Connection, table: str, uid: str) -> List[Dict[str, Any]]:
    """A shape's earlier versions, newest first, with what changed."""
    if table not in _s.GEOM:
        raise KeyError(table)
    out = []
    for vuid, at, why, layer, name, attrs, was_deleted, blob in con.execute(
            "SELECT uid, at, why, layer, name, attrs, was_deleted, geom FROM shape_versions WHERE shape_table=? AND shape_uid=? "
            "AND deleted_at IS NULL ORDER BY at DESC, fid DESC", (table, uid)):
        g = blob_to_geojson(blob) if blob else None
        m = _s.measure(g) if g else {}
        out.append({"uid": vuid, "at": at, "why": why, "layer": layer, "name": name, "drawn": bool(g),
                    "was_removed": bool(was_deleted), **{k: v for k, v in m.items()}})
    return out


def revert(con: sqlite3.Connection, table: str, uid: str, version: str, device: str = "") -> Dict[str, Any]:
    """Puts a shape back as it was in one of its versions; brings it back if it was removed since. What it is now is
    kept as a version too, so putting back can itself be undone."""
    if table not in _s.GEOM:
        raise KeyError(table)
    cur = _s._row(con, table, uid)
    v = con.execute("SELECT layer, name, parent_uid, notes, attrs, was_deleted, geom FROM shape_versions "
                    "WHERE uid=? AND shape_table=? AND shape_uid=?", (version, table, uid)).fetchone()
    if not cur or not v:
        raise KeyError(version)
    layer, name, parent, notes, attrs, was_deleted, blob = v
    if was_deleted:
        raise ValueError("that version was already removed from the map")
    if cur.get("deleted_at") and table == "areas":
        _s.give_back(con, uid, parent)
    old_attrs = json.loads(attrs or "{}")
    if old_attrs.pop("held", None):     # a note for putting it back, not one of its details
        attrs = json.dumps(old_attrs)
    _s._keep_version(con, table, cur, "before putting back", device)
    now = _s._now()
    g = blob_to_geojson(blob) if blob else None
    pcol = "parent_uid" if table == "areas" else "area_uid"
    con.execute("UPDATE %s SET layer=?, name=?, %s=?, notes=?, attrs=?, geom=?, deleted_at=NULL, updated_at=?, device_uid=? WHERE uid=?"
                % (table, pcol), (layer, name, parent, notes, attrs, make_blob(geojson_to_wkb(g)) if g else None, now,
                                  device or cur.get("device_uid"), uid))
    if table == "areas" and g:
        there = not cur.get("deleted_at")
        _s._refile_kept(con, uid, cur.get("layer") if there else None, cur.get("geometry") if there else None, layer, g)
    if table == "spots":     # its plant is filed where the spot is, as when it is moved
        con.execute("UPDATE plantings SET area_uid=?, updated_at=? WHERE spot_uid=? AND deleted_at IS NULL "
                    "AND status IN ('alive','planned')", (parent, now, uid))
    con.commit()
    return _s._row(con, table, uid)  # type: ignore[return-value]


def timeline(con: sqlite3.Connection) -> Dict[str, Any]:
    """Each area's and line's outline over time, for replaying the map: [{uid, table, layer, name, from, to, geometry}].
    A shape is shown from when it was made (its "made on" day if the owner gave one; shapes brought in from elsewhere
    count as always there) until it was removed; earlier outlines show until they were changed."""
    spans: List[Dict[str, Any]] = []
    for table in ("areas", "lines"):
        vers: Dict[str, List[Tuple[str, Optional[Dict[str, Any]], str, Optional[str]]]] = {}
        for su, at, blob, layer, name in con.execute(
                "SELECT shape_uid, at, geom, layer, name FROM shape_versions WHERE shape_table=? AND deleted_at IS NULL "
                "AND was_deleted IS NULL ORDER BY at, fid", (table,)):
            vers.setdefault(su, []).append((at, blob_to_geojson(blob) if blob else None, layer, name))
        for uid, layer, name, attrs, created, deleted, blob in con.execute(
                "SELECT uid, layer, name, attrs, created_at, deleted_at, geom FROM %s" % table):
            a = json.loads(attrs or "{}")
            start = a.get("made_on") or (created[:10] if a.get("how") in ("drawn", "walked", "tapped", "gps") else None)
            t = start
            for at, g, vl, vn in vers.get(uid, []):
                if g:
                    spans.append({"uid": uid, "table": table, "layer": vl or layer, "name": vn, "from": t, "to": at[:10],
                                  "planned": False, "geometry": g})
                t = at[:10]
            g = blob_to_geojson(blob) if blob else None
            if g:
                spans.append({"uid": uid, "table": table, "layer": layer, "name": name, "from": t,
                              "to": deleted[:10] if deleted else None, "planned": bool(a.get("planned")), "geometry": g})
    return {"spans": spans}


# ------------------------------------------------------------------ areas, held in each other
def _areas(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    out = []
    for uid, layer, name, parent, attrs, blob in con.execute(
            "SELECT uid, layer, name, parent_uid, attrs, geom FROM areas WHERE deleted_at IS NULL"):
        g = blob_to_geojson(blob) if blob else None
        if g and g["type"] not in ("Polygon", "MultiPolygon"):
            g = None
        a = json.loads(attrs or "{}")
        m = _s.measure(g) if g else {}
        out.append({"uid": uid, "layer": layer, "name": name, "parent_uid": parent, "attrs": a, "geometry": g,
                    "m2": m.get("area_m2"), "perimeter_m": m.get("perimeter_m"), "inner": inner_point(g) if g else None})
    return out


def _record_m2(a: Dict[str, Any]) -> Optional[float]:
    """The size the owner's papers give, if the area came with one."""
    at = a.get("attrs") or {}
    for k, f in (("area_ha", 10000.0), ("area_acres", 4046.8564224), ("area_m2_record", 1.0)):
        try:
            if at.get(k) not in (None, ""):
                return round(float(at[k]) * f, 1)
        except (TypeError, ValueError):
            pass
    return None


def _parents(items: List[Dict[str, Any]]) -> Dict[str, Optional[str]]:
    """Each area's parent: the one the owner chose, else the smallest drawn area (bigger than it) holding its middle,
    else a plot named in its details (as QGIS groves say "Upper Plot")."""
    by_uid = {a["uid"]: a for a in items}
    out: Dict[str, Optional[str]] = {}
    for a in items:
        if a["parent_uid"] in by_uid and a["parent_uid"] != a["uid"]:
            out[a["uid"]] = a["parent_uid"]
            continue
        best: Tuple[float, Optional[str]] = (float("inf"), None)
        overlay = a["layer"] in _s.OVERLAYS
        if a["inner"] and a["m2"]:
            for b in items:
                if b is a or not b["geometry"] or not b["m2"]:
                    continue
                if b["layer"] in _s.OVERLAYS and not (b["layer"] == "land" and (a["layer"] != "land" or b["m2"] > a["m2"] * 1.001)):
                    continue  # only the farm's boundary holds other things; irrigation zones lie over them
                bigger = b["m2"] > a["m2"] * 1.001 or (abs(b["m2"] - a["m2"]) <= a["m2"] * 0.001 and
                                                       RANK.get(b["layer"], 9) < RANK.get(a["layer"], 9))
                if bigger and polygon_contains(b["geometry"], *a["inner"]) and b["m2"] < best[0]:
                    if overlay and b["layer"] != "land" and b["layer"] in _s.OVERLAYS:
                        continue
                    best = (b["m2"], b["uid"])
        if not best[1]:
            want = str((a["attrs"] or {}).get("plot") or "").strip().lower()
            if want:
                for b in items:
                    if b is not a and b["layer"] in ("plot", "land") and b["name"] and \
                            want in (b["name"].lower(), b["name"].lower() + " plot", "plot " + b["name"].lower()):
                        if b["layer"] == "plot" or not best[1]:
                            best = (0, b["uid"])
        out[a["uid"]] = best[1]
    # No loops: a parent chain that comes back to itself is cut.
    for u in list(out):
        seen, p = {u}, out[u]
        while p:
            if p in seen:
                out[u] = None
                break
            seen.add(p)
            p = out.get(p)
    return out


def _plants(con: sqlite3.Connection) -> List[Tuple[Pt, Dict[str, Any]]]:
    out = []
    q = ("SELECT s.geom, p.uid, p.label || COALESCE(' #' || p.number, ''), p.nickname, p.status, "
         "COALESCE(sp.common_name, sp.scientific_name), sp.sensitive, p.count FROM plantings p "
         "JOIN spots s ON s.uid = p.spot_uid LEFT JOIN species sp ON sp.uid = p.species_uid "
         "WHERE p.deleted_at IS NULL AND s.deleted_at IS NULL AND p.status IN ('alive','planned')")
    for blob, puid, label, nick, status, common, sensitive, n in con.execute(q):
        if sensitive:
            continue
        g = blob_to_geojson(blob)
        if g and g["type"] == "Point":
            out.append(((g["coordinates"][0], g["coordinates"][1]),
                        {"uid": puid, "label": label, "nickname": nick, "status": status, "kind": common,
                         "count": max(1, int(n or 1))}))
    return out


def _inside_of(g: Optional[Dict[str, Any]], plants: List[Tuple[Pt, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    if not g:
        return []
    return [p for (x, y), p in plants if polygon_contains(g, x, y)]


def _count(ps: List[Dict[str, Any]], status: str) -> int:
    """How many plants these are: a row of several counts each, as on every page (counts.living_plants' rule)."""
    return sum(p["count"] for p in ps if p["status"] == status)


def _kinds(ps: List[Dict[str, Any]]) -> List[List[Any]]:
    c: Dict[str, int] = {}
    for p in ps:
        if p["status"] == "alive":
            c[p["kind"] or "Unknown"] = c.get(p["kind"] or "Unknown", 0) + p["count"]
    return [[k, n] for k, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))]


def area_tree(con: sqlite3.Connection) -> Dict[str, Any]:
    """Every area with its size, the one it is part of, its share of it, and the plants inside; totals by kind; and
    how much of each area isn't in any of its parts yet. Irrigation zones are listed apart (they lie over the rest)."""
    items = _areas(con)
    parents = _parents(items)
    plants = _plants(con)
    by_uid = {a["uid"]: a for a in items}
    kids: Dict[Optional[str], List[str]] = {}
    for a in items:
        kids.setdefault(parents[a["uid"]], []).append(a["uid"])
    rows = []
    for a in items:
        inside = _inside_of(a["geometry"], plants)
        p = by_uid.get(parents[a["uid"]] or "")
        drawn_kids = [by_uid[k] for k in kids.get(a["uid"], []) if by_uid[k]["m2"] and by_uid[k]["layer"] not in _s.OVERLAYS]
        rows.append({
            "uid": a["uid"], "layer": a["layer"], "name": a["name"], "parent": parents[a["uid"]],
            "parent_chosen": bool(a["parent_uid"]), "drawn": bool(a["geometry"]), "m2": a["m2"],
            "perimeter_m": a["perimeter_m"], "record_m2": _record_m2(a), "planned": bool(a["attrs"].get("planned")),
            "share": round(100 * a["m2"] / p["m2"], 1) if a["m2"] and p and p["m2"] else None,
            "plants": _count(inside, "alive"), "planned_plants": _count(inside, "planned"),
            "kinds": _kinds(inside)[:6],
            "parts_m2": round(sum(k["m2"] for k in drawn_kids), 1) if drawn_kids else None,
            "free_m2": round(max(0.0, a["m2"] - sum(k["m2"] for k in drawn_kids)), 1) if drawn_kids and a["m2"] else None,
            "overlay": a["layer"] in _s.OVERLAYS and a["layer"] != "land"})
    totals: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        t = totals.setdefault(r["layer"], {"layer": r["layer"], "count": 0, "drawn": 0, "m2": 0.0, "plants": 0})
        t["count"] += 1
        if r["m2"]:
            t["drawn"] += 1
            t["m2"] = round(t["m2"] + r["m2"], 1)
        t["plants"] += r["plants"]
    # the farm can be several parcels: each boundary counts, but one drawn again inside another only once
    lands: List[Dict[str, Any]] = []
    for r in sorted((r for r in rows if r["layer"] == "land" and r["m2"]), key=lambda r: -r["m2"]):
        if not any(overlaps(by_uid[r["uid"]]["geometry"], by_uid[x["uid"]]["geometry"]) for x in lands):
            lands.append(r)
    plots = [r for r in rows if r["layer"] == "plot" and r["m2"]]
    farm_m2 = round(sum(r["m2"] for r in lands), 1) if lands else (round(sum(r["m2"] for r in plots), 1) if plots else None)
    rec = [r["record_m2"] for r in rows if r["layer"] == "land" and r["record_m2"]]
    if len(lands) > 1:     # the papers' size is for all the parcels, or it can't be held against the map's
        rec = [round(sum(r["record_m2"] for r in lands), 1)] if all(r["record_m2"] for r in lands) else []
    return {"areas": rows, "totals": sorted(totals.values(), key=lambda t: -t["m2"]),
            "farm": {"m2": farm_m2, "from": "boundary" if lands else "plots" if plots else None,
                     "record_m2": max(rec) if rec else None,
                     "plants": _count([p for _, p in plants], "alive")},
            "not_drawn": [{"uid": r["uid"], "layer": r["layer"], "name": r["name"]} for r in rows if not r["drawn"]]}


# ------------------------------------------------------------------ one shape, in full
def shape_info(con: sqlite3.Connection, table: str, uid: str) -> Dict[str, Any]:
    """Everything the side panel shows about one shape."""
    row = _s._row(con, table, uid)
    if not row:
        raise KeyError(uid)
    g = row.get("geometry")
    out: Dict[str, Any] = {"shape": row, "size": _s.measure(g) if g else {}, "history": history(con, table, uid),
                           "fields": fields(con, row["layer"]), "warnings": [], "inside": None, "part_of": [],
                           "record_m2": None}
    if table == "areas":
        items = _areas(con)
        me = next((a for a in items if a["uid"] == uid), None)
        parents = _parents(items)
        out["parent"] = parents.get(uid)
        out["record_m2"] = _record_m2(me) if me else None
        if g and me and me["inner"]:
            out["part_of"] = [{"uid": a["uid"], "name": a["name"], "layer": a["layer"], "m2": a["m2"]} for a in items
                              if a["uid"] != uid and a["geometry"] and a["m2"] and me["m2"] and a["m2"] >= me["m2"]
                              and polygon_contains(a["geometry"], *me["inner"])]
        else:
            out["part_of"] = [{"uid": a["uid"], "name": a["name"], "layer": a["layer"], "m2": a["m2"]} for a in items
                              if a["uid"] != uid and a["layer"] in ("land", "plot", "grove")]
        ins = _inside_of(g, _plants(con)) if g else []
        out["inside"] = {"plants": _count(ins, "alive"), "planned": _count(ins, "planned"),
                         "kinds": _kinds(ins), "list": sorted(ins, key=lambda p: (p["kind"] or "", p["label"] or ""))[:300]}
        if g:
            lands = [a for a in items if a["layer"] == "land" and a["geometry"] and a["uid"] != uid]
            if row["layer"] != "land" and lands:
                pts = [p for rings in _polys(g) for p in rings[0]]
                if any(not any(polygon_contains(l["geometry"], p[0], p[1]) for l in lands) for p in pts) and \
                        not any(_near_edge(l["geometry"], p) for l in lands for p in pts):
                    out["warnings"].append("Part of it is outside the farm's boundary.")
            for a in items:
                if a["uid"] != uid and a["layer"] == row["layer"] and a["geometry"] and overlaps(g, a["geometry"]):
                    out["warnings"].append("It overlaps %s, another %s." % (a["name"] or "an area", _label(row["layer"])))
    return out


def _near_edge(g: Dict[str, Any], p: List[float], tol_m: float = 0.5) -> bool:
    """True if the point lies on (or within half a metre of) the area's edge: a shared boundary isn't 'outside'."""
    kx, ky = _s._metres(p[1])
    for rings in _polys(g):
        r = rings[0]
        for a, b in zip(r, r[1:]):
            ax, ay, bx, by = (a[0] - p[0]) * kx, (a[1] - p[1]) * ky, (b[0] - p[0]) * kx, (b[1] - p[1]) * ky
            dx, dy = bx - ax, by - ay
            L = dx * dx + dy * dy or 1e-12
            t = max(0.0, min(1.0, -(ax * dx + ay * dy) / L))
            if (ax + t * dx) ** 2 + (ay + t * dy) ** 2 <= tol_m * tol_m:
                return True
    return False


def _label(layer: str) -> str:
    for ks in _s.KINDS.values():
        for v, l in ks:
            if v == layer:
                return l.lower()
    return layer.replace("_", " ")


# ------------------------------------------------------------------ the owner's own fields, per kind
def fields(con: sqlite3.Connection, layer: str) -> List[Dict[str, Any]]:
    r = con.execute("SELECT fields_json FROM layer_defs WHERE uid=? AND deleted_at IS NULL", (layer,)).fetchone()
    try:
        return json.loads(r[0]) if r and r[0] else []
    except ValueError:
        return []


def set_fields(con: sqlite3.Connection, layer: str, items: List[Dict[str, Any]], geometry: str = "area",
               device: str = "") -> List[Dict[str, Any]]:
    """The fields every shape of a kind can have (text, number, choice, date, yes or no). Values live in each shape's
    attrs.fields, so adding or removing a field never touches the farm file's tables."""
    layer = str(layer or "").strip()[:40]
    if not layer:
        raise ValueError("which kind?")
    clean: List[Dict[str, Any]] = []
    keys = set()
    for f in items or []:
        label = str((f or {}).get("label") or "").strip()[:60]
        if not label:
            continue
        key = str(f.get("key") or "").strip()[:40] or "".join(c if c.isalnum() else "_" for c in label.lower()).strip("_")[:40]
        if not key or key in keys:
            raise ValueError("two fields can't have the same name: %s" % label)
        keys.add(key)
        t = f.get("type") if f.get("type") in FIELD_TYPES else "text"
        d: Dict[str, Any] = {"key": key, "label": label, "type": t}
        if t == "choice":
            d["choices"] = [str(c).strip()[:60] for c in (f.get("choices") or []) if str(c).strip()][:40]
            if not d["choices"]:
                raise ValueError("give %s some choices" % label)
        if f.get("unit"):
            d["unit"] = str(f["unit"])[:12]
        clean.append(d)
    now = _s._now()
    if con.execute("SELECT 1 FROM layer_defs WHERE uid=?", (layer,)).fetchone():
        con.execute("UPDATE layer_defs SET fields_json=?, updated_at=?, deleted_at=NULL WHERE uid=?", (json.dumps(clean), now, layer))
    else:
        geom = geometry if geometry in ("point", "line", "area") else "area"
        con.execute("INSERT INTO layer_defs (uid, created_at, updated_at, device_uid, name, geometry, origin, fields_json) "
                    "VALUES (?,?,?,?,?,?,'custom',?)", (layer, now, now, device or None, _label(layer).capitalize(), geom, json.dumps(clean)))
    con.commit()
    return clean


def new_uid() -> str:
    return _ids.uuid4().hex
