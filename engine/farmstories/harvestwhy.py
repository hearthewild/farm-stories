"""Harvest insights: what shaped each crop's harvest, from the farm's own records.

Each season's harvest of a crop is set beside what happened in that crop's key windows that year: the rain, dry
spells and heat when it flowers or sets fruit, the pollinators and insect-eaters recorded then, how old its plants
are, the care they got and what was lost. What is known about the crop (from crop research bodies) says which way each
of these usually pushes a harvest.

With one season on record this says what that season was like against the farm's other years (the weather station
and microphone keep years the harvest book does not). With two or more it compares seasons: what was different in a
good or a poor one, and whether an up-and-down pattern looks like the crop's own on-off cycle or young plants coming
into bearing. Records show what went together, not proof of cause, and the page says how sure it can be.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import statistics
from typing import Any, Dict, List, Optional, Tuple

# ------------------------------------------------------------------ what is known about each crop
# Windows are (month, day, year offset) from the year the season's harvest starts. Rain and showers are what the
# research bodies give as the crop's needs; they decide whether a window "helped" or "hurt".
CROPS: List[Tuple[str, Dict[str, Any]]] = [
    (r"\bpepper\b|piper nigrum", {
        "name": "Pepper", "harvest": (12, 3), "bearing": (3, 7), "alternate": "mild",
        "windows": [
            {"key": "spikes", "label": "Spikes set with the first rains", "from": (5, 1, 0), "to": (7, 15, 0),
             "trigger": (70, 20), "dry_after": 10,
             "need": "About 70 mm of rain within 20 days sets pepper flowering off; the showers must then keep coming, or the young spikes drop."},
            {"key": "fill", "label": "Berries fill through the monsoon", "from": (7, 15, 0), "to": (11, 15, 0), "insects": True,
             "need": "Steady rain while the berries fill; the vines suffer if water stands at the foot (quick wilt)."},
        ],
        "pollination": "rain",
        "pollinated": "Pepper flowers mostly pollinate themselves: rain water carries pollen down the spike, so showers at flowering matter more than bees.",
        "source": "ICAR-Indian Institute of Spices Research, Kozhikode",
        "learn": ["The day the first spikes show, and on which vines", "Spikes dropping after a dry week", "Each vine's pick, by weight"],
    }),
    (r"coffee|coffea", {
        "name": "Coffee", "harvest": (11, 3), "bearing": (3, 7), "alternate": "strong",
        "windows": [
            {"key": "blossom", "label": "Blossom and backing showers", "from": (2, 10, 0), "to": (4, 30, 0), "shower": 25,
             "heat": 32, "pollinators": True,
             "need": "After the dry months, a shower of about 25 mm opens the blossom some 8 days later; a backing shower within three weeks helps the berries set. Hot, dry days at blossom cut the crop."},
            {"key": "fill", "label": "Berries grow through the monsoon", "from": (6, 1, 0), "to": (9, 30, 0), "insects": True,
             "need": "Even monsoon rain; long breaks and very heavy spells both drop berries."},
        ],
        "pollination": "bees",
        "pollinated": "Robusta needs pollen from another bush, carried by bees; arabica can set alone but bees still add to its crop. In Kodagu, farms with more native trees and bees set more fruit.",
        "source": "Coffee Board of India; Boreux et al. 2013, PNAS",
        "learn": ["The blossom day, and whether a backing shower came", "Bees on the blossom: count them for ten minutes", "Berries dropping in the monsoon"],
    }),
    (r"cardamom|elettaria", {
        "name": "Cardamom", "harvest": (8, 1), "bearing": (2, 4), "alternate": None,
        "windows": [
            {"key": "flower", "label": "Flowering and bees", "from": (4, 1, 0), "to": (7, 31, 0), "pollinators": True,
             "need": "Pre-monsoon showers and moist shade at flowering; dry spells shrivel flowers and young capsules."},
        ],
        "pollination": "bees",
        "pollinated": "Cardamom flowers need bees to move pollen; honey bees do most of the work.",
        "source": "Spices Board of India; ICAR-Indian Cardamom Research Institute",
        "learn": ["Bees on the flowers in the morning", "Dry weeks at flowering", "Each picking round's weight"],
    }),
    (r"\bmango|mangifera", {
        "name": "Mango", "harvest": (4, 6), "bearing": (4, 10), "alternate": "strong",
        "windows": [
            {"key": "flower", "label": "A dry, cool spell for flowering", "from": (12, 1, -1), "to": (2, 28, 0), "wet_hurts": 50,
             "pollinators": True,
             "need": "Mango flowers best after a dry, cool spell; rain or heavy dew on the flowers brings mildew and hoppers."},
        ],
        "pollination": "insects",
        "pollinated": "Flies, bees and other insects pollinate mango; few flowers set fruit without them.",
        "source": "ICAR-Central Institute for Subtropical Horticulture",
        "learn": ["The week flowering starts", "Rain or dew on the flowers", "Which trees carried fruit this year and last"],
    }),
    (r"avocado|persea", {
        "name": "Avocado", "harvest": (6, 9), "bearing": (4, 8), "alternate": "strong",
        "windows": [
            {"key": "flower", "label": "Flowering and bees", "from": (1, 1, 0), "to": (3, 31, 0), "pollinators": True, "heat": 35,
             "need": "Avocado flowers open as female and male on different hours, so bees moving between trees set the fruit; heat at flowering cuts the set."},
        ],
        "pollination": "bees",
        "pollinated": "Bees carry avocado pollen between trees whose flowers open at different hours.",
        "source": "ICAR-Indian Institute of Horticultural Research",
        "learn": ["The weeks of flowering", "Bees on the flowers", "Fruit dropping when small"],
    }),
    (r"jack ?fruit|artocarpus heterophyllus", {
        "name": "Jackfruit", "harvest": (3, 7), "bearing": (5, 10), "alternate": None,
        "windows": [
            {"key": "flower", "label": "Flowering", "from": (11, 1, -1), "to": (2, 28, 0), "pollinators": True,
             "need": "Jackfruit is pollinated by tiny gall midges living on the male flowers; dry, settled weather helps."},
        ],
        "pollination": "insects", "pollinated": "Tiny gall midges, which breed on the male flower spikes, pollinate jackfruit.",
        "source": "Gardner et al. 2018, Biotropica",
        "learn": ["The months it flowers", "Fruit that rot or drop young"],
    }),
    (r"cashew|anacardium", {
        "name": "Cashew", "harvest": (2, 5), "bearing": (3, 8), "alternate": "mild",
        "windows": [
            {"key": "flower", "label": "Flowering", "from": (11, 15, -1), "to": (1, 31, 0), "wet_hurts": 40, "pollinators": True,
             "need": "Rain or cloudy, misty weeks at flowering bring the tea mosquito bug and blight to the flowers."},
        ],
        "pollination": "insects", "pollinated": "Bees, flies and ants pollinate cashew flowers.",
        "source": "ICAR-Directorate of Cashew Research, Puttur",
        "learn": ["Misty or rainy days at flowering", "Tea mosquito bug damage on new shoots"],
    }),
    (r"turmeric|curcuma|ginger|zingiber", {
        "name": None, "harvest": (1, 3), "bearing": None, "alternate": None, "yearly": True,
        "windows": [
            {"key": "grow", "label": "Growing with the monsoon", "from": (6, 1, -1), "to": (10, 31, -1),
             "need": "Steady monsoon rain while the rhizomes grow, without water standing on the beds."},
        ],
        "pollination": "none", "pollinated": "Grown from rhizomes: no pollination needed.",
        "source": "ICAR-Indian Institute of Spices Research, Kozhikode",
        "learn": ["The planting day and the bed it went in", "Rot or yellowing in the monsoon"],
    }),
    (r"banana|plantain|musa", {
        "name": "Banana", "harvest": None, "bearing": (1, 1), "alternate": None,
        "windows": [],
        "pollination": "none", "pollinated": "Bananas fruit without pollination.",
        "source": "ICAR-National Research Centre for Banana",
        "learn": ["The day each bunch shows, and the day it is cut", "Feeding and water through the plant's life"],
    }),
]
GENERIC = {"name": None, "harvest": None, "bearing": None, "alternate": None, "windows": [], "pollination": None,
           "pollinated": None, "source": None,
           "learn": ["Weigh each picking, and which plants it came from", "Pests and disease, with a photo", "Feeding, mulching and watering, on the plants"]}

CARE = {"input_applied": "fed", "mulched": "mulched", "watered": "watered", "pruned": "pruned", "weeded": "weeded",
        "compost_made": "composted"}
TROUBLE = ("pest", "disease")


# peppers that are not black pepper: they grow on a small bush, in other months, and need other things
CAPSICUM = re.compile(r"\b(bell|sweet|hot|chil+[iy]|cayenne|jalape\w*|banana|shishito) peppers?\b|capsicum", re.I)


def profile(crop: str) -> Tuple[str, Dict[str, Any]]:
    for rx, p in CROPS:
        if p["name"] == "Pepper" and CAPSICUM.search(crop or ""):
            continue
        if re.search(rx, crop or "", re.I):
            return rx, dict(p, name=p["name"] or (crop or "").strip().capitalize())
    return "", dict(GENERIC, name=(crop or "").strip().capitalize())


# ------------------------------------------------------------------ seasons
def season_year(day: str, prof: Dict[str, Any]) -> int:
    """The year a lot's season started. A crop picked from December to March counts January's picks with the
    December before ("2026-27"); a picking up to two months early belongs to the coming season."""
    d = dt.date.fromisoformat(day[:10])
    h = prof.get("harvest")
    if not h or h[0] <= h[1]:
        return d.year
    return d.year if d.month >= h[0] - 2 else d.year - 1


def season_label(y: int, prof: Dict[str, Any]) -> str:
    h = prof.get("harvest")
    return "%d–%s" % (y, str(y + 1)[2:]) if h and h[0] > h[1] else str(y)


def _window(w: Dict[str, Any], y: int) -> Tuple[dt.date, dt.date]:
    (m1, d1, o1), (m2, d2, o2) = w["from"], w["to"]
    return dt.date(y + o1, m1, d1), dt.date(y + o2, m2, d2)


# ------------------------------------------------------------------ the weather in a window
def _days(a: dt.date, b: dt.date):
    d = a
    while d <= b:
        yield d
        d += dt.timedelta(days=1)


def rain_window(rain: Dict[str, float], heat: Dict[str, float], w: Dict[str, Any], a: dt.date, b: dt.date) -> Optional[Dict[str, Any]]:
    """Rain, wet days, the longest dry spell, and the crop's own triggers, in [a, b]. None when the records cover less
    than four-fifths of the window."""
    days = list(_days(a, b))
    have = [d for d in days if d.isoformat() in rain]
    if len(have) < 0.8 * len(days):
        return None
    r = [rain.get(d.isoformat(), 0.0) for d in days]
    out: Dict[str, Any] = {"from": a.isoformat(), "to": b.isoformat(), "rain_mm": round(sum(r), 1),
                           "wet_days": sum(1 for x in r if x >= 2.5), "dry_spell": _longest(r)}
    if w.get("trigger"):
        need, span = w["trigger"]
        for i in range(len(r)):
            if sum(r[i:i + span]) >= need:
                # the day the running total reached it
                t, j = 0.0, i
                while j < len(r) and t < need:
                    t += r[j]
                    j += 1
                on = days[j - 1]
                out["trigger_on"] = on.isoformat()
                after = r[j:j + 45]
                out["dry_after"] = _longest(after) if after else None
                break
        else:
            out["trigger_on"] = None
    if w.get("shower"):
        out["shower_on"], out["backing"] = None, None
        for i in range(len(r)):
            if sum(r[i:i + 3]) >= w["shower"] and (i == 0 or sum(r[max(0, i - 20):i]) < 10):
                out["shower_on"] = days[i].isoformat()
                later = [days[i] + dt.timedelta(days=k) for k in range(7, 26)]
                out["backing"] = any(rain.get(d.isoformat(), 0.0) >= 10 for d in later)
                break
    if w.get("heat"):
        hs = [heat[d.isoformat()] for d in days if d.isoformat() in heat]
        out["heat_days"] = sum(1 for t in hs if t >= w["heat"]) if len(hs) >= 0.5 * len(days) else None
    return out


def _longest(r: List[float]) -> int:
    best = run = 0
    for x in r:
        run = run + 1 if x < 1 else 0
        best = max(best, run)
    return best


# ------------------------------------------------------------------ wildlife in a window
def wild_window(con: sqlite3.Connection, a: dt.date, b: dt.date) -> Dict[str, Any]:
    """Pollinators and insect-eaters recorded in [a, b]: kinds, and calls per listening day (so years with more
    listening days are not counted as busier)."""
    from . import sightings as _s
    p = _s.period(con, a.isoformat(), (b + dt.timedelta(days=1)).isoformat())
    jobs = {j["job"]: j for j in p.get("jobs") or []}
    heard = p.get("heard_days") or 0
    out = {"listening_days": heard}
    for k in ("nectar", "insects"):
        j = jobs.get(k) or {"kinds": 0, "detections": 0}
        x = j["detections"] / heard if heard else None
        out[k] = {"kinds": j["kinds"], "per_day": (round(x, 1) if x < 10 else round(x)) if x is not None else None}
    return out


# ------------------------------------------------------------------ the crop's plants
def _plants(con: sqlite3.Connection, species: List[str], rx: str, crop: str) -> List[Dict[str, Any]]:
    """Plants of this crop: of the kinds its lots were recorded against; when no lot names a kind, the plants whose
    names match the crop."""
    rows = con.execute(
        "SELECT p.uid, p.planted_on, p.status, p.ended_on, COALESCE(p.count, 1), p.species_uid, "
        "COALESCE(sp.common_name, '') || ' ' || COALESCE(sp.scientific_name, '') || ' ' || COALESCE(p.label, '') "
        "FROM plantings p LEFT JOIN species sp ON sp.uid = p.species_uid "
        "WHERE p.deleted_at IS NULL AND p.status != 'planned' AND COALESCE(sp.sensitive, 0) = 0").fetchall()
    pat = re.compile(rx or r"\b%s\b" % re.escape(crop.lower()), re.I)
    out = []
    for uid, on, status, ended, n, sp, words in rows:
        if (sp in species) if species else pat.search(words or ""):
            out.append({"uid": uid, "planted": (on or "")[:10] or None, "status": status, "ended": (ended or "")[:10] or None, "n": n})
    return out


def _age_years(planted: Optional[str], at: dt.date) -> Optional[float]:
    if not planted:
        return None
    try:
        return (at - dt.date.fromisoformat(planted)).days / 365.25
    except ValueError:
        return None


# ------------------------------------------------------------------ the report
def insights(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    from . import counts as _c
    from . import history as _history
    from . import weather as _w
    from . import location as _loc
    today = today or _c.today(con)
    south = (_loc.get(con).get("lat") or 0) < 0
    lots = con.execute(
        "SELECT day, crop, weight_kg, dry_kg, species_uid, planting_uid, attrs FROM harvest_lots "
        "WHERE deleted_at IS NULL AND crop IS NOT NULL AND weight_kg > 0 ORDER BY day").fetchall()
    rain = {d: v[0] for d, v in _history.daily(con).items() if v[0] is not None}
    heat = {s["day"]: s["t_max"] for s in _w.station_rows(con) if s.get("t_max") is not None}
    years_on_record = sorted({int(d[:4]) for d in rain})
    by_crop: Dict[str, List[tuple]] = {}
    for row in lots:
        by_crop.setdefault(row[1].strip().lower(), []).append(row)
    crops = []
    wild_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def wild(a: dt.date, b: dt.date) -> Dict[str, Any]:
        k = (a.isoformat(), b.isoformat())
        if k not in wild_cache:
            wild_cache[k] = wild_window(con, a, b)
        return wild_cache[k]

    for key, rows in by_crop.items():
        rx, prof = profile(rows[0][1])
        if south:              # the months are the ones north of the equator: better none than half a year out
            prof = dict(prof, windows=[], harvest=None)
        species = sorted({r[4] for r in rows if r[4]})
        plants = _plants(con, species, rx, key)
        seasons: Dict[int, Dict[str, Any]] = {}
        for day, _crop, kg, dry, _sp, pl, attrs in rows:
            y = season_year(day, prof)
            s = seasons.setdefault(y, {"year": y, "label": season_label(y, prof), "kg": 0.0, "dry_kg": 0.0, "dry_lots": 0,
                                       "lots": 0, "picked": set(), "first": day, "last": day})
            s["kg"] += kg
            s["lots"] += 1
            s["last"] = day
            if dry:
                s["dry_kg"] += dry
                s["dry_lots"] += 1
            a = json.loads(attrs or "{}")
            for u in (a.get("plants") or []) + ([pl] if pl else []):
                s["picked"].add(u)
        for y, s in seasons.items():
            at = dt.date.fromisoformat(s["first"])
            alive = [p for p in plants if (p["planted"] or "0000") <= s["first"] and (not p["ended"] or p["ended"] >= s["first"])]
            b0 = (prof.get("bearing") or (None, None))[0]
            s["plants"] = sum(p["n"] for p in alive)
            s["bearing"] = sum(p["n"] for p in alive if b0 is None or (_age_years(p["planted"], at) or 0) >= b0) if b0 else None
            s["young"] = sum(p["n"] for p in alive if b0 and (_age_years(p["planted"], at) or 0) < b0)
            s["picked_plants"] = len(s.pop("picked"))
            base = s["bearing"] or s["picked_plants"] or s["plants"]
            s["per_plant"] = round(s["kg"] / base, 3) if base else None
            s["kg"] = round(s["kg"], 2)
            s["dry_kg"] = round(s["dry_kg"], 2) if s["dry_lots"] else None
        order = [seasons[y] for y in sorted(seasons)]
        # good, poor or usual: kg a bearing plant against the crop's other seasons
        for s in order:
            others = [o["per_plant"] for o in order if o is not s and o["per_plant"]]
            if not others or not s["per_plant"]:
                s["verdict"] = "first" if len(order) == 1 else None
                continue
            m = statistics.mean(others)
            ch = (s["per_plant"] - m) / m if m else 0
            s["change_pct"] = round(100 * ch)
            s["verdict"] = "good" if ch >= 0.2 else "poor" if ch <= -0.2 else "usual"
        focus = order[-1]
        factors, years = _factors(con, prof, focus, order, rain, heat, years_on_record, wild, plants, today)
        crops.append({
            "crop": prof["name"], "key": key, "known": bool(rx), "seasons": order, "focus": focus["label"],
            "factors": factors, "years": years, "cycle": _cycle(prof, order),
            "headline": _headline(prof, focus, order, factors),
            "sure": _sure(order, years),
            "about": {"pollinated": prof.get("pollinated"), "source": prof.get("source"),
                      "bearing": ("Starts bearing at about %d years and is in full crop by about %d." % prof["bearing"])
                      if prof.get("bearing") and prof["bearing"][0] > 1 else None,
                      "alternate": {"strong": "Often bears heavily one year and lightly the next.",
                                    "mild": "Can swing between heavier and lighter years."}.get(prof.get("alternate") or "")},
            "learn": prof.get("learn") or GENERIC["learn"],
        })
    crops.sort(key=lambda c: -sum(s["kg"] for s in c["seasons"]))
    return {
        "crops": crops, "weather_years": years_on_record,
        "how": ("Each season's harvest beside the weather, wildlife, plant ages and care in the crop's key windows, from "
                "the farm's own records. What is known about each crop says which way each usually pushes a harvest. "
                "Records show what went together, not proof of cause; each season recorded makes the picture clearer."),
    }


def _dm(x: dt.date) -> str:
    return "%d %s" % (x.day, x.strftime("%b"))           # "4 Jun", the same on every system


def _fmt_day(d: Optional[str]) -> str:
    return _dm(dt.date.fromisoformat(d)) if d else ""


def _factors(con, prof, focus, order, rain, heat, years_on_record, wild, plants, today):
    out: List[Dict[str, Any]] = []
    y = focus["year"]
    years: Dict[str, Any] = {}
    for w in prof.get("windows") or []:
        per_year = {}
        for yy in sorted(set(years_on_record) | {y}):
            a, b = _window(w, yy)
            if b >= today:
                continue
            m = rain_window(rain, heat, w, a, b)
            if m:
                per_year[yy] = m
        years[w["key"]] = {"label": w["label"], "by_year": {str(k): v for k, v in per_year.items()}}
        this = per_year.get(y)
        others = {k: v for k, v in per_year.items() if k != y}
        a, b = _window(w, y)
        if not this:
            out.append({"key": w["key"], "icon": "🌧", "title": w["label"], "effect": "unknown",
                        "value": "No weather record for %s to %s %d." % (_dm(a), _dm(b), b.year),
                        "compare": "", "why": w["need"]})
            continue
        mean = statistics.mean([v["rain_mm"] for v in others.values()]) if others else None
        cmp = ""
        if mean:
            ch = (this["rain_mm"] - mean) / mean if mean else 0
            cmp = "%s the farm's other %s (%s)." % (
                "About the same as" if abs(ch) < 0.15 else "%d%% %s than" % (round(abs(ch) * 100), "more" if ch > 0 else "less"),
                "year" if len(others) == 1 else "%d years" % len(others),
                ", ".join("%d: %d mm" % (k, round(v["rain_mm"])) for k, v in sorted(others.items())))
        effect, value = "neutral", "%d mm of rain on %d wet days; the longest dry spell %d days." % (
            round(this["rain_mm"]), this["wet_days"], this["dry_spell"])
        if "trigger_on" in this:
            need, span = w["trigger"]
            if this["trigger_on"]:
                value = "Flowering rain (%d mm in %d days) came by %s. %s" % (need, span, _fmt_day(this["trigger_on"]), value)
                effect = "helped"
                if this.get("dry_after") is not None and this["dry_after"] >= w.get("dry_after", 10):
                    value += " After it, a dry spell of %d days, long enough for young spikes to drop." % this["dry_after"]
                    effect = "mixed"
                tr = [_doy(v["trigger_on"]) for v in others.values() if v.get("trigger_on")]
                if tr:
                    lag = _doy(this["trigger_on"]) - round(statistics.mean(tr))
                    cmp = ("%d days %s than in the farm's other years. " % (abs(lag), "later" if lag > 0 else "earlier") if abs(lag) >= 5
                           else "About when it came in the farm's other years. ") + cmp
            else:
                value = "The rain never reached %d mm in %d days in this window, so flowering may have started late or weakly. %s" % (need, span, value)
                effect = "hurt"
        if "shower_on" in this:
            if this["shower_on"]:
                value = "Blossom shower on %s%s. %s" % (_fmt_day(this["shower_on"]),
                                                        ", with a backing shower after it" if this["backing"] else ", but no backing shower followed",
                                                        value)
                effect = "helped" if this["backing"] else "mixed"
            else:
                value = "No blossom shower (%d mm in 3 days) came in this window. %s" % (w["shower"], value)
                effect = "hurt"
        if w.get("wet_hurts"):
            effect = "hurt" if this["rain_mm"] > w["wet_hurts"] else "helped"
            value = ("Wet at flowering: " if effect == "hurt" else "Dry at flowering, as it likes: ") + value
        if w.get("heat") and this.get("heat_days"):
            value += " %d days reached %d°C or more." % (this["heat_days"], w["heat"])
            if this["heat_days"] >= 5 and effect == "helped":
                effect = "mixed"
            elif this["heat_days"] >= 5:
                effect = "hurt"
        out.append({"key": w["key"], "icon": "🌧", "title": w["label"], "effect": effect, "value": value, "compare": cmp,
                    "why": w["need"], "window": [a.isoformat(), b.isoformat()]})
        # wildlife in the same window
        for job, flag, icon, title, word in (("nectar", "pollinators", "🐝", "Pollinators at flowering", "pollinators"),
                                             ("insects", "insects", "🐦", "Insect-eaters while the crop grows", "insect-eaters")):
            if not w.get(flag):
                continue
            wl = wild(a, b)
            ld = wl["listening_days"]
            j = wl[job]
            if ld < 7 and not j["kinds"]:
                out.append({"key": "%s-%s" % (w["key"], job), "icon": icon, "title": title, "effect": "unknown",
                            "value": "Too few days of listening or sightings then to say (%d listening days)." % ld,
                            "compare": "", "why": prof.get("pollinated") if job == "nectar" else
                            "Birds that eat caterpillars, beetles and bugs keep crop pests down while the crop grows."})
                continue
            past = []
            for yy in years_on_record:
                if yy == y:
                    continue
                a2, b2 = _window(w, yy)
                if b2 >= today:
                    continue
                o = wild(a2, b2)
                if o["listening_days"] >= 7 and o[job]["per_day"] is not None:
                    past.append((yy, o[job]["per_day"], o[job]["kinds"]))
            value = "%d kinds of %s recorded%s." % (j["kinds"], word,
                                                    ", %s calls a listening day" % j["per_day"] if j["per_day"] is not None else "")
            cmp, effect = "", "neutral"
            if past and j["per_day"] is not None:
                m = statistics.mean(p[1] for p in past)
                ch = (j["per_day"] - m) / m if m else 0
                cmp = "%s in %s (%s calls a day)." % (
                    "About as busy as" if abs(ch) < 0.25 else "Busier than" if ch > 0 else "Quieter than",
                    " and ".join(str(p[0]) for p in past), ", ".join(str(p[1]) for p in past))
                if prof.get("pollination") in ("bees", "insects") or job == "insects":
                    effect = "helped" if ch >= 0.25 else "hurt" if ch <= -0.25 else "neutral"
            out.append({"key": "%s-%s" % (w["key"], job), "icon": icon, "title": title, "effect": effect, "value": value,
                        "compare": cmp, "why": prof.get("pollinated") if job == "nectar" else
                        "Birds that eat caterpillars, beetles and bugs keep crop pests down while the crop grows.",
                        "window": [a.isoformat(), b.isoformat()]})
    # the plants' age: young plants mean a crop still growing, not a poor year
    b = prof.get("bearing")
    if b and b[0] > 1 and focus["plants"]:
        young = focus["young"] or 0
        share = young / focus["plants"]
        out.append({"key": "age", "icon": "🌱", "title": "How old the plants are", "effect": "cycle" if share >= 0.25 else "neutral",
                    "value": "%d of the %d %s plants were under %d years old when picking began." % (young, focus["plants"], prof["name"].lower(), b[0]),
                    "compare": ("So the crop should keep growing each year until about year %d: a small harvest now is the plants' age, not a poor season." % b[1])
                    if share >= 0.25 else "Most plants are of bearing age.",
                    "why": "%s starts bearing at about %d years and is in full crop by about %d." % (prof["name"], b[0], b[1])})
    # care given to these plants in the year before picking, against the year before that
    uids = [p["uid"] for p in plants]
    if uids:
        start = dt.date.fromisoformat(focus["first"])
        def care(a: dt.date, bb: dt.date) -> Dict[str, int]:
            q = "SELECT kind, count(*) FROM events WHERE deleted_at IS NULL AND subject_type='planting' AND subject_uid IN (%s) " \
                "AND substr(at,1,10) BETWEEN ? AND ? AND kind IN (%s) GROUP BY kind" % (",".join("?" * len(uids)), ",".join("?" * (len(CARE) + len(TROUBLE))))
            return dict(con.execute(q, (*uids, a.isoformat(), bb.isoformat(), *CARE, *TROUBLE)).fetchall())
        now_c = care(start - dt.timedelta(days=365), start)
        then_c = care(start - dt.timedelta(days=730), start - dt.timedelta(days=366))
        done = {k: v for k, v in now_c.items() if k in CARE}
        if done:
            words = ", ".join("%s %d %s" % (CARE[k], v, "time" if v == 1 else "times") for k, v in sorted(done.items(), key=lambda kv: -kv[1]))
            before = sum(v for k, v in then_c.items() if k in CARE)
            out.append({"key": "care", "icon": "🧑‍🌾", "title": "Care in the year before", "effect": "neutral",
                        "value": "These plants were %s." % words,
                        "compare": ("The year before: %d care records." % before) if before else "",
                        "why": "Feeding, mulch and water in the months before flowering decide how much a plant can carry."})
        else:
            out.append({"key": "care", "icon": "🧑‍🌾", "title": "Care in the year before", "effect": "unknown",
                        "value": "No feeding, mulching, watering or pruning was written down for these plants in the year before picking.",
                        "compare": "", "why": "Write care down on the plants (or say it in the journal) and the next report can tell whether it helped."})
        trouble = sum(v for k, v in now_c.items() if k in TROUBLE)
        lost = sum(p["n"] for p in plants if p["ended"] and start - dt.timedelta(days=365) <= dt.date.fromisoformat(p["ended"]) <= start)
        if trouble or lost:
            out.append({"key": "trouble", "icon": "🐛", "title": "Pests, disease and losses", "effect": "hurt",
                        "value": " ".join(x for x in (
                            "%d pest or disease %s on these plants." % (trouble, "note" if trouble == 1 else "notes") if trouble else "",
                            "%d %s lost in the year before." % (lost, "plant" if lost == 1 else "plants") if lost else "") if x),
                        "compare": "", "why": "Losses before picking come straight off the harvest."})
    return out, years


def _doy(d: str) -> int:
    x = dt.date.fromisoformat(d)
    return x.timetuple().tm_yday


def _cycle(prof: Dict[str, Any], order: List[Dict[str, Any]]) -> Optional[str]:
    """An up-and-down pattern that looks like the crop's own on-off cycle, or plants still coming into bearing."""
    pp = [s["per_plant"] for s in order if s.get("per_plant")]
    alt = prof.get("alternate")
    if len(pp) >= 3:
        steps = [(b - a) / a for a, b in zip(pp, pp[1:]) if a]
        flips = all(abs(s) >= 0.2 for s in steps) and all((s1 > 0) != (s2 > 0) for s1, s2 in zip(steps, steps[1:]))
        if flips:
            return ("Up one season, down the next, %d seasons running: that looks like %s's own on-off cycle, where a heavy "
                    "crop tires the plant and the next is lighter. Feeding well after a heavy year can even it out." % (len(pp), prof["name"].lower()))
    if len(pp) == 2 and alt and abs(pp[1] - pp[0]) / pp[0] >= 0.25:
        return ("%s often %s, so part of this change may be the plant's own cycle, not the weather. A third season will tell." %
                (prof["name"], "bears heavily one year and lightly the next" if alt == "strong" else "swings between heavier and lighter years"))
    young = [s for s in order if s.get("young") and s.get("plants") and s["young"] / s["plants"] >= 0.25]
    if young:
        return "Many plants are still young, so the harvest should grow each year for a while, whatever the weather."
    return None


