"""The engine's routes for nature on the farm: sightings (sightings.py), iNaturalist and Hear The Wild, the nature score
(nature.py, web.py, biodiversity.py) and who works on the farm (farmer.py). sync.py hands them every request
(handle_get, handle_post, handle_put); they answer their own paths and return False for any other.

GET  /sources                           iNaturalist user/project and Hear The Wild link
GET  /farm/sightings?from=&to=          seen and heard, newest first, and the neighbours list
GET  /farm/period?from=&to=             everything a report needs for that period
GET  /farm/inaturalist                  iNaturalist by year: on the farm and around it
GET  /farm/inaturalist/feed?limit=      the newest iNaturalist sightings, with links
GET  /farm/kind?name=                   one kind's page: its job, calls by hour and month, first and last records
GET  /farm/kind/htw?bid=                Hear The Wild's card for one bird, through the farm's share link
GET  /farm/helpers?from=&to=            who works on the farm, pest patrol, raiders, visitors, newcomers
GET  /farm/nature                       nature positive: scorecard, biodiversity by year, the pact's targets
GET  /farm/web                          the web of life from the farm's records
GET  /farm/score                        the nature score (0-100)
GET  /farm/biodiversity?from=&to=       the biodiversity meter today and how it moved
POST /sources/<source>/sync             fetch now (inaturalist, hearthewild, station, birdnet-go, birdnet-pi)
PUT  /sources                           change them"""
import re
import urllib.error
from typing import Any
from urllib.parse import parse_qs

from . import biodiversity as _bio
from . import farmer as _farmer
from . import nature as _nature
from . import sightings as _sight
from . import sync as _s
from . import web as _web

DAY = r"^(\d{4}-\d{2}-\d{2})?$"
DAY_OR_MONTH = r"^(\d{4}(-\d{2}(-\d{2})?)?)?$"


def _htw_card(sync: Any, h: Any, url: Any) -> None:
    bid = (parse_qs(url.query).get("bid") or [""])[0][:12]
    try:
        h._send(200, sync.read(_sight.htw_card, bid))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    except PermissionError as ex:
        h._send(403, {"error": str(ex)})
    except urllib.error.HTTPError as ex:
        if ex.code in (404, 422):
            h._send(404, {"error": "Hear The Wild has no page for this bird on your farm"})
        else:
            h._send(502, {"error": "Hear The Wild didn't answer; try again when online"})
    except Exception:  # noqa: BLE001 - offline, or Hear The Wild is down
        h._send(502, {"error": "Hear The Wild didn't answer; try again when online"})


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    p = url.path
    if p == "/sources":
        h._send(200, sync.sources())
    elif p == "/farm/inaturalist/feed":
        n = (parse_qs(url.query).get("limit") or ["30"])[0]
        h._send(200, sync.read(_sight.inat_feed, int(n) if n.isdigit() else 30))
    elif p == "/farm/inaturalist":
        h._send(200, sync.read(_sight.inat_stats))
    elif p == "/farm/kind/htw":
        _htw_card(sync, h, url)
    elif p == "/farm/kind":
        name = (parse_qs(url.query).get("name") or [""])[0][:200]
        k = sync.read(_sight.kind, name)
        h._send(200, k) if k else h._send(404, {"error": "nothing recorded for %s" % name})
    elif p in ("/farm/helpers", "/farm/biodiversity"):
        q = parse_qs(url.query)
        lo, hi = (q.get("from") or [""])[0], (q.get("to") or [""])[0]
        if not all(re.match(DAY, x) for x in (lo, hi)):
            h._send(400, {"error": "dates look like 2026-12-01"})
        elif p == "/farm/helpers":
            h._send(200, sync.read(_farmer.cards, None, 30, lo or None, hi or None))
        else:
            h._send(200, sync.read(_bio.history, lo or None, hi or None))
    elif p == "/farm/nature":
        h._send(200, sync.kept(_nature.overview))
    elif p == "/farm/web":
        h._send(200, sync.kept(_web.web))
    elif p == "/farm/score":
        h._send(200, sync.kept(_web.score))
    elif p in ("/farm/sightings", "/farm/period"):
        q = parse_qs(url.query)
        lo, hi = (q.get("from") or [""])[0], (q.get("to") or ["9999"])[0]
        if not all(re.match(DAY_OR_MONTH, x) for x in (lo, hi)):
            h._send(400, {"error": "dates look like 2026-12-01"})
        elif p == "/farm/sightings":
            h._send(200, sync.read(_sight.sightings, lo, hi))
        else:
            h._send(200, sync.kept(_sight.period, lo, hi))
    else:
        return False
    return True


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if not (path.startswith("/sources/") and path.endswith("/sync")):
        return False
    try:
        h._send(200, sync.source_sync(path.split("/")[2]))
    except _s.SyncError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_put(sync: Any, h: Any, path: str) -> bool:
    if path != "/sources":
        return False
    body = h._json()
    if body is None:
        return True
    try:
        h._send(200, sync.sources(body))
    except _s.SyncError as ex:
        h._send(400, {"error": str(ex)})
    return True
