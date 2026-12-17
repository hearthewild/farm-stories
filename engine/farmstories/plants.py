"""Changing a plant from the desktop: its details, and taking a moment back out of its story.

Nothing is lost. A change to the details is kept in the plant's story as a "changed" moment that lists each field
before and after; a plant marked dead gets a "died" moment, as the phone gives it. Heights come in as "measured"
moments through the field-log route (they are append-only, so the plant's growth over time is never overwritten), and a
moment taken back out is only marked deleted.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
import json
import math
import re
import sqlite3
from typing import Any, Dict, List, Optional

from . import changes as _changes
from . import counts as _counts
from . import journal as _j
from . import plantdb as _db
from .gpkg import blob_to_geojson
from . import ids as _ids
from . import plainjson as _plain

STATUSES = ("alive", "planned", "dead", "removed")
TEXT = {"variety": 120, "source": 300, "notes": 4000, "end_reason": 300}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Moments a person adds by hand that can be taken back out. Planting and naming stay: they change the plant itself.
REMOVABLE = {"note", "observation", "measured", "pruned", "mulched", "watered", "input_applied", "pest", "disease",
             "harvest", "photo"}
GONE_REASON = "Not found on the ground (it was in farmOS)"
HEALTH = ("Healthy", "Stressed")  # the values QGIS's health_status used
LAYERS, NATIVE, FORMS = _db.LAYERS, _db.NATIVE, _db.FORMS  # NATIVE's "Verify": not sure yet (QGIS's word)
# Jobs a plant does on the farm (QGIS's func_ columns, and a few more a farmer can tick)
FUNCTIONS = ("nitrogen_fixer", "support_tree", "windbreak", "shade", "fodder", "mulch", "timber", "firewood",
             "fruit", "medicinal", "bird_food", "pollinators", "hedge")
MAX_HEIGHT_M = 80.0


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _date(v: Any, what: str) -> Optional[str]:
    s = str(v or "").strip()[:10]
    if not s:
        return None
    if not DATE_RE.match(s):
        raise ValueError("%s should be a date like 2024-06-30" % what)
    try:
        dt.date.fromisoformat(s)
    except ValueError:
        raise ValueError("%s is not a real date" % what)
    return s


def height(v: Any) -> float:
    """A measured height in metres, checked: more than nothing and less than the tallest trees."""
    try:
        h = _plain.number(v)
    except (TypeError, ValueError):
        raise ValueError("a height should be a number of metres")
    if not 0 < h <= MAX_HEIGHT_M:
        raise ValueError("a height should be between 1 cm and %d m" % MAX_HEIGHT_M)
    return round(h, 3)


def name_of(label: Optional[str], number: Optional[int]) -> str:
    """How a plant is told apart from others of its kind: "Silver Oak #14"."""
    return "%s #%d" % (label or "Plant", number) if number else (label or "Plant")


# The same in SQL, for a plantings table called p.
NAME_SQL = "COALESCE(p.label, 'Plant') || COALESCE(' #' || p.number, '')"


def latest_health(con: sqlite3.Connection, uid: str) -> Optional[str]:
    r = con.execute("SELECT json_extract(attrs, '$.health_status') FROM events WHERE subject_type='planting' "
                    "AND subject_uid=? AND deleted_at IS NULL AND json_extract(attrs, '$.health_status') IS NOT NULL "
                    "ORDER BY at DESC, created_at DESC LIMIT 1", (uid,)).fetchone()
    return r[0] if r else None


def _attrs(v: Any) -> Dict[str, Any]:
    try:
        a = json.loads(v or "{}")
    except ValueError:
        return {}
    return a if isinstance(a, dict) else {}


def _plant_ref(con: sqlite3.Connection, v: Any, uid: str, what: str) -> Optional[str]:
    """Another plant this one points at (the tree it climbs, the plant it was a cutting from), or None to clear it."""
    s = str(v or "").strip()
    if not s:
        return None
    if s == uid:
        raise ValueError("a plant can't be its own %s" % what)
    if not con.execute("SELECT 1 FROM plantings WHERE uid=? AND deleted_at IS NULL", (s,)).fetchone():
        raise ValueError("that %s isn't on the farm" % what)
    return s


def _name_for(con: sqlite3.Connection, uid: Optional[str]) -> Optional[str]:
    if not uid:
        return None
    r = con.execute("SELECT label, number, nickname FROM plantings WHERE uid=?", (uid,)).fetchone()
    return (r[2] or name_of(r[0], r[1])) if r else None



def lonlat(v: Any) -> tuple:
    """{lon, lat} as two numbers on the earth."""
    try:
        lon, lat = _plain.number(v["lon"]), _plain.number(v["lat"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("a place needs lon and lat")
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("that place is not on the earth")
    return lon, lat


def how_far(a: Any, b: Any) -> Optional[str]:
    """From one [lon, lat] to another in words, "12 m north-east"; None when it is the same spot."""
    east, north = (b[0] - a[0]) * 111320 * math.cos(math.radians(a[1])), (b[1] - a[1]) * 110540
    m = math.hypot(east, north)
    if m < 0.3:
        return None
    way = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")[
        int((math.degrees(math.atan2(east, north)) % 360 + 22.5) // 45) % 8]
    return "%s %s" % ("%.1f m" % m if m < 10 else "%d m" % round(m) if m < 10000 else "%d km" % round(m / 1000), way)


def _move(con: sqlite3.Connection, old: Dict[str, Any], to: Any, device: str, new: Dict[str, Any]) -> Optional[str]:
    """Puts a plant where it really stands. Its spot moves, with what climbs on it there. Where another plant stands (or
    stood) on the same spot, that one stays and this plant gets a spot of its own. Returns what happened, in words."""
    from . import shapes as _shapes
    lon, lat = lonlat(to)
    spot = con.execute("SELECT geom FROM spots WHERE uid=? AND deleted_at IS NULL", (old["spot_uid"],)).fetchone()
    was = (blob_to_geojson(spot[0]) or {}).get("coordinates") if spot else None
    said = how_far(was, [lon, lat]) if was else None
    if was and not said:
        return None
    shared = con.execute("SELECT 1 FROM plantings WHERE spot_uid=? AND uid<>? AND support_uid IS NOT ? AND deleted_at IS NULL LIMIT 1",
                         (old["spot_uid"], old["uid"], old["uid"])).fetchone()
    own = bool(spot) and not shared
    at = _shapes.save_shape(con, {"table": "spots", "uid": old["spot_uid"] if own else None, "layer": None if own else "plant_spot",
                                  "geometry": {"type": "Point", "coordinates": [lon, lat]}, "accuracy_m": to.get("accuracy_m"),
                                  "how": "gps" if to.get("how") == "gps" else "tapped", "why": "moved"}, device, commit=False)
    if not own:
        new["spot_uid"], new["area_uid"] = at["uid"], at.get("area_uid")
        con.execute("UPDATE plantings SET spot_uid=?, area_uid=?, updated_at=?, device_uid=? WHERE spot_uid=? AND support_uid=? "
                    "AND deleted_at IS NULL", (at["uid"], at.get("area_uid"), _now(), device or None, old["spot_uid"], old["uid"]))
    return "moved %s" % said if said else "on the map"


def _keeps_rows(fn):
    """Runs `fn(con, ...)` with rows by name, then puts the connection's row type back as it was."""
    import functools

    @functools.wraps(fn)
    def run(con, *a, **k):
        before = con.row_factory
        try:
            return fn(con, *a, **k)
        finally:
            con.row_factory = before
    return run

