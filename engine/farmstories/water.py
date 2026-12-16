"""Water on the farm: what is stored, what the roofs can catch, what the land keeps, and what is planned.

Water works live on the farm map's own layers, so they show on every map: ponds, wells and bunds in `areas`
(layer 'water'), tanks, borewells and percolation pits in `spots`, swales, check dams, contour trenches and streams
in `lines`. Each work carries its size and its state (planned, being dug, built) in its attributes; storage is
worked out from the size and shape when no capacity is typed in.

The numbers are estimates, and every one says how it was worked out:
- storage: pond = surface area x depth x 0.6 (sloping sides); well = pi r^2 x depth; swale = length x 2/3 width x
  depth (a parabola); trench and pit = length x width x depth; check dam = width x height x backwater length / 3,
  where the backwater length is height / slope of the stream bed.
- rooftop harvest: roof area x rain x 0.8 (what a roof sheds after splash and first flush).
- what the land keeps: the USDA SCS curve-number method on each day's rain, for the land's cover, then what the
  built earthworks catch of the run-off (they are taken to be empty again by the next day).
- carbon: soil organic carbon from the latest soil test (OC% x bulk density 1.3 g/cm3 x 30 cm), and the woody growth
  of the plants put in, by canopy layer and age (rough yearly rates for tropical agroforestry)."""
import datetime as dt
import io
import json
import math
import os
import re
import sqlite3
import zipfile
from xml.etree.ElementTree import ParseError as ET_ParseError
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

from .gpkg import blob_to_geojson, geojson_to_wkb, make_blob
from . import ids as _ids

# kind -> (table, layer, geometry, label)
KINDS: Dict[str, Tuple[str, str, str, str]] = {
    "pond": ("areas", "water", "area", "Pond"),
    "well": ("areas", "water", "area", "Open well"),
    "bund": ("areas", "water", "area", "Bund or trench"),
    "tank": ("spots", "tank", "point", "Tank or sump"),
    "borewell": ("spots", "borewell", "point", "Borewell"),
    "pit": ("spots", "percolation_pit", "point", "Percolation pit"),
    "swale": ("lines", "swale", "line", "Swale"),
    "trench": ("lines", "contour_trench", "line", "Contour trench"),
    "check_dam": ("lines", "check_dam", "line", "Check dam"),
    "stream": ("lines", "stream", "line", "Stream or drain"),
    "roof": ("areas", "building", "area", "Roof"),
}
NEW_LAYERS = [("Percolation pits", "point", "percolation_pit"), ("Swales", "line", "swale"),
              ("Contour trenches", "line", "contour_trench"), ("Check dams", "line", "check_dam"),
              ("Streams and drains", "line", "stream")]
STATES = ("idea", "planned", "digging", "built")
ROOF_RUNOFF = 0.8
# Curve numbers for hydrologic soil group C (red laterite and clay loams of the Deccan hills), by cover.
COVERS = {"bare": ("Mostly bare or newly cleared", 87), "grass": ("Grass, crops or young plantings", 79),
          "orchard": ("Orchard or young food forest, mulched", 73), "forest": ("Dense food forest or woods with deep litter", 70)}
# Rough woody carbon gained a year by one plant (kg C), by canopy layer, for its first 30 years.
LAYER_KG_C_YEAR = {"emergent": 12.0, "high": 12.0, "canopy": 8.0, "high canopy": 10.0, "sub-canopy": 4.0, "low tree": 3.0, "understory": 2.0,
                   "medium": 3.0, "shrub": 1.0, "low": 0.6, "herb": 0.1, "herbaceous": 0.1, "ground": 0.05,
                   "groundcover": 0.05, "vine": 0.8, "climber": 0.8, "root": 0.1, "rhizosphere": 0.05}
CO2_PER_C = 44.0 / 12.0
# Soil: (label, plant-available water in mm per metre of soil). FAO-56 table 19, middle values.
SOILS = {"sandy": ("Sandy or gravelly", 70), "red_loam": ("Red loam (laterite)", 120), "loam": ("Loam or silt loam", 160),
         "clay_loam": ("Clay loam", 180), "clay": ("Black clay", 200)}
METHODS = {"drip": ("Drip", 0.9), "basin": ("Basin or hose", 0.65), "can": ("Bucket or can", 0.75)}
# By canopy layer: (crop factor Kc, crown width when grown in m, years to grow it, root depth m, least litres a day while young)
LAYER_WATER = {"emergent": (0.75, 10, 12, 1.2, 3.0), "canopy": (0.7, 8, 10, 1.0, 2.5), "sub-canopy": (0.7, 5, 6, 0.8, 2.0),
               "understory": (0.65, 3, 4, 0.6, 1.5), "shrub": (0.65, 2, 3, 0.5, 1.0), "climber": (0.75, 1.5, 3, 0.5, 1.0),
               "herb": (0.8, 0.5, 1, 0.3, 0.3), "ground": (0.8, 0.5, 1, 0.2, 0.2), "root": (0.8, 0.5, 1, 0.3, 0.3)}
OPEN_WATER_KC = 1.05


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _num(v: Any) -> Optional[float]:
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ measuring on the ground
def _xy(lon: float, lat: float, lat0: float) -> Tuple[float, float]:
    return (lon * 111320.0 * math.cos(math.radians(lat0)), lat * 110574.0)


def area_m2(g: Optional[Dict[str, Any]]) -> float:
    if not g:
        return 0.0
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"] if g["type"] == "MultiPolygon" else []
    total = 0.0
    for poly in polys:
        for i, ring in enumerate(poly):
            if len(ring) < 3:
                continue
            lat0 = ring[0][1]
            pts = [_xy(x, y, lat0) for x, y, *_ in ring]
            a = abs(sum(pts[j][0] * pts[j + 1][1] - pts[j + 1][0] * pts[j][1] for j in range(len(pts) - 1))) / 2
            total += -a if i else a
    return total


def length_m(g: Optional[Dict[str, Any]]) -> float:
    if not g:
        return 0.0
    lines = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"] if g["type"] == "MultiLineString" else []
    total = 0.0
    for ln in lines:
        for (x1, y1, *_), (x2, y2, *_) in zip(ln, ln[1:]):
            a, b = _xy(x1, y1, y1), _xy(x2, y2, y1)
            total += math.hypot(b[0] - a[0], b[1] - a[1])
    return total


# ------------------------------------------------------------------ the works
def ensure_layers(con: sqlite3.Connection) -> None:
    now = _now()
    for name, geom, key in NEW_LAYERS:
        if not con.execute("SELECT 1 FROM layer_defs WHERE uid=?", (key,)).fetchone():
            con.execute("INSERT INTO layer_defs (name, geometry, origin, fields_json, uid, created_at, updated_at, device_uid) "
                        "VALUES (?,?,'builtin','[]',?,?,?,'desktop')", (name, geom, key, now, now))
    con.commit()


def _kind_of(layer: str, attrs: Dict[str, Any]) -> Optional[str]:
    if attrs.get("water_kind") in KINDS:
        return attrs["water_kind"]
    if layer == "water":
        t = str(attrs.get("feature_type") or "").lower()
        return "well" if "well" in t else "bund" if ("bund" in t or "trench" in t) else "pond"
    return {"tank": "tank", "borewell": "borewell", "percolation_pit": "pit", "swale": "swale", "contour_trench": "trench",
            "check_dam": "check_dam", "stream": "stream", "building": "roof"}.get(layer)


