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
what would help) or is "poor"; any poor factor makes a poor fit. With no pH, no texture and no rain a crop is
"unknown": a new farm is not a good fit for everything. Seasonal crops are judged on their best four months, which
also gives the month to sow. Nothing here is a diagnosis: it is a first sorting, to try on a small patch, and the
farm's own experience wins.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from . import soil as _soil
from .gpkg import blob_to_geojson
from . import soilgrids as _sg

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
# Areas crops are not grown in.
NOT_GROWING = ("building", "house", "water", "pond", "tank", "compost", "irrigation_zone", "road", "path", "land",
               "boundary", "shed", "parking", "drying")
FED_DAYS = 365
ESTIMATE_OC_LOW = 0.5                    # organic carbon, %: under this the public map's estimate is "low"

# The words used wherever a number came from somewhere other than the farm's own records.
WORDS = {
    "test": "From your soil test",
    "farm_test": "From your soil test of the whole farm",
    "area_test": "From your soil test of {area}",
    "estimate": "Estimate from public maps",
    "station": "From your weather station",
    "nasa": "NASA's 40-year average for the area",
    "water_test": "From your water test",
}
ESTIMATE_LINE = ("There is no soil test for this area, so these numbers come from the public soil map, a world map of "
                 "soil made by ISRIC from soil samples and satellite data. It is not a test of your land. On average it "
                 "is off by half a pH unit or more, and more on a single farm{rng}. A soil test from a lab is worth more "
                 "than this map.")
ESTIMATE_NUTRIENTS = ("The public soil map gives total nitrogen, not the “available” nitrogen labs print, and nothing "
                      "for phosphorus or potash: those need a soil test.")
NASA_LINE = ("Rain and warmth are NASA's 40-year averages for a square of about 50 km around the farm, not your own "
             "gauge. A weather station on the farm, or a rain gauge read every day, makes this the farm's own.")
STATION_LINE = "Rain and warmth are your weather station's own monthly averages ({years})."
TEXTURE_LINE = "Your test gives no texture, so the public map's is used: %s (an estimate)."
COMPARE_LINE = ("The public soil map's estimate for the farm's square kilometre, beside your test. It never replaces a "
                "number your test gives. Only where the test gives no texture is the map's texture used, and marked as "
                "an estimate.")
GROUND_RULE = ("A first sorting, not a promise: try a new crop on a small patch first. What has grown well on this farm "
               "beats any table.")


@lru_cache(maxsize=None)
def table() -> Dict[str, Any]:
    """The crop table: its "about", "version", "sources" (what each part was checked against) and "crops"."""
    with open(os.path.join(os.path.dirname(__file__), "crops.json"), encoding="utf-8") as f:
        return json.load(f)


def crops() -> List[Dict[str, Any]]:
    return table()["crops"]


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


def _soil_from_test(t: Dict[str, Any], whole_farm: bool, of_area: Optional[str] = None) -> Dict[str, Any]:
    """The test's numbers. of_area: the whole farm shown from one area's test (no test of the whole farm)."""
    vals = {v["key"]: v for v in t["values"]}
    src = "area_test" if of_area else "farm_test" if whole_farm else "test"
    out: Dict[str, Any] = {"source": src, "words": WORDS[src].format(area=of_area or ""), "day": t.get("day"),
                           "test_uid": t["uid"], "values": {}, "of_area": of_area}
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
    values = {k: dict(x) for k, x in v.items()}
    oc = values.get("oc_pct")
    if oc and oc.get("value") is not None:
        # The map has no lab's range: organic carbon under ESTIMATE_OC_LOW % is low, as judge() counts it.
        oc["status"] = "low" if oc["value"] < ESTIMATE_OC_LOW else "ok"
    return {"source": "estimate", "words": WORDS["estimate"], "line": line, "nutrients_line": ESTIMATE_NUTRIENTS,
            "credit": _sg.SOURCE["credit"], "fetched_at": e.get("fetched_at"),
            "values": values, "texture": e.get("texture")}


def _rings(g: Optional[Dict[str, Any]]) -> List[List[List[float]]]:
    """The outer rings of a polygon or multipolygon (lon, lat)."""
    if not g:
        return []
    if g["type"] == "Polygon":
        return [g["coordinates"][0]]
    if g["type"] == "MultiPolygon":
        return [p[0] for p in g["coordinates"]]
    return []


