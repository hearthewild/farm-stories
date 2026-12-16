"""Plan my farm: Claude (or the computer model) drafts a planting plan; the farmer accepts lines one by one.

What the planner is shown (and what it never sees):
- The layout in metres from an arbitrary corner of the farm (x east, y north): areas with their size and middle,
  each plant's kind and place. NEVER map coordinates, the farm's name, land records or threatened plants.
- What grows, by layer; the weather in numbers (rain in a normal year, warmth); the farmer's goals and note.
- The designer: when the farmer holds a Permaculture Design Certificate (PDC), the plan speaks their language:
  zones 0-5, sectors (sun, wind, water, fire, wildlife), guilds, stacking functions, edges.

A draft is stored in plan_items, one row per line. Accepting a line turns its points back into map places on this
computer and adds 'planned' plants there (dashed on the map). Planting them later is done in the journal or on the map.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sqlite3
import struct
from typing import Any, Callable, Dict, List, Optional, Tuple

from .gpkg import blob_to_geojson, make_blob
from . import journal as _journal
from . import ids as _ids

GOALS = {
    "pollinators": "More pollinators and flowers through the year",
    "birds": "More birds: fruit, insects, nesting and cover",
    "shade_coffee": "Shade for coffee (Bird Friendly: tall mixed native shade, several layers)",
    "pepper": "Pepper on living supports",
    "windbreak": "A windbreak on the windy side",
    "water": "Hold water: swales, ponds, mulch, deep roots",
    "fruit": "Fruit for the family through the year",
    "soil": "Feed the soil: nitrogen fixers, chop-and-drop, biomass",
    "native": "More native and wild plants",
    "income": "A small income from what grows",
}
SHORT = {"pollinators": "Pollinators", "birds": "Birds", "shade_coffee": "Coffee shade", "pepper": "Pepper",
         "windbreak": "Windbreak", "water": "Water", "fruit": "Fruit", "soil": "Soil", "native": "Natives", "income": "Income"}
SEASONS = ["now", "before the monsoon", "with the first rains", "after the monsoon", "winter", "summer", "next year"]
LAYERS = ["canopy", "sub-canopy", "shrub", "herb", "ground cover", "root", "climber"]

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["overview", "notes", "years", "months", "avoid", "items"],
    "properties": {
        "overview": {"type": "string"},
        "notes": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["title", "text"],
            "properties": {"title": {"type": "string"}, "text": {"type": "string"}}}},
        "years": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["when", "steps"],
            "properties": {"when": {"type": "string"}, "steps": {"type": "array", "items": {"type": "string"}}}}},
        "months": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["month", "steps"],
            "properties": {"month": {"type": "integer"}, "steps": {"type": "array", "items": {"type": "string"}}}}},
        "avoid": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["plant", "why"],
            "properties": {"plant": {"type": "string"}, "why": {"type": "string"}}}},
        "items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["what", "count", "layer", "area", "points", "spacing_m", "season", "why", "goal", "guild"],
            "properties": {
                "what": {"type": "string"},
                "count": {"type": "integer"},
                "layer": {"type": "string", "enum": LAYERS},
                "area": {"type": "string"},
                "points": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["x", "y"],
                    "properties": {"x": {"type": "number"}, "y": {"type": "number"}}}},
                "spacing_m": {"type": "number"},
                "season": {"type": "string", "enum": SEASONS},
                "why": {"type": "string"},
                "goal": {"type": "string"},
                "guild": {"type": "string"},
            }}},
    },
}

SYSTEM = """You help a farmer plan what to plant next on their own farm. You are shown the farm as a plan in metres
(x east, y north, from one corner), what already grows and where, the weather in numbers, and the farmer's goals.

Draft a practical plan of 4 to 12 lines. Each line is one kind of plant: how many, which layer, which area, the exact
points in metres where each goes (inside the farm, not on top of an existing plant: keep the spacing a grown plant
needs), the season to plant it, why, which goal it serves, and the guild it belongs to (the plants it helps and that
help it).

Rules:
- Prefer plants native to the region, and plants already doing well on this farm. Name plants by common name with the
  scientific name in brackets.
- Think in layers (canopy, sub-canopy, shrub, herb, ground cover, root, climber) and fill gaps rather than crowding.
- Pepper goes on a living support tree; say which.
- Never suggest invasive plants for this region.
- "soil_and_crop_fit" gives each area's soil (pH, texture, organic carbon %, salts) and where those numbers came from,
  what fed it in the last 12 months, and the crops that suit it. Prefer good fits; when you suggest something outside
  them, say why and what the soil needs first. "soil_from" is own_test, test_of_area_around (the test of a larger area
  it lies in), test_of_same_named_record, whole_farm_test, one_area_test, estimate (the public soil map, not a test)
  or none. When it is estimate or none, say in the summary that a soil test would make the plan surer.
- If something on the farm worries you (a monoculture, a bare slope, a thirsty plant in a dry spot), say so in a note.
- Speak plainly, in short sentences. No marketing words.

Besides the lines, the plan has parts the farmer reads and prints, each kept short and easy to scan:
- "overview": two or three sentences: what you see and the plan's main idea.
- "notes": 3 to 8 short notes, each with a title of 1 to 4 words ("Worries", "Soil", "Water", "Wind and sectors",
  "Certification", "Coffee"...) and 1 to 4 sentences. Anything you assumed and want checked goes here.
