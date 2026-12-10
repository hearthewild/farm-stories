"""The farmer cards from Hear The Wild's "My farm" page, worked out from the farm file (sound_hours, species_traits,
plantings). Ported from hearthewild web/app (farm.py raiders, the summary's jobs and pest patrol, migrants).

Threatened species never appear by name: they are stored only as unnamed counts, so a threatened crop raider
(elephants) cannot show here. Advice is non-lethal only.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from typing import Any, Dict, List, Optional

from .nature import JOBS, sureness, traits

RAIDERS = {   # scientific name, or genus with a trailing space -> label, harm, what helps, level (from Hear The Wild)
    "Sus scrofa": ("Wild boar", "Dig up roots, tubers and young plants, and loosen the soil around vines and saplings.",
                   "Solar fences and clear field edges help. Report crop losses to the Forest Department: compensation may apply.", 2),
    "Macaca ": ("Macaques", "Take ripe fruit, cocoa pods and tender coconuts; strip vegetables.",
                "Net or harvest ripening fruit; never feed them, it teaches them to come back.", 2),
    "Semnopithecus ": ("Langurs", "Eat leaves, flowers and fruit of trees and garden crops.",
                       "Net young trees and ripening fruit; never feed them.", 1),
    "Pavo cristatus": ("Peafowl", "Eat seedlings, vegetables, grain and fallen fruit.",
                       "Cover nurseries and seed beds. It is the national bird and protected by law: never harm it.", 1),
    "Psittacula ": ("Parakeets", "Eat ripening fruit and grain in flocks.",
                    "Net or bag ripening fruit; scare-tapes work for a while. Never use poison.", 1),
    "Pteropus ": ("Fruit bats", "Eat ripe fruit at night (they also pollinate and spread seeds).",
                  "Net the trees whose fruit is ripening, or pick it a little early.", 1),
    "Rousettus ": ("Fruit bats", "Eat ripe fruit at night (they also pollinate and spread seeds).",
                   "Net the trees whose fruit is ripening, or pick it a little early.", 1),
    "Funambulus ": ("Palm squirrels", "Gnaw cocoa pods, fruit and coconut flowers.",
                    "Metal bands on trunks stop them climbing single trees.", 1),
    "Rattus ": ("Rats", "Gnaw coconuts, cocoa pods and stored grain.",
                "Owls and hawks do this job for free: put up owl boxes and avoid rat poison, which kills them too.", 1),
    "Axis axis": ("Spotted deer", "Browse seedlings, young plants and vegetables, mostly at night.", "Fence nurseries and young blocks.", 1),
    "Rusa unicolor": ("Sambar", "Browse saplings and strip bark, mostly at night.", "Fence nurseries and young blocks.", 1),
    "Muntiacus ": ("Barking deer", "Browse seedlings and fallen fruit.", "Fence nurseries and young blocks.", 1),
}
NIGHT = set(range(19, 24)) | set(range(0, 6))


def raider_for(sci: str) -> Optional[tuple]:
    return RAIDERS.get(sci) or RAIDERS.get(sci.split(" ")[0] + " ")


def cards(con: sqlite3.Connection, today: Optional[str] = None, days: int = 30, first: Optional[str] = None,
          last_day: Optional[str] = None) -> Dict[str, Any]:
    """Who works on the farm, pest patrol, when they are awake, crop raiders, visitors and newcomers, mini forest.
    The last `days` days up to the newest day heard (30 by default), or the days from `first` to `last_day`."""
    last = con.execute("SELECT max(day) FROM sound_hours").fetchone()[0]
    if first and last_day:
        if first > last_day:
            first, last_day = last_day, first
        today, lo = last_day, first
        days = (dt.date.fromisoformat(today) - dt.date.fromisoformat(lo)).days + 1
    else:
        today = today or last or dt.date.today().isoformat()
        lo = (dt.date.fromisoformat(today) - dt.timedelta(days=days - 1)).isoformat()
    tr = traits(con)
    first_ever: Dict[str, str] = {sci: d for sci, d in con.execute(
        "SELECT scientific, min(day) FROM sound_hours WHERE scientific IS NOT NULL GROUP BY scientific")}
    listen_from = con.execute("SELECT min(day) FROM listening").fetchone()[0]
    sp: Dict[str, Dict[str, Any]] = {}
    hourly = [0] * 24
    for day, sci, common, grp, hours, calls, best in con.execute(
            "SELECT day, scientific, common, grp, hours, calls, best FROM sound_hours WHERE day BETWEEN ? AND ? "
            "AND scientific IS NOT NULL", (lo, today)):
        t = tr.get(sci, {})
        if t.get("domestic"):
            continue
        h = json.loads(hours)
        e = sp.setdefault(sci, {"scientific": sci, "common": common, "group": grp, "calls": 0, "days": set(),
                                "hours": [0] * 24, "best": 0.0, "job": t.get("job"), "job_text": t.get("job_text"),
                                "pest_patrol": bool(t.get("pest_patrol")), "movement": t.get("movement"),
                                "movement_text": t.get("movement_text"), "last_day": day})
        e["calls"] += calls
        e["days"].add(day)
        e["best"] = max(e["best"], best or 0)
        e["last_day"] = max(e["last_day"], day)
        for i, n in enumerate(h):
            e["hours"][i] += n
    sure = [e for e in sp.values() if sureness(e["best"], e["calls"]) != "check"]
    for e in sure:
        hourly = [a + b for a, b in zip(hourly, e["hours"])]
    photos = _photos(con)

    def brief(e: Dict[str, Any]) -> Dict[str, Any]:
        return {"scientific": e["scientific"], "common": e["common"], "calls": e["calls"], "days": len(e["days"]),
                "photo": photos.get(e["scientific"], (None, None))[0], "photo_credit": photos.get(e["scientific"], (None, None))[1],
                "job_text": e["job_text"]}

    jobs = []
    for g, label in JOBS.items():
        xs = sorted((e for e in sure if e["job"] == g), key=lambda e: -e["calls"])
        if xs:
            jobs.append({"job": g, "label": label, "species": len(xs), "calls": sum(e["calls"] for e in xs),
                         "top": [brief(e) for e in xs[:6]]})
    birds = [e for e in sure if e["group"] == "Aves"]
    bird_calls = sum(e["calls"] for e in birds)
    patrol_calls = sum(e["calls"] for e in birds if e["pest_patrol"])
    share = patrol_calls / bird_calls if bird_calls else None
    pest = {"share": round(share, 3) if share is not None else None, "calls": patrol_calls, "bird_calls": bird_calls,
            "species": sum(1 for e in birds if e["pest_patrol"]),
            "level": None if share is None else "strong" if share >= 0.35 else "steady" if share >= 0.2 else "low"}

    yday = (dt.date.fromisoformat(today) - dt.timedelta(days=1)).isoformat()
    raid: Dict[str, Dict[str, Any]] = {}
    for e in sp.values():
        info = raider_for(e["scientific"])
        if not info:
            continue
        label, harm, advice, level = info
        r = raid.setdefault(label, {"label": label, "harm": harm, "advice": advice, "level": level, "calls": 0,
                                    "days": set(), "hours": [0] * 24, "species": [], "last_day": ""})
        r["calls"] += e["calls"]
        r["days"] |= e["days"]
        r["hours"] = [a + b for a, b in zip(r["hours"], e["hours"])]
        r["species"].append(e["common"])
        r["last_day"] = max(r["last_day"], e["last_day"])
    raiders = []
    for r in raid.values():
        night = sum(r["hours"][h] for h in NIGHT)
        raiders.append({**{k: r[k] for k in ("label", "harm", "advice", "level", "calls", "hours", "species", "last_day")},
                        "days_heard": len(r["days"]), "night_share": round(night / r["calls"], 2) if r["calls"] else 0,
                        "recent": r["last_day"] >= yday,
                        "peak_hour": max(range(24), key=lambda h: r["hours"][h]) if r["calls"] else None})
    raiders.sort(key=lambda x: (-x["recent"], -x["level"], x["last_day"] and -int(x["last_day"].replace("-", "")), -x["calls"]))

    visitors = sorted(({**brief(e), "first_heard": first_ever.get(e["scientific"]), "last_day": e["last_day"],
                        "movement_text": e["movement_text"]} for e in sure if e["movement"] == "migrant"),
                      key=lambda x: x["first_heard"] or "", reverse=True)
    new_from = (dt.date.fromisoformat(today) - dt.timedelta(days=13)).isoformat()
    newcomers = sorted(({**brief(e), "first_heard": first_ever[e["scientific"]]} for e in sure
                        if first_ever.get(e["scientific"], "") >= new_from and first_ever[e["scientific"]] != listen_from),
                       key=lambda x: x["first_heard"], reverse=True)
    return {"from": lo, "to": today, "days": days, "jobs": jobs, "pest_patrol": pest, "hourly": hourly,
            "raiders": raiders, "visitors": visitors, "newcomers": newcomers, "mini_forest": mini_forest(con),
            "wild_species": len(sure)}


def _photos(con: sqlite3.Connection) -> Dict[str, tuple]:
    """A photo per species from the sightings already in the farm file (Hear The Wild and iNaturalist credits kept)."""
    out: Dict[str, tuple] = {}
    for (attrs,) in con.execute("SELECT attrs FROM events WHERE kind='observation' AND attrs LIKE '%\"photo\"%' "
                                "ORDER BY at DESC LIMIT 4000"):
        a = json.loads(attrs or "{}")
        if a.get("scientific") and a.get("photo") and a["scientific"] not in out:
            out[a["scientific"]] = (a["photo"], a.get("photo_credit"))
    return out


def mini_forest(con: sqlite3.Connection) -> Dict[str, Any]:
    """The farm's own plantings: how many kinds, how native, how many canopy layers (Hear The Wild's "mini forest")."""
    from . import counts as _c
    # a row of several plants counts each one; one kind per scientific name (counts.py)
    rows = con.execute(
        "SELECT sp.common_name, sp.native_status, sp.canopy_layer, sum(COALESCE(p.count,1)) FROM plantings p "
        "LEFT JOIN species sp ON sp.uid=p.species_uid WHERE p.status='alive' AND p.deleted_at IS NULL "
        "AND COALESCE(sp.sensitive,0)=0 GROUP BY 1,2,3").fetchall()
    total = sum(r[3] for r in rows)
    native = sum(r[3] for r in rows if r[1] == "Native")
    layers: Dict[str, int] = {}
    for _, _, layer, n in rows:
        if layer:
            layers[layer] = layers.get(layer, 0) + n
    kinds = sorted(({"name": r[0] or "Unnamed", "native": r[1], "layer": r[2], "plants": r[3]} for r in rows),
                   key=lambda k: -k["plants"])
    k = _c.plant_kinds(con)
    level = "rich" if k >= 15 and len(layers) >= 3 else "growing" if k >= 6 else "starting"
    return {"plants": total, "kinds": k, "native": native, "native_pct": round(100 * native / total) if total else None,
            "layers": layers, "level": level, "top": kinds[:12],
            "unknown_native": sum(r[3] for r in rows if r[1] not in ("Native", "Non-native"))}
