"""Undo for the whole app: every change a person makes can be put back, and put back again.

How it works
- While the server answers a request that saves something (POST, PUT, DELETE), each connection it opens gets
  TEMP triggers on every farm table with a uid (and on the settings in farm_meta), each table's when it is first
  written to (Recorded). They copy each row a statement
  changes, as it was before and after, into `change_rows`, under one key for the whole request. TEMP triggers live
  only in that connection: QGIS, the phone's own copy and background imports never see them, and nothing is
  logged for them. Nothing is added to the file's own schema except the two log tables.
- When the request is done its rows become one "action" in `change_actions`, with a label people can read
  ("Changed plant “Mango 3”: status, notes").
- Undo puts every row of an action back as it was before (a row that was added is marked deleted, as every delete
  in the app is). It is itself an action, so redo is undo of the undo. An action can't be undone when one of its rows
  has been changed again since: the later change must be undone first, so nothing is lost silently.

Values are stored as JSON; blobs (map geometry) as "\\u0001b:" + hex. Settings that hold secrets are never logged.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

from . import ids as _ids

BLOB = "\x01b:"
SKIP = {"change_actions", "change_rows", "import_runs", "phone_came"}
# farm_meta keys never logged: secrets, and what the app keeps for itself (caches, sync marks, problems).
META_SKIP = ("%password%", "%secret%", "%token%", "%synced%", "%problem%", "%status%", "%checked%", "%_state",
             "wx_now", "wx_fc", "wx_history", "land_total_ha", "inspection_alerts", "solar_imports", "schema_version", "sync_code", "computer_code", "station_upload_key", "station_upload_made", "station_uploader",
             "vault", "app", "created_at", "created_by_device", "guide_changes", "soil_estimate", "length_unit",
             "control_timers", "control_log", "pretend_states", "control_schedule_runs")   # switching is not undone: the switch has moved
KEEP_ACTIONS = 2000
NOUN = {
    "plantings": "plant", "spots": "map point", "areas": "area", "lines": "line", "events": "moment", "media": "photo",
    "tasks": "task", "task_lists": "task list", "journal": "journal entry", "journal_items": "journal item",
    "expenses": "expense", "harvest_lots": "harvest", "stock_items": "stock item", "stock_moves": "stock movement",
    "animal_groups": "animal group", "animal_events": "animal note", "compost_batches": "compost heap",
    "compost_logs": "compost note", "docs": "paper", "plan_items": "plan item", "water_links": "water link",
    "irrigation_runs": "watering", "work_days": "work day", "workers": "worker", "certifications": "certification",
    "cert_items": "certification step", "soil_tests": "soil test", "water_tests": "water test", "fertility_inputs": "feeding of the soil", "species": "kind", "layer_defs": "map fields",
    "assets": "thing", "budgets": "budget", "nursery_batches": "nursery batch", "farm_meta": "setting",
    "readings": "reading", "land_parcels": "land parcel", "sources": "source", "shape_versions": "map history",
}
QUIET = {"shape_versions", "media", "farm_meta"}  # named in a label only when nothing else changed
# What a new plant brings along (its map point, a new kind, its "planted" moment): the plant names the change, not these.
SIDE = {"spots", "species", "events"}
NOT_FIELDS = {"updated_at", "device_uid", "created_at", "fid"}


class Conflict(ValueError):
    """The action can't be undone (or redone) as things stand."""


# ------------------------------------------------------------------ the tables, and the triggers that watch them
def schema(con: sqlite3.Connection) -> None:
    con.executescript("""
      CREATE TABLE IF NOT EXISTS change_actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL UNIQUE, at TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'do', undoes INTEGER, undone_by INTEGER,
        device TEXT, route TEXT, label TEXT, n_rows INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS change_rows (
        id INTEGER PRIMARY KEY AUTOINCREMENT, action_key TEXT NOT NULL, tbl TEXT NOT NULL, k TEXT NOT NULL,
        op TEXT NOT NULL, before TEXT, after TEXT);
      CREATE INDEX IF NOT EXISTS ix_change_rows_action ON change_rows(action_key);
      CREATE INDEX IF NOT EXISTS ix_change_rows_row ON change_rows(tbl, k, id);
    """)


Watched = Dict[str, Tuple[str, List[str], bool, bool]]  # table -> (key column, columns, has deleted_at, has updated_at)


