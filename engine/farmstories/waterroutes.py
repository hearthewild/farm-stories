"""The engine's routes for water (water.py, terrain.py, harvest.py). sync.py hands them every request (handle_get,
handle_post, handle_put, handle_delete); they answer their own paths and return False for any other.

GET    /water                           the water plan: works, settings, the year's water
GET    /water/terrain?every=<m>         contour lines from the land's shape (202 while it is still being worked out)
GET    /water/level?lon=&lat=&length=   a level line through a point
GET    /water/catchment?lon=&lat=       what drains to a point, and the water it brings in a year
GET    /water/contours                  contour files brought in from papers
GET    /water/contours/<uid>            one of them (GeoJSON)
POST   /water/harvest                   rainwater harvesting: what a roof catches, and how big a tank is worth
POST   /water/works                     a new pond, swale, tank or bund
POST   /water/works/<uid>/reading       a water level or depth to water taken on a day
POST   /water/contours/<uid>            contours from one of the farm's papers (docs) onto the map
PUT    /water/settings                  the water settings
PUT    /water/works/<uid>               change a work
DELETE /water/works/<uid>, /water/contours/<uid>"""
import json
import os
import re
from typing import Any
from urllib.parse import parse_qs
from xml.etree.ElementTree import ParseError as ET_ParseError

from . import harvest as _harvest
from . import water as _water


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    if url.path == "/water":
        h._send(200, sync.water())
        return True
    if url.path in ("/water/terrain", "/water/level", "/water/catchment"):
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/water/terrain":
            try:
                every = min(20.0, max(1.0, float(q.get("every") or 2)))
            except ValueError:
                every = 2.0
            r = sync.terrain(every)
            h._send(200 if r.get("contours") else 202, r)
            return True
        L = sync.land()
        if not L:
            h._send(202, {"terrain": sync.land_state()})
            return True
        try:
            lon, lat = float(q["lon"]), float(q["lat"])
            if url.path == "/water/level":
                h._send(200, L.level_line(lon, lat, min(300.0, max(4.0, float(q.get("length") or 30)))))
                return True
            c = L.catchment(lon, lat)
            ro_mm, _ = sync.read(_water.runoff_year_mm, 79)
            c["inflow_m3"] = round(c["ha"] * 10 * ro_mm)
            c["slope_pct"] = L.slope_pct(lon, lat)
            h._send(200, c)
        except (KeyError, ValueError) as ex:
            h._send(400, {"error": str(ex) if not isinstance(ex, KeyError) else "give lon and lat"})
        return True
    if url.path == "/water/contours":
        h._send(200, sync.read(_water.contour_files, sync.media_dir))
        return True
    m = re.match(r"^/water/contours/([0-9a-f-]{36})$", url.path)
    if m:
        path = os.path.join(_water.contour_dir(sync.media_dir), "contours-%s.geojson" % m.group(1))
        if not os.path.exists(path):
            h._send(404, {"error": "not drawn yet"})
            return True
        with open(path, encoding="utf-8") as f:
            h._send(200, json.load(f))
        return True
    return False


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path == "/water/harvest":
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.read(_harvest.for_farm, body))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.match(r"^/water/(works|contours/([0-9a-f-]{36})|works/([0-9a-zA-Z_-]{6,64})/reading)$", path)
    if not m:
        return False
    body = h._json() if m.group(1) != "contours/" + str(m.group(2)) else {}
    if body is None:
        return True
    try:
        if m.group(1) == "works":
            h._send(200, sync.write(_water.save_work, body))
        elif m.group(2):
            h._send(200, sync.write(_water.import_contours, m.group(2), sync.media_dir))
        else:
            h._send(200, sync.write(_water.add_reading, m.group(3), body))
    except KeyError:
        h._send(404, {"error": "not found"})
    except PermissionError as ex:
        h._send(403, {"error": str(ex)})
    except (ValueError, ET_ParseError) as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_put(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/water/(settings|works/([0-9a-zA-Z_-]{6,64}))$", path)
    if not m:
        return False
    body = h._json()
    if body is None:
        return True
    try:
        if m.group(2):
            h._send(200, sync.write(_water.save_work, dict(body, uid=m.group(2))))
        else:
            h._send(200, sync.write(_water.save_settings, body))
    except KeyError:
        h._send(404, {"error": "not found"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/water/(works|contours)/([0-9a-zA-Z_-]{6,64})$", path)
    if not m:
        return False
    try:
        if m.group(1) == "works":
            h._send(200, sync.write(_water.remove_work, m.group(2)))
        else:
            h._send(200, sync.write(_water.drop_contours, m.group(2), sync.media_dir))
    except KeyError:
        h._send(404, {"error": "not found"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
