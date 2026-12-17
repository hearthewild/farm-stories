"""The server is the farm's home; every computer keeps a copy (docs/SELF-HOSTING.md).

On the server (routes added to `sync.make_server`, any paired device):
  GET  /sync/home                         where the farm's home is: {"where": "server"|"computer", "device", "name",
                                          "since", "number"}. The number goes up by one at each move.
  GET  /sync/copy/pieces                  a consistent copy of the farm file, as a fingerprint (sha256) for each 64 KB
                                          piece: {gen, size, sha256, piece, hashes}
  GET  /sync/copy/piece?gen=&from=&n=     those pieces' bytes (up to 64 at a time); 410 if the copy was made again
  GET  /sync/copy/files?set=media|vault   the farm's photos and papers, or the vault's locked files: name, size, mtime
  GET  /sync/copy/file?set=&name=         one of them
  PUT  /sync/copy/file?set=&name=         a file the server lacks (create-only): new photos, a vault paper locked on a
                                          computer, the files of a farm sent back to the server
  POST /sync/vault/put {row}              a vault paper's row, sealed on a computer (create-only by uid); the server
                                          stores it without being able to read it
  POST /sync/vault/meta {old, new}        the vault's wrapped key, replaced only if it is still `old` (a password
                                          changed on a computer)
  POST /sync/home/release {device, name}  the home moves to that computer: a last snapshot, then changes are refused
  POST /sync/home/step-down {device, name, number, since}
                                          an old server that comes back after a computer took over: it stops taking
                                          changes (only for a higher number)
  GET  /sync/home/since?t=                rows created after t (the entries an old server took after a takeover)
  POST /sync/home/receive/start | PUT /sync/home/receive/piece?from= | POST /sync/home/receive/finish
                                          the home computer sends the farm back; only the pieces that differ travel

Requests that carry X-Outbox-Id (a computer's outbox) are answered once: sending again gets the first answer.

On a computer (`serve --copy DIR --server URL`): a small front engine on 127.0.0.1 that the desktop app talks to.
  - Online, it passes every request to the server; the vault always opens here, on this computer's copy.
  - It keeps DIR/farm.gpkg, DIR/farm.media and DIR/farm.vault fresh: pieces that changed, new files.
  - Offline, an engine on the copy answers: everything reads; field changes (journal, records, new plants, photos,
    papers, vault papers) are made on the copy and kept in DIR/outbox.sqlite, then sent when the server answers.
  GET  /sync/copy/state   online or not, when copied, progress, what waits in the outbox
  POST /sync/copy/refresh, GET /sync/copy/outbox, POST /sync/copy/outbox/<id>/drop
  POST /sync/home/take {folder}           make this computer the farm's home (server reachable: it lets go first;
                                          gone: this copy becomes the farm)
And on a computer that is the home (an ordinary `serve FARM` with FARMSTORIES_SERVER_URL/CODE set):
  POST /sync/home/keep                    the server's last answer never came: this computer stays the home
  POST /sync/home/send                    send the farm back to the server, which becomes the home again
  and a watcher that tells an old server to step down once it answers, bringing its late phone entries across.
"""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import sqlite3
import ssl
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import plainjson as _plain

PIECE = 64 * 1024
MAX_RUN = 64                      # pieces per request (4 MB)
REFRESH_EVERY = 15 * 60           # seconds between copies while online
PROBE_EVERY = 20                  # seconds between "is the server back?" while offline
LOOK_EVERY = 15                   # local-first: seconds between "has the farm changed?" (its /sync/stamp)
TOKEN_BASE = 1_000_000_000        # the numbers the app is given for changes made on the copy (Front.remember_change)
COPY_MIN_AGE = 60                 # the server makes its consistent copy again at most once a minute
SETS = ("media", "vault")
_NAME = re.compile(r"^(?:[A-Za-z0-9_][A-Za-z0-9_. ()+,-]{0,160}/)?[A-Za-z0-9_][A-Za-z0-9_. ()+,-]{0,200}$")
SKIP_TABLES = re.compile(r"^(gpkg|rtree|sqlite)|^(farm_meta|farm_devices|sync_requests|change_log|change_rows|changes)$")


def computer_code(farm: str, make: bool = True) -> str:
    """The farm's computer code: a second secret, kept in the farm file beside the pairing code, so it travels with
    the farm. The routes that copy, move or replace the whole farm (and the vault's locked keys) take only this code:
    a phone paired with the pairing code can log, sync and read, never carry the farm off or overwrite it. A computer
    that has held the farm has it already; for another computer, Settings › Your farm shows it, and on a server
    `farmstories computer-code FARM` prints it."""
    from .sync import new_code
    con = sqlite3.connect(farm, timeout=30)
    try:
        try:
            r = con.execute("SELECT value FROM farm_meta WHERE key='computer_code'").fetchone()
        except sqlite3.Error:
            return ""
        if r and r[0]:
            return str(r[0])
        if not make:
            return ""
        c = new_code()
        con.execute("INSERT OR IGNORE INTO farm_meta (key, value) VALUES ('computer_code', ?)", (c,))
        con.commit()
        return str(con.execute("SELECT value FROM farm_meta WHERE key='computer_code'").fetchone()[0])
    finally:
        con.close()


def _computer_only(h: Any) -> bool:
    """Refuse a route that only a computer may use, unless the computer code came with it."""
    if getattr(h, "is_computer", False):
        return False
    h._send(403, {"error": "Only a computer with the farm's computer code can do this (Settings › Your farm on the "
                           "computer that holds the farm).", "computer_code_needed": True})
    return True


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


# ====================================================================== the farm's home

def _farmos_busy(sync: Any) -> bool:
    """A farmOS import is adding to this farm: it must finish before the farm's home moves."""
    from .importers import farmos_job
    return farmos_job.busy(sync)

def home_of(con: sqlite3.Connection, default_where: str = "server") -> Dict[str, Any]:
    try:
        r = con.execute("SELECT value FROM farm_meta WHERE key='home'").fetchone()
    except sqlite3.Error:
        r = None
    h: Dict[str, Any] = {}
    if r and r[0]:
        try:
            h = json.loads(r[0])
        except ValueError:
            h = {}
    h.setdefault("where", default_where)
    h.setdefault("number", 0)
    return h


def set_home(con: sqlite3.Connection, h: Dict[str, Any]) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta (key, value) VALUES ('home', ?)", (json.dumps(h),))


def files_root(farm: str, which: str) -> str:
    if which not in SETS:
        raise ValueError("set is media or vault")
    return os.path.splitext(farm)[0] + "." + which


def safe_path(root: str, name: str) -> str:
    name = name.replace("\\", "/")
    if not _NAME.match(name) or ".." in name.split("/"):
        raise ValueError("bad file name")
    return os.path.join(root, *name.split("/"))


def list_files(root: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not os.path.isdir(root):
        return out
    for dirpath, dirs, files in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = [d for d in dirs if not d.startswith(".")] if depth == 0 else []
        for f in files:
            if f.startswith(".") or f.endswith(".part"):
                continue
            name = f if depth == 0 else rel.replace(os.sep, "/") + "/" + f
            if not _NAME.match(name):
                continue
            st = os.stat(os.path.join(dirpath, f))
            out.append({"name": name, "size": st.st_size, "mtime": int(st.st_mtime)})
    out.sort(key=lambda x: x["name"])
    return out


def piece_hashes(path: str) -> List[str]:
    out = []
    with open(path, "rb") as f:
        while True:
            b = f.read(PIECE)
            if not b:
                break
            out.append(hashlib.sha256(b).hexdigest()[:32])
    return out


def file_sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def consistent_copy(src: str, dst: str) -> None:
    """A checked, single-file copy of a farm file that may be in use (SQLite's backup API)."""
    tmp = dst + ".part"
    for p in (tmp, tmp + "-journal"):
        if os.path.exists(p):
            os.remove(p)
    a = sqlite3.connect(src, timeout=60)
    b = sqlite3.connect(tmp)
    try:
        a.backup(b)
        b.execute("PRAGMA journal_mode=DELETE")
        r = b.execute("PRAGMA quick_check").fetchone()[0]
        if r != "ok":
            raise RuntimeError("the copy did not check out: %s" % r)
    finally:
        b.close()
        a.close()
    os.replace(tmp, dst)


def check_farm(path: str) -> None:
    from .places import sqlite_uri
    c = sqlite3.connect(sqlite_uri(path), uri=True)
    try:
        r = c.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        c.close()
    if r != "ok":
        raise RuntimeError("the farm file did not check out: %s" % r)


class ServerCopy:
    """The server's consistent copy of its farm file, made again when the farm changed (at most once a minute)."""

    def __init__(self, farm: str) -> None:
        self.farm = farm
        self.path = farm + ".copy"
        self.mu = threading.Lock()
        self.info: Optional[Dict[str, Any]] = None
        self.made = 0.0
        self.stamp: Any = None

    def _stamp(self) -> Any:
        out = []
        for p in (self.farm, self.farm + "-wal"):
            try:
                st = os.stat(p)
                out.append((st.st_mtime_ns, st.st_size))
            except OSError:
                out.append(None)
        return tuple(out)

    def current(self, force: bool = False, stamp: Optional[Callable[[], str]] = None) -> Dict[str, Any]:
        """stamp: the farm's own (/sync/stamp), given with the copy it belongs to: this copy may be a minute old."""
        with self.mu:
            told = stamp() if stamp else None   # before the copy: a change during it makes the stamp differ, never the same
            st = self._stamp()
            fresh = self.info and (st == self.stamp or time.time() - self.made < COPY_MIN_AGE)
            if fresh and not force and os.path.exists(self.path):
                if told and st == self.stamp:
                    self.info["stamp"] = told   # type: ignore[index]   # the same farm on a new day
                return self.info  # type: ignore[return-value]
            consistent_copy(self.farm, self.path)
            hashes = piece_hashes(self.path)
            sha = file_sha(self.path)
            self.info = {"gen": sha[:20], "size": os.path.getsize(self.path), "sha256": sha, "piece": PIECE,
                         "hashes": hashes, "made": _now(), **({"stamp": told} if told else {})}
            self.made = time.time()
            self.stamp = st
            return self.info

    def forget(self) -> None:
        """The farm file was replaced: the copy of the one before is never given out, however young it is."""
        with self.mu:
            self.info = None

    def read(self, gen: str, start: int, n: int) -> bytes:
        with self.mu:
            if not self.info or gen != self.info["gen"]:
                raise LookupError("the copy was made again")
            with open(self.path, "rb") as f:
                f.seek(start * PIECE)
                return f.read(max(0, min(n, MAX_RUN)) * PIECE)


# ---------------------------------------------------------------------- answered once (X-Outbox-Id)
def _requests_table(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS sync_requests (id TEXT PRIMARY KEY, at TEXT NOT NULL, status INTEGER, "
                "body TEXT)")


def answered(farm: str, rid: str) -> Optional[Tuple[int, Dict[str, Any]]]:
    con = sqlite3.connect(farm, timeout=60)
    try:
        _requests_table(con)
        r = con.execute("SELECT status, body FROM sync_requests WHERE id=?", (rid,)).fetchone()
        return (int(r[0]), json.loads(r[1] or "{}")) if r else None
    finally:
        con.close()


def remember(farm: str, rid: str, status: int, body: Dict[str, Any]) -> None:
    if status >= 500:
        return
    text = json.dumps(body, ensure_ascii=False)
    if len(text) > 65536:
        text = json.dumps({"ok": True, "note": "answered before"})
    con = sqlite3.connect(farm, timeout=60)
    try:
        _requests_table(con)
        con.execute("INSERT OR IGNORE INTO sync_requests VALUES (?,?,?,?)", (rid, _now(), status, text))
        con.execute("DELETE FROM sync_requests WHERE at < ?",
                    ((dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=120)).strftime("%Y-%m-%dT%H:%M:%SZ"),))
        con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------------- rows created after a moment
def rows_since(con: sqlite3.Connection, t: str, limit: int = 20000) -> Dict[str, Any]:
    """Every row with a uid created after `t`, table by table (blobs as base64), for a computer that took over."""
    out: Dict[str, Any] = {}
    n = 0
    phones = con.execute("SELECT 1 FROM sqlite_master WHERE name='phone_came'").fetchone()
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        if SKIP_TABLES.search(name):
            continue
        cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % name)]
        at = "at" if name == "held_entries" else "created_at"   # what waits for the owner's OK keeps its time there
        if "uid" not in cols or at not in cols:
            continue
        late, args = "", [t]
        if phones:   # written on a phone before, sent after: its own time says before
            late, args = ' OR uid IN (SELECT uid FROM phone_came WHERE tbl=? AND at > ?)', [t, name, t]
        rows = con.execute('SELECT * FROM "%s" WHERE %s > ?%s ORDER BY %s LIMIT ?' % (name, at, late, at),
                           args + [limit - n]).fetchall()
        if not rows:
            continue
        enc = [[{"b64": base64.b64encode(v).decode()} if isinstance(v, (bytes, memoryview)) else v for v in r]
               for r in rows]
        out[name] = {"cols": cols, "rows": enc}
        n += len(rows)
        if n >= limit:
            break
    return {"since": t, "tables": out, "rows": n}