@_keeps_rows
def edit(con: sqlite3.Connection, uid: str, body: Dict[str, Any], device: str = "", commit: bool = True) -> Dict[str, Any]:
    """Changes any of a plant's details. Only the fields in `body` change. Returns what changed.

    Its own: kind, nickname ("" takes the name away), number (among plants of its kind), count, variety, planted_on,
    status (alive, stressed, planned, dead, removed; "stressed" is alive and looking stressed), health (Healthy or
    Stressed), ended_on, end_reason, source, notes, shade_tree (yes or no), functions (a list), support (the tree it
    climbs) and mother (the plant it was a cutting from). For its whole kind: layer, native and form (its type)."""
    con.row_factory = sqlite3.Row
    r = con.execute("SELECT p.*, sp.common_name, sp.scientific_name, sp.canopy_layer, sp.native_status, sp.growth_form "
                    "FROM plantings p "
                    "LEFT JOIN species sp ON sp.uid = p.species_uid WHERE p.uid=? AND p.deleted_at IS NULL",
                    (uid,)).fetchone()
    if not r:
        raise KeyError(uid)
    old = dict(r)
    body = dict(body)
    new: Dict[str, Any] = {}
    changes: Dict[str, list] = {}
    # A plant with no place on the map yet (often one from farmOS): {"place": {lon, lat, accuracy_m?, how?, spot_uid?}}
    # puts it there. A plant still to check on the ground is then found: it is there.
    place = body.get("place")
    if place is not None and old["spot_uid"]:
        if isinstance(place, dict) and place.get("spot_uid") == old["spot_uid"]:
            place = None   # sent again: it is already there
        else:
            raise ValueError("it is already on the map: move it there instead")
    # {"move": {lon, lat, accuracy_m?, how?}}: it stands somewhere else (the GPS was off). One not on the map is put there.
    move = body.get("move")
    if move is not None and not old["spot_uid"]:
        place, move = (place if place is not None else move), None
    if place is not None and "checked" not in body and "check" in _attrs(old["attrs"]):
        body["checked"] = "here"
    # A plant to check on the ground (one only farmOS knew of): {"checked": "here"} or {"checked": "gone"}.
    check = body.get("checked")
    if check is not None:
        if check not in ("here", "gone"):
            raise ValueError("checked is here or gone")
        if check == "gone":
            body["status"] = "removed"
            body.setdefault("end_reason", GONE_REASON)
    # "Stressed" is a living plant that looks stressed: its health is kept as a moment, so it has a history.
    if str(body.get("status") or "").strip().lower() == "stressed":
        body["status"], body["health"] = "alive", "Stressed"
    health = None
    if body.get("health") not in (None, ""):
        health = str(body["health"]).strip().capitalize()
        if health not in HEALTH:
            raise ValueError("health is Healthy or Stressed")
        if health == latest_health(con, uid):
            health = None

    species = old["species_uid"]
    if "kind" in body and str(body.get("kind") or "").strip():
        sp = _j._species(con, str(body["kind"]).strip()[:120], True, device, loose=False)
        if sp and sp != old["species_uid"]:
            name = con.execute("SELECT COALESCE(common_name, scientific_name) FROM species WHERE uid=?",
                               (sp,)).fetchone()[0]
            species = new["species_uid"] = sp
            changes["kind"] = [old["common_name"] or old["scientific_name"], name]
            # Its name and number follow its kind, so a mango isn't filed as avocado #12.
            new["label"], new["number"] = name, _j._next_number(con, sp)
            changes["label"] = [name_of(old["label"], old["number"]), name_of(name, new["number"])]
    if "nickname" in body:
        v = str(body.get("nickname") or "").strip()[:60] or None
        if v != old["nickname"]:
            new["nickname"] = v
            changes["nickname"] = [old["nickname"], v]
    if "number" in body and "number" not in new:
        try:
            n = int(str(body.get("number")).strip())
        except (TypeError, ValueError):
            raise ValueError("its number should be a whole number")
        if not 0 < n < 100000:
            raise ValueError("its number should be between 1 and 99999")
        if n != old["number"]:
            other = con.execute("SELECT nickname FROM plantings WHERE species_uid IS ? AND number=? AND uid<>? "
                                "AND deleted_at IS NULL" + ("" if species else " AND lower(label) IS lower(?)"),
                                (species, n, uid) + (() if species else (old["label"],))).fetchone()
            if other:
                raise ValueError("%s is already another plant%s" % (name_of(old["label"], n),
                                                                   " (%s)" % other[0] if other[0] else ""))
            new["number"] = n
            changes["number"] = [old["number"], n]
    if "count" in body:
        try:
            c = int(str(body.get("count")).strip())
        except (TypeError, ValueError):
            raise ValueError("how many should be a whole number")
        if not 0 < c <= 100000:
            raise ValueError("how many should be at least 1")
        if c != old["count"]:
            new["count"] = c
            changes["count"] = [old["count"], c]
    for k, n in TEXT.items():
        if k in body:
            v = str(body.get(k) or "").strip()[:n] or None
            if v != old[k]:
                new[k] = v
                changes[k] = [old[k], v]
    for k, what in (("planted_on", "The planted date"), ("ended_on", "The day it ended")):
        if k in body:
            v = _date(body.get(k), what)
            if v != old[k]:
                new[k] = v
                changes[k] = [old[k], v]
    if "status" in body:
        st = str(body.get("status") or "").strip()
        if st not in STATUSES:
            raise ValueError("status is one of: %s" % ", ".join(STATUSES + ("stressed",)))
        if st != old["status"]:
            new["status"] = st
            changes["status"] = [old["status"], st]
            if st in ("dead", "removed") and not (new.get("ended_on") or old["ended_on"]):
                # the farm's own day when it was said: a server's clock is in UTC, and the word may have waited for it
                new["ended_on"] = _counts.local_day(_counts.said_at(body), _counts.tz_minutes(con))
                changes["ended_on"] = [old["ended_on"], new["ended_on"]]
            if st in ("alive", "planned") and (new.get("ended_on") or old["ended_on"]) and "ended_on" not in body:
                new["ended_on"] = None
                changes["ended_on"] = [old["ended_on"], None]
    planted, ended = new.get("planted_on", old["planted_on"]), new.get("ended_on", old["ended_on"])
    if planted and ended and ended < planted:
        raise ValueError("it can't end before it was planted")
    for k, col, what in (("support", "support_uid", "support tree"), ("mother", "mother_uid", "mother plant")):
        if k in body:
            v = _plant_ref(con, body.get(k), uid, what)
            if v != old[col]:
                new[col] = v
                changes[k] = [_name_for(con, old[col]), _name_for(con, v)]

    a = _attrs(old["attrs"])
    a0 = dict(a)
    if "shade_tree" in body:
        yes = body.get("shade_tree") in (True, 1, "1", "yes", "Yes", "true")
        a["bf_shade_species"] = "Yes" if yes else "No"
        was = str(a0.get("bf_shade_species") or "").lower() in ("yes", "true", "1")
        if was != yes:
            changes["shade_tree"] = [was, yes]
    if "functions" in body:
        fs = body.get("functions") or []
        if not isinstance(fs, list):
            raise ValueError("functions is a list")
        fs = sorted({str(f).strip().lower().replace(" ", "_") for f in fs if str(f).strip()})
        bad = [f for f in fs if f not in FUNCTIONS and f not in (a0.get("functions") or [])]
        if bad:
            raise ValueError("not a job a plant does here: %s" % ", ".join(bad))
        if fs:
            a["functions"] = fs
        else:
            a.pop("functions", None)
        if sorted(a0.get("functions") or []) != fs:
            changes["functions"] = [a0.get("functions") or [], fs]
    if check is not None:
        a.pop("check", None)
        a["checked_on"] = dt.date.today().isoformat()
    if a != a0:
        new["attrs"] = json.dumps(a, ensure_ascii=False, sort_keys=True)

    # The layer and native status belong to its kind: changing them changes them for every plant of that kind.
    kind_new: Dict[str, Any] = {}
    for k, col, allowed in (("layer", "canopy_layer", LAYERS), ("native", "native_status", NATIVE),
                            ("form", "growth_form", FORMS)):
        if k in body:
            v = str(body.get(k) or "").strip() or None
            if v is not None and v not in allowed:
                raise ValueError("%s is one of: %s" % (k, ", ".join(allowed)))
            cur = old[col] if species == old["species_uid"] else \
                con.execute("SELECT %s FROM species WHERE uid=?" % col, (species,)).fetchone()[0]
            if v != cur:
                if not species:
                    raise ValueError("give it a kind first")
                kind_new[col] = v
                changes[k] = [cur, v]

    if place is not None:
        if not isinstance(place, dict):
            raise ValueError("place is {lon, lat}")
        try:
            lon, lat = _plain.number(place["lon"]), _plain.number(place["lat"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("place needs lon and lat")
        from . import shapes as _shapes
        spot = _shapes.save_shape(con, {"table": "spots", "uid": place.get("spot_uid"), "layer": "plant_spot",
                                        "geometry": {"type": "Point", "coordinates": [lon, lat]},
                                        "accuracy_m": place.get("accuracy_m"),
                                        "how": "tapped" if place.get("how") == "tapped" else "gps"}, device, commit=False)
        new["spot_uid"] = spot["uid"]
        if spot.get("area_uid"):
            new["area_uid"] = spot["area_uid"]
        changes["place"] = [None, "on the map"]
    if move is not None:
        said = _move(con, old, move, device, new)
        if said:
            changes["place"] = [None, said]

    moves = {"moves": True} if body.get("move") is not None else {}   # an engine too old to move a plant doesn't say this
    if not changes and check is None and health is None:
        return {"uid": uid, "changed": [], **moves}

    now = _now()
    if new:
        sets = ", ".join("%s=?" % k for k in new)
        con.execute("UPDATE plantings SET %s, updated_at=?, device_uid=? WHERE uid=?" % sets,
                    (*new.values(), now, device or None, uid))
    if kind_new:
        con.execute("UPDATE species SET %s, updated_at=?, device_uid=? WHERE uid=?"
                    % ", ".join("%s=?" % k for k in kind_new), (*kind_new.values(), now, device or None, species))

    def moment(kind: str, at: str, notes: Optional[str], attrs: Dict[str, Any]) -> None:
        con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, subject_uid, "
                    "notes, origin, attrs) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (str(_ids.uuid4()), now, now, device or None, at, kind, "planting", uid, notes, "manual",
                     json.dumps(attrs, ensure_ascii=False)))

    # Its story keeps every change. A death is a "died" moment, as the phone logs it; the rest one "changed" moment.
    died = changes.get("status", [None, None])[1] == "dead"
    rest = {k: v for k, v in changes.items() if not (died and k in ("status", "ended_on", "end_reason"))}
    if died:
        moment("died", ended or now[:10], new.get("end_reason", old["end_reason"]), {})
    elif new.get("ended_on") and old["status"] == "dead" and new.get("status", "dead") == "dead":
        # the day it died was put right: its "died" moment moves there, and the change below keeps the day it had
        con.execute("UPDATE events SET at=?, updated_at=? WHERE uid=(SELECT uid FROM events WHERE subject_type='planting' "
                    "AND subject_uid=? AND kind='died' AND deleted_at IS NULL ORDER BY created_at DESC, fid DESC LIMIT 1)",
                    (new["ended_on"], now, uid))
    if check is not None:
        moment("observation", now, "Checked on the ground: still there" if check == "here"
               else "Checked on the ground: not there", {"checked": check})
        rest = {k: v for k, v in rest.items() if k not in ("status", "ended_on", "end_reason")} if check == "gone" else rest
    if health is not None:
        moment("observation", now, "Looks stressed" if health == "Stressed" else "Looks healthy",
               {"health_status": health})
    if rest:
        moment("changed", now, None, {"changes": rest})
    if commit:
        con.commit()
    out = {"uid": uid, "changed": sorted(changes) + (["checked"] if check is not None else [])
           + (["health"] if health is not None else []),
           "label": new.get("label", old["label"]), "number": new.get("number", old["number"]),
           "changes": {**changes, **({"health": [None, health]} if health is not None else {})}, **moves}   # each [was, is now]
    return out


