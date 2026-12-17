"""Nature positive, worked out inside Farm Stories from the farm file alone.

Ported from Hear The Wild (web/app/reports.py, farm.py, targets.py; same owner) so both give the same answers from
the same data. Inputs: sound_hours, listening and species_traits (copied by sightings.htw_sync), iNaturalist and
journal sightings (events), plantings, areas and certifications.

Wording rules (from Hear The Wild's plan): "measured progress towards nature positive", never "certified" or "nature
positive" as a claim; "evidence towards Target N", never "meets". Threatened species are never named: they reach
this file only as unnamed counts.

Listening effort: Hear The Wild's public answers do not give hours of audio, so a day's effort is the number of
hours that heard anything (listening.how = 'estimated'). A full day is FULL_DAY_EST such hours (Hear The Wild uses
20 hours of audio). Everything built on estimated effort says so.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
from typing import Any, Dict, Iterable, List, Optional

FULL_DAY_H = 20           # Hear The Wild: a day with this much audio is a full listening day
FULL_DAY_EST = 18         # the same, when only "hours that heard anything" are known
MIN_DAY_H = 1
THREAT = {"NT": "Near Threatened", "VU": "Vulnerable", "EN": "Endangered", "CR": "Critically Endangered"}
JOBS = {
    "insects": "Insect hunters", "hunters": "Rodent and reptile hunters", "wetland": "Wetland hunters",
    "fruit": "Fruit eaters", "seeds": "Seed eaters", "nectar": "Pollinators", "cleanup": "Clean-up crew",
}
SIGNALS = {   # role -> what it says about the land (Hear The Wild plan §3 Phase 1)
    "insects": "fewer sprays and plenty of insects", "nectar": "flowers through the year",
    "fruit": "fruiting trees; they spread seeds", "hunters": "a working food chain (rats kept down)",
    "wetland": "water and wet ground", "seeds": "seeds and grassy edges",
}
WORDING = ("Measured progress towards nature positive, from what the microphone hears and what people saw and wrote "
           "down. Sound hears birds and some mammals and frogs, not plants, soil or most insects.")


# ------------------------------------------------------------------ statistics (ported from Hear The Wild)
def sureness(max_conf: float, calls: int) -> str:
    """Plain words for how sure we are a species was really there (same rule as Hear The Wild's Voices page)."""
    if max_conf >= 0.8 or (max_conf >= 0.65 and calls >= 5):
        return "sure"
    if max_conf >= 0.6:
        return "likely"
    return "check"


def _binom_two_sided(k: int, n: int, p: float) -> float:
    if n == 0:
        return 1.0
    if n > 3000:
        mu, sd = n * p, math.sqrt(n * p * (1 - p)) or 1e-9
        z = (abs(k - mu) - 0.5) / sd
        return max(0.0, min(1.0, math.erfc(max(z, 0) / math.sqrt(2))))
    lp = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * math.log(p) + (n - i) * math.log1p(-p)
          if 0 < p < 1 else (0.0 if (p == 0 and i == 0) or (p == 1 and i == n) else -math.inf) for i in range(n + 1)]
    ref = lp[k] + 1e-9
    return min(1.0, sum(math.exp(x) for x in lp if x <= ref))


def dispersion(daily_a: Dict[str, int], hours_a: Dict[str, float], daily_b: Dict[str, int],
               hours_b: Dict[str, float]) -> float:
    """Quasi-Poisson dispersion of daily calls around a constant rate in each range (Pearson chi2 / df)."""
    chi, k = 0.0, 0
    for daily, hours in ((daily_a, hours_a), (daily_b, hours_b)):
        tot_h = sum(hours.values())
        if tot_h <= 0:
            continue
        rate = sum(daily.get(d, 0) for d in hours) / tot_h
        for d, h in hours.items():
            mu = rate * h
            if mu > 0:
                chi += (daily.get(d, 0) - mu) ** 2 / mu
                k += 1
    df = k - 2
    return max(1.0, chi / df) if df >= 1 else 1.0


