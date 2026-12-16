"""Who may see what: each phone (or other device) of the farm has a role, set by the owner. No logins: a device is
already known to the farm by its id (the X-Device header every phone sends with the pairing code).

- owner: everything, and sets the others' roles.
- manager: everything except setting roles.
- worker: tells the farm what happened (work done, harvests, bills and their photos, the journal, to-dos done, the
  map) and reads what that needs (the map and plants, weather, the score, to-dos, harvests, water), but is never sent
  the farm's money (spending, sales, wages, money cards and series), can't switch valves or motors, and can't change
  settings, copies, backups or other devices.

The farm's own computers (the computer code, or this computer itself) are always the owner's.

farm_meta 'device_roles': {"new": "owner" | "worker", "devices": {device_uid: role}}. "new" is the role of a device
the owner hasn't given one; it starts as "owner", so nothing changes until the owner sets roles. Choosing "worker" for
new devices is the safer setting once workers have the pairing code: a phone that hasn't been given a role (or hides
its id) is then a worker's.

This is a fence, not a lock: a worker's phone holds the farm's pairing code, so someone who knows how could pose as
another device by sending its id. It keeps money off workers' screens and out of their phones' stores; it isn't
protection against a determined person with the code.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from typing import Any, Dict, Optional, Tuple

ROLES = ("owner", "manager", "worker")
NAMES = {"owner": "Owner", "manager": "Manager", "worker": "Worker"}
_DEV = re.compile(r"^[0-9A-Za-z_.:-]{4,64}$")

# What a worker's device may do: (methods, path pattern). Everything else is refused.
WORKER_OK = [
    ("GET", r"/sync/plants"), ("GET", r"/farm/all\.json"), ("GET", r"/farm/media/.+"), ("GET", r"/farm/score"),
    ("GET", r"/farm/weather"), ("GET", r"/farm/about"), ("GET", r"/boards"), ("GET", r"/series"),
    ("GET", r"/series/data"), ("GET", r"/work/harvests"), ("GET", r"/work/places"), ("GET", r"/tasks"),
    ("GET", r"/journal(/.*)?"), ("GET", r"/water"), ("GET", r"/talk"), ("GET", r"/sync/role"),
    ("PUT", r"/plants/[0-9A-Za-z_-]{8,64}"),   # a plant's own details (approvals.PLANT_FIELDS), not its kind's
    ("POST|PUT", r"/sync/(shapes|events)"), ("POST|PUT", r"/sync/media/.+"),
    ("POST", r"/journal"), ("PUT|DELETE", r"/journal/[0-9a-zA-Z-]{8,64}"),   # only its own: others_entry
    ("PUT", r"/journal/[0-9a-zA-Z-]{8,64}/media"), ("POST", r"/tasks/[^/]+/done"),
    ("POST", r"/expenses"), ("POST|PUT", r"/expenses/[^/]+/receipt"),
    ("POST", r"/book/(work_days|harvest_lots|irrigation_runs|compost_logs)"),
    ("POST|PUT", r"/book/[a-z_]+/[^/]+/media"),
    ("POST", r"/talk"), ("POST", r"/talk/voice"), ("POST", r"/talk/save"), ("POST", r"/talk/forget"),
    ("POST", r"/boards/layout"),
    ("GET", r"/approvals/mine"), ("POST", r"/approvals/[0-9A-Za-z_-]{8,64}/forget"),
]
_OK = [(set(m.split("|")), re.compile("^%s$" % p)) for m, p in WORKER_OK]

_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_mu = threading.Lock()
_TTL = 3.0   # seconds: roles are read again this often (a change shows within seconds)


def get(con: sqlite3.Connection) -> Dict[str, Any]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='device_roles'").fetchone()
    try:
        v = json.loads(r[0]) if r and r[0] else {}
    except ValueError:
        v = {}
    v = v if isinstance(v, dict) else {}
    devs = {k: x for k, x in (v.get("devices") or {}).items() if x in ROLES}
    return {"new": v.get("new") if v.get("new") in ("owner", "worker") else "owner", "devices": devs}


def _put(con: sqlite3.Connection, v: Dict[str, Any]) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('device_roles', ?)", (json.dumps(v),))
    con.commit()
    with _mu:
        _cache.clear()


def set_role(con: sqlite3.Connection, device: str, role: str) -> Dict[str, Any]:
    if not _DEV.match(device or ""):
        raise ValueError("which device?")
    if role not in ROLES:
        raise ValueError("a role is owner, manager or worker")
    v = get(con)
    v["devices"][device] = role
    _put(con, v)
    return get(con)


def set_new(con: sqlite3.Connection, role: str) -> Dict[str, Any]:
    if role not in ("owner", "worker"):
        raise ValueError("a new device starts as owner or worker")
    v = get(con)
    v["new"] = role
    _put(con, v)
    return get(con)


def forget(con: sqlite3.Connection, device: str) -> None:
    v = get(con)
    if v["devices"].pop(device, None) is not None:
        _put(con, v)


def role_of(farm_path: str, device: str) -> str:
    """The role of `device` on the farm at `farm_path` (read at most every few seconds)."""
    now = time.monotonic()
    with _mu:
        hit = _cache.get(farm_path)
    if not hit or now - hit[0] > _TTL:
        con = sqlite3.connect(farm_path, timeout=30)
        try:
            v = get(con)
        except sqlite3.OperationalError:
            v = {"new": "owner", "devices": {}}
        finally:
            con.close()
        with _mu:
            _cache[farm_path] = (now, v)
    else:
        v = hit[1]
    return v["devices"].get(device or "", v["new"])


def worker_may(method: str, path: str) -> bool:
    p = path.split("?")[0]
    return any(method in ms and rx.match(p) for ms, rx in _OK)


_ENTRY = re.compile(r"^/journal/([0-9a-zA-Z-]{8,64})(/media)?$")


def others_entry(con: sqlite3.Connection, method: str, path: str, device: str) -> bool:
    """Would this change or delete a journal entry another device wrote? (One that isn't there is the route's to answer.)"""
    m = _ENTRY.match(path) if method in ("PUT", "DELETE") else None
    r = con.execute("SELECT device_uid FROM journal WHERE uid=?", (m.group(1),)).fetchone() if m else None
    return bool(r and (r[0] or "") != device)


REFUSED = ("This phone is set up as a worker's, so it isn't shown the farm's money or settings. The farm's owner can "
           "change that on the computer, in Where is my farm.")


def money_series(con: sqlite3.Connection, spec: Dict[str, Any]) -> bool:
    """Does a /series/data question ask for any money series?"""
    from . import series as _series
    money = {s.key for s in _series.catalog(con) if s.money}
    return any(str((x or {}).get("key")) in money for x in (spec.get("series") or []) if isinstance(x, dict))


def strip_places(body: Dict[str, Any]) -> Dict[str, Any]:
    """/work/places for a worker: the people without their wages."""
    out = dict(body)
    if isinstance(out.get("workers"), list):
        out["workers"] = [{k: v for k, v in w.items() if k != "day_wage"} for w in out["workers"] if isinstance(w, dict)]
    return out