def watch(con: sqlite3.Connection) -> Watched:
    out: Watched = {}
    for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        if t in SKIP or t.startswith(("gpkg", "rtree_", "sqlite_")):
            continue
        cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % t)]
        key = "uid" if "uid" in cols else ("key" if t == "farm_meta" else None)
        if key:
            out[t] = (key, cols, "deleted_at" in cols, "updated_at" in cols)
    return out


def _q(name: str) -> str:
    return '"%s"' % name.replace('"', '""')


def row_expr(cols: List[str], pre: str = "") -> str:
    """The row as JSON text, the same way in the triggers (pre = OLD./NEW.) and when reading it now (pre = '')."""
    enc = lambda c: "CASE WHEN typeof(%s%s)='blob' THEN char(1)||'b:'||hex(%s%s) ELSE %s%s END" % ((pre, _q(c)) * 3)
    return "json_object(%s)" % ",".join("'%s',%s" % (c.replace("'", "''"), enc(c)) for c in cols)


def trigger_sql(w: Watched) -> Dict[str, List[str]]:
    """The statements that make each table's three triggers."""
    out: Dict[str, List[str]] = {}
    for t, (key, cols, _d, _u) in w.items():
        sql = out[t] = []
        guard = {"NEW": "", "OLD": ""}
        if t == "farm_meta":
            for side in guard:
                guard[side] = " AND " + " AND ".join(
                    ("%s.\"key\" NOT LIKE '%s'" % (side, p)) if "%" in p else ("%s.\"key\" <> '%s'" % (side, p)) for p in META_SKIP)
        old, new = row_expr(cols, "OLD."), row_expr(cols, "NEW.")
        ins = ("INSERT INTO change_rows (action_key, tbl, k, op, before, after) SELECT action, '%s', %%s, '%%s', %%s, %%s "
               "FROM change_now LIMIT 1;" % t)
        sql.append("CREATE TEMP TRIGGER IF NOT EXISTS fsu_%s_i AFTER INSERT ON %s WHEN EXISTS (SELECT 1 FROM change_now)%s "
                   "BEGIN %s END;" % (t, _q(t), guard["NEW"], ins % ("NEW.%s" % _q(key), "i", "NULL", new)))
        sql.append("CREATE TEMP TRIGGER IF NOT EXISTS fsu_%s_u AFTER UPDATE ON %s WHEN EXISTS (SELECT 1 FROM change_now)%s "
                   "AND %s IS NOT %s BEGIN %s END;" % (t, _q(t), guard["NEW"], old, new,
                                                       ins % ("NEW.%s" % _q(key), "u", old, new)))
        sql.append("CREATE TEMP TRIGGER IF NOT EXISTS fsu_%s_d AFTER DELETE ON %s WHEN EXISTS (SELECT 1 FROM change_now)%s "
                   "BEGIN %s END;" % (t, _q(t), guard["OLD"], ins % ("OLD.%s" % _q(key), "d", old, "NULL")))
    return out


class _Cursor(sqlite3.Cursor):
    def execute(self, sql: str, *a: Any) -> Any:
        return self.connection.watched(super().execute, sql, *a)

    def executemany(self, sql: str, rows: Any) -> Any:
        # a list: after a rollback SQLite may refuse it only once the first row is taken, and it is run again from the start
        return self.connection.watched(super().executemany, sql, list(rows))

    def executescript(self, sql: str) -> Any:
        self.connection.watch_all()   # a script refused half way can't be started again
        return super().executescript(sql)


