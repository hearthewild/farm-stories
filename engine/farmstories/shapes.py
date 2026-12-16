"""Things put on the farm map by hand: a plant where you stand, a point (tank, borewell, hive), a line walked or
tapped (fence, path, pipe), an area walked or tapped (plot, bed, grove, the farm's boundary).

The phone sends them with its GPS fixes (POST /sync/shapes, safe to repeat: everything is keyed by its uid); the
computer's map sends one at a time (/map/shapes). Geometry is GeoJSON in WGS84, as the GPS gives it.

A shape that is removed keeps its row with `deleted_at` set, like every other synced row, so a phone that still has
it can't bring it back by accident and its history stays.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .gpkg import blob_to_geojson, geojson_to_wkb, make_blob, polygon_contains
from . import journal as _j
from . import ids as _ids

# What each map table holds, and the kinds offered for it. Any other word is kept as the owner typed it.
KINDS: Dict[str, List[Tuple[str, str]]] = {
    "areas": [("land", "The farm's boundary"), ("plot", "Plot"), ("grove", "Grove"), ("bed", "Bed"),
              ("water", "Pond or water"), ("building", "Building"), ("compost", "Compost place"),
              ("nursery", "Nursery"), ("road", "Road or yard"), ("wild", "Left wild")],
    "spots": [("tank", "Tank"), ("borewell", "Borewell or well"), ("valve", "Valve"), ("sensor", "Sensor"), ("switch", "Light or switch"),
              ("hive", "Bee hive"), ("equipment", "Equipment"), ("gate", "Gate"), ("marker", "Marker or stone"),
              ("nest", "Nest"), ("other", "Something else")],
    "lines": [("fence", "Fence"), ("path", "Path"), ("irrigation_line", "Pipe"), ("swale", "Swale or trench"),
              ("hedge", "Hedge or live fence"), ("stream", "Stream"), ("other", "Something else")],
}
GEOM = {"areas": "Polygon", "spots": "Point", "lines": "LineString"}
FIELDS = ("name", "layer", "notes")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _num(v: Any, what: str) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s is not a number" % what)
    if math.isnan(f) or math.isinf(f):
        raise ValueError("%s is not a number" % what)
    return f


def _pt(c: Any) -> List[float]:
    if not isinstance(c, (list, tuple)) or len(c) < 2:
        raise ValueError("a point needs a longitude and a latitude")
    lon, lat = _num(c[0], "longitude"), _num(c[1], "latitude")
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("that point is off the globe (longitude first, then latitude)")
    return [round(lon, 7), round(lat, 7)]


def clean_geometry(table: str, g: Any) -> Dict[str, Any]:
    """Checks a GeoJSON geometry fits the table; closes an area's rings and drops repeated points. Holes are kept."""
    if not isinstance(g, dict) or "coordinates" not in g:
        raise ValueError("a shape needs its geometry")
    want = GEOM[table]
    if g.get("type") != want:
        raise ValueError("a %s is a %s, not a %s" % (table[:-1], want, g.get("type")))
    if want == "Point":
        return {"type": "Point", "coordinates": _pt(g["coordinates"])}

    def points(cs: Any) -> List[List[float]]:
        pts: List[List[float]] = []
        for c in cs or []:
            p = _pt(c)
            if not pts or p != pts[-1]:
                pts.append(p)
        return pts

    if want == "LineString":
        pts = points(g["coordinates"])
        if len(pts) < 2:
            raise ValueError("a line needs at least two points")
        return {"type": "LineString", "coordinates": pts}
    rings = []
    for n, cs in enumerate(g["coordinates"] or [[]]):
        pts = points(cs)
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts.pop()
        if len(pts) >= 3:
            rings.append(pts + [pts[0]])
        elif n == 0:
            raise ValueError("an area needs at least three points")
    return {"type": "Polygon", "coordinates": rings}


def in_pieces(g: Optional[Dict[str, Any]]) -> Optional[str]:
    """Why the map's tools can't redraw or split this area (it has a hole, or is in several pieces), or None."""
    if g and g["type"] == "MultiPolygon":
        return "this area is in %d separate pieces" % len(g["coordinates"])
    if g and g["type"] == "Polygon" and len(g["coordinates"]) > 1:
        return "this area has a hole in it"
    return None


