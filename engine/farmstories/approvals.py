"""The owner's OK on what workers send: when it is turned on, a bill, a work day, a harvest or a new plant sent from a worker's phone
(roles.py), or drafted by the farm assistant for a worker (in the app or on WhatsApp), waits here until the owner (or a
manager) approves it, and only then becomes a record. Sent back, it says why, and the worker's phone shows it so they
can do it again. A trusted worker's entries are saved straight away, as before.

farm_meta 'approvals': {"on": bool, "trusted": [device_uid…]} (WhatsApp people carry their own "trusted" flag).
held_entries: one row per entry waiting or decided:
  uid, what ("expenses" | "book:<kind>" | "plant" | "draft"), body (JSON: the record as sent, or the assistant's draft),
  media (JSON list of files sent with it, kept in <media>/held/ until approved), device, by, at,
  state ("waiting" | "approved" | "sent_back"), reason, decided_at, decided_by, saved_as, error.

Approving saves the entry exactly as the phone would have (expenses.add, book.add, shapes.plant_here,
talk._save_one), photos too, as one change the owner can undo like any other.

A plant (15 Dec) comes in three parts, as the phone sends them: the plant with its GPS point (POST /sync/shapes), then
its first moment with the photo's name (POST /sync/events, subject_uid = the plant), then the photo itself
(PUT /sync/media/<uid>.<ext>). The moment waits inside the plant's entry (body "moments") and the photo beside it.

A change to a plant the farm has (PUT /plants/<uid>, what "plant_edit"; body {planting, name, set, changes}) is tried
when it comes, so a mistake is told at once and the owner reads what it was and what it becomes; nothing is kept of
the try. Approving makes the change. A worker's device changes a plant's own details only (PLANT_FIELDS): a layer or
native status belongs to the whole kind, and a kind's are the owner's to change.
"""
from __future__ import annotations

import datetime as dt
import json
import mimetypes
import os
import re
import sqlite3
import uuid
from typing import Any, Callable, Dict, List, Optional

BOOK = ("work_days", "harvest_lots", "irrigation_runs", "compost_logs")
_UID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_NAME = re.compile(r"^[A-Za-z0-9 ._()-]{1,160}$")
# What a worker may change of a plant
PLANT_FIELDS = ("kind", "nickname", "variety", "count", "planted_on", "source", "notes", "status", "health", "ended_on",
                "end_reason", "move")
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
    elif what == "plant":
        if not str(body.get("species") or "").strip():
            raise ValueError("what was planted?")
        if not all(isinstance(body.get(k), (int, float)) for k in ("lat", "lon")):
            raise ValueError("where was it planted?")
        body = {**body, "uid": body.get("planting_uid")}
        _try_plant(con, body, device)
    elif what != "draft":
        raise ValueError("that can't wait for the owner's OK")
    uid = str(body.get("uid") or "") if what != "draft" else ""
    if uid and not _UID.match(uid):
        raise ValueError("an entry's id is letters, numbers, - and _")
    uid = uid or uuid.uuid4().hex
    have = _get(con, uid)
    if have:                                   # a phone sending again what got through last time
        if what == "plant" and have["state"] == "waiting" and (have["device"] or "") == (device or ""):
            # the answer was lost, and the plant was put right on the phone since: it waits as it is now
            was = json.loads(have["body"])
            con.execute("UPDATE held_entries SET body=? WHERE uid=?",
                        (json.dumps({**body, **({"moments": was["moments"]} if was.get("moments") else {})}, ensure_ascii=False), uid))
            con.commit()
        return {"held": True, "uid": uid, "state": have["state"]}
    con.execute("INSERT INTO held_entries (uid, what, body, device, by, at) VALUES (?,?,?,?,?,?)",
                (uid, what, json.dumps(body, ensure_ascii=False), device or None, (by or "")[:80] or None, _now()))
    con.commit()
    return {"held": True, "uid": uid, "state": "waiting",
            "message": "Sent to the owner for their OK. It becomes a record when they approve it."}


def _try_plant(con: sqlite3.Connection, body: Dict[str, Any], device: str) -> None:
    """Plant it and take it back: what the farm would say no to is told to the worker now, not to the owner later."""
    from . import shapes as _shp
    con.commit()
    try:
        _shp.plant_here(con, {k: v for k, v in body.items() if k not in ("moments", "uid")}, device, commit=False)
    finally:
        con.rollback()


