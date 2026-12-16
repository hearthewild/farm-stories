"""Season insight: when the rains really start on this farm, when the farmer plants, and how wet the soil is in between.

From every year on record (the station's days, and NASA POWER's estimate unless the farmer left it out), it finds:
- the rains' start each year: the first 5 days with 25 mm or more after 1 April, from its first day of 5 mm;
- the soil's wetness through the season, day by day, from a simple bucket: 120 mm the top metre of red loam holds,
  rain fills it, evaporation (weather.et0 × 0.8 for a mulched young planting) empties it;
- the farmer's usual planting date: the middle date of plantings in each year's main planting (April to October).
South of the equator the year is turned half round: 1 October to 30 April, and the season is named by the year it
starts in.
Then it compares them: "you plant on average 58 days after the rains begin; the soil was fullest in early June".
Pure sums; nothing leaves the computer."""
import datetime as dt
import statistics
import sqlite3
from typing import Any, Dict, List, Optional

BUCKET_MM = 120.0
KC = 0.8
SEASON = (4, 1), (10, 31)                 # 1 April to 31 October
SOUTH = (10, 1), (4, 30)                  # south of the equator: 1 October to 30 April


def _doy(d: dt.date) -> int:
    return (d - dt.date(d.year, 1, 1)).days + 1


def _date(doy: int, year: int = 2025) -> dt.date:
    return dt.date(year, 1, 1) + dt.timedelta(days=doy - 1)


def _label(doy: int) -> str:
    d = _date(doy)
    return "%d %s" % (d.day, d.strftime("%b"))


def _half(doy: int) -> str:
    d = _date(doy)
    return ("early " if d.day <= 15 else "late ") + d.strftime("%B")


def _south(con: sqlite3.Connection) -> bool:
    from . import weather as _weather
    p = _weather._place(con)
    return bool(p) and p["lat"] < 0


def _plantings(con: sqlite3.Connection) -> List[dt.date]:
    out = []
    for (p,) in con.execute("SELECT planted_on FROM plants_now WHERE planted_on IS NOT NULL"):
        try:
            out.append(dt.date.fromisoformat(str(p)[:10]))
        except ValueError:
            continue
    return out