- "years": the succession, step by step: "Year 1", "Year 2", "Years 4-6"... each with 2 to 6 steps, one action each.
- "months": all 12 months of the coming year (month 1 = January), each with 1 to 4 steps for this farm and its
  weather: when to collect seed, dig, plant, mulch, water, weed, cut back, take cuttings.
- "avoid": plants never to plant here (invasive or wrong for this place), each with a short why. Can be empty.
Steps are short commands ("Plant vetiver slips along the west edge"), not paragraphs. Put no year or month plan in
the overview or the notes.
"""
PDC = """The farmer holds a Permaculture Design Certificate. Use permaculture design language where it helps: zones 0-5
(zone 0 is the home), sectors (sun, wind, water, fire, wildlife, views), guilds, stacking functions, edges, succession,
chop-and-drop. Put each line in its zone in the 'why'."""


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _meta(con: sqlite3.Connection, key: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else None


def designer(con: sqlite3.Connection) -> Dict[str, Any]:
    """Who designs this farm: the farmer's training, used by the planner and on the Certifications page."""
    return json.loads(_meta(con, "designer") or '{"pdc": false}')


def set_designer(con: sqlite3.Connection, d: Dict[str, Any]) -> Dict[str, Any]:
    out = {"pdc": bool(d.get("pdc")), "pdc_year": str(d.get("pdc_year") or "")[:4] or None,
           "pdc_course": (str(d.get("pdc_course") or "")[:120] or None)}
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('designer', ?)", (json.dumps(out),))
    con.commit()
    return out


# ------------------------------------------------------------------ the farm in metres
class Grid:
    """Map places <-> metres from the farm's south-west corner. The corner never leaves this computer."""

    def __init__(self, lon0: float, lat0: float):
        self.lon0, self.lat0 = lon0, lat0
        self.kx = 111320.0 * math.cos(math.radians(lat0))
        self.ky = 110574.0

    def m(self, lon: float, lat: float) -> Tuple[float, float]:
        return round((lon - self.lon0) * self.kx, 1), round((lat - self.lat0) * self.ky, 1)

    def ll(self, x: float, y: float) -> Tuple[float, float]:
        return self.lon0 + x / self.kx, self.lat0 + y / self.ky


def _coords(g: Dict[str, Any]) -> List[List[float]]:
    t, c = g["type"], g["coordinates"]
    if t == "Point":
        return [c]
    if t == "LineString":
        return c
    if t == "Polygon":
        return c[0]
    if t == "MultiPolygon":
        return [p for poly in c for p in poly[0]]
    return []


def _area_m2(ring: List[Tuple[float, float]]) -> float:
    return abs(sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1]
                   for i in range(len(ring)))) / 2