def hold_edit(con: sqlite3.Connection, planting: str, body: Dict[str, Any], device: str, by: str) -> Dict[str, Any]:
    """Keep a change to a plant for the owner's OK, with what it was and what it would become."""
    from . import plants as _pl
    schema(con)
    uid = str(body.get("edit_uid") or uuid.uuid4().hex)
    if not _UID.match(uid):
        raise ValueError("an entry's id is letters, numbers, - and _")
    have = _get(con, uid)
    if have:                                   # sent again: the answer was lost on the way
        return {"held": True, "uid": uid, "state": have["state"]}
    sets = {k: body[k] for k in PLANT_FIELDS if k in body}
    # A second change to the same plant before the owner answered: one entry with both, the later word standing (two
    # entries could be approved in the wrong order). It is a new entry, so an owner looking at the old one can't
    # approve what they haven't read.
    before = []
    for u, b in con.execute("SELECT uid, body FROM held_entries WHERE state='waiting' AND what='plant_edit' AND device IS ? "
                            "ORDER BY at DESC, rowid DESC", (device or None,)).fetchall():
        b = json.loads(b)
        if b.get("planting") == planting:
            before.append(u)
            old = b.get("set") or {}
            if sets.get("status") == "alive":
                old = {k: v for k, v in old.items() if k not in ("ended_on", "end_reason")}
            sets = {**old, **sets}
    r = con.execute("SELECT label, number, nickname FROM plantings WHERE uid=? AND deleted_at IS NULL", (planting,)).fetchone()
    if not r and "move" in sets and waiting_plant(con, planting):
        return _move_waiting(con, planting, sets["move"], device)
    if not r:
        raise KeyError(planting)
    name = _pl.name_of(r[0], r[1]) + (" “%s”" % r[2] if r[2] else "")
    con.commit()
    try:
        would = _pl.edit(con, planting, sets, device, commit=False)
    finally:
        con.rollback()                         # only tried
    con.executemany("DELETE FROM held_entries WHERE uid=?", [(u,) for u in before])
    if not would.get("changes"):               # put back as it was
        con.commit()
        return {"held": False, "uid": uid, "changed": [], "moves": "move" in sets}
    ended = (would["changes"].get("ended_on") or [None, None])[1]
    if ended and not sets.get("ended_on"):     # the day it was said, not the day the owner answers
        sets["ended_on"] = ended
    keep = {"uid": uid, "planting": planting, "name": name, "set": sets, "changes": would["changes"]}
    con.execute("INSERT INTO held_entries (uid, what, body, device, by, at) VALUES (?,?,?,?,?,?)",
                (uid, "plant_edit", json.dumps(keep, ensure_ascii=False), device or None, (by or "")[:80] or None, _now()))
    con.commit()
    return {"held": True, "uid": uid, "state": "waiting", "changed": would["changed"], "moves": "move" in sets,
            "message": "Sent to the owner for their OK. The plant changes when they approve it."}


def _move_waiting(con: sqlite3.Connection, planting: str, to: Any, device: str) -> Dict[str, Any]:
    """A new plant put in the wrong place and put right before the owner's OK: it waits with its new place. Only the
    phone that sent it may."""
    from . import plants as _pl
    h = _get(con, planting)
    if not h or (h["device"] or "") != (device or ""):
        raise KeyError(planting)
    lon, lat = _pl.lonlat(to)
    body = json.loads(h["body"])
    body.update(lon=lon, lat=lat, accuracy_m=to.get("accuracy_m"), how="gps" if to.get("how") == "gps" else "tapped")
    con.execute("UPDATE held_entries SET body=? WHERE uid=?", (json.dumps(body, ensure_ascii=False), planting))
    con.commit()
    return {"held": True, "uid": planting, "state": "waiting", "changed": ["place"], "moves": True,
            "message": "The plant waits for the owner's OK in its new place."}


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


def is_sent_back(con: sqlite3.Connection, uid: str) -> bool:
    h = _get(con, uid)
    return bool(h and h["state"] == "sent_back")


