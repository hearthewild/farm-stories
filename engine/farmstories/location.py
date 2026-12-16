"""The farm's location, typed in Settings: GPS coordinates (and, if known, the height above sea level).

Weather, the NASA rain record, the forecast, nearby wildlife sightings and the season advice all use it. Without one
typed in, the middle of the points on the farm map is used, as before. The location stays in the farm file; it is
never put on a report or sent anywhere except, rounded to 0.01° (about 1 km), to the weather services.

Accepted ways of writing it: "10.1234, 76.5678", "10.1234 N 76.5678 E", "10°07'24"N 76°34'04"E", or a map link with
"@lat,lon" or "?q=lat,lon" / "mlat=..&mlon=..". Kept in farm_meta "farm_location" {lat, lon, alt_m, set_on}."""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sqlite3
from typing import Any, Dict, Optional, Tuple

# Data worked out for the old place: fetched again for the new one when the farm moves more than this.
MOVE_KM = 2.0
PLACE_CACHES = ("wx_area", "wx_fc", "wx_now", "wx_history", "inat_neighbours", "soil_estimate")


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def typed(con: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    try:
        v = json.loads(_meta(con, "farm_location") or "null")
    except ValueError:
        return None
    return v if v and v.get("lat") is not None and v.get("lon") is not None else None


def _dms(s: str) -> Optional[Tuple[float, float]]:
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*°\s*(?:(\d+(?:\.\d+)?)\s*['′]\s*)?(?:(\d+(?:\.\d+)?)\s*[\"″]\s*)?([NSEW])", s, re.I)
    if len(parts) != 2:
        return None
    out = {}
    for d, m, sec, h in parts:
        v = float(d) + float(m or 0) / 60 + float(sec or 0) / 3600
        h = h.upper()
        out["lat" if h in "NS" else "lon"] = -v if h in "SW" else v
    return (out["lat"], out["lon"]) if len(out) == 2 else None


def parse(text: str) -> Tuple[float, float]:
    """(lat, lon) from what the farmer pasted. Raises ValueError with a plain reason."""
    s = (text or "").strip()
    if not s:
        raise ValueError("type the farm's coordinates, e.g. 10.1234, 76.5678")
    d = _dms(s)
    if d:
        lat, lon = d
    else:
        m = (re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", s) or re.search(r"[?&](?:q|ll|query)=(-?\d+\.\d+)(?:,|%2C)(-?\d+\.\d+)", s)
             or re.search(r"mlat=(-?\d+\.\d+).*?mlon=(-?\d+\.\d+)", s))
        if m:
            lat, lon = float(m.group(1)), float(m.group(2))
        else:
            m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*°?\s*([NS])?\s*[,;\s]\s*(-?\d+(?:\.\d+)?)\s*°?\s*([EW])?\s*", s, re.I)
            if not m:
                raise ValueError("couldn't read that: write it like 10.1234, 76.5678 or 10°07'24\"N 76°34'04\"E")
            lat, lon = float(m.group(1)), float(m.group(3))
            if (m.group(2) or "").upper() == "S":
                lat = -abs(lat)
            if (m.group(4) or "").upper() == "W":
                lon = -abs(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("latitude is -90 to 90 and longitude -180 to 180: are they the wrong way round?")
    return round(lat, 6), round(lon, 6)


def km(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    (la1, lo1), (la2, lo2) = [(math.radians(x), math.radians(y)) for x, y in (a, b)]
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def get(con: sqlite3.Connection) -> Dict[str, Any]:
    from .sightings import map_centre
    t = typed(con)
    m = map_centre(con)
    out: Dict[str, Any] = {"typed": t, "map": {"lat": round(m[1], 6), "lon": round(m[0], 6)} if m else None}
    if t:
        out.update(lat=t["lat"], lon=t["lon"], alt_m=t.get("alt_m"), source="typed")
        if m:
            out["map_km"] = round(km((t["lat"], t["lon"]), (m[1], m[0])), 2)
    elif m:
        out.update(lat=out["map"]["lat"], lon=out["map"]["lon"], alt_m=None, source="map")
    else:
        out.update(lat=None, lon=None, alt_m=None, source=None)
    from . import counts as _c
    r = con.execute("SELECT value FROM farm_meta WHERE key='timezone'").fetchone()
    out["timezone"] = r[0] if r and r[0] else None      # None: the farm keeps India's clock until one is set
    out["offset"] = _c.offset_text(con)
    return out


def save_timezone(con: sqlite3.Connection, tz: str) -> None:
    """The farm's time zone: a name such as 'Europe/Lisbon' (summer time follows it) or an offset '+05:30'. Every
    farm day (journal, weather, counts) is that clock's day."""
    from . import counts as _c
    tz = str(tz or "").strip()
    if not tz or len(tz) > 64 or _c._parse_tz(tz) is None:
        raise ValueError("a time zone is a name such as Asia/Kolkata or Europe/Lisbon, or an offset such as +05:30")
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('timezone', ?)", (tz,))
    _c.use_farm_clock(con, again=True)


def save(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    """{text} or {lat, lon}, with optional {alt_m}; {clear: true} goes back to the map's middle. {timezone} alone sets
    only the farm's clock."""
    if "timezone" in body:
        save_timezone(con, body["timezone"])
        if not any(k in body for k in ("text", "lat", "clear")):
            out = get(con)
            out["refetch"] = False
            return out
    before = get(con)
    if body.get("clear"):
        con.execute("DELETE FROM farm_meta WHERE key='farm_location'")
    else:
        if body.get("text"):
            lat, lon = parse(str(body["text"]))
        else:
            try:
                lat, lon = parse("%s, %s" % (float(body["lat"]), float(body["lon"])))
            except (KeyError, TypeError, ValueError):
                raise ValueError("give the latitude and longitude as numbers")
        alt = body.get("alt_m")
        if alt in ("", None):
            alt = None
        else:
            try:
                alt = round(float(alt))
            except (TypeError, ValueError):
                raise ValueError("the height is in metres, a number")
            if not -500 <= alt <= 9000:
                raise ValueError("the height above sea level looks wrong")
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('farm_location', ?)",
                    (json.dumps({"lat": lat, "lon": lon, "alt_m": alt, "set_on": dt.date.today().isoformat()}),))
    after = get(con)
    moved = None
    if before["lat"] is not None and after["lat"] is not None:
        moved = km((before["lat"], before["lon"]), (after["lat"], after["lon"]))
    if after["lat"] is not None and (moved is None or moved > MOVE_KM):
        con.execute("DELETE FROM farm_meta WHERE key IN (%s)" % ",".join("?" * len(PLACE_CACHES)), PLACE_CACHES)
        after["refetch"] = True
    con.commit()
    return after


def save_length(con: sqlite3.Connection, unit: str) -> None:
    """What lengths and heights are shown in on the farm's phones ("m" or "ft"), as chosen on the computer. Every number
    in the file stays in metres."""
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('length_unit', ?)", (unit,))
    con.commit()
