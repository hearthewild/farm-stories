"""What Claude Desktop is shown through the Farm Stories connector (`farmstories mcp`, docs/AI.md).

The farmer adds the connector to their own Claude Desktop, so Claude talks with them about the farm through their own
Claude account: Farm Stories never uses anyone's Claude subscription. These functions are the whole of what the
connector can see and do; the engine serves them to this computer only (GET /claude/<part>, POST /claude/plan), and
the connector can also read a farm file directly, read-only.

It sees what the planner sees (planner.context): the layout in metres from one corner, what grows by layer, the usual
weather in numbers, plus the open tasks and short excerpts of recent journal notes. NEVER map coordinates, the farm's
name, land records or threatened plants: the farm's name becomes "the farm", numbers that look like a map position
become "[place]", and a threatened plant's name becomes "[protected plant]" wherever they appear.

It can do one thing: propose a plan. The plan goes in as a draft in Plan my farm (by "claude-desktop"), the same as a
plan the app's planner drafts. Nothing becomes a task or a planned plant until the farmer accepts lines in the app.
With the farm's AI switched off (Settings › AI), every part refuses.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
from typing import Any, Callable, Dict, List, Optional

from . import ai as _ai
from . import planner as _planner

BY = "claude-desktop"
PARTS = ("layout", "growing", "weather", "tasks", "journal")
EXCERPT = 280          # characters of each journal note
# two decimal numbers that look like a map position (12.9123, 75.8456 or 12.9123 N 75.8456 E)
_LATLON = re.compile(r"-?\d{1,3}\.\d{3,}(?:\s*°?\s*[NS])?\s*[,;/ ]\s*-?\d{1,3}\.\d{3,}(?:\s*°?\s*[EW]\b)?", re.I)
# a single long decimal: half a map position is still a map position
_DEG = re.compile(r"(?<![\d.])-?\d{1,3}\.\d{4,}(?![\d.])")


# ------------------------------------------------------------------ keeping the farm private
def _protected(con: sqlite3.Connection) -> List[str]:
    names = set()
    for common, sci in con.execute("SELECT common_name, scientific_name FROM species WHERE COALESCE(sensitive,0)=1"):
        for n in (common, sci):
            if n and len(n.strip()) >= 3:
                names.add(n.strip())
    return sorted(names, key=len, reverse=True)


def _name_forms(name: str) -> List[str]:
    """The farm's name as it is written, and the shorter forms people use: "Green Hill Farm (demo)" is also
    "Green Hill Farm" and "Green Hill" (the boundary on the map is often named that way). Longest first."""
    forms = {name}
    short = re.sub(r"\s*[(\[].*?[)\]]\s*", " ", name).strip()
    forms.add(short)
    forms.add(re.sub(r"\s+(farms?|estates?|plantation|gardens?|orchards?|homestead|ranch)$", "", short, flags=re.I).strip())
    return sorted((f for f in forms if len(f) >= 4), key=len, reverse=True)


def name_rx(name: str) -> "re.Pattern[str]":
    """Finds a kind's name in a text: one or several ("sandalwoods"), also a name ending in a bracket, and in Indian
    scripts with any ending joined to it (there, a vowel sign or an ending hides where the word stops)."""
    n = re.escape(name)
    if name.isascii():
        if name[-1:].lower() == "y":
            n = re.escape(name[:-1]) + "(?:y|ies)"
        n += r"(?:e?s)?(?!\w)"
    return re.compile(r"(?<!\w)" + n, re.I)


def hide_kinds(con: sqlite3.Connection) -> Callable[[Any], Any]:
    """A function that takes only the protected kinds' names out of any text in a value (the inspector's diary)."""
    rxs = [name_rx(n) for n in _protected(con)]

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            for rx in rxs:
                v = rx.sub("[protected plant]", v)
            return v
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        return v

    return walk if rxs else (lambda v: v)


def scrubber(con: sqlite3.Connection) -> Callable[[Any], Any]:
    """A function that takes the farm's name, map positions and threatened plants out of any text in a value."""
    farm = _name_forms((_planner._meta(con, "farm_name") or "").strip())
    hidden = [name_rx(n) for n in _protected(con)]

    def text(s: str) -> str:
        for n in farm:
            s = re.sub(re.escape(n), "the farm", s, flags=re.I)
        for rx in hidden:
            s = rx.sub("[protected plant]", s)
        s = _LATLON.sub("[place]", s)
        return _DEG.sub("[place]", s)

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return text(v)
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        return v

    return walk