def take_rows(con: sqlite3.Connection, got: Dict[str, Any]) -> Dict[str, int]:
    """Add rows from rows_since that this farm lacks (by uid). A row a phone also keeps (phonefarm.TABLES) that is here
    already is changed when the one that came was saved later, the same rule as for a phone; nothing is removed."""
    from . import approvals, phonefarm
    added: Dict[str, int] = {}
    if "held_entries" in (got.get("tables") or {}):
        approvals.schema(con)   # made when first used, so this farm may not have it yet
    phonefarm._came(con)
    have_tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for name, t in (got.get("tables") or {}).items():
        if name not in have_tables or SKIP_TABLES.search(name):
            continue
        mine = [r[1] for r in con.execute('PRAGMA table_info("%s")' % name)]
        cols = [c for c in t["cols"] if c in mine and c != "fid"]
        idx = [t["cols"].index(c) for c in cols]
        for row in t["rows"]:
            vals = [row[i] for i in idx]
            vals = [base64.b64decode(v["b64"]) if isinstance(v, dict) and "b64" in v else v for v in vals]
            uid = vals[cols.index("uid")]
            rec = dict(zip(cols, vals))
            both = name in phonefarm.TABLES and "updated_at" in cols and (
                name != "events" or rec.get("subject_type") == "planting")
            have = con.execute('SELECT %s FROM "%s" WHERE uid=?' % ("updated_at" if both else "1", name), (uid,)).fetchone()
            if have and not (both and str(rec["updated_at"] or "") > str(have[0] or "")):
                continue
            try:
                if have:
                    sets = [c for c in cols if c != "uid"]
                    con.execute('UPDATE "%s" SET %s WHERE uid=?' % (name, ",".join('"%s"=?' % c for c in sets)),
                                [rec[c] for c in sets] + [uid])
                else:
                    con.execute('INSERT INTO "%s" (%s) VALUES (%s)' % (name, ",".join('"%s"' % c for c in cols),
                                                                   ",".join("?" * len(cols))), vals)
                added[name] = added.get(name, 0) + 1
                if name in phonefarm.TABLES:   # with today's time, so the other phones are sent it too
                    con.execute("INSERT OR REPLACE INTO phone_came VALUES (?,?,?)", (name, uid, _now()))
            except sqlite3.Error as ex:
                print("late entry in %s not taken: %s" % (name, ex))
    return added


# ====================================================================== server routes
def _q(h: Any) -> Dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(h.path).query).items()}


def handle_get(sync: Any, h: Any, remote: bool) -> bool:
    path = urlsplit(h.path).path
    if not (path.startswith("/sync/copy/") or path.startswith("/sync/home")):
        return False
    if _computer_only(h):
        return True
    try:
        if path == "/sync/home":
            con = sqlite3.connect(sync.farm_path, timeout=30)
            try:
                h._send(200, dict(home_of(con, "server" if remote else "computer"), server=remote))
            finally:
                con.close()
            return True
        if path == "/sync/copy/pieces":
            h._send(200, sync.server_copy.current(stamp=sync.stamp))
            return True
        if path == "/sync/copy/piece":
            q = _q(h)
            try:
                data = sync.server_copy.read(q.get("gen", ""), int(q.get("from", "0")), int(q.get("n", "1")))
            except LookupError as ex:
                h._send(410, {"error": str(ex)})
                return True
            zipped = "gzip" in (h.headers.get("Accept-Encoding") or "")   # most of a farm file packs to a fifth
            h._send_bytes(gzip.compress(data, 3) if zipped else data, "application/octet-stream", zipped)
            return True
        if path == "/sync/copy/files":
            h._send(200, {"files": list_files(files_root(sync.farm_path, _q(h).get("set", "")))})
            return True
        if path == "/sync/copy/file":
            q = _q(h)
            p = safe_path(files_root(sync.farm_path, q.get("set", "")), q.get("name", ""))
            if not os.path.isfile(p):
                h._send(404, {"error": "no such file"})
                return True
            h._send_file(p, "application/octet-stream")
            return True
        if path == "/sync/home/since":
            t = _q(h).get("t", "")
            if not re.match(r"^\d{4}-\d\d-\d\dT", t):
                h._send(400, {"error": "t is a time"})
                return True
            con = sqlite3.connect(sync.farm_path, timeout=30)
            try:
                h._send(200, rows_since(con, t))
            finally:
                con.close()
            return True
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
        return True
    return False


def write_refused(sync: Any, h: Any, remote: bool) -> bool:
    """On a server whose farm moved to a computer, changes are refused (phones keep theirs) except the moves."""
    path = urlsplit(h.path).path
    if path.startswith("/sync/home") or path == "/sync/copy/file" or path.startswith("/sync/devices"):
        return False
    home = getattr(sync, "home", None)
    if home is None:
        con = sqlite3.connect(sync.farm_path, timeout=30)
        try:
            home = sync.home = home_of(con, "server" if remote else "computer")
        finally:
            con.close()
    if getattr(sync, "sending", None) and sync.sending.get("busy"):
        h._send(409, {"error": "The farm is being sent to your server just now. Wait a minute.", "home": home})
        return True
    if not remote and home.get("where") != "server" and _sending_note(sync):
        h._send(409, {"error": "The line dropped just as the farm reached your server, so it isn't known yet which of the two "
                      "has it now. Choose \"Make the server the home again\" once more: it asks the server, and finishes.",
                      "home": home, "unsettled": True})
        return True
    if (home.get("where") == "server") == remote:
        return False
    if remote:
        h._send(409, {"error": "The farm's home moved to %s on %s. Changes go there now." % (
            home.get("name") or "another computer", (home.get("since") or "")[:10]), "home": home})
    else:
        h._send(409, {"error": "This farm was sent to your server on %s. Use the farm on your server; this file "
                      "is the copy from before." % (home.get("since") or "")[:10], "home": home})
    return True


def _sending_note(sync: Any) -> Optional[Dict[str, Any]]:
    """The farm was sent to the server and its last answer never came: {number, at}. Kept in the farm file, so a
    restart knows it too; None when nothing is in doubt."""
    if not hasattr(sync, "sending_note"):
        con = sqlite3.connect(sync.farm_path, timeout=30)
        try:
            r = con.execute("SELECT value FROM farm_meta WHERE key='sending_home'").fetchone()
        finally:
            con.close()
        try:
            sync.sending_note = json.loads(r[0]) if r and r[0] else None
        except ValueError:
            sync.sending_note = None
    return sync.sending_note


def _note_sending(sync: Any, note: Optional[Dict[str, Any]], home: Optional[Dict[str, Any]] = None) -> None:
    """Keep (or clear) that note, and with `home` say where the farm's home is now, in one go."""
    with sync.lock:
        con = sqlite3.connect(sync.farm_path, timeout=60)
        try:
            con.execute("DELETE FROM farm_meta WHERE key='sending_home'")
            if note:
                con.execute("INSERT INTO farm_meta (key, value) VALUES ('sending_home', ?)", (json.dumps(note),))
            if home:
                set_home(con, home)
            con.commit()
        finally:
            con.close()
        sync.sending_note = note
        if home:
            sync.home = home


def _receiving(sync: Any) -> Dict[str, Any]:
    if not hasattr(sync, "receiving"):
        sync.receiving = {}
    return sync.receiving


def vault_key(meta: Optional[str]) -> str:
    """Which vault this is: a word for its recovery key as it is kept, which a new password leaves alone. '' for none."""
    try:
        k = (json.loads(meta) if meta else {}).get("by_recovery")
    except (ValueError, AttributeError):
        return ""
    return hashlib.sha256(json.dumps(k, sort_keys=True).encode()).hexdigest()[:24] if k else ""


