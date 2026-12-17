"""Plans for a certification step: researched options, turned into to-dos the farmer picks, which become the farm's
own records as they are done.

1. Options: a step with a built-in plan (protection from neighbours' sprays) offers researched options with plants,
   sizes, timing and steps. Any step can also ask the farmer's chosen AI (the computer by default) for more ideas.
2. To-dos: the farmer ticks the options wanted; each step becomes a task in the Planner's "Certification" list, dated
   from when the rains usually start (planting at the first good rain, digging before it).
3. Records: ticking a task off writes a dated "work" event to the farm diary (it counts for the diary step too, and
   is proof for the certifier). When every task of the plan is done the certification step is marked done, with the
   work listed as evidence. Undoing a task takes its record away again.

Kept in farm_meta "certplan:<cert uid>:<step key>"."""
import datetime as dt
import json
import sqlite3
from typing import Any, Dict, List, Optional

from . import ids as _ids

PLANT_CHECKED = "2026-12-09"

# Researched for hill farms of the southern Indian plateau (about 800-1300 m, 700-1500 mm of rain, red soils). Each
# option: key, title, why, steps (title, days from the start of the rains: negative = before), plants.
BUFFER: List[Dict[str, Any]] = [
    {"key": "hedge", "title": "A living border of three rows",
     "why": "A dense hedge taller than a sprayer catches much of the drift before it reaches the crops, breaks the wind "
            "that carries it, and gives birds, bees and green manure. Plant it on the sides facing sprayed fields, "
            "3 to 5 m wide.",
     "plants": [
         {"name": "Gliricidia", "sci": "Gliricidia sepium", "row": "Middle row, 0.5–1 m apart",
          "why": "Grows from cuttings to 3 m in two years; fixes nitrogen; cut it twice a year for leaf mulch. The usual live fence and pepper support.", "native": False},
         {"name": "Honge (Indian beech)", "sci": "Pongamia pinnata", "row": "Outer row, 3 m apart",
          "why": "Native, dense, evergreen most of the year, fixes nitrogen, takes drought; slower to get tall.", "native": True},
         {"name": "Bamboo", "sci": "Dendrocalamus strictus", "row": "Outer row, in gaps, 4–5 m apart",
          "why": "Native clumping bamboo: the densest tall screen in 3–4 years. Keep it 3 m from crops; its roots compete.", "native": True},
         {"name": "Silver oak", "sci": "Grevillea robusta", "row": "Outer row, 3 m apart",
          "why": "Tall and fast, used in every coffee estate; open at the bottom, so pair it with the lower rows.", "native": False},
         {"name": "Nirgundi", "sci": "Vitex negundo", "row": "Inner row, 1 m apart",
          "why": "Native shrub from cuttings; leaves repel insects and make a pest spray; fills the bottom of the hedge.", "native": True},
         {"name": "Adusoge", "sci": "Justicia adhatoda", "row": "Inner row, 1 m apart",
          "why": "Native shrub that goats and cattle leave alone; dense and evergreen.", "native": True},
         {"name": "Napier grass", "sci": "Cenchrus purpureus", "row": "Inside the hedge, first year",
          "why": "A 2–3 m screen within months while the trees grow, and fodder or mulch when cut.", "native": False},
     ],
     "steps": [("Mark on the farm map the borders that face sprayed fields", -150),
               ("Ask the nursery or forest department for Honge, bamboo and silver oak saplings", -60),
               ("Dig pits along the border: 45 cm for trees, 30 cm for shrubs; fill with compost", -30),
               ("Cut Gliricidia and Nirgundi cuttings (1–1.5 m long, thumb-thick)", -7),
               ("Plant the border rows at the first good rain", 0),
               ("Mulch the new hedge and water weekly if the rains break", 14),
               ("Cut the Gliricidia back to 2–3 m and spread the leaves as mulch", 120)]},
    {"key": "trench", "title": "A catch trench along the upper border",
     "why": "Run-off from fields above can carry sprays and fertiliser onto the farm. A trench across the slope on the "
            "upper border catches it, lets it soak in, and the bund on the farm side holds a row of vetiver that "
            "filters what overflows. See the Water page for where water flows onto the farm.",
     "plants": [
         {"name": "Vetiver", "sci": "Chrysopogon zizanioides", "row": "On the bund, slips 15 cm apart",
          "why": "Native grass with roots 2–3 m deep: holds the bund, slows and filters run-off; its leaves make mulch.", "native": True},
         {"name": "Lemongrass", "sci": "Cymbopogon citratus", "row": "On the bund, 45 cm apart",
          "why": "Easy from slips, holds soil, and sells or makes tea.", "native": False},
     ],
     "steps": [("Walk the upper border in a heavy rain and mark where water comes in", -330),
               ("Peg the trench line on contour with an A-frame or water level", -45),
               ("Dig the catch trench 0.5 m wide and 0.5 m deep; heap the soil on the farm side as a bund", -30),
               ("Plant vetiver slips on the bund", 0),
               ("After the first big rain, check the trench and clear silt", 30)]},
    {"key": "neighbours", "title": "Talk with the neighbours",
     "why": "The cheapest protection: neighbours who know an organic farm is next door often warn before spraying, "
            "avoid windy days, or spray the far side first. Some may try organic sprays.",
     "plants": [],
     "steps": [("Talk to each neighbour about their spray days and the wind", -170),
               ("Put up a board: 'Organic farm. Please tell us before spraying nearby'", -160),
               ("Write in the journal whenever a neighbour sprays near the border", -160)]},
    {"key": "records", "title": "Records the certifier will ask for",
     "why": "The certifier looks for a buffer they can see on a map and in photos, and that nothing from the buffer "
            "strip is sold as organic if they ask for that.",
     "plants": [],
     "steps": [("Ask the certifier what buffer width they accept on each side", -170),
               ("Draw the buffer strip and the hedge on the farm map", -150),
               ("Photograph the border hedge each season for the certifier", 120)]},
]
BUILT_IN = {"buffer": BUFFER}


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _key(cert: str, key: str) -> str:
    return "certplan:%s:%s" % (cert, key)


