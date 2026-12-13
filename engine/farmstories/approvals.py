"""The owner's OK on what workers send: when it is turned on, a bill, a work day or a harvest sent from a worker's phone
(roles.py), or drafted by the farm assistant for a worker (in the app or on WhatsApp), waits here until the owner (or a
manager) approves it, and only then becomes a record. Sent back, it says why, and the worker's phone shows it so they
can do it again. A trusted worker's entries are saved straight away, as before.

farm_meta 'approvals': {"on": bool, "trusted": [device_uid…]} (WhatsApp people carry their own "trusted" flag).
held_entries: one row per entry waiting or decided:
  uid, what ("expenses" | "book:<kind>" | "draft"), body (JSON: the record as sent, or the assistant's draft),
  media (JSON list of files sent with it, kept in <media>/held/ until approved), device, by, at,
  state ("waiting" | "approved" | "sent_back"), reason, decided_at, decided_by, saved_as, error.

Approving saves the entry exactly as the phone would have (expenses.add, book.add, talk._save_one), photos too, as one
change the owner can undo like any other.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import uuid
from typing import Any, Callable, Dict, List, Optional

BOOK = ("work_days", "harvest_lots", "irrigation_runs", "compost_logs")
_UID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_NAME = re.compile(r"^[A-Za-z0-9 ._()-]{1,160}$")
KEEP_DAYS = 60   # decided entries are kept this long, so a worker's phone can see what was sent back


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def schema(con: sqlite3.Connection) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS held_entries (
      uid TEXT PRIMARY KEY, what TEXT NOT NULL, body TEXT NOT NULL, media TEXT NOT NULL DEFAULT '[]', device TEXT,
      by TEXT, at TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'waiting', reason TEXT, decided_at TEXT, decided_by TEXT,
      saved_as TEXT, error TEXT)""")


# ------------------------------------------------------------------ settings
def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='approvals'").fetchone()
    try:
        v = json.loads(r[0]) if r and r[0] else {}
    except ValueError:
        v = {}
    v = v if isinstance(v, dict) else {}
    return {"on": v.get("on") is True, "trusted": [str(x) for x in (v.get("trusted") or []) if isinstance(x, str)]}


def set_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    v = settings(con)
    if "on" in body:
        v["on"] = body.get("on") is True
    dev = str(body.get("device") or "")
    if dev and "trusted" in body:
        if not _UID.match(dev) and not re.match(r"^[0-9A-Za-z_.:-]{4,64}$", dev):
            raise ValueError("which device?")
        t = [x for x in v["trusted"] if x != dev]
        if body.get("trusted") is True:
            t.append(dev)
        v["trusted"] = t
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('approvals', ?)", (json.dumps(v),))
    con.commit()
    return state(con)


def needs_ok(con: sqlite3.Connection, role: str, device: str) -> bool:
    """Does an entry from this device wait for the owner? Only a worker's, when turned on, unless trusted."""
    if role != "worker":
        return False
    s = settings(con)
    return s["on"] and device not in s["trusted"]


# ------------------------------------------------------------------ holding
def _row(r: sqlite3.Row) -> Dict[str, Any]:
    d = dict(r)
    d["body"] = json.loads(d["body"] or "{}")
    d["media"] = [{k: v for k, v in m.items() if k != "file"} for m in json.loads(d["media"] or "[]")]
    return d


def _get(con: sqlite3.Connection, uid: str) -> Optional[Dict[str, Any]]:
    schema(con)
    con.row_factory = sqlite3.Row
    try:
        r = con.execute("SELECT * FROM held_entries WHERE uid=?", (uid,)).fetchone()
        return dict(r) if r else None
    finally:
        con.row_factory = None


