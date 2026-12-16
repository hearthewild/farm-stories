"""The Planner's assistant: chat about the farm's work with the AI the farmer chose (the computer model by default).

It is given a short summary of the farm's to-dos, the season (rains, growing season, planting dates), the forecast's
advice and the certification steps still open, and answers in words plus proposed changes: add a to-do, move one to
another date, or tick one off. Nothing changes until the farmer accepts a proposal (POST /assistant/apply).

Never sent: the farm's name, its place, land papers, people's names or money. The conversation is kept in farm_meta
"assistant_chat" (the last 40 messages) so it is there next time."""
import datetime as dt
import json
import sqlite3
from typing import Any, Callable, Dict, List, Optional

KEEP = 40             # cut back to this many messages, once there are LONG (talk.cut)
LONG = 3 * KEEP
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["reply", "proposals"],
    "properties": {
        "reply": {"type": "string", "description": "Your answer to the farmer in 2-5 plain sentences."},
        "proposals": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["action", "task", "title", "due", "why"],
            "properties": {"action": {"type": "string", "enum": ["add", "move", "done"]},
                           "task": {"type": ["string", "null"]}, "title": {"type": "string"},
                           "due": {"type": ["string", "null"]}, "why": {"type": "string"}}}}},
}
SYSTEM = ("You are the planning helper in Farm Stories, a farm diary for a small organic food forest. Help the farmer "
          "plan their work: answer briefly and plainly, from the farm summary below and good organic practice. When a "
          "change to their to-do list would help, propose it: 'add' a new to-do (title, due date or null), 'move' an "
          "existing one to a new date (task = its id), or 'done' to tick one off (task = its id). Only propose what the "
          "farmer asked for or clearly needs; at most 5 proposals. Time each to-do sensibly: work for the rains or "
          "planting goes in the weeks before the dates given below (pits 2-3 weeks before, saplings ordered 4-6 weeks "
          "before), not today; only urgent work is due today. Dates are YYYY-MM-DD. Never invent to-do ids. "
          "Today is %s.\n\nTHE FARM NOW\n%s")


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def context(con: sqlite3.Connection, today: Optional[dt.date] = None) -> str:
    """What the assistant is told about the farm: work and seasons only."""
    from . import certs as _certs, seasons as _seasons, tasks as _tasks
    today = today or dt.date.today()
    lines: List[str] = []
    lists = {l["uid"]: l["name"] for l in _tasks.lists(con)}
    since = (today - dt.timedelta(days=14)).isoformat()
    every = _tasks.listing(con, start=since, done_too=True, today=today)["tasks"]
    open_ = [t for t in every if t["status"] == "open"][:60]
    lines.append("To-dos still open (%d):" % len(open_))
    for t in open_:
        lines.append("- [%s] %s%s%s" % (t["uid"][:8], t["title"], " · due %s" % t["due"] if t.get("due") else "",
                                        " · %s" % lists.get(t.get("list_uid"), "") if t.get("list_uid") in lists else ""))
    done = [t for t in every if t["status"] == "done"][:20]
    if done:
        lines.append("Done in the last 2 weeks: " + "; ".join(t["title"] for t in done))
    try:
        s = _seasons.insight(con, today)
        if s["findings"]:
            lines.append("The season: " + " ".join(s["findings"]))
        if s["usual_onset_doy"]:
            y = today.year if dt.date(today.year, 1, 1) + dt.timedelta(days=s["usual_onset_doy"] - 1) > today else today.year + 1
            on = dt.date(y, 1, 1) + dt.timedelta(days=s["usual_onset_doy"] - 1)
            grow = dt.date(y, 1, 1) + dt.timedelta(days=(s["best_from_doy"] or s["usual_onset_doy"]) - 1)
            if (grow - on).days < -182:     # a season that runs over the new year, as south of the equator
                grow = grow.replace(year=y + 1)
            now, a, b = today.timetuple().tm_yday, s["best_from_doy"], s["season_end_doy"]
            growing = bool(a and b) and (a <= now <= b if a <= b else now >= a or now <= b)
            lines.append("Next rains usually begin %s (in %d days); planting season opens %s. It is now %s." % (
                on.isoformat(), (on - today).days, grow.isoformat(),
                "the growing season" if growing else "the dry season"))
    except Exception:  # noqa: BLE001 - no weather yet
        pass
    fc = _meta(con, "wx_fc")
    if fc:
        try:
            from . import forecast as _fc
            adv = _fc.advice(con, json.loads(fc), today)[:4]
            if adv:
                lines.append("The forecast says: " + " ".join("%s: %s" % (a["what"], a["do"]) for a in adv))
        except Exception:  # noqa: BLE001
            pass
    try:
        steps = [(c["title"], i["what"]) for c in _certs.overview(con, today.isoformat())["certs"] for i in c["items"]
                 if i["status"] in ("todo", "going") and i["how"] == "manual"]
        if steps:
            lines.append("Certification steps still open: " + "; ".join("%s (%s)" % (w, t) for t, w in steps[:10]))
    except Exception:  # noqa: BLE001
        pass
    n = con.execute("SELECT count(*), count(DISTINCT scientific_name) FROM plants_now WHERE status='alive'").fetchone()
    lines.append("Living plants: %d of %d kinds." % (n[0], n[1]))
    return "\n".join(lines)


