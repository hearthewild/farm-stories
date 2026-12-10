"""A new, empty farm: the farm file and its folders, ready to draw on (the desktop's "Start a new farm…")."""
from __future__ import annotations

import datetime as dt
import os
import sqlite3
import uuid
from typing import Any, Dict

from . import schema


def local_zone() -> str:
    """This computer's own time zone name (Asia/Kolkata), else its offset now (+05:30)."""
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    off = dt.datetime.now().astimezone().utcoffset() or dt.timedelta(0)
    m = int(off.total_seconds() // 60)
    return "%s%02d:%02d" % ("+" if m >= 0 else "-", abs(m) // 60, abs(m) % 60)


def new_farm(path: str, name: str, timezone: str = "") -> Dict[str, Any]:
    name = " ".join(str(name or "").split())[:80]
    if not name:
        raise ValueError("a farm needs a name")
    path = os.path.abspath(path)
    if not path.lower().endswith(".gpkg"):
        path += ".gpkg"
    for p in (path, path + ".on-server"):
        if os.path.exists(p):
            raise FileExistsError("%s is already there: choose another name or folder" % os.path.basename(p))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    try:
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        schema.create_farm_file(con, name, "desktop-" + uuid.uuid4().hex[:12], now)
        schema.upgrade(con)
        from .location import save_timezone
        save_timezone(con, timezone or local_zone())   # the farm's days are this clock's days
        con.commit()
    finally:
        con.close()
    os.replace(tmp, path)
    os.makedirs(path[:-5] + ".media", exist_ok=True)
    return {"path": path, "name": name, "timezone": timezone or local_zone()}