def layout(con: sqlite3.Connection) -> Tuple[Grid, Dict[str, Any]]:
    """The farm as the planner sees it."""
    farm = (_meta(con, "farm_name") or "").strip()
    scrub = (lambda s: re.sub(re.escape(farm), "the farm", s or "", flags=re.I)) if farm else (lambda s: s or "")
    shapes = []
    for table in ("areas", "spots"):
        for uid, name, layer, geom, attrs in con.execute(
                "SELECT uid, name, layer, geom, attrs FROM %s WHERE deleted_at IS NULL AND geom IS NOT NULL" % table):
            g = blob_to_geojson(geom)
            if g:
                shapes.append((table, uid, name, layer, g, json.loads(attrs or "{}")))
    pts = [p for s in shapes for p in _coords(s[4])]
    if not pts:
        return Grid(0, 0), {"areas": [], "plants": [], "size_m": [0, 0]}
    grid = Grid(min(p[0] for p in pts), min(p[1] for p in pts))
    xs, ys = zip(*(grid.m(p[0], p[1]) for p in pts))
    areas = []
    for table, uid, name, layer, g, attrs in shapes:
        if table != "areas" or g["type"] not in ("Polygon", "MultiPolygon") or attrs.get("land_record"):
            continue
        ring = [grid.m(p[0], p[1]) for p in _coords(g)]
        if len(ring) < 3:
            continue
        cx, cy = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
        areas.append({"name": scrub(name) or layer, "kind": layer, "size_m2": round(_area_m2(ring)),
                      "middle": [round(cx), round(cy)],
                      "outline": [[round(p[0]), round(p[1])] for p in ring[:: max(1, len(ring) // 12)]]})
    plants = []
    for kind, sci, layer, geom, status in con.execute(
            "SELECT COALESCE(sp.common_name, p.label), sp.scientific_name, sp.canopy_layer, s.geom, p.status "
            "FROM plantings p JOIN spots s ON s.uid=p.spot_uid LEFT JOIN species sp ON sp.uid=p.species_uid "
            "WHERE p.deleted_at IS NULL AND p.status IN ('alive','planned') AND COALESCE(sp.sensitive,0)=0"):
        g = blob_to_geojson(geom)
        if g and g["type"] == "Point":
            x, y = grid.m(*g["coordinates"][:2])
            plants.append({"kind": kind, "sci": sci, "layer": layer, "at": [x, y],
                           **({"planned": True} if status == "planned" else {})})
    return grid, {"size_m": [round(max(xs)), round(max(ys))], "areas": areas, "plants": plants}


def context(con: sqlite3.Connection) -> Tuple[Grid, Dict[str, Any]]:
    grid, lay = layout(con)
    kinds: Dict[str, int] = {}
    for p in lay["plants"]:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    # Only monthly averages go out, never the weather's place.
    normal = (json.loads(_meta(con, "wx_area") or "{}") or {}).get("normal") or {}
    climate: Dict[str, Any] = {"region": "tropical India, monsoon climate"}
    days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if normal.get("rain_mm_per_day"):
        climate["rain_mm_by_month"] = [round(r * d) for r, d in zip(normal["rain_mm_per_day"], days)]
        climate["rain_mm_year"] = sum(climate["rain_mm_by_month"])
    if normal.get("t_mean"):
        climate["mean_c_by_month"] = [round(t, 1) for t in normal["t_mean"]]
    out = {"layout": lay, "growing": dict(sorted(kinds.items(), key=lambda kv: -kv[1])), "climate": climate}
    try:
        from . import cropfit as _cropfit
        fit = _cropfit.for_planner(con)
        farm = (_meta(con, "farm_name") or "").strip()
        if farm:
            for a in fit["areas"]:
                a["area"] = re.sub(re.escape(farm), "the farm", a["area"] or "", flags=re.I)
        out["soil_and_crop_fit"] = fit
    except Exception:                                 # advice is extra: a plan is drafted without it
        pass
    return grid, out


# ------------------------------------------------------------------ asking a model
def _claude(model: str, schema: Optional[Dict[str, Any]] = None, effort: str = "high"):
    try:
        import anthropic
    except ImportError as ex:
        raise _journal.ReaderUnavailable("the Claude library is not installed (pip install anthropic)") from ex
    from . import ai as _ai
    client = _ai.client()   # the farmer's key from Settings, else ANTHROPIC_API_KEY or an `ant auth login` sign-in

    def ask(system: str, user: str) -> Dict[str, Any]:
        args = dict(model=model, max_tokens=32000, system=system, thinking={"type": "adaptive"},
                    messages=[{"role": "user", "content": user}],
                    output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema or SCHEMA}})
        try:
            with client.messages.stream(**args) as s:
                resp = s.get_final_message()
        except TypeError as ex:
            if "authentication" in str(ex).lower():
                raise _journal.ReaderUnavailable("Claude sign-in needed: run `ant auth login` or set ANTHROPIC_API_KEY") from ex
            raise
        except anthropic.APIConnectionError as ex:
            raise _journal.ReaderUnavailable("no internet connection") from ex
        except anthropic.AuthenticationError as ex:
            raise _journal.ReaderUnavailable("Claude sign-in needed: run `ant auth login` or set ANTHROPIC_API_KEY") from ex
        except anthropic.RateLimitError as ex:
            raise _journal.ReaderUnavailable("Claude is busy; try again in a minute") from ex
        except anthropic.APIStatusError as ex:
            if ex.status_code >= 500:
                raise _journal.ReaderUnavailable("Claude had a problem (%d); try again" % ex.status_code) from ex
            msg = getattr(ex, "message", "") or str(ex)
            raise _journal.ReaderUnavailable("Claude couldn't take this (%d: %s)" % (ex.status_code, msg[:200])) from ex
        if resp.stop_reason == "refusal":
            raise ValueError("Claude declined this request")
        if resp.stop_reason == "max_tokens":
            raise ValueError("the answer was too long")
        return json.loads(next(b.text for b in resp.content if b.type == "text"))

    return ask


def _local(model: str, schema: Optional[Dict[str, Any]] = None):
    import urllib.error
    import urllib.request

    def ask(system: str, user: str) -> Dict[str, Any]:
        body = json.dumps({"model": model, "stream": False, "format": schema or SCHEMA, "think": False,
                           "options": {"temperature": 0.3, "num_ctx": 32768},
                           "messages": [{"role": "system", "content": system},
                                        {"role": "user", "content": user + "\n\nAnswer with JSON only."}]})
        req = urllib.request.Request(_journal.OLLAMA + "/api/chat", data=body.encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=1200) as r:
                out = json.loads(r.read())
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                raise _journal.ReaderUnavailable("the computer model %s is not installed" % model) from ex
            raise _journal.ReaderUnavailable("the computer model had a problem (%d)" % ex.code) from ex
        except OSError as ex:
            raise _journal.ReaderUnavailable("Ollama is not running on this computer") from ex
        return json.loads(out["message"]["content"])

    return ask


# ------------------------------------------------------------------ drafting and accepting
def _inside(grid_size: List[int], p: Dict[str, Any]) -> bool:
    return -5 <= p.get("x", -99) <= grid_size[0] + 5 and -5 <= p.get("y", -99) <= grid_size[1] + 5


def draft(con: sqlite3.Connection, goals: List[str], note: str = "", ask: Optional[Callable] = None,
          use: str = "auto") -> Dict[str, Any]:
    """Ask for a plan and store it. use: 'auto' (Claude, then the computer model), 'claude' or 'local'."""
    goals = [g for g in goals if g in GOALS] or ["birds", "soil"]
    grid, ctx = context(con)
    des = designer(con)
    user = ("The farm (metres from one corner):\n%s\n\nGoals:\n%s\n\nThe farmer's note:\n<note>\n%s\n</note>"
            % (json.dumps(ctx, ensure_ascii=False), "\n".join("- " + GOALS[g] for g in goals), (note or "")[:2000]))
    system = SYSTEM + ("\n" + PDC if des.get("pdc") else "")
    by = "test"
    if ask is None:
        from . import ai as _ai
        _ai.require(con)
        model = _journal.claude_model(con)      # "Claude only" with the computer model chosen in Settings: Opus
        local = _journal.get_local_model(con)
        if use == "local" or (use == "auto" and _journal.get_model(con) == "local"):
            if not local:
                raise _journal.ReaderUnavailable("no computer model chosen in Settings")
            ask, by = _local(local), "local:" + local
        else:
            try:
                out = _claude(model)(system, user)
                by = model
            except _journal.ReaderUnavailable as first:
                if use == "claude" or not local:
                    raise
                try:
                    out = _local(local)(system, user)
                except _journal.ReaderUnavailable as second:
                    raise _journal.ReaderUnavailable("%s; and %s" % (first, second)) from second
                by = "local:" + local
            return _store(con, grid, ctx, goals, note, out, by)
    return _store(con, grid, ctx, goals, note, ask(system, user), by)


def _store(con, grid, ctx, goals, note, out, by) -> Dict[str, Any]:
    plan_uid = _ids.uuid4().hex
    now = _now()
    size = ctx["layout"]["size_m"]
    names = {a["name"].lower(): a for a in ctx["layout"]["areas"]}
    for i, it in enumerate(out.get("items") or []):
        if not isinstance(it, dict) or not it.get("what"):
            continue
        pts = [p for p in (it.get("points") or []) if isinstance(p, dict) and _inside(size, p)][:200]
        a = names.get(str(it.get("area") or "").lower())
        if not pts and a:
            pts = [{"x": a["middle"][0], "y": a["middle"][1]}]
        where = {"area": it.get("area"), "points": pts, "spacing_m": it.get("spacing_m"),
                 "map": [list(grid.ll(p["x"], p["y"])) for p in pts]}
        con.execute(
            "INSERT INTO plan_items (uid, plan_uid, status, what, count, where_json, season, why, goal, attrs, "
            "created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_ids.uuid4().hex, plan_uid, "draft", str(it["what"])[:200], int(it.get("count") or len(pts) or 1),
             json.dumps(where), it.get("season"), it.get("why"), it.get("goal"),
             json.dumps({"layer": it.get("layer"), "guild": it.get("guild"), "order": i}), now, now, "planner"))
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", ("plan:" + plan_uid, json.dumps(
        {"at": now, "goals": goals, "note": note, "summary": out.get("overview") or out.get("summary"), "by": by,
         "name": _default_name(goals), **_parts(out)})))
    con.commit()
    return plans(con, plan_uid)