def _metres(lat: float) -> Tuple[float, float]:
    return 111320.0 * math.cos(math.radians(lat)), 110540.0


def measure(g: Dict[str, Any]) -> Dict[str, float]:
    """Area in m² and perimeter in m (areas) or length in m (lines), on a flat local projection: right to a few parts
    in a thousand at farm size. Holes are taken off."""
    if g["type"] in ("Polygon", "MultiPolygon"):
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        pts = [c for rings in polys for c in rings[0]] or [[0, 0]]
        kx, ky = _metres(sum(c[1] for c in pts) / len(pts))
        a = per = 0.0
        for rings in polys:
            for n, ring in enumerate(rings):
                ra = sum((x1 * kx) * (y2 * ky) - (x2 * kx) * (y1 * ky) for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:]))
                a += abs(ra) / 2 * (1 if n == 0 else -1)
                if n == 0:
                    per += sum(math.hypot((x2 - x1) * kx, (y2 - y1) * ky) for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:]))
        return {"area_m2": round(max(a, 0.0), 1), "perimeter_m": round(per, 1)}
    if g["type"] == "LineString":
        cs = g["coordinates"]
        kx, ky = _metres(sum(c[1] for c in cs) / len(cs))
        return {"length_m": round(sum(math.hypot((x2 - x1) * kx, (y2 - y1) * ky) for (x1, y1, *_), (x2, y2, *_) in zip(cs, cs[1:])), 1)}
    return {}


# Areas laid over the others that never hold plants themselves: the farm's boundary, and the parts one valve waters.
OVERLAYS = ("land", "irrigation_zone")


def _inside(con: sqlite3.Connection, lon: float, lat: float, skip: str = "") -> Optional[str]:
    """The smallest live area that holds the point, leaving out the farm's boundary and irrigation zones."""
    best: Tuple[float, Optional[str]] = (float("inf"), None)
    for uid, layer, blob in con.execute("SELECT uid, layer, geom FROM areas WHERE deleted_at IS NULL AND geom IS NOT NULL"):
        if uid == skip or layer in OVERLAYS:
            continue
        g = blob_to_geojson(blob)
        if g and g["type"] in ("Polygon", "MultiPolygon") and polygon_contains(g, lon, lat):
            m = measure(g).get("area_m2", 0)
            if m < best[0]:
                best = (m, uid)
    return best[1]


# what an area holds by name only: where it stands doesn't say so
HELD = {
    "plantings": "SELECT uid FROM plantings WHERE area_uid=? AND spot_uid IS NULL AND deleted_at IS NULL",
    "lines": "SELECT uid FROM lines WHERE area_uid=? AND deleted_at IS NULL",
    "areas": "SELECT uid FROM areas WHERE parent_uid=? AND deleted_at IS NULL",
}


def _keep_version(con: sqlite3.Connection, table: str, old: Dict[str, Any], why: str, device: str = "",
                  held: Optional[Dict[str, List[str]]] = None) -> None:
    """Keeps a shape as it was, before it is changed, split, merged or removed. held: what is filed under an area only
    by name (not by where it stands), so an area put back gets it back too."""
    now = _now()
    g = old.get("geometry")
    con.execute("INSERT INTO shape_versions (uid, created_at, updated_at, device_uid, shape_table, shape_uid, at, why, layer, "
                "name, parent_uid, notes, attrs, was_deleted, geom) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (_ids.uuid4().hex, now, now, device or None, table, old["uid"], now, why, old.get("layer"), old.get("name"),
                 old.get("parent_uid") if table == "areas" else old.get("area_uid"), old.get("notes"),
                 json.dumps(dict(old.get("attrs") or {}, **({"held": held} if held else {}))), old.get("deleted_at"), make_blob(geojson_to_wkb(g)) if g else None))


