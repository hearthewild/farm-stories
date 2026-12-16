"""The engine's routes for weather (weather.py, history.py, seasons.py, forecast.py), the farm's weather station
(station.py), bird sources (birds.py) and solar power (solar.py). The station's own uploader (/station/upload, with its
key instead of the pairing code) stays in sync.py, beside the code check. sync.py hands them every request (handle_get,
handle_post, handle_put); they answer their own paths and return False for any other.

GET  /farm/weather                      the weather card: station, or the area's (NASA POWER, MET Norway)
GET  /weather/board                     the weather page: now, next 24 h, rain today, this year vs usual, forecast
GET  /weather/history                   rain each year from the station and NASA POWER, the rains' onset
GET  /seasons                           the rains' start each year, the growing season, the planting dates
GET  /forecast                          forecaster settings
GET  /station                           the farm's weather station: where it is, how much history is kept
GET  /station/live                      the weather now
GET  /birds                             bird sources: BirdNET-Go, BirdNET-Pi, Hear The Wild link, days kept
GET  /solar                             solar power: the summary
GET  /solar/day?d=                      one day of it
POST /station/upload-key                a new key for the station's own uploader (computers only, never a phone)
POST /solar/import {folder}             inverter logs or Solar Assistant backups, from a folder on this computer
PUT  /forecast                          {provider, url, key, format, name, link}
PUT  /station                           {host, user, key, db, site}
PUT  /birds                             {go, pi: {host, user, key, db}, htw_link, use}
PUT  /weather/online {online}           use NASA's estimate in the sums, or leave it out"""
from typing import Any
from urllib.parse import parse_qs

from . import birds as _birds
from . import counts as _c
from . import forecast as _forecast
from . import history as _history
from . import seasons as _seasons
from . import solar as _solar
from . import station as _station
from . import weather as _weather

# looked up when asked (getattr), so a test's mock.patch of one of these still takes
READS = {"/farm/weather": (_weather, "farm_weather"), "/weather/history": (_history, "overview"),
         "/station": (_station, "settings"), "/station/live": (_station, "live"), "/birds": (_birds, "settings"),
         "/weather/board": (_forecast, "board"), "/forecast": (_forecast, "settings")}
SAVES = {"/forecast": (_forecast, "save_settings"), "/birds": (_birds, "save_settings"),
         "/station": (_station, "save_settings")}


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    p = url.path
    if p in READS:
        h._send(200, sync.read(getattr(*READS[p])))
    elif p == "/seasons":
        h._send(200, sync.write(_seasons.insight))
    elif p == "/solar":
        h._send(200, sync.write(_solar.summary))
    elif p == "/solar/day":
        try:
            d = (parse_qs(url.query).get("d") or [""])[0]
            h._send(200, sync.write(_solar.day, d))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
    else:
        return False
    return True


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path == "/station/upload-key":   # a key that can add weather readings: computers only
        if h.is_copy:
            h._send(409, {"error": "Your server can't be reached just now: make the key when it can."})
        elif h._computers_only("Make the station's key on the farm's computer."):
            h._send(200, sync.write(_station.make_upload_key))
        return True
    if path == "/solar/import":
        if not h._here():   # a folder on this computer, named by this computer only
            h._send(403, {"error": "solar logs are imported on the farm's own computer"})
            return True
        body = h._json()
        if body is None:
            return True
        try:
            # a folder of inverter logs and/or Solar Assistant backups, or one backup .zip; the slow
            # decoding runs between short writes, so saves elsewhere don't wait for it
            h._send(200, _solar.run_import(sync.write, str(body.get("folder") or ""), sync.read(_c.farm_tz)))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_put(sync: Any, h: Any, path: str) -> bool:
    if path == "/weather/online":
        body = h._json()
        if body is not None:
            h._send(200, sync.write(_history.set_use_online, bool(body.get("online"))))
        return True
    if path not in SAVES:
        return False
    body = h._json()
    if body is None:
        return True
    try:
        h._send(200, sync.write(getattr(*SAVES[path]), body))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
