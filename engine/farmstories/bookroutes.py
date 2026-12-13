"""The engine's routes for the working registers (book.py) and what they add up to (farmwork.py, animals.py, soil.py).
sync.py hands them every request (handle_get, handle_post, handle_put, handle_delete); they answer their own paths and
return False for any other.

GET    /book/<kind>?from=&to=           a working register (assets, harvest_lots, stock_items, stock_moves,
                                        nursery_batches, workers, work_days, irrigation_runs, budgets)
GET    /work/<what>?from=&to=           what the registers add up to: assets, harvests, stock, nursery, labour, wages,
                                        irrigation, pipes, places, animals, compost, soil, water_tests, waterflow,
                                        budget (?uid=), profit (?spread=0), sustainability (?year=)
POST   /book/<kind>                     a new record
POST   /work/nursery/<uid>/plant        {count, area_uid|spot_uid, day}: plants out of a nursery batch into the field
POST   /work/pipes                      {kind: pipe|zone|valve, name, …}: a new one, with a placeholder on the map to draw
PUT    /book/<kind>/<uid>               change a record
PUT    /book/<kind>/<uid>/media?name=&caption=&taken=   a photo or video of a record (body = the file)
PUT    /work/pipes/<uid>                change a pipe, zone or valve
DELETE /book/<kind>/<uid>, /book/media/<media uid>, /work/pipes/<uid>"""
import re
from typing import Any
from urllib.parse import parse_qs, unquote

from . import animals as _animals
from . import book as _book
from . import farmwork as _fw
from . import soil as _soil

MEDIA = r"^/book/([a-z_]+)/([0-9a-zA-Z_-]{8,64})/media\?name=([^&]{1,160})(?:&caption=([^&]{0,300}))?(?:&taken=([0-9T:-]{10,19}))?$"


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    m = re.match(r"^/(book|work)/([a-z_]+)$", url.path)
    if not m:
        return False
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    f, t = q.get("from", ""), q.get("to", "9999")
    try:
        if m.group(1) == "book":
            h._send(200, sync.read(_book.listing, m.group(2), f, t))
            return True
        fn = {"assets": lambda c: _fw.assets(c, None, h._vault_dir()), "harvests": lambda c: _fw.harvests(c, f, t),
              "stock": lambda c: _fw.stock(c), "nursery": lambda c: _fw.nursery(c),
              "labour": lambda c: _fw.labour(c, f, t), "wages": lambda c: _fw.wages(c), "irrigation": lambda c: _fw.irrigation(c, f, t),
              "pipes": lambda c: _fw.pipes(c), "places": lambda c: _fw.places(c), "animals": lambda c: _animals.animals(c),
              "compost": lambda c: _animals.compost(c), "soil": lambda c: _soil.tests(c), "water_tests": lambda c: _soil.water_tests(c),
              "waterflow": lambda c: _animals.water_flow(c), "budget": lambda c: _fw.budget(c, q.get("uid")),
              "profit": lambda c: _fw.profit(c, f, t, q.get("spread") != "0"),
              "sustainability": lambda c: _fw.sustainability(c, int(q["year"]) if q.get("year", "").isdigit() else None)}.get(m.group(2))
        if not fn:
            h._send(404, {"error": "not found"})
        else:
            h._send(200, sync.read(fn))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_post(sync: Any, h: Any, path: str) -> bool:
    device = str(h.headers.get("X-Device", "desktop"))[:64]
    if path == "/work/pipes":         # a new pipeline, zone or valve, with a placeholder on the map to draw
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.write(_fw.add_pipe, body, device))
        except (ValueError, KeyError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.match(r"^/book/([a-z_]+)$|^/work/nursery/([0-9a-f-]{32,36})/plant$", path)
    if not m:
        return False
    body = h._json()
    if body is None:
        return True
    try:
        if m.group(1):
            h._send(200, sync.write(_book.add, m.group(1), body, device))
        else:
            h._send(200, sync.write(_fw.plant_out, m.group(2), body, device))
    except KeyError:
        h._send(404, {"error": "not found"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_put(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/book/([a-z_]+)/([0-9a-zA-Z_-]{8,64})$|^/work/pipes/([0-9a-zA-Z_-]{8,64})$", path)
    if m:
        body = h._json()
        if body is None:
            return True
        try:
            if m.group(1):
                h._send(200, sync.write(_book.update, m.group(1), m.group(2), body))
            else:
                h._send(200, sync.write(_fw.set_pipe, m.group(3), body))
        except KeyError:
            h._send(404, {"error": "not found"})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.match(MEDIA, path)
    if m:
        raw = h._body(200 * 1024 * 1024)
        if raw is None:
            return True
        try:
            h._send(200, sync.write(_book.add_media, sync.media_dir, m.group(1), m.group(2), unquote(m.group(3)),
                                    raw, unquote(m.group(4)) if m.group(4) else None, m.group(5)))
        except KeyError:
            h._send(404, {"error": "no such record"})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/book/media/([0-9a-zA-Z_-]{8,64})$", path)   # before /book/<kind>/<uid>: "media" looks like a kind
    if m:
        try:
            h._send(200, sync.write(_book.remove_media, m.group(1)))
        except KeyError:
            h._send(404, {"error": "not found"})
        return True
    m = re.match(r"^/work/pipes/([0-9a-zA-Z_-]{8,64})$", path)
    if m:
        try:
            h._send(200, sync.write(_fw.remove_pipe, m.group(1)))
        except KeyError:
            h._send(404, {"error": "not found"})
        return True
    m = re.match(r"^/book/([a-z_]+)/([0-9a-zA-Z_-]{8,64})$", path)
    if m:
        try:
            h._send(200, sync.write(_book.remove, m.group(1), m.group(2)))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False
