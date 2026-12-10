"""The engine's routes for drone photo maps and contours. sync.py hands them every request first (handle_get,
handle_post); they answer their own paths and return False for any other.

GET  /map/drone                         flights kept, whether importing works here, and the import under way
GET  /map/drone/<id>/photo.webp         a flight's map picture
POST /map/drone/upload?name=<file>      a GeoTIFF, as the raw body: kept in drone/incoming/ and looked at
POST /map/drone/import                  {"files": [upload tokens], "date": "YYYY-MM-DD"}: imports in the background
POST /map/drone/<id>                    {"date": "YYYY-MM-DD"}: corrects a flight's day
POST /map/drone/<id>/remove             takes a flight off the map (moved to drone/removed/, not erased)
GET  /map/contours[?every=<m>]          contour lines and labels from the best elevation the farm has
POST /map/elevation/fetch               reads Copernicus GLO-30 around the farm, once, in the background"""
import json
import os
import re
import threading
import time
import uuid
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlsplit

from . import contours as _contours
from . import drone as _drone
from . import satellite as _sat

MAX_UPLOAD = 8 * 1024 ** 3          # 8 GB: a big orthophoto, never more
INCOMING_DAYS = 2                    # uploads not imported by then are thrown away
FLIGHT = r"(\d{4}-\d{2}-\d{2}(?:-\d{1,2})?)"
_jobs: Dict[str, Dict[str, Dict[str, Any]]] = {}
_lock = threading.Lock()


def _job(sync: Any, kind: str) -> Dict[str, Any]:
    return _jobs.setdefault(sync.media_dir, {}).setdefault(kind, {"busy": False, "step": None, "problem": None, "last": None})


def _run(sync: Any, kind: str, work: Any) -> Dict[str, Any]:
    """Runs work(step) in the background, one of each kind at a time."""
    with _lock:
        st = _job(sync, kind)
        if st["busy"]:
            return st
        st.update(busy=True, step="Starting", problem=None)

    def go() -> None:
        def step(t: str) -> None:
            st["step"] = t
        try:
            st.update(busy=False, step=None, problem=None, last=work(step))
        except Exception as ex:  # noqa: BLE001 - shown in the app
            st.update(busy=False, step=None, problem=str(ex))
            print("%s: %s" % (kind, ex))
    threading.Thread(target=go, daemon=True).start()
    return st


def _incoming(sync: Any) -> str:
    d = os.path.join(_drone.drone_dir(sync.media_dir), "incoming")
    os.makedirs(d, exist_ok=True)
    return d


def _tidy(folder: str) -> None:
    old = time.time() - INCOMING_DAYS * 86400
    for n in os.listdir(folder):
        p = os.path.join(folder, n)
        try:
            if os.path.getmtime(p) < old:
                os.remove(p)
        except OSError:
            pass


def drone_state(sync: Any) -> Dict[str, Any]:
    st = _job(sync, "drone")
    return {"flights": _drone.flights(sync.media_dir), "cannot": _drone.available(),
            "state": {k: st[k] for k in ("busy", "step", "problem", "last")}}


def elevation_state(sync: Any) -> Dict[str, Any]:
    st = _job(sync, "elevation")
    have = os.path.exists(os.path.join(sync.media_dir, "elevation", "glo30.json"))
    return {"glo30": have, **{k: st[k] for k in ("busy", "step", "problem")}}


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    p = url.path
    if p == "/map/drone":
        h._send(200, drone_state(sync))
        return True
    m = re.fullmatch(r"/map/drone/%s/photo\.webp" % FLIGHT, p)
    if m:
        f = os.path.join(_drone.flight_dir(sync.media_dir, m.group(1)), "photo.webp")
        if not os.path.exists(f):
            h._send(404, {"error": "no such flight"})
        else:
            h._send_file(f, "image/webp")
        return True
    if p == "/map/contours":
        q = parse_qs(url.query)
        try:
            every = float((q.get("every") or ["0"])[0]) or None
        except ValueError:
            every = None
        out = _contours.contours(sync.media_dir, every)
        out["elevation"] = elevation_state(sync)
        h._send(200, out)
        return True
    return False