def _parts(out: Dict[str, Any]) -> Dict[str, Any]:
    """The plan's readable parts, tidied: notes, years, the 12 months, what to avoid (older plans have none)."""
    s = lambda v, n=600: str(v or "").strip()[:n]
    notes = [{"title": s(x.get("title"), 60), "text": s(x.get("text"), 900)} for x in out.get("notes") or []
             if isinstance(x, dict) and s(x.get("text"))][:10]
    years = [{"when": s(x.get("when"), 40), "steps": [s(t, 300) for t in x.get("steps") or [] if s(t)][:8]}
             for x in out.get("years") or [] if isinstance(x, dict) and x.get("steps")][:12]
    months: Dict[int, List[str]] = {}
    for x in out.get("months") or []:
        try:
            m = int(x.get("month"))
        except (TypeError, ValueError, AttributeError):
            continue
        if 1 <= m <= 12:
            months.setdefault(m, []).extend(s(t, 300) for t in x.get("steps") or [] if s(t))
    avoid = [{"plant": s(x.get("plant"), 120), "why": s(x.get("why"), 300)} for x in out.get("avoid") or []
             if isinstance(x, dict) and s(x.get("plant"))][:12]
    return {"notes": notes, "years": years, "avoid": avoid,
            "months": [{"month": m, "steps": months[m][:6]} for m in sorted(months)]}


def _default_name(goals: List[str]) -> str:
    words = [SHORT.get(g, g) for g in goals][:3]
    return (" & ".join(words) if len(words) < 3 else "%s, %s & %s" % tuple(words)) + " plan" if words else "A plan"