def hold_draft(con: sqlite3.Connection, d: Dict[str, Any], device: str, by: str) -> str:
    """The farm assistant's draft for a worker, held: returns its entry's uid."""
    keep = {k: v for k, v in d.items() if k not in ("state", "saved_as", "error")}
    return hold(con, "draft", keep, device, by)["uid"]


def waiting_plant(con: sqlite3.Connection, uid: str) -> bool:
    h = _get(con, uid)
    return bool(h and h["state"] == "waiting" and h["what"] == "plant")


def hold_moment(con: sqlite3.Connection, ev: Dict[str, Any]) -> None:
    """A moment about a plant that waits (its "when it was planted" photo): kept with the plant."""
    h = _get(con, str(ev.get("subject_uid") or ""))
    if not h or h["what"] != "plant":
        raise KeyError("no such plant")
    if h["state"] != "waiting":
        return
    body = json.loads(h["body"])
    moments = [m for m in body.get("moments") or [] if m.get("uid") != ev.get("uid")]
    moments.append({k: ev.get(k) for k in ("uid", "at", "kind", "notes", "subject_label", "lat", "lon", "accuracy_m", "media")})
    body["moments"] = moments
    con.execute("UPDATE held_entries SET body=? WHERE uid=?", (json.dumps(body, ensure_ascii=False), h["uid"]))
    con.commit()


def plant_for_media(con: sqlite3.Connection, muid: str, state: str = "waiting") -> Optional[str]:
    """The waiting (or sent back) plant a photo belongs to, by the photo's uid."""
    schema(con)
    for uid, body in con.execute("SELECT uid, body FROM held_entries WHERE state=? AND what='plant' "
                                 "AND body LIKE ?", (state, "%" + muid + "%")).fetchall():
        for m in json.loads(body).get("moments") or []:
            if any(str(x.get("uid")) == muid for x in m.get("media") or []):
                return uid
    return None