def _inside(pt: Tuple[float, float], ring: List[List[float]]) -> bool:
    x, y = pt
    hit = False
    for i in range(len(ring)):
        x1, y1 = ring[i][:2]
        x2, y2 = ring[i - 1][:2]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            hit = not hit
    return hit


def _ring_area(ring: List[List[float]]) -> float:
    return abs(sum(ring[i][0] * ring[i - 1][1] - ring[i - 1][0] * ring[i][1] for i in range(len(ring)))) / 2


def _within(con: sqlite3.Connection, tested: List[str]) -> Dict[str, str]:
    """{area: the smallest tested area it lies in}: a block inside "the upper part" uses the upper part's report.
    An area lies in another when its middle does."""
    shapes = {u: _rings(blob_to_geojson(g)) for u, g in con.execute(
        "SELECT uid, geom FROM areas WHERE deleted_at IS NULL AND geom IS NOT NULL")}
    holders = sorted(((u, r) for u in tested for r in shapes.get(u) or [] if len(r) >= 3), key=lambda ur: _ring_area(ur[1]))
    out: Dict[str, str] = {}
    for u, rings in shapes.items():
        if u in tested or not rings:
            continue
        ring = max(rings, key=_ring_area)
        mid = (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
        for h, hr in holders:
            if h != u and _inside(mid, hr) and _ring_area(hr) > _ring_area(ring) * 0.999:
                out[u] = h
                break
    return out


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
    """What fed each area's soil in the last 12 months: the farm's own feeding records and compost marked applied."""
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

    def add(key: str, label: str, status: str, said: str, source: Optional[str], fix: str = "",
            n: Optional[Dict[str, Any]] = None) -> None:
        """`said` is the row's words after its label; `n` its numbers (value, the liked low and high, unit, and
        "when" for rain and warmth), for the app to write them in the farmer's own format."""
        f.append({"key": key, "label": label, "status": status, "said": said, "source": source,
                  "fix": fix if status != "suits" else "", **({"n": n} if n else {})})

    ph = (sv.get("ph") or {}).get("value")
    if ph is not None:
        b = _band(ph, c["ph"])
        fix = ("lime or dolomite, and more organic matter" if ph < c["ph"][1] else "gypsum, compost and mulch") if b != "suits" else ""
        add("ph", "Soil pH", b, "%g · likes %g–%g" % (ph, c["ph"][1], c["ph"][2]), src, fix,
            {"value": ph, "lo": c["ph"][1], "hi": c["ph"][2], "unit": ""})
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
        add("texture", "Soil texture", b, "%s · likes %s" % (tex, _or(c["textures"])),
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
        add("rain", "Rain", b, "%d mm in %s · likes %d–%d mm" % (rain, when, c["rain_mm"][1], c["rain_mm"][2]),
            cl["source"], fix, {"value": round(rain), "lo": c["rain_mm"][1], "hi": c["rain_mm"][2], "unit": "mm",
                                "when": "in " + when})
        bt = _band(t, c["temp_c"])
        add("warmth", "Warmth", bt, "%.1f °C on average in %s · likes %d–%d °C" % (t, when, c["temp_c"][1], c["temp_c"][2]),
            cl["source"], "too cool here" if t < c["temp_c"][1] else "too hot here: shade helps",
            {"value": round(t, 1), "lo": c["temp_c"][1], "hi": c["temp_c"][2], "unit": "°C", "when": "in " + when})
        if c["season"] == "perennial":
            coldest = min(cl["temp_c"])
            if coldest < c["temp_c"][0] and bt != "poor":
                add("cold", "Coldest month", "care", "%.1f °C in the coldest month" % coldest, cl["source"],
                    "shelter it from the cold months", {"value": coldest, "unit": "°C"})
    else:
        sow = None
    ec = (sv.get("ec") or {}).get("value")
    if ec is not None:
        b = "suits" if ec <= c["salt_ec"] * 0.5 else "care" if ec <= c["salt_ec"] else "poor"
        add("salt", "Salt in the soil", b, "EC %s dS/m" % ec, src, "wash the salt down with good water; add gypsum",
            {"value": ec, "unit": "dS/m"})
    if wat and wat.get("ec") is not None:
        lim = c["salt_ec"] * 0.67                          # irrigation water's limit is about two thirds the soil's
        b = "suits" if wat["ec"] <= lim else "care" if wat["ec"] <= lim * 2 else "poor"
        add("water", "Salt in the water", b, "EC %s dS/m in the %s water" % (wat["ec"], wat.get("source") or "tested"),
            "water_test", "drip, mulch and rainwater; avoid wetting the leaves", {"value": wat["ec"], "unit": "dS/m"})
    # feeding: what the crop takes against what the soil has, and what has fed it in the last 12 months
    low = [_mid(v["label"]) for k, v in sv.items() if k in ("oc_pct", "n", "p", "k") and v.get("status") == "low"]
    if c["feeder"] == "heavy" and low:
        add("feed", "Feeding", "care", "a heavy feeder · the soil is low in %s" % _and(low), src,
            "compost or manure before planting"
            + (" (in the last 12 months: %s)" % _fed_words(feeding) if feeding else ""))
    elif c["legume"]:
        add("feed", "Feeding", "suits", "adds nitrogen to the soil", None)
    status = "poor" if any(x["status"] == "poor" for x in f) else "care" if any(x["status"] == "care" for x in f) else "good"
    known = {x["key"] for x in f}
    if not known & {"ph", "texture", "rain"}:
        status = "unknown"                                 # no soil and no weather: nothing to judge it on yet
    return {"name": c["name"], "sci": c["sci"], "group": c["group"], "icon": c.get("icon") or "🌱", "season": c["season"],
            "life": c.get("life"), "form": c.get("form"), "stays": c.get("stays"), "life_note": c.get("life_note"), "status": status,
            "sow": MONTHS[sow] if sow is not None else None, "factors": f, "note": c["note"],
            "legume": c["legume"], "shade": c["shade"],
            "unknown": [w for k, w in (("ph", "soil pH"), ("texture", "soil texture"), ("rain", "rain")) if k not in known],
            "score": {"good": 200, "care": 100, "poor": 0, "unknown": 0}[status] + sum(10 for x in f if x["status"] == "suits")
            - sum(5 for x in f if x["status"] == "care") + (3 if c["legume"] else 0)}


def _mid(label: str) -> str:
    """A label inside a sentence: "Phosphorus (P₂O₅)" → "phosphorus (P₂O₅)"; "EC" stays."""
    return label[:1].lower() + label[1:] if label[1:2].islower() else label


def _and(xs: List[str], word: str = "and") -> str:
    """"a", "a and b", "a, b and c"."""
    return ", ".join(xs[:-1]) + (" %s " % word) + xs[-1] if len(xs) > 1 else "".join(xs)


def _or(xs: List[str]) -> str:
    return _and(xs, "or")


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

    def with_map_texture(s: Dict[str, Any]) -> Dict[str, Any]:
        if not s["texture"] and est and est.get("texture"):
            s["texture"] = est["texture"]                      # the test gave no texture: the map's, marked
            s["texture_source"] = "estimate"
            s["texture_line"] = TEXTURE_LINE % est["texture"]
        return s

    inside = _within(con, list(per_area))
    # A tested area with no shape (a land record typed in, never drawn) can't hold anything by its outline. Its test
    # goes to the areas of the same name instead: the land record "Upper" and the plot "Upper" are one place.
    info = {u: (n, l, a, g) for u, n, l, a, g in con.execute(
        "SELECT uid, name, layer, attrs, geom IS NOT NULL FROM areas WHERE deleted_at IS NULL")}
    key = lambda n: " ".join(str(n or "").lower().split())  # noqa: E731
    shapeless = {key(info[u][0]): u for u in per_area if u in info and not info[u][3] and key(info[u][0])}
    same_name = {u: shapeless[key(v[0])] for u, v in info.items()
                 if u not in per_area and u not in inside and key(v[0]) in shapeless}
    if same_name:
        # The drawn area of the same name holds what lies in it, as if it had been tested itself: the "Mango block"
        # drawn inside the plot "Upper" uses the test filed under the land record "Upper".
        inside = _within(con, list(per_area) + list(same_name))

    def test_of(uid: str) -> Dict[str, Any]:
        return per_area[uid] if uid in per_area else per_area[same_name[uid]]

    def kind_word(uid: str) -> str:
        n, layer, attrs, geom = info[uid]
        if _attrs(attrs).get("land_record") or (layer or "").lower() == "land":
            return "land record"
        return (layer or "area").replace("_", " ")

    # Which areas are offered. An area with a test of its own is shown whatever it is (a land parcel, an area with no
    # shape yet), except a shapeless record whose test a drawn area of the same name takes: that place is shown once,
    # as the drawn area, and its card says where the test is filed.
    taken = set(same_name.values())
    listed: List[str] = []
    for uid, name, layer, attrs, geom in con.execute(
            "SELECT uid, name, layer, attrs, geom IS NOT NULL FROM areas WHERE deleted_at IS NULL ORDER BY name"):
        growing = geom and (layer or "").lower() not in NOT_GROWING and not _attrs(attrs).get("land_record")
        if growing or (uid in per_area and uid not in taken):
            listed.append(uid)
    counts: Dict[str, int] = {}
    for u in listed:
        counts[key(info[u][0])] = counts.get(key(info[u][0]), 0) + 1

    def label(uid: str) -> str:
        """The area's name, with its kind when another area offered has the same name: "Upper (plot)"."""
        n = " ".join(str(info[uid][0] or "").split()) or kind_word(uid)
        return "%s (%s)" % (n, kind_word(uid)) if counts.get(key(info[uid][0]), 0) > 1 else n

    def filed_under(uid: str) -> str:
        """"the Upper land record": where a test is filed, for a sentence."""
        n = " ".join(str(info[uid][0] or "").split())
        return "the %s %s" % (n, kind_word(uid)) if n else "a %s" % kind_word(uid)

    def soil_for(area: Optional[str]) -> Dict[str, Any]:
        if area and area in per_area:
            return with_map_texture(_soil_from_test(per_area[area], False))
        if area and area in inside:
            # The area lies inside an area that was tested (a block in "the upper part"): its report applies here.
            s = with_map_texture(_soil_from_test(test_of(inside[area]), False))
            s["inside"] = label(inside[area]) if inside[area] in info else "a tested area"
            s["words"] = "From your soil test of %s (this area lies in it)" % s["inside"]
            return s
        if area and area in same_name:
            s = with_map_texture(_soil_from_test(per_area[same_name[area]], False))
            s["same_name"] = filed_under(same_name[area])
            s["words"] = "From your soil test, filed under %s" % s["same_name"]
            return s
        if farm_test:
            return with_map_texture(_soil_from_test(farm_test, True))
        if area is None and per_area:
            # Only part of the farm is tested. One part's numbers never stand for the whole farm (the owner: "the
            # lower soil is very different than upper soil"): the whole farm is shown from the public map, said so,
            # and the page names the parts that are tested and those that aren't.
            s = _soil_from_estimate(est) if est else {
                "source": None, "words": "Only part of the farm is tested", "values": {}, "texture": None,
                "line": "Only part of the farm has a soil test. Fetch an estimate from the public soil map for the "
                        "rest (needs internet), or test the other parts."}
            s["partial"] = True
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
        srcs = {x for x in (s.get("source"), s.get("texture_source"), cl.get("source")) if x}
        own = {"test", "farm_test", "area_test", "station"}
        trust = ("none" if not srcs else "own" if srcs <= own else "estimate" if not (srcs & own) else "partly")
        if s.get("partial"):
            trust = "partly"
        return {"uid": uid, "name": name, "label": label(uid) if uid in info else name, "kind": kind, "soil": s, "water": wat, "fed": fd[:20],
                "fed_words": _fed_words(fd) if fd else "", "trust": trust, "fits": fits,
                "counts": {k: sum(1 for f in fits if f["status"] == k) for k in ("good", "care", "poor", "unknown")}}

    areas = [place(None, "The whole farm", None)]
    for uid in listed:
        areas.append(place(uid, info[uid][0] or info[uid][1], info[uid][1]))
    tested = [a["label"] for a in areas[1:] if a["soil"].get("source") == "test" and not a["soil"].get("inside")]
    for a in areas:
        a["tested_areas"] = [n for n in tested if n != a["label"]]
    if areas[0]["soil"].get("partial"):
        areas[0]["soil"]["tested_parts"] = [a["label"] for a in areas[1:] if a["soil"].get("source") == "test"]
        areas[0]["soil"]["untested_parts"] = [a["label"] for a in areas[1:] if a["soil"].get("source") != "test"]
    # Closing the loop: what to do next for better advice.
    nxt = []
    newest = tests[0]["day"] if tests else None
    if not newest:
        nxt.append("Get a soil test from a lab: it replaces the public soil map's estimate with your own numbers."
                   if est else "Get a soil test from a lab: then each crop is checked against your own soil.")
    elif newest < (today - dt.timedelta(days=365)).isoformat():
        # the app writes the day the farmer's way ("14 Mar 2025"), in place of {day}
        nxt.append({"text": "The last soil test was on {day}: a new one shows what the last year's feeding did.",
                    "day": newest})
    untested = [a["label"] for a in areas[1:] if a["soil"].get("source") != "test"]
    if untested and tests:
        nxt.append("%s: %s%s. A sample of each shows how they differ."
                   % ("Areas tested only as part of the whole farm" if farm_test else "Areas with no soil test of their own",
                      ", ".join(untested[:6]), " and more" if len(untested) > 6 else ""))
    if cl.get("source") is None:
        nxt.append("Open the Weather page once with internet: then rain and warmth are checked too.")
    if cl.get("source") != "station":
        nxt.append("A rain gauge or weather station on the farm makes the rain and warmth your own.")
    if not w_farm:
        nxt.append("A water test of the well or pond shows whether its salt suits salt-shy crops.")
    nxt.append("Legumes and green manure (marked 🌱) feed the next crop: follow a hungry crop with one.")
    # The public map's numbers for comparing with any area's own test, side by side. They never replace a number the
    # test gives; only a texture the test lacks is taken from the map (with_map_texture), and said so.
    compare = None
    if est:
        compare = {"values": est.get("values") or {}, "texture": est.get("texture"), "fetched_at": est.get("fetched_at"),
                   "words": COMPARE_LINE}
    return {"areas": areas, "climate": cl, "estimate": bool(est), "estimate_credit": _sg.SOURCE["credit"],
            "compare": compare,
            "words": WORDS, "ground_rule": GROUND_RULE, "next": nxt, "crops": len(crops()),
            "fed_days": FED_DAYS}


# ------------------------------------------------------------------ for the planner
def _soil_from(s: Dict[str, Any]) -> str:
    """Where an area's soil numbers came from, as a code with no names in it (the words name the area a test is filed
    under, which can be a survey number, a village or the farm's own name)."""
    src = s.get("source")
    if src == "test":
        return "test_of_area_around" if s.get("inside") else "test_of_same_named_record" if s.get("same_name") else "own_test"
    return {"farm_test": "whole_farm_test", "area_test": "one_area_test", "estimate": "estimate"}.get(src or "", "none")


def for_planner(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Each area's soil (numbers and where they came from) and its best crop fits, short, for Plan my farm. No place
    names beyond the farmer's own area names (which the planner scrubs of the farm's name) and no coordinates. Land
    records are left out, as planner.layout leaves them out: their names are survey numbers and villages."""
    a = advice(con, today, top=8)
    land = {u for u, layer, attrs in con.execute("SELECT uid, layer, attrs FROM areas WHERE deleted_at IS NULL")
            if (layer or "").lower() == "land" or _attrs(attrs).get("land_record")}
    out = []
    for p in a["areas"]:
        if p["uid"] in land:
            continue
        s = p["soil"]
        out.append({"area": p["label"], "soil_from": _soil_from(s),
                    **({"only_part_of_the_farm_tested": True} if s.get("partial") else {}),
                    **({"texture_from": "estimate"} if s.get("texture_source") == "estimate" else {}),
                    "texture": s.get("texture"),
                    "soil": {k: v.get("value") for k, v in (s.get("values") or {}).items()
                             if k in ("ph", "oc_pct", "ec", "n", "p", "k", "n_total", "clay", "sand")},
                    "fed_last_12_months": p["fed_words"] or None,
                    "good_fits": [f["name"] for f in p["fits"] if f["status"] == "good"][:6],
                    "fits_with_care": [f["name"] for f in p["fits"] if f["status"] == "care"][:4]})
    return {"climate_from": a["climate"].get("words"), "areas": out}