def plans(con: sqlite3.Connection, only: Optional[str] = None) -> Dict[str, Any]:
    heads = {}
    for k, v in con.execute("SELECT key, value FROM farm_meta WHERE key LIKE 'plan:%'"):
        h = json.loads(v)
        if h.get("deleted_at"):
            continue
        heads[k[5:]] = dict({k2: v2 for k2, v2 in h.items() if k2 != "before"}, uid=k[5:], items=[],
                            name=h.get("name") or _default_name(h.get("goals") or []), can_undo=bool(h.get("before")))
    tasks = {r[0]: {"uid": r[0], "due": r[1], "status": r[2]} for r in con.execute(
        "SELECT uid, due, status FROM tasks WHERE deleted_at IS NULL AND attrs LIKE '%\"plan_item\"%'")}
    for row in con.execute(
            "SELECT uid, plan_uid, status, what, count, where_json, season, why, goal, attrs, planting_uids "
            "FROM plan_items WHERE deleted_at IS NULL ORDER BY fid"):
        if row[1] in heads:
            w = json.loads(row[5] or "{}")
            heads[row[1]]["items"].append({
                "uid": row[0], "status": row[2], "what": row[3], "count": row[4], "area": w.get("area"),
                "points": w.get("points"), "map": w.get("map"), "spacing_m": w.get("spacing_m"), "season": row[6],
                "why": row[7], "goal": row[8], **json.loads(row[9] or "{}"),
                "plantings": json.loads(row[10] or "[]")})
            it = heads[row[1]]["items"][-1]
            it["task"] = tasks.get(it.pop("task_uid", None) or "")
    out = sorted(heads.values(), key=lambda p: p["at"], reverse=True)
    if only:
        out = [p for p in out if p["uid"] == only]
    return {"plans": out, "goals": GOALS, "designer": designer(con), "layout": layout(con)[1]}


def decide(con: sqlite3.Connection, item_uid: str, status: str, device: str = "desktop") -> Dict[str, Any]:
    """accepted: add planned plants at the line's points. declined: keep it, crossed out. draft: undo."""
    if status not in ("accepted", "declined", "draft"):
        raise ValueError("status is accepted, declined or draft")
    row = con.execute("SELECT plan_uid, status, what, where_json, planting_uids, attrs FROM plan_items "
                      "WHERE uid=? AND deleted_at IS NULL", (item_uid,)).fetchone()
    if not row:
        raise ValueError("no such plan line")
    now = _now()
    made = json.loads(row[4] or "[]")
    if status == "accepted" and row[1] != "accepted":
        w = json.loads(row[3] or "{}")
        name = re.sub(r"\s*\(.*?\)\s*", " ", row[2]).strip()
        sci = (re.search(r"\(([^)]+)\)", row[2]) or [None, None])[1]
        sp = _journal._species(con, name, True, device, loose=False)
        if sci:
            con.execute("UPDATE species SET scientific_name=COALESCE(scientific_name, ?) WHERE uid=?", (sci, sp))
        area = con.execute("SELECT uid FROM areas WHERE lower(name)=lower(?) AND deleted_at IS NULL",
                           (w.get("area") or "",)).fetchone()
        points = [list(p) for p in w.get("map") or []]
        # A line undone after some of its plants went in kept those: added again, it fills only the other points.
        there = con.execute("SELECT p.uid, s.geom FROM plantings p LEFT JOIN spots s ON s.uid=p.spot_uid "
                            "WHERE p.deleted_at IS NULL AND p.uid IN (%s)" % ",".join("?" * len(made)), made).fetchall()
        for _uid, blob in there:
            g = blob_to_geojson(blob)
            if points:
                points.remove(min(points, key=lambda p: (p[0] - g["coordinates"][0]) ** 2 + (p[1] - g["coordinates"][1]) ** 2)
                              if g and g["type"] == "Point" else points[0])
        for lon, lat in points:
            spot, pl = _ids.uuid4().hex, _ids.uuid4().hex
            con.execute("INSERT INTO spots (uid, layer, name, area_uid, attrs, geom, created_at, updated_at, device_uid) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (spot, "plant_spot", name, area[0] if area else None,
                                                       json.dumps({"from": "plan", "plan_item": item_uid}),
                                                       make_blob(struct.pack("<BIdd", 1, 1, lon, lat)),
                                                       now, now, device))
            con.execute("INSERT INTO plantings (uid, spot_uid, area_uid, species_uid, label, status, notes, attrs, "
                        "created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (pl, spot, area[0] if area else None, sp, name, "planned", "From Plan my farm",
                         json.dumps({"plan_item": item_uid}), now, now, device))
            made.append(pl)
    if status != "accepted" and row[1] == "accepted":
        # Undo: planned plants not yet planted go away (soft delete); planted ones stay.
        for pl in made:
            con.execute("UPDATE plantings SET deleted_at=?, updated_at=? WHERE uid=? AND status='planned'", (now, now, pl))
            con.execute("UPDATE spots SET deleted_at=?, updated_at=? WHERE uid=(SELECT spot_uid FROM plantings WHERE uid=?) "
                        "AND json_extract(attrs,'$.from')='plan' AND NOT EXISTS (SELECT 1 FROM plantings p "
                        "WHERE p.spot_uid=spots.uid AND p.deleted_at IS NULL)", (now, now, pl))   # not from under a plant
        made = [pl for pl in made if con.execute("SELECT status FROM plantings WHERE uid=?", (pl,)).fetchone()[0] != "planned"]
    con.execute("UPDATE plan_items SET status=?, planting_uids=?, updated_at=? WHERE uid=?",
                (status, json.dumps(made), now, item_uid))
    con.commit()
    return plans(con, row[0])


# ------------------------------------------------------------------ keeping plans: name, copy, delete
def _head(con: sqlite3.Connection, plan_uid: str) -> Dict[str, Any]:
    v = _meta(con, "plan:" + plan_uid)
    h = json.loads(v) if v else None
    if not h or h.get("deleted_at"):
        raise ValueError("no such plan")
    return h