class Recorded(sqlite3.Connection):
    """A saving request's connection. A table gets its triggers when it is first written to: making them for every
    table, on every connection, took longer than the save itself. SQLite asks (the authorizer) as it prepares each
    statement; one that would write to a table without its triggers is refused before it does anything, the triggers
    are made, and it is run again. So no write can slip past unrecorded, whichever code makes it."""

    _todo: Dict[str, List[str]] = {}   # the tables without triggers yet
    _new: Dict[str, List[str]] = {}    # those made inside a transaction: a rollback takes them away again
    _need: List[str] = []

    def record(self, sql: Dict[str, List[str]]) -> None:
        self._todo, self._new, self._need = dict(sql), {}, []
        self.set_authorizer(self._ask)

    def _ask(self, action: int, table: Optional[str], _col: Optional[str], db: Optional[str], _by: Optional[str]) -> int:
        if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE) and table in self._todo and db == "main":
            self._need.append(table)
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def _unsure(self) -> None:
        self._todo.update(self._new)   # asked for again at the next write (CREATE ... IF NOT EXISTS)
        self._new = {}

    def _make(self, tables: List[str]) -> None:
        for t in tables:
            sql = self._todo.pop(t, None)
            for x in sql or ():
                sqlite3.Cursor(self).execute(x)
            if sql and self.in_transaction:
                self._new[t] = sql

    def watch_all(self) -> None:
        self._make(list(self._todo))

    def watched(self, run: Any, sql: str, *a: Any) -> Any:
        if self._new and not self.in_transaction:
            self._unsure()
        while True:
            self._need = []
            try:
                out = run(sql, *a)
                break
            except sqlite3.DatabaseError:
                if not self._need:
                    raise
            self._make(self._need)
        if self._new and sql.lstrip()[:8].upper() == "ROLLBACK":   # to a savepoint
            self._unsure()
        return out

    def cursor(self, factory: Any = _Cursor) -> Any:
        return super().cursor(factory)

    def execute(self, *a: Any) -> Any:          # sqlite3's own go past the cursor's
        return self.cursor().execute(*a)

    def executemany(self, *a: Any) -> Any:
        return self.cursor().executemany(*a)

    def executescript(self, *a: Any) -> Any:
        return self.cursor().executescript(*a)


# ------------------------------------------------------------------ one request = one action
_local = threading.local()


def start(device: str, route: str, kind: str = "do", undoes: Optional[int] = None, label: Optional[str] = None) -> str:
    """Begin recording for this thread (one request). Returns its key."""
    _local.ctx = {"key": _ids.uuid4().hex, "device": device or None, "route": route, "kind": kind, "undoes": undoes,
                  "label": label, "done": None}
    return _local.ctx["key"]


def stop() -> None:
    _local.ctx = None


def current() -> Optional[Dict[str, Any]]:
    return getattr(_local, "ctx", None)


def arm(con: sqlite3.Connection, sql: Dict[str, List[str]]) -> None:
    """Called for each connection a saving request opens: its changes are recorded under the request's key."""
    ctx = current()
    if not ctx:
        return
    con.execute("CREATE TEMP TABLE IF NOT EXISTS change_now (action TEXT NOT NULL)")
    con.execute("DELETE FROM change_now")
    con.execute("INSERT INTO change_now VALUES (?)", (ctx["key"],))
    con.commit()  # only the TEMP table changed: the farm file itself is not touched
    if isinstance(con, Recorded):
        con.record(sql)   # each table's triggers when it is first written to
    else:
        for x in (x for xs in sql.values() for x in xs):
            con.execute(x)