def _plant_moments(con: sqlite3.Connection, media_dir: str, planting: str, moments: List[Dict[str, Any]],
                   files: Dict[str, str], device: str) -> None:
    """The plant's moments, saved as the phone's sync would have, with their photos moved in from the held folder."""
    from .gpkg import geojson_to_wkb, make_blob
    from .sync import MEDIA_EXT, KINDS, UID_RE
    now = _now()
    for e in moments:
        uid = str(e.get("uid") or "")
        if not UID_RE.match(uid) or con.execute("SELECT 1 FROM events WHERE uid=?", (uid,)).fetchone():
            continue
        kind = e.get("kind") if e.get("kind") in KINDS else "observation"
        at = str(e.get("at") or now)[:40]
        lat, lon = e.get("lat"), e.get("lon")
        geom = None
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180:
            geom = make_blob(geojson_to_wkb({"type": "Point", "coordinates": [lon, lat]}), 4326)
        attrs: Dict[str, Any] = {"subject_label": e["subject_label"]} if e.get("subject_label") else {}
        if isinstance(e.get("accuracy_m"), (int, float)):
            attrs["gps_accuracy_m"] = round(float(e["accuracy_m"]), 1)
        con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, subject_uid, "
                    "notes, origin, attrs, geom) VALUES (?,?,?,?,?,?, 'planting', ?,?, 'manual', ?,?)",
                    (uid, now, now, device, at, kind, planting, (str(e.get("notes"))[:10000] if e.get("notes") else None),
                     json.dumps(attrs, ensure_ascii=False), geom))
        for m in e.get("media") or []:
            muid, ext = str(m.get("uid") or ""), str(m.get("ext") or "").lower().lstrip(".")
            name = "%s.%s" % (muid, ext)
            if not UID_RE.match(muid) or ext not in MEDIA_EXT:
                continue
            path = "%s/%s" % (os.path.basename(media_dir), name)
            if name not in files:   # not here yet: its line waits for it, so the phone can still send it
                con.execute("INSERT OR IGNORE INTO media (uid, created_at, updated_at, device_uid, event_uid, kind, path, "
                            "taken_at) VALUES (?,?,?,?,?,?,?,?)", (muid, now, now, device, uid, MEDIA_EXT[ext], path, at))
                continue
            src = os.path.join(media_dir, "held", files[name])
            try:
                with open(src, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            os.makedirs(media_dir, exist_ok=True)
            with open(os.path.join(media_dir, name), "wb") as f:
                f.write(data)
            import hashlib
            con.execute("INSERT OR IGNORE INTO media (uid, created_at, updated_at, device_uid, event_uid, kind, path, "
                        "taken_at, sha256) VALUES (?,?,?,?,?,?,?,?,?)",
                        (muid, now, now, device, uid, MEDIA_EXT[ext], path, at,
                         hashlib.sha256(data).hexdigest()))


# ------------------------------------------------------------------ deciding
_TABLES = {"expenses": "expenses", "plant": "plantings", **{"book:" + k: k for k in BOOK}}


def _bring_back(con: sqlite3.Connection, what: str, uid: str) -> Optional[str]:
    """Approved before and then undone: its records are there, marked removed. They come back as they were, with what
    came with them (the point, the photo, a new kind). Returns the record's uid, or None when it was never saved."""
    t = _TABLES.get(what)
    if not t or not con.execute("SELECT 1 FROM %s WHERE uid=? AND deleted_at IS NOT NULL" % t, (uid,)).fetchone():
        return None
    now = _now()
    con.execute("UPDATE %s SET deleted_at=NULL, updated_at=? WHERE uid=?" % t, (now, uid))
    key = con.execute("SELECT action_key FROM change_rows WHERE tbl=? AND k=? AND op='i' ORDER BY id LIMIT 1", (t, uid)).fetchone()
    for tbl, k in con.execute("SELECT DISTINCT tbl, k FROM change_rows WHERE action_key=? AND op='i'", (key[0],)).fetchall() if key else []:
        cols = {c[1] for c in con.execute('PRAGMA table_info("%s")' % tbl)}
        if {"uid", "deleted_at", "updated_at"} <= cols:
            con.execute('UPDATE "%s" SET deleted_at=NULL, updated_at=? WHERE uid=? AND deleted_at IS NOT NULL' % tbl, (now, k))
    return uid


def _sweep(con: sqlite3.Connection, media_dir: str) -> None:
    """The photos of decided entries stay in the held folder as long as the entry is listed, so an Undo has them again;
    after that they go. Never one whose entry still waits, or was decided lately."""
    folder = os.path.join(media_dir, "held")
    old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=KEEP_DAYS)
    keep = tuple(r[0] + "-" for r in con.execute("SELECT uid FROM held_entries WHERE state='waiting' OR decided_at >= ?",
                                                 (old.strftime("%Y-%m-%dT%H:%M:%SZ"),)))
    try:
        for name in os.listdir(folder):
            path = os.path.join(folder, name)
            if not name.startswith(keep) and os.path.getmtime(path) < old.timestamp():
                os.remove(path)
    except OSError:   # no folder yet, or a file in use: the next decision looks again
        pass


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
    back = _bring_back(con, what, uid)
    if back:
        saved = back
    elif what == "expenses":
        saved = _exp.add(con, body)["uid"]
    elif what == "plant":
        from . import shapes as _shp
        p = {k: v for k, v in body.items() if k not in ("moments", "uid")}
        for k in ("support_uid", "mother_uid"):   # the tree it climbs may have gone while it waited: the plant stands
            if p.get(k) and not con.execute("SELECT 1 FROM plantings WHERE uid=? AND deleted_at IS NULL", (p[k],)).fetchone():
                p[k] = None
        saved = _shp.plant_here(con, p, h["device"] or "", commit=False)["planting_uid"]
        _plant_moments(con, media_dir, saved, body.get("moments") or [],
                       {m["name"]: m["file"] for m in media}, h["device"] or "")
        media = []   # copied in with their moments
    elif what == "plant_edit":
        from . import plants as _pl
        try:
            saved = _pl.edit(con, body["planting"], body["set"], h["device"] or "", commit=False)["uid"]
        except KeyError:
            raise ValueError("that plant is no longer on the farm: send this back instead")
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
    con.execute("UPDATE held_entries SET state='approved', decided_at=?, decided_by=?, saved_as=? WHERE uid=?",
                (_now(), (by or "")[:80] or None, saved, uid))
    con.commit()
    _sweep(con, media_dir)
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
    con.execute("UPDATE held_entries SET state='sent_back', reason=?, decided_at=?, decided_by=?, media='[]' WHERE uid=?",
                (reason, _now(), (by or "")[:80] or None, uid))
    con.commit()
    _sweep(con, media_dir)
    return state(con)