def _upload(sync: Any, h: Any, name: str) -> None:
    name = os.path.basename(name or "")[:120]
    if not re.search(r"\.tiff?$", name, re.I):
        return h._send(400, {"error": "choose a GeoTIFF (.tif) exported from the drone app"})
    cannot = _drone.available()
    if cannot:
        return h._send(400, {"error": cannot})
    n = int(h.headers.get("Content-Length") or 0)
    if n <= 0 or n > MAX_UPLOAD:
        return h._send(413 if n > MAX_UPLOAD else 400, {"error": "the file is missing or too large"})
    folder = _incoming(sync)
    _tidy(folder)
    token = uuid.uuid4().hex
    path = os.path.join(folder, token + ".tif")
    left = n
    with open(path, "wb") as f:
        while left:
            chunk = h.rfile.read(min(1 << 20, left))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    if left:
        os.remove(path)
        return h._send(400, {"error": "the file didn't arrive whole; try again"})
    try:
        info = _drone.inspect(path, sync.read(_sat.outline), name)
    except ValueError as ex:
        os.remove(path)
        return h._send(400, {"error": str(ex)})
    with open(os.path.join(folder, token + ".json"), "w", encoding="utf-8") as f:
        json.dump({"name": name}, f)
    h._send(200, {"token": token, **info})


def _start_import(sync: Any, h: Any, body: Dict[str, Any]) -> None:
    folder = _incoming(sync)
    tokens = [str(t) for t in (body.get("files") or [])]
    if not tokens or not all(re.fullmatch(r"[0-9a-f]{32}", t) for t in tokens):
        return h._send(400, {"error": "upload the GeoTIFFs first"})
    paths, names = [], []
    for t in tokens:
        p = os.path.join(folder, t + ".tif")
        if not os.path.exists(p):
            return h._send(400, {"error": "an uploaded file has gone; choose it again"})
        try:
            with open(os.path.join(folder, t + ".json"), encoding="utf-8") as f:
                names.append(json.load(f)["name"])
        except (OSError, ValueError, KeyError):
            names.append(t + ".tif")
        paths.append(p)
    day = body.get("date") or None

    def work(step: Any) -> Dict[str, Any]:
        rings = sync.read(_sat.outline)
        fl = _drone.import_flight(paths, rings, sync.media_dir, day, names, step)
        for p in paths:
            for q in (p, p[:-4] + ".json"):
                try:
                    os.remove(q)
                except OSError:
                    pass
        return {"flight": fl["id"], "date": fl["date"]}
    _run(sync, "drone", work)
    h._send(202, drone_state(sync))


def handle_post(sync: Any, h: Any) -> bool:
    url = urlsplit(h.path)
    p = url.path
    if not (p.startswith("/map/drone") or p.startswith("/map/elevation")):
        return False
    if p == "/map/drone/upload":
        _upload(sync, h, (parse_qs(url.query).get("name") or [""])[0])
        return True
    if p == "/map/elevation/fetch":
        folder = os.path.join(sync.media_dir, "elevation")
        _run(sync, "elevation", lambda step: _contours.fetch_glo30(sync.read(_sat.outline), folder))
        h._send(202, elevation_state(sync))
        return True
    body: Optional[Dict[str, Any]] = h._json()
    if body is None:
        return True
    try:
        if p == "/map/drone/import":
            _start_import(sync, h, body)
            return True
        m = re.fullmatch(r"/map/drone/%s(/remove)?" % FLIGHT, p)
        if m:
            if m.group(2):
                h._send(200, _drone.remove(sync.media_dir, m.group(1)))
            else:
                h._send(200, _drone.set_date(sync.media_dir, m.group(1), body.get("date")))
            return True
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
        return True
    h._send(404, {"error": "not found"})
    return True
