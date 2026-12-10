"""Weather on the farm, worked out like Hear The Wild's farm page (web/app/station.py day_numbers, main.area_weather).

With the farm's own WeeWX station (read straight from the station by station.py, kept as events 'wx-<day>'): the
station's days. Hear The Wild is not needed for weather. Without one: the area's days from NASA POWER (public domain) and the current conditions and next 24 hours from
MET Norway (CC BY 4.0), said to be so. Both are asked for the farm's middle rounded to 0.01° (about a kilometre), never
the exact place, and with a plain app User-Agent that names no person.

Farm numbers: rain over 30 days against the same days in earlier years and the area's normal, growing degree days,
evaporation (FAO-56 Penman-Monteith with NASA's satellite sunlight; Hargreaves on days without it) and water balance, wet spells (pepper foot rot) and whether it is a good time to spray.
Everything is measured data or a standard formula, never a diagnosis.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from .sightings import farm_centre

Fetch = Callable[[str], Any]
UA = "FarmStories/0.1 (farm records app; https://hearthewild.org)"
POWER = "https://power.larc.nasa.gov/api/temporal"
MET = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
GDD_BASE = 10.0
SUNNY, CLOUDY = 0.8, 0.55   # share of a clear day's sunlight: at least SUNNY is a sunny day, under CLOUDY a cloudy one
AREA_TTL_H = 12
NOW_TTL_MIN = 30


def http_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


# ------------------------------------------------------------------ formulas (ported from Hear The Wild)
def _ra_mm(lat: float, doy: int) -> float:
    """Extraterrestrial radiation (FAO-56 eq. 21) as mm/day of evaporation."""
    phi = math.radians(lat)
    dr = 1 + 0.033 * math.cos(2 * math.pi * doy / 365)
    decl = 0.409 * math.sin(2 * math.pi * doy / 365 - 1.39)
    ws = math.acos(max(-1, min(1, -math.tan(phi) * math.tan(decl))))
    ra = 24 * 60 / math.pi * 0.0820 * dr * (ws * math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.sin(ws))
    return 0.408 * ra


def _es(t: float) -> float:
    """Saturation vapour pressure (kPa) at t °C (FAO-56 eq. 11)."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def _rso_mj(lat: float, doy: int, elev_m: float) -> float:
    """A clear day's sunlight at the ground, MJ/m² (FAO-56 eq. 37)."""
    return (0.75 + 2e-5 * elev_m) * _ra_mm(lat, doy) / 0.408


def sky(day: str, sun_mj: Optional[float], lat: Optional[float], elev_m: float = 0.0) -> Optional[float]:
    """The day's sunlight as a share of a clear day's (FAO-56 Rs/Rso), 0 to 1, or None."""
    if sun_mj is None or lat is None:
        return None
    rso = _rso_mj(lat, dt.date.fromisoformat(day).timetuple().tm_yday, elev_m)
    return round(min(1.0, sun_mj / rso), 2) if rso > 0 else None


def sky_word(share: Optional[float]) -> Optional[str]:
    """sunny (at least SUNNY of a clear day's sunlight), cloudy (under CLOUDY), else partly."""
    if share is None:
        return None
    return "sunny" if share >= SUNNY else "cloudy" if share < CLOUDY else "partly"


def _penman(d: Dict[str, Any], lat: float, doy: int) -> float:
    """FAO-56 Penman-Monteith (eq. 6) for a day, with its sunlight `sun_mj` (MJ/m²). Humidity is the day's mean (eq.
    19); without it the dew point is taken as the night's low (eq. 48). Wind at 2 m is `u2`, else FAO's 2 m/s."""
    tx, tn = d["t_max"], d["t_min"]
    t = (tx + tn) / 2
    z = d.get("elev_m") or 0.0
    delta = 4098 * _es(t) / (t + 237.3) ** 2
    gamma = 0.000665 * 101.3 * ((293 - 0.0065 * z) / 293) ** 5.26
    es = (_es(tx) + _es(tn)) / 2
    ea = min(es, d["humidity"] / 100 * es) if d.get("humidity") is not None else min(es, _es(tn))
    rs = d["sun_mj"]
    rso = _rso_mj(lat, doy, z)
    rel = min(1.0, rs / rso) if rso > 0 else 0.0
    rnl = 4.903e-9 * ((tx + 273.16) ** 4 + (tn + 273.16) ** 4) / 2 * (0.34 - 0.14 * math.sqrt(ea)) * (1.35 * rel - 0.35)
    rn = (1 - 0.23) * rs - rnl
    u2 = 2.0 if d.get("u2") is None else d["u2"]
    return max(0.0, (0.408 * delta * rn + gamma * 900 / (t + 273) * u2 * (es - ea)) / (delta + gamma * (1 + 0.34 * u2)))


