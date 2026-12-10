"""Rainwater harvesting calculator: how much a roof (or a paved yard) catches, and how big a tank is worth having.

The farm's own daily rain is replayed day by day: what the roof sheds goes into the tank (after the first flush
is thrown away), the daily use comes out, and what does not fit overflows. From that:
- litres caught, used and overflowed each year, and by month;
- on how many days the tank covered the day's use;
- the smallest tank that would have covered it on 80%, 90% and every day.

Rain: the farm's station where it measured whole days, NASA POWER for the rest if the farmer uses it
(history.daily). Only whole years on record are counted for the yearly figures; the sizing uses every day on record.

Run-off coefficients (the share of rain a surface sheds after splash, evaporation and wetting) are the usual design
values for rooftop harvesting in India (CGWB / BIS 15797 ranges, taking the middle)."""
import sqlite3
from typing import Any, Dict, List, Optional, Sequence, Tuple

SURFACES = {
    "metal": ("Metal or GI sheet roof", 0.90),
    "cement_sheet": ("Cement (AC) sheet roof", 0.85),
    "concrete": ("Flat concrete (RCC) roof", 0.80),
    "tile": ("Clay or Mangalore tile roof", 0.75),
    "thatch": ("Thatch or leaf roof", 0.50),
    "glass": ("Glass, polycarbonate or solar panels", 0.90),
    "paved": ("Paved yard or road", 0.70),
    "earth": ("Bare packed earth", 0.30),
}
FIRST_FLUSH_MM = 1.0     # the first millimetre of each new rain washes the roof and is let go
DRY_GAP = 3              # days without rain after which the roof needs flushing again
DEFAULT_SURFACE = "concrete"   # 0.80: what every roof was taken to shed before its material was set


def surface(k: Optional[str]) -> str:
    return k if k in SURFACES else DEFAULT_SURFACE


def flushed(days: Sequence[Tuple[str, float]], flush_mm: float = FIRST_FLUSH_MM) -> List[Tuple[str, float]]:
    """Each day's rain less the first flush (the first mm of a rain after DRY_GAP dry days). days sorted."""
    out = []
    dry = DRY_GAP
    for d, mm in days:
        if mm > 0:
            out.append((d, max(0.0, mm - (flush_mm if dry >= DRY_GAP else 0.0))))
            dry = 0
        else:
            out.append((d, 0.0))
            dry += 1
    return out


TANK_SIZES = (500, 1000, 2000, 3000, 5000, 7500, 10000, 15000, 20000, 25000, 30000, 40000, 50000, 75000, 100000,
              150000, 200000, 300000, 500000)
TARGETS = (80, 90, 100)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def simulate(days: Sequence[Tuple[str, float]], area_m2: float, coeff: float, tank_l: float, use_l_day: float,
             flush_mm: float = FIRST_FLUSH_MM, start_l: float = 0.0) -> Dict[str, Any]:
    """Replays the days in order, from start_l in the tank. days: (YYYY-MM-DD, rain mm), sorted."""
    store = min(start_l, tank_l)
    dry = DRY_GAP
    caught = overflow = used = short = 0.0
    covered = 0
    level: List[Tuple[str, float]] = []
    by_month: Dict[int, List[float]] = {}
    for day, mm in days:
        inflow = 0.0
        if mm > 0:
            wet = mm - (flush_mm if dry >= DRY_GAP else 0.0)
            inflow = max(0.0, wet) * area_m2 * coeff
            dry = 0
        else:
            dry += 1
        room = tank_l - store
        took = min(inflow, room)
        store += took
        caught += took
        overflow += inflow - took
        out = min(store, use_l_day)
        store -= out
        used += out
        short += use_l_day - out
        if use_l_day <= 0 or out >= use_l_day - 1e-9:
            covered += 1
        m = by_month.setdefault(int(day[5:7]), [0.0, 0.0, 0.0, 0.0])   # rain mm, shed, used, short
        m[0] += mm
        m[1] += inflow
        m[2] += out
        m[3] += use_l_day - out
        level.append((day, store))
    n = len(days) or 1
    return {"days": len(days), "caught_l": round(caught), "overflow_l": round(overflow), "used_l": round(used),
            "short_l": round(short), "covered_pct": round(100 * covered / n, 1), "level": level, "by_month": by_month,
            "end_l": store}


