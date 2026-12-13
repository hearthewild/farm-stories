"""The engine's routes for plants (plants.py, plantdb.py, survival.py, names.py) and what grows well: soil (docread.py,
soilgrids.py, cropfit.py) and harvests (harvestwhy.py). sync.py hands them every request (handle_get, handle_post,
handle_put, handle_delete); they answer their own paths and return False for any other.

GET    /sync/names?planting=<uid>&shuffle=&theme=   nickname ideas for one plant, and the themes to pick from
GET    /plants/kinds                    kinds to pick from as a name is typed (the farm's, then the plant list's)
GET    /plants/near?lon=&lat=&all=      living plants near a point, nearest first (trees for a climber; all=1 any plant)
GET    /plants/survival?kind=&area=     survival and trends over the years, for the Survival report
GET    /plants/register?year=           every plant, one row each, for the plants report
GET    /soil                            soil test rows
GET    /soil/advice                     what to grow, area by area, and where each number came from
GET    /harvest/insights                what shaped each crop's harvest
POST   /plants/kinds/merge              {keep, drop, name?}: two kinds that are one plant become one
POST   /soil/estimate                   fetch ISRIC SoilGrids' estimate for the farm (slow; kept)
PUT    /plants/<uid>                    change a plant (kept in its story as a "changed" or "died" moment)
DELETE /plants/<uid>/moments/<uid>      take a moment added by hand back out of its story
DELETE /plants/<uid>                    a plant added by mistake (an undo brings it back)"""
import re
from typing import Any
from urllib.parse import parse_qs

from . import cropfit as _cropfit
from . import docread as _docread
from . import harvestwhy as _harvestwhy
from . import names as _names
from . import plantdb as _plantdb
from . import plants as _plants
from . import soilgrids as _sg
from . import survival as _survival
from . import sync as _s
from . import weather as _weather


def _names_get(sync: Any, h: Any, url: Any) -> None:
    q = parse_qs(url.query)
    try:
        shuffle = int((q.get("shuffle") or ["0"])[0]) % 1000
        theme = (q.get("theme") or [""])[0] or None
        if theme and theme not in {t["id"] for t in _names.themes()}:
            raise _s.SyncError("unknown theme")
        ideas = sync.name_ideas((q.get("planting") or [""])[0], shuffle=shuffle, theme=theme)
    except (_s.SyncError, ValueError) as ex:
        return h._send(400, {"error": str(ex)})
    h._send(200, {"ideas": ideas, "themes": _names.themes()})


def _soil_advice(sync: Any, h: Any) -> None:
    if sync.read(lambda c: _cropfit.climate(c)["source"]) is None:
        try:
            sync.read(_weather.farm_weather)   # NASA's normal, kept for the weather pages too
        except Exception:
            pass
    h._send(200, sync.read(_cropfit.advice))


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    p = url.path
    if p == "/sync/names":
        _names_get(sync, h, url)
    elif p == "/plants/kinds":  # kinds to pick from as a name is typed: the farm's, then the plant list's
        h._send(200, {"kinds": sync.read(_plantdb.kinds), "layers": _plantdb.LAYERS, "forms": _plantdb.FORMS,
                      "native": _plantdb.NATIVE, "jobs": _plants.FUNCTIONS})
    elif p == "/plants/near":  # living plants near a point: trees for a climber, a mother plant
        q = parse_qs(url.query)
        try:
            lon, lat = float(q.get("lon", [""])[0]), float(q.get("lat", [""])[0])
        except ValueError:
            h._send(400, {"error": "lon and lat, please"})
            return True
        every = q.get("all", [""])[0] == "1"
        h._send(200, {"plants": sync.read(lambda c: _plants.nearby(c, lon, lat, 25 if every else 15, 12, climbers=every))})
    elif p == "/plants/survival":  # survival and trends over the years, for the Survival report
        q = parse_qs(url.query)
        k, a = (q.get("kind") or [""])[0] or None, (q.get("area") or [""])[0] or None
        h._send(200, sync.read(lambda c: _survival.report(c, k, a)))
    elif p == "/plants/register":  # every plant, one row each, for the plants report
        yr = (parse_qs(url.query).get("year") or [""])[0]
        h._send(200, sync.read(lambda c: _plants.register(c, int(yr) if yr.isdigit() else None)))
    elif p == "/soil":
        h._send(200, {"tests": sync.read(_docread.soil)})
    elif p == "/soil/advice":  # what to grow, area by area, and where each number came from
        _soil_advice(sync, h)
    elif p == "/harvest/insights":  # what shaped each crop's harvest
        h._send(200, sync.read(_harvestwhy.insights))
    else:
        return False
    return True


def _soil_estimate(sync: Any, h: Any) -> None:
    p = sync.read(_sg.place)   # fetched outside the lock: slow
    if not p:
        return h._send(400, {"error": _sg.NO_PLACE})
    try:
        e = _sg.estimate(p)
    except _sg.TooSlow:               # the estimate's own 4-minute limit
        return h._send(504, {"error": _sg.SLOW})
    except Exception:                 # no internet, the map down, an answer that isn't a GeoTIFF
        return h._send(502, {"error": _sg.UNREACHABLE})
    try:
        sync.write(_sg.save, p, e)
    except ValueError as ex:
        return h._send(400, {"error": str(ex)})
    h._send(200, sync.read(_cropfit.advice))


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path == "/plants/kinds/merge":  # two kinds that are one plant become one: {keep, drop, name?}
        body = h._json()
        if body is None:
            return True
        device = str(h.headers.get("X-Device", "desktop"))[:64]
        try:
            h._send(200, sync.write(_plants.merge_kinds, str(body.get("keep") or ""), str(body.get("drop") or ""),
                                    body.get("name") or None, device))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path == "/soil/estimate":
        _soil_estimate(sync, h)
        return True
    return False


def handle_put(sync: Any, h: Any, path: str) -> bool:
    m = re.fullmatch(r"/plants/([0-9a-zA-Z_-]{8,64})", path)
    if not m:
        return False
    body = h._json()
    if body is None:
        return True
    try:
        h._send(200, sync.write(_plants.edit, m.group(1), body, h.headers.get("X-Device", "")[:64]))
    except KeyError:
        h._send(404, {"error": "no such plant"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.fullmatch(r"/plants/([0-9a-zA-Z_-]{8,64})/moments/([0-9a-zA-Z_-]{8,64})", path)
    if m:
        try:
            h._send(200, sync.write(_plants.remove_moment, m.group(1), m.group(2), h.headers.get("X-Device", "")[:64]))
        except KeyError:
            h._send(404, {"error": "no such moment"})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.fullmatch(r"/plants/([0-9a-zA-Z_-]{8,64})", path)
    if m:  # a plant added by mistake (an undo brings it back)
        try:
            h._send(200, sync.write(_plants.delete, m.group(1), h.headers.get("X-Device", "")[:64]))
        except KeyError:
            h._send(404, {"error": "no such plant"})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False