def decline(con: sqlite3.Connection, media_dir: str, uid: str, reason: str = "", by: str = "") -> Dict[str, Any]:
    """Discard an entry: not wanted at all, so a reason is optional. Kept as one sent back, so a phone of any age takes it
    off its waiting list and says why."""
    reason = (reason or "").strip()
    return send_back(con, media_dir, uid, "Declined: %s" % reason if reason else "Declined. Nothing to do again.", by)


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


_WORDS = {"planted_on": "planted on", "ended_on": "ended on", "end_reason": "why it ended", "source": "came from",
          "notes": "note", "count": "how many"}


def _said(k: str, v: List[Any]) -> str:
    """One change in words: "variety Panniyur 1 (was Karimunda)"."""
    def cut(x: Any) -> str:
        s = str(x)
        return s if len(s) <= 120 else s[:119] + "…"
    was, now = v
    word = _WORDS.get(k, k.replace("_", " "))
    if now in (None, ""):
        return "%s taken away (was %s)" % (word, cut(was))
    return "%s %s" % (word, cut(now)) + (" (was %s)" % cut(was) if was not in (None, "") else "")


def _day(d: Optional[str]) -> str:
    """2026-12-16 as people say it: 16 Dec 2026."""
    try:
        x = dt.date.fromisoformat(str(d)[:10])
    except ValueError:
        return d or "?"
    return "%d %s" % (x.day, x.strftime("%b %Y"))