def _headline(prof, focus, order, factors) -> str:
    kg = "%s kg" % _num(focus["kg"]) + (" (%s kg dry)" % _num(focus["dry_kg"]) if focus.get("dry_kg") else "")
    v = focus.get("verdict")
    lead = {"first": "the first season on record", "good": "a good season: %+d%% a plant on the farm's other seasons" % focus.get("change_pct", 0),
            "poor": "a poor season: %+d%% a plant on the farm's other seasons" % focus.get("change_pct", 0),
            "usual": "about a usual season"}.get(v or "", "")
    helped = [f["title"].lower() for f in factors if f["effect"] == "helped"]
    hurt = [f["title"].lower() for f in factors if f["effect"] in ("hurt", "mixed")]
    bits = []
    if helped:
        bits.append("In its favour: %s." % ", ".join(helped))
    if hurt:
        bits.append("Against it: %s." % ", ".join(hurt))
    if any(f["key"] == "age" and f["effect"] == "cycle" for f in factors):
        bits.append("Many plants are still young.")
    return "%s, %s: %s%s. %s" % (prof["name"], focus["label"], kg, ", " + lead if lead else "", " ".join(bits))


def _sure(order, years) -> str:
    n = len(order)
    wy = max((len(w["by_year"]) for w in years.values()), default=0)
    if n == 1:
        return ("One season on record: this says what that season was like against the farm's %s of weather, not what "
                "caused the harvest. Next season can be compared with this one." % ("%d years" % wy if wy > 1 else "records"))
    if n < 4:
        return "%d seasons on record: differences between them are clues, not proof. Patterns firm up after four or five seasons." % n
    return "%d seasons on record: patterns that repeat are worth trusting; one-off differences still are not proof." % n


def _num(x: float) -> str:
    return ("%.1f" % x).rstrip("0").rstrip(".") if x < 100 else "{:,}".format(round(x))