def rename(con: sqlite3.Connection, plan_uid: str, name: str) -> Dict[str, Any]:
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:80]
    if not name:
        raise ValueError("give the plan a name")
    h = _head(con, plan_uid)
    old = h.get("name") or _default_name(h.get("goals") or [])
    h["name"] = name
    con.execute("UPDATE farm_meta SET value=? WHERE key=?", (json.dumps(h), "plan:" + plan_uid))
    # its list in the Planner takes the new name too
    con.execute("UPDATE task_lists SET name=?, updated_at=? WHERE name=? AND deleted_at IS NULL",
                (("🌱 " + name)[:60], _now(), ("🌱 " + old)[:60]))
    con.commit()
    return plans(con)


def copy(con: sqlite3.Connection, plan_uid: str, name: str = "") -> Dict[str, Any]:
    """A copy to try another version: the same lines, all to decide again (lines left out stay left out). The copy
    adds no plants until its lines are added; the plants the first plan added stay with it."""
    h = _head(con, plan_uid)
    new, now = _ids.uuid4().hex, _now()
    for r in con.execute("SELECT status, what, count, where_json, season, why, goal, attrs FROM plan_items "
                         "WHERE plan_uid=? AND deleted_at IS NULL ORDER BY fid", (plan_uid,)).fetchall():
        a = {k: v for k, v in json.loads(r[7] or "{}").items() if k != "task_uid"}
        con.execute("INSERT INTO plan_items (uid, plan_uid, status, what, count, where_json, season, why, goal, attrs, "
                    "created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (_ids.uuid4().hex, new, "declined" if r[0] == "declined" else "draft", r[1], r[2], r[3], r[4],
                     r[5], r[6], json.dumps(a), now, now, "desktop"))
    base = h.get("name") or _default_name(h.get("goals") or [])
    h2 = dict({k: v for k, v in h.items() if k not in ("chat", "before")}, at=now, name=(str(name or "").strip()[:80] or "%s (copy)" % base)[:80], copied_from=plan_uid)
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", ("plan:" + new, json.dumps(h2)))
    con.commit()
    return dict(plans(con), made=new)


def remove(con: sqlite3.Connection, plan_uid: str) -> Dict[str, Any]:
    """The plan goes from the list (kept in the farm file, marked deleted). Planned plants it added and tasks it put
    in the Planner stay: undo its lines first to take the plants off the farm."""
    h = _head(con, plan_uid)
    now = _now()
    h["deleted_at"] = now
    con.execute("UPDATE farm_meta SET value=? WHERE key=?", (json.dumps(h), "plan:" + plan_uid))
    con.execute("UPDATE plan_items SET deleted_at=?, updated_at=? WHERE plan_uid=? AND deleted_at IS NULL", (now, now, plan_uid))
    con.commit()
    return plans(con)


# ------------------------------------------------------------------ talking the plan over
# The farmer talks a plan over with the planner: "move the jackfruit to the east edge", "fewer coffee shade trees",
# "why vetiver?". The planner answers, and when asked to change something it returns the plan's open lines and its
# readable parts again. Lines already added (planned plants on the farm) stay as they are; lines left out stay out.
# One step back: the lines and parts before the last change are kept, and "Undo that change" brings them back.
CHAT_KEEP = 40
REFINE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["reply", "changed"] + SCHEMA["required"],
    "properties": {"reply": {"type": "string"}, "changed": {"type": "boolean"}, **SCHEMA["properties"]},
}
REFINE = """
Now the farmer is talking this plan over with you. You get the plan as it stands and what has been said so far.
- If they ask a question, answer it in "reply" (short, plain) and set "changed" to false; the other fields may then
  repeat the plan as it is.
- If they ask for a change, make it, say in "reply" what you changed in one to three sentences, set "changed" to true,
  and return the whole plan again: overview, notes, years, months, avoid, and "items" = every line still to decide,
  changed or not, plus any new ones. Never return the lines already added: they are on the farm. Don't bring back a
  line that was left out unless the farmer asks.
- Keep what the farmer didn't ask to change as it is, the points too.
"""


def _choose(con: sqlite3.Connection, use: str):
    """The model to ask, as draft() chooses it: returns ask(system, user, schema) -> (answer, by)."""
    from . import ai as _ai
    _ai.require(con)
    model, local = _journal.claude_model(con), _journal.get_local_model(con)

    def ask(system: str, user: str, schema: Dict[str, Any]):
        if use == "local" or (use == "auto" and _journal.get_model(con) == "local"):
            if not local:
                raise _journal.ReaderUnavailable("no computer model chosen in Settings")
            return _local(local, schema)(system, user), "local:" + local
        try:
            return _claude(model, schema)(system, user), model
        except _journal.ReaderUnavailable as first:
            if use == "claude" or not local:
                raise
            try:
                return _local(local, schema)(system, user), "local:" + local
            except _journal.ReaderUnavailable as second:
                raise _journal.ReaderUnavailable("%s; and %s" % (first, second)) from second
    return ask


def _line(row) -> Dict[str, Any]:
    w, a = json.loads(row[3] or "{}"), json.loads(row[7] or "{}")
    return {"what": row[1], "count": row[2], "layer": a.get("layer"), "area": w.get("area"),
            "points": [{"x": round(p["x"], 1), "y": round(p["y"], 1)} for p in w.get("points") or []],
            "spacing_m": w.get("spacing_m"), "season": row[4], "why": row[5], "goal": row[6], "guild": a.get("guild")}


