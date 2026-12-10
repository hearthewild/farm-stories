"""What to grow: which crops suit each area of the farm, from its own soil and water tests, what has fed its soil and its
own weather, with free public maps filling the gaps, and every judgement saying where its numbers came from.

Where each number comes from, best first:
- soil: the newest soil test of the area; else the newest test for the whole farm (no area); else SoilGrids'
  estimate for the farm's square kilometre (soilgrids.py), marked as an estimate everywhere;
- water: the newest water test of the area (or of the well, pond or tank that waters it); else the farm's newest;
- weather: the farm's own station once it has every month of the year; else NASA POWER's 40-year normal for the
  area (weather.area), which is already kept for the weather pages.

Each crop (crops.json) is judged factor by factor: pH, texture and drainage, rain, warmth, salt in the soil and in
the water, and feeding (organic carbon, N, P, K against what the crop takes). A factor "suits", needs "care" (with
what would help) or is "poor"; any poor factor makes a poor fit. Seasonal crops are judged on their best four
months, which also gives the month to sow. Nothing here is a diagnosis: it is a first sorting, to try on a small
patch, and the farm's own experience wins.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from . import soil as _soil
from . import soilgrids as _sg

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
# Areas crops are not grown in.
NOT_GROWING = ("building", "house", "water", "pond", "tank", "compost", "irrigation_zone", "road", "path", "land",
               "boundary", "shed", "parking", "drying")
FED_DAYS = 365

# The words used wherever a number came from somewhere other than the farm's own records.
WORDS = {
    "test": "From your soil test",
    "farm_test": "From your soil test of the whole farm",
    "estimate": "Estimate from public maps",
    "station": "From your weather station",
    "nasa": "NASA's 40-year average for the area",
    "water_test": "From your water test",
}
ESTIMATE_LINE = ("We have no soil test for this area, so these numbers come from SoilGrids, a world soil map made by "
                 "ISRIC from soil samples and satellite data. It is not a test of your land. On average it is off by "
                 "half a pH unit or more, and more on a single farm{rng}. A soil test from a lab is worth more than "
                 "this map.")
ESTIMATE_NUTRIENTS = ("SoilGrids gives total nitrogen, not the “available” nitrogen labs print, and nothing "
                      "for phosphorus or potash: those need a soil test.")
NASA_LINE = ("Rain and warmth are NASA's 40-year averages for a square of about 50 km around the farm, not your own "
             "gauge. A weather station on the farm, or a rain gauge read every day, makes this the farm's own.")
STATION_LINE = "Rain and warmth are your weather station's own monthly averages ({years})."
GROUND_RULE = ("A first sorting, not a promise: try a new crop on a small patch first. What has grown well on this farm "
               "beats any table.")


@lru_cache(maxsize=None)
def crops() -> List[Dict[str, Any]]:
    with open(os.path.join(os.path.dirname(__file__), "crops.json"), encoding="utf-8") as f:
        return json.load(f)["crops"]


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _attrs(s: Optional[str]) -> Dict[str, Any]:
    try:
        return json.loads(s or "{}")
    except ValueError:
        return {}


# ------------------------------------------------------------------ the farm's numbers
def climate(con: sqlite3.Connection) -> Dict[str, Any]:
    """Monthly rain (mm) and mean temperature (°C): the station's when it has every month, else NASA's normal."""
    by: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for at, a in con.execute("SELECT at, attrs FROM events WHERE kind='weather' AND deleted_at IS NULL AND uid LIKE 'wx-%'"):
        a = _attrs(a)
        if a.get("how") != "measured":
            continue
        k = (int(at[:4]), int(at[5:7]))
        m = by.setdefault(k, {"days": 0, "rain": 0.0, "rain_days": 0, "t": []})
        m["days"] += 1
        if a.get("rain_mm") is not None:
            m["rain"] += float(a["rain_mm"])
            m["rain_days"] += 1
        if a.get("t_min") is not None and a.get("t_max") is not None:
            m["t"].append((float(a["t_min"]) + float(a["t_max"])) / 2)
    rain: List[List[float]] = [[] for _ in range(12)]
    temp: List[List[float]] = [[] for _ in range(12)]
    years = set()
    for (y, mo), m in by.items():
        if m["rain_days"] >= DAYS[mo - 1] - 3:            # a nearly whole month
            rain[mo - 1].append(m["rain"])
            years.add(y)
        if len(m["t"]) >= 10:
            temp[mo - 1].append(sum(m["t"]) / len(m["t"]))
    if all(rain) and all(temp):
        span = "%d to %d" % (min(years), max(years)) if len(years) > 1 else str(min(years))
        return {"source": "station", "words": WORDS["station"], "line": STATION_LINE.format(years=span),
                "rain_mm": [round(sum(r) / len(r)) for r in rain], "temp_c": [round(sum(t) / len(t), 1) for t in temp]}
    normal = (_attrs(_meta(con, "wx_area")) or {}).get("normal") or {}
    if normal.get("rain_mm_per_day") and normal.get("t_mean"):
        have = sum(1 for r in rain if r)
        line = NASA_LINE + ((" Your station has %d of the 12 months so far; it takes over once it has them all." % have)
                            if have else "")
        return {"source": "nasa", "words": WORDS["nasa"], "line": line,
                "rain_mm": [round(r * d) for r, d in zip(normal["rain_mm_per_day"], DAYS)],
                "temp_c": [round(t, 1) for t in normal["t_mean"]]}
    return {"source": None, "words": "No weather yet", "rain_mm": None, "temp_c": None,
            "line": "No weather yet: open the Weather page once with internet, or link a weather station."}


def _soil_from_test(t: Dict[str, Any], whole_farm: bool) -> Dict[str, Any]:
    vals = {v["key"]: v for v in t["values"]}
    out: Dict[str, Any] = {"source": "farm_test" if whole_farm else "test",
                           "words": WORDS["farm_test" if whole_farm else "test"], "day": t.get("day"),
                           "test_uid": t["uid"], "values": {}}
    for k in ("ph", "ec", "oc_pct", "n", "p", "k"):
        if k in vals:
            v = vals[k]
            out["values"][k] = {"label": v["label"], "unit": v["unit"], "value": v["value"], "status": v["status"]}
    tex = (t.get("texture") or "").lower() or None
    out["texture"] = tex if tex in ("sandy", "loamy", "clayey") else None
    return out


def _soil_from_estimate(e: Dict[str, Any]) -> Dict[str, Any]:
    v = e.get("values") or {}
    rng = v.get("ph", {}).get("range90")
    line = ESTIMATE_LINE.format(rng="; here its own range is pH %s to %s" % (rng[0], rng[1]) if rng else "")
    return {"source": "estimate", "words": WORDS["estimate"], "line": line, "nutrients_line": ESTIMATE_NUTRIENTS,
            "credit": _sg.SOURCE["credit"], "fetched_at": e.get("fetched_at"),
            "values": {k: dict(x) for k, x in v.items()}, "texture": e.get("texture")}


def _latest_by_area(tests: List[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Newest test of each area, and the newest test with no area (the whole farm). `tests` is newest first."""
    per: Dict[str, Dict[str, Any]] = {}
    farm = None
    for t in tests:
        if t.get("area_uid"):
            per.setdefault(t["area_uid"], t)
        elif farm is None:
            farm = t
    return per, farm


