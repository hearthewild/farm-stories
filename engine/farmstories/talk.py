"""The farm assistant you talk to: in the app (typed or a voice note) and on WhatsApp (whatsapp.py).

Someone says what happened or asks something ("paid Murugan and Selvi 600 each for weeding today", "how much did we
spend on labour this month?", "open the zone A valve for 20 minutes"). The assistant answers from the farm's own
records and drafts entries: a journal note, an expense or a sale, work done and wages, a harvest, a to-do done, or a
switch. **Nothing is saved or switched until a person says yes** (save()).

What it is told: today's date, the farm's people and their day wages, money and work of the last weeks, this year's
harvests, the open to-dos and the switches. Never the farm's name or its place. Names and money do go to the AI the
farm chose (Claude, or the computer model), so the assistant is off until the farm turns it on (farm_meta 'talk' =
'on', Settings › Assistant): that is between the farm and the AI service it chose.

Each conversation is kept in farm_meta 'talk:<who>' (the last KEEP messages): 'app' for the app, 'wa:<number>' for
each WhatsApp number. Every message has an id of its own, and a Save button names it (whatsapp.py, the app). The
phone names a message by its place in the list it was given: places move only when a long conversation is cut back
(cut), and then a Save from a list given before is refused, never taken for another message (_same_list).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from typing import Any, Callable, Dict, List, Optional

from . import plainjson as _plain

KEEP = 30           # a conversation is cut back to this many messages...
LONG = 3 * KEEP     # ...once it is this long: rarely, so a message keeps its place in the list meanwhile
ID_FROM = 10 ** 6   # message ids are times in milliseconds; anything smaller is a place in the list
MOVED = "This conversation has moved on. Open it again, then save."
_BLANK = {"", "none", "null", "n/a", "na", "-", "unknown", "not specified", "not given", "not mentioned"}
KINDS = ("note", "expense", "work", "harvest", "done", "switch")
_N = {"type": ["number", "null"]}
_S = {"type": ["string", "null"]}
_B = {"type": ["boolean", "null"]}
DRAFT = {"type": "object", "additionalProperties": False,
         "required": ["kind", "text", "day", "amount", "sale", "category", "supplier", "what", "person", "days", "task",
                      "wage", "paid", "crop", "weight_kg", "count", "task_id", "device", "on", "minutes"],
         "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "text": _S, "day": _S, "amount": _N, "sale": _B,
                        "category": _S, "supplier": _S, "what": _S, "person": _S, "days": _N, "task": _S, "wage": _N,
                        "paid": _B, "crop": _S, "weight_kg": _N, "count": _N, "task_id": _S, "device": _S, "on": _B,
                        "minutes": _N}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reply", "drafts"],
          "properties": {"reply": {"type": "string"}, "drafts": {"type": "array", "items": DRAFT}}}
SYSTEM = """You are the farm assistant in Farm Stories, a farm diary. Farm owners and workers talk to you, often by voice \
note, in English, Tamil, Kannada or a mix. Do two things:

1. ANSWER questions from THE FARM'S RECORDS below. Use only those numbers; if the records don't say, say so plainly. \
Never make up figures.
2. DRAFT ENTRIES for what they tell you happened, so a person can check and save them. One draft per thing:
- "note": something worth remembering that fits nothing else (text = what they said, in their words).
- "expense": money spent or received. amount, category (one of: %s), supplier, what (short, in English); \
sale=true for money received for produce (category then one of: %s).
- "work": work done by a person: person, days (1 for a day, 0.5 for half), task (one of: %s), wage (total paid to \
that person for it, a number), paid (true unless they say it's still owed). One draft per person. Wages are \
recorded here, never also as an expense (the books add the expense themselves).
- "harvest": crop, weight_kg and/or count.
- "done": a to-do finished: task_id = its [id] from the list below. Never invent an id.
- "switch": turn a switch on or off: device = its [id] from the switches below, on = true/false, minutes for valves \
and motors (ask if they didn't say).
Dates are YYYY-MM-DD; "today" is %s, "yesterday" the day before. Amounts are in %s unless they say otherwise. \
Leave a field null when it doesn't apply or wasn't said; ask in the reply rather than guess an amount.

Reply briefly (1-3 short sentences) in the language they used. When you drafted entries, say what you drafted and \
that they can save it. Stay on the farm's work: politely decline anything unrelated to this farm.

THE FARM'S RECORDS
%s"""


def _meta(con: sqlite3.Connection, k: str, default: Any = None) -> Any:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    if not r:
        return default
    try:
        return json.loads(r[0])
    except ValueError:
        return r[0]


def on(con: sqlite3.Connection) -> bool:
    return _meta(con, "talk") == "on"


def set_on(con: sqlite3.Connection, yes: bool) -> Dict[str, Any]:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('talk', ?)", (json.dumps("on" if yes else "off"),))
    con.commit()
    return {"on": yes}


def _key(who: str) -> str:
    if not re.match(r"^(app|wa:\+?\d{6,16}|dev:[0-9A-Za-z_.:-]{4,64})$", who):
        raise ValueError("who is app, wa:<number> or dev:<device>")
    return "talk:" + who


def _ms(at: Any) -> int:
    try:
        return int(dt.datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return ID_FROM


def named(past: List[Dict[str, Any]], keep: int) -> List[Dict[str, Any]]:
    """Messages kept before they had ids get one, the same each time they are read. In a conversation that was never
    cut (`keep` was the most it held) it is the message's place, which is what the buttons sent then say."""
    for i, m in enumerate(past):
        if "id" not in m:
            m["id"] = i if len(past) < keep else _ms(m.get("at")) + i
            if i == 0 and len(past) >= keep:
                m["cut"] = True
    return past


def new_id(past: List[Dict[str, Any]]) -> int:
    return max([int(dt.datetime.now(dt.timezone.utc).timestamp() * 1000)] + [m["id"] + 1 for m in past])


def place(past: List[Dict[str, Any]], msg: int) -> int:
    """Where in the list the message is that `msg` names: its id, or its place (from the end when negative)."""
    if msg >= ID_FROM:
        return next((i for i, m in enumerate(past) if m["id"] == msg), -1)
    return len(past) + msg if msg < 0 else msg


def cut(past: List[Dict[str, Any]], keep: int, long: int) -> List[Dict[str, Any]]:
    """A conversation that grew too long keeps its newest messages; the first says it was cut."""
    if len(past) <= long:
        return past
    past = past[-keep:]
    past[0]["cut"] = True
    return past


def alone(con: sqlite3.Connection) -> None:
    """Start a change that nobody else's can slip into, between reading the conversation and writing it back."""
    if not con.in_transaction:      # one already writing has the file to itself
        con.execute("BEGIN IMMEDIATE")


def history(con: sqlite3.Connection, who: str = "app") -> List[Dict[str, Any]]:
    return named(_meta(con, _key(who), []) or [], KEEP)


def forget(con: sqlite3.Connection, who: str = "app") -> Dict[str, Any]:
    con.execute("DELETE FROM farm_meta WHERE key=?", (_key(who),))
    con.commit()
    return {"messages": []}


# ------------------------------------------------------------------ what the assistant is told
def records(con: sqlite3.Connection, today: dt.date, money: bool = True) -> Dict[str, Any]:
    """The facts, as text for the model, plus the ids it may use."""
    from . import book as _book, currency as _cur, expenses as _exp, tasks as _tasks
    base = _cur.settings(con)["base"]
    lines: List[str] = []
    workers = [w for w in _book.listing(con, "workers")["rows"] if w.get("active", 1) is not False]
    if workers:
        lines.append("People: " + "; ".join("%s%s%s" % (w["name"], " (%s)" % w["role"] if w.get("role") else "",
                                                       ", day wage %g" % w["day_wage"] if w.get("day_wage") and money else "")
                                            for w in workers[:40]))
    month0 = today.replace(day=1).isoformat()
    since = (today - dt.timedelta(days=45)).isoformat()
    if not money:
        lines.append("(This person may tell you what happened but is not shown the farm's money: if they ask about "
                     "money, say the owner can tell them.)")
    if money:
        m = _exp.lines(con, month0, today.isoformat())
        lines.append("Money this month (%s): spent %g, sold %g. By category: %s." % (
            today.strftime("%B %Y"), m["totals"]["spent"], m["totals"]["sold"],
            ", ".join("%s %g" % (c["category"], c["amount"]) for c in m["by_category"]) or "nothing yet"))
        y = _exp.lines(con, today.replace(month=1, day=1).isoformat(), today.isoformat())
        lines.append("Money this year: spent %g, sold %g." % (y["totals"]["spent"], y["totals"]["sold"]))
        recent = _exp.lines(con, since, today.isoformat())["lines"][:40]
        if recent:
            lines.append("Money lines since %s (newest first):" % since)
        for r in recent:
            lines.append("- %s %s %g %s%s%s" % (r["day"], "sold" if r["kind"] == "sale" else "spent", r["amount"],
                                                r.get("currency") or base, " · %s" % r["category"] if r.get("category") else "",
                                                " · %s" % (r.get("what") or r.get("supplier")) if (r.get("what") or r.get("supplier")) else ""))
    work = _book.listing(con, "work_days", since, today.isoformat())["rows"]
    if work:
        per: Dict[str, List[float]] = {}
        for w in work:
            who = w.get("person") or next((x["name"] for x in workers if x["uid"] == w.get("worker_uid")), "someone")
            p = per.setdefault(who, [0.0, 0.0, 0.0])
            p[0] += w.get("days") or 0
            p[1] += w.get("wage") or 0
            p[2] += 0 if w.get("paid", True) else (w.get("wage") or 0)
        lines.append("Work since %s: " % since + "; ".join(
            "%s %g days%s" % (k, v[0], (", wages %g%s" % (v[1], ", %g still owed" % v[2] if v[2] else "")) if money else "")
            for k, v in per.items()))
        lines.append("Latest work: " + "; ".join("%s %s %s%s" % (w["day"], w.get("person") or "", w.get("task") or "",
                                                                " wage %g" % w["wage"] if w.get("wage") and money else "")
                                                for w in work[:12]))
    lots = _book.listing(con, "harvest_lots", today.replace(month=1, day=1).isoformat(), today.isoformat())["rows"]
    if lots:
        by: Dict[str, float] = {}
        for h in lots:
            by[h["crop"]] = by.get(h["crop"], 0) + (h.get("weight_kg") or 0)
        lines.append("Harvests this year (kg): " + ", ".join("%s %g" % (k, v) for k, v in by.items()))
    ids: Dict[str, str] = {}
    open_ = [t for t in _tasks.listing(con, today=today)["tasks"] if t["status"] == "open"][:40]
    lines.append("Open to-dos:" if open_ else "Open to-dos: none.")
    for t in open_:
        ids[t["uid"][:8]] = t["uid"]
        lines.append("- [%s] %s%s" % (t["uid"][:8], t["title"], " · due %s" % t["due"] if t.get("due") else ""))
    sw: Dict[str, str] = {}
    links = _meta(con, "control_links", {}) or {}
    if links:
        timers = _meta(con, "control_timers", {}) or {}
        q = "SELECT uid, name, layer FROM spots WHERE deleted_at IS NULL AND uid IN (%s)" % ",".join("?" * len(links))
        names = []
        for u, n, l in con.execute(q, list(links)):
            sw[u[:8]] = u
            names.append("[%s] %s (%s%s)" % (u[:8], n or l, {"borewell": "motor"}.get(l, l), ", on now" if u in timers else ""))
        lines.append("Switches: " + "; ".join(names))
    return {"text": "\n".join(lines), "tasks": ids, "switches": sw, "workers": workers, "base": base}


# ------------------------------------------------------------------ talking
def _num(v: Any) -> Optional[float]:
    try:
        return None if v in (None, "") else _plain.number(v)
    except (TypeError, ValueError):
        return None


def _day(v: Any, today: dt.date) -> str:
    try:
        return dt.date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        return today.isoformat()


def _supplier(name: Optional[str], what: Optional[str]) -> Optional[str]:
    """A made-up supplier ("Neem cake supplier", "local market", "the shop") is no supplier: left empty."""
    if not name:
        return None
    m = re.fullmatch(r"(?:the |a |local |some )?(.*?)\s*(?:supplier|vendor|seller|shop|store|market|dealer)s?", name.strip(), re.I)
    if m and (not m.group(1) or m.group(1).lower() in ("local", "nearby", "village") or m.group(1).lower() in (what or "").lower()):
        return None
    return name


def _clean(d: Dict[str, Any], rec: Dict[str, Any], today: dt.date) -> Optional[Dict[str, Any]]:
    """A draft the model made, checked: anything that doesn't hold together is dropped."""
    from . import expenses as _exp
    k = d.get("kind")
    s = lambda f, n=200: (None if str(d.get(f) or "").strip().lower() in _BLANK else str(d.get(f)).strip()[:n])  # noqa: E731
    if k == "note":
        return {"kind": k, "text": s("text", 4000)} if s("text") else None
    if k == "expense":
        amt = _num(d.get("amount"))
        if not amt or amt <= 0:
            return None
        sale = d.get("sale") is True
        cats = _exp.CATEGORIES["sale" if sale else "expense"]
        cat = s("category")
        return {"kind": k, "day": _day(d.get("day"), today), "amount": round(amt, 2), "sale": sale,
                "category": cat if cat in cats else "Other" if not sale else "Other produce",
                "supplier": _supplier(s("supplier"), s("what")), "what": s("what")}
    if k == "work":
        if not s("person"):
            return None
        from . import book as _book
        task = (s("task") or "").lower()
        return {"kind": k, "day": _day(d.get("day"), today), "person": s("person", 80), "days": _num(d.get("days")) or 1,
                "task": task if task in _book.WORK_TASKS else "other" if task else None,
                "wage": _num(d.get("wage")), "paid": d.get("paid") is not False}
    if k == "harvest":
        kg, n = _num(d.get("weight_kg")), _num(d.get("count"))
        if not s("crop") or not (kg or n):
            return None
        return {"kind": k, "day": _day(d.get("day"), today), "crop": s("crop", 80), "weight_kg": kg, "count": int(n) if n else None}
    if k == "done":
        uid = rec["tasks"].get(str(d.get("task_id") or "")[:8])
        return {"kind": k, "task_id": uid, "title": s("text") or s("what")} if uid else None
    if k == "switch":
        uid = rec["switches"].get(str(d.get("device") or "")[:8])
        if not uid:
            return None
        m = _num(d.get("minutes"))
        return {"kind": k, "device": uid, "on": d.get("on") is not False, "minutes": int(m) if m else None}
    return None


def summary(d: Dict[str, Any], con: Optional[sqlite3.Connection] = None) -> str:
    """One line a person can check before saving."""
    k = d["kind"]
    if k == "note":
        return "Note: %s" % d["text"]
    if k == "expense":
        return "%s %g · %s%s%s · %s" % ("Sold" if d["sale"] else "Spent", d["amount"], d["category"],
                                        " · %s" % d["what"] if d.get("what") else "", " · %s" % d["supplier"] if d.get("supplier") else "", d["day"])
    if k == "work":
        return "Work: %s, %g day%s%s%s%s · %s" % (d["person"], d["days"], "" if d["days"] == 1 else "s",
                                                 " of %s" % d["task"] if d.get("task") else "",
                                                 " · wage %g" % d["wage"] if d.get("wage") else "",
                                                 "" if d["paid"] else " (not paid yet)", d["day"])
    if k == "harvest":
        return "Harvest: %s%s%s · %s" % (d["crop"], " %g kg" % d["weight_kg"] if d.get("weight_kg") else "",
                                         " %d picked" % d["count"] if d.get("count") else "", d["day"])
    if k == "done":
        t = None
        if con is not None:
            r = con.execute("SELECT title FROM tasks WHERE uid=?", (d["task_id"],)).fetchone()
            t = r[0] if r else None
        return "Done: %s" % (t or d.get("title") or "a to-do")
    if k == "switch":
        n = None
        if con is not None:
            r = con.execute("SELECT name FROM spots WHERE uid=?", (d["device"],)).fetchone()
            n = r[0] if r else None
        return "Switch %s %s%s" % (n or "it", "on" if d["on"] else "off", " for %d min" % d["minutes"] if d["on"] and d.get("minutes") else "")
    return k


def _ask_for(con: sqlite3.Connection, use: str):
    from . import ai as _ai, journal as _journal, planner as _planner
    _ai.require(con)
    model = _journal.get_model(con)
    if use == "local" or (use == "auto" and model == "local"):
        local = _journal.get_local_model(con)
        if not local:
            raise _journal.ReaderUnavailable("no computer model: install Ollama and a model, or choose Claude in Settings › AI")
        return _planner._local(local, SCHEMA), local
    m = model if model != "local" else "claude-opus-5-5"
    return _planner._claude(m, SCHEMA, "low"), m


def say(con: sqlite3.Connection, text: str, who: str = "app", by: str = "", heard: Optional[Dict[str, Any]] = None,
        use: str = "auto", ask: Optional[Callable[[str, str], Dict[str, Any]]] = None,
        today: Optional[dt.date] = None, money: bool = True) -> Dict[str, Any]:
    """Someone said `text` (typed, or heard from a voice note: `heard`). Returns the conversation, newest last."""
    from . import book as _book, expenses as _exp, journal as _journal
    if not on(con):
        raise _journal.ReaderUnavailable("the farm assistant is off: turn it on in Settings › Assistant")
    today = today or dt.date.today()
    text = (text or "").strip()[:3000]
    if not text:
        raise ValueError("say something")
    rec = records(con, today, money)
    system = SYSTEM % (", ".join(_exp.CATEGORIES["expense"]), ", ".join(_exp.CATEGORIES["sale"]),
                       ", ".join(_book.WORK_TASKS), today.isoformat(), rec["base"], rec["text"])
    past = history(con, who)
    talk = "\n".join(("Them: " if m["role"] == "person" else "You: ") + m["text"] for m in past[-10:])
    user = (talk + "\n" if talk else "") + "Them: " + text
    model_used = "stand-in"
    if ask is None:
        ask, model_used = _ask_for(con, use)
    out = ask(system, user)
    drafts = []
    for d in (out.get("drafts") or [])[:12]:
        c = _clean(d if isinstance(d, dict) else {}, rec, today)
        if c:
            c["state"] = "draft"
            c["line"] = summary(c, con)
            drafts.append(c)
    reply = str(out.get("reply") or "").strip()[:2000] or ("Here's what I drafted." if drafts else "Sorry, I didn't catch that.")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    me = {"role": "person", "text": text, "at": now, "by": by[:80]}
    if heard:
        me["heard"] = {"lang": heard.get("lang"), "by": heard.get("by")}
    alone(con)
    past = history(con, who)     # again: drafts may have been saved, or the talk cleared, while the answer was thought of
    me["id"] = new_id(past)
    past += [me, {"role": "assistant", "text": reply, "at": now, "drafts": drafts, "model": model_used, "id": me["id"] + 1}]
    past = cut(past, KEEP, LONG)
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (_key(who), json.dumps(past, ensure_ascii=False)))
    con.commit()
    return {"messages": past}


def _save_one(con: sqlite3.Connection, d: Dict[str, Any], by: str, rec_workers: List[Dict[str, Any]]) -> Optional[str]:
    from . import book as _book, controls as _controls, expenses as _exp, journal as _journal, tasks as _tasks
    k = d["kind"]
    if k == "note":
        return _journal.save_entry(con, d["text"], device="assistant", person=by or None)
    if k == "expense":
        return _exp.add(con, {"day": d["day"], "kind": "sale" if d["sale"] else "expense", "amount": d["amount"],
                              "category": d["category"], "supplier": d.get("supplier"), "what": d.get("what"),
                              "notes": "From the farm assistant%s." % (", told by %s" % by if by else "")})["uid"]
    if k == "work":
        w = next((x for x in rec_workers if x["name"].strip().lower() == d["person"].strip().lower()), None)
        body = {"day": d["day"], "days": d["days"], "task": d.get("task"), "wage": d.get("wage"), "paid": d["paid"],
                "notes": "From the farm assistant%s." % (", told by %s" % by if by else "")}
        body.update({"worker_uid": w["uid"]} if w else {"person": d["person"]})
        return _book.add(con, "work_days", body, "assistant")["uid"]
    if k == "harvest":
        return _book.add(con, "harvest_lots", {"day": d["day"], "crop": d["crop"], "weight_kg": d.get("weight_kg"),
                                               "count": d.get("count"), "notes": "From the farm assistant."}, "assistant")["uid"]
    if k == "done":
        _tasks.done(con, d["task_id"])
        return d["task_id"]
    if k == "switch":
        _controls.switch(con, d["device"], d["on"], d.get("minutes"), by=by or "the farm assistant")
        return d["device"]
    return None


def save(con: sqlite3.Connection, msg: int, which: Optional[List[int]] = None, who: str = "app", by: str = "",
         drop: bool = False, hold: Optional[Callable[[Dict[str, Any]], str]] = None) -> Dict[str, Any]:
    """Save (or drop) the drafts of message `msg` (its id, or its place): all of them, or those numbered in `which`.
    With `hold` (a worker's, when the owner wants to approve: approvals.py), money, work and harvest drafts wait for
    the owner instead."""
    from . import book as _book
    past = history(con, who)
    msg = place(past, msg)
    try:
        if msg < 0:
            raise KeyError(msg)
        drafts, mid = past[msg]["drafts"], past[msg]["id"]
    except (IndexError, KeyError, TypeError):
        raise KeyError("no such message")
    workers = _book.listing(con, "workers")["rows"]
    for i, d in enumerate(drafts):
        if (which is not None and i not in which) or d.get("state") != "draft":
            continue
        if drop:
            d["state"] = "dropped"
            continue
        try:
            if hold is not None and d.get("kind") in ("expense", "work", "harvest"):
                d["held_as"] = hold(d)
                d["state"] = "held"
                continue
            d["saved_as"] = _save_one(con, d, by, workers)
            d["state"] = "saved"
        except Exception as ex:  # noqa: BLE001 - the words go back to the person; the other drafts still save
            d["state"] = "failed"
            d["error"] = str(ex)[:300]
    alone(con)
    past = history(con, who)     # again: an answer may have come in while these were being saved
    for m in past:
        if m["id"] == mid:
            m["drafts"] = drafts
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (_key(who), json.dumps(past, ensure_ascii=False)))
    con.commit()
    return {"messages": past}