def finish(con: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    """Turns this request's recorded rows into one action (none if nothing changed). Safe to call twice."""
    ctx = current()
    if not ctx:
        return None
    if ctx["done"] is not None:
        return ctx["done"] or None
    rows = con.execute("SELECT tbl, k, op, before, after FROM change_rows WHERE action_key=? ORDER BY id",
                       (ctx["key"],)).fetchall()
    if not rows:
        ctx["done"] = {}
        return None
    label = ctx["label"] or describe([tuple(r) for r in rows])
    now = _now()
    cur = con.execute("INSERT INTO change_actions (key, at, kind, undoes, device, route, label, n_rows) "
                      "VALUES (?,?,?,?,?,?,?,?)", (ctx["key"], now, ctx["kind"], ctx["undoes"], ctx["device"],
                                                     ctx["route"], label, len(rows)))
    aid = cur.lastrowid
    if ctx["undoes"]:
        con.execute("UPDATE change_actions SET undone_by=? WHERE id=?", (aid, ctx["undoes"]))
    if aid % 100 == 0:
        _prune(con)
    con.commit()
    ctx["done"] = {"id": aid, "label": label, "kind": ctx["kind"]}
    return ctx["done"]


def _prune(con: sqlite3.Connection) -> None:
    edge = con.execute("SELECT id FROM change_actions ORDER BY id DESC LIMIT 1 OFFSET ?", (KEEP_ACTIONS,)).fetchone()
    if edge:
        con.execute("DELETE FROM change_rows WHERE action_key IN (SELECT key FROM change_actions WHERE id<=?)", (edge[0],))
        con.execute("DELETE FROM change_actions WHERE id<=?", (edge[0],))


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ labels people can read
def _name(t: str, row: Dict[str, Any]) -> Optional[str]:
    if t == "farm_meta":
        return str(row.get("key") or "").replace("_", " ") or None
    if t == "events":
        what = str(row.get("kind") or "moment").replace("_", " ")
        a = _attrs(row)
        on = a.get("subject_label") or a.get("name")
        return "%s%s" % (what, (" for %s" % on) if on and what != "named" else "")
    if t == "plantings" and not row.get("nickname") and row.get("label") and row.get("number"):
        return "%s #%s" % (row["label"], row["number"])  # "Silver Oak #14", not just "Silver Oak"
    for k in ("nickname", "name", "label", "title", "what", "text", "crop", "person", "task", "kind", "key"):
        v = row.get(k)
        if v not in (None, ""):
            s = str(v).strip().replace("\n", " ")
            return s if len(s) <= 48 else s[:46] + "…"
    return None


# Settings with words of their own in the undo list.
SETTING_LABEL = {"boards": "Arranged the dashboard or a report", "farm_about": "Changed the farm's write-up",
                 "control_schedules": "Changed the watering schedules"}


# Bookkeeping, not content: an undo stamps the time and computer afresh, so an older change can still be undone after
# a later one was.
STAMPS = ("updated_at", "device_uid")


def _content(txt: Optional[str]) -> Optional[Dict[str, Any]]:
    if not txt:
        return None
    d = json.loads(txt)
    for k in STAMPS:
        d.pop(k, None)
    return d


def _attrs(row: Dict[str, Any]) -> Dict[str, Any]:
    try:
        a = json.loads(row.get("attrs") or "{}")
        return a if isinstance(a, dict) else {}
    except (TypeError, ValueError):
        return {}


def _one(t: str, op: str, before: Optional[dict], after: Optional[dict]) -> str:
    noun = NOUN.get(t, t.replace("_", " ").rstrip("s"))
    row = after or before or {}
    if t == "farm_meta" and row.get("key") in SETTING_LABEL:
        return SETTING_LABEL[row["key"]]
    name = _name(t, row)
    if t == "events" and op == "i":
        return "Added %s" % (name or "a moment")
    nm = " “%s”" % name if name else ""
    if op == "i":
        return "Added %s%s" % (noun, nm)
    if op == "d":
        return "Deleted %s%s" % (noun, nm)
    b, a = before or {}, after or {}
    if not b.get("deleted_at") and a.get("deleted_at"):
        return "Removed %s%s" % (noun, nm)
    if b.get("deleted_at") and not a.get("deleted_at"):
        return "Put back %s%s" % (noun, nm)
    fields = [k.replace("_", " ") for k in a if k not in NOT_FIELDS and a.get(k) != b.get(k)]
    if t == "plantings" and "species uid" in fields:   # its name and number follow its kind
        fields = ["kind"] + [f for f in fields if f not in ("species uid", "label", "number")]
    if t == "farm_meta":
        return "Changed setting%s" % nm
    if t == "media" and not b.get("sha256") and a.get("sha256"):
        return "Added a %s" % (a.get("kind") or "photo")  # the file arriving for a moment saved a moment before
    return "Changed %s%s%s" % (noun, nm, (": " + ", ".join(fields[:4])) if fields else "")


def _parse(rows: List[Tuple[str, str, str, Optional[str], Optional[str]]]) -> List[Tuple[str, str, str, Any, Any]]:
    return [(t, k, op, json.loads(b) if b else None, json.loads(a) if a else None) for t, k, op, b, a in rows]


def _main(parsed: List[Tuple[str, str, str, Any, Any]]) -> Tuple[int, int]:
    """The row that names an action, and how many other rows count as more changes."""
    seen: Dict[Tuple[str, str], int] = {}
    for i, (t, k, *_r) in enumerate(parsed):
        seen.setdefault((t, k), i)
    loud = [i for (t, _k), i in seen.items() if t not in QUIET]
    first = [i for i in loud if parsed[i][0] not in SIDE]   # a plant before its map point, kind and moment
    if first:
        m = sorted(first)[0]
        if parsed[m][0] == "plantings":   # what came with the plant is part of it, not more changes
            return m, len(first) - 1
        return m, len(loud) - 1
    pick = sorted(loud or seen.values())
    return pick[0], (len(loud) - 1 if loud else len(seen) - 1)


def _held(p: Tuple[str, str, str, Any, Any]) -> str:
    """"Sent for the OK: Change Breadfruit #2: variety Seedless"."""
    from . import approvals as _approvals
    row = p[4] or p[3] or {}
    try:
        said = _approvals.line({"what": row["what"], "body": json.loads(row["body"])})
    except (KeyError, TypeError, ValueError):
        said = "an entry"
    said = said if len(said) <= 160 else said[:159] + "…"
    if p[2] == "d":
        return "Cleared: %s" % said
    return "%s: %s" % (("Declined" if str(row.get("reason") or "").startswith("Declined") else "Sent back")
                       if row.get("state") == "sent_back" else "Approved" if row.get("state") == "approved" else "Sent for the OK", said)


def describe(rows: List[Tuple[str, str, str, Optional[str], Optional[str]]]) -> str:
    """One line for a whole action: its main change, and how many more."""
    parsed = _parse(rows)
    if parsed and all(p[0] == "held_entries" for p in parsed):   # only sent for the owner's OK, or sent back
        return _held(parsed[-1])
    # approved: named as the owner saw it in the list, not by whichever of its records comes first
    ok = [p for p in parsed if p[0] == "held_entries" and (p[4] or {}).get("state") == "approved"]
    if len(ok) == 1:
        return _held(ok[0])
    parsed = [p for p in parsed if p[0] != "held_entries"] or parsed   # approved: the record itself is the change
    m, more = _main(parsed)
    main = parsed[m]
    # a row changed twice in one request reads as one change, from its first before to its last after
    last = [p for p in parsed if (p[0], p[1]) == (main[0], main[1])][-1]
    op = "i" if main[2] == "i" else ("d" if last[2] == "d" else "u")
    text = _one(main[0], op, main[3], last[4])
    return text + (" and %d more change%s" % (more, "" if more == 1 else "s") if more > 0 else "")


# Where each kind of record is seen in the app, for "open it" in Recent changes.
PAGE = {"expenses": "money", "harvest_lots": "harvest", "work_days": "labour", "workers": "labour", "journal": "journal",
        "journal_items": "journal", "tasks": "planner", "task_lists": "planner", "irrigation_runs": "irrigation",
        "water_links": "irrigation", "stock_items": "stock", "stock_moves": "stock", "compost_batches": "compost",
        "compost_logs": "compost", "animal_groups": "animals", "animal_events": "animals", "docs": "papers",
        "certifications": "certs", "plan_items": "plan", "soil_tests": "soil", "water_tests": "soil"}


def target(rows: List[Tuple[str, str, str, Optional[str], Optional[str]]]) -> Optional[Dict[str, str]]:
    """What a change is about, so Recent changes can open it: a plant, a shape on the map, or a page."""
    if not rows:
        return None
    parsed = _parse(rows)
    t, k, _op, b, a = parsed[_main(parsed)[0]]
    row = a or b or {}
    if t == "plantings":
        return {"open": "plant", "uid": k}
    if t == "events" and row.get("subject_type") == "planting" and row.get("subject_uid"):
        return {"open": "plant", "uid": str(row["subject_uid"])}
    if t == "spots":   # a plant's own point opens the plant
        for t2, k2, _o, b2, a2 in parsed:
            r2 = a2 or b2 or {}
            if t2 == "plantings" and r2.get("spot_uid") == k:
                return {"open": "plant", "uid": k2}
    if t in ("spots", "areas", "lines"):
        return {"open": "shape", "table": t, "uid": k}
    if t in PAGE:
        return {"open": "page", "page": PAGE[t], "uid": k}
    return None


# ------------------------------------------------------------------ listing, undo, redo
def _action(con: sqlite3.Connection, aid: int) -> Optional[sqlite3.Row]:
    con.row_factory = sqlite3.Row
    return con.execute("SELECT * FROM change_actions WHERE id=?", (aid,)).fetchone()


def chain_end(con: sqlite3.Connection, aid: int) -> sqlite3.Row:
    """The last action in an undo/redo chain: an 'undo' means the original is undone now."""
    a = _action(con, aid)
    if not a:
        raise KeyError(aid)
    seen = set()
    while a["undone_by"] and a["id"] not in seen:
        seen.add(a["id"])
        nxt = _action(con, a["undone_by"])
        if not nxt:
            break
        a = nxt
    return a


def listing(con: sqlite3.Connection, limit: int = 60) -> Dict[str, Any]:
    con.row_factory = sqlite3.Row
    out = []
    try:
        names = {r[0]: r[1] for r in con.execute("SELECT device_uid, name FROM farm_devices WHERE name IS NOT NULL")}
    except sqlite3.Error:
        names = {}
    for a in con.execute("SELECT * FROM change_actions WHERE kind='do' ORDER BY id DESC LIMIT ?",
                         (max(1, min(int(limit), 500)),)).fetchall():
        end = chain_end(con, a["id"])
        undone = end["kind"] == "undo"
        rows = con.execute("SELECT tbl, k, op, before, after FROM change_rows WHERE action_key=? ORDER BY id",
                           (a["key"],)).fetchall()
        label = a["label"]
        try:
            go = target([tuple(r) for r in rows])
            if go is None and rows and rows[0][0] == "media":   # a photo arriving: the plant its moment is about
                ev = json.loads(rows[-1][4] or rows[-1][3] or "{}").get("event_uid")
                r = con.execute("SELECT subject_type, subject_uid FROM events WHERE uid=?", (ev,)).fetchone() if ev else None
                if r and r[0] == "planting" and r[1]:
                    go = {"open": "plant", "uid": r[1]}
            if rows:
                label = describe([tuple(r) for r in rows])   # older entries read as well as new ones
        except (ValueError, TypeError, KeyError):
            go = None
        out.append({"id": a["id"], "at": a["at"], "label": label, "device": a["device"], "rows": a["n_rows"],
                    "who": names.get(a["device"]) if a["device"] else None, "go": go,
                    "route": a["route"], "state": "undone" if undone else ("redone" if end["kind"] == "redo" else "done"),
                    "since": end["at"] if end["id"] != a["id"] else None, "can": "redo" if undone else "undo"})
    nu, nr = next_undo(con), next_redo(con)
    return {"changes": out,
            "undo": {"id": nu["id"], "label": nu["label"]} if nu else None,
            "redo": {"id": nr["id"], "label": _strip(nr["label"])} if nr else None}


def next_undo(con: sqlite3.Connection) -> Optional[sqlite3.Row]:
    con.row_factory = sqlite3.Row
    return con.execute("SELECT * FROM change_actions WHERE undone_by IS NULL AND kind IN ('do','redo') "
                       "ORDER BY id DESC LIMIT 1").fetchone()


def next_redo(con: sqlite3.Connection) -> Optional[sqlite3.Row]:
    """The latest undo, if nothing new has been done since (a new change clears what can be redone)."""
    con.row_factory = sqlite3.Row
    last_do = con.execute("SELECT max(id) FROM change_actions WHERE kind='do'").fetchone()[0] or 0
    return con.execute("SELECT * FROM change_actions WHERE undone_by IS NULL AND kind='undo' AND id>? "
                       "ORDER BY id DESC LIMIT 1", (last_do,)).fetchone()


def _strip(label: Optional[str]) -> str:
    s = label or ""
    for p in ("Undid: ", "Redid: "):
        while s.startswith(p):
            s = s[len(p):]
    return s


def plan(con: sqlite3.Connection, aid: Optional[int], want: str) -> sqlite3.Row:
    """Which action to undo for "undo this" / "redo this" (aid: the change as listed) or the latest (aid None)."""
    if aid is None:
        a = next_undo(con) if want == "undo" else next_redo(con)
        if not a:
            raise Conflict("Nothing to undo." if want == "undo" else "Nothing to redo.")
        return a
    end = chain_end(con, aid)
    if want == "undo" and end["kind"] == "undo":
        raise Conflict("That change is already undone.")
    if want == "redo" and end["kind"] != "undo":
        raise Conflict("That change is in place: there is nothing to redo.")
    return end


def label_for(target: sqlite3.Row) -> Tuple[str, str]:
    kind = "redo" if target["kind"] == "undo" else "undo"
    return kind, ("Redid: " if kind == "redo" else "Undid: ") + _strip(target["label"])


def _dec(v: Any) -> Any:
    if isinstance(v, str) and v.startswith(BLOB):
        return bytes.fromhex(v[len(BLOB):])
    return v


def apply(con: sqlite3.Connection, w: Watched, target_id: int) -> Dict[str, Any]:
    """Puts every row the target action changed back as it was before it. Raises Conflict, changing nothing, when one
    of them has changed again since."""
    con.row_factory = sqlite3.Row
    t = _action(con, target_id)
    if not t:
        raise KeyError(target_id)
    rows = con.execute("SELECT id, tbl, k, op, before, after FROM change_rows WHERE action_key=? ORDER BY id",
                       (t["key"],)).fetchall()
    first: Dict[Tuple[str, str], Optional[str]] = {}
    last: Dict[Tuple[str, str], Optional[str]] = {}
    for r in rows:
        first.setdefault((r["tbl"], r["k"]), r["before"])
        last[(r["tbl"], r["k"])] = r["after"]
    for (tbl, k), after in last.items():
        if tbl not in w:
            raise Conflict("Can't undo this: the farm file no longer has its %s." % NOUN.get(tbl, tbl))
        key, cols, _d, _u = w[tbl]
        now_row = con.execute("SELECT %s FROM %s WHERE %s=?" % (row_expr(cols), _q(tbl), _q(key)), (k,)).fetchone()
        now_txt = now_row[0] if now_row else None
        if _content(now_txt) != _content(after):
            later = con.execute("SELECT a.label, a.at FROM change_rows r JOIN change_actions a ON a.key=r.action_key "
                                "WHERE r.tbl=? AND r.k=? AND a.id>? ORDER BY a.id DESC LIMIT 1",
                                (tbl, k, target_id)).fetchone()
            row = json.loads(after or first[(tbl, k)] or "{}")
            what = "%s “%s”" % (NOUN.get(tbl, tbl), _name(tbl, row)) if _name(tbl, row) else "one of its rows"
            if later:
                raise Conflict("Can't undo this yet: the %s was changed again after it (%s). Undo that first."
                               % (what, later["label"]))
            raise Conflict("Can't undo this: the %s has been changed since, outside the app (perhaps from the phone or "
                           "QGIS)." % what)
    now = _now()
    for (tbl, k) in reversed(list(first)):
        _put(con, w, tbl, k, json.loads(first[(tbl, k)]) if first[(tbl, k)] else None, now)
    con.commit()
    return {"rows": len(first)}


def _put(con: sqlite3.Connection, w: Watched, tbl: str, k: str, state: Optional[dict], now: str) -> None:
    key, cols, has_del, has_upd = w[tbl]
    exists = con.execute("SELECT 1 FROM %s WHERE %s=?" % (_q(tbl), _q(key)), (k,)).fetchone()
    if state is None:  # it didn't exist before: marked deleted, as every delete in the app is
        if not exists:
            return
        if has_del:
            sets = "deleted_at=?" + (", updated_at=?" if has_upd else "")
            con.execute("UPDATE %s SET %s WHERE %s=?" % (_q(tbl), sets, _q(key)), ((now, now) if has_upd else (now,)) + (k,))
        else:
            con.execute("DELETE FROM %s WHERE %s=?" % (_q(tbl), _q(key)), (k,))
        return
    vals = {c: _dec(v) for c, v in state.items() if c in cols and c != "fid"}
    if has_upd:
        vals["updated_at"] = now  # so phones see it changed
    if exists:
        con.execute("UPDATE %s SET %s WHERE %s=?" % (_q(tbl), ", ".join("%s=?" % _q(c) for c in vals), _q(key)),
                    (*vals.values(), k))
    else:
        fid = state.get("fid")
        if fid is not None and "fid" in cols and not con.execute("SELECT 1 FROM %s WHERE fid=?" % _q(tbl), (fid,)).fetchone():
            vals = dict(vals, fid=fid)
        con.execute("INSERT INTO %s (%s) VALUES (%s)" % (_q(tbl), ", ".join(_q(c) for c in vals), ",".join("?" * len(vals))),
                    tuple(vals.values()))