def water(con: sqlite3.Connection) -> Tuple[Dict[str, Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Newest water test per area (an area named, or the area the well/pond spot lies in), and the farm's newest."""
    per: Dict[str, Dict[str, Any]] = {}
    farm = None
    rows = con.execute("SELECT w.uid, w.day, w.source, w.ph, w.ec, w.tds, w.attrs, COALESCE(w.area_uid, s.area_uid) "
                       "FROM water_tests w LEFT JOIN spots s ON s.uid=w.spot_uid "
                       "WHERE w.deleted_at IS NULL ORDER BY w.day DESC, w.fid DESC").fetchall()
    for uid, day, source, ph, ec, tds, attrs, area in rows:
        if ec is None and tds is not None:
            ec = round(tds / 640.0, 2)                    # the usual factor from TDS (mg/L) to EC (dS/m)
        t = {"uid": uid, "day": day, "source": source, "ph": ph, "ec": ec, "tds": tds, "words": WORDS["water_test"]}
        if area:
            per.setdefault(area, t)
        if farm is None:
            farm = t
    return per, farm


def fed(con: sqlite3.Connection, today: dt.date) -> Dict[Optional[str], List[Dict[str, Any]]]:
    """What fed each area's soil in the last year: the farm's own feeding records and compost marked applied."""
    since = (today - dt.timedelta(days=FED_DAYS)).isoformat()
    out: Dict[Optional[str], List[Dict[str, Any]]] = {}
    for day, what, area, qty, unit in con.execute(
            "SELECT day, what, area_uid, qty, unit FROM fertility_inputs WHERE deleted_at IS NULL AND day>=? "
            "ORDER BY day DESC", (since,)):
        out.setdefault(area, []).append({"day": day, "what": what, "qty": qty, "unit": unit})
    for day, area, qty, unit in con.execute(
            "SELECT day, area_uid, qty, unit FROM compost_logs WHERE deleted_at IS NULL AND what='applied' AND day>=? "
            "ORDER BY day DESC", (since,)):
        out.setdefault(area, []).append({"day": day, "what": "compost", "qty": qty, "unit": unit, "from": "compost"})
    return out


# ------------------------------------------------------------------ judging a crop
def _band(v: float, r: List[float]) -> str:
    mn, lo, hi, mx = r
    if lo <= v <= hi:
        return "suits"
    if mn <= v <= mx:
        return "care"
    return "poor"


def _season(c: Dict[str, Any], cl: Dict[str, Any]) -> Tuple[Optional[int], float, float]:
    """The best four months for a seasonal crop: (first month 0-11, their rain, their mean warmth)."""
    rank = {"suits": 2, "care": 1, "poor": 0}
    best = None
    for s in range(12):
        ms = [(s + i) % 12 for i in range(4)]
        rain = sum(cl["rain_mm"][m] for m in ms)
        t = sum(cl["temp_c"][m] for m in ms) / 4
        score = (rank[_band(t, c["temp_c"])] * 3 + rank[_band(rain, c["rain_mm"])], -abs(rain - sum(c["rain_mm"][1:3]) / 2))
        if best is None or score > best[0]:
            best = (score, s, rain, t)
    return best[1], best[2], best[3]


def judge(c: Dict[str, Any], soil: Dict[str, Any], cl: Dict[str, Any], wat: Optional[Dict[str, Any]],
          feeding: List[Dict[str, Any]]) -> Dict[str, Any]:
    f: List[Dict[str, Any]] = []
    sv = soil.get("values") or {}
    src = soil.get("source")

    def add(key: str, label: str, status: str, said: str, source: Optional[str], fix: str = "") -> None:
        f.append({"key": key, "label": label, "status": status, "said": said, "source": source,
                  "fix": fix if status != "suits" else ""})

    ph = (sv.get("ph") or {}).get("value")
    if ph is not None:
        b = _band(ph, c["ph"])
        fix = ("lime or dolomite, and more organic matter" if ph < c["ph"][1] else "gypsum, compost and mulch") if b != "suits" else ""
        add("ph", "Soil pH", b, "pH %s; it likes %s to %s" % (ph, c["ph"][1], c["ph"][2]), src, fix)
    tex = soil.get("texture")
    if tex:
        if tex in c["textures"]:
            b, fix = "suits", ""
        elif tex == "clayey":
            b, fix = "care", "raised beds or ridges, and compost to open the soil"
        elif tex == "sandy":
            b, fix = "care", "plenty of compost and mulch to hold water and food"
        else:
            b, fix = "care", ""
        if b == "suits" and tex == "clayey" and c["drainage"] == "good":
            b, fix = "care", "it needs drainage: raised beds or ridges in clay"
        if tex == "sandy" and c["drainage"] == "wet":
            b, fix = "poor", "sandy soil will not hold the standing water it needs"
        add("texture", "Soil texture", b, "%s soil; it likes %s" % (tex, ", ".join(c["textures"])),
            soil.get("texture_source") or src, fix)
    if cl.get("rain_mm"):
        if c["season"] == "perennial":
            rain, t = float(sum(cl["rain_mm"])), sum(cl["temp_c"]) / 12
            sow = None
            when = "a year"
        else:
            sow, rain, t = _season(c, cl)
            when = "%s to %s" % (MONTHS[sow], MONTHS[(sow + 3) % 12])
        b = _band(rain, c["rain_mm"])
        if b != "suits" and rain < c["rain_mm"][1]:
            fix = "water it through the dry spells" if b == "care" else "only with steady watering all season"
            b = "care" if b == "poor" and rain >= c["rain_mm"][0] * 0.5 else b
        elif b != "suits":
            fix = "raised beds and good drainage: too much rain rots it" if b == "care" else "far too wet here"
        else:
            fix = ""
        add("rain", "Rain", b, "%d mm in %s; it likes %d to %d" % (rain, when, c["rain_mm"][1], c["rain_mm"][2]),
            cl["source"], fix)
        bt = _band(t, c["temp_c"])
        add("warmth", "Warmth", bt, "%.1f °C on average in %s; it likes %d to %d" % (t, when, c["temp_c"][1], c["temp_c"][2]),
            cl["source"], "too cool here" if t < c["temp_c"][1] else "too hot here: shade helps")
        if c["season"] == "perennial":
            coldest = min(cl["temp_c"])
            if coldest < c["temp_c"][0] and bt != "poor":
                add("cold", "Coldest month", "care", "%.1f °C in the coldest month" % coldest, cl["source"],
                    "shelter it from the cold months")
    else:
        sow = None
    ec = (sv.get("ec") or {}).get("value")
    if ec is not None:
        b = "suits" if ec <= c["salt_ec"] * 0.5 else "care" if ec <= c["salt_ec"] else "poor"
        add("salt", "Salt in the soil", b, "EC %s dS/m" % ec, src, "wash the salt down with good water; add gypsum")
    if wat and wat.get("ec") is not None:
        lim = c["salt_ec"] * 0.67                          # irrigation water's limit is about two thirds the soil's
        b = "suits" if wat["ec"] <= lim else "care" if wat["ec"] <= lim * 2 else "poor"
        add("water", "Salt in the water", b, "EC %s dS/m in the %s water" % (wat["ec"], wat.get("source") or "tested"),
            "water_test", "drip, mulch and rainwater; avoid wetting the leaves")
    # feeding: what the crop takes against what the soil has, and what has fed it this year
    low = [v["label"] for k, v in sv.items() if k in ("oc_pct", "n", "p", "k") and v.get("status") == "low"]
    if src == "estimate" and (sv.get("oc_pct") or {}).get("value") is not None and sv["oc_pct"]["value"] < 0.5:
        low.append("Organic carbon")
    if c["feeder"] == "heavy" and low:
        add("feed", "Feeding", "care", "it feeds heavily and the soil is low in %s" % ", ".join(low), src,
            "compost or manure before planting" + (" (this year: %s)" % _fed_words(feeding) if feeding else ""))
    elif c["legume"]:
        add("feed", "Feeding", "suits", "it adds nitrogen to the soil", None)
    status = "poor" if any(x["status"] == "poor" for x in f) else "care" if any(x["status"] == "care" for x in f) else "good"
    known = {x["key"] for x in f}
    return {"name": c["name"], "sci": c["sci"], "group": c["group"], "season": c["season"], "status": status,
            "sow": MONTHS[sow] if sow is not None else None, "factors": f, "note": c["note"],
            "legume": c["legume"], "shade": c["shade"],
            "unknown": [w for k, w in (("ph", "soil pH"), ("texture", "soil texture"), ("rain", "rain")) if k not in known],
            "score": {"good": 200, "care": 100, "poor": 0}[status] + sum(10 for x in f if x["status"] == "suits")
            - sum(5 for x in f if x["status"] == "care") + (3 if c["legume"] else 0)}


def _fed_words(feeding: List[Dict[str, Any]]) -> str:
    kinds: Dict[str, int] = {}
    for x in feeding:
        kinds[x["what"]] = kinds.get(x["what"], 0) + 1
    return ", ".join("%s%s" % (k, " ×%d" % n if n > 1 else "") for k, n in sorted(kinds.items(), key=lambda kv: -kv[1]))


# ------------------------------------------------------------------ the page
def advice(con: sqlite3.Connection, today: Optional[dt.date] = None, top: int = 0) -> Dict[str, Any]:
    """Crop fits for the whole farm and for each growing area, with where each number came from."""
    today = today or dt.date.today()
    tests = _soil.tests(con)["tests"]
    per_area, farm_test = _latest_by_area(tests)
    est = _sg.kept(con)
    cl = climate(con)
    w_area, w_farm = water(con)
    feeding = fed(con, today)
    names = {u: n for u, n in con.execute("SELECT uid, name FROM areas WHERE deleted_at IS NULL")}

    def soil_for(area: Optional[str]) -> Dict[str, Any]:
        if area and area in per_area:
            return _soil_from_test(per_area[area], False)
        if farm_test:
            s = _soil_from_test(farm_test, True)
            if not s["texture"] and est and est.get("texture"):
                s["texture"] = est["texture"]                  # the test gave no texture: the map's, marked
                s["texture_source"] = "estimate"
            return s
        if est:
            return _soil_from_estimate(est)
        return {"source": None, "words": "No soil numbers yet", "values": {}, "texture": None,
                "line": "No soil test yet, and the public soil map has not been fetched: press "
                        "“Fetch an estimate” (needs internet) or add a soil test."}

    def place(uid: Optional[str], name: str, kind: Optional[str]) -> Dict[str, Any]:
        s = soil_for(uid)
        wat = w_area.get(uid) if uid else None
        wat = wat or w_farm
        fd = (feeding.get(uid, []) if uid else []) + ([] if uid else [x for v in feeding.values() for x in v])
        fits = sorted((judge(c, s, cl, wat, fd) for c in crops()), key=lambda r: -r["score"])
        if top:
            fits = fits[:top]
        srcs = {s.get("source"), cl.get("source")}
        own = {"test", "farm_test", "station"}
        trust = ("own" if srcs <= own else "estimate" if not (srcs & own) else "partly")
        return {"uid": uid, "name": name, "kind": kind, "soil": s, "water": wat, "fed": fd[:20],
                "fed_words": _fed_words(fd) if fd else "", "trust": trust, "fits": fits,
                "counts": {k: sum(1 for f in fits if f["status"] == k) for k in ("good", "care", "poor")}}

    areas = [place(None, "The whole farm", None)]
    for uid, name, layer, attrs in con.execute(
            "SELECT uid, name, layer, attrs FROM areas WHERE deleted_at IS NULL AND geom IS NOT NULL ORDER BY name"):
        if (layer or "").lower() in NOT_GROWING or _attrs(attrs).get("land_record"):
            continue
        areas.append(place(uid, name or layer, layer))
    # Closing the loop: what to do next for better advice.
    nxt = []
    newest = tests[0]["day"] if tests else None
    if not newest:
        nxt.append("Get a soil test from a lab: it replaces the public map's guess with your own numbers.")
    elif newest < (today - dt.timedelta(days=365)).isoformat():
        nxt.append("The last soil test was on %s: a new one shows what the last year's feeding did." % newest)
    untested = [a["name"] for a in areas[1:] if a["soil"].get("source") != "test"]
    if untested and tests:
        nxt.append("Areas tested only as part of the whole farm: %s%s. A sample of each shows how they differ."
                   % (", ".join(untested[:6]), " and more" if len(untested) > 6 else ""))
    if cl.get("source") != "station":
        nxt.append("A rain gauge or weather station on the farm makes the rain and warmth your own.")
    if not w_farm:
        nxt.append("A water test of the well or pond shows whether its salt suits salt-shy crops.")
    nxt.append("Legumes and green manure (marked 🌱) feed the next crop: follow a hungry crop with one.")
    return {"areas": areas, "climate": cl, "estimate": bool(est), "estimate_credit": _sg.SOURCE["credit"],
            "words": WORDS, "ground_rule": GROUND_RULE, "next": nxt, "crops": len(crops()),
            "fed_days": FED_DAYS}


# ------------------------------------------------------------------ for the planner
def for_planner(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Each area's soil (numbers and where they came from) and its best crop fits, short, for Plan my farm. No place
    names beyond the farmer's own area names (which the planner scrubs) and no coordinates."""
    a = advice(con, today, top=8)
    out = []
    for p in a["areas"]:
        s = p["soil"]
        out.append({"area": p["name"], "soil_from": s.get("words"), "texture": s.get("texture"),
                    "soil": {k: v.get("value") for k, v in (s.get("values") or {}).items()
                             if k in ("ph", "oc_pct", "ec", "n", "p", "k", "n_total", "clay", "sand")},
                    "fed_this_year": p["fed_words"] or None,
                    "good_fits": [f["name"] for f in p["fits"] if f["status"] == "good"][:6],
                    "fits_with_care": [f["name"] for f in p["fits"] if f["status"] == "care"][:4]})
    return {"climate_from": a["climate"].get("words"), "areas": out}