def last_open(con: sqlite3.Connection, who: str) -> Optional[int]:
    """The id of the newest message with drafts still waiting (for a WhatsApp "yes")."""
    for m in reversed(history(con, who)):
        if any(d.get("state") == "draft" for d in m.get("drafts") or []):
            return m["id"]
    return None


# ------------------------------------------------------------------ routes
def state(con: sqlite3.Connection, who: str = "app") -> Dict[str, Any]:
    from . import speech as _speech
    return {"on": on(con), "speech": _speech.state(con), "messages": history(con, who)}


def _who(h: Any) -> str:
    """Whose conversation: the farm's own ("app"), or a worker's phone its own, so it never reads the owner's talk
    about money (roles.py)."""
    if getattr(h, "_role", lambda: "owner")() != "worker":
        return "app"
    d = str(h.headers.get("X-Device") or "")
    return "dev:" + d if re.match(r"^[0-9A-Za-z_.:-]{4,64}$", d) else "dev:unknown"


# The first message of the list each device was last given: what the places its Save names are counted from.
_GIVEN: Dict[tuple, Optional[int]] = {}


def _given(sync: Any, h: Any, r: Dict[str, Any]) -> Dict[str, Any]:
    ms = r.get("messages") or []
    _GIVEN[(sync.farm_path, _who(h), str(h.headers.get("X-Device") or ""))] = ms[0]["id"] if ms else None
    return r