def history(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    """The conversation; each message with an id that names it for good (talk.named)."""
    from . import talk as _talk
    return _talk.named(json.loads(_meta(con, "assistant_chat") or "[]"), KEEP)


def forget(con: sqlite3.Connection) -> Dict[str, Any]:
    con.execute("DELETE FROM farm_meta WHERE key='assistant_chat'")
    con.commit()
    return {"messages": []}


def chat(con: sqlite3.Connection, text: str, use: str = "auto", ask: Optional[Callable[[str, str], Dict[str, Any]]] = None,
         today: Optional[dt.date] = None) -> Dict[str, Any]:
    from . import journal as _journal, planner as _planner, talk as _talk, tasks as _tasks
    today = today or dt.date.today()
    text = (text or "").strip()[:2000]
    if not text:
        raise ValueError("say something")
    past = history(con)
    system = SYSTEM % (today.isoformat(), context(con, today))
    talk = "\n\n".join(("Farmer: " if m["role"] == "farmer" else "You: ") + m["text"] for m in past[-12:])
    user = (talk + "\n\n" if talk else "") + "Farmer: " + text
    model_used = "stand-in"
    if ask is None:
        from . import ai as _ai
        _ai.require(con)
        model = _journal.get_model(con)
        if use == "local" or (use == "auto" and model == "local"):
            local = _journal.get_local_model(con)
            if not local:
                raise _journal.ReaderUnavailable("no computer model: install Ollama and a model, or choose Claude in the journal's settings")
            ask, model_used = _planner._local(local, SCHEMA), local
        else:
            m = model if model != "local" else "claude-opus-5-5"
            ask, model_used = _planner._claude(m, SCHEMA, "low"), m
    out = ask(system, user)
    ids = {t["uid"][:8]: t["uid"] for t in _tasks.listing(con, today=today)["tasks"] if t["status"] == "open"}
    props = []
    for p in (out.get("proposals") or [])[:5]:
        act = p.get("action")
        due = p.get("due")
        try:
            due = dt.date.fromisoformat(str(due)[:10]).isoformat() if due else None
        except ValueError:
            due = None
        tid = ids.get(str(p.get("task") or "")[:8])
        if act in ("move", "done") and not tid:
            continue                                   # an id the model made up
        if act == "move" and not due:
            continue
        props.append({"action": act, "task": tid, "title": str(p.get("title") or "")[:200], "due": due,
                      "why": str(p.get("why") or "")[:400], "state": "proposed"})
    reply = str(out.get("reply") or "").strip()
    if len(reply) < 20:                      # small models sometimes leave the answer out
        reply = ("Here's what I'd do:\n" + "\n".join("• %s%s" % (p["title"], " by %s" % p["due"] if p["due"] else "") for p in props)) \
            if props else (reply or "I couldn't find anything to suggest; try asking another way.")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _talk.alone(con)
    past = history(con)     # again: a proposal may have been accepted, or the talk cleared, while the answer was thought of
    mid = _talk.new_id(past)
    past += [{"role": "farmer", "text": text, "at": now, "id": mid},
             {"role": "assistant", "text": reply[:4000], "at": now, "proposals": props, "model": model_used, "id": mid + 1}]
    past = _talk.cut(past, KEEP, LONG)
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('assistant_chat', ?)", (json.dumps(past, ensure_ascii=False),))
    con.commit()
    return {"messages": past}


def apply(con: sqlite3.Connection, msg: int, idx: int, accept: bool = True) -> Dict[str, Any]:
    """Accept (or turn down) proposal `idx` of message `msg` (its id, or its place in the conversation)."""
    from . import talk as _talk, tasks as _tasks
    past = history(con)
    if msg < _talk.ID_FROM and past and past[0].get("cut") and msg >= 0:
        raise KeyError(_talk.MOVED)      # a place in a list that was cut since could be another message's
    msg = _talk.place(past, msg)
    try:
        if msg < 0:
            raise KeyError(msg)
        p, mid = past[msg]["proposals"][idx], past[msg]["id"]
    except (IndexError, KeyError, TypeError):
        raise KeyError("no such proposal")
    if p["state"] != "proposed":
        raise ValueError("already %s" % p["state"])
    if accept:
        if p["action"] == "add":
            t = _tasks.add(con, {"title": p["title"], "due": p["due"], "source": "ai", "reason": p["why"]})
            p["task"] = t["uid"]
        elif p["action"] == "move":
            _tasks.change(con, p["task"], {"due": p["due"]})
        elif p["action"] == "done":
            _tasks.done(con, p["task"])
    p["state"] = "accepted" if accept else "declined"
    _talk.alone(con)
    past = history(con)     # again: an answer may have come in meanwhile
    for m in past:
        if m["id"] == mid:
            m["proposals"][idx] = p
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('assistant_chat', ?)", (json.dumps(past, ensure_ascii=False),))
    con.commit()
    return {"messages": past}