@_keeps_rows
def merge_kinds(con: sqlite3.Connection, keep: str, drop: str, name: Optional[str] = None,
                device: str = "") -> Dict[str, Any]:
    """Two kinds that are the same plant ("Pepper" and "Black Pepper") become one. `keep` and `drop` are kind names or
    uids. The plants of `drop` join `keep`, numbered after its own (Pepper 1 becomes Pepper 54), each with a "changed"
    moment in its story; plans, harvests and nursery batches follow. `name` renames the kind that is kept; the old
    names still find it. The dropped kind is marked deleted, with a note of where it went, so nothing is lost."""
    con.row_factory = sqlite3.Row

    def find(v: str) -> sqlite3.Row:
        v = (v or "").strip()
        r = con.execute("SELECT * FROM species WHERE deleted_at IS NULL AND (uid=? OR lower(common_name)=lower(?) "
                        "OR (common_name IS NULL AND lower(scientific_name)=lower(?)))", (v, v, v)).fetchall()
        if len(r) != 1:
            raise ValueError("no kind called %s" % v if not r else "more than one kind is called %s" % v)
        return r[0]

    k, d = find(keep), find(drop)
    if k["uid"] == d["uid"]:
        raise ValueError("those are the same kind")
    old_name = k["common_name"] or k["scientific_name"]
    new_name = (name or "").strip()[:120] or old_name
    ctx = _changes.current()
    if ctx and not ctx.get("label"):  # how it reads in Recent changes
        ctx["label"] = "Merged the kinds “%s” and “%s” into one: %s" % (
            d["common_name"] or d["scientific_name"], old_name, new_name)
    now = _now()
    # The kept kind remembers the other names (and the dropped kind's notes it didn't have).
    ka, da = _attrs(k["attrs"]), _attrs(d["attrs"])
    also = [x for x in ka.get("also", []) if isinstance(x, str)]
    for x in (old_name, d["common_name"], d["scientific_name"]):
        if x and x.lower() != new_name.lower() and x.lower() not in (a.lower() for a in also) \
                and x != k["scientific_name"]:
            also.append(x)
    attrs = dict({kk: vv for kk, vv in da.items() if kk not in ("also", "merged_into")}, **ka)
    if also:
        attrs["also"] = also
    sets = {"common_name": new_name if k["common_name"] or name else k["common_name"],
            "attrs": json.dumps(attrs, ensure_ascii=False, sort_keys=True)}
    for col in ("scientific_name", "growth_form", "canopy_layer", "lifecycle", "native_status"):
        if k[col] is None and d[col] is not None:
            sets[col] = d[col]
    if d["sensitive"] and not k["sensitive"]:     # a threatened kind stays off the maps and reports under its new name
        sets["sensitive"] = d["sensitive"]
    con.execute("UPDATE species SET %s, updated_at=?, device_uid=? WHERE uid=?" % ", ".join("%s=?" % c for c in sets),
                (*sets.values(), now, device or None, k["uid"]))
    # The kept kind's own plants take its new name; their numbers stay.
    renamed = 0
    if new_name != old_name:
        renamed = con.execute("UPDATE plantings SET label=?, updated_at=?, device_uid=? WHERE species_uid=? "
                              "AND lower(label) IS lower(?)", (new_name, now, device or None, k["uid"], old_name)).rowcount
    # The other kind's plants join it, numbered after its own; each story says what it was called.
    moved = []
    for p in con.execute("SELECT uid, label, number, deleted_at FROM plantings WHERE species_uid=? "
                         "ORDER BY deleted_at IS NOT NULL, number, fid", (d["uid"],)).fetchall():
        num = _j._next_number(con, k["uid"])
        con.execute("UPDATE plantings SET species_uid=?, label=?, number=?, updated_at=?, device_uid=? WHERE uid=?",
                    (k["uid"], new_name, num, now, device or None, p["uid"]))
        if p["deleted_at"] is None:
            was, now_is = name_of(p["label"], p["number"]), name_of(new_name, num)
            con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, "
                        "subject_uid, notes, origin, attrs) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (str(_ids.uuid4()), now, now, device or None, now, "changed", "planting", p["uid"], None,
                         "manual", json.dumps({"changes": {"kind": [d["common_name"] or d["scientific_name"], new_name],
                                                           "label": [was, now_is]}}, ensure_ascii=False)))
            moved.append({"uid": p["uid"], "was": was, "now": now_is})
    for t in ("plan_items", "harvest_lots", "nursery_batches"):
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
            con.execute("UPDATE %s SET species_uid=?, updated_at=? WHERE species_uid=?" % t, (k["uid"], now, d["uid"]))
    con.execute("UPDATE species SET deleted_at=?, updated_at=?, device_uid=?, attrs=? WHERE uid=?",
                (now, now, device or None, json.dumps(dict(da, merged_into=k["uid"]), ensure_ascii=False,
                                                      sort_keys=True), d["uid"]))
    con.commit()
    return {"kind": new_name, "uid": k["uid"], "merged": d["common_name"] or d["scientific_name"], "moved": moved,
            "renamed": renamed}