def refine_question(con: sqlite3.Connection, plan_uid: str, text: str) -> Tuple[str, str, Dict[str, Any]]:
    """What the planner is told for one turn of the talk: (system, user, grid-and-head). Read only."""
    text = str(text or "").strip()[:2000]
    if not text:
        raise ValueError("say what to change or ask")
    h = _head(con, plan_uid)
    grid, ctx = context(con)
    rows = con.execute("SELECT status, what, count, where_json, season, why, goal, attrs FROM plan_items "
                       "WHERE plan_uid=? AND deleted_at IS NULL ORDER BY fid", (plan_uid,)).fetchall()
    now = {"overview": h.get("summary") or "", **{k: h.get(k) or [] for k in ("notes", "years", "months", "avoid")},
           "lines_to_decide": [_line(r) for r in rows if r[0] == "draft"],
           "lines_added_already": [_line(r) for r in rows if r[0] == "accepted"],
           "lines_left_out": [{"what": r[1], "area": json.loads(r[3] or "{}").get("area")} for r in rows if r[0] == "declined"]}
    talk = [{"who": m.get("role"), "said": m.get("text")} for m in (h.get("chat") or [])[-12:]]
    user = ("The farm (metres from one corner):\n%s\n\nGoals:\n%s\n\nThe farmer's first note:\n<note>\n%s\n</note>\n\n"
            "The plan as it stands:\n%s\n\nSaid so far:\n%s\n\nThe farmer now says:\n<said>\n%s\n</said>"
            % (json.dumps(ctx, ensure_ascii=False), "\n".join("- " + GOALS.get(g, g) for g in h.get("goals") or []),
               (h.get("note") or "")[:2000], json.dumps(now, ensure_ascii=False),
               json.dumps(talk, ensure_ascii=False), text))
    system = SYSTEM + ("\n" + PDC if designer(con).get("pdc") else "") + REFINE
    return system, user, {"size": ctx["layout"]["size_m"], "areas": ctx["layout"]["areas"], "origin": [grid.lon0, grid.lat0]}


def refine_store(con: sqlite3.Connection, plan_uid: str, text: str, out: Dict[str, Any], by: str,
                 where: Dict[str, Any]) -> Dict[str, Any]:
    """Keep one turn: what was said, the answer, and (when changed) the new open lines and parts."""
    h = _head(con, plan_uid)
    now = _now()
    reply = str(out.get("reply") or "").strip()[:3000] or ("Done." if out.get("changed") else "…")
    changed = bool(out.get("changed")) and isinstance(out.get("items"), list)
    chat = (h.get("chat") or []) + [{"role": "person", "text": str(text).strip()[:2000], "at": now}]
    if changed:
        grid = Grid(*where["origin"])
        olds = [r[0] for r in con.execute("SELECT uid FROM plan_items WHERE plan_uid=? AND status='draft' AND deleted_at IS NULL",
                                          (plan_uid,))]
        h["before"] = {"items": olds, "summary": h.get("summary"),
                       **{k: h.get(k) or [] for k in ("notes", "years", "months", "avoid")}}
        if olds:
            con.execute("UPDATE plan_items SET deleted_at=?, updated_at=? WHERE uid IN (%s)" % ",".join("?" * len(olds)),
                        [now, now] + olds)
        start = con.execute("SELECT COUNT(*) FROM plan_items WHERE plan_uid=? AND deleted_at IS NULL", (plan_uid,)).fetchone()[0]
        names = {a["name"].lower(): a for a in where["areas"]}
        # Small models send back lines already added or left out: those stay as they are, unless asked for by name.
        key = lambda w: re.sub(r"\s*\(.*?\)", "", str(w or "")).strip().lower()
        kept = {key(r[0]): r[1] for r in con.execute(
            "SELECT what, status FROM plan_items WHERE plan_uid=? AND status IN ('accepted','declined') AND deleted_at IS NULL",
            (plan_uid,))}
        said = str(text).lower()
        for i, it in enumerate(out.get("items") or []):
            if not isinstance(it, dict) or not it.get("what"):
                continue
            k = key(it["what"])
            if kept.get(k) == "accepted" or (kept.get(k) == "declined" and k not in said):
                continue
            pts = [p for p in (it.get("points") or []) if isinstance(p, dict) and _inside(where["size"], p)][:200]
            a = names.get(str(it.get("area") or "").lower())
            if not pts and a:
                pts = [{"x": a["middle"][0], "y": a["middle"][1]}]
            w = {"area": it.get("area"), "points": pts, "spacing_m": it.get("spacing_m"),
                 "map": [list(grid.ll(p["x"], p["y"])) for p in pts]}
            con.execute(
                "INSERT INTO plan_items (uid, plan_uid, status, what, count, where_json, season, why, goal, attrs, "
                "created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (_ids.uuid4().hex, plan_uid, "draft", str(it["what"])[:200], int(it.get("count") or len(pts) or 1),
                 json.dumps(w), it.get("season"), it.get("why"), it.get("goal"),
                 json.dumps({"layer": it.get("layer"), "guild": it.get("guild"), "order": start + i}), now, now, "planner"))
        parts = _parts(out)
        h.update(parts, summary=out.get("overview") or h.get("summary"))
    chat.append({"role": "planner", "text": reply, "at": now, "by": by, "changed": changed})
    h["chat"] = chat[-CHAT_KEEP:]
    con.execute("UPDATE farm_meta SET value=? WHERE key=?", (json.dumps(h), "plan:" + plan_uid))
    con.commit()
    return plans(con, plan_uid)


