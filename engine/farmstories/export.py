"""Export the farm file as GeoJSON for the map screens.

build_all() makes everything in memory (the sync server serves it live to the
desktop app); export_geojson() writes the same files to a folder.
"""
from __future__ import annotations

import json
import os
import sqlite3
from typing import Any, Dict, List

import datetime as dt

from .gpkg import blob_to_geojson
from . import shapes as _shp
from . import places as _places

# How wide (m) and tall (m) a plant grows when full grown, by its layer in the food forest, else by its form. Used to
# draw each plant as a crown of about its real size, growing with its age (full at FULL_YEARS), and to stand trees up in
# the 3D view. A measured height, when there is one, sets the size instead.
LAYER_SIZE = {"Canopy": (8.0, 12.0), "Sub-canopy": (5.0, 6.0), "Understory": (2.5, 2.5), "Climber": (1.2, 4.0),
              "Ground cover": (0.8, 0.3), "Root": (0.6, 0.4)}
FORM_SIZE = {"tree": (5.0, 7.0), "shrub": (2.0, 2.0), "bamboo/grass": (3.0, 6.0), "climber/vine": (1.2, 4.0),
             "palm": (4.0, 8.0), "herb": (0.6, 0.5)}
DEFAULT_SIZE = (3.0, 3.0)
FULL_YEARS = 8.0
QUIET_DAYS = 365              # no news for a year: worth a look
PEST_DAYS = 90                # a pest or disease seen this recently


def full_size(layer, form):
    """(crown width, height) in metres when full grown."""
    if layer in LAYER_SIZE:
        return LAYER_SIZE[layer]
    return FORM_SIZE.get(str(form or "").strip().lower(), DEFAULT_SIZE)


def crown(layer, form, planted_on, status, height_m=None, today=None):
    """(crown width, height) in metres now: from its measured height if known, else grown with its age."""
    spread, tall = full_size(layer, form)
    if height_m:
        h = float(height_m)
        return round(max(0.3, min(spread * 1.2, spread * h / tall)), 2), round(h, 2)
    if status == "planned":
        f = 0.15
    else:
        try:
            years = ((today or dt.date.today()) - dt.date.fromisoformat(str(planted_on)[:10])).days / 365.25
            f = max(0.15, min(1.0, 0.15 + 0.85 * years / FULL_YEARS))
        except (TypeError, ValueError):
            f = 0.6
    return round(spread * f, 2), round(tall * f, 2)

FILES = ("areas.geojson", "lines.geojson", "spots.geojson", "plantings.json")


def _fc(features: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"type": "FeatureCollection", "features": features}


