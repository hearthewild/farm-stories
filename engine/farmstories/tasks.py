"""The planner: the farmer's own to-dos and the work the farm suggests, in lists, with due dates and repeats.

Quick add understands plain words, with no AI: "water the nursery every tue", "plant pepper 20 May !1 #Planting",
"order mulch tomorrow at 7am", "check traps in 3 days". Suggestions come from the farm's own records (accepted plan
lines, the forecast's advice, certification renewals, bills without receipts); the farmer adds or dismisses each one,
and nothing is added silently."""
import calendar
import datetime as dt
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from . import counts as _counts
from . import ids as _ids

DEFAULT_LISTS = (("Farm work", "#3f7d4e"), ("Planting", "#6a9a3a"), ("Errands", "#b0873a"), ("Certification", "#5b7fa6"))
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
STATUSES = ("open", "done", "dropped")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _date(v: Any) -> Optional[str]:
    if not v:
        return None
    try:
        return dt.date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ValueError("dates are YYYY-MM-DD")


def _today(con: sqlite3.Connection, today: Optional[dt.date] = None) -> dt.date:
    return today or _counts.today(con)          # the farm's day, not the server's


# ------------------------------------------------------------------ quick add
def _day_of(word: str) -> Optional[int]:
    w = word.lower()[:3]
    return DAYS.index(w) if w in DAYS else None


def _next_weekday(today: dt.date, wd: int, skip_today: bool = True) -> dt.date:
    ahead = (wd - today.weekday()) % 7
    return today + dt.timedelta(days=ahead or (7 if skip_today else 0))


# Whole names and their usual short forms only: "sunflower", "monsoon", "marigolds" and "money" are not days.
WD = r"(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:s|nesday)?|thu(?:rs?(?:day)?)?|fri(?:day)?|sat(?:urday)?|sunday|(?<!in )(?<!the )sun(?![ -]dr))"
MON = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|"
       r"nov(?:ember)?|dec(?:ember)?)")