def rate_change(n1: int, e1: float, n2: int, e2: float, phi: float = 1.0) -> Optional[Dict[str, Any]]:
    """Calls n1 in e1 hours against n2 in e2 hours: ratio, p and a word (clear / maybe / none)."""
    if e1 <= 0 or e2 <= 0:
        return None
    r1, r2 = n1 / e1, n2 / e2
    ratio = (r1 / r2) if r2 > 0 else (math.inf if r1 > 0 else 1.0)
    if phi > 1.0:
        z = math.log(((n1 + 0.5) / e1) / ((n2 + 0.5) / e2)) / math.sqrt(phi * (1 / (n1 + 0.5) + 1 / (n2 + 0.5)))
        p = math.erfc(abs(z) / math.sqrt(2))
    else:
        p = _binom_two_sided(n1, n1 + n2, e1 / (e1 + e2))
    word = "clear" if p < 0.01 else "maybe" if p < 0.05 else "none"
    return {"ratio": None if math.isinf(ratio) else round(ratio, 2), "p": round(p, 4), "change": word,
            "dispersion": round(phi, 1), "direction": "up" if r1 > r2 else "down" if r1 < r2 else "same"}


def chao2(incidence: List[int], m: int) -> float:
    """Bias-corrected Chao2 from species' day counts; m = number of sampling days."""
    s = len(incidence)
    if m < 2 or s == 0:
        return float(s)
    q1 = sum(1 for v in incidence if v == 1)
    q2 = sum(1 for v in incidence if v == 2)
    return s + ((m - 1) / m) * q1 * (q1 - 1) / (2 * (q2 + 1))


def _days(first: str, last: str) -> Iterable[str]:
    d, end = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    while d <= end:
        yield d.isoformat()
        d += dt.timedelta(days=1)