def _bbox(gs: List[Optional[Dict[str, Any]]]) -> Optional[Tuple[float, float, float, float]]:
    pts: List[Any] = []
    for g in gs:
        if not g:
            continue
        c = g["coordinates"]
        polys = [c] if g["type"] == "Polygon" else c if g["type"] == "MultiPolygon" else []
        pts += [p for rings in polys for p in rings[0]]
    if not pts:
        return None
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def _refile(con: sqlite3.Connection, uid: str, layer: str, before: Optional[Dict[str, Any]], after: Optional[Dict[str, Any]]) -> int:
    """After an area is drawn, reshaped or removed: plants that left it go to the smallest area still holding them,
    and plants now inside it move in if it is smaller than where they were filed. Others stay as they are, so a
    change in one corner never re-files the rest of the farm. Returns how many spots moved."""
    if layer in OVERLAYS:
        return 0
    box = _bbox([before, after])
    if not box:
        return 0
    x0, y0, x1, y1 = box
    size = measure(after).get("area_m2", 0) if after else 0
    sizes: Dict[str, float] = {}

    def size_of(a: str) -> float:
        if a not in sizes:
            r = con.execute("SELECT geom FROM areas WHERE uid=? AND deleted_at IS NULL", (a,)).fetchone()
            g = blob_to_geojson(r[0]) if r and r[0] else None
            sizes[a] = measure(g).get("area_m2", 0) if g else float("inf")
        return sizes[a]

    moved = 0
    for s_uid, cur, blob in con.execute("SELECT uid, area_uid, geom FROM spots WHERE deleted_at IS NULL AND geom IS NOT NULL").fetchall():
        g = blob_to_geojson(blob)
        if not g or g["type"] != "Point":
            continue
        lon, lat = g["coordinates"][0], g["coordinates"][1]
        if not (x0 <= lon <= x1 and y0 <= lat <= y1):
            continue
        now_in = bool(after) and polygon_contains(after, lon, lat)
        new = cur
        if cur == uid and not now_in:
            new = _inside(con, lon, lat, skip=uid)
        elif now_in and cur != uid and (not cur or size < size_of(cur)):
            new = uid
        if new != cur:
            moved += 1
            con.execute("UPDATE spots SET area_uid=?, updated_at=? WHERE uid=?", (new, _now(), s_uid))
            con.execute("UPDATE plantings SET area_uid=?, updated_at=? WHERE spot_uid=? AND deleted_at IS NULL "
                        "AND status IN ('alive','planned')", (new, _now(), s_uid))
    return moved


def _refile_kept(con: sqlite3.Connection, uid: str, was: Optional[str], before: Optional[Dict[str, Any]],
                 layer: str, after: Optional[Dict[str, Any]]) -> None:
    """_refile for an area whose kind may have changed too: one that becomes the farm's boundary or a zone gives its
    plants up to the areas under it, and one that stops being it takes them in."""
    if layer in OVERLAYS and was and was not in OVERLAYS:
        _refile(con, uid, was, before, None)
    else:
        _refile(con, uid, layer, before, after)


def _row(con: sqlite3.Connection, table: str, uid: str) -> Optional[Dict[str, Any]]:
    con.row_factory = sqlite3.Row
    try:
        r = con.execute("SELECT * FROM %s WHERE uid=?" % table, (uid,)).fetchone()
    finally:
        con.row_factory = None
    if not r:
        return None
    d = dict(r)
    blob = d.pop("geom", None)
    d["geometry"] = blob_to_geojson(blob) if blob else None
    d["attrs"] = json.loads(d.get("attrs") or "{}")
    d.pop("fid", None)
    d["table"] = table
    return d


def _table_for(body: Dict[str, Any]) -> str:
    t = body.get("table")
    if isinstance(t, str) and t in GEOM:
        return t
    g = body.get("geometry")
    gt = g.get("type") if isinstance(g, dict) else None
    for k, v in GEOM.items():
        if v == gt:
            return k
    raise ValueError("say whether this is an area, a line or a point")


