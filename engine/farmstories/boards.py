"""Dashboards and reports you arrange yourself, and the short write-up about the farm.

Kept in farm_meta, so they travel with the farm file and the desktop and the phones show the same:

- 'farm_about': {"title", "text", "show"}: a few lines about the farm (what it grows, how it is farmed, its story),
  shown at the top of the dashboard unless hidden.
- 'boards': {"home": [card…] | null, "phone": [card…] | null, "devices": {device_uid: {"home"?, "phone"?}},
  "reports": [report…]}. A layout left out (null) is the built-in one, today's order, so nothing changes until
  someone arranges it. A device may keep its own layout ("this computer's own"): no logins, the device is who asks.

A card: {"uid", "kind", "title"?, "size": 1|2|3, "series"?: [{"key", "how"?, "filters"?}], "period"?, "from"?,
"to"?, "step"?, "chart"?: "line"|"bar"|"area", "name"? (a built-in), "text"? (a note card)}. Kinds:
number, chart, table, gauge (a series' latest value on a 0 to max scale), note (your own words), builtin.

A report: {"uid", "title", "period"?, "from"?, "to"?, "blocks": [block…]}. Blocks are cards, plus "heading" (text)
and builtin report sections.

Both are undoable like any farm change (they are farm_meta rows the undo log watches).
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any, Dict, List, Optional

KINDS = ("number", "chart", "table", "gauge", "note", "builtin", "heading")
CHARTS = ("line", "bar", "area")
# Built-in cards, in today's order on each screen.
HOME = ("about", "nature_band", "nature_saved", "vitals", "week_work", "rings", "wildlife_years", "station", "journal",
        "who_shares")
PHONE = ("score", "about", "talk", "switches", "score_parts", "weather", "tasks", "harvests", "work", "money", "water")
REPORT_PARTS = ("story", "plants", "survival", "nature", "harvest", "invoice", "wages", "sustain", "diary",
                "story.what_we_did", "story.plant_health", "story.weather", "story.hunches", "story.who_shared")
SIZES = {"journal": 1, "who_shares": 2}   # side by side, as the home page has always had them
BUILTINS = set(HOME) | set(PHONE) | set(REPORT_PARTS)
MAX_CARDS = 60
MAX_REPORTS = 50
ABOUT_MAX = 3000
_DEV = re.compile(r"^[0-9A-Za-z_.:-]{4,64}$")


def _meta(con: sqlite3.Connection, k: str, default: Any) -> Any:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    try:
        return json.loads(r[0]) if r and r[0] else default
    except ValueError:
        return default


def _put(con: sqlite3.Connection, k: str, v: Any) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def default(screen: str) -> List[Dict[str, Any]]:
    names = HOME if screen == "home" else PHONE
    return [{"uid": "builtin-" + n, "kind": "builtin", "name": n, "size": SIZES.get(n, 3)} for n in names]


# ------------------------------------------------------------------ the write-up
def about(con: sqlite3.Connection) -> Dict[str, Any]:
    a = _meta(con, "farm_about", {}) or {}
    return {"title": a.get("title") or "", "text": a.get("text") or "", "show": a.get("show", True) is not False}


def save_about(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    old = about(con)
    text = str(body.get("text", old["text"]) or "").strip()
    title = str(body.get("title", old["title"]) or "").strip()
    if len(text) > ABOUT_MAX:
        raise ValueError("keep it under %d letters" % ABOUT_MAX)
    if len(title) > 120:
        raise ValueError("keep the heading short")
    show = body.get("show", old["show"])
    _put(con, "farm_about", {"title": title, "text": text, "show": bool(show)})
    con.commit()
    return about(con)


# ------------------------------------------------------------------ checking a card
def _series_keys(con: sqlite3.Connection) -> set:
    from . import series as _series
    return {s.key for s in _series.catalog(con)}


def clean_card(c: Any, keys: Optional[set], report: bool = False) -> Dict[str, Any]:
    from . import series as _series
    if not isinstance(c, dict):
        raise ValueError("a card is a set of settings")
    kind = str(c.get("kind") or "")
    if kind not in KINDS or (kind == "heading" and not report):
        raise ValueError("a card is one of: %s" % ", ".join(k for k in KINDS if report or k != "heading"))
    out: Dict[str, Any] = {"uid": str(c.get("uid") or uuid.uuid4().hex)[:40], "kind": kind}
    try:
        out["size"] = max(1, min(3, int(c.get("size") or 1)))
    except (TypeError, ValueError):
        raise ValueError("a card's size is 1, 2 or 3 columns")
    title = str(c.get("title") or "").strip()
    if len(title) > 120:
        raise ValueError("keep a card's title short")
    if title:
        out["title"] = title
    if kind == "builtin":
        name = str(c.get("name") or "")
        if name not in BUILTINS:
            raise ValueError("there is no built-in card %s" % name[:40])
        out["name"] = name
        return out
    if kind in ("note", "heading"):
        text = str(c.get("text") or "").strip()
        if len(text) > ABOUT_MAX:
            raise ValueError("keep a note under %d letters" % ABOUT_MAX)
        out["text"] = text
        return out
    ss = c.get("series")
    if not isinstance(ss, list) or not ss:
        raise ValueError("a %s card shows at least one series" % kind)
    if len(ss) > (1 if kind in ("number", "gauge") else 6):
        raise ValueError("a %s card shows %s" % (kind, "one series" if kind in ("number", "gauge") else "at most 6 series"))
    out["series"] = []
    for s in ss:
        if not isinstance(s, dict) or not s.get("key"):
            raise ValueError("each series names its key")
        k = str(s["key"])
        if keys is not None and k not in keys:
            raise ValueError("there is no series %s" % k[:60])
        x: Dict[str, Any] = {"key": k}
        if s.get("how"):
            if s["how"] not in _series.HOWS:
                raise ValueError("combine by one of: %s" % ", ".join(_series.HOWS))
            x["how"] = s["how"]
        f = s.get("filters")
        if isinstance(f, dict) and f:
            x["filters"] = {str(a)[:30]: str(b)[:80] for a, b in f.items() if b not in (None, "")}
        out["series"].append(x)
    if c.get("from") or c.get("to"):
        for k in ("from", "to"):
            v = str(c.get(k) or "")
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                raise ValueError("from and to are dates (YYYY-MM-DD)")
            out[k] = v
    elif c.get("period"):
        if c["period"] not in _series.PERIODS:
            raise ValueError("a period is one of: %s" % ", ".join(_series.PERIODS))
        out["period"] = c["period"]
    if c.get("step"):
        if c["step"] not in _series.STEPS:
            raise ValueError("a step is one of: %s" % ", ".join(_series.STEPS))
        out["step"] = c["step"]
    if kind == "chart":
        out["chart"] = c.get("chart") if c.get("chart") in CHARTS else "line"
    if kind == "gauge":
        try:
            out["max"] = float(c.get("max") or 100)
        except (TypeError, ValueError):
            raise ValueError("a gauge's top is a number")
    return out


def _clean_list(con: sqlite3.Connection, cards: Any, report: bool = False) -> List[Dict[str, Any]]:
    if not isinstance(cards, list):
        raise ValueError("send the cards as a list")
    if len(cards) > MAX_CARDS:
        raise ValueError("at most %d cards" % MAX_CARDS)
    keys = _series_keys(con)
    out = [clean_card(c, keys, report) for c in cards]
    seen = set()
    for c in out:      # uids must be unique within a layout
        while c["uid"] in seen:
            c["uid"] = uuid.uuid4().hex
        seen.add(c["uid"])
    return out


# ------------------------------------------------------------------ layouts
def _boards(con: sqlite3.Connection) -> Dict[str, Any]:
    b = _meta(con, "boards", {}) or {}
    return b if isinstance(b, dict) else {}


def get(con: sqlite3.Connection, device: str = "") -> Dict[str, Any]:
    b = _boards(con)
    mine = (b.get("devices") or {}).get(device) or {} if device else {}
    out: Dict[str, Any] = {"about": about(con), "reports": b.get("reports") or []}
    for screen in ("home", "phone"):
        farm = b.get(screen)
        own = mine.get(screen)
        out[screen] = {"cards": own if own is not None else farm if farm is not None else default(screen),
                       "own": own is not None, "farm_set": farm is not None}
    return out


def save_layout(con: sqlite3.Connection, body: Dict[str, Any], device: str = "") -> Dict[str, Any]:
    screen = str(body.get("screen") or "home")
    if screen not in ("home", "phone"):
        raise ValueError("a layout is for home or phone")
    b = _boards(con)
    cards = None if body.get("cards") is None else _clean_list(con, body.get("cards"))
    if body.get("own"):
        if not device or not _DEV.match(device):
            raise ValueError("this device didn't say who it is")
        devs = b.setdefault("devices", {})
        mine = devs.setdefault(device, {})
        if cards is None:
            mine.pop(screen, None)
            if not mine:
                devs.pop(device, None)
        else:
            mine[screen] = cards
    else:
        b[screen] = cards
    _put(con, "boards", b)
    con.commit()
    return get(con, device)


def save_report(con: sqlite3.Connection, body: Dict[str, Any], device: str = "") -> Dict[str, Any]:
    b = _boards(con)
    reports: List[Dict[str, Any]] = b.get("reports") or []
    uid = str(body.get("uid") or "")
    if body.get("delete"):
        if not any(r["uid"] == uid for r in reports):
            raise ValueError("there is no such report")
        reports = [r for r in reports if r["uid"] != uid]
    else:
        title = str(body.get("title") or "").strip()
        if not title or len(title) > 120:
            raise ValueError("give the report a short title")
        r: Dict[str, Any] = {"uid": uid or uuid.uuid4().hex, "title": title,
                             "blocks": _clean_list(con, body.get("blocks") or [], report=True)}
        from . import series as _series
        if body.get("from") or body.get("to"):
            for k in ("from", "to"):
                v = str(body.get(k) or "")
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                    raise ValueError("from and to are dates (YYYY-MM-DD)")
                r[k] = v
        else:
            p = body.get("period") or "this_year"
            if p not in _series.PERIODS:
                raise ValueError("a period is one of: %s" % ", ".join(_series.PERIODS))
            r["period"] = p
        if any(x["uid"] == r["uid"] for x in reports):
            reports = [r if x["uid"] == r["uid"] else x for x in reports]
        else:
            if len(reports) >= MAX_REPORTS:
                raise ValueError("at most %d reports" % MAX_REPORTS)
            reports.append(r)
    b["reports"] = reports
    _put(con, "boards", b)
    con.commit()
    return get(con, device)


# ------------------------------------------------------------------ routes
def handle_get(sync: Any, h: Any, path: str) -> bool:
    if path not in ("/boards", "/farm/about"):
        return False
    if path == "/farm/about":
        h._send(200, sync.read(about))
    else:
        h._send(200, sync.read(get, h.headers.get("X-Device") or ""))
    return True


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path not in ("/boards/layout", "/boards/report", "/farm/about"):
        return False
    body = h._json()
    if body is None:
        return True
    dev = h.headers.get("X-Device") or ""
    try:
        if path == "/farm/about":
            h._send(200, sync.write(save_about, body))
        elif path == "/boards/layout":
            if not body.get("own") and getattr(h, "_role", lambda: "owner")() == "worker":
                h._send(403, {"error": "A worker's phone can arrange its own Farm screen, not the farm's."})
                return True
            h._send(200, sync.write(save_layout, body, dev))
        else:
            h._send(200, sync.write(save_report, body, dev))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