def insight(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    from . import history as _history
    today = today or dt.date.today()
    days = _history.daily(con)
    south = _south(con)
    season = SOUTH if south else SEASON
    first_doy = _doy(dt.date(2025, *season[0]))
    pos = lambda doy: (doy - first_doy) % 365 if south else doy                # days in order through the season  # noqa: E731
    at = lambda x: (x + first_doy - 1) % 365 + 1 if south else x               # and back to the day of the year  # noqa: E731
    middle = lambda xs: at(int(statistics.median([pos(x) for x in xs])))       # noqa: E731
    on_day = lambda doy, y: _date(doy, y + 1 if south and doy < first_doy else y)   # in the season of year y  # noqa: E731
    years = sorted({int(d[:4]) for d in days})
    onset: Dict[int, Dict[str, Any]] = {}
    wet: Dict[int, List[float]] = {}           # day of year -> bucket fullness (0..1) each year
    for y in years:
        start, end = dt.date(y, *season[0]), min(dt.date(y + south, *season[1]), today - dt.timedelta(days=1))
        if (end - start).days < 60 or sum(1 for k in range(0, (end - start).days, 7)
                                           if (start + dt.timedelta(days=k)).isoformat() in days) < 8:
            continue
        # Onset.
        d = start
        while d <= end - dt.timedelta(days=4):
            r = [days.get((d + dt.timedelta(days=k)).isoformat(), (0.0, None, ""))[0] for k in range(5)]
            if sum(r) >= 25:
                first = next((d + dt.timedelta(days=k) for k in range(5) if r[k] >= 5), d)
                onset[y] = {"year": y, "on": first.isoformat(), "doy": _doy(first),
                            "from": days.get(first.isoformat(), (0, 0, "nasa"))[2]}
                break
            d += dt.timedelta(days=1)
        # The soil bucket, starting dry after the dry season.
        b = 0.15 * BUCKET_MM
        d = start
        while d <= end:
            r, e, _ = days.get(d.isoformat(), (0.0, None, ""))
            b = max(0.0, min(BUCKET_MM, b + r - KC * (e if e is not None else 4.5)))
            wet.setdefault(_doy(d), []).append(b / BUCKET_MM)
            d += dt.timedelta(days=1)
    # Plantings: the middle date of each year's main planting.
    planted: Dict[int, List[int]] = {}
    for d in _plantings(con):
        md = (d.month, d.day)
        if (md >= season[0] or md <= season[1]) if south else season[0] <= md <= season[1]:
            planted.setdefault(d.year - 1 if south and md <= season[1] else d.year, []).append(_doy(d))
    plant_years = [{"year": y, "count": len(v), "doy": middle(v), "on": on_day(middle(v), y).isoformat(),
                    "onset_doy": onset.get(y, {}).get("doy"),
                    "after_rains_days": pos(middle(v)) - pos(onset[y]["doy"]) if y in onset else None,
                    "soil_full_pct": round(100 * statistics.mean(wet[middle(v)])) if wet.get(middle(v)) else None}
                   for y, v in sorted(planted.items()) if len(v) >= 3]
    # The season, averaged: fullness by half month.
    curve = [{"doy": k, "full_pct": round(100 * statistics.mean(v))} for k, v in sorted(wet.items(), key=lambda x: pos(x[0])) if len(v) >= 2]
    halves: Dict[str, List[float]] = {}
    for c in curve:
        halves.setdefault(_half(c["doy"]), []).append(c["full_pct"])
    onset_doys = [o["doy"] for o in onset.values()]
    usual_onset = middle(onset_doys) if onset_doys else None
    lags = [p["after_rains_days"] for p in plant_years if p["after_rains_days"] is not None]
    usual_plant = middle([p["doy"] for p in plant_years]) if plant_years else None
    # The growing season (FAO's length-of-growing-period rule): half months whose usual rain reaches half the
    # evaporation. It opens at the first such half month after March whose next two months stay there on average.
    hm_r: Dict[int, List[float]] = {}
    hm_e: Dict[int, List[float]] = {}
    for k, (r, e, _) in days.items():
        h = (int(k[5:7]) - 1) * 2 + (0 if int(k[8:10]) <= 15 else 1)
        hm_r.setdefault(h, []).append(r)
        if e:
            hm_e.setdefault(h, []).append(e)
    ratio = {h: statistics.mean(hm_r[h]) / (0.5 * statistics.mean(hm_e[h])) for h in hm_r if hm_e.get(h)}
    turned = lambda h: (h + 12) % 24 if south else h      # July is January over there  # noqa: E731
    wetness = lambda h: ratio.get(turned(h), 0)           # noqa: E731
    open_h = next((h for h in range(6, 20) if wetness(h) >= 1 and
                   statistics.mean([wetness(x) for x in range(h, h + 4)]) >= 1), None)
    close_h = next((h for h in range(23, (open_h or 23), -1) if wetness(h) >= 1), None) if open_h else None
    open_h, close_h = (None if h is None else turned(h) for h in (open_h, close_h))
    hdoy = lambda h: _doy(dt.date(2025, h // 2 + 1, 1 if h % 2 == 0 else 16))  # noqa: E731
    best = hdoy(open_h) if open_h is not None else None
    season_end = hdoy(close_h) + 15 if close_h is not None else None
    last_doy = season_end or (181 if south else 365)      # still moist at the year's turn (30 June in the south)
    month_only = sum(1 for p in plant_years if on_day(p["doy"], p["year"]).day == 1)
    findings: List[str] = []
    if usual_onset:
        spread = sorted(onset_doys, key=pos)
        findings.append("The rains usually start around %s (the middle of %d years; in 1 year of 4 before %s, in 1 of 4 after %s)."
                        % (_label(usual_onset), len(onset_doys), _label(spread[len(spread) // 4]), _label(spread[3 * len(spread) // 4])))
    if best:
        findings.append("The growing season, when the usual rain is at least half of what the sun dries, runs from %s to %s: "
                        "about %d days for young plants to root before the dry months." % (_label(best), _label(min(365, last_doy)),
                                                                                         (last_doy - best) % 365 if south else last_doy - best))
    if lags and usual_plant:
        lag = pos(usual_plant) - pos(usual_onset) if usual_onset else int(statistics.median(lags))
        txt = "You usually plant around %s%s: %s (from %d to %d days after, across %d years)." % (
            _label(usual_plant), " (most dates are written to the month)" if month_only >= len(plant_years) / 2 else "",
            "%d days after the rains usually begin" % lag if lag > 0 else "%d days before the rains usually begin" % -lag if lag < 0
            else "as the rains begin", min(lags), max(lags), len(lags))
        if best and pos(usual_plant) - pos(best) > 20:
            txt += " Planting nearer %s would give the roots about %d more days of moist soil." % (_label(best), pos(usual_plant) - pos(best))
        elif best and pos(best) - pos(usual_plant) > 14:
            txt += " That is before the season usually opens (%s), so new plants may need watering." % _label(best)
        findings.append(txt)
    station_years = sorted({o["year"] for o in onset.values() if o["from"] == "station"})
    return {"onset": [onset[y] for y in sorted(onset)], "usual_onset": usual_onset and _date(usual_onset, today.year).isoformat(),
            "usual_onset_label": usual_onset and _label(usual_onset), "planting": plant_years,
            "usual_planting_label": usual_plant and _label(usual_plant), "best_from_label": best and _label(best),
            "best_from_doy": best, "season_end_label": season_end and _label(min(365, season_end)), "season_end_doy": season_end and min(365, season_end), "usual_onset_doy": usual_onset,
            "season_ratio": [{"half": h, "ratio": round(ratio.get(h, 0), 2)} for h in range(24)], "usual_planting_doy": usual_plant,
            "curve": curve[::3], "halves": [{"half": k, "full_pct": round(statistics.mean(v))} for k, v in halves.items()],
            "findings": findings, "years": len(onset_doys), "station_years": station_years, "online": _history.use_online(con),
            "how": "Rains' start: the first 5 days with 25 mm or more after 1 %s, from its first day of 5 mm. Soil: a %d mm "
                   "bucket for the top metre of red loam, filled by rain and emptied by evaporation (FAO-56 Penman-Monteith with "
                   "satellite sunlight, or Hargreaves without it, × %.1f). "
                   "Planting: the middle date of each year's plantings between %s and %s (years with 3 or more). Growing "
                   "season: half months whose usual rain is at least half the evaporation (FAO's length-of-growing-period "
                   "rule)." % (("October", BUCKET_MM, KC, "October", "April") if south else ("April", BUCKET_MM, KC, "April", "October")),
            "south": south}


def suggestions(con: sqlite3.Connection, today: Optional[dt.date] = None) -> List[Dict[str, Any]]:
    """To-dos before the coming rains, from the usual start and the moist-soil window."""
    today = today or dt.date.today()
    s = insight(con, today)
    if not s["usual_onset_doy"]:
        return []
    year = today.year if _date(s["usual_onset_doy"], today.year) > today + dt.timedelta(days=10) else today.year + 1
    onset = _date(s["usual_onset_doy"], year)
    plant_from = _date(s["best_from_doy"] or s["usual_onset_doy"] + 7, year)
    if s["south"] and abs((plant_from - onset).days) > 182:              # a southern season runs over the new year: the near one
        plant_from = _date(_doy(plant_from), year + (1 if plant_from < onset else -1))
    out = []
    for key, title, due, why in (
            ("pits", "Dig and fill planting pits with compost", onset - dt.timedelta(days=21),
             "The rains usually start around %s; pits dug ahead soak up the first rain." % s["usual_onset_label"]),
            ("saplings", "Order saplings and cuttings for this year's planting", onset - dt.timedelta(days=45),
             "Plant from about %s, when the soil is usually moist." % (s["best_from_label"] or s["usual_onset_label"])),
            ("plant", "Plant while the soil is moist", plant_from,
             "The growing season usually opens around %s." % (s["best_from_label"] or s["usual_onset_label"]))):
        if due >= today:
            out.append({"key": "season:%d:%s" % (year, key), "title": title, "due": due.isoformat(), "reason": why})
    return out
