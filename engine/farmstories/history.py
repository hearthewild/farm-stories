"""The long view of the farm's weather: the station's own days, and before them (and in its gaps) NASA POWER's daily
record for the area back to 1981.

NASA POWER (power.larc.nasa.gov, public domain) is a satellite and weather-model estimate for a ~50 km cell, not a
gauge on the farm: it smooths out local showers and can be off by a fair amount in a given month. So every number
says where it came from, the station's days always win, and the farmer can leave NASA out of the sums (farm_meta
"wx_online" = "0") or see both side by side.

Kept in farm_meta "wx_history": {"place", "fetched_at", "start", "elev_m", "rain", "tmax", "tmin", "rh", "wind", "sun"}
with one value per day from `start` (None where missing), refreshed weekly. "sun" is the day's sunlight (MJ/m², from
satellites, from 1984), "rh" the mean humidity and "wind" the wind at 2 m: for evaporation (weather.et0) and for
sunny or cloudy days. A record kept before sunlight was added is fetched again whole."""
import datetime as dt
import json
import sqlite3
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Tuple

from .counts import today as _farm_today

POWER = "https://power.larc.nasa.gov/api/temporal/daily/point"
FIRST = dt.date(1981, 1, 1)
TTL_DAYS = 7
DAYS_IN = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
KEEP = (("rain", "PRECTOTCORR"), ("tmax", "T2M_MAX"), ("tmin", "T2M_MIN"), ("rh", "RH2M"), ("wind", "WS2M"),
        ("sun", "ALLSKY_SFC_SW_DWN"))
Fetch = Callable[[str], Any]


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def use_online(con: sqlite3.Connection) -> bool:
    return (_meta(con, "wx_online") or "1") != "0"


def set_use_online(con: sqlite3.Connection, on: bool) -> Dict[str, Any]:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('wx_online', ?)", ("1" if on else "0",))
    con.commit()
    return {"online": on}


def ensure(con: sqlite3.Connection, fetch: Fetch, today: Optional[dt.date] = None) -> Optional[Dict[str, Any]]:
    """Fetch (or top up) NASA's daily record for the farm's place. Returns what is kept, or None with no place."""
    from . import weather as _w
    p = _w._place(con)
    if not p:
        return None
    today = today or dt.date.today()
    kept = json.loads(_meta(con, "wx_history") or "null")
    same = bool(kept and kept.get("place") == p and "sun" in kept)
    if same and (today - dt.date.fromisoformat(kept["fetched_at"][:10])).days < TTL_DAYS:
        return kept
    start = FIRST
    if same:
        start = dt.date.fromisoformat(kept["start"]) + dt.timedelta(days=max(0, len(kept["rain"]) - 60))
    end = today - dt.timedelta(days=1)
    q = urllib.parse.urlencode({"parameters": ",".join(n for _, n in KEEP), "community": "AG", "latitude": p["lat"],
                                "longitude": p["lon"], "format": "JSON", "start": start.strftime("%Y%m%d"), "end": end.strftime("%Y%m%d")})
    got = fetch("%s?%s" % (POWER, q))
    par = got["properties"]["parameter"]
    v = lambda k, d: None if par.get(k, {}).get(d, -999) in (-999, None) else round(par[k][d], 2)  # noqa: E731
    if not same:
        kept = {"place": p, "start": FIRST.isoformat(), **{k: [] for k, _ in KEEP}}
    kept["elev_m"] = _w._cell_height(got) or kept.get("elev_m")
    base = dt.date.fromisoformat(kept["start"])
    for d in sorted(par["PRECTOTCORR"]):
        day = dt.date(int(d[:4]), int(d[4:6]), int(d[6:]))
        i = (day - base).days
        for k, name in KEEP:
            arr = kept[k]
            while len(arr) <= i:
                arr.append(None)
            arr[i] = v(name, d)
    kept["fetched_at"] = today.isoformat()
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('wx_history', ?)", (json.dumps(kept, separators=(",", ":")),))
    con.commit()
    return kept


def _nasa_days(con: sqlite3.Connection) -> Dict[str, Tuple[Optional[float], Optional[float], Optional[float]]]:
    kept = json.loads(_meta(con, "wx_history") or "null")
    out: Dict[str, Tuple[Optional[float], Optional[float], Optional[float]]] = {}
    if kept:
        base = dt.date.fromisoformat(kept["start"])
        for i, r in enumerate(kept["rain"]):
            out[(base + dt.timedelta(days=i)).isoformat()] = (r, kept["tmax"][i], kept["tmin"][i])
    # The recent NASA days the weather page fetched fill anything newer.
    for d in (json.loads(_meta(con, "wx_area") or "null") or {}).get("days", []):
        if d["day"] not in out and d.get("rain_mm") is not None:
            out[d["day"]] = (d["rain_mm"], d.get("t_max"), d.get("t_min"))
    return out