def _get(con: sqlite3.Connection, cert: str, key: str) -> Dict[str, Any]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (_key(cert, key),)).fetchone()
    return json.loads(r[0]) if r else {"ideas": [], "chosen": [], "tasks": []}


def _put(con: sqlite3.Connection, cert: str, key: str, p: Dict[str, Any]) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (_key(cert, key), json.dumps(p, ensure_ascii=False)))


def _item(con: sqlite3.Connection, cert: str, key: str) -> Dict[str, Any]:
    from . import certs as _certs
    c = next((x for x in _certs._certs(con) if x["uid"] == cert), None)
    if not c:
        raise KeyError(cert)
    std = _certs.STANDARDS.get(c["std"] or "", {})
    it = next((i for i in std.get("items", []) if i[0] == key), None)
    if not it:
        raise KeyError(key)
    return {"cert": c, "key": key, "what": it[1], "proof": it[2]}


def rains_start(con: sqlite3.Connection, today: Optional[dt.date] = None) -> dt.date:
    """The next start of the rains: the first month whose usual rain is over half its evaporation after a dry one
    (from the water page's sums), else 1 June."""
    today = today or dt.date.today()
    month = None
    try:
        from . import water as _water
        st = _water.settings(con)
        month = _water.watering(con, _water.works(con), st, today).get("rains_month")
    except Exception:  # noqa: BLE001 - no weather yet
        month = None
    month = month or 6
    d = dt.date(today.year, month, 1)
    if d - dt.timedelta(days=30) < today:
        d = dt.date(today.year + 1, month, 1)
    return d


def plan(con: sqlite3.Connection, cert: str, key: str, today: Optional[dt.date] = None) -> Dict[str, Any]:
    from . import tasks as _tasks
    it = _item(con, cert, key)
    p = _get(con, cert, key)
    start = rains_start(con, today)
    opts = [dict(o, source="researched") for o in BUILT_IN.get(key, [])] + [dict(o, source="ai") for o in p.get("ideas", [])]
    for o in opts:
        o["steps"] = [{"title": t, "due": max((today or dt.date.today()) + dt.timedelta(days=7), start + dt.timedelta(days=d)).isoformat()}
                      for t, d in o["steps"]]
    tasks = []
    for uid in p.get("tasks", []):
        try:
            t = _tasks.one(con, uid)
        except KeyError:
            continue
        if t.get("deleted_at"):
            continue
        tasks.append({"uid": uid, "title": t["title"], "due": t["due"], "status": t["status"], "done_at": t.get("done_at"),
                      "option": t["attrs"].get("certplan", {}).get("option")})
    return {"cert": cert, "key": key, "what": it["what"], "proof": it["proof"], "rains_start": start.isoformat(),
            "options": opts, "chosen": p.get("chosen", []), "tasks": tasks,
            "done": sum(1 for t in tasks if t["status"] == "done"), "checked": PLANT_CHECKED if key in BUILT_IN else None}