def hold(con: sqlite3.Connection, what: str, body: Dict[str, Any], device: str, by: str) -> Dict[str, Any]:
    """Keep an entry for the owner's OK. Checked now, so a mistake is told to the worker at once."""
    from . import book as _book, expenses as _exp
    schema(con)
    if what == "expenses":
        _exp._clean({"currency": "INR", **body})
    elif what.startswith("book:"):
        kind = what[5:]
        if kind not in BOOK:
            raise ValueError("that can't wait for the owner's OK")
        _book.clean(kind, body)
    elif what != "draft":
        raise ValueError("that can't wait for the owner's OK")
    uid = str(body.get("uid") or "") if what != "draft" else ""
    if uid and not _UID.match(uid):
        raise ValueError("an entry's id is letters, numbers, - and _")
    uid = uid or uuid.uuid4().hex
    have = _get(con, uid)
    if have:                                   # a phone sending again what got through last time
        return {"held": True, "uid": uid, "state": have["state"]}
    con.execute("INSERT INTO held_entries (uid, what, body, device, by, at) VALUES (?,?,?,?,?,?)",
                (uid, what, json.dumps(body, ensure_ascii=False), device or None, (by or "")[:80] or None, _now()))
    con.commit()
    return {"held": True, "uid": uid, "state": "waiting",
            "message": "Sent to the owner for their OK. It becomes a record when they approve it."}


def hold_media(con: sqlite3.Connection, media_dir: str, uid: str, name: str, data: bytes,
               caption: Optional[str] = None, taken: Optional[str] = None) -> Dict[str, Any]:
    """A photo sent for an entry that is waiting: kept beside the farm's media until the entry is approved."""
    h = _get(con, uid)
    if not h or h["state"] != "waiting":
        raise KeyError(uid)
    if not data:
        raise ValueError("the file is empty")
    name = os.path.basename(name)
    if not _NAME.match(name):
        raise ValueError("a file name is letters, numbers, spaces and . _ - ( )")
    folder = os.path.join(media_dir, "held")
    os.makedirs(folder, exist_ok=True)
    file = "%s-%s" % (uid, name)
    with open(os.path.join(folder, file), "wb") as f:
        f.write(data)
    media = [m for m in json.loads(h["media"] or "[]") if m.get("name") != name]
    media.append({"name": name, "file": file, "caption": caption, "taken": taken})
    con.execute("UPDATE held_entries SET media=? WHERE uid=?", (json.dumps(media), uid))
    con.commit()
    return {"held": True, "uid": uid, "name": name}


def is_waiting(con: sqlite3.Connection, uid: str) -> bool:
    h = _get(con, uid)
    return bool(h and h["state"] == "waiting")


def hold_draft(con: sqlite3.Connection, d: Dict[str, Any], device: str, by: str) -> str:
    """The farm assistant's draft for a worker, held: returns its entry's uid."""
    keep = {k: v for k, v in d.items() if k not in ("state", "saved_as", "error")}
    return hold(con, "draft", keep, device, by)["uid"]


# ------------------------------------------------------------------ deciding
def approve(con: sqlite3.Connection, media_dir: str, uid: str, by: str = "") -> Dict[str, Any]:
    from . import book as _book, expenses as _exp, talk as _talk
    h = _get(con, uid)
    if not h:
        raise KeyError(uid)
    if h["state"] != "waiting":
        raise ValueError("this was already %s" % ("approved" if h["state"] == "approved" else "sent back"))
    body = json.loads(h["body"])
    media = json.loads(h["media"] or "[]")
    what = h["what"]
    if what == "expenses":
        saved = _exp.add(con, body)["uid"]
    elif what.startswith("book:"):
        saved = _book.add(con, what[5:], body, h["device"] or "")["uid"]
    else:
        workers = _book.listing(con, "workers")["rows"]
        saved = _talk._save_one(con, body, h["by"] or "", workers)
    for m in media:
        path = os.path.join(media_dir, "held", m["file"])
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            continue
        if what == "expenses":
            _exp.add_receipt(con, media_dir, saved, m["name"], data)
        elif what.startswith("book:"):
            _book.add_media(con, media_dir, what[5:], saved, m["name"], data, m.get("caption"), m.get("taken"))
        try:
            os.remove(path)
        except OSError:
            pass
    con.execute("UPDATE held_entries SET state='approved', decided_at=?, decided_by=?, saved_as=? WHERE uid=?",
                (_now(), (by or "")[:80] or None, saved, uid))
    con.commit()
    return state(con)