def line(e: Dict[str, Any], con: Optional[sqlite3.Connection] = None) -> str:
    """The entry in a few words, for the owner's list and the worker's phone."""
    from . import talk as _talk
    b, what = e["body"], e["what"]
    if what == "draft":
        return _talk.summary(b, con)
    if what == "expenses":
        return "%s %s%s on %s" % ("Sold" if b.get("kind") == "sale" else "Spent", b.get("amount"),
                                  " for %s" % (b.get("what") or b.get("category")) if (b.get("what") or b.get("category")) else "",
                                  _day(b.get("day")))
    if what == "plant":
        n = b.get("count") or 1
        photos = sum(len(m.get("media") or []) for m in b.get("moments") or [])
        return "Plant: %s%s%s%s, planted %s" % (b.get("species") or "?", " (%s)" % b["variety"] if b.get("variety") else "",
                                                " × %s" % n if n != 1 else "",
                                                " “%s”" % b["nickname"] if b.get("nickname") else "",
                                                _day(b.get("planted_on"))) + (", with a photo" if photos == 1 else
                                                                                ", with %d photos" % photos if photos else "")
    if what == "plant_edit":
        return "Change %s: %s" % (b.get("name") or "a plant", "; ".join(_said(k, v) for k, v in (b.get("changes") or {}).items()
                                                                       if not (k == "label" and "kind" in b["changes"])))
    kind = what[5:]
    if kind == "work_days":
        return "Work: %s, %s day%s%s on %s" % (b.get("person") or "someone", b.get("days") or 1,
                                               "" if (b.get("days") or 1) == 1 else "s",
                                               ", %s" % b["task"] if b.get("task") else "", _day(b.get("day")))
    if kind == "harvest_lots":
        amt = "%s kg" % b["weight_kg"] if b.get("weight_kg") else "%s picked" % (b.get("count") or "?")
        return "Harvest: %s of %s on %s" % (amt, b.get("crop") or "?", _day(b.get("day")))
    return "%s on %s" % (kind.replace("_", " ").capitalize(), _day(b.get("day")))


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
    dev = str(h.headers.get("X-Device") or "")
    path = h.path
    # What belongs to an entry that waits stays with it, also when the phone has become a manager's since
    if method == "POST" and path == "/sync/events" and (sync.read(_has_held_plant, dev) or sync.read(needs_ok, role, dev)):
        return _events(sync, h, sync.read(needs_ok, role, dev), dev)
    if method == "PUT" and path.startswith("/sync/media/"):
        name = unquote(path[len("/sync/media/"):])
        if not re.fullmatch(r"[A-Za-z0-9-]{8,64}\.[a-z0-9]{2,5}", name):
            return False
        held = sync.read(plant_for_media, name.split(".")[0])
        if not held and not sync.read(plant_for_media, name.split(".")[0], "sent_back"):
            return False
        raw = h._body(200 * 1024 * 1024)
        if raw is None:
            return True
        if not held:
            h._send(200, {"dropped": True})      # its plant was sent back: nothing to keep it for, and nothing to send again
            return True
        try:
            h._send(200, sync.write(hold_media, sync.media_dir, held, name, raw))
        except (KeyError, ValueError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    if method in ("PUT", "POST"):
        m = _EXP_MEDIA.match(path) or _BOOK_MEDIA.match(path)
        if m:
            return _photo(sync, h, m)
    if role != "worker":
        return False
    if method == "POST" and path == "/sync/shapes" and sync.read(needs_ok, role, dev):
        return _shapes(sync, h, dev)
    m = re.fullmatch(r"/plants/([0-9A-Za-z_-]{8,64})", path) if method == "PUT" else None
    if m:
        return _edit(sync, h, m.group(1), dev)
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
    return False


def _photo(sync: Any, h: Any, m: Any) -> bool:
    """The photo of a bill, harvest or work day that waits: kept with it. One sent back needs it no more."""
    from urllib.parse import unquote
    receipt = m.re is _EXP_MEDIA
    uid = m.group(1) if receipt else m.group(2)
    waits = sync.read(is_waiting, uid)
    if not waits and not sync.read(is_sent_back, uid):
        return False
    raw = h._body(200 * 1024 * 1024)
    if raw is None:
        return True
    if not waits:
        h._send(200, {"dropped": True})
        return True
    try:
        if receipt:
            h._send(200, sync.write(hold_media, sync.media_dir, uid, unquote(m.group(2)), raw))
        else:
            h._send(200, sync.write(hold_media, sync.media_dir, uid, unquote(m.group(3)), raw,
                                    unquote(m.group(4)) if m.group(4) else None, m.group(5)))
    except KeyError:
        h._send(404, {"error": "no such entry"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def _edit(sync: Any, h: Any, planting: str, dev: str) -> bool:
    """A worker's change to a plant: held, or made at once for a trusted one; its own details only either way."""
    from . import plants as _pl
    body = h._json()
    if body is None:
        return True
    try:
        if sync.read(needs_ok, "worker", dev) or sync.read(waiting_plant, planting):
            h._send(200, sync.write(hold_edit, planting, body, dev[:64], h._who_name()))
        else:
            h._send(200, sync.write(_pl.edit, planting, {k: body[k] for k in PLANT_FIELDS if k in body}, dev[:64]))
    except KeyError:
        h._send(404, {"error": "this plant isn't on the farm any more"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def _has_held_plant(con: sqlite3.Connection, device: str) -> bool:
    schema(con)
    return bool(con.execute("SELECT 1 FROM held_entries WHERE state IN ('waiting', 'sent_back') AND what='plant' AND device=? "
                            "LIMIT 1", (device,)).fetchone())


def _held_plant(con: sqlite3.Connection, uid: str) -> bool:
    h = _get(con, uid)
    return bool(h and h["state"] in ("waiting", "sent_back") and h["what"] == "plant")


def _died(sync: Any, h: Any, e: Dict[str, Any], dev: str) -> Dict[str, Any]:
    """A worker logs that a plant died: that is a change to the plant, so it waits for the owner like the same change made
    on the plant's page. What they saw (the note, the photo) goes into its story now."""
    from . import counts as _c
    day = _c.local_day(str(e.get("at") or _now()), sync.read(_c.tz_minutes))
    sets = {"edit_uid": str(e.get("uid") or ""), "status": "dead", "ended_on": day, **({"end_reason": str(e["notes"])[:300]} if e.get("notes") else {})}
    try:
        sync.write(hold_edit, str(e["subject_uid"]), sets, dev[:64], h._who_name())
    except (KeyError, ValueError):
        return e
    return {**e, "kind": "observation", "notes": "Looks dead" + (": %s" % e["notes"] if e.get("notes") else "")}


def _shapes(sync: Any, h: Any, dev: str) -> bool:
    """A worker's map batch: new plants wait for the owner; points, lines and areas are saved as before."""
    from . import shapes as _shp
    body = h._json()
    if body is None:
        return True
    device = str(body.get("device_uid") or dev)[:64]
    held: List[str] = []
    bad: Dict[str, str] = {}
    rest: List[Any] = []
    for p in body.get("plants") or []:
        puid = str((p or {}).get("planting_uid") or "")
        if not _UID.match(puid) or sync.read(lambda con: con.execute(
                "SELECT 1 FROM plantings WHERE uid=?", (puid,)).fetchone()):
            rest.append(p)    # sent before (or before approvals were on): as the phone expects
            continue
        try:
            sync.write(hold, "plant", p, device, h._who_name())
            held.append(puid)
        except ValueError as ex:
            bad[puid] = str(ex)
    try:
        r = sync.write(_shp.take_batch, {**body, "plants": rest}, device)
    except (ValueError, KeyError, TypeError) as ex:
        h._send(400, {"error": str(ex)})
        return True
    h._send(200, {"accepted": r["accepted"] + held, "refused": {**r["refused"], **bad}, "held": held})
    return True


def _events(sync: Any, h: Any, ask: bool, dev: str) -> bool:
    """Moments sent with a plant that waits go into its entry; the rest are saved as before."""
    from .sync import SyncError
    body = h._json()
    if body is None:
        return True
    events = body.get("events") if isinstance(body, dict) else None
    if not isinstance(events, list):
        h._send(400, {"error": "events must be a list"})
        return True
    kept, rest = [], []
    for e in events:
        su = str((e or {}).get("subject_uid") or "")
        if su and sync.read(_held_plant, su):
            sync.write(hold_moment, e)       # (dropped, when its plant was sent back)
            kept.append(str(e.get("uid")))
        elif ask and su and e.get("kind") == "died" and sync.read(lambda con: con.execute(
                "SELECT 1 FROM plantings WHERE uid=? AND status='alive' AND deleted_at IS NULL", (su,)).fetchone()):
            rest.append(_died(sync, h, e, dev))
        else:
            rest.append(e)
    try:
        r = sync.merge_events({**body, "events": rest}) if rest else {"accepted": [], "need_media": []}
    except (SyncError, ValueError) as ex:
        h._send(400, {"error": str(ex)})
        return True
    h._send(200, {**r, "accepted": r["accepted"] + kept})
    return True


def handle_get(sync: Any, h: Any, path: str) -> bool:
    if path == "/approvals/mine":
        h._send(200, sync.read(mine, str(h.headers.get("X-Device") or "")))
        return True
    if path == "/approvals":
        h._send(200, sync.read(state))
        return True
    m = re.fullmatch(r"/approvals/([0-9A-Za-z_-]{8,64})/photo/([^/]{1,400})", path)
    if m:                                      # a photo of an entry that waits, for the owner to look at before deciding
        from urllib.parse import unquote
        if h._role() == "worker":
            h._send(403, {"error": "Only the owner or a manager can do this."})
            return True
        e = sync.read(_get, m.group(1))
        name = unquote(m.group(2))
        file = next((x.get("file") for x in json.loads((e or {}).get("media") or "[]") if x.get("name") == name), None)
        full = os.path.join(sync.media_dir, "held", os.path.basename(file)) if file else ""
        if not full or not os.path.isfile(full):
            h._send(404, {"error": "no such photo"})
        else:
            h._send_file(full, mimetypes.guess_type(full)[0] or "application/octet-stream")
        return True
    return False


def handle_post(sync: Any, h: Any, path: str) -> bool:
    m = re.fullmatch(r"/approvals/([0-9A-Za-z_-]{8,64})/(approve|send-back|decline|forget)", path)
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
        elif m.group(2) == "decline":
            h._send(200, sync.write(decline, sync.media_dir, m.group(1), str(body.get("reason") or ""), h._who_name()))
        else:
            h._send(200, sync.write(send_back, sync.media_dir, m.group(1), str(body.get("reason") or ""), h._who_name()))
    except KeyError:
        h._send(404, {"error": "no such entry"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


HoldDraft = Callable[[Dict[str, Any]], str]
