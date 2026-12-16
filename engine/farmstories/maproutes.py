"""The engine's routes for the map (shapes.py, mapedit.py, groves.py, boundary.py, kgis.py), the farm's place and its
satellite pictures. Drone maps and contours are in landroutes.py. sync.py hands them every request (handle_get,
handle_post, handle_put, handle_delete); they answer their own paths and return False for any other.

GET    /map/kinds                       the kinds of shape the map draws
GET    /map/groves?by=plants|land&replace=   groves suggested from the plants or the lie of the land (nothing saved)
GET    /map/areas                       the areas as a tree
GET    /map/timeline                    what changed on the map, and when
GET    /map/shape/<areas|spots|lines>/<uid>   one shape and its versions
GET    /map/fields/<kind>               the farmer's own fields for a kind of shape
GET    /farm/location                   the farm's GPS location
GET    /places/search?q=                find a place by name (OpenStreetMap's Nominatim; only the words go)
GET    /farm/satellite                  satellite pictures kept, and the update under way
GET    /farm/satellite/img/<picture|greenness>-<day>.png
POST   /farm/satellite/update           fetch new pictures, in the background
POST   /map/export                      {ext: csv|geojson, name, text}: saved beside the farm file (<farm>.exports/)
POST   /map/kgis                        {survey, lat?, lon?}: a Karnataka survey number's outline from K-GIS
POST   /map/outlines?name=<file>        the outlines in a KML, KMZ, GeoJSON or DXF file (body = the file); nothing kept
POST   /map/split, /map/merge           split an area along a line, or merge areas
POST   /map/shapes/<kind>/<uid>/revert  {version}: back to an earlier version
POST   /map/shapes, /map/plant          save a shape; plant here
POST   /sync/shapes                     a phone's batch of shapes
PUT    /map/fields/<kind>               {fields, geometry}
PUT    /farm/location                   {text} or {lat, lon, alt_m}, or {clear: true}
PUT    /farm/units                      {length: m|ft}: what phones show lengths in, unless one chooses for itself
DELETE /map/shapes/<areas|spots|lines>/<uid>"""
import os
import re
from typing import Any
from urllib.parse import parse_qs, unquote

from . import boundary as _boundary
from . import groves as _groves
from . import kgis as _kgis
from . import location as _location
from . import mapedit as _medit
from . import placesearch as _placesearch
from . import shapes as _shp


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    p = url.path
    if p == "/farm/satellite":
        h._send(200, sync.satellite())
        return True
    m = re.fullmatch(r"/farm/satellite/img/((?:picture|greenness)-\d{4}-\d{2}-\d{2}\.png)", p)
    if m:
        f = os.path.join(sync._sat_dir(), m.group(1))
        if not os.path.exists(f):
            h._send(404, {"error": "no such picture"})
        else:
            h._send_file(f, "image/png")
        return True
    if p == "/map/kinds":
        h._send(200, _shp.kinds())
        return True
    if p == "/map/groves":  # groves suggested from the plants or the lie of the land; nothing is saved
        q = parse_qs(url.query)
        by = "land" if (q.get("by") or [""])[0] == "land" else "plants"
        rep = [u for u in (q.get("replace") or [""])[0].split(",") if re.fullmatch(r"[0-9a-zA-Z_-]{6,64}", u)]
        h._send(200, sync.read(lambda c: _groves.suggest(c, sync.media_dir, by, rep)))
        return True
    if p == "/map/areas":
        h._send(200, sync.read(_medit.area_tree))
        return True
    if p == "/map/timeline":
        h._send(200, sync.read(_medit.timeline))
        return True
    m = re.fullmatch(r"/map/shape/(areas|spots|lines)/([0-9a-zA-Z_-]{6,64})", p)
    if m:
        try:
            h._send(200, sync.read(_medit.shape_info, m.group(1), m.group(2)))
        except KeyError:
            h._send(404, {"error": "not found"})
        return True
    m = re.fullmatch(r"/map/fields/([0-9a-zA-Z_-]{1,40})", p)
    if m:
        h._send(200, {"fields": sync.read(_medit.fields, m.group(1))})
        return True
    if p == "/farm/location":
        h._send(200, sync.read(_location.get))
        return True
    if p == "/places/search":  # find a village or town by name, for the map (sends only the words)
        try:
            h._send(200, {"places": _placesearch.search((parse_qs(url.query).get("q") or [""])[0])})
        except _placesearch.PlaceSearchError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def _export(sync: Any, h: Any) -> None:
    # The map's table (CSV) or the shapes shown (GeoJSON), saved beside the farm file (<farm>.exports/).
    body = h._json()
    if body is None:
        return
    ext = body.get("ext") if body.get("ext") in ("csv", "geojson") else None
    name = re.sub(r"[^0-9A-Za-z_-]+", "-", str(body.get("name") or "farm-map")).strip("-")[:60] or "farm-map"
    text = body.get("text")
    if not ext or not isinstance(text, str) or len(text) > 20_000_000:
        return h._send(400, {"error": "nothing to save"})
    folder = os.path.splitext(sync.farm_path)[0] + ".exports"
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "%s.%s" % (name, ext))
    with open(path, "w", encoding="utf-8-sig" if ext == "csv" else "utf-8", newline="") as f:
        f.write(text)
    h._send(200, {"saved": path})