def send_back(con: sqlite3.Connection, media_dir: str, uid: str, reason: str, by: str = "") -> Dict[str, Any]:
    h = _get(con, uid)
    if not h:
        raise KeyError(uid)
    if h["state"] != "waiting":
        raise ValueError("this was already decided")
    reason = (reason or "").strip()[:300]
    if not reason:
        raise ValueError("say why, so it can be done again right")
    for m in json.loads(h["media"] or "[]"):
        try:
            os.remove(os.path.join(media_dir, "held", m["file"]))
        except OSError:
            pass
    con.execute("UPDATE held_entries SET state='sent_back', reason=?, decided_at=?, decided_by=?, media='[]' WHERE uid=?",
                (reason, _now(), (by or "")[:80] or None, uid))
    con.commit()
    return state(con)


def forget(con: sqlite3.Connection, uid: str, device: str) -> Dict[str, Any]:
    """A worker clears a sent-back entry from their phone's list once they have done it again."""
    h = _get(con, uid)
    if not h or h["state"] == "waiting" or (h["device"] or "") != device:
        raise KeyError(uid)
    con.execute("DELETE FROM held_entries WHERE uid=?", (uid,))
    con.commit()
    return mine(con, device)


# ------------------------------------------------------------------ reading
def _list(con: sqlite3.Connection, where: str, args: tuple) -> List[Dict[str, Any]]:
    schema(con)
    cut = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM held_entries WHERE (state='waiting' OR decided_at >= ?) AND %s "
                           "ORDER BY at DESC LIMIT 300" % where, (cut,) + args).fetchall()
    finally:
        con.row_factory = None
    out = [_row(r) for r in rows]
    for e in out:
        e["line"] = line(e, con)
    return out


def line(e: Dict[str, Any], con: Optional[sqlite3.Connection] = None) -> str:
    """The entry in a few words, for the owner's list and the worker's phone."""
    from . import talk as _talk
    b, what = e["body"], e["what"]
    if what == "draft":
        return _talk.summary(b, con)
    if what == "expenses":
        return "%s %s%s on %s" % ("Sold" if b.get("kind") == "sale" else "Spent", b.get("amount"),
                                  " for %s" % (b.get("what") or b.get("category")) if (b.get("what") or b.get("category")) else "",
                                  b.get("day") or "?")
    kind = what[5:]
    if kind == "work_days":
        return "Work: %s, %s day%s%s on %s" % (b.get("person") or "someone", b.get("days") or 1,
                                               "" if (b.get("days") or 1) == 1 else "s",
                                               ", %s" % b["task"] if b.get("task") else "", b.get("day") or "?")
    if kind == "harvest_lots":
        amt = "%s kg" % b["weight_kg"] if b.get("weight_kg") else "%s picked" % (b.get("count") or "?")
        return "Harvest: %s of %s on %s" % (amt, b.get("crop") or "?", b.get("day") or "?")
    return "%s on %s" % (kind.replace("_", " ").capitalize(), b.get("day") or "?")


def state(con: sqlite3.Connection) -> Dict[str, Any]:
    """For the owner: the settings, what waits, and what was decided lately."""
    items = _list(con, "1", ())
    return {**settings(con), "waiting": [e for e in items if e["state"] == "waiting"],
            "decided": [e for e in items if e["state"] != "waiting"][:50]}


def waiting_count(con: sqlite3.Connection) -> int:
    schema(con)
    return con.execute("SELECT count(*) FROM held_entries WHERE state='waiting'").fetchone()[0]