# ------------------------------------------------------------------ the parts Claude can read
def layout(con: sqlite3.Connection) -> Dict[str, Any]:
    """The farm as the planner sees it: size, areas with outlines in metres, plants and their places in metres, what
    grows, the weather in numbers and each area's soil and the crops that fit it."""
    _, ctx = _planner.context(con)
    return dict(ctx, units="metres from the farm's south-west corner; x east, y north",
                designer={"pdc": bool(_planner.designer(con).get("pdc"))})


def growing(con: sqlite3.Connection) -> Dict[str, Any]:
    """What grows, layer by layer (canopy, sub-canopy, shrub...): each kind with how many are growing and planned."""
    _, lay = _planner.layout(con)
    by: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for p in lay["plants"]:
        layer = p.get("layer") or "not set"
        k = by.setdefault(layer, {}).setdefault(p["kind"] or "unnamed", {"growing": 0, "planned": 0, "sci": p.get("sci")})
        k["planned" if p.get("planned") else "growing"] += 1
    order = {l: i for i, l in enumerate(_planner.LAYERS)}
    return {"layers": [{"layer": layer, "kinds": [dict(kind=n, **v) for n, v in sorted(
                kinds.items(), key=lambda kv: -(kv[1]["growing"] + kv[1]["planned"]))]}
            for layer, kinds in sorted(by.items(), key=lambda kv: order.get(kv[0], 99))],
            "total": {"growing": sum(1 for p in lay["plants"] if not p.get("planned")),
                      "planned": sum(1 for p in lay["plants"] if p.get("planned"))}}