def adopt(con: sqlite3.Connection, cert: str, key: str, options: List[str], today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Turn the chosen options into to-dos in the Planner."""
    from . import certs as _certs, tasks as _tasks
    it = _item(con, cert, key)
    full = plan(con, cert, key, today)
    p = _get(con, cert, key)
    lists = {l["name"]: l["uid"] for l in _tasks.lists(con)}
    list_uid = lists.get("Certification") or next(l["uid"] for l in _tasks.save_list(con, {"name": "Certification"})
                                                    if l["name"] == "Certification")
    added = []
    for o in full["options"]:
        if o["key"] not in options or o["key"] in p["chosen"]:
            continue
        for s in o["steps"]:
            t = _tasks.add(con, {"title": s["title"], "due": s["due"], "list_uid": list_uid, "source": "system",
                                 "reason": "%s: %s (%s)" % (it["cert"]["name"], o["title"], it["what"]),
                                 "notes": o["why"]})
            attrs = dict(t["attrs"], certplan={"cert": cert, "key": key, "option": o["key"], "option_title": o["title"]})
            con.execute("UPDATE tasks SET attrs=? WHERE uid=?", (json.dumps(attrs, ensure_ascii=False), t["uid"]))
            p["tasks"].append(t["uid"])
            added.append(t["uid"])
        p["chosen"].append(o["key"])
    _put(con, cert, key, p)
    con.commit()
    mark = con.execute("SELECT status FROM cert_items WHERE cert_uid=? AND item_key=? AND deleted_at IS NULL", (cert, key)).fetchone()
    if added and (not mark or mark[0] in ("todo", "auto")):
        _certs.mark(con, {"cert": cert, "key": key, "status": "going",
                          **_note(con, cert, key, "Plan under way: %s." % ", ".join(
                              o["title"] for o in full["options"] if o["key"] in p["chosen"]))})
    return dict(plan(con, cert, key, today), added=len(added))


def _note(con: sqlite3.Connection, cert: str, key: str, text: str) -> Dict[str, str]:
    """The plan's own line for the step's notes, unless the farmer wrote there."""
    r = con.execute("SELECT notes FROM cert_items WHERE cert_uid=? AND item_key=? AND deleted_at IS NULL", (cert, key)).fetchone()
    old = (r[0] if r else None) or ""
    return {"notes": text} if not old.strip() or old.startswith(("Plan under way", "Plan done:")) else {}


def on_done(con: sqlite3.Connection, task: Dict[str, Any], undo: bool) -> None:
    """Called when a task is ticked off or undone: write or remove its farm record, and settle the step."""
    from . import certs as _certs, counts as _c
    cp = task["attrs"].get("certplan")
    rec = task["attrs"].get("record_uid")
    now = _now()
    if undo:
        if rec:
            con.execute("UPDATE events SET deleted_at=?, updated_at=? WHERE uid=?", (now, now, rec))
            con.execute("UPDATE tasks SET attrs=? WHERE uid=?", (json.dumps({k: v for k, v in task["attrs"].items() if k != "record_uid"}), task["uid"]))
    else:
        uid = str(_ids.uuid4())
        # midday on the farm's own day: ticked before 05:30 in India, the UTC date is still yesterday
        at = "%sT12:00:00%s" % (_c.local_day(task.get("done_at") or now, _c.tz_minutes(con)), _c.offset_text(con))
        what = (cp or {}).get("option_title")
        con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, subject_uid, notes, origin, attrs) "
                    "VALUES (?,?,?,?,?,?,?,?,?, 'manual', ?)",
                    (uid, now, now, "planner", at, "work", "farm", None, task["title"] + (" (%s)" % what if what else ""),
                     json.dumps({"from_task": task["uid"], "work": task["title"], "certplan": cp} if cp else
                                {"from_task": task["uid"], "work": task["title"]}, ensure_ascii=False)))
        con.execute("UPDATE tasks SET attrs=? WHERE uid=?", (json.dumps(dict(task["attrs"], record_uid=uid), ensure_ascii=False), task["uid"]))
    con.commit()
    if not cp:
        return
    p = plan(con, cp["cert"], cp["key"])
    if not p["tasks"]:
        return
    mark = con.execute("SELECT status FROM cert_items WHERE cert_uid=? AND item_key=? AND deleted_at IS NULL", (cp["cert"], cp["key"])).fetchone()
    if p["done"] == len(p["tasks"]):
        _certs.mark(con, {"cert": cp["cert"], "key": cp["key"], "status": "done",
                          "evidence": "Done: " + "; ".join("%s (%s)" % (t["title"], _c.local_day(t["done_at"], _c.tz_minutes(con)) or "")
                                                           for t in p["tasks"])[:480],
                          **_note(con, cp["cert"], cp["key"], "Plan done: %s." % ", ".join(
                              o["title"] for o in p["options"] if o["key"] in p["chosen"]))})
    elif mark and mark[0] == "done":
        _certs.mark(con, {"cert": cp["cert"], "key": cp["key"], "status": "going", "evidence": None,
                          **_note(con, cp["cert"], cp["key"], "Plan under way.")})


# ------------------------------------------------------------------ more ideas from the farmer's chosen AI
IDEAS_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["options"],
    "properties": {"options": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["title", "why", "steps", "plants"],
        "properties": {
            "title": {"type": "string"}, "why": {"type": "string"},
            "steps": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["title", "days_from_rains"],
                                                 "properties": {"title": {"type": "string"}, "days_from_rains": {"type": "integer"}}}},
            "plants": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["name", "sci", "row", "why", "native"],
                                                  "properties": {"name": {"type": "string"}, "sci": {"type": "string"}, "row": {"type": "string"},
                                                                 "why": {"type": "string"}, "native": {"type": "boolean"}}}}}}}},
}
IDEAS_SYSTEM = ("You help a small organic farmer in the hills of southern India (about 1150 m, 700-1000 mm of rain, "
                "red laterite soil, a dry season from December to May) meet one step of an organic certification. "
                "Give 2 or 3 practical, low-cost options the farmer can do themselves, each with short steps timed in "
                "days from the start of the rains (negative = before) and, where plants help, plants that grow there, "
                "preferring native ones. Plain words. Do not repeat these options: ")


def ideas(con: sqlite3.Connection, cert: str, key: str, use: str = "auto", ask: Any = None) -> Dict[str, Any]:
    """Ask the farmer's chosen AI (the computer by default) for more options; nothing about the farm's name or place."""
    from . import journal as _journal, planner as _planner
    it = _item(con, cert, key)
    have = [o["title"] for o in BUILT_IN.get(key, [])] + [o["title"] for o in _get(con, cert, key).get("ideas", [])]
    system = IDEAS_SYSTEM + ("; ".join(have) or "none")
    from . import certs as _certs
    title = _certs.STANDARDS.get(it["cert"].get("std") or "", {}).get("title", "organic")
    user = "Certification: %s.\nThe step: %s.\nWhat the certifier looks for: %s." % (title, it["what"], it["proof"])
    if ask is None:
        from . import ai as _ai
        _ai.require(con)
        model = _journal.get_model(con)
        if use == "local" or (use == "auto" and model == "local"):
            local = _journal.get_local_model(con)
            if not local:
                raise _journal.ReaderUnavailable("no computer model: install Ollama and a model, or choose Claude in the journal's settings")
            out = _planner._local(local, IDEAS_SCHEMA)(system, user)
        else:
            out = _planner._claude(_journal.claude_model(con), IDEAS_SCHEMA, "low")(system, user)
    else:
        out = ask(system, user)
    p = _get(con, cert, key)
    for o in (out.get("options") or [])[:3]:
        p["ideas"].append({"key": "ai-" + _ids.uuid4().hex[:8], "title": str(o.get("title", ""))[:120], "why": str(o.get("why", ""))[:800],
                           "plants": [{k: (pl.get(k) if k == "native" else str(pl.get(k, ""))[:300]) for k in ("name", "sci", "row", "why", "native")}
                                      for pl in (o.get("plants") or [])[:8]],
                           "steps": [[str(s.get("title", ""))[:200], max(-365, min(365, int(s.get("days_from_rains") or 0)))]
                                     for s in (o.get("steps") or [])[:10] if s.get("title")]})
    _put(con, cert, key, p)
    con.commit()
    return plan(con, cert, key)


def forget_idea(con: sqlite3.Connection, cert: str, key: str, option: str) -> Dict[str, Any]:
    p = _get(con, cert, key)
    p["ideas"] = [o for o in p["ideas"] if o["key"] != option]
    _put(con, cert, key, p)
    con.commit()
    return plan(con, cert, key)