def _write(path: str, data: Dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def build_all(con: sqlite3.Connection, include_sensitive: bool = False) -> Dict[str, Any]:
    con.row_factory = sqlite3.Row
    out: Dict[str, Any] = {}
    for table in ("areas", "lines"):
        feats = []
        rows = con.execute("SELECT uid, layer, name, attrs, %s AS parent, geom FROM %s WHERE deleted_at IS NULL"
                           % ("parent_uid" if table == "areas" else "area_uid", table))
        for r in rows:
            g = blob_to_geojson(r["geom"])
            if g:
                a = json.loads(r["attrs"] or "{}")
                props = {"uid": r["uid"], "layer": r["layer"], "name": r["name"], "parent": r["parent"],
                         "planned": bool(a.get("planned")), "how": a.get("how")}
                props.update(_shp.measure(g))
                if a.get("height_m"):
                    props["height_m"] = a["height_m"]
                feats.append({"type": "Feature", "geometry": g, "properties": props})
        out[table + ".geojson"] = _fc(feats)
    out["spots.geojson"] = _fc(_spots(con, include_sensitive))

    # Plant stories: every planting with its events, oldest first.
    stories = {}
    q = """
      SELECT p.uid, p.label, p.number, p.nickname, p.status, p.planted_on, p.ended_on, p.end_reason, p.source,
             p.variety, p.notes, p.spot_uid, p.previous_uid, p.support_uid, p.mother_uid, p.count, p.attrs,
             COALESCE(sp.common_name, sp.scientific_name) AS common_name,
             CASE WHEN sp.common_name IS NOT NULL THEN sp.scientific_name END AS scientific_name,
             sp.canopy_layer, sp.native_status, sp.growth_form, sp.sensitive,
             sup.label || COALESCE(' #' || sup.number, '') AS support,
             mom.label || COALESCE(' #' || mom.number, '') AS mother, a.name AS area
      FROM plantings p
      LEFT JOIN species sp ON sp.uid = p.species_uid
      LEFT JOIN plantings sup ON sup.uid = p.support_uid
      LEFT JOIN plantings mom ON mom.uid = p.mother_uid
      LEFT JOIN areas a ON a.uid = p.area_uid
      WHERE p.deleted_at IS NULL
    """
    for r in con.execute(q).fetchall():
        if r["sensitive"] and not include_sensitive:
            continue
        ev = []
        for e in con.execute(
            "SELECT e.uid, e.at, e.kind, e.notes, e.attrs, e.origin, "
            "(SELECT group_concat(m.path, '|') FROM media m WHERE m.event_uid = e.uid) AS media "
            "FROM events e WHERE e.subject_type='planting' AND e.subject_uid=? AND e.deleted_at IS NULL "
            "ORDER BY e.at, e.fid", (r["uid"],)):
            ev.append({"uid": e["uid"], "at": e["at"], "kind": e["kind"], "notes": e["notes"], "origin": e["origin"],
                       "attrs": json.loads(e["attrs"] or "{}"),
                       "media": e["media"].split("|") if e["media"] else []})
        # its planting in the story is on its planted day, also when that day was put right later (a nursery bill turned up);
        # the last one, as a spot replanted can tell of an earlier plant too. The change itself stays in the story.
        planted = [e for e in ev if e["kind"] == "planted"]
        if planted and r["planted_on"] and str(planted[-1]["at"])[:10] != r["planted_on"]:
            planted[-1]["at"] = r["planted_on"]
            ev.sort(key=lambda e: e["at"] or "")
        stories[r["uid"]] = {k: r[k] for k in ("label", "number", "nickname", "status", "planted_on", "ended_on", "variety",
                                                "end_reason", "source", "notes", "spot_uid", "previous_uid",
                                                "support_uid", "mother_uid", "common_name", "scientific_name",
                                                "canopy_layer", "native_status", "growth_form", "count", "support", "mother",
                                                "area")}
        a = json.loads(r["attrs"] or "{}") if (r["attrs"] or "").startswith("{") else {}
        # fields brought in from QGIS: a Bird Friendly shade tree, and what the plant does on the farm
        stories[r["uid"]]["shade_tree"] = str(a.get("bf_shade_species") or "").lower() in ("yes", "true", "1")
        stories[r["uid"]]["functions"] = [f for f in (a.get("functions") or []) if isinstance(f, str)]
        # only farmOS knew of it: to be checked on the ground ("from" farmOS, and not yet looked for)
        stories[r["uid"]]["to_check"] = bool(a.get("check"))
        stories[r["uid"]]["events"] = ev
    # Harvests that name the plant are moments in its story (read from the lots, so changing a lot changes them).
    try:
        lots = con.execute("SELECT l.uid, l.code, l.day, l.crop, l.weight_kg, l.count, l.grade, l.fate, l.notes, "
                           "l.planting_uid, l.attrs, (SELECT group_concat(m.path, '|') FROM media m WHERE m.event_uid = l.uid "
                           "AND m.deleted_at IS NULL) AS media FROM harvest_lots l WHERE l.deleted_at IS NULL").fetchall()
    except sqlite3.OperationalError:
        lots = []
    from .book import lot_plants
    for l in lots:
        ps = [u for u in lot_plants(dict(l)) if u in stories]
        for u in ps:
            stories[u]["events"].append({
                "uid": None, "at": l["day"], "kind": "harvest", "notes": l["notes"], "origin": "harvests",
                "attrs": {"lot": l["code"], "crop": l["crop"], "weight_kg": l["weight_kg"], "count": l["count"],
                          "grade": l["grade"], "fate": l["fate"], "shared_with": len(ps) - 1},
                "media": l["media"].split("|") if l["media"] else []})
    for u in {u for l in lots for u in lot_plants(dict(l)) if u in stories}:
        stories[u]["events"].sort(key=lambda e: e["at"] or "")
    # Links to plants we hide (threatened species) must not leak their uids.
    for s in stories.values():
        for k, label in (("support_uid", "support"), ("mother_uid", "mother"), ("previous_uid", None)):
            if s[k] and s[k] not in stories:
                s[k] = None
                if label:
                    s[label] = None
    out["plantings.json"] = stories
    return out


TO_CHECK = "From farmOS: is it still there?"


def _spots(con: sqlite3.Connection, include_sensitive: bool, today: dt.date = None) -> List[Dict[str, Any]]:
    """Every spot on the map, with the plant on it now (or the last one, if it has gone), its crown size, age,
    and whether it needs a look."""
    today = today or dt.date.today()
    plants: Dict[str, List[Any]] = {}
    for r in con.execute("""
      SELECT p.uid, p.spot_uid, p.status, p.planted_on, p.ended_on, p.nickname, p.label, p.number, p.support_uid,
             COALESCE(p.count, 1) AS n,
             json_extract(CASE WHEN json_valid(p.attrs) THEN p.attrs END, '$.check') AS to_check,
             sp.common_name, sp.scientific_name, sp.canopy_layer, sp.growth_form, sp.sensitive,
             (SELECT max(e.at) FROM events e WHERE e.subject_type = 'planting' AND e.subject_uid = p.uid AND e.deleted_at IS NULL) AS last_at,
             (SELECT count(*) FROM events e WHERE e.subject_type = 'planting' AND e.subject_uid = p.uid AND e.deleted_at IS NULL) AS n_events,
             (SELECT json_extract(e.attrs, '$.height_m') FROM events e WHERE e.subject_type = 'planting' AND e.subject_uid = p.uid AND e.kind = 'measured'
                AND e.deleted_at IS NULL AND json_extract(e.attrs, '$.height_m') IS NOT NULL ORDER BY e.at DESC LIMIT 1) AS height_m,
             (SELECT json_extract(e.attrs, '$.health_status') FROM events e WHERE e.subject_type = 'planting' AND e.subject_uid = p.uid AND e.kind = 'measured'
                AND e.deleted_at IS NULL AND json_extract(e.attrs, '$.health_status') IS NOT NULL ORDER BY e.at DESC LIMIT 1) AS health,
             (SELECT max(e.at) FROM events e WHERE e.subject_type = 'planting' AND e.subject_uid = p.uid AND e.kind IN ('pest','disease') AND e.deleted_at IS NULL) AS pest_at
      FROM plantings p LEFT JOIN species sp ON sp.uid = p.species_uid
      WHERE p.deleted_at IS NULL AND p.spot_uid IS NOT NULL"""):
        plants.setdefault(r["spot_uid"], []).append(r)
    feats = []
    for r in con.execute("SELECT uid, layer, name, geom, attrs FROM spots WHERE deleted_at IS NULL"):
        g = blob_to_geojson(r["geom"])
        if not g:
            continue
        ps = plants.get(r["uid"], [])
        if any(p["sensitive"] for p in ps) and not include_sensitive:
            continue  # where a threatened plant grows (or grew) is exactly what must not leak
        now = sorted((p for p in ps if p["status"] in ("alive", "planned")), key=lambda p: (p["status"] != "alive", str(p["planted_on"] or "")))
        gone = sorted((p for p in ps if p["status"] not in ("alive", "planned")), key=lambda p: str(p["ended_on"] or p["planted_on"] or ""))
        p = now[0] if now else (gone[-1] if gone else None)
        props: Dict[str, Any] = {"uid": r["uid"], "layer": r["layer"], "name": r["name"], "plantings": len(ps),
                                 "planting_uid": None, "status": "empty"}
        try:
            sa = json.loads(r["attrs"]) if r["attrs"] else {}
        except ValueError:
            sa = {}
        if isinstance(sa, dict) and (sa.get("planned") or sa.get("state") == "planned"):
            props["planned"] = True  # a tank or valve still to be built: drawn faded
        if p is not None:
            firsts = [str(x["planted_on"])[:10] for x in ps if x["planted_on"]]
            w, h = crown(p["canopy_layer"], p["growth_form"], p["planted_on"], p["status"], p["height_m"], today)
            fw, fh = full_size(p["canopy_layer"], p["growth_form"])
            quiet = None
            if p["last_at"]:
                try:
                    quiet = (today - dt.date.fromisoformat(str(p["last_at"])[:10])).days
                except ValueError:
                    quiet = None
            attention = None
            if p["status"] == "alive":
                if p["to_check"]:
                    attention = TO_CHECK
                elif p["health"] and str(p["health"]).strip().lower() not in ("healthy", "good", "ok", "fine", "thriving"):
                    attention = "Last check: %s" % str(p["health"]).lower()
                elif p["pest_at"] and (today - dt.date.fromisoformat(str(p["pest_at"])[:10])).days <= PEST_DAYS:
                    attention = "Pest or disease seen lately"
                elif quiet is None or quiet > QUIET_DAYS:
                    attention = "No news for over a year"
            props.update({
                "planting_uid": p["uid"] if now else None, "last_planting_uid": p["uid"],
                # A plant that died stays where it stood (a stump, until it is taken out); taken out or finished, it has gone.
                "status": p["status"] if now else ("dead" if p["status"] == "dead" else "gone"), "planted_on": p["planted_on"],
                "planted_year": int(str(p["planted_on"])[:4]) if p["planted_on"] and str(p["planted_on"])[:4].isdigit() else None,
                "from": min(firsts) if firsts else None,
                "until": None if now else (str(p["ended_on"])[:10] if p["ended_on"] else today.isoformat()),
                "species": p["common_name"] or p["scientific_name"], "nickname": p["nickname"] if now else None,
                "label": p["label"], "number": p["number"], "canopy_layer": p["canopy_layer"], "form": p["growth_form"],
                "support_uid": p["support_uid"] if now else None, "events": p["n_events"],
                # how many plants stand here: a row of several plants counts each (counts.living_plants' rule)
                "count": sum(int(x["n"] or 1) for x in now if x["status"] == p["status"]) if now else int(p["n"] or 1),
                "to_check": bool(p["to_check"]) if now else False,
                "crown_m": w, "height_m": h, "crown_full_m": fw, "height_full_m": fh,
                "measured_m": p["height_m"], "days_quiet": quiet, "attention": attention})
        feats.append({"type": "Feature", "geometry": g, "properties": props})
    # Climbers name their support tree's spot, to draw the line between them; hidden plants' links are dropped.
    spot_of = {f["properties"].get("planting_uid"): f["properties"]["uid"] for f in feats if f["properties"].get("planting_uid")}
    for f in feats:
        s = f["properties"].get("support_uid")
        if s:
            f["properties"]["support_spot"] = spot_of.get(s)
            if not spot_of.get(s):
                f["properties"]["support_uid"] = None
    return feats


def export_geojson(farm_path: str, out_dir: str, include_sensitive: bool = False) -> Dict[str, int]:
    con = sqlite3.connect(_places.sqlite_uri(farm_path), uri=True)
    try:
        data = build_all(con, include_sensitive)
    finally:
        con.close()
    os.makedirs(out_dir, exist_ok=True)
    counts = {}
    for name in FILES:
        _write(os.path.join(out_dir, name), data[name])
        d = data[name]
        counts[name.split(".")[0]] = len(d["features"]) if "features" in d else len(d)
    return counts
