"""The farm's biodiversity meter: one number from 0 to 100, made of five parts that each say something different about
the life on the farm, worked out for any day so it can be followed over time.

How it is built (a multimetric index, the way the Healthy Farm Index (Quinn, Brandle & Johnson 2013) and World
Agroforestry's tree-based Farmland Biodiversity Score are built): each part is measured, scored 0-100 against a stated
reference, and the meter is the plain average of the parts that could be measured. A part with too little data is
shown as "not measured yet" and left out of the average, never counted as zero. Every part is shown on its own, so
the number can always be taken apart.

The parts:
1. Birds heard: estimated species from the last 30 days of listening (Chao2, bias-corrected, from the days each
   species was heard; the same estimator Hear The Wild uses), plus birds seen on the farm in those days (iNaturalist
   and the journal) that the microphone did not hear. Needs 7+ listening days in those 30.
2. Bird roles: how complete the farm's working roles are (insect hunters, pollinators, fruit eaters, seed eaters,
   rodent and reptile hunters, wetland birds), each against a modest number of species; roles from AVONET traits, as
   in Hear The Wild.
3. Balance: Hill numbers (Chao et al. 2014): the effective number of species (q=1, the exponential of Shannon, from
   how many days each was heard) over the species count (q=0). Near 1: many species share the farm; low: a few
   dominate.
4. Trees and layers: kinds of trees and shrubs alive on the farm map, the canopy layers they fill, and how many are
   native (World Agroforestry's tree-based score; Smithsonian Bird Friendly asks for 10+ woody kinds and layers).
5. Other wildlife: kinds other than birds (plants, insects, reptiles, frogs, mammals, fungi...) seen or written down
   on the farm in the 12 months before the day (iNaturalist and the journal; around-the-farm sightings don't count).
   This one follows how much people look.

References are judgement calls for a small, tree-covered farm in the Western Ghats and can be changed (farm_meta
"biodiversity_refs"); the page shows them. Wording: "measured", never a claim of being "nature positive".
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
from typing import Any, Dict, List, Optional

from . import nature as _nature

REFS = {
    "birds": 150,            # estimated bird species in 30 days that scores 100
    "roles": {"insects": 10, "nectar": 3, "fruit": 5, "seeds": 5, "hunters": 3, "wetland": 3},
    "trees": 20,             # kinds of trees and shrubs
    "layers": 4,             # canopy, sub-canopy, understorey, climbers (and ground cover)
    "native_share": 0.5,     # half the woody kinds native scores full
    "wildlife": 60,          # other kinds recorded in a year
    "min_listening_days": 7,
}
PARTS = (
    ("birds", "Birds heard", "Estimated bird species from the last 30 days of listening"),
    ("roles", "Bird roles", "Insect hunters, pollinators, fruit and seed eaters, hunters, wetland birds"),
    ("balance", "Balance", "Many species sharing the farm, rather than a few dominating"),
    ("trees", "Trees and layers", "Kinds of trees and shrubs, the layers they fill, and how many are native"),
    ("wildlife", "Other wildlife", "Kinds other than birds seen or written down in the last 12 months"),
)
BANDS = ((80, "Rich"), (60, "Good"), (40, "Fair"), (20, "Low"), (0, "Starting"))
WOODY = {"tree", "shrub", "bamboo/grass", "palm"}


def refs(con: sqlite3.Connection) -> Dict[str, Any]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='biodiversity_refs'").fetchone()
    out = json.loads(json.dumps(REFS))
    if r:
        try:
            for k, v in json.loads(r[0]).items():
                if k in out and isinstance(v, type(out[k])):
                    out[k] = v
        except ValueError:
            pass
    return out


def band(score: Optional[float]) -> Optional[str]:
    if score is None:
        return None
    return next(w for lo, w in BANDS if score >= lo)


def _cap(x: float) -> float:
    return round(100 * max(0.0, min(1.0, x)), 1)


# ------------------------------------------------------------------ the parts
Recs = Optional[List[Dict[str, Any]]]        # what people saw up to some day, when already read (history reads it once)


def _sound_parts(con: sqlite3.Connection, day: dt.date, R: Dict[str, Any], tr: Dict[str, Any],
                 recs: Recs = None) -> Dict[str, Dict[str, Any]]:
    first = (day - dt.timedelta(days=29)).isoformat()
    r = _nature.range_report(con, first, day.isoformat(), tr)
    m = r["effort"]["days_listened"]
    if m < R["min_listening_days"]:
        why = "%d listening days in the 30 before (%d needed)" % (m, R["min_listening_days"])
        return {k: {"score": None, "why": why} for k in ("birds", "roles", "balance")}
    sure = [s for s in r["species"] if s["sure"] != "check"]
    birds = [s for s in sure if s["group"] == "Aves"]
    heard = {_nature._kind_key(s["scientific"]) for s in birds if s["scientific"]}
    seen = {k: sci for k, sci in _sightings(con, first, day.isoformat(), "Aves", recs).items() if k not in heard}
    est = _nature.chao2([s["days_heard"] for s in birds], m) + len(seen)
    out = {"birds": {"score": _cap(est / R["birds"]), "value": round(est, 1), "of": R["birds"],
                     "detail": "%d bird species heard, about %d there (Chao2), %d listening days%s" % (
                         len(birds), round(est - len(seen)), m,
                         "; and %d more seen (iNaturalist and the journal) but not heard" % len(seen) if seen else "")}}
    have = {}
    for g in [s["guild"] for s in birds] + [tr.get(sci or "", {}).get("job") for sci in seen.values()]:
        if g in R["roles"]:
            have[g] = have.get(g, 0) + 1
    roles = [{"role": g, "label": _nature.JOBS.get(g, g), "species": have.get(g, 0), "of": n,
              "score": _cap(have.get(g, 0) / n)} for g, n in R["roles"].items()]
    out["roles"] = {"score": round(sum(x["score"] for x in roles) / len(roles), 1), "roles": roles,
                    "detail": "; ".join("%s %d%s" % (x["label"].lower(), x["species"], "" if x["species"] >= x["of"] else " (full marks at %d)" % x["of"]) for x in roles)}
    inc = [s["days_heard"] for s in birds if s["days_heard"]]
    if len(inc) >= 5:
        tot = sum(inc)
        q1 = math.exp(-sum((n / tot) * math.log(n / tot) for n in inc))
        out["balance"] = {"score": _cap(q1 / len(inc)), "value": round(q1, 1),
                          "detail": "%.0f effective species out of %d (Hill numbers q1/q0)" % (q1, len(inc))}
    else:
        out["balance"] = {"score": None, "why": "fewer than 5 bird species heard"}
    return out


def _trees(con: sqlite3.Connection, day: dt.date, R: Dict[str, Any]) -> Dict[str, Any]:
    d = day.isoformat()
    rows = con.execute(
        # one kind per scientific name (counts.plant_kinds' rule): a kind entered twice counts once
        "SELECT DISTINCT COALESCE(lower(NULLIF(trim(s.scientific_name), '')), s.uid), lower(COALESCE(s.growth_form,'')), "
        "COALESCE(s.canopy_layer,''), COALESCE(s.native_status,'') "
        "FROM plantings p JOIN species s ON s.uid = p.species_uid WHERE p.deleted_at IS NULL "
        "AND (p.planted_on IS NULL OR p.planted_on <= ?) AND (p.status = 'alive' OR (p.ended_on IS NOT NULL AND p.ended_on > ?))",
        (d, d)).fetchall()
    woody = [r for r in rows if r[1] in WOODY]
    if not woody:
        return {"score": None, "why": "no trees on the farm map yet"}
    layers = {r[2] for r in rows if r[2]}
    known = [r for r in woody if r[3] in ("Native", "Non-native")]
    native = sum(1 for r in known if r[3] == "Native")
    share = native / len(known) if known else 0.0
    parts = [min(1, len(woody) / R["trees"]), min(1, len(layers) / R["layers"]), min(1, share / R["native_share"])]
    return {"score": _cap(sum(parts) / 3), "value": len(woody),
            "detail": "%d kinds of trees and shrubs, %d layer%s, %d of %d with a known origin native" % (
                len(woody), len(layers), "" if len(layers) == 1 else "s", native, len(known))}


def _people(con: sqlite3.Connection, first: str, last: str, recs: Recs) -> List[Dict[str, Any]]:
    """What people saw and wrote down from first to last (nature.wild_records without the microphone)."""
    if recs is None:
        return _nature.wild_records(con, first, last, heard=False)
    return [r for r in recs if first <= r["day"] <= last]


def _sightings(con: sqlite3.Connection, first: str, last: str, group: str, seen: Recs = None) -> Dict[str, Optional[str]]:
    """Kinds of one group seen or written down on the farm (iNaturalist and the journal) between first and last:
    kind -> scientific name. Around-the-farm sightings don't count; Hear The Wild's copies are the microphone's.
    One key per kind and coarse names left out as on the Nature pages (nature.wild_kinds)."""
    recs = [r for r in _people(con, first, last, seen) if r["group"] == group]
    return {k: v["scientific"] for k, v in _nature.wild_kinds(recs).items()}


GROUPS = {"Plantae": "plants", "Insecta": "insects", "Reptilia": "reptiles", "Amphibia": "frogs and toads",
          "Mammalia": "mammals", "Fungi": "fungi", "Arachnida": "spiders", "Mollusca": "snails"}


def _wildlife(con: sqlite3.Connection, day: dt.date, R: Dict[str, Any], recs: Recs = None) -> Dict[str, Any]:
    first = (day - dt.timedelta(days=364)).isoformat()
    # the year's records; only a year without any needs a look at the years before it
    people = [r for r in _people(con, first, day.isoformat(), recs) if r["group"] != "Aves"]
    if not people and not any(r["group"] != "Aves" for r in _people(con, "", day.isoformat(), recs)):
        # never recorded yet: not measured. Once it has been, a quiet year scores low, so the meter doesn't jump as it
        # drops in and out
        return {"score": None, "why": "no wildlife but birds recorded yet"}
    kinds = _nature.wild_kinds(people)
    groups: Dict[str, int] = {}
    for k in kinds.values():
        g = GROUPS.get(k["group"] or "", "other animals")
        groups[g] = groups.get(g, 0) + 1
    return {"score": _cap(len(kinds) / R["wildlife"]), "value": len(kinds),
            "detail": "%d kinds other than birds seen or noted in 12 months (iNaturalist and the journal)%s" % (
                len(kinds), ": " + ", ".join("%d %s" % (n, g) for g, n in sorted(groups.items(), key=lambda x: -x[1])) if groups else "")}


def meter(con: sqlite3.Connection, day: Optional[dt.date] = None, R: Optional[Dict[str, Any]] = None,
          tr: Optional[Dict[str, Any]] = None, recs: Recs = None) -> Dict[str, Any]:
    """The meter on one day: the index, its band and each part."""
    day = day or dt.date.today()
    R = R or refs(con)
    tr = _nature.traits(con) if tr is None else tr
    p = _sound_parts(con, day, R, tr, recs)
    p["trees"] = _trees(con, day, R)
    p["wildlife"] = _wildlife(con, day, R, recs)
    parts = [{"key": k, "label": l, "about": a, **p[k]} for k, l, a in PARTS]
    got = [x["score"] for x in parts if x.get("score") is not None]
    idx = round(sum(got) / len(got), 1) if got else None
    return {"day": day.isoformat(), "index": idx, "band": band(idx), "measured": len(got), "parts": parts}


def _steps(first: dt.date, last: dt.date) -> List[dt.date]:
    """Points to work the meter out on: weekly over a short span, else each month's end (and the last day)."""
    days = (last - first).days
    out: List[dt.date] = []
    if days <= 120:
        d = first
        while d < last:
            out.append(d)
            d += dt.timedelta(days=7)
    else:
        y, m = first.year, first.month
        while True:
            nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
            end = nxt - dt.timedelta(days=1)
            if end >= last:
                break
            if end >= first:
                out.append(end)
            y, m = nxt.year, nxt.month
    out.append(last)
    return out