def refine_undo(con: sqlite3.Connection, plan_uid: str) -> Dict[str, Any]:
    """Back to the lines and parts before the last change (one step)."""
    h = _head(con, plan_uid)
    b = h.pop("before", None)
    if not b:
        raise ValueError("nothing to undo")
    now = _now()
    con.execute("UPDATE plan_items SET deleted_at=?, updated_at=? WHERE plan_uid=? AND status='draft' AND deleted_at IS NULL",
                (now, now, plan_uid))
    for u in b.get("items") or []:
        con.execute("UPDATE plan_items SET deleted_at=NULL, updated_at=? WHERE uid=? AND plan_uid=?", (now, u, plan_uid))
    h.update({k: b.get(k) or [] for k in ("notes", "years", "months", "avoid")}, summary=b.get("summary"))
    h["chat"] = (h.get("chat") or []) + [{"role": "planner", "text": "Undone: the plan is back as it was before that change.",
                                          "at": now, "by": "undo", "changed": True}]
    con.execute("UPDATE farm_meta SET value=? WHERE key=?", (json.dumps(h), "plan:" + plan_uid))
    con.commit()
    return plans(con, plan_uid)


# ------------------------------------------------------------------ into the Planner
# When each season starts on the farm, for a task's day. "With the first rains" follows the farm's own usual monsoon
# onset when its weather records show one.
SEASON_START = {"before the monsoon": (5, 1), "with the first rains": (6, 1), "after the monsoon": (10, 1),
                "winter": (12, 1), "summer": (3, 1)}


def _season_due(con: sqlite3.Connection, season: Optional[str], today: dt.date) -> Optional[str]:
    s = (season or "").strip().lower()
    if s == "now":
        return today.isoformat()
    if s not in SEASON_START:
        return None                                   # "next year" or unknown: Someday in the Planner
    m, d = SEASON_START[s]
    if s == "with the first rains":
        try:
            from . import seasons as _seasons
            on = _seasons.insight(con, today).get("usual_onset")
            if on:
                m, d = int(on[5:7]), int(on[8:10])
        except Exception:                             # no weather yet: the usual start of June
            pass
    start = dt.date(today.year, m, d)
    if start < today:
        # in the season's own month: now; otherwise the next time it comes round
        start = today if start.month == today.month else dt.date(today.year + 1, m, d)
    return start.isoformat()


def to_planner(con: sqlite3.Connection, plan_uid: str, items: Optional[List[str]] = None,
               today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Each line not left out (or just the ones named) becomes a task in the Planner, in a list named after the plan,
    due when its season starts. A line already in the Planner is not added twice."""
    from . import tasks as _tasks
    today = today or dt.date.today()
    h = _head(con, plan_uid)
    name = h.get("name") or _default_name(h.get("goals") or [])
    rows = con.execute("SELECT uid, status, what, count, where_json, season, why, attrs FROM plan_items "
                       "WHERE plan_uid=? AND deleted_at IS NULL ORDER BY fid", (plan_uid,)).fetchall()
    have = {r[0] for r in con.execute("SELECT uid FROM tasks WHERE deleted_at IS NULL")}
    lst = None
    added = 0
    for uid, status, what, count, where_json, season, why, attrs in rows:
        a = json.loads(attrs or "{}")
        if status == "declined" or (items is not None and uid not in items) or a.get("task_uid") in have:
            continue
        if lst is None:
            title = ("🌱 " + name)[:60]
            hit = next((l for l in _tasks.lists(con) if l["name"] == title), None)
            lst = hit["uid"] if hit else next(l["uid"] for l in _tasks.save_list(con, {"name": title, "colour": "#3d7a3a"})
                                              if l["name"] == title)
        w = json.loads(where_json or "{}")
        notes = [why or ""]
        if a.get("guild") and a["guild"] != "-":
            notes.append("Guild: %s" % a["guild"])
        if w.get("spacing_m"):
            notes.append("About %s m apart." % w["spacing_m"])
        notes.append("From the plan \u201c%s\u201d in Plan my farm%s." % (
            name, ": its spots are on the plan's map" if status == "accepted" else ""))
        t = _tasks.add(con, {
            "title": ("Plant %s × %s%s" % (count or 1, what, " in %s" % w["area"] if w.get("area") else ""))[:300],
            "notes": "\n\n".join(n for n in notes if n), "list_uid": lst, "due": _season_due(con, season, today),
            "priority": 2 if (season or "") == "now" else 1,
            "steps": ["Get the plants or seeds", "Mark the spots", "Plant them", "Log the planting in the journal"],
            "attrs": {"plan_item": uid, "plan": plan_uid}}, today)
        a["task_uid"] = t["uid"]
        con.execute("UPDATE plan_items SET attrs=?, updated_at=? WHERE uid=?", (json.dumps(a), _now(), uid))
        added += 1
    con.commit()
    return dict(plans(con), added=added, list=lst)
