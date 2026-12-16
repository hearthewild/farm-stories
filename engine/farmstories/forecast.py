"""Forecasts and what to do about them.

The forecast comes from MET Norway by default (free, CC BY 4.0, about 9 days). A farmer can choose Open-Meteo (free,
no key, CC BY 4.0) or bring their own forecaster: a JSON address with {lat}, {lon} and optionally {key} in it, read as
Open-Meteo-style or MET-style answers, plus a link to the forecaster's own page for the full picture.
Only the farm's position rounded to 0.01 degree (about 1 km) is sent, never the farm's name or anything else.

advice(con, fc) turns the forecast into plain things to do on this farm: rain coming (plant what is planned, hold the
manure, no spraying), a dry spell (water young plants, mulch), heat, wind, and long damp spells (fungus on pepper).
It uses the farm's own records: plants put in during the last year, pepper vines, and plan lines waiting for rain.

Settings: farm_meta 'forecast': {"provider": "met"|"open-meteo"|"custom", "url", "key", "format": "open-meteo"|"met",
"name", "link"}. The answer is kept 30 minutes in farm_meta 'wx_fc'.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import urllib.parse
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional

from . import counts as _c
from .weather import MET, http_json, _place

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
TTL_MIN = 30
Fetch = Callable[[str], Any]

# WMO weather codes (Open-Meteo) to MET-style symbols, so one set of icons serves both.
WMO = {0: "clearsky", 1: "fair", 2: "partlycloudy", 3: "cloudy", 45: "fog", 48: "fog", 51: "lightrain", 53: "lightrain",
       55: "rain", 56: "lightrain", 57: "rain", 61: "lightrain", 63: "rain", 65: "heavyrain", 66: "rain", 67: "heavyrain",
       80: "lightrainshowers", 81: "rainshowers", 82: "heavyrainshowers", 95: "rainandthunder", 96: "heavyrainandthunder",
       99: "heavyrainandthunder"}
PROVIDERS = {
    "met": {"name": "Yr (MET Norway)", "credit": "MET Norway (api.met.no), CC BY 4.0"},
    "open-meteo": {"name": "Open-Meteo", "credit": "Open-Meteo (open-meteo.com), CC BY 4.0"},
}


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _set(con: sqlite3.Connection, k: str, v: str) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (k, v))


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    s = json.loads(_meta(con, "forecast") or "{}")
    return {"provider": s.get("provider") or "met", "url": s.get("url") or "", "format": s.get("format") or "open-meteo",
            "name": s.get("name") or "", "link": s.get("link") or "", "has_key": bool(s.get("key")),
            "providers": [{"id": k, **v} for k, v in PROVIDERS.items()] + [{"id": "custom", "name": "Your own forecaster"}]}


def save_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    s = json.loads(_meta(con, "forecast") or "{}")
    p = body.get("provider", s.get("provider") or "met")
    if p not in ("met", "open-meteo", "custom"):
        raise ValueError("the forecaster is met, open-meteo or custom")
    s["provider"] = p
    # a saved key goes only to the address it was given for: a new address (any device could send one) drops it
    if "url" in body and str(body["url"] or "").strip() != (s.get("url") or "") and not str(body.get("key") or "").strip():
        s.pop("key", None)
    for k in ("url", "link"):
        if k in body:
            v = str(body[k] or "").strip()
            if v and not re.match(r"^https://[^\s]{4,400}$", v):
                raise ValueError("the %s should start with https://" % ("forecast address" if k == "url" else "link"))
            s[k] = v
    if "format" in body:
        if body["format"] not in ("open-meteo", "met"):
            raise ValueError("the answer format is open-meteo or met")
        s["format"] = body["format"]
    if "name" in body:
        s["name"] = str(body["name"] or "").strip()[:60]
    if "key" in body and body["key"] is not None:          # blank keeps the key; "-" removes it
        k = str(body["key"]).strip()
        if k == "-":
            s.pop("key", None)
        elif k:
            s["key"] = k[:300]
    if p == "custom" and not s.get("url"):
        raise ValueError("give your forecaster's address, with {lat} and {lon} in it")
    _set(con, "forecast", json.dumps(s))
    _set(con, "wx_fc", "null")
    con.commit()
    return settings(con)


# ------------------------------------------------------------------ reading a forecast
def _from_met(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for t in d["properties"]["timeseries"]:
        det = t["data"]["instant"]["details"]
        nxt = t["data"].get("next_1_hours") or t["data"].get("next_6_hours") or {}
        span = 1 if "next_1_hours" in t["data"] else 6
        out.append({"time": t["time"], "t": det.get("air_temperature"), "humidity": det.get("relative_humidity"),
                    "wind_ms": det.get("wind_speed"), "gust_ms": det.get("wind_speed_of_gust"),
                    "wind_from": det.get("wind_from_direction"), "rain_mm": (nxt.get("details") or {}).get("precipitation_amount"),
                    "rain_prob": (nxt.get("details") or {}).get("probability_of_precipitation"),
                    "symbol": (nxt.get("summary") or {}).get("symbol_code"), "span_h": span})
    return out


def _from_open_meteo(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    h = d.get("hourly") or {}
    times = h.get("time") or []
    g = lambda k, i: (h.get(k) or [None] * len(times))[i]  # noqa: E731
    off = dt.timedelta(seconds=d.get("utc_offset_seconds") or 0)
    out = []
    for i, t in enumerate(times):
        when = (dt.datetime.fromisoformat(t) - off).replace(tzinfo=dt.timezone.utc) if "T" in t else None
        code = g("weather_code", i)
        night = g("is_day", i) == 0
        sym = WMO.get(int(code)) if code is not None else None
        if sym and sym in ("clearsky", "fair", "partlycloudy"):
            sym += "_night" if night else "_day"
        wind = g("wind_speed_10m", i)
        gust = g("wind_gusts_10m", i)
        out.append({"time": when.strftime("%Y-%m-%dT%H:%M:%SZ") if when else t, "t": g("temperature_2m", i),
                    "humidity": g("relative_humidity_2m", i), "wind_ms": round(wind / 3.6, 1) if wind is not None else None,
                    "gust_ms": round(gust / 3.6, 1) if gust is not None else None, "wind_from": g("wind_direction_10m", i),
                    "rain_mm": g("precipitation", i), "rain_prob": g("precipitation_probability", i), "symbol": sym, "span_h": 1})
    return out


def _url(con: sqlite3.Connection, s: Dict[str, Any], p: Dict[str, float]) -> str:
    lat, lon = "%.2f" % p["lat"], "%.2f" % p["lon"]
    prov = s.get("provider") or "met"
    if prov == "open-meteo":
        return OPEN_METEO + "?" + urllib.parse.urlencode({
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 8, "wind_speed_unit": "kmh",
            "hourly": "temperature_2m,relative_humidity_2m,precipitation,precipitation_probability,weather_code,"
                      "wind_speed_10m,wind_gusts_10m,wind_direction_10m,is_day"})
    if prov == "custom":
        return s["url"].replace("{lat}", lat).replace("{lon}", lon).replace("{key}", urllib.parse.quote(s.get("key") or ""))
    return "%s?lat=%s&lon=%s" % (MET.replace("/compact", "/complete"), lat, lon)


def _days(hours: List[Dict[str, Any]], tz: dt.tzinfo) -> List[Dict[str, Any]]:
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for h in hours:
        try:
            local = dt.datetime.fromisoformat(h["time"].replace("Z", "+00:00")).astimezone(tz)
        except ValueError:
            continue
        by[local.date().isoformat()].append(dict(h, hour=local.hour))
    out = []
    for day in sorted(by):
        hs = by[day]
        ts = [h["t"] for h in hs if h.get("t") is not None]
        if not ts:
            continue
        # Rain: hourly steps add up; 6-hour steps (later days in MET) count once each.
        rain = sum((h.get("rain_mm") or 0) for h in hs)
        mid = min(hs, key=lambda h: abs(h["hour"] - 13))
        probs = [h["rain_prob"] for h in hs if h.get("rain_prob") is not None]
        out.append({"date": day, "t_min": round(min(ts), 1), "t_max": round(max(ts), 1), "rain_mm": round(rain, 1),
                    "rain_prob": max(probs) if probs else None,
                    "wind_max_kmh": round(max((h.get("gust_ms") or h.get("wind_ms") or 0) for h in hs) * 3.6),
                    "humidity": round(sum(h.get("humidity") or 0 for h in hs) / len(hs)) if hs else None,
                    "symbol": mid.get("symbol"), "hours": len(hs), "partial": len(hs) < 4 and not any(h.get("span_h") == 6 for h in hs)})
    return out


def forecast(con: sqlite3.Connection, fetch: Optional[Fetch] = None, now: Optional[dt.datetime] = None) -> Optional[Dict[str, Any]]:
    p = _place(con)
    if not p:
        return None
    now = now or dt.datetime.now(dt.timezone.utc)
    s = json.loads(_meta(con, "forecast") or "{}")
    prov = s.get("provider") or "met"
    cached = json.loads(_meta(con, "wx_fc") or "null")
    if cached and cached.get("provider") == prov and \
            now - dt.datetime.fromisoformat(cached["fetched_at"]) < dt.timedelta(minutes=TTL_MIN):
        return cached
    d = (fetch or http_json)(_url(con, s, p))
    fmt = "met" if prov == "met" else "open-meteo" if prov == "open-meteo" else s.get("format") or "open-meteo"
    hours = _from_met(d) if fmt == "met" else _from_open_meteo(d)
    hours = [h for h in hours if h["time"] >= (now - dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")]
    name = s.get("name") if prov == "custom" else PROVIDERS[prov]["name"]
    link = s.get("link") or ("https://www.yr.no/en/forecast/daily-table/%.2f,%.2f" % (p["lat"], p["lon"]) if prov == "met"
                             else "https://open-meteo.com/en/docs#latitude=%.2f&longitude=%.2f" % (p["lat"], p["lon"]) if prov == "open-meteo"
                             else None)
    out = {"provider": prov, "name": name or "Your forecaster", "link": link, "fetched_at": now.isoformat(),
           "credit": PROVIDERS.get(prov, {}).get("credit") or "Forecast from %s" % (name or "your forecaster"),
           "hours": [h for h in hours if h.get("span_h") == 1][:48], "days": _days(hours, _c.farm_tz(con))[:9]}
    _set(con, "wx_fc", json.dumps(out))
    con.commit()
    return out


# ------------------------------------------------------------------ what to do about it
def _farm(con: sqlite3.Connection, today: dt.date) -> Dict[str, Any]:
    year_ago = (today - dt.timedelta(days=365)).isoformat()
    young = con.execute("SELECT count(*) FROM plants_now WHERE status='alive' AND planted_on >= ?", (year_ago,)).fetchone()[0]
    pepper = con.execute("SELECT count(*) FROM plants_now WHERE status='alive' AND (common_name LIKE '%pepper%' "
                         "OR scientific_name LIKE 'Piper nigrum%')").fetchone()[0]
    waiting = con.execute("SELECT count(*), COALESCE(sum(count),0) FROM plan_items WHERE deleted_at IS NULL AND "
                          "status='accepted' AND (season LIKE '%rain%' OR season LIKE '%monsoon%')").fetchone()
    planned = con.execute("SELECT count(*) FROM plants_now WHERE status='planned'").fetchone()[0]
    return {"young": young, "pepper": pepper, "plan_lines": waiting[0], "plan_plants": waiting[1] or planned}


def _dname(day: str, today: dt.date) -> str:
    d = dt.date.fromisoformat(day)
    n = (d - today).days
    return "today" if n == 0 else "tomorrow" if n == 1 else d.strftime("%A")


def advice(con: sqlite3.Connection, fc: Optional[Dict[str, Any]], today: Optional[dt.date] = None) -> List[Dict[str, Any]]:
    """Plain things to do in the coming days, most pressing first. tone: rain | dry | heat | wind | damp | good."""
    if not fc or not fc.get("days"):
        return []
    tz = _c.farm_tz(con)
    today = today or dt.datetime.now(tz).date()
    days = [d for d in fc["days"] if d["date"] >= today.isoformat()][:8]
    f = _farm(con, today)
    out: List[Dict[str, Any]] = []
    rain3 = sum(d["rain_mm"] for d in days[:3])
    wet = [d for d in days if d["rain_mm"] >= 5]
    heavy = [d for d in days if d["rain_mm"] >= 40]
    if heavy:
        d = heavy[0]
        out.append({"tone": "rain", "when": _dname(d["date"], today), "what": "Heavy rain: %d mm forecast %s." % (d["rain_mm"], _dname(d["date"], today)),
                    "do": "Clear the drains and swale inlets beforehand, and keep manure and compost covered or spread after it."})
    if wet:
        d = wet[0]
        lines = []
        if f["plan_plants"]:
            lines.append("Plant the %d planned plants just before or after it, so the rain waters them in." % f["plan_plants"])
        lines.append("Hold any spraying or foliar feed: rain within a day washes it off.")
        if not heavy:
            lines.append("Spread manure or compost a day before, so the rain takes it into the soil.")
        out.append({"tone": "rain", "when": _dname(d["date"], today),
                    "what": "Rain from %s: %.0f mm over the next %d days." % (_dname(d["date"], today), sum(x["rain_mm"] for x in days), len(days)),
                    "do": " ".join(lines)})
    dry_run = 0
    for d in days:
        if d["rain_mm"] < 1:
            dry_run += 1
        else:
            break
    if dry_run >= 5:
        hot = max(d["t_max"] for d in days[:dry_run])
        out.append({"tone": "dry", "when": "next %d days" % dry_run, "what": "No rain for at least %d days, up to %.0f°C." % (dry_run, hot),
                    "do": ("Water the %d plants put in this year deeply, in the evening, and mulch around them. " % f["young"] if f["young"] else
                           "Water young plants deeply in the evening and keep their mulch thick. ") +
                          "A good stretch for harvest, drying and weeding."})
    hot = [d for d in days if d["t_max"] >= 35]
    if hot:
        d = max(hot, key=lambda x: x["t_max"])
        out.append({"tone": "heat", "when": _dname(d["date"], today), "what": "Hot: %.0f°C %s." % (d["t_max"], _dname(d["date"], today)),
                    "do": "Shade the nursery and new saplings, water before 9 am or after 5 pm, and keep heavy work to the morning."})
    windy = [d for d in days if d["wind_max_kmh"] >= 40]
    if windy:
        d = windy[0]
        out.append({"tone": "wind", "when": _dname(d["date"], today), "what": "Gusts to %d km/h %s." % (d["wind_max_kmh"], _dname(d["date"], today)),
                    "do": "Stake young trees and tie pepper vines to their supports; nothing gets sprayed in wind."})
    damp = 0
    for d in days:
        damp = damp + 1 if (d.get("humidity") or 0) >= 85 and d["t_max"] >= 20 else 0
        if damp >= 3:
            out.append({"tone": "damp", "when": "this week", "what": "Several warm, damp days in a row.",
                        "do": ("Fungus weather: look at the %d pepper vines for yellowing and wilting at the base, and keep water from pooling round them. " % f["pepper"]
                               if f["pepper"] else "Fungus weather: check leaves for spots and mildew, and keep air moving through dense growth. ")})
            break
    # A good window to spray or do leaf work: tomorrow morning dry, calm and not too hot.
    hrs = fc.get("hours") or []
    win = []
    for h in hrs:
        try:
            local = dt.datetime.fromisoformat(h["time"].replace("Z", "+00:00")).astimezone(tz)
        except ValueError:
            continue
        if local.date() in (today, today + dt.timedelta(days=1)) and 6 <= local.hour <= 10:
            ok = (h.get("rain_mm") or 0) == 0 and (h.get("wind_ms") or 0) <= 3 and (h.get("t") or 0) <= 30
            win.append((local, ok))
    good = [w for w, ok in win if ok]
    if good and rain3 < 2:
        w = good[0]
        out.append({"tone": "good", "when": _dname(w.date().isoformat(), today),
                    "what": "Calm and dry %s from %d am." % (_dname(w.date().isoformat(), today), w.hour),
                    "do": "The best window for any spraying, pruning or grafting: leaves are dry and nothing drifts."})
    if not out:
        out.append({"tone": "good", "when": "this week", "what": "Settled weather, nothing out of the ordinary.",
                    "do": "Carry on with the usual work."})
    return out


# ------------------------------------------------------------------ the weather page, in one answer
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def _deg(v: Any) -> Optional[float]:
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str) and v.upper() in COMPASS:
        return COMPASS.index(v.upper()) * 22.5
    return None


def board(con: sqlite3.Connection, fetch: Optional[Fetch] = None, now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """Everything the weather page draws: now, the next 24 hours, rain today, this year against the usual, the
    forecast for the week and what to do about it."""
    from . import station as _station
    from . import weather as _weather
    now = now or dt.datetime.now(dt.timezone.utc)
    tz = _c.farm_tz(con)
    today = now.astimezone(tz).date()
    errors: List[str] = []
    p = _place(con)
    try:
        fc = forecast(con, fetch, now)
    except Exception as ex:  # offline or a wrong address: say so, keep the last one
        errors.append("forecast: %s" % ex)
        fc = json.loads(_meta(con, "wx_fc") or "null")
    whole = (fc or {}).get("hours") or []
    if fc:      # a kept one may be days old: what has passed is not what is coming
        gone = (now - dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        fc = dict(fc, hours=[h for h in whole if h["time"] >= gone],
                  days=[d for d in fc.get("days") or [] if d["date"] >= today.isoformat()])
    try:
        ar = _weather.area(con, fetch or http_json, now)
    except Exception as ex:
        errors.append("usual weather: %s" % ex)
        ar = json.loads(_meta(con, "wx_area") or "null")
    try:
        from . import history as _history
        _history.ensure(con, fetch or http_json, today)   # NASA's record back to 1981, topped up weekly
    except Exception as ex:  # noqa: BLE001
        errors.append("long-term weather: %s" % ex)
    # This year's days: the farm's station where it has a full day, the area's elsewhere.
    jan1 = "%d-01-01" % today.year
    # Rain by the one rule (weather.merge_station): the station's figure on any day it has a record.
    rows = {d["day"]: dict(d, measured=False) for d in (ar or {}).get("days", []) if d["day"] >= jan1}
    for k, r in _weather.merge_station(rows, [r for r in _weather.station_rows(con) if r["day"] >= jan1]).items():
        rows[k] = dict(r, measured=True)
    days = []
    for k in sorted(rows):
        r = rows[k]
        tm = r.get("t_mean") if r.get("t_mean") is not None else (
            (r["t_max"] + r["t_min"]) / 2 if r.get("t_max") is not None and r.get("t_min") is not None else None)
        days.append({"date": k, "t_mean": tm, "t_max": r.get("t_max"), "t_min": r.get("t_min"), "rain_mm": r.get("rain_mm"),
                     "humidity": r.get("humidity"), "wind_ms": r.get("wind_ms"), "measured": r["measured"]})
    st = _station.settings(con)
    live = None
    if st.get("host") or st.get("site") or st.get("uploads"):
        try:
            live = _station.live(con)
        except Exception as ex:
            errors.append("station: %s" % ex)
    ln = (live or {}).get("now") or {}
    fresh = ln.get("at") and now.timestamp() - ln["at"] < 1800 if isinstance(ln.get("at"), (int, float)) else False
    hours = (fc or {}).get("hours") or []
    first = hours[0] if hours else {}
    if fresh and ln.get("temp_c") is not None:
        cur = {"provider": "station", "t": ln["temp_c"], "feels": ln.get("feels_c"), "humidity": ln.get("rh"),
               "wind_ms": ln.get("wind_ms"), "gust_ms": ln.get("gust_ms"), "wind_from": _deg(ln.get("wind_from")),
               "pressure_hpa": ln.get("pressure_hpa"), "trend_hpa": ln.get("trend_hpa"), "symbol": first.get("symbol"),
               "today": ln.get("today"), "sunrise": ln.get("sunrise"), "sunset": ln.get("sunset")}
    elif first:
        cur = {"provider": "forecast", "t": first.get("t"), "humidity": first.get("humidity"), "wind_ms": first.get("wind_ms"),
               "gust_ms": first.get("gust_ms"), "wind_from": first.get("wind_from"), "symbol": first.get("symbol")}
    else:
        cur = None
    # Rain since midnight, hour by hour, from the station's records.
    rain_today = None
    midnight = dt.datetime.combine(today, dt.time(0), tz).timestamp()
    try:
        recs = con.execute("SELECT at, rain_mm FROM station_archive WHERE at > ? ORDER BY at", (midnight,)).fetchall()
    except sqlite3.OperationalError:
        recs = []
    if recs:
        by = [0.0] * 24                  # a reading ends its interval: the one at 00:00 is yesterday's
        for at, mm in recs:
            by[dt.datetime.fromtimestamp(at - 1, tz).hour] += mm or 0
        last = dt.datetime.fromtimestamp(recs[-1][0] - 1, tz).hour
        rain_today = {"mm": round(sum(by), 1), "measured": True, "hours": [round(x, 1) for x in by], "until_hour": last}
    elif whole:
        by = [0.0] * 24
        for h in whole:
            t = dt.datetime.fromisoformat(h["time"].replace("Z", "+00:00")).astimezone(tz)
            if t.date() == today:
                by[t.hour] += h.get("rain_mm") or 0
        rain_today = {"mm": round(sum(by), 1), "measured": False, "hours": [round(x, 1) for x in by], "until_hour": 23}
    return {"today": today.isoformat(), "lat": round(p["lat"], 1) if p else None, "lon": round(p["lon"], 1) if p else None,
            "now": cur, "hours": hours[:24], "rain_next_24h_mm": round(sum(h.get("rain_mm") or 0 for h in hours[:24]), 1),
            "rain_today": rain_today, "days": days, "normal": (ar or {}).get("normal"),
            "station_days": sum(1 for d in days if d["measured"]), "station_site": st.get("site") or None,
            "station_name": ln.get("name"),
            "forecast": {k: (fc or {}).get(k) for k in ("name", "link", "credit", "days", "fetched_at", "provider")} if fc else None,
            "advice": advice(con, fc, today), "errors": errors,
            "credits": [c for c in [(fc or {}).get("credit"),
                                    "NASA POWER (power.larc.nasa.gov), public domain: the usual weather" if ar else None,
                                    "Your weather station: now, rain today and measured days" if live or rows else None] if c]}