def climate(con: sqlite3.Connection, today: Optional[dt.date] = None, online: Optional[bool] = None) -> Dict[str, Any]:
    """Rain and evaporation for the sums: the last 365 days, the usual month, and where each came from."""
    from . import weather as _w
    today = today or _farm_today(con)
    online = use_online(con) if online is None else online
    lat = (_w._place(con) or {}).get("lat")
    station = {d["day"]: d for d in _w.station_rows(con)}
    nasa = _nasa_days(con) if online else {}
    sun = _w.sun_for_et0(con)
    # Day by day, the one rain rule: the station's rain on any day it has a record, else NASA's. Evaporation from the
    # station's temperatures when it measured the whole day, else NASA's; with the day's sunlight.
    def day(d: str) -> Tuple[Optional[float], Optional[Dict[str, Any]], str]:
        s = station.get(d)
        n = nasa.get(d)
        nrow = _w.with_sun({"day": d, "t_max": n[1], "t_min": n[2], "hours": 24}, sun) if n and n[1] is not None else None
        if s and s.get("rain_mm") is not None:
            full = (s.get("hours") or 0) >= 20
            return s["rain_mm"], _w.with_sun(s, sun) if full or nrow is None else nrow, "station"
        if n and n[0] is not None:
            return n[0], nrow, "nasa"
        return None, None, ""
    last, from_s, from_n = [], 0, 0
    for i in range(365, 0, -1):
        r, _, src = day((today - dt.timedelta(days=i)).isoformat())
        if r is not None:
            last.append(r)
            from_s += src == "station"
            from_n += src == "nasa"
    # The usual month: every whole year on record (both sources, or the station alone).
    first = min([dt.date.fromisoformat(d) for d in station] + ([dt.date.fromisoformat(min(nasa))] if nasa else []), default=today)
    month_rain: Dict[int, List[float]] = {}
    month_et: Dict[int, List[float]] = {}
    month_et_t: Dict[int, List[float]] = {}       # the same days from temperature alone (Hargreaves), to show beside it
    years: Dict[int, Dict[str, Any]] = {}
    d = first
    while d < today:
        r, row, src = day(d.isoformat())
        if r is not None:
            y = years.setdefault(d.year, {"year": d.year, "rain_mm": 0.0, "days": 0, "station_days": 0})
            y["rain_mm"] += r
            y["days"] += 1
            y["station_days"] += src == "station"
            month_rain.setdefault(d.month, []).append(r)
            e = _w.et0(row, lat) if row else None
            if e:
                month_et.setdefault(d.month, []).append(e)
                e_t = _w.et0(_w._no_sun(row), lat) if row.get("sun_mj") is not None else e
                if e_t:
                    month_et_t.setdefault(d.month, []).append(e_t)
        d += dt.timedelta(days=1)
    normal = [round(sum(month_rain[m]) / len(month_rain[m]), 3) if month_rain.get(m) else None for m in range(1, 13)]
    et0 = [round(sum(month_et[m]) / len(month_et[m]), 2) if month_et.get(m) else None for m in range(1, 13)]
    et0_temp = [round(sum(month_et_t[m]) / len(month_et_t[m]), 2) if month_et_t.get(m) else None for m in range(1, 13)]
    normal_year = sum((normal[m] or 0) * DAYS_IN[m] for m in range(12))
    whole = [y for y in years.values() if y["days"] >= 360]
    span = "%d–%d" % (min(years), max(years)) if years else ""
    src = []
    if from_s:
        src.append("the farm's station for %d days" % from_s)
    if from_n:
        src.append("NASA POWER (an estimate for the area, not the farm's own gauge) for %d" % from_n)
    return {"online": online, "rain_days": last, "rain_from": ", ".join(src) or "no rain records yet",
            "normal_mm_day": normal, "normal_year_mm": round(normal_year), "et0": et0, "et0_temp": et0_temp,
            "years_from": span, "years": [dict(y, rain_mm=round(y["rain_mm"])) for y in sorted(years.values(), key=lambda y: y["year"])],
            "whole_years": len(whole),
            "normal_from": ("%d year%s (%s): the station's days%s" % (len(whole), "" if len(whole) == 1 else "s", span, " and NASA POWER's estimate before and between them" if online else ""))
            if years else "no rain records yet"}