def settled(days: Sequence[Tuple[str, float]], area_m2: float, coeff: float, tank_l: float, use_l_day: float) -> Dict[str, Any]:
    """The record replayed twice, measured on the second pass: the tank starts as it would be after years of use, not
    empty, so a big tank gets credit for water carried over from the rains."""
    first = simulate(days, area_m2, coeff, tank_l, use_l_day)
    return simulate(days, area_m2, coeff, tank_l, use_l_day, start_l=first["end_l"])


def _whole_years(days: Sequence[Tuple[str, float]]) -> Dict[int, List[Tuple[str, float]]]:
    out: Dict[int, List[Tuple[str, float]]] = {}
    for d, mm in days:
        out.setdefault(int(d[:4]), []).append((d, mm))
    return {y: v for y, v in out.items() if len(v) >= 340}


def smallest_tank(days: Sequence[Tuple[str, float]], area_m2: float, coeff: float, use_l_day: float,
                  target_pct: float) -> Optional[int]:
    for t in TANK_SIZES:
        if settled(days, area_m2, coeff, t, use_l_day)["covered_pct"] >= target_pct:
            return t
    return None


def calculate(days: Sequence[Tuple[str, float]], area_m2: float, surface: str, tank_l: float, use_l_day: float,
              normal_year_mm: Optional[float] = None, parts: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """parts: [{name, m2, surface}], for a roof of several materials; otherwise area_m2 of one surface."""
    if parts:
        for p in parts:
            if p.get("surface") not in SURFACES:
                raise ValueError("the surface is one of: %s" % ", ".join(SURFACES))
        area_m2 = sum(float(p["m2"]) for p in parts)
    elif surface not in SURFACES:
        raise ValueError("the surface is one of: %s" % ", ".join(SURFACES))
    else:
        parts = [{"name": SURFACES[surface][0], "m2": area_m2, "surface": surface}]
    if not (0 < area_m2 <= 1_000_000):
        raise ValueError("give the roof's area in square metres")
    if tank_l < 0 or use_l_day < 0:
        raise ValueError("the tank and the daily use can't be negative")
    days = sorted(days)
    if len(days) < 60:
        raise ValueError("there isn't enough daily rain on record yet: connect the weather station or turn on NASA rain in Weather")
    shed_m2 = sum(float(p["m2"]) * SURFACES[p["surface"]][1] for p in parts)
    coeff = shed_m2 / area_m2
    label = " and ".join(SURFACES[p["surface"]][0].lower() for p in parts) if len(parts) > 1 else SURFACES[parts[0]["surface"]][0]
    run = settled(days, area_m2, coeff, tank_l, use_l_day)
    years = []
    for y, ds in sorted(_whole_years(days).items()):
        r = settled(ds, area_m2, coeff, tank_l, use_l_day)
        rain = sum(mm for _, mm in ds)
        years.append({"year": y, "rain_mm": round(rain), "could_catch_l": round(max(0.0, rain) * area_m2 * coeff),
                      "caught_l": r["caught_l"], "used_l": r["used_l"], "overflow_l": r["overflow_l"],
                      "short_l": r["short_l"], "covered_pct": r["covered_pct"], "partial": len(ds) < 365})
    # Average month over the record.
    counts: Dict[int, int] = {}
    for d, _ in days:
        counts[int(d[5:7])] = counts.get(int(d[5:7]), 0) + 1
    monthly = []
    for m in range(1, 13):
        v = run["by_month"].get(m)
        k = counts.get(m, 0) / (31 if m in (1, 3, 5, 7, 8, 10, 12) else 30 if m != 2 else 28.25) or 1
        monthly.append({"month": MONTHS[m - 1], "rain_mm": round(v[0] / k) if v else 0, "shed_l": round(v[1] / k) if v else 0,
                        "used_l": round(v[2] / k) if v else 0, "short_l": round(v[3] / k) if v else 0})
    sizes = [{"target": t, "tank_l": smallest_tank(days, area_m2, coeff, use_l_day, t)} for t in TARGETS] if use_l_day > 0 else []
    year_mm = normal_year_mm or (sum(mm for _, mm in days) * 365.25 / len(days))
    # The last year's tank level, one point a day, for a chart.
    tail = run["level"][-365:]
    return {"surface": label, "coeff": round(coeff, 3), "area_m2": round(area_m2, 1),
            "parts": [{"name": p.get("name"), "m2": round(float(p["m2"]), 1), "surface": p["surface"],
                       "label": SURFACES[p["surface"]][0], "coeff": SURFACES[p["surface"]][1]} for p in parts], "tank_l": tank_l, "use_l_day": use_l_day,
            "flush_mm": FIRST_FLUSH_MM, "normal_year_mm": round(year_mm),
            "could_catch_year_l": round(year_mm * area_m2 * coeff),
            "use_year_l": round(use_l_day * 365),
            # what the roof can give every day of a usual year, if a tank big enough carried the rains into the dry months
            "steady_l_day": round(year_mm * area_m2 * coeff / 365),
            "record": {"from": days[0][0], "to": days[-1][0], "days": len(days)},
            "covered_pct": run["covered_pct"], "years": years, "monthly": monthly, "sizes": sizes,
            "level": [{"day": d, "l": round(v)} for d, v in tail],
            "how": "Rain each day × area × %.2f (%s) goes into the tank, less the first %g mm of each new rain (the first "
                   "flush, let go after %d dry days). For a roof of several materials, each part's area × its share. The daily use comes out; what doesn't fit overflows. Replayed over every "
                   "day of rain on record, twice: the second time, measured, starts with what the tank held at the end of the first." % (coeff, label.lower(), FIRST_FLUSH_MM, DRY_GAP)}


def for_farm(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    from . import history as _history
    from . import water as _water
    daily = _history.daily(con)
    days = [(d, v[0]) for d, v in daily.items() if v[0] is not None]
    sources = {v[2] for v in daily.values()}
    try:
        _, _, normal = _water.rain_days(con)
    except Exception:  # noqa: BLE001 - normal rain is a nicety
        normal = None
    def num(k: str, default: float) -> float:
        try:
            return float(body.get(k) if body.get(k) not in (None, "") else default)
        except (TypeError, ValueError):
            raise ValueError("%s must be a number" % k)
    parts = None
    uids = body.get("roofs")
    if uids:
        roofs = {w["uid"]: w for w in _water.works(con) if w["kind"] == "roof"}
        missing = [u for u in uids if u not in roofs]
        if missing:
            raise ValueError("no roof %s on the farm map" % missing[0])
        parts = [dict(p, name="%s: %s" % (roofs[u]["name"], p["name"])) for u in uids for p in roofs[u]["parts"]]
    out = calculate(days, num("area_m2", 0) if not parts else 0, str(body.get("surface") or "metal"), num("tank_l", 10000),
                    num("use_l_day", 500), normal or None, parts)
    out["rain_from"] = " and ".join(sorted({"station": "the farm's weather station", "nasa": "NASA POWER"}[s] for s in sources))
    out["surfaces"] = {k: {"label": v[0], "coeff": v[1]} for k, v in SURFACES.items()}
    return out


def choices() -> Dict[str, Any]:
    return {"surfaces": {k: {"label": v[0], "coeff": v[1]} for k, v in SURFACES.items()}}