def traits(con: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    return {s: json.loads(t) for s, t in con.execute("SELECT scientific, traits FROM species_traits")}


# ------------------------------------------------------------------ one date range
def range_report(con: sqlite3.Connection, first: str, last: str, tr: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Effort, richness, diversity, occupancy and roles for first..last (both included), from what was heard."""
    tr = traits(con) if tr is None else tr
    eff = {d: (h, a, how) for d, h, a, how in con.execute(
        "SELECT day, hours_heard, audio_hours, how FROM listening WHERE day BETWEEN ? AND ?", (first, last))}
    days = {}
    estimated = False
    for d in _days(first, last):
        h, a, how = eff.get(d, (0, None, "estimated"))
        if a is None:
            estimated = estimated or d in eff
        audio = float(a) if a is not None else float(h or 0)
        full = (a is not None and a >= FULL_DAY_H) or (a is None and (h or 0) >= FULL_DAY_EST)
        days[d] = {"day": d, "audio_h": audio, "full": full, "calls": 0, "species": set()}
    sp: Dict[str, Dict[str, Any]] = {}
    for day, bid, sci, common, grp, hours, calls, best in con.execute(
            "SELECT day, bid, scientific, common, grp, hours, calls, best FROM sound_hours WHERE day BETWEEN ? AND ?",
            (first, last)):
        t = tr.get(sci or "", {})
        if t.get("domestic"):
            continue
        e = sp.setdefault(bid, {"bid": bid, "scientific": sci, "common": common, "group": grp, "calls": 0,
                                "hours": [0] * 24, "days": set(), "daily": {}, "best": 0.0, "hidden": sci is None})
        e["calls"] += calls
        e["daily"][day] = e["daily"].get(day, 0) + calls
        for h, n in enumerate(json.loads(hours)):
            e["hours"][h] += n
        e["days"].add(day)
        e["best"] = max(e["best"], best or 0.0)
        if day in days:
            days[day]["calls"] += calls
            days[day]["species"].add(bid)
    effort = sum(d["audio_h"] for d in days.values())
    listened = [d for d in days.values() if d["audio_h"] >= MIN_DAY_H or d["calls"]]
    m = len(listened)
    lset = {d["day"] for d in listened}
    total = sum(e["calls"] for e in sp.values())
    per10 = (lambda n: round(n / effort * 10, 2) if effort > 0 else None)
    species = []
    for e in sp.values():
        t = tr.get(e["scientific"] or "", {})
        species.append({
            "bid": e["bid"], "scientific": e["scientific"], "common": e["common"], "group": e["group"],
            "calls": e["calls"], "per10h": per10(e["calls"]), "days_heard": len(e["days"]),
            "occupancy": round(len(e["days"] & lset) / m, 3) if m else None, "best": round(e["best"], 3),
            "sure": sureness(e["best"], e["calls"]), "hours": e["hours"],
            "first_day": min(e["days"]), "last_day": max(e["days"]),
            "guild": t.get("job"), "movement": t.get("movement"), "habitat": t.get("habitat"),
            "threatened": e["hidden"], "_daily": e["daily"],
        })
    species.sort(key=lambda x: (-x["calls"], x["common"] or ""))
    confident = [x for x in species if x["sure"] != "check"]

    n = sum(x["calls"] for x in confident)
    ps = [x["calls"] / n for x in confident] if n else []
    h = -sum(p * math.log(p) for p in ps if p > 0)
    guilds: Dict[str, Dict[str, Any]] = {}
    for x in species:
        g = x["guild"] or "other"
        k = guilds.setdefault(g, {"guild": g, "label": JOBS.get(g, "Other or not known"), "species": 0, "calls": 0})
        k["species"] += 1
        k["calls"] += x["calls"]
    for k in guilds.values():
        k["per10h"] = per10(k["calls"])
        k["share"] = round(k["calls"] / total, 3) if total else 0.0
    conf_ids = {c["bid"] for c in confident}
    est = chao2([len(x["days"] & lset) for x in sp.values() if x["bid"] in conf_ids], m)
    return {
        "first": first, "last": last,
        "effort": {"audio_h": round(effort, 1), "days": len(days), "days_listened": m,
                   "full_days": sum(1 for d in days.values() if d["full"]), "estimated": estimated},
        "totals": {"species": len(species), "species_sure": len(confident),
                   "birds": sum(1 for x in confident if x["group"] == "Aves"), "calls": total, "per10h": per10(total),
                   "chao2": round(est, 1), "completeness": round(len(confident) / est, 3) if est else None,
                   "shannon": round(h, 3), "effective": round(math.exp(h), 1) if n else 0.0,
                   "simpson": round(1 - sum(p * p for p in ps), 3) if n else 0.0,
                   "migrants": sum(1 for x in confident if x["movement"] == "migrant"),
                   "threatened": sum(1 for x in confident if x["threatened"])},
        "days": [{"day": d["day"], "audio_h": d["audio_h"], "calls": d["calls"], "species": len(d["species"])}
                 for d in days.values()],
        "_hours": {d["day"]: d["audio_h"] for d in listened if d["audio_h"] > 0},
        "guilds": sorted(guilds.values(), key=lambda g: -g["calls"]), "species": species,
    }


# ------------------------------------------------------------------ the scorecard
def _month_row(m: str, r: Dict[str, Any]) -> Dict[str, Any]:
    sure = [x for x in r["species"] if x["sure"] != "check"]
    guilds = []
    for g, why in SIGNALS.items():
        xs = [x for x in sure if x["guild"] == g]
        occ = [x["occupancy"] for x in xs if x["occupancy"] is not None]
        guilds.append({"guild": g, "label": JOBS[g], "signal": why, "species": len(xs),
                       "calls": sum(x["calls"] for x in xs), "occupancy": round(sum(occ) / len(occ), 2) if occ else None})
    return {"month": m, "first": r["first"], "last": r["last"], "effort": r["effort"],
            "wild_species": len(sure), "chao2": r["totals"]["chao2"], "birds": r["totals"]["birds"],
            "migrants": r["totals"]["migrants"], "threatened": r["totals"]["threatened"], "guilds": guilds, "_r": r}


def scorecard(con: sqlite3.Connection, today: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The starting-year meter (months with 20+ full listening days, out of 12) and a monthly scorecard, the latest
    finished month compared with the one before."""
    today = today or dt.date.today().isoformat()
    row = con.execute("SELECT min(day) FROM listening").fetchone()
    if not row or not row[0]:
        return None
    first_day = dt.date.fromisoformat(row[0])
    months, d = [], first_day.replace(day=1)
    end = dt.date.fromisoformat(today)
    while d <= end:
        months.append(d.strftime("%Y-%m"))
        d = (d + dt.timedelta(days=32)).replace(day=1)
    months = months[-12:]
    tr = traits(con)
    rows = []
    for m in months:
        y, mo = map(int, m.split("-"))
        a = max(dt.date(y, mo, 1), first_day)
        b = min(dt.date(y + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1), end)
        rows.append(_month_row(m, range_report(con, a.isoformat(), b.isoformat(), tr)))
    ready = [r for r in rows if r["effort"]["full_days"] >= 20]
    cmp = None
    done = [r for r in rows if r["month"] != today[:7]]
    if len(done) >= 2:
        a, b = done[-1], done[-2]
        ra, rb = a["_r"], b["_r"]
        phi = dispersion({x["day"]: x["calls"] for x in ra["days"]}, ra["_hours"],
                         {x["day"]: x["calls"] for x in rb["days"]}, rb["_hours"])
        ea, eb = ra["effort"]["audio_h"], rb["effort"]["audio_h"]
        cmp = {"month": a["month"], "before": b["month"],
               "species_now": a["wild_species"], "species_before": b["wild_species"],
               "guilds": [{"guild": ga["guild"], "label": ga["label"], "species_now": ga["species"],
                           "species_before": gb["species"], "trend": rate_change(ga["calls"], ea, gb["calls"], eb, phi)}
                          for ga, gb in zip(a["guilds"], b["guilds"])],
               "note": "Seasons change which birds are here: until a full year is recorded, a month is compared with "
                       "the month before, not the same month last year."}
    for r in rows:
        r.pop("_r")
    return {"first_day": first_day.isoformat(), "months": rows,
            "starting_year": {"months_ready": len(ready), "of": 12, "full_days_needed": 20,
                              # the month alone: 29 February has no same day a year later
                              "year_on_year_from": "%d-%02d" % (first_day.year + 1, first_day.month)},
            "compare": cmp, "wording": WORDING,
            "effort_note": ("Listening hours are estimated from the hours that heard anything." if any(
                r["effort"]["estimated"] for r in rows) else None)}


# ------------------------------------------------------------------ biodiversity by year
def _kind_key(name: Optional[str]) -> Optional[str]:
    return name.strip().lower() if name and name.strip() else None


# One key for a wild kind everywhere: its scientific name, or its common name when it has none.
def wild_key(scientific: Optional[str], what: Optional[str]) -> Optional[str]:
    return _kind_key(scientific) or _kind_key(what)


# iNaturalist names at these ranks are one kind each. A coarser name ("a beetle", "a dicot") is a kind of its own only
# when nothing finer of the same group (birds, insects, plants...) is counted: otherwise it is most likely one of those.
FINE_RANKS = {"species", "subspecies", "variety", "form", "hybrid", "infrahybrid"}


def wild_records(con: sqlite3.Connection, first: str = "", last: str = "9999-12-31",
                 tr: Optional[Dict[str, Any]] = None, heard: bool = True, own: bool = False) -> List[Dict[str, Any]]:
    """Every wild record on the farm from first to last (the farm's own days, both included): what the microphone
    heard each day (sound_hours: one source a day, threatened kinds only as unnamed counts), and what people saw and
    wrote down (iNaturalist and the journal; never sightings around the farm, never the microphone's copies).
    A bird whose status nobody has looked up yet (sightings.unchecked) is counted unnamed too, unless `own` asks for
    the farm's own screens: then it is named and marked unchecked."""
    from . import counts as _c
    from .sightings import unchecked
    from .story import _threatened
    tr = traits(con) if tr is None else tr
    tz = _c.tz_minutes(con)
    hide, waiting = _threatened(con), unchecked(con)
    out: List[Dict[str, Any]] = []
    for day, bid, sci, common, grp, calls, best in con.execute(
            "SELECT day, bid, scientific, common, grp, calls, best FROM sound_hours WHERE day BETWEEN ? AND ?",
            (first or "", last) if heard else ("1", "0")):
        if tr.get(sci or "", {}).get("domestic"):
            continue
        hidden = sci is None or (sci or "").lower() in hide or (sci in waiting and not own)
        out.append({"day": day, "key": _kind_key(sci) or bid, "group": grp or "Other", "how": "heard",
                    "name": None if hidden else common or sci, "scientific": None if hidden else sci, "coarse": False,
                    "hidden": hidden, "unchecked": sci in waiting, "calls": int(calls or 0), "best": float(best or 0),
                    "source": "microphone"})
    lo = (dt.date.fromisoformat(first) - dt.timedelta(days=1)).isoformat() if first else ""
    hi = (dt.date.fromisoformat(last) + dt.timedelta(days=2)).isoformat() if last[:4] != "9999" else "9999"
    for uid, at, notes, attrs in con.execute(
            "SELECT uid, at, notes, attrs FROM events e WHERE kind='observation' AND origin != 'birds' "
            "AND uid NOT LIKE 'htw-%%' AND at >= ? AND at < ? AND %s" % _c.live_event_sql("e"), (lo, hi)):
        a = json.loads(attrs or "{}")
        if a.get("where") == "around":
            continue
        day = _c.local_day(at, tz)
        if not day or day < (first or "") or day > last:
            continue
        inat = uid.startswith("inat-")
        what = (a.get("what") or "").strip() or None
        if not inat and not what and a.get("how") != "seen":
            continue           # a note with no living thing named in it
        key = wild_key(a.get("scientific"), what)
        if not key:
            continue
        hidden = key in hide or (what or "").lower() in hide
        rank = (a.get("rank") or "").lower()
        out.append({"day": day, "key": key, "group": a.get("group") or "Other", "how": "seen" if inat else "noted",
                    "said": a.get("how") or "seen", "name": None if hidden else what or a.get("scientific"),
                    "scientific": None if hidden else a.get("scientific"), "coarse": bool(inat and rank and rank not in FINE_RANKS),
                    "hidden": hidden, "research": a.get("quality") == "research", "inat": inat, "calls": 0, "best": 0.0,
                    "photo": a.get("photo"), "photo_credit": a.get("photo_credit"), "uid": uid,
                    "source": "inaturalist" if inat else a.get("source") or ("journal" if a.get("journal_uid") else "log")})
    return out


def wild_kinds(recs: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The wild kinds a set of records shows, by key. Heard kinds the microphone was never more than unsure of
    ("check") are left out; coarse iNaturalist names are left out when something finer of the same group is counted."""
    return shown_kinds(add_kinds({}, recs))


def add_kinds(kinds: Dict[str, Dict[str, Any]], recs: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """More records added to the kinds so far: a list that grows year by year needn't start again each year."""
    for r in recs:
        k = kinds.get(r["key"])
        if k is None:
            k = kinds[r["key"]] = {"key": r["key"], "group": r["group"], "name": r["name"], "scientific": r["scientific"],
                                   "hidden": r["hidden"], "coarse": r["coarse"], "how": set(), "said": set(),
                                   "days": set(), "records": 0, "calls": 0, "best": 0.0, "heard_calls": 0,
                                   "research": False, "photo": None, "photo_credit": None, "unchecked": False}
        k["hidden"] = k["hidden"] or r["hidden"]
        k["unchecked"] = k["unchecked"] or bool(r.get("unchecked"))
        k["coarse"] = k["coarse"] and r["coarse"]
        if r["how"] == "heard":
            k["heard_calls"] += r["calls"]
            k["best"] = max(k["best"], r["best"])
            k.setdefault("heard_days", set()).add(r["day"])
            if r["name"] and (k["name"] is None or "seen" not in k["how"]):
                k["name"] = r["name"]           # the microphone's common name, unless people named it already
        else:
            k["said"].add(r.get("said") or "seen")
            if r["name"] and k["name"] is None:
                k["name"] = r["name"]
            if r.get("photo") and not k["photo"]:
                k["photo"], k["photo_credit"] = r["photo"], r.get("photo_credit")
            k["research"] = k["research"] or bool(r.get("research"))
        k["scientific"] = k["scientific"] or r["scientific"]
        k["how"].add(r["how"])
        k["days"].add(r["day"])
        k["records"] += 1
        k["calls"] += r["calls"]
    return kinds


def shown_kinds(kinds: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The kinds of add_kinds that count (wild_kinds' rule). `kinds` itself stays as it is, to be added to."""
    kept = {}
    for key, k in kinds.items():
        if "heard" in k["how"] and sureness(k["best"], k["heard_calls"]) == "check":
            k = {**k, "how": k["how"] - {"heard"}}
        if k["how"]:
            kept[key] = k
    fine = {k["group"] for k in kept.values() if not k["coarse"]}
    return {key: k for key, k in kept.items() if not (k["coarse"] and k["group"] in fine)}


def by_year(con: sqlite3.Connection) -> Dict[str, Any]:
    """Wild kinds recorded on the farm each year, by how they were recorded (heard, seen, written down), with the
    effort behind each, and the farm's direction against its first year. Around-the-farm sightings never count."""
    recs = wild_records(con)
    by: Dict[str, List[Dict[str, Any]]] = {}
    for r in recs:
        by.setdefault(r["day"][:4], []).append(r)
    effort: Dict[str, List[int]] = {}
    for day, h, a in con.execute("SELECT day, hours_heard, audio_hours FROM listening"):
        e = effort.setdefault(day[:4], [0, 0])
        e[0] += 1
        e[1] += (a is not None and a >= FULL_DAY_H) or (a is None and (h or 0) >= FULL_DAY_EST)
    out: List[Dict[str, Any]] = []
    so_far: set = set()
    upto: Dict[str, Dict[str, Any]] = {}
    for y in sorted(set(by) | set(effort)):
        ks = wild_kinds(by.get(y, []))
        cum = set(shown_kinds(add_kinds(upto, by.get(y, []))))
        new = cum - so_far
        so_far = cum
        groups: Dict[str, int] = {}
        for k in ks.values():
            groups[k["group"]] = groups.get(k["group"], 0) + 1
        out.append({"year": int(y), "kinds": len(ks), "new": len(new), "so_far": len(so_far),
                    "heard": sum(1 for k in ks.values() if "heard" in k["how"]),
                    "seen": sum(1 for k in ks.values() if "seen" in k["how"]),
                    "noted": sum(1 for k in ks.values() if "noted" in k["how"]),
                    "research_grade": sum(1 for k in ks.values() if k["research"] and "seen" in k["how"]),
                    "observations": sum(1 for r in by.get(y, []) if r.get("inat")),
                    "listening_days": effort.get(y, [0, 0])[0], "full_days": effort.get(y, [0, 0])[1],
                    "groups": dict(sorted(groups.items(), key=lambda kv: -kv[1]))})
    return {"years": out, "direction": direction(out), "wording": WORDING}


def direction(years: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Is the farm heading towards nature positive? Honest about effort: years recorded with very different effort
    (a year of listening against a handful of photos) are not compared as if they were the same."""
    heard = [y for y in years if y["full_days"] >= 240]   # most of a year of full listening days
    if len(heard) >= 2:
        a, b = heard[-1], heard[-2]
        word = "up" if a["heard"] > b["heard"] * 1.05 else "down" if a["heard"] < b["heard"] * 0.95 else "steady"
        return {"status": word, "basis": "listening",
                "text": "%d wild kinds heard in %d against %d in %d, both full years of listening."
                        % (a["heard"], a["year"], b["heard"], b["year"])}
    base = next((y for y in years if y["kinds"] > 0), None)
    last = years[-1] if years else None
    if not base or not last or base is last:
        return {"status": "starting", "basis": None,
                "text": "This is the starting point. The direction shows once there is more than one year to compare."}
    return {"status": "too_early", "basis": "records", "baseline_year": base["year"],
            "text": "%d kinds recorded so far, %d of them first found in %d. Years so far were recorded with very "
                    "different effort, so this is a growing list, not yet a trend. A trend needs two full years of "
                    "listening (from the microphone) or the same effort of looking each year."
                    % (last["so_far"], last["new"], last["year"])}


# ------------------------------------------------------------------ land actions and the pact's targets
GBF_URL = "https://www.cbd.int/gbf/targets/{}"
TARGETS = {   # number -> official short title (cbd.int, checked by Hear The Wild 7 Dec 2026), plain words
    10: ("Enhance biodiversity and sustainability in agriculture, aquaculture, fisheries, and forestry",
         "Farm in ways that keep nature on the land, with many more biodiversity-friendly practices such as agroecology."),
    7: ("Reduce pollution to levels that are not harmful to biodiversity",
        "Includes halving the overall risk from pesticides and highly hazardous chemicals by 2030."),
    2: ("Restore 30% of all degraded ecosystems",
        "Bring damaged land and water back to health: by 2030, at least 30% of it under real restoration."),
    4: ("Halt species extinction, protect genetic diversity, and manage human-wildlife conflicts",
        "Stop threatened species dying out, and help people and wild animals live side by side with less conflict."),
    21: ("Ensure that knowledge is available and accessible to guide biodiversity action",
         "Make good nature data and knowledge open to the public, decision makers, teachers and learners."),
    3: ("Conserve 30% of land, waters and seas",
        "Keep at least 30% of land and water well looked after for nature by 2030, including land outside parks."),
    15: ("Businesses assess, disclose and reduce biodiversity-related risks and negative impacts",
         "Businesses check and openly report how they depend on and affect nature, and reduce the harm."),
}
ORDER = [10, 7, 2, 4, 21, 3, 15]
WORK_ACTIONS = {"mulched": "Mulching", "planted": "Planting"}


def land_actions(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    """What the farm did for nature, from its own records: plantings by year (native ones counted), mulching, water
    kept, certifications under way. Each with its start, and whether listening had begun by then."""
    first_listen = (con.execute("SELECT min(day) FROM listening").fetchone() or [None])[0]
    acts: List[Dict[str, Any]] = []
    # Planted: the plant rows by their planting day, each counting its count (counts.planted_by_year's rule).
    for y, n, native in con.execute(
            "SELECT substr(p.planted_on,1,4), sum(COALESCE(p.count,1)), "
            "sum(CASE WHEN sp.native_status='Native' THEN COALESCE(p.count,1) ELSE 0 END) FROM plantings p "
            "LEFT JOIN species sp ON sp.uid=p.species_uid WHERE p.deleted_at IS NULL AND p.planted_on IS NOT NULL "
            "AND p.status != 'planned' AND COALESCE(sp.sensitive,0)=0 GROUP BY 1 ORDER BY 1"):
        if not y:
            continue
        acts.append({"kind": "planting", "title": "Planted %d plants in %s%s" % (n, y, ", %d native" % native if native else ""),
                     "started_on": "%s-01-01" % y, "count": n, "native": native or 0})
    from . import counts as _c
    for kind, n, first in con.execute(
            "SELECT kind, count(*), min(at) FROM events e WHERE %s AND kind IN ('mulched') GROUP BY 1"
            % _c.live_event_sql("e")):
        acts.append({"kind": kind, "title": "%s (%d time%s logged)" % (WORK_ACTIONS[kind], n, "" if n == 1 else "s"),
                     "started_on": first[:10], "count": n})
    for name, attrs in con.execute("SELECT name, attrs FROM areas WHERE layer='water' AND deleted_at IS NULL"):
        a = json.loads(attrs or "{}")
        if str(a.get("permanent", "")).lower() in ("yes", "true", "1"):
            acts.append({"kind": "water", "title": "%s: permanent water" % (name or a.get("feature_type") or "Water"),
                         "started_on": None})
    for a in acts:
        a["before_listening"] = bool(first_listen and a["started_on"] and a["started_on"] < first_listen)
    return acts


def certifications(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    try:
        rows = con.execute("SELECT uid, standard, name, scope, status FROM certifications WHERE deleted_at IS NULL")
        return [{"uid": u, "standard": s, "name": n, "scope": sc, "status": st or "Planned"} for u, s, n, sc, st in rows]
    except sqlite3.OperationalError:
        return []


def targets(con: sqlite3.Connection, sc: Optional[Dict[str, Any]], years: Dict[str, Any]) -> Dict[str, Any]:
    """Which of the pact's 2030 targets this farm's evidence speaks to: evidence, started, none or later. From the
    scorecard and by_year, already worked out."""
    months = (sc or {}).get("months") or []
    last = next((m for m in reversed(months) if m["effort"]["full_days"] >= 7), None)
    cmp = (sc or {}).get("compare")
    acts = land_actions(con)
    certs = certifications(con)
    organic = next((c for c in certs if "organic" in (c["name"] or "").lower() + (c["standard"] or "").lower()
                    and c["status"] in ("In Progress", "Applied", "Certified")), None)
    from . import counts as _c
    plants = con.execute(
        "SELECT sum(CASE WHEN sp.native_status='Native' THEN COALESCE(p.count,1) ELSE 0 END), "
        "count(DISTINCT CASE WHEN sp.canopy_layer IS NOT NULL AND sp.canopy_layer != '' THEN sp.canopy_layer END) "
        "FROM plantings p LEFT JOIN species sp ON sp.uid=p.species_uid WHERE p.status='alive' AND p.deleted_at IS NULL "
        "AND COALESCE(sp.sensitive,0)=0").fetchone()
    total, kinds, native, layers = _c.living_plants(con), _c.plant_kinds(con), plants[0] or 0, plants[1]
    yr = years["years"]
    seen_kinds = yr[-1]["so_far"] if yr else 0
    out = []
    for n in ORDER:
        title, plain = TARGETS[n]
        status, points, nxt = "none", [], None
        if n == 10:
            if last:
                groups = [g for g in last["guilds"] if g["species"] >= 2]
                points.append("%d of %d groups of nature's helpers heard on the farm in %s (%s)."
                              % (len(groups), len(last["guilds"]), _mon(last["month"]),
                                 ", ".join(g["label"].lower() for g in groups) or "none yet"))
                status = "evidence" if len(groups) >= 3 else "started"
            if cmp:
                ups = [g["label"] for g in cmp["guilds"] if g["trend"] and g["trend"]["change"] == "clear"
                       and g["trend"]["direction"] == "up"]
                if ups:
                    points.append("Clearly more %s in %s than in %s." % (", ".join(u.lower() for u in ups),
                                                                        _mon(cmp["month"]), _mon(cmp["before"])))
            if organic:
                points.append("%s: %s (from the farm's records)." % (organic["name"], organic["status"].lower()))
                status = status if status != "none" else "started"
            if total:
                points.append("%d living plants of %d kinds%s, %d of them native." % (
                    total, kinds, " in %d canopy layers" % layers if layers else "", native))
                status = status if status != "none" else "started"
            nxt = "Keep writing what you do in the journal, so the scorecard can show whether it helps."
        elif n == 7:
            if organic:
                points.append("%s: %s, so no synthetic pesticides." % (organic["name"], organic["status"].lower()))
                status = "started"
            if last:
                ins = next((g for g in last["guilds"] if g["guild"] == "insects"), None)
                if ins and ins["species"]:
                    points.append("%d kinds of insect hunter heard in %s: the farm's own pest control."
                                  % (ins["species"], _mon(last["month"])))
                    if organic:
                        status = "evidence"
            nxt = None if organic else "If you have cut or stopped spraying, write it in the journal with the date."
        elif n == 2:
            rest = [a for a in acts if a["kind"] in ("planting", "mulched", "water")]
            if rest:
                status = "started"
                points += [a["title"] + (" (before listening began: part of the starting point)" if a["before_listening"] else "")
                           for a in rest[-5:]]
                if native and last and last["wild_species"] >= 20:
                    status = "evidence"
            nxt = None if rest else "Plant native trees or shrubs, keep a wet corner or leave dead trees, and write it down."
        elif n == 4:
            th = max((m["threatened"] for m in months), default=0)
            if th:
                status = "evidence"
                points.append("%d threatened species heard on this land in a month. Their names are never shown or stored." % th)
            nxt = "Keep the places they use (old trees, water, thickets) and never use poison."
        elif n == 21:
            if seen_kinds:
                status = "evidence"
                points.append("%d wild kinds recorded on the farm, shared openly on iNaturalist and Hear The Wild "
                              "(no exact place for anything threatened)." % seen_kinds)
            if months:
                points.append("Listening since %s: a growing record of local nature." % _day(sc["first_day"]))
                status = status if status == "evidence" else "started"
            nxt = None if seen_kinds else "Share sightings on iNaturalist, or link a Hear The Wild microphone."
        elif n == 3:
            wild = [r for r in con.execute("SELECT name FROM areas WHERE deleted_at IS NULL AND (layer='wild' OR "
                                           "lower(name) LIKE '%buffer%' OR lower(name) LIKE '%wild%' OR lower(name) LIKE '%sacred%')")]
            if wild:
                status = "started"
                points += ["%s: kept for nature." % (w[0] or "A zone") for w in wild[:4]]
                nxt = "Draw these zones' outlines on the map so their share of the farm can be measured."
            else:
                nxt = "Draw the parts you keep for nature (a stream buffer, a wild corner, a thicket) as areas on the map."
        elif n == 15:
            if months or seen_kinds:
                status = "started"
                points.append("A nature report is ready in Reports: what was found, what was done, and how the "
                              "numbers are made, for buyers, certifiers and funders.")
                nxt = "Print or save the yearly report from Reports."
            else:
                status = "later"
                nxt = "The report fills in once there are sightings or listening."
        out.append({"target": n, "title": title, "plain": plain, "status": status, "points": points, "next": nxt,
                    "url": GBF_URL.format(n)})
    return {"targets": out, "actions": acts, "certifications": certs,
            "pact": "Kunming-Montreal Global Biodiversity Framework (2022): 23 targets for 2030. India's 2024 national "
                    "plan (NBSAP) has 23 national targets that mirror them.",
            "wording": "Evidence towards a target, never a claim to meet it: countries meet targets; each piece of "
                       "land adds to them.", "checked": "2026-12-07"}


def _mon(m: str) -> str:
    return dt.date.fromisoformat(m + "-01").strftime("%b %Y")


def _day(d: str) -> str:
    x = dt.date.fromisoformat(d)
    return "%d %s" % (x.day, x.strftime("%b %Y"))


def overview(con: sqlite3.Connection, today: Optional[str] = None) -> Dict[str, Any]:
    """Everything the Nature positive page shows, in one answer."""
    sc, years = scorecard(con, today), by_year(con)
    return {"scorecard": sc, "by_year": years, "targets": targets(con, sc, years)}