def _same_list(sync: Any, h: Any, con: sqlite3.Connection, msg: int) -> bool:
    """Does a place in the list still mean what it did on the list this device was given?"""
    past = history(con, _who(h))
    if msg < 0 or msg >= ID_FROM or not past:
        return True
    k = (sync.farm_path, _who(h), str(h.headers.get("X-Device") or ""))
    if k not in _GIVEN:                  # the farm's app was started again since: the place holds unless it was ever cut
        return not past[0].get("cut")
    return _GIVEN[k] == past[0]["id"]


def handle_get(sync: Any, h: Any, path: str) -> bool:
    if path != "/talk":
        return False
    h._send(200, _given(sync, h, sync.read(state, _who(h))))
    return True


def _by(h: Any) -> str:
    from urllib.parse import unquote
    return unquote(str(h.headers.get("X-Device-Name") or "")) or ("This computer" if h._here() else "a phone")


def _worker_say(con: sqlite3.Connection, worker: bool, *a: Any, **k: Any) -> Dict[str, Any]:
    """say(), for a worker's phone (roles.py) without the farm's money, and with any switch drafts dropped."""
    r = say(con, *a, money=not worker, **k)
    if worker:
        sw = [i for i, d in enumerate(r["messages"][-1]["drafts"]) if d["kind"] == "switch"]
        if sw:
            r = save(con, r["messages"][-1]["id"], which=sw, who=k.get("who", "app"), drop=True)
    return r