def _kgis_parcel(sync: Any, h: Any) -> None:
    # Karnataka only: a survey number's outline from K-GIS. Sends the farm's place (or the middle of the
    # map, when given) and the survey number to K-GIS: the app asks only on a button that says so.
    body = h._json()
    if body is None:
        return
    try:
        if body.get("lat") is not None and body.get("lon") is not None:
            lat, lon = float(body["lat"]), float(body["lon"])
        else:
            here = sync.read(_location.get)
            if here.get("lat") is None:
                return h._send(400, {"error": "the farm's place isn't known yet: set it in Settings › "
                                              "Location, or move the map to the farm and use the middle of the map"})
            lat, lon = float(here["lat"]), float(here["lon"])
        h._send(200, _kgis.find_parcel(lat, lon, str(body.get("survey") or "")))
    except _kgis.KgisError as ex:
        h._send(502 if ex.reach else 400, {"error": str(ex)})
    except (TypeError, ValueError):
        h._send(400, {"error": "that place isn't a latitude and longitude"})


def _outlines(sync: Any, h: Any, name: str) -> None:
    # the outlines in a KML, KMZ, GeoJSON or DXF file (the file is the body): only read, nothing is kept until
    # the farmer saves one on the map (/map/shapes)
    raw = h._body(_boundary.MAX_FILE)
    if raw is None:
        return
    try:
        near = None
        if unquote(name).lower().endswith(".dxf"):     # a drawing in a map grid needs the farm's place
            here = sync.read(_location.get)
            if here.get("lat") is not None:
                near = (float(here["lat"]), float(here["lon"]))
        h._send(200, _boundary.read_outlines(raw, unquote(name), near))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})


def handle_post(sync: Any, h: Any, path: str) -> bool:
    device = str(h.headers.get("X-Device", "desktop"))[:64]
    if path == "/farm/satellite/update":
        h._send(202, sync.satellite_update())
        return True
    if path == "/map/export":
        _export(sync, h)
        return True
    if path == "/map/kgis":
        _kgis_parcel(sync, h)
        return True
    m = re.fullmatch(r"/map/outlines\?name=([^&]{1,160})", path)
    if m:
        _outlines(sync, h, m.group(1))
        return True
    m = re.fullmatch(r"/map/(split|merge)|/map/shapes/(areas|spots|lines)/([0-9a-zA-Z_-]{6,64})/revert", path)
    if m:
        body = h._json()
        if body is None:
            return True
        try:
            if m.group(1) == "split":
                h._send(200, sync.write(_medit.split_area, str(body.get("uid") or ""), body.get("line"), device))
            elif m.group(1) == "merge":
                h._send(200, sync.write(_medit.merge_areas, body.get("uids") or [], body.get("geometry"), device))
            else:
                h._send(200, sync.write(_medit.revert, m.group(2), m.group(3), str(body.get("version") or ""), device))
        except KeyError:
            h._send(404, {"error": "not found"})
        except (ValueError, TypeError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path in ("/map/shapes", "/map/plant", "/sync/shapes"):
        body = h._json()
        if body is None:
            return True
        try:
            if path == "/sync/shapes":
                h._send(200, sync.write(_shp.take_batch, body, str(body.get("device_uid") or device)[:64]))
            else:
                fn = _shp.save_shape if path == "/map/shapes" else _shp.plant_here
                h._send(200, sync.write(fn, body, device))
        except (ValueError, KeyError, TypeError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_put(sync: Any, h: Any, path: str) -> bool:
    m = re.fullmatch(r"/map/fields/([0-9a-zA-Z_-]{1,40})", path)
    if m:
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, {"fields": sync.write(_medit.set_fields, m.group(1), body.get("fields") or [],
                                               str(body.get("geometry") or "area"))})
        except (ValueError, TypeError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path == "/farm/units":
        body = h._json()
        if body is None:
            return True
        if body.get("length") not in ("m", "ft"):
            h._send(400, {"error": "length is m or ft"})
            return True
        sync.write(_location.save_length, body["length"])
        h._send(200, {"length": body["length"]})
        return True
    if path == "/farm/location":
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.write(_location.save, body))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/map/shapes/(areas|spots|lines)/([0-9a-zA-Z_-]{6,64})$", path)
    if not m:
        return False
    try:
        h._send(200, sync.write(_shp.remove_shape, m.group(1), m.group(2)))
    except KeyError:
        h._send(404, {"error": "not found"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