def save_shape(con: sqlite3.Connection, body: Dict[str, Any], device: str = "", commit: bool = True) -> Dict[str, Any]:
    """Adds a shape, or changes the one with this uid. Unknown fields are ignored."""
    table = _table_for(body)
    uid = str(body.get("uid") or _ids.uuid4().hex)[:64]
    old = _row(con, table, uid)
    if old and old.get("deleted_at"):
        return old  # removed on the computer: a phone's late copy doesn't bring it back
    g = clean_geometry(table, body["geometry"]) if body.get("geometry") else (old or {}).get("geometry")
    if not g and not (old and table == "areas"):  # an area known only by name (from papers or QGIS) can be edited too
        raise ValueError("a shape needs its geometry")
    layer = str(body.get("layer") or (old or {}).get("layer") or "").strip()[:40]
    if not layer:
        raise ValueError("say what it is (a plot, a fence, a tank…)")
    name = body.get("name", (old or {}).get("name"))
    name = (str(name).strip()[:120] or None) if name is not None else None
    notes = body.get("notes", (old or {}).get("notes"))
    notes = (str(notes).strip()[:4000] or None) if notes is not None else None
    attrs = dict((old or {}).get("attrs") or {})
    attrs.update(measure(g) if g else {})
    for k in ("accuracy_m", "how"):
        if body.get(k) is not None:
            attrs[k] = body[k]  # how: walked | tapped | drawn; accuracy_m: the GPS's worst fix while making it
    _details(attrs, body)
    now = _now()
    blob = make_blob(geojson_to_wkb(g)) if g else None
    moved_shape = bool(old) and old.get("geometry") != g
    if moved_shape and table == "areas" and body.get("why") != "merged" and len(g["coordinates"]) == 1:
        whole = in_pieces(old.get("geometry"))     # an outline drawn over it would fill the hole, or drop a piece
        if whole:
            raise ValueError("%s, so its outline can't be changed here: change it in QGIS" % whole)
    if moved_shape:
        attrs.pop("placeholder", None)     # a placeholder from the Watering page, now drawn where it really is
    if old:
        before = (old.get("layer"), old.get("name"), old.get("notes"), old.get("attrs"),
                  old.get("parent_uid") if table == "areas" else old.get("area_uid"))
        parent0 = body.get("parent_uid", old.get("parent_uid")) if table == "areas" else body.get("area_uid") or old.get("area_uid")
        if moved_shape or before != (layer, name, notes, attrs, parent0):
            _keep_version(con, table, old, str(body.get("why") or ("reshaped" if moved_shape else "details")), device)
        else:     # saved with nothing changed: no version, and nothing for Undo to take back
            if commit:
                con.commit()
            return old
    if table == "areas":
        parent = body.get("parent_uid", (old or {}).get("parent_uid"))
        seen, up = {uid}, parent
        while up:
            if up in seen:
                raise ValueError("an area can't be part of itself")
            seen.add(up)
            r = con.execute("SELECT parent_uid FROM areas WHERE uid=?", (up,)).fetchone()
            up = r[0] if r else None
        if old:
            con.execute("UPDATE areas SET layer=?, name=?, parent_uid=?, notes=?, attrs=?, geom=?, updated_at=?, device_uid=? WHERE uid=?",
                        (layer, name, parent, notes, json.dumps(attrs), blob, now, device or old.get("device_uid"), uid))
        else:
            con.execute("INSERT INTO areas (uid, created_at, updated_at, device_uid, layer, name, parent_uid, notes, attrs, geom) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)", (uid, now, now, device or None, layer, name, parent, notes, json.dumps(attrs), blob))
        if g and (moved_shape or not old or old.get("layer") != layer):
            _refile_kept(con, uid, (old or {}).get("layer"), (old or {}).get("geometry"), layer, g)
    else:
        c = g["coordinates"] if table == "spots" else g["coordinates"][len(g["coordinates"]) // 2]
        area = body.get("area_uid") or ((old or {}).get("area_uid") if old and not moved_shape else _inside(con, c[0], c[1]))
        if table == "spots" and old and area != old.get("area_uid"):
            con.execute("UPDATE plantings SET area_uid=?, updated_at=? WHERE spot_uid=? AND deleted_at IS NULL "
                        "AND status IN ('alive','planned')", (area, now, uid))
        if old:
            con.execute("UPDATE %s SET layer=?, name=?, area_uid=?, notes=?, attrs=?, geom=?, updated_at=?, device_uid=? WHERE uid=?" % table,
                        (layer, name, area, notes, json.dumps(attrs), blob, now, device or old.get("device_uid"), uid))
        else:
            con.execute("INSERT INTO %s (uid, created_at, updated_at, device_uid, layer, name, area_uid, notes, attrs, geom) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)" % table, (uid, now, now, device or None, layer, name, area, notes, json.dumps(attrs), blob))
    if commit:
        con.commit()
    return _row(con, table, uid)  # type: ignore[return-value]


def remove_shape(con: sqlite3.Connection, table: str, uid: str, device: str = "", why: str = "removed",
                 commit: bool = True, into: Optional[str] = None) -> Dict[str, Any]:
    """Takes a shape off the map. Its row stays (with deleted_at) and so does a version, so it can be put back. An area's
    plants are filed under the next area that holds them, or under `into` (the area it was joined to); a spot with a
    living plant on it can't go."""
    if table not in GEOM:
        raise KeyError(table)
    old = _row(con, table, uid)
    if not old:
        raise KeyError(uid)
    if old.get("deleted_at"):
        return {"removed": uid}
    if table == "spots" and con.execute("SELECT 1 FROM plantings WHERE spot_uid=? AND deleted_at IS NULL AND status IN ('alive','planned') LIMIT 1", (uid,)).fetchone():
        raise ValueError("a living plant is recorded here: end it or move it first")
    held = {k: [r[0] for r in con.execute(q, (uid,))] for k, q in HELD.items()} if table == "areas" else {}
    _keep_version(con, table, old, why, device, {k: v for k, v in held.items() if v})
    now = _now()
    con.execute("UPDATE %s SET deleted_at=?, updated_at=? WHERE uid=?" % table, (now, now, uid))
    if table == "areas":
        if into:
            for t in ("spots", "lines", "plantings"):
                con.execute("UPDATE %s SET area_uid=?, updated_at=? WHERE area_uid=? AND deleted_at IS NULL" % t, (into, now, uid))
        elif old.get("geometry"):
            _refile(con, uid, old["layer"], old["geometry"], None)
        con.execute("UPDATE plantings SET area_uid=NULL, updated_at=? WHERE area_uid=? AND spot_uid IS NULL AND deleted_at IS NULL", (now, uid))
        con.execute("UPDATE areas SET parent_uid=CASE WHEN ? IS NULL OR uid=? THEN ? ELSE ? END, updated_at=? "
                    "WHERE parent_uid=? AND deleted_at IS NULL", (into, into, old.get("parent_uid"), into, now, uid))
    if commit:
        con.commit()
    return {"removed": uid}


def give_back(con: sqlite3.Connection, uid: str, parent: Optional[str] = None) -> None:
    """An area put back after it was removed (or joined to another) gets back what was filed under it only by name,
    unless that has been filed somewhere else since."""
    r = con.execute("SELECT attrs, parent_uid FROM shape_versions WHERE shape_table='areas' AND shape_uid=? AND deleted_at IS NULL "
                    "AND was_deleted IS NULL ORDER BY at DESC, fid DESC LIMIT 1", (uid,)).fetchone()
    held = json.loads(r[0] or "{}").get("held") if r else None
    if not held:
        return
    was = con.execute("SELECT json_extract(attrs, '$.merged_into') FROM areas WHERE uid=?", (uid,)).fetchone()
    into, now = was[0] if was else None, _now()
    for t, col, left in (("plantings", "area_uid", None), ("lines", "area_uid", None), ("areas", "parent_uid", r[1])):
        for x in held.get(t) or []:
            if x == parent:     # it goes back under this one: not both ways
                continue
            con.execute("UPDATE %s SET %s=?, updated_at=? WHERE uid=? AND uid<>? AND deleted_at IS NULL AND (%s IS ? OR %s IS ?)"
                        % (t, col, col, col), (uid, now, x, uid, left, into or left))


def _details(attrs: Dict[str, Any], body: Dict[str, Any]) -> None:
    """The owner's own details on a shape: planned or there, its height, when it was made, and the kind's fields."""
    if "planned" in body:
        if body["planned"]:
            attrs["planned"] = True
        else:
            attrs.pop("planned", None)
    if "height_m" in body:
        if body["height_m"] in (None, ""):
            attrs.pop("height_m", None)
        else:
            h = _num(body["height_m"], "height")
            if not 0 < h < 200:
                raise ValueError("a height between 0 and 200 m, please")
            attrs["height_m"] = round(h, 2)
    if "made_on" in body:
        if body["made_on"] in (None, ""):
            attrs.pop("made_on", None)
        else:
            attrs["made_on"] = dt.date.fromisoformat(str(body["made_on"])[:10]).isoformat()
    if isinstance(body.get("fields"), dict):
        f = dict(attrs.get("fields") or {})
        for k, v in body["fields"].items():
            k = str(k)[:40]
            if v in (None, ""):
                f.pop(k, None)
            elif isinstance(v, (bool, int, float)):
                f[k] = v
            else:
                f[k] = str(v)[:400]
        if f:
            attrs["fields"] = f
        else:
            attrs.pop("fields", None)


def plant_here(con: sqlite3.Connection, body: Dict[str, Any], device: str = "", commit: bool = True) -> Dict[str, Any]:
    """A plant at a GPS point: a new plant spot and a planting on it ('Planted' with its day). Repeating with the
    same planting uid changes nothing."""
    puid = str(body.get("planting_uid") or _ids.uuid4().hex)[:64]
    have = con.execute("SELECT spot_uid FROM plantings WHERE uid=? AND deleted_at IS NULL", (puid,)).fetchone()
    if have and body.get("place") and not have[0]:
        # A plant the farm already has but not on the map (often one from farmOS): put it here, nothing new made.
        from . import plants as _pl
        _pl.edit(con, puid, {"place": {"lon": body.get("lon"), "lat": body.get("lat"), "accuracy_m": body.get("accuracy_m"),
                                       "how": body.get("how"), "spot_uid": body.get("spot_uid")}}, device, commit=commit)
        return {"planting_uid": puid, "placed": True}
    if con.execute("SELECT 1 FROM plantings WHERE uid=?", (puid,)).fetchone():
        _move_on_repeat(con, puid, have[0] if have else None, body, device)
        return {"planting_uid": puid, "repeat": True}
    what = str(body.get("species") or body.get("what") or "").strip()
    if not what:
        raise ValueError("say what was planted")
    spot = save_shape(con, {"table": "spots", "uid": body.get("spot_uid"), "layer": "plant_spot",
                            "geometry": {"type": "Point", "coordinates": [body.get("lon"), body.get("lat")]},
                            "accuracy_m": body.get("accuracy_m"), "how": "tapped" if body.get("how") == "tapped" else "gps"}, device, commit=False)
    sp = _j._species(con, what, True, device, loose=False)
    name = con.execute("SELECT common_name FROM species WHERE uid=?", (sp,)).fetchone()[0]
    label = name  # its number among plants of its kind comes from the farm file (schema.NUMBER_TRIGGER)
    day = str(body.get("planted_on") or dt.date.today().isoformat())[:10]
    dt.date.fromisoformat(day)
    try:
        count = max(1, int(body.get("count") or 1))
    except (TypeError, ValueError):
        raise ValueError("how many plants?")
    now = _now()
    how = body.get("how") if body.get("how") in ("gps", "tapped") else "gps"   # tapped: put on the map by hand
    attrs = {"how": how}
    # As QGIS kept them: a climber goes up a tree (the one picked, or the nearest free tree within a few metres), a
    # cutting knows its mother plant, and a height or a look is its first moment.
    from . import plants as _pl
    form, layer = con.execute("SELECT growth_form, canopy_layer FROM species WHERE uid=?", (sp,)).fetchone()
    support = _pl._plant_ref(con, body.get("support_uid"), puid, "support tree")
    if not support and body.get("support") != "none" and _pl._db.is_climber(form, layer):
        support = _pl.support_for(con, float(body.get("lon")), float(body.get("lat")))
    mother = _pl._plant_ref(con, body.get("mother_uid"), puid, "mother plant")
    height = _pl.height(body["height_m"]) if body.get("height_m") not in (None, "") else None
    health = str(body.get("health") or "").strip().capitalize() or None
    if health and health not in _pl.HEALTH:
        raise ValueError("health is Healthy or Stressed")
    nickname = str(body.get("nickname") or "").strip()[:60] or None
    con.execute("INSERT INTO plantings (uid, created_at, updated_at, device_uid, spot_uid, area_uid, species_uid, label, variety, "
                "source, count, planted_on, status, support_uid, mother_uid, nickname, notes, attrs) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'alive',?,?,?,?,?)",
                (puid, now, now, device or None, spot["uid"], spot.get("area_uid"), sp, label, (body.get("variety") or None),
                 (body.get("source") or None), count, day, support, mother, nickname, body.get("notes") or None,
                 json.dumps(attrs)))
    if height or health:
        m = {k: v for k, v in (("height_m", height), ("health_status", health)) if v}
        con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, subject_uid, origin, attrs) "
                    "VALUES (?,?,?,?,?,?,'planting',?, 'manual', ?)",
                    (_ids.uuid4().hex, now, now, device or None, day + "T12:00:00Z", "measured" if height else "observation",
                     puid, json.dumps(m)))
    con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, subject_uid, notes, origin, attrs) "
                "VALUES (?,?,?,?,?,'planted','planting',?,?, 'manual', ?)",
                (_ids.uuid4().hex, now, now, device or None, day, puid, body.get("notes") or None, json.dumps({"how": how})))
    if commit:
        con.commit()
    number = con.execute("SELECT number FROM plantings WHERE uid=?", (puid,)).fetchone()[0]
    return {"planting_uid": puid, "spot_uid": spot["uid"], "label": label, "number": number,
            "area_uid": spot.get("area_uid"), "support_uid": support}