def handle_post(sync: Any, h: Any, path: str, copy: bool) -> bool:
    from urllib.parse import parse_qs, urlsplit
    from . import journal as _journal, speech as _speech
    url = urlsplit(path)
    if url.path not in ("/talk", "/talk/voice", "/talk/save", "/talk/forget", "/talk/settings"):
        return False
    if copy:
        h._send(409, {"error": "Your farm can't be reached just now: the assistant works when it can."})
        return True
    worker = getattr(h, "_role", lambda: "owner")() == "worker"
    who = _who(h)
    try:
        if url.path == "/talk/voice":         # a voice note: the raw audio, its type in Content-Type
            data = h._body(_speech.MAX_BYTES)
            if data is None:
                return True
            q = parse_qs(url.query)
            con = sync._con()                 # slow: heard and answered without holding the farm's lock
            try:
                heard = _speech.transcribe(con, data, h.headers.get("Content-Type") or "audio/mp4", (q.get("lang") or [None])[0])
                h._send(200, _given(sync, h, _worker_say(con, worker, heard["text"], who=who, by=_by(h), heard=heard,
                                                         use=(q.get("use") or ["auto"])[0])))
            finally:
                con.close()
            return True
        body = h._json()
        if body is None:
            return True
        if url.path == "/talk/settings":
            if ("sarvam_key" in body or "forget_sarvam" in body) and not h._farm_computer():
                h._send(403, {"error": "The Sarvam key is kept on the farm's computer: set it there."})
                return True
            if body.get("sarvam_key"):
                _speech.set_key(str(body["sarvam_key"]))
            if body.get("forget_sarvam"):
                _speech.forget_key()
            if "speech" in body:
                sync.write(_speech.set_chosen, str(body["speech"]))
            if "on" in body:
                sync.write(set_on, body.get("on") is True)
            h._send(200, sync.read(state))
        elif url.path == "/talk/forget":
            h._send(200, sync.write(forget, who))
        elif url.path == "/talk/save":
            which = body.get("which")
            dev = str(h.headers.get("X-Device") or "")
            by = _by(h)

            def saving(con: sqlite3.Connection) -> Dict[str, Any]:
                from . import approvals as _approvals
                held = None
                if worker and _approvals.needs_ok(con, "worker", dev):
                    held = lambda d: _approvals.hold_draft(con, d, dev, by)   # noqa: E731
                msg = int(body.get("msg", -1))
                if not _same_list(sync, h, con, msg):
                    raise ValueError(MOVED)
                return save(con, msg, [int(i) for i in which] if isinstance(which, list) else None,
                            who, by, body.get("drop") is True, held)
            h._send(200, _given(sync, h, sync.write(saving)))
            sync.read_waiting()          # a note saved here is a journal entry: read like any other
        else:
            use = str(body.get("use") or "auto")
            if use not in ("auto", "claude", "local"):
                raise ValueError("use is auto, claude or local")
            con = sync._con()
            try:
                h._send(200, _given(sync, h, _worker_say(con, worker, str(body.get("text") or ""), who=who, by=_by(h), use=use)))
            finally:
                con.close()
    except KeyError as ex:
        h._send(404, {"error": str(ex).strip("'\"")})
    except (_journal.ReaderUnavailable, _speech.SpeechUnavailable) as ex:
        h._send(503, {"error": str(ex)})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
