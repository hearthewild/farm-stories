"""Where the farm is, and which devices have synced with it: the desktop's "Where is my farm" strip.

Kept in the farm file, so it travels with the farm between this computer and a server (scripts/farm-server.sh hand and
back) and both show the same list:

- farm_devices: one row per phone or other computer that has talked to the farm with its pairing code: the name it
  gives (or one the farmer chose), its app version, when it was first and last seen, whether that was on this computer
  or on the server, and how many changes it still held when it last synced. Written with a plain connection, outside
  the undo log: a phone being seen is not a change to undo.
- farm_meta: server_url, handed_at, back_at (written by farm-server.sh while the farm is closed).
- <farm>.last-backup.json beside the farm file: the latest snapshot run (farmstories.snapshot writes it).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

_ID = re.compile(r"^[0-9A-Za-z_.:-]{4,64}$")
_EVERY = 60.0  # seconds: a device seen again within this is not written again (unless it synced)
_last: Dict[str, float] = {}
_mu = threading.Lock()


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def schema(con: sqlite3.Connection) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS farm_devices (
      device_uid TEXT PRIMARY KEY, name TEXT, own_name INTEGER NOT NULL DEFAULT 0, kind TEXT, app_version TEXT,
      first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, last_where TEXT, waiting INTEGER, last_sync TEXT)""")


def _clean(v: Optional[str], n: int = 60) -> Optional[str]:
    if not v:
        return None
    v = re.sub(r"[\x00-\x1f]", "", str(v)).strip()[:n]
    return v or None


def seen(farm: str, device: str, where: str, name: Optional[str] = None, kind: Optional[str] = None,
         version: Optional[str] = None, waiting: Optional[str] = None, synced: bool = False) -> bool:
    """Note that `device` talked to the farm. Returns True if it was written (throttled to once a minute a device,
    except a sync, which is always written)."""
    if not device or device == "desktop" or not _ID.match(device):
        return False
    t = time.monotonic()
    with _mu:
        if not synced and t - _last.get(device, -1e9) < _EVERY:
            return False
        _last[device] = t
    w = int(waiting) if waiting is not None and str(waiting).isdigit() else None
    now = _now()
    con = sqlite3.connect(farm, timeout=30)
    try:
        schema(con)
        con.execute(
            "INSERT INTO farm_devices (device_uid, name, kind, app_version, first_seen, last_seen, last_where, waiting, "
            "last_sync) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(device_uid) DO UPDATE SET "
            "name = CASE WHEN own_name = 1 THEN name ELSE COALESCE(excluded.name, name) END, "
            "kind = COALESCE(excluded.kind, kind), app_version = COALESCE(excluded.app_version, app_version), "
            "last_seen = excluded.last_seen, last_where = excluded.last_where, "
            "waiting = COALESCE(excluded.waiting, waiting), last_sync = COALESCE(excluded.last_sync, last_sync)",
            (device, _clean(name), _clean(kind, 20), _clean(version, 30), now, now, where, w, now if synced else None))
        con.commit()
    finally:
        con.close()
    return True


def rename(con: sqlite3.Connection, device: str, name: str) -> Dict[str, Any]:
    schema(con)
    n = _clean(name)
    if not n:
        raise ValueError("a name, please")
    if con.execute("UPDATE farm_devices SET name=?, own_name=1 WHERE device_uid=?", (n, device)).rowcount == 0:
        raise KeyError(device)
    con.commit()
    return {"ok": True, "name": n}


def forget(con: sqlite3.Connection, device: str) -> Dict[str, Any]:
    schema(con)
    if con.execute("DELETE FROM farm_devices WHERE device_uid=?", (device,)).rowcount == 0:
        raise KeyError(device)
    con.commit()
    return {"ok": True}


def listing(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    schema(con)
    rows = con.execute("SELECT device_uid, name, kind, app_version, first_seen, last_seen, last_where, waiting, last_sync "
                       "FROM farm_devices ORDER BY last_seen DESC").fetchall()
    keys = ("uid", "name", "kind", "app_version", "first_seen", "last_seen", "where", "waiting", "last_sync")
    return [dict(zip(keys, r)) for r in rows]


def backup_file(farm: str) -> str:
    return farm + ".last-backup.json"


def note_backup(farm: str, result: Dict[str, Any], ok: bool, error: Optional[str] = None) -> None:
    """Called by farmstories.snapshot after each run (best effort: never fails the snapshot)."""
    try:
        d = {"at": _now(), "ok": ok, "error": error, "stores": result.get("stores"), "failed": result.get("failed"),
             "bytes": result.get("bytes")}
        tmp = backup_file(farm) + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, backup_file(farm))
    except OSError:
        pass


def status(con: sqlite3.Connection, farm: str, remote: bool) -> Dict[str, Any]:
    meta = dict(con.execute("SELECT key, value FROM farm_meta WHERE key IN ('server_url','handed_at','back_at')")
                .fetchall())
    backup = None
    try:
        with open(backup_file(farm), encoding="utf-8") as f:
            backup = json.load(f)
    except (OSError, ValueError):
        pass
    return {"where": "server" if remote else "computer", "server_url": meta.get("server_url"),
            "handed_at": meta.get("handed_at"), "back_at": meta.get("back_at"), "backup": backup,
            "devices": listing(con), "now": _now()}