def overview(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """For the Weather page: rain each year from both sources, how the two compare where both exist, and the onset
    of the rains each year."""
    from . import weather as _w
    today = today or _farm_today(con)
    # the station's rain on every day it has a record (the one rain rule), however many hours it logged
    station = {d["day"]: d for d in _w.station_rows(con) if d.get("rain_mm") is not None}
    nasa = _nasa_days(con)
    years: Dict[int, Dict[str, Any]] = {}
    for d, (r, _, _) in nasa.items():
        if r is None or d >= today.isoformat():
            continue
        y = years.setdefault(int(d[:4]), {"year": int(d[:4]), "nasa_mm": 0.0, "nasa_days": 0, "station_mm": 0.0, "station_days": 0})
        y["nasa_mm"] += r
        y["nasa_days"] += 1
    for d, row in station.items():
        y = years.setdefault(int(d[:4]), {"year": int(d[:4]), "nasa_mm": 0.0, "nasa_days": 0, "station_mm": 0.0, "station_days": 0})
        y["station_mm"] += row["rain_mm"]
        y["station_days"] += 1
    # The same months from both, to compare: months the station measured on 25 days or more.
    months: Dict[str, Dict[str, float]] = {}
    for d, row in station.items():
        n = nasa.get(d)
        if not n or n[0] is None:
            continue
        m = months.setdefault(d[:7], {"days": 0, "station": 0.0, "nasa": 0.0})
        m["days"] += 1
        m["station"] += row["rain_mm"]
        m["nasa"] += n[0]
    both = [{"month": k, "station_mm": round(v["station"]), "nasa_mm": round(v["nasa"])} for k, v in sorted(months.items()) if v["days"] >= 25]
    s_tot, n_tot = sum(b["station_mm"] for b in both), sum(b["nasa_mm"] for b in both)
    # Onset: the first 5 days with 25 mm or more after 1 April (1 October south of the equator), each year, from its
    # first day of 5 mm or more.
    from .seasons import _south
    south = _south(con)
    onset = []
    for y in sorted(years):
        d, stop = (dt.date(y, 10, 1), dt.date(y + 1, 3, 1)) if south else (dt.date(y, 4, 1), dt.date(y, 9, 1))
        while d < stop and d < today:
            def rain_on(dd: dt.date) -> float:
                s_, n_ = station.get(dd.isoformat()), nasa.get(dd.isoformat())
                return s_["rain_mm"] if s_ else (n_[0] or 0) if n_ else 0
            if sum(rain_on(d + dt.timedelta(days=k)) for k in range(5)) >= 25:
                # The rains begin on the first properly wet day (5 mm or more) of that spell.
                d = next((d + dt.timedelta(days=k) for k in range(5) if rain_on(d + dt.timedelta(days=k)) >= 5), d)
                onset.append({"year": y, "on": d.isoformat(), "doy": d.timetuple().tm_yday,
                              "from": "station" if d.isoformat() in station else "nasa"})
                break
            d += dt.timedelta(days=1)
    whole = [y for y in years.values() if y["nasa_days"] >= 360]
    nasa_mean = sum(y["nasa_mm"] for y in whole) / len(whole) if whole else None
    return {"online": use_online(con),
            "years": [dict(y, nasa_mm=round(y["nasa_mm"]), station_mm=round(y["station_mm"]) if y["station_days"] else None)
                      for y in sorted(years.values(), key=lambda y: y["year"])],
            "nasa_mean_mm": round(nasa_mean) if nasa_mean else None,
            "wettest": max(whole, key=lambda y: y["nasa_mm"])["year"] if whole else None,
            "driest": min(whole, key=lambda y: y["nasa_mm"])["year"] if whole else None,
            "both": both, "station_vs_nasa_pct": round(100 * (s_tot - n_tot) / n_tot) if n_tot else None,
            "onset": onset, "south": south,
            "note": "NASA POWER is an estimate for a ~50 km square from satellites and weather models, not a gauge on the "
                    "farm. It is useful for the long view (years before the station) but can be well off in a given month; "
                    "the station's own days always win where it measured.",
            "source": "NASA POWER (power.larc.nasa.gov), public domain"}


def daily(con: sqlite3.Connection, online: Optional[bool] = None) -> Dict[str, Tuple[float, Optional[float], str]]:
    """Every day on record: (rain mm, evaporation mm, "station" | "nasa"). The station's whole days win; NASA only when
    the farmer uses it."""
    from . import weather as _w
    online = use_online(con) if online is None else online
    lat = (_w._place(con) or {}).get("lat")
    sun = _w.sun_for_et0(con)
    out: Dict[str, Tuple[float, Optional[float], str]] = {}
    if online:
        for d, (r, tx, tn) in _nasa_days(con).items():
            if r is not None:
                out[d] = (r, _w.et0(_w.with_sun({"day": d, "t_max": tx, "t_min": tn, "hours": 24}, sun), lat) if tx is not None else None, "nasa")
    for s in _w.station_rows(con):
        if s.get("rain_mm") is None:
            continue
        # the station's rain on any day it has a record; evaporation from its temperatures only on a whole day
        e = _w.et0(_w.with_sun(s, sun), lat) if (s.get("hours") or 0) >= 20 or s["day"] not in out else out[s["day"]][1]
        out[s["day"]] = (s["rain_mm"], e, "station")
    return out