def remove_moment(con: sqlite3.Connection, planting_uid: str, event_uid: str, device: str = "") -> Dict[str, Any]:
    """Takes a moment someone added by hand back out of a plant's story (it stays in the file, marked deleted)."""
    r = con.execute("SELECT kind, origin FROM events WHERE uid=? AND subject_type='planting' AND subject_uid=? "
                    "AND deleted_at IS NULL", (event_uid, planting_uid)).fetchone()
    if not r:
        raise KeyError(event_uid)
    if r[0] not in REMOVABLE or r[1] != "manual":
        raise ValueError("only moments added by hand can be taken out (not its planting, its name or imported ones)")
    now = _now()
    con.execute("UPDATE events SET deleted_at=?, updated_at=?, device_uid=COALESCE(?, device_uid) WHERE uid=?",
                (now, now, device or None, event_uid))
    con.commit()
    return {"removed": event_uid}


@_keeps_rows
def register(con: sqlite3.Connection, year: Optional[int] = None) -> Dict[str, Any]:
    """Every plant on the farm, one row each, for the plants report: its kind and number, where it is, how many, its
    status and health, its latest height, and what it has given (harvests recorded against it). Threatened species
    are left out, as on every report. Harvests recorded for a kind but not one plant are summed per kind."""
    year = year or dt.date.today().year
    con.row_factory = sqlite3.Row
    y = str(year)
    # Harvests by plant, from the harvest register: a lot from several plants (attrs.plants) is shared equally between
    # them, as on the Harvests page (farmwork.harvests), so the plants' shares add up to the lots' weight.
    from .book import lot_plants
    mine: Dict[str, Dict[str, float]] = defaultdict(lambda: {"kg": 0.0, "kg_year": 0.0, "pieces": 0.0, "lots": 0})
    try:
        lots = con.execute("SELECT day, weight_kg, count, planting_uid, attrs FROM harvest_lots WHERE deleted_at IS NULL").fetchall()
    except sqlite3.OperationalError:
        lots = []
    for lot in lots:
        ps = lot_plants({"planting_uid": lot[3], "attrs": lot[4]})
        for u in ps:
            m = mine[u]
            m["kg"] += (lot[1] or 0) / len(ps)
            m["kg_year"] += (lot[1] or 0) / len(ps) if str(lot[0] or "")[:4] == y else 0
            m["pieces"] += (lot[2] or 0) / len(ps)
            m["lots"] += 1
    rows = []
    for r in con.execute(
        "SELECT p.uid, p.label, p.number, p.nickname, p.count, p.status, p.planted_on, p.ended_on, p.variety, p.source, "
        "p.species_uid, COALESCE(sp.common_name, sp.scientific_name, p.label, 'Plant') AS kind, sp.canopy_layer, "
        "a.name AS area, json_extract(CASE WHEN json_valid(p.attrs) THEN p.attrs END, '$.check') AS to_check, "
        "(SELECT json_extract(e.attrs, '$.health_status') || '|' || substr(e.at, 1, 10) FROM events e "
        "  WHERE e.subject_type='planting' AND e.subject_uid=p.uid AND e.deleted_at IS NULL "
        "  AND json_extract(e.attrs, '$.health_status') IS NOT NULL ORDER BY e.at DESC, e.created_at DESC LIMIT 1) AS health, "
        "(SELECT json_extract(e.attrs, '$.height_m') || '|' || substr(e.at, 1, 10) FROM events e "
        "  WHERE e.subject_type='planting' AND e.subject_uid=p.uid AND e.kind='measured' AND e.deleted_at IS NULL "
        "  AND json_extract(e.attrs, '$.height_m') IS NOT NULL ORDER BY e.at DESC, e.created_at DESC LIMIT 1) AS height, "
        "(SELECT max(substr(e.at, 1, 10)) FROM events e WHERE e.subject_type='planting' AND e.subject_uid=p.uid "
        "  AND e.deleted_at IS NULL) AS last_noted, "
        "(SELECT count(*) FROM events e WHERE e.subject_type='planting' AND e.subject_uid=p.uid AND e.kind='harvest' "
        "    AND e.deleted_at IS NULL) AS harvests "
        "FROM plantings p LEFT JOIN species sp ON sp.uid=p.species_uid LEFT JOIN areas a ON a.uid=p.area_uid "
        "WHERE p.deleted_at IS NULL AND COALESCE(sp.sensitive, 0)=0 ORDER BY kind, p.number, p.fid"):
        health, h_on = (r["health"].split("|") + [None])[:2] if r["health"] else (None, None)
        height, ht_on = (r["height"].split("|") + [None])[:2] if r["height"] else (None, None)
        rows.append({
            "uid": r["uid"], "kind": r["kind"], "label": r["label"], "number": r["number"], "nickname": r["nickname"],
            "area": r["area"], "count": r["count"] or 1, "status": r["status"],
            "stressed": r["status"] == "alive" and health == "Stressed", "health": health, "health_on": h_on,
            "planted_on": r["planted_on"], "ended_on": r["ended_on"], "variety": r["variety"], "source": r["source"],
            "layer": r["canopy_layer"], "to_check": bool(r["to_check"]),
            "height_m": round(float(height), 2) if height else None, "height_on": ht_on,
            "last_noted": r["last_noted"], "harvests": (r["harvests"] or 0) + mine[r["uid"]]["lots"],
            "harvest_kg": round(mine[r["uid"]]["kg"], 2), "harvest_kg_year": round(mine[r["uid"]]["kg_year"], 2),
            "harvest_count": round(mine[r["uid"]]["pieces"])})
    kinds: Dict[str, Dict[str, Any]] = {}
    for r in con.execute(
        "SELECT COALESCE(sp.common_name, sp.scientific_name, h.crop) AS kind, sum(h.weight_kg), sum(h.count), count(*), "
        "sum(CASE WHEN substr(h.day, 1, 4)=? THEN h.weight_kg END) FROM harvest_lots h "
        "LEFT JOIN species sp ON sp.uid=h.species_uid WHERE h.deleted_at IS NULL AND COALESCE(sp.sensitive, 0)=0 "
        "GROUP BY 1", (y,)):
        kinds[r[0]] = {"kg": round(r[1] or 0, 2), "count": r[2] or 0, "lots": r[3], "kg_year": round(r[4] or 0, 2)}
    return {"year": year, "plants": rows, "harvest_by_kind": kinds}