def _move_on_repeat(con: sqlite3.Connection, puid: str, spot: Optional[str], body: Dict[str, Any], device: str) -> None:
    """A phone sends a plant again because the answer was lost. If it was put in its right place on the phone meanwhile,
    and nobody has moved it here since, it goes there."""
    if not spot or not all(isinstance(body.get(k), (int, float)) for k in ("lon", "lat")):
        return
    r = con.execute("SELECT s.geom, s.created_at, s.updated_at, p.device_uid FROM spots s JOIN plantings p ON p.uid=? WHERE s.uid=? AND s.deleted_at IS NULL",
                    (puid, spot)).fetchone()
    if not r or r[1] != r[2] or (r[3] or "") != (device or ""):
        return
    at = blob_to_geojson(r[0])["coordinates"]
    if abs(at[0] - body["lon"]) < 5e-6 and abs(at[1] - body["lat"]) < 5e-6:
        return
    from . import plants as _pl
    _pl.edit(con, puid, {"move": {"lon": body["lon"], "lat": body["lat"], "accuracy_m": body.get("accuracy_m"), "how": body.get("how")}},
             device, commit=False)


def take_batch(con: sqlite3.Connection, body: Dict[str, Any], device: str = "") -> Dict[str, Any]:
    """The phone's batch: {"shapes": [...], "plants": [...]}. Each one is kept or refused on its own."""
    ok: List[str] = []
    bad: Dict[str, str] = {}
    for s in body.get("shapes") or []:
        try:
            ok.append(save_shape(con, s, device, commit=False)["uid"])
        except (ValueError, KeyError, TypeError) as e:
            bad[str(s.get("uid"))] = str(e)
    for p in body.get("plants") or []:
        con.execute("SAVEPOINT phone_plant")   # all of a plant or none of it: a refused one leaves no spot behind
        try:
            plant_here(con, p, device, commit=False)
            con.execute("RELEASE phone_plant")
            ok.append(str(p.get("planting_uid")))
        except (ValueError, KeyError, TypeError) as e:
            con.execute("ROLLBACK TO phone_plant")
            con.execute("RELEASE phone_plant")
            bad[str(p.get("planting_uid"))] = str(e)
    con.commit()
    return {"accepted": ok, "refused": bad}


def kinds() -> Dict[str, Any]:
    return {t: [{"value": v, "label": l} for v, l in ks] for t, ks in KINDS.items()}