def capacity(kind: str, a: Dict[str, Any], g: Optional[Dict[str, Any]]) -> Tuple[Optional[float], str]:
    """Litres held when full, and how that was worked out."""
    typed = _num(a.get("capacity_liters"))
    if typed:
        return typed, "as typed in"
    d = _num(a.get("depth_m"))
    w = _num(a.get("width_m"))
    if kind == "pond":
        ar = _num(a.get("area_m2")) or area_m2(g)
        if ar and d:
            return ar * d * 0.6 * 1000, "%.0f m² surface × %.1f m deep × 0.6 for sloping sides" % (ar, d)
        return None, "add the depth to work out the volume"
    if kind == "well":
        dia = _num(a.get("diameter_m"))
        wd = _num(a.get("water_depth_m")) or d
        if dia and wd:
            return math.pi * (dia / 2) ** 2 * wd * 1000, "π × (%.1f m ÷ 2)² × %.1f m of water" % (dia, wd)
        ar = area_m2(g)
        if ar and wd:
            return ar * wd * 1000, "%.0f m² mapped × %.1f m of water" % (ar, wd)
        return None, "add the diameter and the depth of water"
    if kind == "bund":
        ar = area_m2(g)
        if ar and d:
            return ar * d * 0.5 * 1000, "%.0f m² × %.1f m deep × 0.5 (a trench behind a bund)" % (ar, d)
        return None, "add the depth"
    if kind == "pit":
        ln, wd_ = _num(a.get("length_m")), w
        if ln and wd_ and d:
            n = int(_num(a.get("count")) or 1)
            return ln * wd_ * d * 1000 * n, "%s%.1f × %.1f × %.1f m" % ("%d × " % n if n > 1 else "", ln, wd_, d)
        return None, "add length, width and depth"
    if kind in ("swale", "trench"):
        ln = _num(a.get("length_m")) or length_m(g)
        w = w or (1.0 if kind == "swale" else 0.6)
        d = d or (0.5 if kind == "swale" else 0.6)
        f, shape = (2 / 3, "× 2/3 (a curved swale)") if kind == "swale" else (1.0, "")
        if ln:
            return ln * w * d * f * 1000, "%.0f m long × %.1f m wide × %.1f m deep %s" % (ln, w, d, shape)
        return None, "draw it on the map"
    if kind == "check_dam":
        ln = _num(a.get("length_m")) or length_m(g)
        h = _num(a.get("height_m")) or 0.6
        slope = (_num(a.get("bed_slope_pct")) or 5.0) / 100
        if ln:
            back = h / slope
            return ln * h * back / 3 * 1000, "%.0f m across × %.1f m high × %.0f m of backwater ÷ 3 (bed slope %.0f%%)" % (ln, h, back, slope * 100)
        return None, "draw it across the stream"
    return None, ""


def _rows(con: sqlite3.Connection) -> List[Tuple[str, str, str, Optional[str], Dict[str, Any], Optional[Dict[str, Any]], Optional[str]]]:
    out = []
    for table, layers in (("areas", ("water", "building")), ("spots", ("tank", "borewell", "percolation_pit")),
                          ("lines", ("swale", "contour_trench", "check_dam", "stream"))):
        q = "SELECT uid, layer, name, attrs, geom, notes FROM %s WHERE deleted_at IS NULL AND layer IN (%s)" % (table, ",".join("?" * len(layers)))
        for uid, layer, name, attrs, geom, notes in con.execute(q, layers):
            out.append((table, uid, layer, name, json.loads(attrs or "{}"), blob_to_geojson(geom), notes))
    return out