def history(con: sqlite3.Connection, first: Optional[str] = None, last: Optional[str] = None,
            today: Optional[dt.date] = None) -> Dict[str, Any]:
    """The meter today, and how it moved between first and last (default: from the first record to today)."""
    today = today or dt.date.today()
    R, tr = refs(con), _nature.traits(con)
    starts = [r[0] for r in con.execute(
        "SELECT MIN(planted_on) FROM plantings WHERE deleted_at IS NULL UNION ALL SELECT MIN(day) FROM sound_hours "
        "UNION ALL SELECT MIN(substr(at,1,10)) FROM events WHERE kind='observation' AND deleted_at IS NULL") if r[0]]
    since = min(starts) if starts else today.isoformat()
    lo = dt.date.fromisoformat(first or since)
    hi = min(dt.date.fromisoformat(last) if last else today, today)
    if lo > hi:
        lo, hi = hi, lo
    recs = _nature.wild_records(con, "", max(hi, today).isoformat(), tr, heard=False)    # hi is after today when `first` is
    points = []
    for d in _steps(lo, hi):
        m = meter(con, d, R, tr, recs)
        points.append({"day": m["day"], "index": m["index"], "measured": m["measured"],
                       **{x["key"]: x.get("score") for x in m["parts"]}})
    now = m if d == today else meter(con, today, R, tr, recs)      # the last point is often today's
    shown = [p for p in points if p["index"] is not None]
    change = None
    if len(shown) >= 2:
        a, b = shown[0], shown[-1]
        same = [k for k, _, _ in PARTS if a.get(k) is not None and b.get(k) is not None]
        if same:      # compared only on the parts measured at both ends, so a new kind of record isn't a gain
            va = sum(a[k] for k in same) / len(same)
            vb = sum(b[k] for k in same) / len(same)
            change = {"from": a["day"], "to": b["day"], "points": round(vb - va, 1), "on": same,
                      "word": "up" if vb - va >= 3 else "down" if va - vb >= 3 else "steady"}
    return {"now": now, "points": points, "first": lo.isoformat(), "last": hi.isoformat(), "since": since,
            "change": change, "refs": R, "parts": [{"key": k, "label": l, "about": a} for k, l, a in PARTS],
            "bands": [{"from": lo_, "word": w} for lo_, w in BANDS],
            "how": __doc__.split("\n\n", 1)[1].strip(),
            "sources": [
                {"title": "Quinn, Brandle & Johnson (2013): a farm-scale biodiversity and ecosystem services assessment tool "
                          "(the Healthy Farm Index)", "url": "https://agroforestryfarm.unl.edu/sites/unl.edu.ianr.snr.agroforestry-research-farm/files/media/file/2013-quinn-et-al-intl-j-of-ag-sust.pdf"},
                {"title": "World Agroforestry: a Farmland Biodiversity Score from trees on farms",
                 "url": "https://apps.worldagroforestry.org/downloads/Publications/PDFS/WP21038.pdf"},
                {"title": "Chao et al. (2014): rarefaction and extrapolation with Hill numbers, Ecological Monographs 84: 45-67",
                 "url": "https://www.uvm.edu/~ngotelli/manuscriptpdfs/ChaoHill.pdf"},
                {"title": "Hear The Wild: Chao2 richness, bird roles (AVONET), effort-corrected listening", "url": None}],
            "wording": "Measured from what the microphone hears, the trees on the farm map and what people record. "
                       "Sound hears birds and some frogs and mammals; it misses plants, soil life and most insects."}