def vault_put(con: sqlite3.Connection, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """A locked paper's row from a computer. One locked with another vault's key could never be opened here."""
    row = body.get("row") or {}
    uid = str(row.get("uid") or "")
    if not re.match(r"^[0-9a-f-]{32,36}$", uid) or not row.get("vault"):
        raise ValueError("a vault paper's row")
    if con.execute("SELECT 1 FROM docs WHERE uid=?", (uid,)).fetchone():
        return 200, {"stored": False, "had": True}
    r = con.execute("SELECT value FROM farm_meta WHERE key='vault'").fetchone()
    ours = vault_key(r[0] if r else None)
    if body.get("key") and ours and body["key"] != ours:
        return 409, {"error": "this paper was locked with another vault's password, so nobody could open it here. "
                              "Add the paper again"}
    cols = [c[1] for c in con.execute("PRAGMA table_info(docs)")]
    keep = [c for c in row if c in cols and c != "fid"]
    con.execute("INSERT INTO docs (%s) VALUES (%s)" % (",".join(keep), ",".join("?" * len(keep))), [row[c] for c in keep])
    con.commit()
    return 200, {"stored": True}


def vault_set(con: sqlite3.Connection, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
    """The vault's password as a computer set or changed it, unless it changed here since."""
    r = con.execute("SELECT value FROM farm_meta WHERE key='vault'").fetchone()
    if (body.get("old") or None) != (r[0] if r else None):
        return 409, {"error": "the vault changed on another computer since this one copied it"}
    con.execute("INSERT OR REPLACE INTO farm_meta (key, value) VALUES ('vault', ?)", (body.get("new"),))
    con.commit()
    return 200, {"ok": True}


WRITE_ROUTES = {"/sync/copy/file", "/sync/home/receive/piece", "/sync/vault/put", "/sync/vault/meta",
                "/sync/home/release", "/sync/home/step-down", "/sync/home/receive/start", "/sync/home/receive/finish"}


def handle_write(sync: Any, h: Any, remote: bool) -> bool:
    path = urlsplit(h.path).path
    if path not in WRITE_ROUTES:
        return False
    if _computer_only(h):
        return True
    try:
        return _write(sync, h, remote, path)
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
        return True


def _write(sync: Any, h: Any, remote: bool, path: str) -> bool:
    farm = sync.farm_path
    if h.command == "PUT" and path == "/sync/copy/file":
        q = _q(h)
        p = safe_path(files_root(farm, q.get("set", "")), q.get("name", ""))
        raw = h._body(400 * 1024 * 1024)
        if raw is None:
            return True
        if os.path.exists(p):   # create-only: a file of the same name is the same file
            h._send(200, {"stored": False, "had": True})
            return True
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".part", "wb") as f:
            f.write(raw)
        os.replace(p + ".part", p)
        h._send(200, {"stored": True})
        return True
    if h.command == "PUT" and path == "/sync/home/receive/piece":
        r = _receiving(sync)
        if not r:
            h._send(409, {"error": "start first"})
            return True
        start = int(_q(h).get("from", "-1"))
        raw = h._body(MAX_RUN * PIECE)
        if raw is None:
            return True
        if start < 0 or start * PIECE + len(raw) > r["size"]:
            h._send(400, {"error": "piece out of range"})
            return True
        with open(r["path"], "r+b") as f:
            f.seek(start * PIECE)
            f.write(raw)
        h._send(200, {"ok": True})
        return True
    if h.command != "POST":
        return False
    body = h._json()
    if body is None:
        return True
    con = sqlite3.connect(farm, timeout=60)
    try:
        home = home_of(con, "server" if remote else "computer")
        if path in ("/sync/vault/put", "/sync/vault/meta"):
            h._send(*(vault_put if path == "/sync/vault/put" else vault_set)(con, body))
            return True
        if path == "/sync/home/release":
            if not remote:
                raise ValueError("only a server lets go of the farm")
            if _farmos_busy(sync):
                h._send(409, {"error": "A farmOS import is running on the server. Move the farm once it is done.",
                              "home": home})
                return True
            if home["where"] != "server":
                h._send(409, {"error": "the farm's home is already %s" % (home.get("name") or "a computer"), "home": home})
                return True
            snap = _snapshot_now()
            new = {"where": "computer", "device": str(body.get("device") or "")[:64],
                   "name": str(body.get("name") or "a computer")[:60], "since": _now(),
                   "number": int(home.get("number") or 0) + 1, "from": "server"}
            with sync.lock:
                set_home(con, new)
                con.commit()
            sync.home = new
            sync.server_copy.current(force=True)
            h._send(200, {"home": new, "snapshot": snap})
            return True
        if path == "/sync/home/step-down":
            number = int(body.get("number") or 0)
            if number <= int(home.get("number") or 0):
                h._send(409, {"error": "this farm's home number is as new or newer", "home": home})
                return True
            new = {"where": "computer", "device": str(body.get("device") or "")[:64],
                   "name": str(body.get("name") or "a computer")[:60], "since": str(body.get("since") or _now()),
                   "number": number, "from": "takeover"}
            with sync.lock:
                set_home(con, new)
                con.commit()
            sync.home = new
            h._send(200, {"home": new, "was": home})
            return True
        if path == "/sync/home/receive/start":
            if remote and home["where"] == "server":
                h._send(409, {"error": "this server is already the farm's home", "home": home})
                return True
            size, sha = int(body.get("size") or 0), str(body.get("sha256") or "")
            if size <= 0 or not re.match(r"^[0-9a-f]{64}$", sha):
                raise ValueError("size and sha256")
            mine = sync.server_copy.current(force=True)
            incoming = farm + ".incoming"
            shutil.copyfile(sync.server_copy.path, incoming)
            with open(incoming, "r+b") as f:
                f.truncate(size)
            theirs = list(body.get("hashes") or [])
            need = [i for i, x in enumerate(theirs) if i >= len(mine["hashes"]) or mine["hashes"][i] != x]
            _receiving(sync).update({"path": incoming, "size": size, "sha256": sha, "number": body.get("number"),
                                     "device": body.get("device")})
            h._send(200, {"need": need})
            return True
        if path == "/sync/home/receive/finish":
            r = _receiving(sync)
            if not r:
                h._send(409, {"error": "start first"})
                return True
            if file_sha(r["path"]) != r["sha256"]:
                h._send(400, {"error": "the farm file did not arrive whole; send it again"})
                return True
            check_farm(r["path"])
            before = _codes_in(farm)
            con.close()
            new = {"where": "server" if remote else "computer", "since": _now(),
                   "number": max(int(r.get("number") or 0), int(home.get("number") or 0) + 1), "from": "computer"}
            swap_in(sync, r["path"], new)
            sync.home = new
            sync.receiving = {}
            sync.server_copy.forget()
            # a pairing code made while the farm was away: the farm's own codes count from now, not those from the start
            codes, now_in = getattr(sync, "codes", {}), _codes_in(farm)
            for k, v in now_in.items():
                if v and v != before.get(k) and codes.get(k) == before.get(k):
                    codes[k] = v
            h._send(200, {"home": new})
            return True
    finally:
        try:
            con.close()
        except sqlite3.Error:
            pass
    return False


def _codes_in(farm: str) -> Dict[str, str]:
    con = sqlite3.connect(farm, timeout=30)
    try:
        got = dict(con.execute("SELECT key, value FROM farm_meta WHERE key IN ('sync_code', 'computer_code')"))
    except sqlite3.Error:
        got = {}
    finally:
        con.close()
    return {"pairing": str(got.get("sync_code") or ""), "computer": str(got.get("computer_code") or "")}


def swap_in(sync: Any, new_file: str, home: Dict[str, Any]) -> None:
    """Put a checked farm file in place of the one being served (under the write lock)."""
    farm = sync.farm_path
    with sync.lock:
        c = sqlite3.connect(new_file)
        try:
            set_home(c, home)
            c.commit()
        finally:
            c.close()
        c = sqlite3.connect(farm, timeout=60)
        try:
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            c.close()
        prev = farm + ".previous"
        if os.path.exists(farm):
            shutil.copyfile(farm, prev)
        os.replace(new_file, farm)
        for x in ("-wal", "-shm"):
            if os.path.exists(farm + x):
                os.remove(farm + x)
        sync.wal()
        try:
            from .sync import upgrade
            c = sqlite3.connect(farm, timeout=60)
            try:
                upgrade(c)
            finally:
                c.close()
        except Exception as ex:  # noqa: BLE001
            print("after the farm came back: %s" % ex)


def _snapshot_now() -> Optional[str]:
    """A snapshot before the farm leaves the server, when the server keeps snapshots."""
    if not os.environ.get("FARM_BACKUP_TO"):
        return None
    try:
        from . import snapshot
        out = snapshot.run(snapshot.settings())
        return str(out.get("name") or out.get("key") or "made")
    except Exception as ex:  # noqa: BLE001 - the move goes on; the copy itself is checked
        return "failed: %s" % ex


# ====================================================================== a computer talking to the server
class Offline(OSError):
    pass


def _ssl() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class Remote:
    def __init__(self, url: str, code: str, device: str, name: str) -> None:
        u = url.strip().rstrip("/")
        if not re.match(r"^https?://", u):
            u = "https://" + u
        p = urlsplit(u)
        self.url = u
        self.https = p.scheme == "https"
        self.host = p.hostname or ""
        self.port = p.port or 8787
        self.prefix = p.path.rstrip("/")
        self.code = code
        self.device = device
        self.name = name
        self.ctx = _ssl() if self.https else None

    def conn(self, timeout: float) -> http.client.HTTPConnection:
        if self.https:
            return http.client.HTTPSConnection(self.host, self.port, timeout=timeout, context=self.ctx)
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def request(self, method: str, path: str, body: Optional[bytes] = None, headers: Optional[Dict[str, str]] = None,
                timeout: float = 60) -> Tuple[int, Dict[str, str], bytes]:
        hd = {"X-Farm-Code": self.code, "X-Device": self.device, "X-Device-Name": quote(self.name),
              "X-Device-Kind": "computer"}
        hd.update(headers or {})
        try:
            c = self.conn(timeout)
            try:
                c.request(method, self.prefix + path, body=body, headers=hd)
                r = c.getresponse()
                data = r.read()
                return r.status, {k.lower(): v for k, v in r.getheaders()}, data
            finally:
                c.close()
        except (OSError, http.client.HTTPException) as ex:
            raise Offline(str(ex))

    def json(self, method: str, path: str, body: Any = None, timeout: float = 60,
             headers: Optional[Dict[str, str]] = None) -> Tuple[int, Any]:
        hd = {"Content-Type": "application/json"}
        hd.update(headers or {})
        st, _h, data = self.request(method, path, None if body is None else json.dumps(body).encode(), hd, timeout)
        try:
            return st, json.loads(data or b"{}")
        except ValueError:
            return st, {"error": data[:200].decode("utf-8", "replace")}

    def ok(self, method: str, path: str, body: Any = None, timeout: float = 60) -> Any:
        st, out = self.json(method, path, body, timeout)
        if st >= 400:
            raise RuntimeError(out.get("error") if isinstance(out, dict) else "the server said %d" % st)
        return out


def computer_name() -> str:
    """This computer's name, as the farm's device list shows it. FARMSTORIES_COMPUTER_NAME replaces it: the user
    guide's screenshots (guide/shots) use a made-up one, so no real computer's name is published."""
    return (os.environ.get("FARMSTORIES_COMPUTER_NAME") or socket.gethostname() or "a computer").split(".")[0][:60]


class Copy:
    """This computer's copy of the farm on the server: DIR/farm.gpkg, DIR/farm.media, DIR/farm.vault."""

    def __init__(self, folder: str) -> None:
        self.dir = folder
        os.makedirs(folder, exist_ok=True)
        self.farm = os.path.join(folder, "farm.gpkg")
        self.state_file = os.path.join(folder, "copy.json")
        self.progress: Dict[str, Any] = {}
        self.state = self._load()
        if not self.state.get("device"):
            self.state["device"] = "computer-" + uuid.uuid4().hex[:16]
            self.save()

    def _load(self) -> Dict[str, Any]:
        try:
            with open(self.state_file, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def save(self) -> None:
        tmp = self.state_file + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.state_file)

    def root(self, which: str) -> str:
        return files_root(self.farm, which)

    # -------------------------------------------------- the farm file, by pieces
    def fetch_farm(self, remote: Remote, seeds: List[str], but: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
        """A new copy of the farm file into DIR/farm.gpkg.incoming, built from pieces already here (this copy, or for
        the first one the seeds) and those fetched. Checked whole. Returns (path, info); no path when the server still
        gives the copy `but` (its gen), which is not wanted."""
        self.progress = {"stage": "farm", "done": 0, "total": 0}
        info = remote.ok("GET", "/sync/copy/pieces", timeout=300)
        if but and info["gen"] == but:
            return "", info
        hashes: List[str] = info["hashes"]
        have: Dict[str, Tuple[str, int]] = {}
        for src in [self.farm] if os.path.isfile(self.farm) else seeds:   # a copy here is newer than any seed
            if src and os.path.isfile(src):
                for i, x in enumerate(piece_hashes(src)):
                    have.setdefault(x, (src, i))
        need = [i for i, x in enumerate(hashes) if x not in have]
        self.progress = {"stage": "farm", "done": 0, "total": len(need) * PIECE}
        out = self.farm + ".incoming"
        runs: List[Tuple[int, int]] = []
        for i in need:
            if runs and runs[-1][0] + runs[-1][1] == i and runs[-1][1] < MAX_RUN:
                runs[-1] = (runs[-1][0], runs[-1][1] + 1)
            else:
                runs.append((i, 1))
        got: Dict[int, bytes] = {}
        handles: Dict[str, Any] = {}
        try:
            with open(out, "wb") as f:
                ri = 0
                for i, x in enumerate(hashes):
                    if x in have:
                        src, j = have[x]
                        hf = handles.get(src) or handles.setdefault(src, open(src, "rb"))
                        hf.seek(j * PIECE)
                        b = hf.read(PIECE)
                    else:
                        if i not in got:
                            start, n = runs[ri]
                            ri += 1
                            st, _h, data = remote.request("GET", "/sync/copy/piece?gen=%s&from=%d&n=%d"
                                                          % (info["gen"], start, n),
                                                          headers={"Accept-Encoding": "gzip"}, timeout=300)
                            if st == 410:
                                raise RuntimeError("the farm changed while it was being copied; trying again soon")
                            if st != 200:
                                raise RuntimeError("the server said %d for a piece" % st)
                            if _h.get("content-encoding") == "gzip":   # an older server sends them as they are
                                data = gzip.decompress(data)
                            for k in range(n):
                                got[start + k] = data[k * PIECE:(k + 1) * PIECE]
                            self.progress["done"] += len(data)
                        b = got.pop(i)
                    if hashlib.sha256(b).hexdigest()[:32] != x:
                        raise RuntimeError("a piece of the farm did not match; trying again soon")
                    f.write(b)
                f.truncate(info["size"])
        finally:
            for hf in handles.values():
                hf.close()
        if file_sha(out) != info["sha256"]:
            raise RuntimeError("the copy of the farm did not arrive whole; trying again soon")
        check_farm(out)
        return out, info

    # -------------------------------------------------- photos, papers, the vault's locked files
    def fetch_files(self, remote: Remote, which: str, seeds: List[str]) -> int:
        lst = remote.ok("GET", "/sync/copy/files?set=" + which, timeout=120)["files"]
        root = self.root(which)
        todo = []
        for x in lst:
            p = safe_path(root, x["name"])
            try:
                st = os.stat(p)
                if st.st_size == x["size"]:
                    continue
            except OSError:
                pass
            todo.append((x, p))
        self.progress = {"stage": which, "done": 0, "total": sum(x["size"] for x, _p in todo), "files": len(todo)}
        n = 0
        for x, p in todo:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            seeded = False
            for s in seeds:
                sp = safe_path(s, x["name"])
                if os.path.isfile(sp) and os.path.getsize(sp) == x["size"]:
                    shutil.copyfile(sp, p + ".part")
                    seeded = True
                    break
            if not seeded:
                st, _h, data = remote.request("GET", "/sync/copy/file?set=%s&name=%s" % (which, quote(x["name"])),
                                              timeout=600)
                if st != 200 or len(data) != x["size"]:
                    print("copy: %s not fetched (%s)" % (x["name"], st))
                    continue
                with open(p + ".part", "wb") as f:
                    f.write(data)
            os.replace(p + ".part", p)
            try:
                os.utime(p, (x["mtime"], x["mtime"]))
            except OSError:
                pass
            self.progress["done"] += x["size"]
            n += 1
        return n


def send_files(remote: Remote, which: str, local_root: str) -> int:
    """Files of local_root that the server lacks (create-only there)."""
    theirs = {x["name"] for x in remote.ok("GET", "/sync/copy/files?set=" + which, timeout=120)["files"]}
    n = 0
    for x in list_files(local_root):
        if x["name"] in theirs:
            continue
        with open(safe_path(local_root, x["name"]), "rb") as f:
            data = f.read()
        st, _h, _d = remote.request("PUT", "/sync/copy/file?set=%s&name=%s" % (which, quote(x["name"])), data,
                                    {"Content-Type": "application/octet-stream"}, timeout=600)
        if st >= 400:
            raise RuntimeError("the server would not take %s (%d)" % (x["name"], st))
        n += 1
    return n


# ---------------------------------------------------------------------- the outbox
OFFLINE_OK: List[Tuple[str, re.Pattern]] = [(m, re.compile(p)) for m, p in [
    ("POST", r"^/journal$"), ("POST", r"^/journal/answer$"), ("PUT", r"^/journal/[0-9a-zA-Z-]{8,64}$"),
    ("PUT", r"^/journal/[0-9a-zA-Z-]{8,64}/media$"),
    ("POST", r"^/sync/events$"), ("PUT", r"^/sync/media/[^/]+$"), ("POST", r"^/sync/shapes$"),
    ("POST", r"^/book/[a-z_]+$"), ("PUT", r"^/book/[a-z_]+/[0-9a-zA-Z_-]{8,64}/media$"),
    ("POST", r"^/map/plant$"), ("POST", r"^/map/shapes$"),
    ("PUT", r"^/docs/upload$"),
    ("POST", r"^/boards/(layout|report)$"), ("POST", r"^/farm/about$"),
]]


def offline_ok(method: str, path: str) -> bool:
    p = path.split("?", 1)[0]
    return any(m == method and rx.match(p) for m, rx in OFFLINE_OK)


# Local-first (the server makes the same ids for the same change, ids.py): the everyday changes are made on this
# computer's copy at once and sent behind the scenes, online as well as offline. Anything else (reading papers with
# AI, imports, fetching from outside, settings, backups, the vault, moving the farm's home) still goes to the farm
# and waits for it, so it is never done twice.
_U = r"[0-9a-zA-Z_-]{6,64}"
LOCAL_FIRST: List[Tuple[str, re.Pattern]] = OFFLINE_OK + [(m, re.compile(p)) for m, p in [
    ("POST", r"^/map/(split|merge)$"), ("POST", r"^/map/shapes/(areas|spots|lines)/%s/revert$" % _U),
    ("PUT", r"^/map/shapes/(areas|spots|lines)/%s$" % _U), ("DELETE", r"^/map/shapes/(areas|spots|lines)/%s$" % _U),
    ("PUT", r"^/plants/%s$" % _U), ("DELETE", r"^/plants/%s$" % _U), ("DELETE", r"^/plants/%s/moments/%s$" % (_U, _U)),
    ("PUT", r"^/book/[a-z_]+/%s$" % _U), ("DELETE", r"^/book/[a-z_]+/%s$" % _U), ("DELETE", r"^/book/media/%s$" % _U),
    ("DELETE", r"^/journal/[0-9a-zA-Z-]{8,64}$"),
    ("POST", r"^/tasks$"), ("PUT", r"^/tasks/%s$" % _U), ("DELETE", r"^/tasks/%s$" % _U),
    ("POST", r"^/tasks/%s/(done|undo)$" % _U),
    ("POST", r"^/expenses$"), ("PUT", r"^/expenses/%s$" % _U), ("DELETE", r"^/expenses/%s$" % _U),
    ("PUT", r"^/expenses/%s/receipt$" % _U), ("DELETE", r"^/expenses/receipt/%s$" % _U),
    ("POST", r"^/work/nursery/%s/plant$" % _U), ("POST", r"^/work/pipes$"), ("PUT", r"^/work/pipes/%s$" % _U),
    ("DELETE", r"^/work/pipes/%s$" % _U),
    ("PUT", r"^/certs/(item|cert)$"), ("POST", r"^/inspection/mark$"),
    ("POST", r"^/changes(/\d{1,12})?/(undo|redo)$"),
]]


def local_first_ok(method: str, path: str) -> bool:
    p = path.split("?", 1)[0]
    return any(m == method and rx.match(p) for m, rx in LOCAL_FIRST)


def give_ids(method: str, path: str, body: bytes, same_ids: bool = False) -> Optional[bytes]:
    """New records get their id here, so the server keeps the same one. None: not a new record (refused offline,
    unless the server makes the same ids for the same change: then changing what is there is fine too)."""
    p = path.split("?", 1)[0]
    if method == "POST" and re.fullmatch(r"/tasks/[0-9a-f-]{36}/done", p) or method == "PUT" and p.startswith("/plants/"):
        # when it was done, which is not when the farm hears of it
        try:
            b = json.loads(body or b"{}")
        except ValueError:
            return body
        return json.dumps(dict({"made_at": _now()}, **b)).encode() if isinstance(b, dict) else body
    if method != "POST" or p not in ("/journal", "/map/plant", "/map/shapes") and not p.startswith("/book/"):
        return body
    try:
        d = json.loads(body or b"{}")
    except ValueError:
        return body
    if not isinstance(d, dict):
        return body
    if p == "/journal":
        d.setdefault("uid", str(uuid.uuid4()))
    elif p == "/map/plant":
        d.setdefault("planting_uid", uuid.uuid4().hex)
        d.setdefault("spot_uid", uuid.uuid4().hex)
    elif p == "/map/shapes":
        if d.get("uid"):
            return body if same_ids else None   # changing a shape that is there: needs the farm, or the same ids
        d["uid"] = uuid.uuid4().hex
    else:
        d.setdefault("uid", uuid.uuid4().hex)
    return json.dumps(d).encode()


class Outbox:
    def __init__(self, path: str) -> None:
        self.path = path
        c = self._c()
        try:
            c.execute("CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, at TEXT, method TEXT, path TEXT, "
                      "headers TEXT, body BLOB, state TEXT DEFAULT 'waiting', error TEXT, label TEXT)")
            c.commit()
        finally:
            c.close()

    def _c(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        return c

    def add(self, method: str, path: str, headers: Dict[str, str], body: bytes, label: str,
            oid: Optional[str] = None) -> str:
        oid = oid or str(uuid.uuid4())
        c = self._c()
        try:
            c.execute("INSERT INTO outbox (id, at, method, path, headers, body, label) VALUES (?,?,?,?,?,?,?)",
                      (oid, _now(), method, path, json.dumps(headers), body, label))
            c.commit()
        finally:
            c.close()
        return oid

    def items(self, with_body: bool = False) -> List[Dict[str, Any]]:
        # without the bodies unless asked: photos and videos that wait can be hundreds of MB, and the app asks for this
        # list every few seconds
        c = self._c()
        try:
            return [dict(r) for r in c.execute("SELECT %s FROM outbox ORDER BY at, rowid" % (
                "*" if with_body else "id, at, method, path, state, error, label"))]
        finally:
            c.close()

    def one(self, oid: str) -> Optional[Dict[str, Any]]:
        c = self._c()
        try:
            r = c.execute("SELECT * FROM outbox WHERE id=?", (oid,)).fetchone()
            return dict(r) if r else None
        finally:
            c.close()

    def done(self, oid: str) -> None:
        c = self._c()
        try:
            c.execute("DELETE FROM outbox WHERE id=?", (oid,))
            c.commit()
        finally:
            c.close()

    def failed(self, oid: str, error: str) -> None:
        c = self._c()
        try:
            c.execute("UPDATE outbox SET state='failed', error=? WHERE id=?", (error[:300], oid))
            c.commit()
        finally:
            c.close()

    def clear_waiting(self) -> None:
        """What waited is in the farm now. What was refused is nowhere else: it stays until someone lets it go."""
        c = self._c()
        try:
            c.execute("DELETE FROM outbox WHERE state='waiting'")
            c.commit()
        finally:
            c.close()

    def _count(self, state: str) -> int:
        c = self._c()
        try:
            return int(c.execute("SELECT count(*) FROM outbox WHERE state=?", (state,)).fetchone()[0])
        finally:
            c.close()

    def waiting(self) -> int:
        return self._count("waiting")

    def failed_count(self) -> int:
        return self._count("failed")


def _label(method: str, path: str) -> str:
    p = path.split("?", 1)[0]
    for rx, text in [(r"^/journal", "Journal"), (r"^/book/([a-z_]+)", "A record ({0})"), (r"^/map/plant", "A new plant"),
                     (r"^/map/shapes|^/sync/shapes", "A new shape on the map"), (r"^/docs/upload", "A paper"),
                     (r"^/sync/events", "Field notes"), (r"^/sync/media|/media$", "A photo"),
                     (r"^/sync/vault", "A vault paper"), (r"^/map/(split|merge)", "Areas split or joined"),
                     (r"^/map/shapes/\w+/[^/]+/revert", "A shape put back"), (r"^/map/shapes/", "A shape changed"),
                     (r"^/plants/", "A plant changed"), (r"^/tasks", "A task"), (r"^/expenses", "Money and bills"),
                     (r"^/work/nursery", "Plants out of the nursery"), (r"^/work/pipes", "Watering and pipes"),
                     (r"^/certs|^/inspection", "Certification"), (r"^/changes", "Undo or redo")]:
        m = re.match(rx, p)
        if m:
            return text.format(*(g.replace("_", " ") for g in m.groups()))
    return "%s %s" % (method, p)


def _words_again(it: Dict[str, Any]) -> Dict[str, Any]:
    """A change to a journal entry that changed (or went) on the farm meanwhile, as an entry of its own."""
    try:
        words = json.loads(it["body"] or b"{}")
    except ValueError:
        words = {}
    return {"uid": str(uuid.uuid5(uuid.NAMESPACE_URL, it["id"])), "text": words.get("text") or "", "at": words.get("at")}


# ====================================================================== the front engine on a computer
class _Gate:
    """Many requests use the copy at once; refreshing it waits for them, and they wait for it."""

    def __init__(self) -> None:
        self.cv = threading.Condition()
        self.users = 0
        self.closed = False

    def enter(self) -> None:
        with self.cv:
            while self.closed:
                self.cv.wait()
            self.users += 1

    def leave(self) -> None:
        with self.cv:
            self.users -= 1
            self.cv.notify_all()

    def close(self) -> None:
        with self.cv:
            while self.closed:
                self.cv.wait()
            self.closed = True
            while self.users:
                self.cv.wait()

    def open(self) -> None:
        with self.cv:
            self.closed = False
            self.cv.notify_all()


PASS_HEADERS = ("content-type", "x-device", "x-device-name", "x-device-kind", "x-app-version", "x-base-rev",
                "x-waiting", "x-outbox-id", "x-id-seed")
BACK_HEADERS = ("content-type", "content-disposition", "x-change", "x-change-label", "cache-control")


class Front:
    """What the desktop app talks to when the farm is on the server."""

    def __init__(self, folder: str, url: str, code: str, seeds: Optional[List[str]] = None) -> None:
        self.copy = Copy(folder)
        self.remote = Remote(url, code, self.copy.state["device"], computer_name())
        self.typed_code = code
        self.code_refused = False
        self.outbox = Outbox(os.path.join(folder, "outbox.sqlite"))
        self.seeds = [s for s in (seeds or []) if s]
        self.remote.code = self.known_code() or code
        self.gate = _Gate()
        self.online = False
        self.last_error: Optional[str] = None
        self.inner: Any = None
        self.inner_code = ""
        self.inner_port = 0
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.busy: Optional[str] = None
        self.mu = threading.Lock()   # one refresh / move at a time
        self.moved: Optional[Dict[str, Any]] = None
        self.moving = False          # the farm is being moved here: nothing new is saved until it is done
        # local-first: the server makes the same ids for the same change (its /sync/hello says same_ids), kept from
        # the last time it answered so offline changes can go further too
        self.same_ids = bool(self.copy.state.get("same_ids"))
        self.again = 0.0                        # when to copy again though the stamp is the same (an older server)
        # changes the farm took that no copy here has shown yet: id -> when (kept, so a restart knows them too)
        self.sent: Dict[str, float] = self.copy.state.setdefault("sent", {})
        self.lacking: Optional[str] = None      # the server's copy (its gen) that lacks a change sent from here
        self.writes = 0                         # changes made on the copy: a refresh started before one is dropped
        # a change made on the copy is shown to the app as TOKEN_BASE + n, tied to its key (the same on the farm): the
        # copy's own numbers become the farm's at the next copy, so a number kept for "Undo" must not depend on them
        self.change_keys: Dict[int, str] = {}
        if os.path.isfile(self.copy.farm):
            self.start_inner()

    def pairing_code(self) -> str:
        """The farm's pairing code, for phones (they sync with the server): from this computer's copy."""
        if not os.path.isfile(self.copy.farm):
            return ""
        try:
            con = sqlite3.connect(self.copy.farm, timeout=10)
            try:
                r = con.execute("SELECT value FROM farm_meta WHERE key='sync_code'").fetchone()
            finally:
                con.close()
        except sqlite3.Error:
            return ""
        return str(r[0]) if r and r[0] else ""

    def known_code(self) -> str:
        """The farm's computer code, from this computer's copy or a file it left from (same farm, same code)."""
        for f in [self.copy.farm] + list(self.seeds):
            if f and os.path.isfile(f):
                try:
                    c = computer_code(f, make=False)
                except sqlite3.Error:
                    c = ""
                if c:
                    return c
        return ""

    # -------------------------------------------------- the engine on the copy
    def start_inner(self) -> None:
        from .sync import make_server, new_code
        self.inner_code = new_code()
        self.inner = make_server(self.copy.farm, self.inner_code, "127.0.0.1", 0, copy=True)
        self.inner_port = self.inner.server_address[1]
        threading.Thread(target=self.inner.serve_forever, daemon=True).start()

    def stop_inner(self) -> None:
        if self.inner is not None:
            inner, self.inner = self.inner, None
            inner.farm_sync.close()   # its jobs have ended and nothing holds the file

            def end() -> None:        # its loop only looks twice a second whether to stop: every page would wait for it
                inner.shutdown()
                inner.server_close()
            threading.Thread(target=end, daemon=True).start()

    def local(self, method: str, path: str, body: Optional[bytes], headers: Dict[str, str]
              ) -> Tuple[int, Dict[str, str], bytes]:
        if self.inner is None:
            return 503, {"content-type": "application/json"}, json.dumps({
                "error": "This computer has no copy of the farm yet, and the server can't be used just now"
                         + (": %s" % self.last_error if self.last_error else "."),
                "offline": True}).encode()
        hd = {k: v for k, v in headers.items() if k.lower() in PASS_HEADERS}
        hd["X-Farm-Code"] = self.inner_code
        c = http.client.HTTPConnection("127.0.0.1", self.inner_port, timeout=600)
        try:
            c.request(method, path, body=body, headers=hd)
            r = c.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally:
            c.close()

    def vault_open(self) -> bool:
        if self.inner is None:
            return False
        try:
            st, _h, data = self.local("GET", "/vault", None, {})
            return st == 200 and bool(json.loads(data).get("open"))
        except (OSError, ValueError):
            return False

    # -------------------------------------------------- keeping the copy fresh
    def remember_change(self, cid: int) -> Optional[int]:
        """The number the app is given for the copy's change cid: TOKEN_BASE + n, tied to the change's key."""
        c = sqlite3.connect(self.copy.farm, timeout=30)
        try:
            r = c.execute("SELECT key FROM change_actions WHERE id=?", (cid,)).fetchone()
        finally:
            c.close()
        if not r:
            return None
        tok = TOKEN_BASE + len(self.change_keys) + 1
        while tok in self.change_keys:
            tok += 1
        self.change_keys[tok] = str(r[0])
        return tok

    def undo_key(self, cid: Optional[int], want: str) -> Optional[str]:
        """The key of the change an undo/redo on the copy names (cid) or would take (the latest)."""
        if cid is not None and cid >= TOKEN_BASE:
            return self.change_keys.get(cid)
        from . import changes as _changes
        c = sqlite3.connect(self.copy.farm, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            if cid is not None:
                r = c.execute("SELECT key FROM change_actions WHERE id=?", (cid,)).fetchone()
                return str(r[0]) if r else None
            a = _changes.next_undo(c) if want == "undo" else _changes.next_redo(c)
            return str(a["key"]) if a else None
        finally:
            c.close()

    @property
    def local_first(self) -> bool:
        return self.same_ids and self.inner is not None and not self.moved and not os.environ.get("FARMSTORIES_NO_LOCAL_FIRST")

    def state(self) -> Dict[str, Any]:
        s = self.copy.state
        return {"mode": "server", "server": self.remote.url, "online": self.online, "copied_at": s.get("copied_at"),
                "server_seen_at": s.get("server_seen_at"), "busy": self.busy, "progress": self.copy.progress,
                "error": self.last_error, "has_copy": self.inner is not None, "outbox": self.outbox.items(),
                "waiting": self.outbox.waiting(), "home": s.get("home"), "moved": self.moved,
                "computer": self.remote.name, "folder": self.copy.dir, "file": self.copy.farm, "computer_code": self.known_code(),
                "pairing_code": self.pairing_code(),
                "code_refused": self.code_refused, "local_first": self.local_first,
                "failed": self.outbox.failed_count(), "news_at": s.get("news_at")}

    def keeper(self) -> None:
        while not self.stopping.is_set():
            try:
                self.tick()
            except Exception as ex:  # noqa: BLE001 - the loop goes on
                self.last_error = str(ex)
                print("copy: %s" % ex)
            self.wake.wait(LOOK_EVERY if self.local_first and self.online else PROBE_EVERY)
            self.wake.clear()

    def check(self) -> Optional[Dict[str, Any]]:
        """Ask the server where the home is: sets online (and why not); the home when online."""
        try:
            st, home = self.remote.json("GET", "/sync/home", timeout=10)
        except Offline as ex:
            self.online = False
            self.last_error = None if self.inner is not None else "The server can't be reached: %s" % ex
            return None
        if st in (401, 403):
            self.online = False
            self.code_refused = True
            self.last_error = ("The server needs the farm's computer code. On the server, run `farmstories computer-code "
                               "FARM` (or look in Settings › Your farm on the computer that sent the farm there), then "
                               "choose \"Change my server…\" and type it.") if st == 403 else (
                "The server's code is not right. Choose \"Change my server…\" and type the farm's computer code.")
            return None
        self.code_refused = False
        self.online = st == 200
        if not self.online:
            self.last_error = None if self.inner is not None else "The server answered %d." % st
            return None
        self.last_error = None
        try:
            st2, hello = self.remote.json("GET", "/sync/hello", timeout=10)
            same = st2 == 200 and isinstance(hello, dict) and hello.get("same_ids") == 1
        except Offline:
            same = self.same_ids
        if same != self.same_ids:
            self.same_ids = same
            self.copy.state["same_ids"] = same
            self.copy.save()
        return home

    def tick(self) -> None:
        if self.moved:
            return
        home = self.check()
        if home is None:
            return
        self.copy.state["server_seen_at"] = _now()
        self.copy.state["home"] = home
        self.copy.save()
        self.send_outbox()
        due = time.time() - float(self.copy.state.get("copied_ts") or 0) > REFRESH_EVERY
        if self.local_first and not due:
            # has the farm changed since the copy (a phone, the server's own jobs)? Only then copy the changed pieces
            try:
                st, got = self.remote.json("GET", "/sync/stamp", timeout=10)
                if st == 200 and isinstance(got, dict) and got.get("stamp") != self.copy.state.get("stamp"):
                    due = True
            except Offline:
                self.online = False
                return
        if self.again and time.time() > self.again:
            self.again, due = 0.0, True
        if (due or self.inner is None or self.copy.state.get("want")) and self.outbox.waiting() == 0:
            self.refresh()

    def refresh(self) -> None:
        with self.mu:
            if self.moved:
                return
            self.busy = "copying"
            try:
                stamp = None
                try:
                    st, got = self.remote.json("GET", "/sync/stamp", timeout=10)
                    stamp = got.get("stamp") if st == 200 and isinstance(got, dict) else None
                except Offline:
                    pass
                made = self.writes
                new, info = self.copy.fetch_farm(self.remote, self.seeds, self.lacking if self.lately_sent() else None)
                if not new:
                    self.copy.state["want"] = True   # the server has not made a newer copy yet
                    return
                if self.lacks_sent(new):
                    # the server's copy is from before a change it took from here (it makes one a minute at most):
                    # putting it in place would take that change off the screen. This one stays; the next look asks again.
                    os.remove(new)
                    self.lacking = info["gen"]
                    self.copy.state["want"] = True
                    return
                if not self.swap(new, made):
                    self.copy.state["want"] = True   # a change was made here meanwhile: send it, then copy again
                    self.wake.set()
                    return
                if info.get("stamp"):
                    stamp = info["stamp"]            # the copy's own, not that of a farm already further on
                elif info["gen"] != self.copy.state.get("gen"):
                    self.again = time.time() + COPY_MIN_AGE + 10   # an older server doesn't say, so look once more
                self.copy.state["stamp"] = stamp
                if not stamp or stamp != self.copy.state.get("own_stamp"):
                    self.copy.state["news_at"] = _now()   # changes made elsewhere: the app reloads its pages
                media_seeds = [files_root(s.replace(".on-server", ""), "media") for s in self.seeds]
                vault_seeds = [files_root(s.replace(".on-server", ""), "vault") for s in self.seeds]
                self.copy.fetch_files(self.remote, "vault", vault_seeds)
                self.copy.fetch_files(self.remote, "media", media_seeds)
                self.copy.state.update({"copied_at": _now(), "copied_ts": time.time(), "gen": info["gen"],
                                        "server_made": info.get("made"), "want": False})
                self.copy.save()
                self.last_error = None
            finally:
                self.busy = None
                self.copy.progress = {}

    def lately_sent(self) -> List[str]:
        return [k for k, at in list(self.sent.items()) if 0 <= time.time() - at < 5 * max(COPY_MIN_AGE, 60)]

    def lacks_sent(self, new: str) -> bool:
        """Is a change this computer sent missing from the fetched copy? The farm keeps the ids of the changes it took
        (sync_requests). After some minutes a change counts as there: a server that keeps no id must not stop the copies."""
        sent = self.lately_sent()
        if not sent:
            self.sent.clear()
            return False
        c = sqlite3.connect(new)
        try:
            lacks = [k for k in sent if not c.execute("SELECT 1 FROM sync_requests WHERE id=?", (k,)).fetchone()]
        except sqlite3.Error:   # no such table: from before the farm took anything from a computer
            lacks = sent
        finally:
            c.close()
        if not lacks:
            for k in sent:
                self.sent.pop(k, None)
        return bool(lacks)

    def swap(self, new: str, made: Optional[int] = None) -> bool:
        """Put the fetched copy in place. False (and nothing changed) when a change was made on the copy since the
        fetch began (made: the count of changes then): it would vanish until the next copy."""
        self.gate.close()
        try:
            if made is not None and (self.writes != made or self.outbox.waiting()):
                try:
                    os.remove(new)
                except OSError:
                    pass
                return False
            self.stop_inner()
            for x in ("-wal", "-shm"):
                if os.path.exists(self.copy.farm + x):
                    os.remove(self.copy.farm + x)
            os.replace(new, self.copy.farm)
            self.start_inner()
            return True
        finally:
            self.gate.open()

    def send_outbox(self) -> None:
        sent = 0
        try:
            sent = self._send_outbox()
        finally:
            if sent:
                self.copy.save()
                # the farm's stamp with this computer's own changes in: a copy at this stamp brings nothing new to show
                try:
                    st, got = self.remote.json("GET", "/sync/stamp", timeout=10)
                    if st == 200 and isinstance(got, dict):
                        self.copy.state["own_stamp"] = got.get("stamp")
                except Offline:
                    pass

    def _send_outbox(self) -> int:
        n = 0
        for it in self.outbox.items():
            it = self.outbox.one(it["id"]) or it   # one body in memory at a time
            if it["state"] != "waiting" or "body" not in it:
                continue
            hd = json.loads(it["headers"] or "{}")
            hd["X-Outbox-Id"] = it["id"]
            try:
                st, _h, data = self.remote.request(it["method"], it["path"], it["body"], hd, timeout=300)
            except Offline:
                self.online = False
                return n
            try:
                out = json.loads(data or b"{}")
            except ValueError:
                out = {}
            if st < 300:
                self.sent[it["id"]] = time.time()
                self.outbox.done(it["id"])
                self.copy.state["want"] = True   # the copy catches up with what the farm made of it
                n += 1
                continue
            if st == 409 and isinstance(out, dict) and out.get("home"):
                return n   # the farm moved: keep everything waiting
            if st >= 500:
                return n
            p = it["path"].split("?", 1)[0]
            if it["method"] == "PUT" and re.fullmatch(r"/journal/[0-9a-zA-Z-]{8,64}", p) and st in (404, 409):
                # changed (or removed) on the farm meanwhile: these words become an entry of their own
                again = _words_again(it)
                try:
                    st2, _o = self.remote.json("POST", "/journal", again, headers={"X-Outbox-Id": it["id"] + "-new"})
                except Offline:
                    self.online = False
                    return n
                if st2 < 300:
                    self.sent[it["id"] + "-new"] = time.time()
                    self.outbox.done(it["id"])
                    n += 1
                    continue
            self.outbox.failed(it["id"], (out.get("error") if isinstance(out, dict) else None) or "the server said %d" % st)
        return n

    # -------------------------------------------------- vault changes made here go to the server
    def push_vault_paper(self, uid: str) -> None:
        c = sqlite3.connect(self.copy.farm, timeout=60)
        c.row_factory = sqlite3.Row
        try:
            r = c.execute("SELECT * FROM docs WHERE uid=?", (uid,)).fetchone()
        finally:
            c.close()
        if not r or not r["vault"]:
            return
        row = {k: r[k] for k in r.keys() if k != "fid"}
        key = vault_key(self.vault_meta())
        fname = str(row.get("file") or "")
        p = safe_path(self.copy.root("vault"), fname)
        with open(p, "rb") as f:
            data = f.read()
        self.outbox.add("PUT", "/sync/copy/file?set=vault&name=%s" % quote(fname),
                        {"Content-Type": "application/octet-stream"}, data, "A vault paper (locked)")
        self.outbox.add("POST", "/sync/vault/put", {"Content-Type": "application/json"},
                        json.dumps({"row": row, "key": key}).encode(), "A vault paper")

    def push_vault_meta(self, old: Optional[str]) -> str:
        c = sqlite3.connect(self.copy.farm, timeout=60)
        try:
            r = c.execute("SELECT value FROM farm_meta WHERE key='vault'").fetchone()
        finally:
            c.close()
        return self.outbox.add("POST", "/sync/vault/meta", {"Content-Type": "application/json"},
                               json.dumps({"old": old, "new": r[0] if r else None}).encode(), "The vault's password")

    def drop_vault(self) -> None:
        """Take back a vault just made here: the farm has another one already."""
        self.local("POST", "/vault/lock", b"{}", {"Content-Type": "application/json"})
        c = sqlite3.connect(self.copy.farm, timeout=60)
        try:
            c.execute("DELETE FROM farm_meta WHERE key='vault'")
            c.commit()
        finally:
            c.close()

    def vault_meta(self) -> Optional[str]:
        if not os.path.isfile(self.copy.farm):
            return None
        c = sqlite3.connect(self.copy.farm, timeout=60)
        try:
            r = c.execute("SELECT value FROM farm_meta WHERE key='vault'").fetchone()
            return r[0] if r else None
        finally:
            c.close()

    # -------------------------------------------------- make this computer the farm's home
    def take_home(self, folder: str) -> Dict[str, Any]:
        """The server lets go (if it answers) or this copy takes over; the farm becomes folder/farm.gpkg here."""
        with self.mu:
            if self.moved:
                raise ValueError("This computer is already the farm's home: %s" % self.moved["farm"])
            dest = os.path.join(folder, "farm.gpkg")
            if os.path.exists(dest):
                raise ValueError("There is already a farm.gpkg in %s. Choose an empty folder." % folder)
            os.makedirs(folder, exist_ok=True)
            reached = False
            home_before = self.copy.state.get("home") or {"number": 0}
            try:
                st, got = self.remote.json("GET", "/sync/home", timeout=10)
                reached = st == 200
                if reached:     # a proxy's "502" says nothing about the home: the number known from before counts
                    home_before = got
            except Offline:
                reached = False
            self.busy = "moving the farm here"
            self.moving = True
            self.gate.close()   # a save under way is in the outbox before this goes on; later ones are refused
            self.gate.open()
            try:
                if reached:
                    already = home_before.get("where") == "computer" and home_before.get("device") == self.remote.device
                    late: List[Dict[str, Any]] = []
                    if already:     # let go already, the last time this was tried: it takes no changes any more, so what
                        home = dict(home_before)    # was saved here since is made again on the farm once it is here
                        late = [x for x in self.outbox.items(with_body=True) if x["state"] == "waiting"]
                    else:
                        self.send_outbox()
                        if self.outbox.waiting():
                            raise RuntimeError("Some changes from this computer could not be sent yet. Try again in a "
                                               "minute, or look at the outbox.")
                        out = self.remote.ok("POST", "/sync/home/release", {"device": self.remote.device,
                                                                         "name": self.remote.name}, timeout=600)
                        home = dict(out["home"])
                    new, _info = self.copy.fetch_farm(self.remote, self.seeds)
                    self.swap(new)
                    self.copy.fetch_files(self.remote, "vault", [])
                    self.copy.fetch_files(self.remote, "media", [])
                    self.play(late)
                    how = "moved"
                else:
                    home = {"where": "computer", "device": self.remote.device, "name": self.remote.name,
                            "since": _now(), "number": int(home_before.get("number") or 0) + 1, "from": "takeover",
                            # the server's own time for the copy: what it took while the photos came across is later than this
                            "copy_of": self.copy.state.get("server_made") or self.copy.state.get("copied_at"), "server": self.remote.url,
                            "old_server_pending": True}
                    how = "took over"
                self.gate.close()
                try:
                    self.stop_inner()
                    consistent_copy(self.copy.farm, dest)
                    c = sqlite3.connect(dest)
                    try:
                        set_home(c, home)
                        c.commit()
                    finally:
                        c.close()
                    check_farm(dest)
                    for which in SETS:
                        src, dst = self.copy.root(which), files_root(dest, which)
                        if os.path.isdir(src):
                            shutil.copytree(src, dst, dirs_exist_ok=True)
                    self.outbox.clear_waiting()   # what waited is in the copy, so in the farm now
                    self.moved = {"farm": dest, "how": how, "home": home, "failed": self.outbox.failed_count()}
                    self.copy.state["moved"] = self.moved
                    self.copy.save()
                finally:
                    self.gate.open()
                return self.moved
            finally:
                self.busy = None
                self.moving = False

    def play(self, items: List[Dict[str, Any]]) -> None:
        """Make changes that waited on the farm just fetched, in their order. They stay in the outbox until the move is
        through (cut short, the farm is fetched and they are made again); one it refuses is marked, as when sending."""
        for it in items:
            c = sqlite3.connect(self.copy.farm, timeout=60)
            try:
                _requests_table(c)
                if c.execute("SELECT 1 FROM sync_requests WHERE id=?", (it["id"],)).fetchone():
                    continue    # the server had taken it; only its answer was lost
                p = it["path"].split("?", 1)[0]
                if p == "/sync/copy/file":
                    continue    # the locked file is here already: only its row is missing
                if p in ("/sync/vault/put", "/sync/vault/meta"):
                    try:
                        st, out = (vault_put if p == "/sync/vault/put" else vault_set)(c, json.loads(it["body"] or b"{}"))
                    except ValueError as ex:
                        st, out = 400, {"error": str(ex)}
                    if st >= 300:
                        self.outbox.failed(it["id"], str(out.get("error") or st))
                    continue
            finally:
                c.close()
            st, _h, data = self.local(it["method"], it["path"], it["body"], json.loads(it["headers"] or "{}"))
            if st in (404, 409) and it["method"] == "PUT" and re.fullmatch(r"/journal/[0-9a-zA-Z-]{8,64}", p):
                again = _words_again(it)
                st, _h, data = self.local("POST", "/journal", json.dumps(again).encode(), {"Content-Type": "application/json"})
            if st >= 300:
                try:
                    why = json.loads(data or b"{}").get("error")
                except (ValueError, AttributeError):
                    why = None
                self.outbox.failed(it["id"], why or "the farm said %d" % st)


def _send_raw(h: BaseHTTPRequestHandler, status: int, headers: Dict[str, str], data: bytes) -> None:
    h.send_response(status)
    origin = h.headers.get("Origin", "")
    from .sync import DESKTOP_ORIGINS
    if origin in DESKTOP_ORIGINS:
        h.send_header("Access-Control-Allow-Origin", origin)
        h.send_header("Vary", "Origin")
        h.send_header("Access-Control-Expose-Headers", "X-Change, X-Change-Label, X-Waiting-To-Send, X-Offline")
    for k, v in headers.items():
        if k.lower() in BACK_HEADERS or k.startswith("X-"):
            h.send_header(k, v)
    h.send_header("Content-Length", str(len(data)))
    h.end_headers()
    h.wfile.write(data)


def _js(h: BaseHTTPRequestHandler, status: int, body: Any, extra: Optional[Dict[str, str]] = None) -> None:
    hd = {"Content-Type": "application/json; charset=utf-8"}
    hd.update(extra or {})
    _send_raw(h, status, hd, _plain.dumps(body).encode())


def make_front(front: Front, code: str, host: str = "127.0.0.1", port: int = 8787) -> ThreadingHTTPServer:
    from .docs import VAULT_KINDS
    import hmac

    class H(BaseHTTPRequestHandler):
        server_version = "FarmStoriesCopy/0.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            print("%s %s" % (self.address_string(), fmt % args))

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            origin = self.headers.get("Origin", "")
            from .sync import DESKTOP_ORIGINS
            if origin in DESKTOP_ORIGINS:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Farm-Code, X-Device, X-Device-Name, "
                             "X-Device-Kind, X-App-Version, X-Waiting, X-Base-Rev")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            self.route()

        def do_POST(self) -> None:
            self.route()

        def do_PUT(self) -> None:
            self.route()

        def do_DELETE(self) -> None:
            self.route()

        def route(self) -> None:
            from .sync import plain_code
            path = urlsplit(self.path).path
            if path == "/sync/hello":
                return _js(self, 200, {"app": "Farm Stories", "copy": True})
            if not hmac.compare_digest(plain_code(self.headers.get("X-Farm-Code")).encode(), code.encode()):
                return _js(self, 401, {"error": "pairing code needed"})
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n > 0 else None
            m = self.command
            try:
                if path.startswith("/sync/copy/") or path == "/sync/home/take":
                    return self.own(m, path, body)
                if front.moved:
                    return _js(self, 409, {"error": "The farm's home is now this computer (%s). Open it from the "
                                           "farm switcher." % front.moved["farm"], "moved": front.moved})
                if front.moving and m != "GET":
                    return self.wait_for_the_move()
                if path == "/vault" or path.startswith("/vault/"):
                    return self.vault(m, path, body)
                if m == "GET" and front.inner is not None and (
                        path.startswith("/farm/media/") and os.path.isfile(
                            os.path.join(front.copy.root("media"), unquote(path[len("/farm/media/"):])))
                        or path.startswith("/docs") and front.vault_open()):
                    return self.on_copy(m, body)
                if m == "PUT" and path == "/docs/upload":
                    q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
                    if q.get("kind") in VAULT_KINDS or q.get("vault") in ("1", "true"):
                        return self.vault_paper(body)
                if m == "GET" and path == "/claude/setup":   # Claude Desktop starts this computer's engine
                    from .connector import desktop_config
                    return _js(self, 200, {"config": desktop_config()})
                ai = path == "/ai" or path.startswith("/ai/")   # AI settings live where the AI runs: the server
                if front.local_first and (m == "GET" and not ai or local_first_ok(m, self.path)):
                    return self.offline(m, path, body)   # made here at once; the farm gets it behind the scenes
                if front.online:
                    try:
                        st, hd, data = front.remote.request(m, self.path, body, self.passed(), timeout=600)
                        return _send_raw(self, st, hd, data)
                    except Offline:
                        front.online = False
                        front.wake.set()
                return self.offline(m, path, body)
            except Exception as ex:  # noqa: BLE001
                return _js(self, 500, {"error": str(ex)})

        def wait_for_the_move(self) -> None:
            return _js(self, 409, {"error": "The farm is being moved to this computer just now. Wait a minute, then save again."})

        def passed(self) -> Dict[str, str]:
            return {k: v for k, v in self.headers.items() if k.lower() in PASS_HEADERS}

        def on_copy(self, m: str, body: Optional[bytes]) -> None:
            front.gate.enter()
            try:
                st, hd, data = front.local(m, self.path, body, dict(self.headers.items()))
            finally:
                front.gate.leave()
            hd["X-Offline"] = "0" if front.online else "1"
            return _send_raw(self, st, hd, data)

        def offline(self, m: str, path: str, body: Optional[bytes]) -> None:
            """On the copy: offline, or online when local-first. A change is made here at once and kept in the outbox,
            sent with the same X-Id-Seed so the farm makes the same rows."""
            if m == "GET":
                return self.on_copy(m, body)
            same = front.same_ids
            if not (local_first_ok(m, self.path) if same else offline_ok(m, self.path)):
                return _js(self, 503, {"error": "Needs the farm: you are offline. This change can be made once the "
                                       "server answers again.", "offline": True}, {"X-Offline": "1"})
            fixed = give_ids(m, self.path, body or b"", same)
            if fixed is None:
                return _js(self, 503, {"error": "Needs the farm: you are offline. Changing what is already there "
                                       "waits for the server.", "offline": True}, {"X-Offline": "1"})
            oid = str(uuid.uuid4())
            send_path = local_path = self.path
            mu = re.fullmatch(r"/changes(?:/(\d{1,12}))?/(undo|redo)", path)
            front.gate.enter()
            try:
                if front.moving:
                    return self.wait_for_the_move()
                if mu:
                    # undo by the change's key: the copy's numbers are not the farm's
                    key = front.undo_key(int(mu.group(1)) if mu.group(1) else None, mu.group(2))
                    if key is None:
                        return _js(self, 409, {"error": "Nothing to undo." if mu.group(2) == "undo" else "Nothing to redo."})
                    send_path = local_path = "/changes/k/%s/%s" % (key, mu.group(2))
                hd_in = dict(self.headers.items())
                if same:
                    hd_in["X-Id-Seed"] = oid
                st, hd, data = front.local(m, local_path, fixed, hd_in)
                if st < 300:
                    kept = self.passed()
                    if same:
                        kept["X-Id-Seed"] = oid
                    front.outbox.add(m, send_path, kept, fixed, _label(m, self.path), oid)
                    front.writes += 1
                    if same and hd.get("x-change", "").isdigit():
                        tok = front.remember_change(int(hd["x-change"]))
                        if tok:
                            hd["x-change"] = str(tok)
            finally:
                front.gate.leave()
            if not same:
                hd.pop("x-change", None)   # undo is for the farm itself, not the copy
            hd["X-Waiting-To-Send"] = str(front.outbox.waiting())
            hd["X-Offline"] = "0" if front.online else "1"
            if front.online:
                front.wake.set()           # send it now, behind the scenes
            return _send_raw(self, st, hd, data)

        def vault(self, m: str, path: str, body: Optional[bytes]) -> None:
            first = m == "POST" and path == "/vault/setup"
            if first and front.check() is None:
                # two computers offline could each make a vault, and the papers locked in one of them were lost
                return _js(self, 503, {"error": "Setting up the vault needs the farm: you are offline. Do it once the "
                                       "server answers again.", "offline": True}, {"X-Offline": "1"})
            oid = ""
            front.gate.enter()
            try:
                if front.moving and m != "GET":
                    return self.wait_for_the_move()
                before = front.vault_meta() if m == "POST" else None
                st, hd, data = front.local(m, self.path, body, dict(self.headers.items()))
                if m == "POST" and st < 300 and path in ("/vault/setup", "/vault/password", "/vault/recover"):
                    if front.vault_meta() != before:
                        oid = front.push_vault_meta(before)
                        front.writes += 1
            finally:
                front.gate.leave()
            if oid and front.online:
                front.send_outbox()
            if oid and first and any(x["id"] == oid and x["state"] == "failed" for x in front.outbox.items()):
                front.gate.enter()
                try:
                    front.drop_vault()
                finally:
                    front.gate.leave()
                front.outbox.done(oid)
                front.copy.state["want"] = True
                front.wake.set()
                return _js(self, 409, {"error": "The farm's vault was set up on another computer already. Wait until this "
                                       "computer has copied the farm, then open the vault with that password."})
            return _send_raw(self, st, hd, data)

        def vault_paper(self, body: Optional[bytes]) -> None:
            front.gate.enter()
            try:
                if front.moving:
                    return self.wait_for_the_move()
                st, hd, data = front.local("PUT", self.path, body, dict(self.headers.items()))
                if st < 300:
                    try:
                        uid = json.loads(data).get("uid")
                        if uid:
                            front.push_vault_paper(uid)
                            front.writes += 1
                    except (ValueError, OSError) as ex:
                        print("vault paper not sent yet: %s" % ex)
            finally:
                front.gate.leave()
            if st < 300 and front.online:
                front.send_outbox()
            return _send_raw(self, st, hd, data)

        def own(self, m: str, path: str, body: Optional[bytes]) -> None:
            if m == "GET" and path == "/sync/copy/state":
                return _js(self, 200, front.state())
            if m == "GET" and path == "/sync/copy/outbox":
                return _js(self, 200, {"items": front.outbox.items()})
            if m == "POST" and path == "/sync/copy/refresh":
                front.copy.state["want"] = True
                front.wake.set()
                return _js(self, 200, {"ok": True})
            mm = re.fullmatch(r"/sync/copy/outbox/([0-9a-f-]{36})/drop", path)
            if m == "POST" and mm:
                front.outbox.done(mm.group(1))
                return _js(self, 200, {"items": front.outbox.items()})
            if m == "POST" and path == "/sync/home/take":
                b = json.loads(body or b"{}")
                folder = str(b.get("folder") or "").strip()
                if not folder:
                    return _js(self, 400, {"error": "choose a folder for the farm"})
                try:
                    return _js(self, 200, front.take_home(folder))
                except (ValueError, RuntimeError) as ex:
                    return _js(self, 409, {"error": str(ex)})
            return _js(self, 404, {"error": "not found"})

    srv = ThreadingHTTPServer((host, port), H)
    srv.front = front  # type: ignore[attr-defined]
    return srv


def serve_copy(folder: str, url: str, server_code: str, code: str, host: str, port: int,
               seeds: Optional[List[str]] = None) -> ThreadingHTTPServer:
    front = Front(folder, url, server_code, seeds)
    front.check()   # once before the app asks anything: else its first questions find "offline, no copy" (a race
    #                 seen on a Windows laptop over Tailscale, where the server takes a second to answer)
    srv = make_front(front, code, host, port)
    threading.Thread(target=front.keeper, daemon=True).start()
    return srv


# ====================================================================== a computer that is the home
def server_from_env(farm: Optional[str] = None) -> Optional[Remote]:
    """The server this computer's farm goes to. It is the same farm, so the farm's own computer code opens it; the
    code typed in the app is used only when the farm here has none."""
    url, code = os.environ.get("FARMSTORIES_SERVER_URL"), os.environ.get("FARMSTORIES_SERVER_CODE")
    if farm:
        code = computer_code(farm, make=False) or code
    if not url or not code:
        return None
    dev = os.environ.get("FARMSTORIES_DEVICE") or "computer-" + hashlib.sha256(computer_name().encode()).hexdigest()[:16]
    return Remote(url, code, dev, computer_name())


def send_home(sync: Any, remote: Remote, progress: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """This computer is the home: send the farm to the server, which becomes the home again. The farm file here is
    then renamed <farm>.on-server, so it can't be opened by mistake."""
    farm = sync.farm_path
    st, theirs = remote.json("GET", "/sync/home", timeout=15)
    if st != 200:
        raise RuntimeError("the server didn't answer (%d)" % st)
    con = sqlite3.connect(farm, timeout=60)
    try:
        mine = home_of(con, "computer")
    finally:
        con.close()
    note = _sending_note(sync)
    if theirs.get("where") == "server":
        if mine.get("where") == "server" or note and _arrived(theirs, note):   # sent already; only the answer was lost
            _note_sending(sync, None, dict(theirs, where="server"))
            return {"home": theirs, "farm": farm}
        raise RuntimeError("the server is already the farm's home")
    if note:    # the server never put it in place: this computer is still the home
        _note_sending(sync, None)
    for which in SETS:
        send_files(remote, which, files_root(farm, which))
    tmp = farm + ".sending"
    consistent_copy(farm, tmp)
    try:
        hashes, sha, size = piece_hashes(tmp), file_sha(tmp), os.path.getsize(tmp)
        number = max(int(mine.get("number") or 0), int(theirs.get("number") or 0)) + 1
        need = remote.ok("POST", "/sync/home/receive/start", {"size": size, "sha256": sha, "hashes": hashes,
                                                               "number": number, "device": remote.device}, timeout=600)["need"]
        if progress is not None:
            progress.update({"stage": "farm", "done": 0, "total": len(need) * PIECE})
        with open(tmp, "rb") as f:
            i = 0
            while i < len(need):
                start, n = need[i], 1
                while i + n < len(need) and need[i + n] == start + n and n < MAX_RUN:
                    n += 1
                f.seek(start * PIECE)
                data = f.read(n * PIECE)
                s2, _h, out = remote.request("PUT", "/sync/home/receive/piece?from=%d" % start, data,
                                             {"Content-Type": "application/octet-stream"}, timeout=600)
                if s2 >= 400:
                    raise RuntimeError("the server would not take a piece: %s" % out[:200])
                if progress is not None:
                    progress["done"] += len(data)
                i += n
        # kept before the last step: when its answer is lost, nobody knows which of the two is the home
        _note_sending(sync, {"number": number, "at": _now()})
        try:
            out = remote.ok("POST", "/sync/home/receive/finish", {}, timeout=600)
        except (Offline, RuntimeError, ValueError):
            try:
                s4, now_at = remote.json("GET", "/sync/home", timeout=15)
            except Offline:
                s4, now_at = 0, {}
            if s4 != 200:
                raise RuntimeError("The line dropped just as the farm reached your server, so it isn't known yet which of "
                                   "the two has it. Press Send it again once the server answers. Until then nothing can be "
                                   "saved here, so nothing is lost.")
            if not _arrived(now_at, {"number": number}):
                _note_sending(sync, None)
                raise
            out = {"home": now_at}
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    home = dict(out["home"])
    _note_sending(sync, None, dict(home, where="server"))
    return {"home": home, "farm": farm}


def _arrived(theirs: Dict[str, Any], note: Dict[str, Any]) -> bool:
    """Is the server the home because of this very sending?"""
    return (theirs.get("where") == "server" and theirs.get("from") == "computer"
            and int(theirs.get("number") or 0) == int(note.get("number") or 0))


def keep_here(sync: Any, remote: Optional[Remote]) -> Dict[str, Any]:
    """The last answer of a sending never came and the server doesn't come back: this computer stays the home. Should
    the server turn up after all as the home, it steps down and what it took comes here, as after a takeover."""
    note = _sending_note(sync)
    if not note:
        raise ValueError("the farm is on this computer already")
    con = sqlite3.connect(sync.farm_path, timeout=60)
    try:
        mine = home_of(con, "computer")
    finally:
        con.close()
    home = dict(mine, where="computer", number=int(note.get("number") or 0) + 1, since=_now(), copy_of=note.get("at"),
                old_server_pending=True, **{"from": "takeover"})
    _note_sending(sync, None, home)
    if remote is not None:
        watch_old_server(sync)
    return {"home": home}


def step_down_old_server(sync: Any, remote: Remote) -> Optional[Dict[str, Any]]:
    """After a takeover: once the old server answers and still thinks it is the home, it steps down, and the entries
    it took after this computer's copy are brought here (new rows only; nothing here is overwritten)."""
    con = sqlite3.connect(sync.farm_path, timeout=60)
    try:
        mine = home_of(con, "computer")
    finally:
        con.close()
    if not mine.get("old_server_pending"):
        return None
    try:
        st, theirs = remote.json("GET", "/sync/home", timeout=10)
    except Offline:
        return None
    if st != 200:
        return None
    result: Dict[str, Any] = {"at": _now()}
    number = int(mine.get("number") or 0)
    if theirs.get("where") == "server":
        if int(theirs.get("number") or 0) >= number:
            if str(theirs.get("since") or "") >= str(mine.get("since") or ""):
                print("old server: it is the farm's home again since %s; left alone" % theirs.get("since"))
                return None     # sent there by another computer after this one took over
            number = int(theirs.get("number") or 0) + 1     # it was the home before, whatever number this one knew
        remote.ok("POST", "/sync/home/step-down", {"device": remote.device, "name": remote.name,
                                                    "number": number, "since": mine.get("since")})
        result["stepped_down"] = True
    since = str(mine.get("copy_of") or mine.get("since"))
    try:   # some minutes before: the copy took a while to make, and what is here already is left alone
        since = (dt.datetime.strptime(since, "%Y-%m-%dT%H:%M:%SZ") - dt.timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        pass
    got = remote.ok("GET", "/sync/home/since?t=%s" % quote(since), timeout=300)
    with sync.lock:
        con = sqlite3.connect(sync.farm_path, timeout=60)
        try:
            added = take_rows(con, got)
            mine = home_of(con, "computer")
            for k, v in ((mine.get("old_server") or {}).get("added") or {}).items():    # from a try the line cut short
                added[k] = added.get(k, 0) + v
            mine.update(number=max(number, int(mine.get("number") or 0)), old_server=dict(result, added=added))
            set_home(con, mine)
            con.commit()
        finally:
            con.close()
    # Only once the files are here too is it done: cut short, it all runs again (rows here already are left alone).
    if True:
        for which in SETS:
            root = files_root(sync.farm_path, which)
            lst = remote.ok("GET", "/sync/copy/files?set=" + which, timeout=120)["files"]
            for x in lst:
                p = safe_path(root, x["name"])
                if os.path.exists(p):
                    continue
                s3, _h, data = remote.request("GET", "/sync/copy/file?set=%s&name=%s" % (which, quote(x["name"])),
                                              timeout=600)
                if s3 == 200:
                    os.makedirs(os.path.dirname(p), exist_ok=True)
                    with open(p + ".part", "wb") as f:
                        f.write(data)
                    os.replace(p + ".part", p)
                elif s3 != 404:     # gone from there since the list was made: nothing to wait for
                    raise RuntimeError("%s not fetched (%d)" % (x["name"], s3))
    with sync.lock:
        con = sqlite3.connect(sync.farm_path, timeout=60)
        try:
            mine = home_of(con, "computer")
            mine.pop("old_server_pending", None)
            set_home(con, mine)
            con.commit()
        finally:
            con.close()
        sync.home = mine
    result["added"] = added
    print("old server: %s" % json.dumps(result))
    return result


def watch_old_server(sync: Any) -> None:
    remote = server_from_env(sync.farm_path)
    if remote is None:
        return

    def loop() -> None:
        while not sync.stopping.wait(5):
            try:
                if step_down_old_server(sync, remote) is not None:
                    return
                con = sqlite3.connect(sync.farm_path, timeout=30)
                try:
                    if not home_of(con, "computer").get("old_server_pending"):
                        return
                finally:
                    con.close()
            except Exception as ex:  # noqa: BLE001 - try again later
                print("old server: %s" % ex)
            if sync.stopping.wait(600):
                return
    sync._watch(loop)


def handle_home_post(sync: Any, h: Any) -> bool:
    """POST /sync/home/send on a computer that is the home; GET /sync/home/send for its progress."""
    path = urlsplit(h.path).path
    if path not in ("/sync/home/send", "/sync/home/keep"):
        return False
    if not h._here():   # the farmer at this computer, never a phone on the farm Wi-Fi
        h._send(403, {"error": "The farm is sent to the server from this computer's own screen."})
        return True
    remote = server_from_env(sync.farm_path)
    if path == "/sync/home/keep":
        try:
            h._send(200, keep_here(sync, remote))
        except ValueError as ex:
            h._send(409, {"error": str(ex)})
        return True
    if remote is None:
        h._send(400, {"error": "This computer doesn't know the server. Use the farm on my server once first."})
        return True
    if _farmos_busy(sync):
        h._send(409, {"error": "A farmOS import is running. Send the farm once it is done."})
        return True
    if getattr(sync, "sending", None) and sync.sending.get("busy"):
        h._send(409, {"error": "already sending"})
        return True
    sync.sending = {"busy": True}
    try:
        out = send_home(sync, remote, sync.sending)
    except (RuntimeError, Offline, ValueError) as ex:
        h._send(409, {"error": str(ex)})
        return True
    finally:
        sync.sending["busy"] = False
    h._send(200, out)
    return True