def _point(blob: Any) -> Optional[tuple]:
    g = blob_to_geojson(blob) if blob else None
    return (g["coordinates"][0], g["coordinates"][1]) if g and g.get("type") == "Point" else None


def _metres(a: tuple, b: tuple) -> float:
    import math
    k = 111320.0
    return math.hypot((a[0] - b[0]) * k * math.cos(math.radians((a[1] + b[1]) / 2)), (a[1] - b[1]) * k)


@_keeps_rows
def nearby(con: sqlite3.Connection, lon: float, lat: float, radius_m: float = 15.0, limit: int = 8,
           climbers: bool = False) -> List[Dict[str, Any]]:
    """Living plants near a point, nearest first: the trees a new climber could go up (climbers left out unless asked),
    or the plant a cutting came from. Each says how far it is and how many plants already climb it."""
    con.row_factory = sqlite3.Row
    here = (float(lon), float(lat))
    out = []
    for r in con.execute(
            "SELECT p.uid, p.label, p.number, p.nickname, sp.growth_form, sp.canopy_layer, s.geom, "
            "(SELECT count(*) FROM plantings c WHERE c.support_uid=p.uid AND c.status IN ('alive','planned') "
            " AND c.deleted_at IS NULL) AS climbers "
            "FROM plantings p JOIN spots s ON s.uid=p.spot_uid LEFT JOIN species sp ON sp.uid=p.species_uid "
            "WHERE p.status='alive' AND p.deleted_at IS NULL AND s.deleted_at IS NULL AND COALESCE(sp.sensitive,0)=0"):
        if not climbers and _db.is_climber(r["growth_form"], r["canopy_layer"]):
            continue
        pt = _point(r["geom"])
        if not pt:
            continue
        m = _metres(here, pt)
        if m <= radius_m:
            out.append({"uid": r["uid"], "name": name_of(r["label"], r["number"]), "nickname": r["nickname"],
                        "metres": round(m, 1), "climbers": r["climbers"]})
    return sorted(out, key=lambda x: x["metres"])[:limit]