def et0(d: Dict[str, Any], lat: Optional[float]) -> Optional[float]:
    """Reference evaporation (mm/day) for one daily row, or None. With the day's satellite sunlight (`sun_mj`, see
    with_sun): FAO-56 Penman-Monteith, which also takes the day's humidity and wind. Without it: Hargreaves, from the
    temperature alone."""
    if lat is None or d.get("t_min") is None or d.get("t_max") is None or d["hours"] < 20:
        return None
    doy = dt.date.fromisoformat(d["day"]).timetuple().tm_yday
    if d.get("sun_mj") is not None:
        return round(_penman(d, lat, doy), 2)
    tmean = (d["t_max"] + d["t_min"]) / 2
    return round(0.0023 * _ra_mm(lat, doy) * (tmean + 17.8) * math.sqrt(max(0.0, d["t_max"] - d["t_min"])), 2)


def _wet(d: Dict[str, Any]) -> bool:
    """A rain day (>= 2.5 mm, the India Meteorological Department's definition)."""
    return (d.get("rain_mm") or 0) >= 2.5


def _sum(rows: List[Dict[str, Any]], k: str) -> Optional[float]:
    vals = [r[k] for r in rows if r.get(k) is not None]
    return round(sum(vals), 1) if vals else None


def day_numbers(rows: List[Dict[str, Any]], today: dt.date, lat: Optional[float],
                normal: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Rain, wet spells, water balance and warmth from daily rows ({'day', 't_min', 't_max', 'rain_mm', 'hours'})."""
    by = {r["day"]: r for r in rows}

    def window(end: dt.date, n: int) -> List[Dict[str, Any]]:
        return [by[(end - dt.timedelta(days=i)).isoformat()] for i in range(n) if (end - dt.timedelta(days=i)).isoformat() in by]

    rain30 = []
    for back in range(0, 4):
        try:
            end = today.replace(year=today.year - back)
        except ValueError:
            end = today.replace(year=today.year - back, day=28)
        w = window(end, 30)
        if len(w) >= 25:
            rain30.append({"year": end.year, "rain_mm": _sum(w, "rain_mm"), "days": len(w)})
    usual30 = None
    if normal and normal.get("rain_mm_per_day"):
        usual30 = round(sum(normal["rain_mm_per_day"][(today - dt.timedelta(days=i)).month - 1] for i in range(30)), 1)
    jan = [r for r in rows if r["day"] >= "%d-01-01" % today.year and r.get("t_min") is not None and r.get("t_max") is not None]
    gdd = round(sum(max(0.0, (r["t_max"] + r["t_min"]) / 2 - GDD_BASE) for r in jan), 0) if jan else None

    def balance(n: int) -> Optional[Dict[str, Any]]:
        w = [r for r in window(today, n) if r["hours"] >= 20]
        e = [x for x in (et0(r, lat) for r in w) if x is not None]
        if len(e) < n * 0.7:
            return None
        rain = _sum(w, "rain_mm") or 0.0
        # beside it, the same days from temperature alone (Hargreaves)
        e_t = [x for x in (et0(_no_sun(r), lat) for r in w) if x is not None]
        return {"days": len(w), "et0_mm": round(sum(e), 1), "rain_mm": rain, "balance_mm": round(rain - sum(e), 1),
                "sun_days": sum(1 for r in w if r.get("sun_mj") is not None), "et0_temp_mm": round(sum(e_t), 1)}

    streak, d = 0, today
    while d.isoformat() in by and _wet(by[d.isoformat()]):
        streak += 1
        d -= dt.timedelta(days=1)
    if streak == 0:
        d = today - dt.timedelta(days=1)
        while d.isoformat() in by and _wet(by[d.isoformat()]):
            streak += 1
            d -= dt.timedelta(days=1)
    t = by.get(today.isoformat())
    return {"today": today.isoformat(),
            "today_summary": {k: t.get(k) for k in ("t_min", "t_max", "rain_mm", "humidity", "hours")} if t else None,
            "rain_30d": rain30, "rain_30d_usual_mm": usual30,
            "gdd": {"since": "%d-01-01" % today.year, "base_c": GDD_BASE, "value": gdd},
            "water_7d": balance(7), "water_30d": balance(30),
            "wet_spell_days": streak, "wet_days_14d": sum(1 for r in window(today, 14) if _wet(r)),
            "first_day": rows[0]["day"] if rows else None}


# ------------------------------------------------------------------ data in
def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _set(con: sqlite3.Connection, k: str, v: str) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?,?)", (k, v))
    con.commit()


def _cache(con: sqlite3.Connection, k: str, v: str) -> None:
    """Keep fetched weather for next time, if the farm file is free within a second. It is only a cache: while a long
    save holds the file, the page shows the fresh weather and the cache is skipped, rather than the page waiting."""
    con.execute("PRAGMA busy_timeout=1000")
    try:
        _set(con, k, v)
    except sqlite3.OperationalError:
        con.rollback()


def _cell_height(got: Dict[str, Any]) -> Optional[float]:
    """The height (m) of NASA POWER's cell, from its answer; for the air pressure in Penman-Monteith."""
    try:
        return float(got["geometry"]["coordinates"][2])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _place(con: sqlite3.Connection) -> Optional[Dict[str, float]]:
    c = farm_centre(con)
    return {"lat": round(c[1], 2), "lon": round(c[0], 2)} if c else None


def station_rows(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    days: Dict[str, Dict[str, Any]] = {}
    for at, attrs in con.execute("SELECT at, attrs FROM events WHERE kind='weather' AND deleted_at IS NULL "
                                 "AND uid LIKE 'wx-%' ORDER BY at"):
        a = json.loads(attrs or "{}")
        if a.get("how") != "measured":
            continue
        days[at[:10]] = {"day": at[:10], "t_min": a.get("t_min"), "t_max": a.get("t_max"), "rain_mm": a.get("rain_mm"),
                         "humidity": a.get("humidity"), "wind_ms": a.get("wind_ms"), "hours": a.get("hours_logged") or 0}
    return [days[d] for d in sorted(days)]


def sunlight(con: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    """NASA POWER's daily sunlight for the farm's area, from what the weather pages keep: {day: {"sun_mj" (MJ/m²),
    "u2" (wind at 2 m over open ground), "humidity", "elev_m" (NASA's cell)}}. Satellite sunlight comes in a few days
    late and starts in 1984."""
    out: Dict[str, Dict[str, Any]] = {}
    kept = json.loads(_meta(con, "wx_history") or "null") or {}
    if kept.get("sun"):
        base = dt.date.fromisoformat(kept["start"])
        rh, wind, z = kept.get("rh") or [], kept.get("wind") or [], kept.get("elev_m") or 0.0
        for i, s in enumerate(kept["sun"]):
            if s is not None:
                out[(base + dt.timedelta(days=i)).isoformat()] = {
                    "sun_mj": s, "u2": wind[i] if i < len(wind) else None, "humidity": rh[i] if i < len(rh) else None, "elev_m": z}
    ar = json.loads(_meta(con, "wx_area") or "null") or {}
    for d in ar.get("days") or []:
        if d.get("sun_mj") is not None:
            out[d["day"]] = {"sun_mj": d["sun_mj"], "u2": d.get("wind_ms"), "humidity": d.get("humidity"), "elev_m": ar.get("elev_m") or 0.0}
    return out


def uses_sun(con: sqlite3.Connection) -> bool:
    """Evaporation from sunlight where it's known (the default), or from temperature alone (farm_meta wx_et0 =
    "temperature")."""
    return (_meta(con, "wx_et0") or "sun") != "temperature"


def sun_for_et0(con: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    return sunlight(con) if uses_sun(con) else {}


def _no_sun(d: Dict[str, Any]) -> Dict[str, Any]:
    """A kept NASA day without its sunlight: with_sun adds it back only when evaporation is to use it."""
    return {k: v for k, v in d.items() if k != "sun_mj"}


def with_sun(row: Dict[str, Any], sun: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """The row with that day's satellite sunlight, open-ground wind and height added; its own values win (the station's
    humidity over NASA's)."""
    s = sun.get(row["day"])
    if not s:
        return row
    out = dict(s)
    out.update({k: v for k, v in row.items() if v is not None})
    return out


def area(con: sqlite3.Connection, fetch: Fetch, now: Optional[dt.datetime] = None) -> Optional[Dict[str, Any]]:
    """NASA POWER days (back to 1 January of last year) and the monthly normal, kept for AREA_TTL_H hours."""
    p = _place(con)
    if not p:
        return None
    now = now or dt.datetime.now(dt.timezone.utc)
    cached = json.loads(_meta(con, "wx_area") or "null")
    if cached and cached.get("place") == p and \
            now - dt.datetime.fromisoformat(cached["fetched_at"]) < dt.timedelta(hours=AREA_TTL_H):
        return cached
    end = now.date() - dt.timedelta(days=1)
    start = dt.date(end.year - 1, 1, 1)
    q = urllib.parse.urlencode({"parameters": "T2M,T2M_MAX,T2M_MIN,PRECTOTCORR,RH2M,WS2M,ALLSKY_SFC_SW_DWN", "community": "AG",
                                "latitude": p["lat"], "longitude": p["lon"], "format": "JSON",
                                "start": start.strftime("%Y%m%d"), "end": end.strftime("%Y%m%d")})
    got = fetch("%s/daily/point?%s" % (POWER, q))
    daily = got["properties"]["parameter"]
    q = urllib.parse.urlencode({"parameters": "T2M,PRECTOTCORR", "community": "AG", "latitude": p["lat"],
                                "longitude": p["lon"], "format": "JSON"})
    clim = fetch("%s/climatology/point?%s" % (POWER, q))["properties"]["parameter"]
    months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
    v = lambda k, d: None if daily.get(k, {}).get(d, -999) in (-999, None) else daily[k][d]  # noqa: E731
    days = [{"day": "%s-%s-%s" % (d[:4], d[4:6], d[6:]), "t_mean": v("T2M", d), "t_max": v("T2M_MAX", d),
             "t_min": v("T2M_MIN", d), "rain_mm": v("PRECTOTCORR", d), "humidity": v("RH2M", d), "wind_ms": v("WS2M", d),
             "sun_mj": v("ALLSKY_SFC_SW_DWN", d)}
            for d in sorted(daily["T2M"])]
    out = {"place": p, "fetched_at": now.isoformat(), "days": days, "elev_m": _cell_height(got),
           "normal": {"t_mean": [clim["T2M"][m] for m in months], "rain_mm_per_day": [clim["PRECTOTCORR"][m] for m in months]}}
    _cache(con, "wx_area", json.dumps(out))
    return out


def met_now(con: sqlite3.Connection, fetch: Fetch, now: Optional[dt.datetime] = None) -> Optional[Dict[str, Any]]:
    """MET Norway's current conditions and next 24 hours, kept for NOW_TTL_MIN minutes."""
    p = _place(con)
    if not p:
        return None
    now = now or dt.datetime.now(dt.timezone.utc)
    cached = json.loads(_meta(con, "wx_now") or "null")
    if cached and cached.get("place") == p and \
            now - dt.datetime.fromisoformat(cached["fetched_at"]) < dt.timedelta(minutes=NOW_TTL_MIN):
        return cached
    d = fetch("%s?lat=%.2f&lon=%.2f" % (MET, p["lat"], p["lon"]))
    ts = d["properties"]["timeseries"]
    hours = []
    for t in ts[:25]:
        det = t["data"]["instant"]["details"]
        nxt = t["data"].get("next_1_hours", {})
        hours.append({"time": t["time"], "t": det.get("air_temperature"), "humidity": det.get("relative_humidity"),
                      "wind_ms": det.get("wind_speed"), "rain_mm": nxt.get("details", {}).get("precipitation_amount"),
                      "symbol": nxt.get("summary", {}).get("symbol_code")})
    i = ts[0]["data"]["instant"]["details"]
    out = {"place": p, "fetched_at": now.isoformat(), "time": ts[0]["time"],
           "now": {"t": i.get("air_temperature"), "humidity": i.get("relative_humidity"), "wind_ms": i.get("wind_speed"),
                   "symbol": ts[0]["data"].get("next_1_hours", {}).get("summary", {}).get("symbol_code")},
           "rain_next_24h_mm": round(sum(h["rain_mm"] or 0 for h in hours[:24]), 1), "hours": hours}
    _cache(con, "wx_now", json.dumps(out))
    return out


def _now_block(nw: Optional[Dict[str, Any]], now: dt.datetime) -> Optional[Dict[str, Any]]:
    cur = (nw or {}).get("now") or {}
    if not nw or cur.get("t") is None:
        return None
    age = (now - dt.datetime.fromisoformat(nw["time"].replace("Z", "+00:00"))).total_seconds() / 60
    if age >= 180:
        return None
    rain_soon = sum((h.get("rain_mm") or 0) for h in (nw.get("hours") or [])[:1])
    reasons = (["too windy"] if (cur.get("wind_ms") or 0) > 3 else []) + \
              (["raining"] if rain_soon > 0 or "rain" in (cur.get("symbol") or "") else []) + \
              (["too hot"] if cur["t"] > 32 else []) + (["leaves likely wet"] if (cur.get("humidity") or 0) >= 95 else [])
    temps = [h["t"] for h in nw["hours"][:24] if h.get("t") is not None]
    return {"age_min": max(0, round(age)), "t_c": cur["t"], "rh": cur.get("humidity"), "wind_ms": cur.get("wind_ms"),
            "symbol": cur.get("symbol"), "spray_ok": not reasons, "spray_reasons": reasons,
            "rain_next_24h_mm": nw.get("rain_next_24h_mm"),
            "next_24h": {"t_min": min(temps), "t_max": max(temps)} if temps else None, "hours": nw["hours"][:24]}


def _station_now(con: sqlite3.Connection, out: Dict[str, Any], now: dt.datetime) -> None:
    """What the farm's own station measured in the last 30 minutes beats the forecast's guess for 'now' (and spraying).
    The forecast still gives the next 24 hours."""
    from .station import from_archive
    a = from_archive(con)
    if not a or not a.get("at") or now.timestamp() - a["at"] > 1800 or a.get("temp_c") is None:
        return
    blk = dict(out.get("now") or {})
    rain_soon = sum((h.get("rain_mm") or 0) for h in (blk.get("hours") or [])[:1])
    reasons = (["too windy"] if (a.get("wind_ms") or 0) > 3 else []) + \
              (["raining"] if (a.get("rain_rate_mmh") or 0) > 0 or rain_soon > 0 else []) + \
              (["too hot"] if a["temp_c"] > 32 else []) + (["leaves likely wet"] if (a.get("rh") or 0) >= 95 else [])
    blk.update(age_min=max(0, round((now.timestamp() - a["at"]) / 60)), t_c=a["temp_c"], rh=a.get("rh"),
               wind_ms=a.get("wind_ms"), spray_ok=not reasons, spray_reasons=reasons, measured=True)
    out["now"] = blk


def merge_station(area_days: Dict[str, Dict[str, Any]], rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The station's days over the area's, by the one rain rule used everywhere (history.daily, the reports): on any
    day the station has a record, its rain is the day's rain, even when it missed some hours; NASA's figure only on days
    with no station record. A day the station measured whole is the station's row; a part day keeps the area's
    temperatures (for evaporation) with the station's rain."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        a = area_days.get(r["day"])
        if r["hours"] >= 20 or a is None:
            out[r["day"]] = r
        elif r.get("rain_mm") is not None:
            out[r["day"]] = dict(a, rain_mm=r["rain_mm"], rain_from_station=True)
    return out


def farm_weather(con: sqlite3.Connection, fetch: Fetch = http_json, now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """The farm's weather card: the station when it has the last 30 days, otherwise the area's."""
    from .counts import today as _farm_today
    now = now or dt.datetime.now(dt.timezone.utc)
    today = _farm_today(con, now)          # the farm's date, not the UTC one
    p = _place(con)
    rows = station_rows(con)
    recent = [r for r in rows if r["day"] >= (today - dt.timedelta(days=30)).isoformat() and r["hours"] >= 20]
    errors: List[str] = []
    ar = None
    try:
        ar = area(con, fetch, now)
    except Exception as ex:  # offline: say so, show what the farm file has
        errors.append("area weather: %s" % ex)
        ar = json.loads(_meta(con, "wx_area") or "null")
    try:
        nw = met_now(con, fetch, now)
    except Exception as ex:
        errors.append("current conditions: %s" % ex)
        nw = json.loads(_meta(con, "wx_now") or "null")
    normal = (ar or {}).get("normal")
    if len(recent) >= 20:
        # The station's full days, with the area's days filling the gaps (before it started, or days it missed).
        merged = {d["day"]: dict(_no_sun(d), hours=24, filled=True) for d in (ar or {}).get("days", [])
                  if d.get("t_max") is not None and d.get("rain_mm") is not None}
        merged.update(merge_station(merged, rows))
        sun = sun_for_et0(con)
        mrows = [with_sun(merged[k], sun) for k in sorted(merged)]
        out = day_numbers(mrows, today, p["lat"] if p else None, normal)
        out.update(source="station", data_to=rows[-1]["day"], station_from=rows[0]["day"],
                   filled_days=sum(1 for r in mrows if r.get("filled")))
        # Warmth from the station's own days only: the area's grid square takes in the warmer plains below a hill farm.
        since = max("%d-01-01" % today.year, rows[0]["day"])
        own = [r for r in rows if r["day"] >= since and r["hours"] >= 20 and r.get("t_min") is not None and r.get("t_max") is not None]
        out["gdd"] = {"since": since, "base_c": GDD_BASE,
                      "value": round(sum(max(0.0, (r["t_max"] + r["t_min"]) / 2 - GDD_BASE) for r in own), 0) if own else None}
    elif ar and ar.get("days"):
        sun = sun_for_et0(con)
        arows = [with_sun(dict(_no_sun(d), hours=24), sun) for d in ar["days"] if d.get("t_max") is not None and d.get("rain_mm") is not None]
        last = dt.date.fromisoformat(arows[-1]["day"])
        out = day_numbers(arows, last, p["lat"] if p else None, normal)
        out.update(source="area", data_to=arows[-1]["day"])
    else:
        out = {"source": None}
    out["now"] = _now_block(nw, now)
    _station_now(con, out, now)
    out["errors"] = errors
    out["et0_how"] = ("FAO-56 Penman-Monteith with NASA POWER's satellite sunlight for the area (it comes in a few days late); "
                      "Hargreaves, from temperature alone, for days without it") if uses_sun(con) else \
        "Hargreaves, from temperature alone"
    out["credits"] = ["MET Norway (api.met.no), CC BY 4.0: now and the next 24 hours"] + (
        ["NASA POWER (power.larc.nasa.gov), public domain: daily rain, temperature and sunlight for the area"] if out.get("source") == "area"
        else ["NASA POWER (power.larc.nasa.gov), public domain: the area's normal rain, daily sunlight, and days before the station or missed by it"]
        if normal else [])
    return out