def mine(con: sqlite3.Connection, device: str) -> Dict[str, Any]:
    """For a worker's phone: its entries waiting, and those sent back with the reason."""
    items = _list(con, "device = ?", (device,))
    return {"on": settings(con)["on"], "waiting": [e for e in items if e["state"] == "waiting"],
            "sent_back": [e for e in items if e["state"] == "sent_back"],
            "approved": [e for e in items if e["state"] == "approved"][:20]}


# ------------------------------------------------------------------ routes
_BOOK_PATH = re.compile(r"^/book/(%s)$" % "|".join(BOOK))
_EXP_MEDIA = re.compile(r"^/expenses/([0-9A-Za-z_-]{8,64})/receipt\?name=([^&]{1,160})$")
_BOOK_MEDIA = re.compile(r"^/book/(%s)/([0-9A-Za-z_-]{8,64})/media\?name=([^&]{1,160})"
                         r"(?:&caption=([^&]{0,300}))?(?:&taken=([0-9T:-]{10,19}))?$" % "|".join(BOOK))


def intercept(sync: Any, h: Any, method: str) -> bool:
    """Before the usual routes: a worker's entry that needs the owner's OK is held instead of saved (and its photos
    kept with it). True when answered here."""
    from urllib.parse import unquote
    role = h._role()
    if role != "worker":
        return False
    dev = str(h.headers.get("X-Device") or "")
    path = h.path
    if method == "POST" and (path == "/expenses" or _BOOK_PATH.match(path)):
        if not sync.read(needs_ok, role, dev):
            return False
        body = h._json()
        if body is None:
            return True
        what = "expenses" if path == "/expenses" else "book:" + path[6:]
        try:
            h._send(200, sync.write(hold, what, body, dev, h._who_name()))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if method in ("PUT", "POST"):
        m = _EXP_MEDIA.match(path) or _BOOK_MEDIA.match(path)
        if not m:
            return False
        uid = m.group(1) if m.re is _EXP_MEDIA else m.group(2)
        if not sync.read(is_waiting, uid):
            return False
        raw = h._body(200 * 1024 * 1024)
        if raw is None:
            return True
        try:
            if m.re is _EXP_MEDIA:
                h._send(200, sync.write(hold_media, sync.media_dir, uid, unquote(m.group(2)), raw))
            else:
                h._send(200, sync.write(hold_media, sync.media_dir, uid, unquote(m.group(3)), raw,
                                        unquote(m.group(4)) if m.group(4) else None, m.group(5)))
        except KeyError:
            h._send(404, {"error": "no such entry"})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_get(sync: Any, h: Any, path: str) -> bool:
    if path == "/approvals/mine":
        h._send(200, sync.read(mine, str(h.headers.get("X-Device") or "")))
        return True
    if path == "/approvals":
        h._send(200, sync.read(state))
        return True
    return False


def handle_post(sync: Any, h: Any, path: str) -> bool:
    m = re.fullmatch(r"/approvals/([0-9A-Za-z_-]{8,64})/(approve|send-back|forget)", path)
    if path != "/approvals/settings" and not m:
        return False
    body = h._json()
    if body is None:
        return True
    try:
        if m and m.group(2) == "forget":
            h._send(200, sync.write(forget, m.group(1), str(h.headers.get("X-Device") or "")))
        elif h._role() == "worker":
            h._send(403, {"error": "Only the owner or a manager can do this."})
        elif path == "/approvals/settings":
            h._send(200, sync.write(set_settings, body))
        elif m.group(2) == "approve":
            h._send(200, sync.write(approve, sync.media_dir, m.group(1), h._who_name()))
        else:
            h._send(200, sync.write(send_back, sync.media_dir, m.group(1), str(body.get("reason") or ""), h._who_name()))
    except KeyError:
        h._send(404, {"error": "no such entry"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


HoldDraft = Callable[[Dict[str, Any]], str]