def parse(text: str, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Pull the date, time, repeat, priority and list out of a quick-add line; what is left is the title."""
    today = today or dt.date.today()
    t = " " + text.strip() + " "
    out: Dict[str, Any] = {"due": None, "due_time": None, "repeat": None, "priority": 0, "list": None}

    def take(rx: str) -> Optional[re.Match]:
        nonlocal t
        m = re.search(rx, t, re.I)
        if m:
            t = t[:m.start()] + " " + t[m.end():]
        return m

    m = take(r"\s!([1-3])\b")
    if m:
        out["priority"] = 4 - int(m.group(1))          # !1 is the most pressing: priority 3
    m = take(r"\s#(?!\d+\b)([\w-]+)")       # "Mango #12" is a plant's number, not a list
    if m:
        out["list"] = m.group(1).replace("-", " ")
    m = take(r"\s(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b") or take(r"\sat\s+(\d{1,2}):(\d{2})()\b")
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3) and m.group(3).lower() == "pm" and h < 12:
            h += 12
        if m.group(3) and m.group(3).lower() == "am" and h == 12:
            h = 0
        if h < 24 and mi < 60:
            out["due_time"] = "%02d:%02d" % (h, mi)
    m = take(r"\severy\s+(day|daily|week|month|year|(\d+)\s+days?|(\d+)\s+weeks?|%s)\b" % WD) \
        or take(r"\s(daily|weekly|monthly|yearly)\b")
    if m:
        w = m.group(1).lower()
        if w in ("day", "daily"):
            out["repeat"], out["due"] = "daily", today.isoformat()
        elif w in ("week", "weekly"):
            out["repeat"], out["due"] = "weekly", today.isoformat()
        elif w in ("month", "monthly"):
            out["repeat"], out["due"] = "monthly", today.isoformat()
        elif w in ("year", "yearly"):
            out["repeat"], out["due"] = "yearly", today.isoformat()
        elif m.group(2):
            out["repeat"], out["due"] = "days:%d" % int(m.group(2)), today.isoformat()
        elif m.group(3):
            out["repeat"], out["due"] = "days:%d" % (7 * int(m.group(3))), today.isoformat()
        else:
            wd = _day_of(w)
            out["repeat"], out["due"] = "weekly", _next_weekday(today, wd, skip_today=False).isoformat()
    if not out["due"]:
        m = take(r"\s(today|tonight)\b")
        if m:
            out["due"] = today.isoformat()
    if not out["due"]:
        m = take(r"\s(tomorrow|tmrw|tmr)\b")
        if m:
            out["due"] = (today + dt.timedelta(days=1)).isoformat()
    if not out["due"]:
        m = take(r"\sin\s+(\d+)\s+(day|week|month)s?\b")
        if m:
            n, u = int(m.group(1)), m.group(2).lower()
            out["due"] = (today + dt.timedelta(days=n * (7 if u == "week" else 30 if u == "month" else 1))).isoformat()
    if not out["due"]:
        m = take(r"\s(?:on\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+%s(?:\s+(\d{4}))?\b" % MON) \
            or take(r"\s(?:on\s+)?%s\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s+(\d{4}))?\b" % MON)
        if m:
            a, b, y = m.group(1), m.group(2), m.group(3)
            day, mon = (int(a), MONTHS[b.lower()[:3]]) if a.isdigit() else (int(b), MONTHS[a.lower()[:3]])
            try:
                d = dt.date(int(y) if y else today.year, mon, day)
                if not y and d < today:
                    d = d.replace(year=today.year + 1)
                out["due"] = d.isoformat()
            except ValueError:
                pass
    if not out["due"]:
        m = take(r"\s(?:on\s+)?(next\s+)?%s\b" % WD)
        if m:
            d = _next_weekday(today, _day_of(m.group(2)), skip_today=True)
            out["due"] = d.isoformat()
    if not out["due"]:
        m = take(r"\s(\d{4}-\d{2}-\d{2})\b")
        if m:
            out["due"] = _date(m.group(1))
    out["title"] = re.sub(r"\s+", " ", t).strip(" ,-")
    return out


def next_due(due: str, repeat: str, day: Optional[int] = None) -> str:
    """The next date. `day`: the day of the month it is kept on, so one due on the 31st goes 31 Jan, 28 Feb, 31 Mar."""
    d = dt.date.fromisoformat(due)
    if repeat == "daily":
        return (d + dt.timedelta(days=1)).isoformat()
    if repeat == "weekly":
        return (d + dt.timedelta(days=7)).isoformat()
    if repeat.startswith("days:"):
        return (d + dt.timedelta(days=max(1, int(repeat[5:])))).isoformat()
    if repeat in ("monthly", "yearly"):
        y, m = (d.year + 1, d.month) if repeat == "yearly" else (d.year + d.month // 12, d.month % 12 + 1)
        return dt.date(y, m, min(max(d.day, day or 0), calendar.monthrange(y, m)[1])).isoformat()
    raise ValueError("repeat is daily, weekly, monthly, yearly or days:N")


# ------------------------------------------------------------------ lists
def lists(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = con.execute("SELECT uid, name, colour, sort FROM task_lists WHERE deleted_at IS NULL ORDER BY sort, name").fetchall()
    if not rows:
        now = _now()
        for i, (n, c) in enumerate(DEFAULT_LISTS):
            con.execute("INSERT INTO task_lists (uid, name, colour, sort, created_at, updated_at, device_uid) "
                        "VALUES (?,?,?,?,?,?,'desktop')", (str(_ids.uuid4()), n, c, i, now, now))
        con.commit()
        return lists(con)
    counts = dict(con.execute("SELECT list_uid, count(*) FROM tasks WHERE status='open' AND deleted_at IS NULL GROUP BY 1"))
    return [{"uid": u, "name": n, "colour": c, "sort": s, "open": counts.get(u, 0)} for u, n, c, s in rows]


def save_list(con: sqlite3.Connection, body: Dict[str, Any]) -> List[Dict[str, Any]]:
    name = str(body.get("name") or "").strip()[:60]
    now = _now()
    if body.get("uid"):
        if body.get("delete"):
            con.execute("UPDATE task_lists SET deleted_at=?, updated_at=? WHERE uid=?", (now, now, body["uid"]))
            con.execute("UPDATE tasks SET list_uid=NULL, updated_at=? WHERE list_uid=?", (now, body["uid"]))
        else:
            con.execute("UPDATE task_lists SET name=COALESCE(?, name), colour=COALESCE(?, colour), updated_at=? WHERE uid=?",
                        (name or None, body.get("colour"), now, body["uid"]))
    else:
        if not name:
            raise ValueError("name the list")
        n = con.execute("SELECT COALESCE(max(sort),0)+1 FROM task_lists").fetchone()[0]
        con.execute("INSERT INTO task_lists (uid, name, colour, sort, created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,'desktop')",
                    (str(_ids.uuid4()), name, body.get("colour") or "#6b7a6f", n, now, now))
    con.commit()
    return lists(con)


def _list_uid(con: sqlite3.Connection, name: Optional[str]) -> Optional[str]:
    name = (name or "").strip()[:60].strip()        # as long as a list's name is kept, or it would never be found again
    if not name:
        return None
    ls = lists(con)
    hit = next((l for l in ls if l["name"].lower() == name.lower()), None) or \
        next((l for l in ls if l["name"].lower().startswith(name.lower())), None)
    return hit["uid"] if hit else save_list(con, {"name": name[:1].upper() + name[1:]}) and _list_uid(con, name)


# ------------------------------------------------------------------ tasks
COLS = ("uid", "title", "notes", "list_uid", "due", "due_time", "repeat", "priority", "status", "done_at", "subject_uid",
        "source", "reason", "attrs", "created_at", "updated_at")


def _row(r) -> Dict[str, Any]:
    d = dict(zip(COLS, r))
    d["attrs"] = json.loads(d["attrs"] or "{}")
    return d


def one(con: sqlite3.Connection, uid: str) -> Dict[str, Any]:
    r = con.execute("SELECT %s FROM tasks WHERE uid=? AND deleted_at IS NULL" % ", ".join(COLS), (uid,)).fetchone()
    if not r:
        raise KeyError(uid)
    return _row(r)


def add(con: sqlite3.Connection, body: Dict[str, Any], today: Optional[dt.date] = None) -> Dict[str, Any]:
    """A new task. `text` is parsed like quick add; explicit fields win over what the words say."""
    p = parse(body["text"], _today(con, today)) if body.get("text") else {}
    title = str(body.get("title") or p.get("title") or "").strip()[:300]
    if not title:
        raise ValueError("say what the task is")
    repeat = body.get("repeat", p.get("repeat"))
    due = _date(body.get("due", p.get("due")))
    if repeat:
        next_due(due or _today(con).isoformat(), repeat)     # checks the rule
        due = due or _today(con, today).isoformat()
    lu = body.get("list_uid") or _list_uid(con, p.get("list"))
    src = body.get("source") or "user"
    if src not in ("user", "system", "ai"):
        raise ValueError("source is user, system or ai")
    uid, now = str(_ids.uuid4()), _now()
    attrs = dict(body.get("attrs") or {})
    if body.get("steps"):
        attrs["steps"] = [{"text": str(s.get("text") if isinstance(s, dict) else s)[:200], "done": bool(isinstance(s, dict) and s.get("done"))}
                          for s in body["steps"]][:30]
    con.execute("INSERT INTO tasks (uid, title, notes, list_uid, due, due_time, repeat, priority, status, subject_uid, source, "
                "reason, attrs, created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,'open',?,?,?,?,?,?,'desktop')",
                (uid, title, (str(body.get("notes") or "")[:4000]) or None, lu, due, body.get("due_time", p.get("due_time")),
                 repeat, int(body.get("priority", p.get("priority", 0)) or 0), body.get("subject_uid"), src,
                 (str(body.get("reason") or "")[:600]) or None, json.dumps(attrs), now, now))
    con.commit()
    return one(con, uid)


def change(con: sqlite3.Connection, uid: str, body: Dict[str, Any]) -> Dict[str, Any]:
    t = one(con, uid)
    sets, vals = [], []
    for k in ("title", "notes", "list_uid", "due_time", "repeat", "reason"):
        if k in body:
            v = body[k]
            if k == "title" and not str(v or "").strip():
                raise ValueError("say what the task is")
            if k == "repeat" and v:
                next_due(t["due"] or _today(con).isoformat(), v)
            sets.append("%s=?" % k), vals.append(v or None)
    if "due" in body:
        sets.append("due=?"), vals.append(_date(body["due"]))
    if "priority" in body:
        sets.append("priority=?"), vals.append(max(0, min(3, int(body["priority"] or 0))))
    if "steps" in body:
        a = dict(t["attrs"], steps=[{"text": str(s.get("text"))[:200], "done": bool(s.get("done"))} for s in body["steps"]][:30])
        sets.append("attrs=?"), vals.append(json.dumps(a))
    if sets:
        con.execute("UPDATE tasks SET %s, updated_at=? WHERE uid=?" % ", ".join(sets), vals + [_now(), uid])
        con.commit()
    return one(con, uid)


def done(con: sqlite3.Connection, uid: str, undo: bool = False, today: Optional[dt.date] = None,
         body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Tick a task off. A repeating task comes back on its next date (that is a new row, so the history stays)."""
    t, now = one(con, uid), _now()
    if undo:
        con.execute("UPDATE tasks SET status='open', done_at=NULL, updated_at=? WHERE uid=?", (now, uid))
        nxt = t["attrs"].get("next_uid")
        if nxt:
            con.execute("UPDATE tasks SET deleted_at=?, updated_at=? WHERE uid=? AND status='open'", (now, now, nxt))
        con.commit()
        if t["status"] == "done":
            from . import certplan as _certplan
            _certplan.on_done(con, one(con, uid), undo=True)
        return {"task": one(con, uid), "next": None}
    if t["status"] == "done":          # ticked again (a phone sending what got through last time): nothing more to do
        nx = t["attrs"].get("next_uid")
        return {"task": t, "next": one(con, nx) if nx else None}
    con.execute("UPDATE tasks SET status='done', done_at=?, updated_at=? WHERE uid=?",
                (_counts.said_at(body or {}, t.get("created_at")), now, uid))
    nxt = None
    if t["repeat"]:
        base = t["due"] or _today(con, today).isoformat()
        # the day of the month it began on, unless it was moved since to a day that month has room for
        d0 = dt.date.fromisoformat(base)
        dom = t["attrs"].get("dom") if d0.day == calendar.monthrange(d0.year, d0.month)[1] else None
        dom = max(d0.day, int(dom or 0))
        nd = next_due(base, t["repeat"], dom)
        while nd < _today(con, today).isoformat():     # caught up after a missed spell: the next one is ahead
            nd = next_due(nd, t["repeat"], dom)
        steps = [dict(s, done=False) for s in t["attrs"].get("steps", [])]
        nxt = add(con, {"title": t["title"], "notes": t["notes"], "list_uid": t["list_uid"], "due": nd, "due_time": t["due_time"],
                        "repeat": t["repeat"], "priority": t["priority"], "subject_uid": t["subject_uid"], "source": t["source"],
                        "reason": t["reason"], "steps": steps,
                        "attrs": {"dom": dom} if t["repeat"] in ("monthly", "yearly") and dom > 28 else {}})
        con.execute("UPDATE tasks SET attrs=? WHERE uid=?", (json.dumps(dict(t["attrs"], next_uid=nxt["uid"])), uid))
    con.commit()
    if t["status"] != "done":
        # A finished to-do becomes a dated record in the farm diary; a certification plan's step may be done with it.
        from . import certplan as _certplan
        _certplan.on_done(con, one(con, uid), undo=False)
    return {"task": one(con, uid), "next": nxt}


def remove(con: sqlite3.Connection, uid: str) -> Dict[str, Any]:
    one(con, uid)
    now = _now()
    con.execute("UPDATE tasks SET deleted_at=?, updated_at=? WHERE uid=?", (now, now, uid))
    con.commit()
    return {"ok": True}


def listing(con: sqlite3.Connection, start: Optional[str] = None, end: Optional[str] = None, list_uid: str = "",
            done_too: bool = False, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Open tasks (and, if asked, those done in the range), with today's and overdue ones counted."""
    today_s = _today(con, today).isoformat()
    q = "SELECT %s FROM tasks WHERE deleted_at IS NULL" % ", ".join(COLS)
    a: List[Any] = []
    q += " AND (status='open'" + (" OR (status='done' AND substr(done_at,1,10) >= ?)" if done_too else "") + ")"
    if done_too:
        a.append(start or (dt.date.fromisoformat(today_s) - dt.timedelta(days=7)).isoformat())
    if list_uid:
        q += " AND list_uid=?"
        a.append(list_uid)
    if end:
        q += " AND (due IS NULL OR due <= ?)"
        a.append(end)
    rows = [_row(r) for r in con.execute(q + " ORDER BY due IS NULL, due, due_time IS NULL, due_time, priority DESC, created_at", a)]
    open_ = [t for t in rows if t["status"] == "open"]
    return {"tasks": rows, "today": today_s, "lists": lists(con),
            "counts": {"overdue": sum(1 for t in open_ if t["due"] and t["due"] < today_s),
                       "today": sum(1 for t in open_ if t["due"] == today_s),
                       "week": sum(1 for t in open_ if t["due"] and today_s <= t["due"] <= (dt.date.fromisoformat(today_s) + dt.timedelta(days=6)).isoformat()),
                       "someday": sum(1 for t in open_ if not t["due"]), "open": len(open_)}}


# ------------------------------------------------------------------ suggestions from the farm's own records
def _dismissed(con: sqlite3.Connection) -> set:
    r = con.execute("SELECT value FROM farm_meta WHERE key='task_dismissed'").fetchone()
    return set(json.loads(r[0]) if r else [])


def _taken(con: sqlite3.Connection) -> set:
    return {json.loads(a or "{}").get("key") for (a,) in con.execute("SELECT attrs FROM tasks WHERE source='system' AND attrs LIKE '%\"key\"%'")}


def suggestions(con: sqlite3.Connection, today: Optional[dt.date] = None) -> List[Dict[str, Any]]:
    today = _today(con, today)
    skip = _dismissed(con) | _taken(con)
    out: List[Dict[str, Any]] = []

    def put(key: str, title: str, due: Optional[str], reason: str, lst: str, prio: int = 1, subject: Optional[str] = None):
        if key not in skip:
            out.append({"key": key, "title": title, "due": due, "reason": reason, "list": lst, "priority": prio, "subject_uid": subject})

    # Accepted plan lines not yet planted.
    try:
        for uid, what, count, season, why, plant in con.execute(
                "SELECT uid, what, count, season, why, planting_uids FROM plan_items WHERE status='accepted' AND deleted_at IS NULL"):
            if plant and plant not in ("[]", "null"):
                continue
            put("plan:" + uid, "Plant %s%s" % ("%d × " % count if count and count > 1 else "", what or "the planned plants"),
                None, "From your accepted plan%s%s" % (" (%s)" % season if season else "", ": " + why if why else ""), "Planting", 1, uid)
    except sqlite3.OperationalError:
        pass
    # The forecast's advice, from the last forecast fetched (no fetch here).
    r = con.execute("SELECT value FROM farm_meta WHERE key='wx_fc'").fetchone()
    if r:
        try:
            from . import forecast as _fc
            for a in _fc.advice(con, json.loads(r[0]), today)[:4]:
                if a.get("tone") in ("rain", "heat", "dry", "wind"):
                    put("wx:%s:%s" % (today.isoformat(), a["what"][:40]), a["do"].split(". ")[0].rstrip(".") + ".",
                        today.isoformat(), a["what"], "Farm work", 2 if a["tone"] == "rain" else 1)
        except Exception:  # noqa: BLE001 - advice is a nicety
            pass
    # Before the coming rains, from the farm's own seasons.
    try:
        from . import seasons as _seasons
        for x in _seasons.suggestions(con, today):
            if (dt.date.fromisoformat(x["due"]) - today).days <= 60:
                put(x["key"], x["title"], x["due"], x["reason"], "Planting", 1)
    except Exception:  # noqa: BLE001 - a nicety
        pass
    # Certifications to renew within 90 days.
    for uid, name, exp in con.execute("SELECT uid, name, expires_on FROM certifications WHERE deleted_at IS NULL AND expires_on IS NOT NULL"):
        left = (dt.date.fromisoformat(exp) - today).days
        if 0 <= left <= 90:
            due = (dt.date.fromisoformat(exp) - dt.timedelta(days=30)).isoformat()
            put("cert:%s:%s" % (uid, exp), "Start renewing %s" % name, max(due, today.isoformat()),
                "It runs out on %s, in %d days." % (exp, left), "Certification", 2, uid)
    # Bills for farm inputs without a receipt (certifiers ask for them).
    try:
        n = con.execute("SELECT count(*) FROM expenses e WHERE e.deleted_at IS NULL AND e.kind='expense' AND e.day >= ? AND NOT EXISTS "
                        "(SELECT 1 FROM media m WHERE m.event_uid=e.uid AND m.deleted_at IS NULL)",
                        ((today - dt.timedelta(days=365)).isoformat(),)).fetchone()[0]
        if n >= 3:
            put("receipts:%s" % today.strftime("%Y-%m"), "Add receipts to %d bills" % n, None,
                "Bills from the last year have no receipt; certifiers ask to see them.", "Certification", 0)
    except sqlite3.OperationalError:
        pass
    return out


def take_suggestion(con: sqlite3.Connection, key: str, today: Optional[dt.date] = None) -> Dict[str, Any]:
    s = next((x for x in suggestions(con, today) if x["key"] == key), None)
    if not s:
        raise KeyError(key)
    return add(con, {"title": s["title"], "due": s["due"], "reason": s["reason"], "list_uid": _list_uid(con, s["list"]),
                     "priority": s["priority"], "subject_uid": s["subject_uid"], "source": "system", "attrs": {"key": key}})


def dismiss(con: sqlite3.Connection, key: str) -> Dict[str, Any]:
    d = _dismissed(con)
    d.add(str(key)[:200])
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('task_dismissed', ?)", (json.dumps(sorted(d)[-500:]),))
    con.commit()
    return {"ok": True}