def _latest_readings(con: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for src, at, metric, value, unit in con.execute(
            "SELECT source_uid, at, metric, value, unit FROM readings WHERE deleted_at IS NULL AND metric LIKE 'water_%' ORDER BY at"):
        out.setdefault(src, {})[metric] = {"at": at, "value": value, "unit": unit}
    return out


def roof_info(a: Dict[str, Any], map_m2: float) -> Dict[str, Any]:
    """A roof's parts, each with its own material: measured ones (roof_parts, e.g. from the building's drawings) or,
    failing that, the outline on the farm map in one material (roof_surface)."""
    from . import harvest as _h
    parts = []
    for p in a.get("roof_parts") or []:
        try:
            m2 = float(p.get("m2"))
        except (TypeError, ValueError):
            continue
        if m2 > 0:
            parts.append({"name": str(p.get("name") or "Roof")[:160], "m2": round(m2, 1), "surface": _h.surface(p.get("surface")),
                          "from": "measured"})
    if not parts:
        parts = [{"name": "Outline on the farm map", "m2": round(map_m2, 1), "surface": _h.surface(a.get("roof_surface")),
                  "from": "map"}]
    for p in parts:
        p["label"], p["coeff"] = _h.SURFACES[p["surface"]]
    return {"parts": parts, "roof_m2": round(sum(p["m2"] for p in parts), 1),
            "shed_m2": round(sum(p["m2"] * p["coeff"] for p in parts), 2),
            "material_set": bool(a.get("roof_parts") or a.get("roof_surface")),
            "area_from": a.get("roof_area_from") or ("the farm map" if parts[0]["from"] == "map" else None),
            "same_as": a.get("roof_same_as") or None}


def works(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    reads = _latest_readings(con)
    out = []
    for table, uid, layer, name, a, g, notes in _rows(con):
        kind = _kind_of(layer, a)
        if not kind:
            continue
        cap, how = capacity(kind, a, g)
        built = a.get("water_state") or ("built" if a.get("install_date") or a.get("constructed") or a.get("permanent") == "Yes"
                                         or kind == "roof" or layer in ("water", "tank") else "planned")
        out.append({"uid": uid, "table": table, "layer": layer, "kind": kind, "label": KINDS[kind][3], "name": name,
                    "state": built, "built_on": a.get("built_on") or a.get("install_date") or a.get("constructed"),
                    "capacity_l": round(cap) if cap else None, "how": how, "area_m2": round(area_m2(g), 1) if g and KINDS[kind][2] == "area" else None,
                    "length_m": round(length_m(g), 1) if g and KINDS[kind][2] == "line" else None,
                    "harvest": (bool(a["roof_harvest"]) if "roof_harvest" in a else str(a.get("infra_type") or "").lower() == "house")
                    if kind == "roof" else None,
                    **(roof_info(a, area_m2(g) if g else 0.0) if kind == "roof" else {}),
                    "source": a.get("source"), "notes": notes, "attrs": a, "geometry": g, "readings": reads.get(uid, {})})
    order = list(KINDS)
    return sorted(out, key=lambda w: (order.index(w["kind"]), w["name"] or ""))


def save_work(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    """Add or change a water work. body: uid?, kind, name, geometry (GeoJSON), state, sizes (depth_m, width_m, ...)."""
    ensure_layers(con)
    now = _now()
    sizes = ("depth_m", "width_m", "length_m", "height_m", "diameter_m", "water_depth_m", "capacity_liters", "bed_slope_pct",
             "count", "yield_lph", "pump_hours", "area_m2")
    if body.get("uid"):
        w = next((x for x in works(con) if x["uid"] == body["uid"]), None)
        if not w:
            raise KeyError(body["uid"])
        a = dict(w["attrs"])
        table = w["table"]
    else:
        kind = body.get("kind")
        if kind not in KINDS or kind == "roof":
            raise ValueError("the kind is one of: %s" % ", ".join(k for k in KINDS if k != "roof"))
        table, layer, _, _ = KINDS[kind]
        a = {"water_kind": kind}
        if not body.get("geometry"):
            raise ValueError("place it on the map")
    for k in sizes:
        if k in body:
            v = _num(body[k])
            if v is not None and v < 0:
                raise ValueError("%s can't be negative" % k)
            if v is None:
                a.pop(k, None)
            else:
                a[k] = v
    if "state" in body:
        if body["state"] not in STATES:
            raise ValueError("the state is one of: %s" % ", ".join(STATES))
        a["water_state"] = body["state"]
        if body["state"] == "built" and not a.get("built_on"):
            a["built_on"] = dt.date.today().isoformat()
    if "built_on" in body:
        a["built_on"] = body["built_on"] or None
    if "harvest" in body:
        a["roof_harvest"] = bool(body["harvest"])
    if "roof_surface" in body:
        from . import harvest as _h
        if body["roof_surface"] and body["roof_surface"] not in _h.SURFACES:
            raise ValueError("the roof is one of: %s" % ", ".join(_h.SURFACES))
        a["roof_surface"] = body["roof_surface"] or None
    if "roof_parts" in body:
        from . import harvest as _h
        parts = []
        for p in body["roof_parts"] or []:
            m2 = _num(p.get("m2"))
            if m2 is None or m2 <= 0:
                raise ValueError("each part of the roof needs an area in m²")
            if p.get("surface") not in _h.SURFACES:
                raise ValueError("the roof is one of: %s" % ", ".join(_h.SURFACES))
            parts.append({"name": str(p.get("name") or "Roof")[:160], "m2": round(m2, 2), "surface": p["surface"]})
        if parts:
            a["roof_parts"] = parts
        else:
            a.pop("roof_parts", None)
    if "roof_area_from" in body:
        a["roof_area_from"] = (str(body["roof_area_from"] or "")[:300]) or None
    if "roof_same_as" in body:
        a["roof_same_as"] = body["roof_same_as"] or None
    if "source" in body:
        a["source"] = (str(body["source"] or "")[:200]) or None
    geom = make_blob(geojson_to_wkb(body["geometry"])) if body.get("geometry") else None
    if body.get("uid"):
        sets, vals = ["attrs=?", "updated_at=?"], [json.dumps(a), now]
        if "name" in body:
            sets.append("name=?"), vals.append(str(body["name"] or "")[:120] or None)
        if "notes" in body:
            sets.append("notes=?"), vals.append(str(body["notes"] or "")[:2000] or None)
        if geom:
            sets.append("geom=?"), vals.append(geom)
        con.execute("UPDATE %s SET %s WHERE uid=?" % (table, ", ".join(sets)), vals + [body["uid"]])
        uid = body["uid"]
    else:
        uid = str(_ids.uuid4())
        a.setdefault("water_state", "planned")
        con.execute("INSERT INTO %s (layer, name, notes, attrs, geom, uid, created_at, updated_at, device_uid) "
                    "VALUES (?,?,?,?,?,?,?,?,'desktop')" % table,
                    (KINDS[body["kind"]][1], str(body.get("name") or KINDS[body["kind"]][3])[:120],
                     (str(body.get("notes") or "")[:2000]) or None, json.dumps(a), geom, uid, now, now))
    con.commit()
    return next(x for x in works(con) if x["uid"] == uid)


def remove_work(con: sqlite3.Connection, uid: str) -> Dict[str, Any]:
    w = next((x for x in works(con) if x["uid"] == uid), None)
    if not w:
        raise KeyError(uid)
    if w["kind"] == "roof":
        raise ValueError("roofs are buildings: change them on the farm map")
    now = _now()
    con.execute("UPDATE %s SET deleted_at=?, updated_at=? WHERE uid=?" % w["table"], (now, now, uid))
    con.commit()
    return {"ok": True}


def add_reading(con: sqlite3.Connection, uid: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """A water level (m of water) or depth to water (m below the top) taken on a day."""
    metric = body.get("metric") or "water_level_m"
    if metric not in ("water_level_m", "water_depth_below_m", "water_flow_lph"):
        raise ValueError("the reading is water_level_m, water_depth_below_m or water_flow_lph")
    v = _num(body.get("value"))
    if v is None:
        raise ValueError("give the reading as a number")
    if not any(w["uid"] == uid for w in works(con)):
        raise KeyError(uid)
    at = (str(body.get("at") or "")[:10] or dt.date.today().isoformat()) + "T08:00:00Z"
    now = _now()
    con.execute("INSERT INTO readings (source_uid, at, metric, value, unit, attrs, uid, created_at, updated_at, device_uid) "
                "VALUES (?,?,?,?,?,'{}',?,?,?,'desktop')", (uid, at, metric, v, "L/h" if metric.endswith("lph") else "m",
                                                          str(_ids.uuid4()), now, now))
    con.commit()
    return {"readings": [{"at": a, "metric": m, "value": x} for a, m, x in con.execute(
        "SELECT at, metric, value FROM readings WHERE source_uid=? AND deleted_at IS NULL ORDER BY at", (uid,))]}


# ------------------------------------------------------------------ rain, land and carbon
def land_ha(con: sqlite3.Connection) -> Tuple[float, str]:
    typed = _num(json.loads(_meta(con, "water_settings") or "{}").get("land_ha"))
    if typed:
        return typed, "as typed in"
    rows = [(n, json.loads(a or "{}"), blob_to_geojson(g)) for n, a, g in con.execute(
        "SELECT name, attrs, geom FROM areas WHERE layer='land' AND deleted_at IS NULL")]
    tot = [r for r in rows if (r[0] or "").lower() == "total"]
    for n, a, g in tot or rows:
        if _num(a.get("area_ha")):
            if tot:
                return float(a["area_ha"]), "the land records"
    s = sum(_num(a.get("area_ha")) or area_m2(g) / 1e4 for n, a, g in rows)
    return s, "the land records" if s else "no land mapped"


def rain_days(con: sqlite3.Connection, today: Optional[dt.date] = None, online: Optional[bool] = None) -> Tuple[List[float], str, float]:
    """The last 365 days of rain (mm a day): the farm's station where it measured, NASA POWER for the rest (unless
    the farmer left NASA out). Also the usual yearly rain, from every year on record."""
    from . import history as _history
    c = _history.climate(con, today, online)
    return c["rain_days"], c["rain_from"], float(c["normal_year_mm"])


def runoff_mm(p: float, cn: float) -> float:
    s = 25400.0 / cn - 254.0
    ia = 0.2 * s
    return 0.0 if p <= ia else (p - ia) ** 2 / (p - ia + s)


def runoff_year_mm(con: sqlite3.Connection, cn: float = 79, today: Optional[dt.date] = None) -> Tuple[float, float]:
    """Run-off (mm) from a year of rain on land of this curve number, and the year's rain (mm)."""
    rain, _, normal = rain_days(con, today)
    if len(rain) < 300:
        return 0.0, normal
    return sum(runoff_mm(p, cn) for p in rain), sum(rain)


def footprint(con: sqlite3.Connection) -> Tuple[Optional[Tuple[float, float, float, float]], Any]:
    """The farm's outline: its plots if mapped, else everything on the map. Returns the bbox and an inside test."""
    from .gpkg import polygon_contains
    def polys(layers: Tuple[str, ...]) -> List[Dict[str, Any]]:
        q = "SELECT geom FROM areas WHERE deleted_at IS NULL AND layer IN (%s)" % ",".join("?" * len(layers))
        return [g for g in (blob_to_geojson(b) for (b,) in con.execute(q, layers)) if g and g["type"] in ("Polygon", "MultiPolygon")]
    ps = polys(("plot",)) or polys(("grove", "water", "building", "compost", "road", "bed"))
    xs, ys = [], []
    for g in ps:
        for poly in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]):
            for x, y, *_ in poly[0]:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None, lambda x, y: False
    return (min(xs), min(ys), max(xs), max(ys)), lambda x, y: any(polygon_contains(g, x, y) for g in ps)


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    s = json.loads(_meta(con, "water_settings") or "{}")
    return {"cover": s.get("cover") if s.get("cover") in COVERS else "orchard", "land_ha": s.get("land_ha"),
            "covers": {k: v[0] for k, v in COVERS.items()},
            "soil": s.get("soil") if s.get("soil") in SOILS else "red_loam", "soils": {k: v[0] for k, v in SOILS.items()},
            "method": s.get("method") if s.get("method") in METHODS else "drip", "methods": {k: v[0] for k, v in METHODS.items()},
            "own_roots_after": int(s.get("own_roots_after") or 3), "full_on": s.get("full_on") or None}


def save_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    s = json.loads(_meta(con, "water_settings") or "{}")
    if "cover" in body:
        if body["cover"] not in COVERS:
            raise ValueError("the cover is one of: %s" % ", ".join(COVERS))
        s["cover"] = body["cover"]
    for k, opts in (("soil", SOILS), ("method", METHODS)):
        if k in body:
            if body[k] not in opts:
                raise ValueError("the %s is one of: %s" % (k, ", ".join(opts)))
            s[k] = body[k]
    if "own_roots_after" in body:
        v = _num(body["own_roots_after"])
        if v is None or not 0 <= v <= 30:
            raise ValueError("give the years as 0 to 30")
        s["own_roots_after"] = int(v)
    if "full_on" in body:
        s["full_on"] = (str(body["full_on"] or "")[:10]) or None
    if "land_ha" in body:
        v = _num(body["land_ha"])
        s["land_ha"] = v if v and v > 0 else None
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('water_settings', ?)", (json.dumps(s),))
    con.commit()
    return settings(con)


def carbon(con: sqlite3.Connection, ha: float, today: Optional[dt.date] = None) -> Dict[str, Any]:
    today = today or dt.date.today()
    r = con.execute("SELECT oc_pct, day FROM soil_tests WHERE deleted_at IS NULL AND oc_pct IS NOT NULL ORDER BY day DESC").fetchone()
    oc, oc_from = (float(r[0]), "the soil test of %s" % (r[1] or "")) if r else (0.8, "a typical 0.8% (no soil test filed yet)")
    soil_t_c = oc * 1.3 * 30 * ha        # t C per ha = OC% x bulk density (g/cm3) x depth (cm)
    plants_kg, n, by_layer = 0.0, 0, {}
    # Every living plant (counts.living_plants' rule: a row of several plants counts each), with or without a map spot.
    for layer, planted, cnt in con.execute(
            "SELECT lower(COALESCE(sp.canopy_layer,'')), p.planted_on, sum(COALESCE(p.count,1)) FROM plantings p "
            "LEFT JOIN species sp ON sp.uid=p.species_uid WHERE p.status='alive' AND p.deleted_at IS NULL "
            "AND COALESCE(sp.sensitive,0)=0 GROUP BY 1, 2"):
        rate = next((v for k, v in LAYER_KG_C_YEAR.items() if k == layer), None)
        if rate is None:
            rate = next((v for k, v in LAYER_KG_C_YEAR.items() if k in layer), 1.0)
        try:
            age = max(0.0, (today - dt.date.fromisoformat(str(planted)[:10])).days / 365.25) if planted else 3.0
        except ValueError:
            age = 3.0
        kg = rate * min(age, 30.0) * cnt
        plants_kg += kg
        n += cnt
        by_layer[layer or "unknown"] = by_layer.get(layer or "unknown", 0.0) + kg
    yearly_kg = sum((next((v for k, v in LAYER_KG_C_YEAR.items() if k in l), 1.0) * c)
                    for l, c in con.execute(
                        "SELECT lower(COALESCE(sp.canopy_layer,'')), sum(COALESCE(p.count,1)) FROM plantings p "
                        "LEFT JOIN species sp ON sp.uid=p.species_uid WHERE p.status='alive' AND p.deleted_at IS NULL "
                        "AND COALESCE(sp.sensitive,0)=0 GROUP BY 1"))
    return {"soil_t_c": round(soil_t_c, 1), "soil_t_co2": round(soil_t_c * CO2_PER_C, 1), "oc_pct": oc, "oc_from": oc_from,
            "plants_t_c": round(plants_kg / 1000, 2), "plants_t_co2": round(plants_kg / 1000 * CO2_PER_C, 2), "plants": n,
            "plants_by_layer_t_c": {k: round(v / 1000, 3) for k, v in sorted(by_layer.items(), key=lambda kv: -kv[1])},
            "yearly_t_co2": round(yearly_kg / 1000 * CO2_PER_C, 2),
            "total_t_co2": round((soil_t_c + plants_kg / 1000) * CO2_PER_C, 1),
            "how": ["Soil: organic carbon %.2f%% (%s) × bulk density 1.3 g/cm³ × top 30 cm × %.2f ha." % (oc, oc_from, ha),
                    "Plants: each living plant's woody growth since planting, by canopy layer (about 12 kg carbon a year for "
                    "a tall tree, 8 for a canopy tree, 4 for a sub-canopy tree, 1 for a shrub, under 1 for vines and herbs), "
                    "up to 30 years. Trees that were here before planting started aren't counted.",
                    "Carbon × 3.67 = CO₂. These are rough estimates for planning, not a carbon credit measurement."]}


def roof_summary(con: sqlite3.Connection, roofs: List[Dict[str, Any]], use_mm: float, normal_mm_day: Optional[List[Optional[float]]],
                 today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Every roof's potential (each part's area × the share its material sheds × the rain less the first flush), whether
    its water is caught, and what the roofs not caught let go, year by year from the rain actually recorded (the farm's
    station, or NASA POWER where the farmer uses it). A roof marked the same as another isn't counted twice."""
    from . import history as _history
    from . import harvest as _h
    counted = [w for w in roofs if not w.get("same_as")]
    all_s = sum(w["shed_m2"] for w in counted)
    caught_s = sum(w["shed_m2"] for w in counted if w["harvest"])
    days = sorted((d, v[0] or 0.0) for d, v in _history.daily(con).items() if not (today and d > today.isoformat()))
    years: Dict[int, List[float]] = {}
    for (d, mm), (_, eff) in zip(days, _h.flushed(days)):
        y = years.setdefault(int(d[:4]), [0.0, 0.0, 0])
        y[0] += mm
        y[1] += eff
        y[2] += 1
    raw = sum(y[0] for y in years.values())
    kept = (sum(y[1] for y in years.values()) / raw) if raw else 1.0     # share of the rain left after first flushes
    eff_mm = use_mm * kept
    by_year = [{"year": y, "rain_mm": round(mm), "days": n, "partial": n < 340,
                "potential_l": round(e * all_s), "caught_l": round(e * caught_s), "wasted_l": round(e * (all_s - caught_s))}
               for y, (mm, e, n) in sorted(years.items())]
    monthly = []
    if normal_mm_day and any(v is not None for v in normal_mm_day):
        for i, (v, n) in enumerate(zip(normal_mm_day, (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31))):
            mm = (v or 0) * n
            monthly.append({"month": i + 1, "rain_mm": round(mm), "roof_l": round(mm * kept * caught_s), "potential_l": round(mm * kept * all_s)})
    return {"m2": round(sum(w["roof_m2"] for w in counted if w["harvest"]), 1), "all_m2": round(sum(w["roof_m2"] for w in counted), 1),
            "litres_year": round(eff_mm * caught_s), "rain_mm": round(use_mm), "flush_kept": round(kept, 3),
            "potential_l": round(eff_mm * all_s), "wasted_l": round(eff_mm * (all_s - caught_s)),
            "wasted_since_l": sum(y["wasted_l"] for y in by_year), "years": by_year,
            "runoff": round(caught_s / max(0.01, sum(w["roof_m2"] for w in counted if w["harvest"])), 2) if caught_s else None,
            "monthly": monthly, "surfaces": {k: {"label": v[0], "coeff": v[1]} for k, v in _h.SURFACES.items()},
            "roofs": [{"uid": w["uid"], "name": w["name"], "m2": w["roof_m2"], "map_m2": w["area_m2"], "harvest": w["harvest"],
                       "parts": w["parts"], "material_set": w["material_set"], "area_from": w["area_from"], "same_as": w["same_as"],
                       "litres_year": 0 if w.get("same_as") else round(eff_mm * w["shed_m2"])} for w in roofs]}


def _land(ws: List[Dict[str, Any]], st: Dict[str, Any], ha: float, ha_from: str, rain: List[float], rain_from: str,
          normal_year: float) -> Dict[str, Any]:
    """What the land keeps of these days' rain, day by day."""
    earth = [w for w in ws if w["kind"] in ("swale", "trench", "check_dam", "bund", "pit", "pond") and w["capacity_l"]]
    built = lambda xs: [w for w in xs if w["state"] == "built"]  # noqa: E731
    year_mm = sum(rain)
    m2 = ha * 10000
    cn = COVERS[st["cover"]][1]
    cn_bare = COVERS["bare"][1]
    cap_now = sum(w["capacity_l"] for w in built(earth)) / 1000.0          # m3 the built earthworks hold
    cap_plan = sum(w["capacity_l"] for w in earth) / 1000.0
    rain_m3 = runoff_now = runoff_bare = caught_now = caught_plan = 0.0
    for p in rain:
        rain_m3 += p / 1000 * m2
        q = runoff_mm(p, cn) / 1000 * m2
        runoff_bare += runoff_mm(p, cn_bare) / 1000 * m2
        runoff_now += q
        caught_now += min(q, cap_now)
        caught_plan += min(q, cap_plan)
    return {"ha": round(ha, 3), "from": ha_from, "rain_mm": round(year_mm), "rain_from": rain_from, "days": len(rain),
            "normal_mm": round(normal_year), "rain_m3": round(rain_m3), "cover": st["cover"], "cover_label": COVERS[st["cover"]][0], "cn": cn,
            "runoff_bare_m3": round(runoff_bare), "runoff_cover_m3": round(runoff_now), "caught_m3": round(caught_now),
            "leaves_m3": round(runoff_now - caught_now), "kept_m3": round(rain_m3 - (runoff_now - caught_now)),
            "kept_pct": round(100 * (rain_m3 - (runoff_now - caught_now)) / rain_m3, 1) if rain_m3 else None,
            "kept_with_plan_m3": round(rain_m3 - (runoff_now - caught_plan)),
            "how": "Each day's rain over %.2f ha, run-off by the USDA curve-number method (CN %d for '%s', soil group C; "
                   "CN %d if bare), and what the built earthworks (%.0f m³) catch of it, taken to soak away by the next day. "
                   "'Kept' is rain that soaks in or is stored instead of running off the land." % (ha, cn, COVERS[st["cover"]][0], cn_bare, cap_now)}


def land_year(con: sqlite3.Connection, year: int, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """The same for one calendar year (this year: up to today), for the yearly sustainability report: each day's rain
    by the one rule (the station's record when it has one, NASA POWER's estimate on other days unless the farmer left
    NASA out), never the last 365 days."""
    from . import counts as _c
    from . import history as _history
    today = today or _c.today(con)
    ensure_layers(con)
    ws, st = works(con), settings(con)
    ha, ha_from = land_ha(con)
    first, last = "%d-01-01" % year, min("%d-12-31" % year, today.isoformat())
    days = {d: v for d, v in _history.daily(con).items() if first <= d <= last}
    rain = [v[0] for _, v in sorted(days.items())]
    n_st = sum(1 for v in days.values() if v[2] == "station")
    src = ", ".join(x for x in ("the farm's station for %d days" % n_st if n_st else "",
                                "NASA POWER (an estimate for the area) for %d" % (len(days) - n_st) if len(days) > n_st else "") if x)
    clim = _history.climate(con, today)
    out = _land(ws, st, ha, ha_from, rain, src or "no rain records for %d" % year, float(clim["normal_year_mm"]))
    out.update(year=year, first=first, last=last)
    return out


def summary(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    ensure_layers(con)
    ws = works(con)
    st = settings(con)
    ha, ha_from = land_ha(con)
    rain, rain_from, normal_year = rain_days(con, today)
    year_mm = sum(rain)
    use_mm = year_mm if len(rain) >= 300 else normal_year
    stores = [w for w in ws if w["kind"] in ("pond", "well", "tank", "bund", "pit") and w["capacity_l"]]
    earth = [w for w in ws if w["kind"] in ("swale", "trench", "check_dam", "bund", "pit", "pond") and w["capacity_l"]]
    built = lambda xs: [w for w in xs if w["state"] == "built"]  # noqa: E731
    roofs = [w for w in ws if w["kind"] == "roof" and (w["area_m2"] or w["roof_m2"])]
    from . import history as _history
    clim = _history.climate(con, today)
    land = _land(ws, st, ha, ha_from, rain, rain_from, normal_year)
    cap_now = sum(w["capacity_l"] for w in built(earth)) / 1000.0          # m3 the built earthworks hold
    cap_plan = sum(w["capacity_l"] for w in earth) / 1000.0
    return {"works": ws, "settings": st, "land": land, "kinds": {k: v[3] for k, v in KINDS.items()}, "states": STATES,
            "storage": {"built_l": round(sum(w["capacity_l"] for w in built(stores))), "planned_l": round(sum(w["capacity_l"] for w in stores if w["state"] != "built")),
                        "by_kind": {k: round(sum(w["capacity_l"] for w in built(stores) if w["kind"] == k)) for k in ("pond", "well", "tank", "bund", "pit")},
                        "earthworks_built_m3": round(cap_now, 1), "earthworks_planned_m3": round(cap_plan - cap_now, 1)},
            "roof": roof_summary(con, roofs, use_mm, clim["normal_mm_day"], today),
            "carbon": carbon(con, ha, today), "watering": watering(con, ws, st, today),
            "climate": {"online": clim["online"], "normal_year_mm": clim["normal_year_mm"], "normal_from": clim["normal_from"],
                        "years": clim["years"], "station_only": _station_only(con, today) if clim["online"] else None},
            "sources": ["Rain: %s. The usual year: %s." % (rain_from, clim["normal_from"]), "Elevation and flow: AWS Terrain Tiles (open data, built from SRTM, GMTED, ETOPO1 "
                        "and others; attribution in the map)."]}


# ------------------------------------------------------------------ dry season watering
def _layer_water(layer: str) -> Tuple[float, float, float, float, float]:
    l = (layer or "").lower()
    return next((v for k, v in LAYER_WATER.items() if k == l), None) or \
        next((v for k, v in LAYER_WATER.items() if k in l), LAYER_WATER["understory"])


def monthly_et0(con: sqlite3.Connection, c: Optional[Dict[str, Any]] = None) -> Tuple[List[Optional[float]], str]:
    """Mean reference evaporation (mm a day) for each month: from the station's whole days and, unless the farmer left
    it out, NASA POWER's days for the years before; FAO-56 Penman-Monteith where NASA's satellite sunlight is known
    (from 1984, a few days late), Hargreaves from temperature alone otherwise (weather.et0)."""
    from . import history as _history
    from . import weather as _weather
    c = c or _history.climate(con)
    src = "the farm's station" + (" and NASA POWER" if c["online"] else "") + (
        "; FAO-56 Penman-Monteith with NASA's satellite sunlight, Hargreaves on days without it" if _weather.uses_sun(con)
        else "; Hargreaves, from temperature alone")
    return c["et0"], src if any(c["et0"]) else "no weather yet"


def _station_only(con: sqlite3.Connection, today: Optional[dt.date]) -> Dict[str, Any]:
    """The same headline sums with the station alone, to show the difference NASA makes."""
    from . import history as _history
    c = _history.climate(con, today, online=False)
    return {"normal_year_mm": c["normal_year_mm"], "rain_mm": round(sum(c["rain_days"])), "days": len(c["rain_days"]),
            "normal_from": c["normal_from"]}


def watering(con: sqlite3.Connection, ws: List[Dict[str, Any]], st: Dict[str, Any], today: Optional[dt.date] = None) -> Dict[str, Any]:
    """How much the plants need through the dry season, how often to water for the soil, and how long the stored
    water lasts until the rains. Worked out with the main evaporation (from sunlight where it's known) and, beside it
    in `by_temperature`, with evaporation from temperature alone (Hargreaves), so the farmer sees both."""
    from . import history as _history
    from . import weather as _weather
    today = today or dt.date.today()
    clim = _history.climate(con, today)
    et, et_from = monthly_et0(con, clim)
    out = _watering(con, ws, st, today, et, et_from, clim["normal_mm_day"])
    et_t = clim.get("et0_temp") or []
    if _weather.uses_sun(con) and any(et_t) and et_t != et:
        alt = _watering(con, ws, st, today, et_t, "temperature alone", clim["normal_mm_day"])
        out["by_temperature"] = {k: alt[k] for k in ("need_l_day_now", "need_l_day_peak", "every_days", "per_watering_l",
                                                     "lasts_days", "runs_out_on", "short_l", "need_until_rains_l", "dry_months")}
        out["by_temperature"]["months"] = [{"month": x["month"], "et0_mm": x["et0_mm"], "need_l_day": x["need_l_day"]}
                                           for x in alt["months"]]
        out["how"].append("Beside it, the same worked out from temperature alone (Hargreaves, as before satellite "
                          "sunlight was added). Penman-Monteith is FAO's standard; Hargreaves tends to read high where the "
                          "air is humid, and can't see cloudy or hazy days.")
    return out


def _watering(con: sqlite3.Connection, ws: List[Dict[str, Any]], st: Dict[str, Any], today: dt.date,
              et: List[Optional[float]], et_from: str, normal: List[Optional[float]],
              only: Optional[set] = None) -> Dict[str, Any]:
    """`only`: the plantings to count (one irrigation zone's), else all of them."""
    eff = METHODS[st["method"]][1]
    awc = SOILS[st["soil"]][1]
    older = st["own_roots_after"]
    groups: Dict[str, Dict[str, Any]] = {}
    for layer, planted, name, n, puid in con.execute(
            "SELECT COALESCE(sp.canopy_layer,''), p.planted_on, COALESCE(sp.common_name, p.label, ''), COALESCE(p.count,1), p.uid "
            "FROM plantings p LEFT JOIN species sp ON sp.uid=p.species_uid WHERE p.status='alive' AND p.deleted_at IS NULL "
            "AND COALESCE(sp.sensitive,0)=0"):
        if only is not None and puid not in only:
            continue
        try:
            age = max(0.0, (today - dt.date.fromisoformat(str(planted)[:10])).days / 365.25) if planted else 99.0
        except ValueError:
            age = 99.0
        kc, width, years, root, least = _layer_water(layer)
        key = layer or "Not set"
        g = groups.setdefault(key, {"layer": key, "plants": 0, "watered": 0, "kc": kc, "root_m": root, "crown_m2": 0.0, "least_l": 0.0,
                                    "roots": 0.0})
        g["plants"] += n                       # a row of several plants: each one needs its water
        if age >= older:
            continue
        crown = max(0.4, width * min(1.0, age / years))
        g["watered"] += n
        g["crown_m2"] += n * math.pi * crown * crown / 4
        g["least_l"] += n * least
        g["roots"] += n * max(0.3, root * min(1.0, age / years))      # a young plant's roots are shallow
    def need_l(m: int) -> float:
        e = et[m - 1] or 0.0
        rain = (normal[m - 1] or 0.0) * 0.7          # rain that soaks in to the roots, a day on average
        tot = 0.0
        for g in groups.values():
            if not g["watered"]:
                continue
            per = max(0.0, e * g["kc"] - rain) * g["crown_m2"]
            floor = g["least_l"] if rain < e * g["kc"] * 0.5 else 0.0
            tot += max(per, floor)
        return tot / eff
    # Dry months: the normal rain is under half the evaporation.
    dry = [m for m in range(1, 13) if et[m - 1] and (normal[m - 1] or 0) < 0.5 * et[m - 1]]
    months = []
    for m in range(1, 13):
        months.append({"month": m, "et0_mm": et[m - 1], "rain_mm": round((normal[m - 1] or 0) * 30.4) if normal[m - 1] is not None else None,
                       "need_l_day": round(need_l(m)), "dry": m in dry})
    # Soil: water when half the plant-available water in the root zone is used.
    gs = [g for g in groups.values() if g["watered"]]
    root = (sum(g["roots"] for g in gs) / sum(g["watered"] for g in gs)) if gs else 0.6
    e_now = et[today.month - 1] or (max(x for x in et if x) if any(et) else 5.0)
    kc_now = (sum(g["kc"] * g["watered"] for g in gs) / sum(g["watered"] for g in gs)) if gs else 0.7
    raw_mm = awc * root * 0.5
    every = max(1, min(7, int(raw_mm / max(0.5, e_now * kc_now))))
    # Stored water and how long it lasts, day by day, from today (or from when the stores were last full).
    stores = [w for w in ws if w["kind"] in ("pond", "well", "tank", "bund") and w["state"] == "built" and w["capacity_l"]]
    have, notes = 0.0, []
    for w in stores:
        cap = float(w["capacity_l"])
        r = w["readings"].get("water_level_m")
        depth = _num(w["attrs"].get("water_depth_m")) or _num(w["attrs"].get("depth_m"))
        if r and depth:
            frac = max(0.0, min(1.0, float(r["value"]) / depth))
            have += cap * frac
            notes.append("%s: %.0f%% full on %s" % (w["name"], frac * 100, r["at"][:10]))
        else:
            have += cap
    # Water that comes in: borewells (litres an hour x pump hours).
    hours = lambda w: _num(w["attrs"].get("pump_hours"))   # noqa: E731 - 0 is an answer: not pumped; unknown is 2
    inflow = sum((_num(w["attrs"].get("yield_lph")) or 0) * (2 if hours(w) is None else hours(w))
                 for w in ws if w["kind"] == "borewell" and w["state"] == "built")
    pond_m2 = sum(w["area_m2"] or 0 for w in stores if w["kind"] in ("pond", "bund"))
    wet = next((m for m in list(range(today.month + 1, 13)) + list(range(1, today.month + 1))
                if normal[m - 1] is not None and et[m - 1] and normal[m - 1] >= 0.5 * et[m - 1] and m not in dry and
                (m - 1 or 12) in dry), None)
    lasts, left, d, used, evap, short = None, have, today, 0.0, 0.0, 0.0
    for i in range(366):
        d = today + dt.timedelta(days=i)
        if wet and d.month == wet and i > 0:
            break
        m = d.month
        if m not in dry and i > 0 and not wet:
            break
        e = et[m - 1] or 0
        ev = pond_m2 * max(0.0, e * OPEN_WATER_KC - (normal[m - 1] or 0)) if m in dry else 0.0
        need = need_l(m) if m in dry else 0.0
        left += inflow
        ev = min(ev, left)                # an empty pond loses nothing to the sun
        short += max(0.0, need - (left - ev))
        left = max(0.0, left - ev - need)
        used += need
        evap += ev
        if left <= 0 and lasts is None:   # the days after it count too: how much is missing before the rains
            lasts = i
    until = d if lasts is None else today + dt.timedelta(days=lasts)
    return {"et0_from": et_from, "months": months, "dry_months": dry, "groups": sorted(groups.values(), key=lambda g: -g["watered"]),
            "plants_watered": sum(g["watered"] for g in groups.values()), "plants": sum(g["plants"] for g in groups.values()),
            "need_l_day_now": round(need_l(today.month)), "need_l_day_peak": max((x["need_l_day"] for x in months), default=0),
            "every_days": every, "per_watering_l": round(need_l(today.month if today.month in dry else (max(dry, key=lambda m: et[m - 1] or 0) if dry else today.month)) * every),
            "soil": SOILS[st["soil"]][0], "awc_mm_m": awc, "root_m": round(root, 2), "method": METHODS[st["method"]][0],
            "stored_l": round(have), "store_notes": notes, "inflow_l_day": round(inflow), "pond_evap_l": round(evap),
            "lasts_days": lasts, "runs_out_on": (today + dt.timedelta(days=lasts)).isoformat() if lasts is not None else None,
            "rains_month": wet, "enough_until": until.isoformat(), "need_until_rains_l": round(used + evap),
            "short_l": round(short),
            "how": ["Each plant's need = reference evaporation (%s) × crop factor for its layer × crown area for "
                    "its age, less the rain that usually falls, divided by %.0f%% for %s watering. A young plant gets at "
                    "least 0.2–3 litres a day by layer." % (et_from, eff * 100, METHODS[st["method"]][0].lower()),
                    "Plants older than %d years are taken to live on the soil's water and aren't counted; change that in "
                    "the settings." % older,
                    "How often: %s holds about %d mm of water per metre; with roots about %.1f m deep, water when half "
                    "of it is used (FAO-56); young plants' roots are shallow, so no longer than a week apart." % (SOILS[st["soil"]][0], awc, root),
                    "How long: the built ponds, wells and tanks start full (or at their last level reading), lose the "
                    "plants' water and the ponds' evaporation each day, and gain the borewells' water."]}


# ------------------------------------------------------------------ the farm's own contour maps
MAX_KML = 60 * 1024 * 1024   # a contour map's KML, unpacked: far more than any farm's, far less than a zip bomb's


def _kml_text(data: bytes, name: str) -> str:
    if name.lower().endswith(".kmz") or data[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(data))
        inner = next((i for i in z.infolist() if i.filename.lower().endswith(".kml")), None)
        if inner is None:
            raise ValueError("the KMZ has no KML inside")
        if inner.file_size > MAX_KML:
            raise ValueError("the KML inside is too big (%d MB)" % (inner.file_size // 1048576))
        with z.open(inner) as f:
            data = f.read(MAX_KML + 1)
        if len(data) > MAX_KML:
            raise ValueError("the KML inside is too big")
    elif len(data) > MAX_KML:
        raise ValueError("the KML is too big")
    return data.decode("utf-8", "replace")


def kml_contours(data: bytes, name: str, farm_alt_m: Optional[float] = None) -> Dict[str, Any]:
    """Contour lines from a KML or KMZ (lines, or the rings of filled contour bands), with their heights in metres.
    Feet when the file's name says so, or when the heights sit near the farm's own height (Settings › Location) in
    feet rather than in metres. Without either, metres: a mountain farm is never shrunk by a guess."""
    root = ET.fromstring(_kml_text(data, name).encode())
    ns = {"k": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
    q = (lambda t: "k:" + t) if ns else (lambda t: t)
    feats = []
    unit = "ft" if re.search(r"(?<![a-z])(ft|feet)(?![a-z])", name, re.I) else None      # the word, not "draft"
    for pm in root.iter(("{%s}" % ns["k"] if ns else "") + "Placemark"):
        elev = None
        for d in pm.iter(("{%s}" % ns["k"] if ns else "") + "Data"):
            if (d.get("name") or "").lower() in ("elevation", "elev", "contour", "height"):
                elev = _num((d.findtext(q("value"), namespaces=ns) or "").strip())
        if elev is None:
            elev = _num((pm.findtext(q("name"), namespaces=ns) or "").strip())
        rings = []
        for tag in ("LineString", "LinearRing"):
            for el in pm.iter(("{%s}" % ns["k"] if ns else "") + tag):
                txt = el.findtext(q("coordinates"), namespaces=ns) or ""
                pts = [[round(float(c[0]), 7), round(float(c[1]), 7)] for c in (p.split(",") for p in txt.split()) if len(c) >= 2]
                if len(pts) >= 2:
                    rings.append(pts)
        if rings and elev is not None:
            feats.append((elev, rings))
    if not feats:
        raise ValueError("no contour lines with heights were found in that file")
    in_ft = unit == "ft"
    if not in_ft and farm_alt_m:
        mid = sorted(e for e, _ in feats)[len(feats) // 2]
        in_ft = abs(mid - farm_alt_m / 0.3048) < abs(mid - farm_alt_m)
    out = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"elev_m": round(e * 0.3048 if in_ft else e, 1), "elev": e, "unit": "ft" if in_ft else "m"},
         "geometry": {"type": "MultiLineString", "coordinates": rings}} for e, rings in feats]}
    es = sorted({e for e, _ in feats})
    step = min((b - a for a, b in zip(es, es[1:]) if b > a), default=None)
    out["meta"] = {"lines": len(feats), "low": es[0], "high": es[-1], "unit": "ft" if in_ft else "m", "interval": step}
    return out


def _farm_alt(con: sqlite3.Connection) -> Optional[float]:
    try:
        from .location import get as _loc
        a = _loc(con).get("alt_m")
        return float(a) if a else None
    except Exception:  # noqa: BLE001 - no height known: metres
        return None


def contour_dir(media_dir: str) -> str:
    return os.path.join(media_dir, "water")


def import_contours(con: sqlite3.Connection, doc_uid: str, media_dir: str) -> Dict[str, Any]:
    from . import docs as _docs
    d = _docs.one(con, doc_uid)
    if d["vault"]:
        raise PermissionError("vault papers aren't drawn on the map")
    with open(_docs.path_of(media_dir, d), "rb") as f:
        gj = kml_contours(f.read(), d.get("name") or d["file"], _farm_alt(con))
    os.makedirs(contour_dir(media_dir), exist_ok=True)
    with open(os.path.join(contour_dir(media_dir), "contours-%s.geojson" % doc_uid), "w", encoding="utf-8") as f:
        json.dump(gj, f, separators=(",", ":"))
    kept = json.loads(_meta(con, "water_contours") or "[]")
    kept = [k for k in kept if k["doc_uid"] != doc_uid] + [{"doc_uid": doc_uid, "title": d["title"], **gj["meta"]}]
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('water_contours', ?)", (json.dumps(kept),))
    con.commit()
    return {"contours": kept}


def contour_files(con: sqlite3.Connection, media_dir: Optional[str] = None) -> Dict[str, Any]:
    """The contour maps drawn, and the farm's other KML/KMZ papers, each looked at once to say whether it has
    contour lines with heights, and whether it is a copy of one already drawn."""
    from . import docs as _docs
    kept = json.loads(_meta(con, "water_contours") or "[]")
    seen = json.loads(_meta(con, "water_contour_check") or "{}")
    cands = []
    for u, t, n in con.execute("SELECT uid, title, name FROM docs WHERE deleted_at IS NULL AND vault=0 "
                               "AND (lower(name) LIKE '%.kml' OR lower(name) LIKE '%.kmz')"):
        c = {"uid": u, "title": t, "name": n}
        if u not in seen and media_dir:
            try:
                d = _docs.one(con, u)
                with open(_docs.path_of(media_dir, d), "rb") as f:
                    m = kml_contours(f.read(), d.get("name") or d["file"], _farm_alt(con))["meta"]
                seen[u] = {"ok": True, "lines": m["lines"], "low": m["low"], "high": m["high"], "unit": m["unit"]}
            except Exception:  # noqa: BLE001 - any file that can't be read is remembered as not a contour map
                seen[u] = {"ok": False}
        info = seen.get(u) or {}
        c["contours"] = info.get("ok")
        if info.get("ok"):
            c.update(lines=info["lines"], low=info["low"], high=info["high"], unit=info["unit"])
            same = next((k for k in kept if k["doc_uid"] != u and (k["lines"], k["low"], k["high"]) == (info["lines"], info["low"], info["high"])), None)
            c["same_as"] = same["title"] if same else None
        cands.append(c)
    if seen != json.loads(_meta(con, "water_contour_check") or "{}"):   # saved only when a new file was looked at
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('water_contour_check', ?)", (json.dumps(seen),))
        con.commit()
    return {"contours": kept, "files": cands}


def drop_contours(con: sqlite3.Connection, doc_uid: str, media_dir: str) -> Dict[str, Any]:
    kept = [k for k in json.loads(_meta(con, "water_contours") or "[]") if k["doc_uid"] != doc_uid]
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('water_contours', ?)", (json.dumps(kept),))
    con.commit()
    try:
        os.remove(os.path.join(contour_dir(media_dir), "contours-%s.geojson" % doc_uid))
    except OSError:
        pass
    return {"contours": kept}


# ------------------------------------------------------------------ each drip zone's watering, for "Water now"
RAIN_SKIP_MM = 10      # this much rain in the last two days: the soil is wet, skip a watering


def _zone_plants(con: sqlite3.Connection, zone: Dict[str, Any]) -> set:
    """The plantings inside a zone: by their own spot, else by the middle of the area they are in."""
    from .gpkg import polygon_contains
    out = set()
    for puid, sblob, ablob in con.execute(
            "SELECT p.uid, s.geom, a.geom FROM plantings p LEFT JOIN spots s ON s.uid=p.spot_uid "
            "LEFT JOIN areas a ON a.uid=p.area_uid WHERE p.status='alive' AND p.deleted_at IS NULL"):
        g = blob_to_geojson(sblob) if sblob else None
        if g and g.get("type") == "Point":
            x, y = g["coordinates"][:2]
        else:
            a = blob_to_geojson(ablob) if ablob else None
            if not a or a.get("type") != "Polygon":
                continue
            ring = a["coordinates"][0]
            x, y = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
        if polygon_contains(zone, x, y):
            out.add(puid)
    return out


def recent_rain(con: sqlite3.Connection, today: dt.date, days: int = 2) -> Optional[float]:
    """Rain at the farm's own station over the last `days` days (today included), or None without a station."""
    from . import weather as _weather
    try:
        rows = _weather.station_rows(con)
    except sqlite3.Error:
        return None
    first = (today - dt.timedelta(days=days - 1)).isoformat()
    got = [r["rain_mm"] for r in rows if first <= r["day"] <= today.isoformat() and r.get("rain_mm") is not None]
    return round(sum(got), 1) if got else None


def zone_runs(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """For each built drip zone with a valve and a flow: how many minutes to open it at the next watering, worked out
    like the watering plan but for the plants inside the zone (their need now × days between waterings ÷ the zone's
    flow), and whether to skip it because it rained."""
    from . import history as _history
    today = today or dt.date.today()
    st = settings(con)
    clim = _history.climate(con, today, online=False)
    et, _src = monthly_et0(con, clim)
    ws = works(con)
    rain = recent_rain(con, today)
    zones = []
    for uid, name, blob, attrs in con.execute(
            "SELECT uid, name, geom, attrs FROM areas WHERE layer='irrigation_zone' AND deleted_at IS NULL ORDER BY name"):
        a = json.loads(attrs or "{}")
        flow = _num(a.get("flow_lph"))
        g = blob_to_geojson(blob) if blob else None
        if not g or not flow or a.get("state", "built") != "built":
            continue
        w = _watering(con, ws, st, today, et, "", clim["normal_mm_day"], only=_zone_plants(con, g))
        litres = w["need_l_day_now"] * w["every_days"]
        minutes = int(min(240, max(5, 5 * round(litres / flow * 60 / 5)))) if litres else 0
        zones.append({"uid": uid, "name": name, "valve": a.get("valve"), "flow_lph": flow, "plants": w["plants_watered"],
                      "need_l_day": w["need_l_day_now"], "every_days": w["every_days"], "litres": round(litres),
                      "minutes": minutes})
    skip = rain is not None and rain >= RAIN_SKIP_MM
    return {"zones": zones, "rain_2d_mm": rain, "skip": skip,
            "why": ("%.0f mm of rain in the last two days: the soil is wet, skip this watering." % rain) if skip else None,
            "how": "Minutes = the young plants' water need now in the zone (as on the Water page) × days between "
                   "waterings ÷ the zone's flow, to the nearest 5 minutes (5 to 240). Older plants live on the soil's water."}