def weather(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """The usual weather in numbers (rain and warmth by month, never the weather's place), and when the rains usually
    begin and the growing season runs, from the farm's own records."""
    _, ctx = _planner.context(con)
    out: Dict[str, Any] = {"climate": ctx["climate"]}
    try:
        from . import seasons as _seasons
        s = _seasons.insight(con, today or dt.date.today())
        out["seasons"] = {k: s.get(k) for k in ("usual_onset_label", "usual_planting_label", "best_from_label",
                                                 "season_end_label", "years", "findings") if s.get(k)}
    except Exception:                                 # no weather records yet: the monthly numbers are enough
        pass
    return out


def tasks(con: sqlite3.Connection, today: Optional[dt.date] = None, limit: int = 60) -> Dict[str, Any]:
    """Open tasks in the Planner, soonest first: title, due day, priority, list, steps done. No notes beyond a line.
    Read only (tasks.listing may make the Planner's first lists): the connector can read a farm file read-only."""
    today_s = (today or dt.date.today()).isoformat()
    week = ((today or dt.date.today()) + dt.timedelta(days=6)).isoformat()
    names = {u: n for u, n in con.execute("SELECT uid, name FROM task_lists WHERE deleted_at IS NULL")}
    rows = con.execute("SELECT title, notes, list_uid, due, priority, repeat, attrs FROM tasks "
                       "WHERE deleted_at IS NULL AND status='open' "
                       "ORDER BY due IS NULL, due, due_time IS NULL, due_time, priority DESC, created_at").fetchall()
    out = []
    for title, notes, list_uid, due, priority, repeat, attrs in rows[:max(1, min(int(limit), 200))]:
        steps = json.loads(attrs or "{}").get("steps") or []
        out.append({"title": title, "due": due, "priority": priority, "repeat": repeat or None,
                    "list": names.get(list_uid), "note": (notes or "").split("\n")[0][:160] or None,
                    **({"steps_done": "%d of %d" % (sum(1 for s in steps if isinstance(s, dict) and s.get("done")),
                                                    len(steps))} if steps else {})})
    dues = [r[3] for r in rows]
    return {"today": today_s, "tasks": out, "counts": {
        "open": len(rows), "overdue": sum(1 for d in dues if d and d < today_s),
        "today": sum(1 for d in dues if d == today_s), "week": sum(1 for d in dues if d and today_s <= d <= week),
        "someday": sum(1 for d in dues if not d)}}


def journal(con: sqlite3.Connection, days: int = 60, limit: int = 25, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Recent notes the farmer wrote, newest first, each a short excerpt (the first 280 characters)."""
    days = max(1, min(int(days), 365))
    since = ((today or dt.date.today()) - dt.timedelta(days=days)).isoformat()
    rows = con.execute("SELECT at, text FROM journal WHERE deleted_at IS NULL AND kind IS NULL AND at >= ? "
                       "AND trim(COALESCE(text,'')) <> '' ORDER BY at DESC, fid DESC LIMIT ?",
                       (since, max(1, min(int(limit), 100)))).fetchall()
    notes = []
    for at, text in rows:
        t = re.sub(r"\s+", " ", text).strip()
        notes.append({"day": (at or "")[:10], "excerpt": t[:EXCERPT] + ("…" if len(t) > EXCERPT else "")})
    return {"since": since, "notes": notes}


READERS: Dict[str, Callable[..., Dict[str, Any]]] = {
    "layout": layout, "growing": growing, "weather": weather, "tasks": tasks, "journal": journal}


def read(con: sqlite3.Connection, part: str, **kw: Any) -> Dict[str, Any]:
    """One part, with the farm kept private. Refused when the farm's AI is switched off."""
    if part not in READERS:
        raise ValueError("no such part: %s" % part)
    _ai.require(con)
    return scrubber(con)(READERS[part](con, **kw))


# ------------------------------------------------------------------ the one thing Claude can do: propose a plan
def _clean_plan(plan: Any) -> Dict[str, Any]:
    if not isinstance(plan, dict):
        raise ValueError("a plan is an object with overview, notes, years, months, avoid and items")
    items = plan.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("a plan needs at least one line in items")
    if len(items) > 40:
        raise ValueError("at most 40 lines in a plan")
    bad = [i for i, it in enumerate(items) if not isinstance(it, dict) or not str(it.get("what") or "").strip()]
    if bad:
        raise ValueError("every line needs 'what' (line %d has none)" % (bad[0] + 1))
    for it in items:
        if it.get("layer") not in _planner.LAYERS:
            it["layer"] = None
        if it.get("season") not in _planner.SEASONS:
            it["season"] = "next year"
        try:
            it["count"] = max(1, min(int(it.get("count") or len(it.get("points") or []) or 1), 500))
        except (TypeError, ValueError):
            it["count"] = 1
        pts = []
        for p in it.get("points") or []:
            try:
                pts.append({"x": float(p["x"]), "y": float(p["y"])})
            except (TypeError, ValueError, KeyError):
                continue
        it["points"] = pts
    return plan


def propose(con: sqlite3.Connection, plan: Dict[str, Any], goals: Optional[List[str]] = None,
            note: str = "", name: str = "") -> Dict[str, Any]:
    """Store a plan as a draft in Plan my farm, by Claude Desktop. Every line is a draft: nothing becomes a task or a
    planned plant until the farmer accepts it in the app."""
    _ai.require(con)
    plan = _clean_plan(plan)
    goals = [g for g in (goals or []) if g in _planner.GOALS]
    grid, ctx = _planner.context(con)
    done = _planner._store(con, grid, ctx, goals, str(note or "")[:2000], plan, BY)
    p = done["plans"][0]
    if str(name or "").strip() or not goals:
        _planner.rename(con, p["uid"], str(name or "").strip() or "Plan from Claude Desktop")
        p = _planner.plans(con, p["uid"])["plans"][0]
    return scrubber(con)({
        "saved": True, "plan": p["name"], "lines": [
            {"what": it["what"], "count": it["count"], "area": it["area"], "season": it["season"],
             "status": it["status"]} for it in p["items"]],
        "next": "The plan is in Farm Stories › Plan my farm as a draft. Nothing is planted or added to the Planner "
                "until you accept its lines there."})


# ------------------------------------------------------------------ where the farm runs on this computer
def engine_file(home: Optional[str] = None) -> str:
    """Where `farmstories serve` notes, while it runs, how this computer's connector reaches it (address and pairing
    code): the farmer's own private settings folder, beside the Claude API key, readable only by them."""
    return os.path.join(os.path.dirname(_ai.key_file(home)), "this-computer.json")


def note_engine(port: int, code: str, home: Optional[str] = None) -> str:
    path = engine_file(home)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(json.dumps({"url": "http://127.0.0.1:%d" % port, "code": code, "pid": os.getpid()}).encode())
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def forget_engine(home: Optional[str] = None) -> None:
    """When the farm stops: the note goes, if it is still this engine's."""
    path = engine_file(home)
    try:
        with open(path, encoding="utf-8") as f:
            if json.load(f).get("pid") != os.getpid():
                return
        os.remove(path)
    except (OSError, ValueError):
        pass


def engine(home: Optional[str] = None) -> Optional[Dict[str, Any]]:
    try:
        with open(engine_file(home), encoding="utf-8") as f:
            d = json.load(f)
        return d if d.get("url") and d.get("code") else None
    except (OSError, ValueError):
        return None


def desktop_config() -> Dict[str, Any]:
    """The lines for claude_desktop_config.json that start this engine's connector (Settings › AI shows them)."""
    import sys
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # the folder farmstories is in
    entry: Dict[str, Any] = {"command": sys.executable, "args": ["-X", "utf8", "-m", "farmstories", "mcp"]}
    entry["env"] = {"PYTHONPATH": here}
    return {"mcpServers": {"farm-stories": entry}}
