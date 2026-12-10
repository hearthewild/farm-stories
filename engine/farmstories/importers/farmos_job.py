"""The farmOS import as a job of a farm's engine, and the one path both the app and the command line take.

- One import at a time per farm (checked and set under a lock, so two quick presses start one).
- Its outcome is kept with the farm (farm_meta 'farmos_job_state'): after Farm Stories restarts, an import that was
  running says it stopped, instead of looking as if nothing happened.
- The download is kept beside the farm (<farm>.farmos/) until it is in, so trying again fetches only what is missing;
  it holds the farm's papers, so it sits next to the farm file with the same protection, and goes once it is in.
- Photos and documents are copied into the media folder before the farm is locked; only the rows are added under the
  lock, so saves and phone syncs wait seconds, not minutes.
- Only the farm's own computers may see it: it carries the farmOS address and username.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import sqlite3
import threading
import traceback
from typing import Any, Callable, Dict, Optional

from . import farmos as _fo
from . import farmos_api as _fa

KEY = "farmos_job_state"            # ends in _state: kept out of the undo list
_lock = threading.Lock()
_running: Dict[str, Dict[str, Any]] = {}   # farm path -> the live job


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def download_dir(farm_path: str) -> str:
    return os.path.splitext(farm_path)[0] + ".farmos"


def _put_meta(con: sqlite3.Connection, key: str, value: str) -> None:
    con.execute("INSERT INTO farm_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value))


def is_copy(farm_path: str) -> bool:
    """A computer's copy of a farm whose home is a server (homecopy.Copy: farm.gpkg beside copy.json). The next
    refresh replaces it, so nothing may be imported into it: the server does the import."""
    return os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(farm_path)), "copy.json"))


def bring_in(farm_path: str, media_dir: str, client: "_fa.Client", user: str, write: Callable[..., Any],
             say: Callable[[str], None] = lambda s: None, keep: bool = False,
             out: Optional[str] = None) -> Dict[str, Any]:
    """Read farmOS into the download folder, copy its files into the farm's media, then add it all to the farm with
    write(fn) (fn gets an open connection). Returns the importer's report. The download goes once it is in, unless
    keep. The app and the command line both come through here."""
    out = out or download_dir(farm_path)
    os.makedirs(out, mode=0o700, exist_ok=True)
    say("Reading your farmOS")
    _fa.read(client, out, lambda said: say("Reading your farmOS: " + said))
    say("Copying photos and documents")
    hashes = _fo.stage_files(out, media_dir)
    say("Adding it to your farm")

    def put(con: sqlite3.Connection) -> Dict[str, Any]:
        r = _fo.FarmOSImport(con, out, farm_path, hashes=hashes).run()
        for d in r.get("date_differs") or []:              # name each plant the way the map does
            row = con.execute("SELECT label, number FROM plantings WHERE uid=?", (d.get("plant"),)).fetchone()
            if row and row[0]:
                d["label"] = row[0] + (" #%s" % row[1] if row[1] else "")
        _put_meta(con, "farmos_url", client.url)
        _put_meta(con, "farmos_user", user.strip())
        con.commit()
        return r
    r = write(put)
    if not keep:
        shutil.rmtree(out, ignore_errors=True)
    return r


def busy(sync: Any) -> bool:
    return (_running.get(sync.farm_path) or {}).get("state") == "running"


def _saved(sync: Any) -> Dict[str, Any]:
    from ..counts import TZ_KEYS
    con = sync._con()
    try:
        rows = dict(con.execute("SELECT key, value FROM farm_meta WHERE key IN (?, 'farmos_url', 'farmos_user')", (KEY,)))
        zone = any((r[0] or "").strip().strip('"') for k in TZ_KEYS
                   for r in con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)))
    except sqlite3.OperationalError:
        rows, zone = {}, False
    finally:
        con.close()
    try:
        job = json.loads(rows.get(KEY) or "null") or {}
    except ValueError:
        job = {}
    return {"job": job, "previous": {"url": rows.get("farmos_url") or "", "user": rows.get("farmos_user") or ""},
            "zone": zone}


def status(sync: Any) -> Dict[str, Any]:
    saved = _saved(sync)
    st = dict(_running.get(sync.farm_path) or saved["job"] or {"state": "idle"})
    if st.get("state") == "running" and not busy(sync):
        st = {"state": "failed", "started": st.get("started"),
              "error": "The import stopped when Farm Stories closed. Run it again: only what is new is added, and "
                       "photos already fetched are not fetched again."}
    st["previous"] = saved["previous"]
    st["time_zone_set"] = saved["zone"]          # without one, farmOS's times land on India's days
    return st


def _save(sync: Any, st: Dict[str, Any]) -> None:
    keep = {k: v for k, v in st.items() if k in ("state", "error", "report", "started", "finished")}

    def put(con: sqlite3.Connection) -> None:
        _put_meta(con, KEY, json.dumps(keep))
        con.commit()
    try:
        sync.write(put)
    except Exception:  # noqa: BLE001 - the status in memory still tells the app
        traceback.print_exc()


def start(sync: Any, url: str, user: str, password: str, opener: Optional[Callable[..., Any]] = None) -> Dict[str, Any]:
    from ..sync import SyncError
    if not (url or "").strip() or not (user or "").strip() or not password:
        raise SyncError("Fill in your farmOS address, username and password.")
    with _lock:
        if busy(sync):
            raise SyncError("A farmOS import is already running.")
        st = _running[sync.farm_path] = {"state": "running", "step": "Signing in to farmOS", "started": _now()}
    _save(sync, st)
    creds = [password]

    def run() -> None:
        try:
            c = _fa.Client.sign_in(url, user, creds.pop(), opener=opener)
            c.stopped = sync.stopping.is_set
            r = bring_in(sync.farm_path, sync.media_dir, c, user, sync.write, lambda s: st.update(step=s))
            st.update(state="done", step="", report=_fo.summary(r), finished=_now())
        except _fa.FarmOSError as ex:
            st.update(state="failed", step="", error=str(ex), finished=_now())
        except Exception as ex:  # noqa: BLE001 - said plainly; the detail goes to the log
            traceback.print_exc()
            st.update(state="failed", step="", finished=_now(),
                      error="The import stopped unexpectedly (%s). Run it again: nothing is added twice." % type(ex).__name__)
        finally:
            creds.clear()
            _save(sync, st)
            with _lock:
                if _running.get(sync.farm_path) is st:
                    del _running[sync.farm_path]

    sync._watch(run)
    return status(sync)