def support_for(con: sqlite3.Connection, lon: float, lat: float, within_m: float = 3.0) -> Optional[str]:
    """The tree a climber planted here goes up, as QGIS kept it: the nearest living tree within a few metres, one with
    nothing on it yet if there is one."""
    near = nearby(con, lon, lat, within_m, 20)
    free = [x for x in near if not x["climbers"]]
    pick = (free or near or [None])[0]
    return pick["uid"] if pick else None


def delete(con: sqlite3.Connection, uid: str, device: str = "") -> Dict[str, Any]:
    """Takes a plant added by mistake off the farm (marked deleted, with its spot if nothing else grows there; an undo
    brings it back). A plant that was really there and is gone is "removed" or "dead" instead: that keeps its story.
    A tree other plants climb can't be deleted until they are moved."""
    r = con.execute("SELECT label, number, nickname, spot_uid, count, attrs FROM plantings WHERE uid=? AND deleted_at IS NULL",
                    (uid,)).fetchone()
    if not r:
        raise KeyError(uid)
    held = con.execute("SELECT count(*) FROM plantings WHERE support_uid=? AND status IN ('alive','planned') "
                       "AND deleted_at IS NULL", (uid,)).fetchone()[0]
    if held:
        raise ValueError("%d %s on it: give %s another tree first" % (held, "plant climbs" if held == 1 else "plants climb",
                                                                      "it" if held == 1 else "them"))
    now = _now()
    con.execute("UPDATE plantings SET deleted_at=?, updated_at=?, device_uid=? WHERE uid=?", (now, now, device or None, uid))
    # its moments go with it (planted, died, named...), so a plant added by mistake is never counted anywhere; the undo
    # brings them back with it
    con.execute("UPDATE events SET deleted_at=?, updated_at=?, device_uid=COALESCE(?, device_uid) WHERE subject_type='planting' "
                "AND subject_uid=? AND deleted_at IS NULL", (now, now, device or None, uid))
    if r[3] and not con.execute("SELECT 1 FROM plantings WHERE spot_uid=? AND deleted_at IS NULL", (r[3],)).fetchone():
        con.execute("UPDATE spots SET deleted_at=?, updated_at=?, device_uid=? WHERE uid=?", (now, now, device or None, r[3]))
    batch = _attrs(r[5]).get("nursery_uid")
    if batch:     # planted out of a nursery batch by mistake: its plants are back in the nursery
        con.execute("UPDATE nursery_batches SET planted_count=max(0, COALESCE(planted_count, 0) - ?), "
                    "status=CASE WHEN status='planted' THEN 'ready' ELSE status END, updated_at=? WHERE uid=?",
                    (max(1, int(r[4] or 1)), now, batch))
    con.commit()
    return {"deleted": uid, "name": r[2] or name_of(r[0], r[1])}
