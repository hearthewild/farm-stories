"""Find a place by name, so the map can go there: a village, a town, a landmark.

Asks OpenStreetMap's place search (Nominatim, https://nominatim.org) and sends only the words the farmer typed: never
the farm's location, its name or anything from the farm file. Nominatim's usage policy
(https://operations.osmfoundation.org/policies/nominatim/) asks for an app name in the User-Agent, at most one request
a second, no searching as each letter is typed, and keeping answers. So: a search runs only when the farmer presses
Search, requests wait for each other, and recent answers are kept in memory.

The answers are OpenStreetMap data, © OpenStreetMap contributors, under the ODbL; the map that shows them says so.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from typing import Any, Callable, Dict, List

URL = "https://nominatim.openstreetmap.org/search"
UA = "FarmStories/0.9 (farm records app; https://github.com/hearthewild/farm-stories)"
GAP_S = 1.1          # Nominatim allows one request a second
KEEP = 200           # answers kept in memory
TIMEOUT_S = 12
MAX_Q = 200


class PlaceSearchError(Exception):
    """A plain message for the farmer."""


_lock = threading.Lock()
_last = [0.0]
_kept: "OrderedDict[str, List[Dict[str, Any]]]" = OrderedDict()


def _fetch(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read(2_000_000).decode("utf-8"))


def _place(r: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "name": str(r.get("display_name") or r.get("name") or "")[:300],
        "lat": float(r["lat"]),
        "lon": float(r["lon"]),
        "kind": str(r.get("addresstype") or r.get("type") or ""),
    }
    bb = r.get("boundingbox")
    if isinstance(bb, list) and len(bb) == 4:
        s, n, w, e = (float(x) for x in bb)   # Nominatim gives south, north, west, east
        out["bbox"] = [w, s, e, n]
    return out


def search(q: str, fetch: Callable[[str], Any] = _fetch, now: Callable[[], float] = time.monotonic,
           sleep: Callable[[float], None] = time.sleep) -> List[Dict[str, Any]]:
    """Up to six places for the words, best first: [{name, lat, lon, kind, bbox?: [west, south, east, north]}]."""
    q = " ".join((q or "").split())
    if len(q) < 2:
        raise PlaceSearchError("Type at least two letters of a place's name.")
    if len(q) > MAX_Q:
        raise PlaceSearchError("That is too long for a place's name.")
    key = q.lower()
    with _lock:
        if key in _kept:
            _kept.move_to_end(key)
            return _kept[key]
        wait = _last[0] + GAP_S - now()
        if wait > 0:
            sleep(wait)
        _last[0] = now()
        url = URL + "?" + urllib.parse.urlencode({"q": q, "format": "jsonv2", "limit": 6, "addressdetails": 0})
        try:
            got = fetch(url)
        except urllib.error.HTTPError as ex:
            if ex.code == 429:
                raise PlaceSearchError("The place search is busy. Try again in a minute.") from ex
            raise PlaceSearchError("The place search could not answer (%d)." % ex.code) from ex
        except (urllib.error.URLError, TimeoutError, OSError) as ex:
            raise PlaceSearchError("Could not reach the place search. Is this computer online?") from ex
        except ValueError as ex:
            raise PlaceSearchError("The place search sent something unexpected.") from ex
        places = []
        for r in got if isinstance(got, list) else []:
            try:
                places.append(_place(r))
            except (KeyError, TypeError, ValueError):
                continue
        _kept[key] = places
        while len(_kept) > KEEP:
            _kept.popitem(last=False)
        return places
