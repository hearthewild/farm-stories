"""The yearly organic inspection: PGS-India's Format-9 "Peer inspection / field inspection appraisal worksheet",
kept in the app and checked against the farm's records all year.

The checklist is the farmer's own copy of Format-9 (read from the signed scan, Dec 2026): 10 subjects, each with the
faults an inspector looks for and the advice printed beside them. The form's rule: faults under subjects 1-6 are minor
(PGS Green status can be reduced), faults under 7-10 are major (no certificate is issued); a fault the form itself calls
major or minor keeps that level.

For each year, each subject is:
- "ok": the records show what the inspector wants to see, or the farmer (or inspector) marked it fine;
- "check": nothing in the records either way: confirm it before the inspection;
- "fault": the records show a problem (e.g. "urea" written in the diary) or someone marked a fault.
An automatic finding is a question, never a verdict: the farmer can mark it "not a fault" with a reason, and their
mark wins.

When a subject turns into a fault, `watch` makes a plan to put it right (to-dos in the Planner's Certification list,
from the form's own advice) and an alert (email if turned on). Done to-dos become diary entries (tasks.done), so the
fix shows in next year's records and in the diary the inspector signs.

Kept in farm_meta "inspection:<year>": {marks: {subject: {status, faults, other, notes, by, on}},
signed: {inspector, org, on, result, notes}, alerted: {subject: [fault keys]}, plans: {subject: [task uids]}}.
Alerts in "inspection_alerts" [{year, subject, title, faults, level, seen_on, state}]."""
from __future__ import annotations

import datetime as dt
import functools
import json
import math
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

FORM = "PGS-India Format-9: Peer inspection / field inspection appraisal worksheet"

# (key, title, [(fault key, what the inspector finds, advice, level or None = the subject's level, auto check or None)])
SUBJECTS: List[Tuple[str, str, List[Tuple[str, str, str, Optional[str], Optional[str]]]]] = [
    ("habitat", "Habitat management", [
        ("no_diversity", "No diversity plantations", "Plant a mix of trees and shrubs to make varied habitat.", None, "tree_kinds"),
        ("no_rainwater", "No rain water conservation", "Make ways to catch and keep rain water (pits, trenches, ponds, tanks).", None, "water_works"),
        ("split", "Split or parallel production: part of the farm not organic, or the same crop grown both ways",
         "Bring the whole farm under organic; no parallel production in future.", None, None),
    ]),
    ("diversity", "Diversity", [
        ("monocrop", "Only one crop grown", "Grow several crops together from next season.", None, "kinds"),
        ("no_rotation", "No intercropping or crop rotation", "Intercrop legumes; rotate crops over 3-4 years in each plot.", None, None),
        ("no_green_manure", "No green manuring", "Grow and turn in green manure at least once in 2-3 years.", None, "green_manure"),
        ("no_manure", "Organic manures not used", "Use enough organic manure to keep the soil fertile.", None, "manure"),
    ]),
    ("livestock", "Integration of livestock", [
        ("none", "No livestock", "Keep animals to meet the farm's dung and urine needs.", None, "livestock"),
        ("off_farm", "Dung, urine or other animal products brought from outside", "Keep your own animals (outside products are a risk to integrity).", None, "bought_dung"),
    ]),
    ("soil", "Soil and water conservation", [
        ("erosion", "Management prone to soil erosion", "Add conservation measures: mulch, bunds, contour trenches, cover.", None, "erosion_works"),
        ("contaminating", "Practices that may contaminate soil or water", "Stop practices that pollute the soil or water.", None, None),
        ("burning", "Crop residue or biomass burnt on the fields", "No burning from next season: chop and drop or compost it.", None, "burning"),
        ("forest_cleared", "Forest cleared for cultivation", "Prohibited: produce from that land does not qualify as organic.", "major", None),
    ]),
    ("contamination", "Contamination control", [
        ("rain_risk", "Prone to run-off from neighbours, no contamination seen yet", "Raise protective bunds.", "minor", None),
        ("rain_seen", "Signs of run-off contamination from conventional fields", "Divert the run-off and keep that produce apart.", "major", None),
        ("buffer", "No or inadequate buffer zone", "Make a buffer: a border of plants, distance or a trench.", "major", "buffer"),
        ("store_mixed", "Harvest stored with other produce without proper separation (but labelled)", "Improve storage with clear separations.", "minor", None),
        ("store_bad", "Storage conditions put the produce's integrity at risk", "Fix the store before the next harvest.", "major", None),
        ("shared_tools", "Shared threshing floor or machinery used without cleaning", "Clean shared floors and machines before use, and note it.", "major", None),
    ]),
    ("seeds", "Seed and planting material", [
        ("treated", "Non-organic seed with chemical treatment", "Use untreated or organic seed and planting material.", "major", "treated_seed"),
        ("unclear", "Bought seed with no clarity on treatment", "Keep the seller's note that seed is untreated.", "major", None),
        ("not_approved", "Untreated bought seed used without the group's approval", "Ask for approval first in future.", "minor", None),
        ("gmo", "GMO seed or planting material", "Never use GMO material.", "major", "gmo"),
    ]),
    ("fertility", "Fertilisation", [
        ("offfarm_unverified", "Compost or manure from outside used without checking its quality", "Check and keep proof of what outside manure contains.", "major", "bought_manure"),
        ("not_composted", "Compost or dung-urine slurry made on the farm not fully composted", "Let it ferment or compost fully before use.", "minor", None),
        ("inputs_unapproved", "Outside inputs used without details or approval", "Keep labels and approval for every outside input.", "major", None),
        ("chemical_fert", "Chemical fertiliser used (suspected)", "Stop; the produce from that area cannot be sold as organic this season.", "major", "chem_fert"),
        ("prohibited", "Prohibited substances (hormones, contaminated or unknown inputs)", "Stop and remove them; tell the group.", "major", None),
        ("sewage", "Sewage, sludge or human waste used", "Never use them.", "major", None),
    ]),
    ("pests", "Pest management", [
        ("chemical", "Chemical pesticide, hormones or growth promoters used (suspected)", "Stop; use only allowed methods (neem, traps, botanicals).", "major", "chem_pest"),
        ("unapproved", "Bought 'organic' pesticide not approved under NPOP", "Use only NPOP-listed products; keep the label.", "major", None),
        ("gmo", "Formulation with GMO ingredients", "Do not use it.", "major", None),
        ("fumigant", "Chemical fumigants used in storage", "Use only allowed storage methods.", "major", None),
    ]),
    ("cleaning", "Cleaning of tools and equipment", [
        ("tools", "Tools, stores, handling areas not decontaminated", "Clean all tools, stores and handling areas; note when.", None, "cleaning"),
        ("handling", "Handling area after harvest not kept free of pests and contamination", "Clean or wash the handling area after harvest.", None, None),
    ]),
    ("storage", "Storage and transport", [
        ("together", "Organic produce stored or transported with non-organic", "Keep organic produce apart in store and transport.", None, None),
        ("preservatives", "Synthetic preservatives, fumigants or storage aids used", "Do not use them.", None, None),
        ("bulk", "Bulk store not separate or not labelled", "Keep a separate, clearly labelled organic store.", None, None),
        ("packaging", "Packaging could contaminate the produce", "Use clean, food-safe packaging.", None, None),
        ("seal", "Packages not sealed against swapping", "Close packages so they can't be opened without breaking the seal.", None, None),
        ("inputs_apart", "Inputs and produce not stored apart", "Store inputs and produce apart, in time and space.", None, None),
    ]),
]
MAJOR_FROM = 7          # subjects 7-10 are major on the form


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _put(con: sqlite3.Connection, k: str, v: Any) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def _state(con: sqlite3.Connection, year: int) -> Dict[str, Any]:
    s = json.loads(_meta(con, "inspection:%d" % year) or "{}")
    for k in ("marks", "alerted", "plans"):
        s.setdefault(k, {})
    s.setdefault("signed", None)
    return s


def level(n: int, fault_level: Optional[str]) -> str:
    return fault_level or ("major" if n >= MAJOR_FROM else "minor")


# ------------------------------------------------------------------ what the records say
def _texts(con: sqlite3.Connection, a: str, b: str) -> List[Tuple[str, str, str]]:
    rows = [(at[:10], k, n or "") for at, k, n in con.execute(
        "SELECT at, kind, notes FROM events WHERE deleted_at IS NULL AND at >= ? AND at < ? AND notes IS NOT NULL "
        "AND kind NOT IN ('weather','observation','photo')", (a, b))]
    try:
        rows += [(at[:10], "journal", t or "") for at, t in con.execute(
            "SELECT at, text FROM journal WHERE deleted_at IS NULL AND kind IS NULL AND at >= ? AND at < ?", (a, b))]
    except sqlite3.OperationalError:
        pass
    try:
        rows += [(d, "bill", "%s %s %s" % (c or "", w or "", n or "")) for d, c, w, n in con.execute(
            "SELECT day, category, what, notes FROM expenses WHERE deleted_at IS NULL AND day >= ? AND day < ?", (a, b))]
    except sqlite3.OperationalError:
        pass
    return rows


def _find(rows: List[Tuple[str, str, str]], rx: str) -> List[str]:
    out = []
    for d, k, t in rows:
        m = re.search(rx, t, re.I)
        if m:
            i = m.start()
            out.append("%s (%s): “%s”" % (d, k, re.sub(r"\s+", " ", t[max(0, i - 40): i + 60]).strip()))
    return out


def _ha(con: sqlite3.Connection) -> Optional[float]:
    """The farm's area: the same figure as the Water page and the sustainability report (water.land_ha: as typed in,
    else the land records' total, else the land drawn on the map)."""
    from . import water as _water
    ha, _ = _water.land_ha(con)
    return round(ha, 3) if ha else None


def _ha_from(con: sqlite3.Connection) -> Optional[str]:
    from . import water as _water
    ha, src = _water.land_ha(con)
    return src if ha else None


def _auto(con: sqlite3.Connection, check: str, year: int, today: dt.date, read: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """(state, evidence) for one automatic check: ok, check (nothing either way) or fault. `read`: the year's records as
    the checks before it on the same page read them."""
    from . import certs as _certs
    a, b = "%d-01-01" % year, "%d-01-01" % (year + 1)
    read = {} if read is None else read
    if "rows" not in read:
        read["rows"] = _texts(con, a, b)
        # looking for a fault, the app's own to-dos ticked off don't count ("Stop burning...", "Keep the treated seed apart...")
        read["bad"] = [r for r in read["rows"] if not (r[1] == "work" and r[2].strip() in own_steps())]
    rows, bad = read["rows"], read["bad"]
    if check == "tree_kinds":
        n = _certs._farm_facts(con)["tree_kinds"]
        return ("ok", "%d kinds of tree growing on the farm map." % n) if n >= 5 else \
            ("fault" if n == 1 else "check", "Only %d kind(s) of tree recorded." % n)
    if check == "kinds":
        from . import counts as _c
        n = _c.plant_kinds(con, include_sensitive=True)
        return ("ok", "%d kinds of plant growing." % n) if n >= 3 else \
            ("fault" if n == 1 else "check", "Only %d kind(s) of plant recorded." % n)
    if check == "water_works":
        n = con.execute("SELECT count(*) FROM areas WHERE deleted_at IS NULL AND layer='water'").fetchone()[0] + \
            con.execute("SELECT count(*) FROM spots WHERE deleted_at IS NULL AND layer='tank'").fetchone()[0]
        hits = _find(rows, r"\b(trench|percolation|recharge|farm pond|rain ?water|check dam|swale)")
        return ("ok", "%d ponds, tanks or water areas on the map%s." % (n, "; " + hits[0] if hits else "")) if n or hits else \
            ("check", "No pond, tank, trench or rain-water work on the map or in the diary.")
    if check == "green_manure":
        hits = _find(_texts(con, "%d-01-01" % (year - 2), b), r"green ?manur|sun ?hemp|dhaincha|sesbania|cover crop|horse ?gram")
        return ("ok", hits[0]) if hits else ("check", "No green manuring in the diary in the last 3 years.")
    if check == "manure":
        hits = _find([r for r in rows if r[1] != "bill"], r"manure|compost|jeevamrut|jivamrut|panchagavya|vermi|slurry")
        if hits:
            return "ok", "%d manure or compost entries this year (latest %s)." % (len(hits), hits[-1][:10])
        kept = len([r for r in rows if r[1] != "bill"]) >= 10     # a diary is kept, and still no manure in it
        return ("fault" if kept and not (today.year == year and today.month < 7) else "check"), \
            "No manure or compost written in the diary this year."
    if check == "livestock":
        hits = _find([r for r in rows if r[1] != "bill"], r"\b(cows?|cattle|calf|calves|buffalo|goats?|hens?|chickens?|ducks?|sheep|our dung|own dung)\b")
        return ("ok", hits[-1]) if hits else ("check", "No animals written in the diary this year: say if the farm keeps any.")
    if check == "bought_dung":
        hits = _find([r for r in rows if r[1] == "bill"], r"cow ?dung|dung|gobar|cow urine|goat manure|poultry manure|farmyard")
        return ("fault", "Bought: " + "; ".join(hits[:2])) if hits else ("ok", "No dung or urine bought this year.")
    if check == "erosion_works":
        hits = _find(rows, r"mulch|bund|contour|trench|vetiver|terrace|cover crop|stone wall")
        return ("ok", hits[-1]) if hits else ("check", "No mulching, bunds or contour work written this year.")
    if check == "burning":
        hits = _find(bad, r"\bburn(t|ed|ing)?\b|set fire|fire to")
        return ("fault", "; ".join(hits[:2])) if hits else ("ok", "No burning written this year.")
    if check == "buffer":
        cert = next((c for c in _certs._certs(con) if c["std"] == "pgs-india"), None)
        mark = con.execute("SELECT status, evidence FROM cert_items WHERE cert_uid=? AND item_key='buffer' AND deleted_at IS NULL",
                           (cert["uid"],)).fetchone() if cert else None
        if mark and mark[0] == "done":
            return "ok", "Buffer zone marked done%s." % (": " + mark[1][:120] if mark[1] else "")
        if mark and mark[0] == "going":
            return "check", "Buffer-zone plan under way (Certifications › Protection from neighbours' sprays)."
        return "check", "No buffer zone recorded yet: mark it on Certifications, or plan one there."
    if check == "treated_seed":
        # "untreated seed" is what the inspector wants
        hits = _find(bad, r"(?<!un-)(?<!non-)(?<!not )\btreated seed|seed treat|thiram|captan|carbendazim")
        return ("fault", "; ".join(hits[:2])) if hits else ("ok", "No treated seed written this year.")
    if check == "gmo":
        hits = _find(bad, r"\bgmo\b|\bbt (cotton|brinjal)|genetically modified")
        return ("fault", "; ".join(hits[:2])) if hits else ("ok", "No GMO material written this year.")
    if check == "bought_manure":
        hits = _find([r for r in rows if r[1] == "bill"], r"compost|manure|vermi|bio ?fert|cake")
        return ("check", "Bought: %s. Keep the seller's details of what it contains." % "; ".join(hits[:2])) if hits else \
            ("ok", "No outside compost or manure bought this year.")
    if check in ("chem_fert", "chem_pest"):
        fert = ("fertiliser", "potash", "phosphate", "NPK", "DAP")
        if "flags" not in read:
            read["flags"] = _certs.flags(con, a)
        hits = [f for f in read["flags"] if f["at"] < b and
                (any(w.lower() in f["what"].lower() for w in fert) == (check == "chem_fert"))]
        return ("fault", "; ".join("%s: “%s” (%s)" % (h["at"], h["words"][:80], h["what"]) for h in hits[:3])) if hits else \
            ("ok", "Nothing prohibited written in the diary or bills this year.")
    if check == "cleaning":
        hits = _find(rows, r"clean(ed|ing)? (the )?(tools|store|sprayer|equipment|machine|floor|shed)|wash(ed)? (the )?(tools|sprayer|store)")
        return ("ok", hits[-1]) if hits else ("check", "No cleaning of tools or stores written this year.")
    return "check", ""


def year_status(con: sqlite3.Connection, year: Optional[int] = None, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """The checklist for a year: each subject's state, its faults (found by the records or marked), and its plan."""
    from . import tasks as _tasks
    today = today or dt.date.today()
    year = year or usual_year(con, today)
    st = _state(con, year)
    subjects = []
    read: Dict[str, Any] = {}
    for n, (key, title, faults) in enumerate(SUBJECTS, 1):
        mark = st["marks"].get(key) or {}
        items = []
        for fk, what, advice, lvl, check in faults:
            auto = _auto(con, check, year, today, read) if check else None
            found = fk in (mark.get("faults") or [])
            cleared = fk in (mark.get("cleared") or [])
            state = "fault" if found else ("ok" if cleared else (auto[0] if auto else None))
            items.append({"key": fk, "what": what, "advice": advice, "level": level(n, lvl), "auto": bool(check),
                          "state": state, "evidence": auto[1] if auto else None, "marked": found, "cleared": cleared})
        if mark.get("other"):
            items.append({"key": "other", "what": mark["other"], "advice": mark.get("notes") or "", "level": level(n, None),
                          "auto": False, "state": "fault", "evidence": None, "marked": True, "cleared": False})
        bad = [i for i in items if i["state"] == "fault"]
        if bad:
            state = "fault"
        elif mark.get("status") == "ok" or all(i["state"] == "ok" for i in items):
            state = "ok"                       # marked all fine, or every fault cleared (by the records or by you)
        elif any(i["state"] == "check" for i in items) or not any(i["auto"] for i in items):
            state = "check"
        else:
            state = "ok"
        plan = []
        for uid in st["plans"].get(key, []):
            try:
                t = _tasks.one(con, uid)
                plan.append({"uid": uid, "title": t["title"], "due": t["due"], "status": t["status"], "done_at": t["done_at"]})
            except Exception:  # noqa: BLE001 - a removed to-do
                pass
        plan.sort(key=lambda t: (t["status"] == "done", t["due"] or "9999"))
        subjects.append({"n": n, "key": key, "title": title, "state": state, "level": "major" if n >= MAJOR_FROM else "minor",
                         "items": items, "mark": mark, "plan": plan,
                         "worst": "major" if any(i["level"] == "major" for i in bad) else ("minor" if bad else None)})
    counts = {k: sum(1 for s in subjects if s["state"] == k) for k in ("ok", "check", "fault")}
    major = [s for s in subjects if s["worst"] == "major"]
    verdict = ("major" if major else "minor" if counts["fault"] else "ready" if not counts["check"] else "confirm")
    return {"year": year, "form": FORM, "subjects": subjects, "counts": counts, "verdict": verdict, "signed": st["signed"],
            "years": _years(con, today), "area_ha": _ha(con),
            "rule": "Faults under 1-6 are minor: PGS Green status can be reduced. Faults under 7-10 are major: no certificate is issued."}


def usual_year(con: sqlite3.Connection, today: Optional[dt.date] = None) -> int:
    """The year to open on: this one, but in January the year just finished, when the farm kept records in it (a year a
    few days old has nothing to judge, and the inspector asks for the one before)."""
    today = today or dt.date.today()
    return today.year - 1 if today.month == 1 and today.year - 1 in _years(con, today) else today.year


def _years(con: sqlite3.Connection, today: dt.date) -> List[int]:
    ys = {today.year}
    for (k,) in con.execute("SELECT key FROM farm_meta WHERE key LIKE 'inspection:%'"):
        try:
            ys.add(int(k.split(":")[1]))
        except ValueError:
            pass
    first = con.execute("SELECT min(at) FROM events WHERE deleted_at IS NULL AND kind NOT IN ('weather','observation')").fetchone()[0]
    if first:
        ys.update(range(max(int(first[:4]), today.year - 6), today.year + 1))
    return sorted(ys, reverse=True)


# ------------------------------------------------------------------ the farmer's (or inspector's) marks
def mark(con: sqlite3.Connection, body: Dict[str, Any], today: Optional[dt.date] = None) -> Dict[str, Any]:
    """{year, subject, fault?, found: true|false|null} marks one fault found / not a fault / back to the records;
    {year, subject, status: "ok"|null} marks the whole subject fine; {year, subject, other, notes} adds another fault."""
    today = today or dt.date.today()
    year = int(body.get("year") or today.year)
    key = body["subject"]
    subj = next((s for s in SUBJECTS if s[0] == key), None)
    if not subj:
        raise KeyError("no such subject")
    st = _state(con, year)
    m = st["marks"].setdefault(key, {})
    m.setdefault("faults", [])
    m.setdefault("cleared", [])
    if "fault" in body:
        fk = body["fault"]
        if fk not in [f[0] for f in subj[2]]:
            raise KeyError("no such fault")
        m["faults"] = [x for x in m["faults"] if x != fk]
        m["cleared"] = [x for x in m["cleared"] if x != fk]
        if body.get("found") is True:
            m["faults"].append(fk)
        elif body.get("found") is False:
            m["cleared"].append(fk)
    if "status" in body:
        m["status"] = body["status"] if body["status"] == "ok" else None
    if "other" in body:
        m["other"] = (str(body.get("other") or "").strip()[:300]) or None
    if "notes" in body:
        m["notes"] = (str(body.get("notes") or "").strip()[:600]) or None
    m.update(by=body.get("by") or "farmer", on=today.isoformat())
    _put(con, "inspection:%d" % year, st)
    con.commit()
    watch(con, today)
    return year_status(con, year, today)


def sign(con: sqlite3.Connection, body: Dict[str, Any], today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Record that the inspector signed the year's diary: {year, inspector, org, on, result, notes}."""
    from . import certs as _certs
    today = today or dt.date.today()
    year = int(body.get("year") or today.year)
    st = _state(con, year)
    cert = next((c for c in _certs._certs(con) if c["std"] == "pgs-india"), None)
    item = con.execute("SELECT status, evidence FROM cert_items WHERE cert_uid=? AND item_key='appraisal' AND deleted_at IS NULL",
                       (cert["uid"],)).fetchone() if cert else None
    ours = bool(item and (item[1] or "").startswith("%d diary signed by " % year))
    if body.get("clear"):
        # the certification step the signature ticked goes back to how it was before
        if ours:
            was = (st["signed"] or {}).get("before") or {}
            _certs.mark(con, {"cert": cert["uid"], "key": "appraisal", "status": was.get("status") or "todo",
                              "evidence": was.get("evidence")})
        st["signed"] = None
    else:
        who = str(body.get("inspector") or "").strip()[:120]
        if not who:
            raise ValueError("say who signed it")
        on = str(body.get("on") or today.isoformat())[:10]
        dt.date.fromisoformat(on)
        st["signed"] = {"inspector": who, "org": str(body.get("org") or "").strip()[:160] or None, "on": on,
                        "result": body.get("result") if body.get("result") in ("pass", "minor", "major") else None,
                        "notes": str(body.get("notes") or "").strip()[:800] or None,
                        "before": (st["signed"] or {}).get("before") if ours else
                        {"status": item[0], "evidence": item[1]} if item else None}
        if cert:
            _certs.mark(con, {"cert": cert["uid"], "key": "appraisal", "status": "done",
                              "evidence": "%d diary signed by %s%s on %s" % (year, who, " (%s)" % st["signed"]["org"] if st["signed"]["org"] else "", on)})
    _put(con, "inspection:%d" % year, st)
    con.commit()
    return year_status(con, year, today)


# ------------------------------------------------------------------ going out of compliance: alert and plan
FIX_STEPS: Dict[str, List[Tuple[str, int]]] = {
    "habitat.no_diversity": [("Choose at least 5 native trees and shrubs for the borders and gaps", 7), ("Plant them when the rains start", 0)],
    "habitat.no_rainwater": [("Mark a pit or contour trench where run-off collects", 7), ("Dig it before the rains", -14)],
    "diversity.monocrop": [("Choose 2-3 crops to grow with the main crop", 7), ("Sow them with the next rains", 0)],
    "diversity.no_manure": [("Make a batch of compost or jeevamrutha", 7), ("Apply it around the plants and write it in the diary", 21)],
    "diversity.no_green_manure": [("Sow a green manure (sunhemp, cowpea or horse gram)", 0), ("Turn it in before it flowers", 50)],
    "livestock.off_farm": [("Write where the outside dung or urine came from and keep the bill", 3), ("Plan to keep your own animals or a neighbour's organic herd", 30)],
    "soil.burning": [("Stop burning: chop and drop or compost the residue", 1), ("Write what was done with the residue", 7)],
    "soil.erosion": [("Mulch bare soil and lay stones or vetiver across slopes", 14)],
    "contamination.buffer": [("Open Certifications › Protection from neighbours' sprays and choose a buffer plan", 3)],
    "fertility.chemical_fert": [("Stop using it; keep the bag or label as a record", 1), ("Write where, when and how much was used", 3),
                                ("Tell the group or inspector before the appraisal", 14), ("Keep that area's produce apart and don't sell it as organic", 14)],
    "pests.chemical": [("Stop using it; keep the label as a record", 1), ("Write where, when and how much was used", 3),
                       ("Tell the group or inspector before the appraisal", 14), ("Switch to allowed methods (neem, traps, botanicals)", 14)],
    "seeds.treated": [("Keep the treated seed apart and don't sow it", 1), ("Find untreated or organic seed for the next sowing", 21)],
    "fertility.offfarm_unverified": [("Ask the seller what the compost or manure is made of and keep their note", 7)],
    "cleaning.tools": [("Clean tools, sprayers and the store, and write it in the diary", 7)],
}


def _fix_steps(subject: str, fault: Dict[str, Any]) -> List[Tuple[str, int]]:
    return FIX_STEPS.get("%s.%s" % (subject, fault["key"])) or [
        (fault["advice"].rstrip("."), 14), ("Write in the diary what was done about: %s" % fault["what"].lower(), 30)]


@functools.lru_cache(maxsize=1)
def own_steps() -> frozenset:
    """Every to-do title the app itself writes to put a fault right."""
    return frozenset(title for key, _t, faults in SUBJECTS for fk, what, advice, _l, _c in faults
                     for title, _d in _fix_steps(key, {"key": fk, "what": what, "advice": advice}))


def watch(con: sqlite3.Connection, today: Optional[dt.date] = None) -> List[Dict[str, Any]]:
    """Look at this year's checklist; for each fault not yet handled, make a plan (to-dos) and an alert. Returns new alerts."""
    from . import tasks as _tasks
    today = today or dt.date.today()
    year = today.year
    ys = year_status(con, year, today)
    st = _state(con, year)
    alerts = json.loads(_meta(con, "inspection_alerts") or "[]")
    new = []
    lists = {l["name"]: l["uid"] for l in _tasks.lists(con)}
    list_uid = lists.get("Certification") or next(l["uid"] for l in _tasks.save_list(con, {"name": "Certification"}) if l["name"] == "Certification")
    for s in ys["subjects"]:
        done = set(st["alerted"].get(s["key"], []))
        fresh = [i for i in s["items"] if i["state"] == "fault" and i["key"] not in done]
        for f in fresh:
            for title, days in _fix_steps(s["key"], f):
                due = today + dt.timedelta(days=max(days, 1))
                if days <= 0:
                    try:
                        from .certplan import rains_start
                        due = max(today + dt.timedelta(days=1), rains_start(con, today) + dt.timedelta(days=days))
                    except Exception:  # noqa: BLE001
                        pass
                t = _tasks.add(con, {"title": title, "due": due.isoformat(), "list_uid": list_uid, "source": "system",
                                     "priority": 3 if f["level"] == "major" else 2,
                                     "reason": "Inspection checklist %d. %s: %s (%s fault)" % (s["n"], s["title"], f["what"], f["level"]),
                                     "notes": "From %s. Advice on the form: %s" % (FORM, f["advice"])})
                con.execute("UPDATE tasks SET attrs=? WHERE uid=?", (json.dumps(dict(t["attrs"], inspection={"year": year, "subject": s["key"], "fault": f["key"]})), t["uid"]))
                st["plans"].setdefault(s["key"], []).append(t["uid"])
            done.add(f["key"])
        if fresh:
            st["alerted"][s["key"]] = sorted(done)
            a = {"year": year, "subject": s["key"], "n": s["n"], "title": s["title"], "faults": [f["what"] for f in fresh],
                 "level": "major" if any(f["level"] == "major" for f in fresh) else "minor", "seen_on": today.isoformat(), "state": "new",
                 "evidence": [f["evidence"] for f in fresh if f["evidence"]]}
            alerts.append(a)
            new.append(a)
    if new:
        _put(con, "inspection:%d" % year, st)
        _put(con, "inspection_alerts", alerts[-200:])
        con.commit()
    return new


def alerts(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    return [dict(a, i=i) for i, a in enumerate(json.loads(_meta(con, "inspection_alerts") or "[]"))][::-1]


def seen(con: sqlite3.Connection, i: int) -> List[Dict[str, Any]]:
    a = json.loads(_meta(con, "inspection_alerts") or "[]")
    if not 0 <= i < len(a):
        raise KeyError("no such alert")
    a[i]["state"] = "seen"
    _put(con, "inspection_alerts", a)
    con.commit()
    return alerts(con)


# ------------------------------------------------------------------ the year's diary, for the inspector to sign
WORK_KINDS = ("planted", "input_applied", "compost_made", "mulched", "pruned", "weeded", "watered", "harvest", "pest",
              "disease", "maintenance", "work", "soil_test", "died")
KIND_WORDS = {"planted": "Planting", "input_applied": "Input applied", "compost_made": "Compost made", "mulched": "Mulching",
              "pruned": "Pruning", "weeded": "Weeding", "watered": "Watering", "harvest": "Harvest", "pest": "Pest seen",
              "disease": "Disease seen", "maintenance": "Upkeep", "work": "Work", "soil_test": "Soil test", "died": "Plant lost"}


def diary(con: sqlite3.Connection, year: int, today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Everything the yearly diary page shows: farm, certification, month-by-month work, inputs, planting material,
    harvests, the checklist and the signature blocks' details. No land papers, people's details or money amounts."""
    from . import certs as _certs, connector as _connector
    today = today or dt.date.today()
    a, b = "%d-01-01" % year, "%d-01-01" % (year + 1)
    cert = next((c for c in _certs._certs(con) if c["std"] == "pgs-india"), None) or \
        next((c for c in _certs._certs(con) if c["std"] == "npop"), None)
    from . import counts as _c
    tz = _c.tz_minutes(con)
    names = {u: n for u, n in con.execute("SELECT uid, COALESCE(name, layer) FROM areas WHERE deleted_at IS NULL")}
    sp = {}
    # a kind marked sensitive is never named in a paper that leaves the farm: its work shows as "a plant"
    for pu, name, hidden in con.execute("SELECT p.uid, COALESCE(s.common_name, s.scientific_name), COALESCE(s.sensitive, 0) "
                                        "FROM plantings p JOIN species s ON s.uid=p.species_uid"):
        sp[pu] = "a plant" if hidden else name
    # The year's work, on the farm's own days. Plantings come from the plant rows below, not from planting moments
    # (one plant can have several); moments of plants deleted as a mistake never count.
    day = _c.local_day_sql("e.at", tz)
    entries = []
    for at, kind, subj_type, subj, q, unit, notes in con.execute(
            "SELECT at, kind, subject_type, subject_uid, quantity, unit, notes FROM events e WHERE %s "
            "AND at >= ? AND at < ? AND %s BETWEEN ? AND ? AND kind IN (%s) ORDER BY at"
            % (_c.live_event_sql("e"), day, ",".join("?" * len(WORK_KINDS))),
            ("%d-12-31" % (year - 1), "%d-01-02" % (year + 1), a, "%d-12-31" % year) + WORK_KINDS):
        if kind == "planted":
            continue
        first = ((notes or "").strip().splitlines() or [""])[0][:140]
        where = names.get(subj) if subj_type == "area" else (sp.get(subj) if subj_type == "planting" else None)
        entries.append({"on": _c.local_day(at, tz), "kind": kind, "what": KIND_WORDS.get(kind, kind), "notes": first,
                        "where": where, "qty": ("%g %s" % (q, unit or "")).strip() if q is not None else None})
    # Plantings: one line per kind of plant and day, each row counting its plants (counts.py's rule).
    planted: Dict[Tuple[str, str], int] = {}
    material: Dict[str, int] = {}
    for on, name, n in con.execute(
            "SELECT p.planted_on, %s, COALESCE(p.count, 1) FROM plantings p LEFT JOIN species sp ON sp.uid=p.species_uid "
            "WHERE p.deleted_at IS NULL AND p.status != 'planned' AND p.planted_on >= ? AND p.planted_on < ? "
            "AND COALESCE(sp.sensitive, 0)=0 ORDER BY p.planted_on" % _c.kind_name_sql(), (a, b)):
        planted[(str(on)[:10], name)] = planted.get((str(on)[:10], name), 0) + int(n)
        material[name] = material.get(name, 0) + int(n)
    material = dict(sorted(material.items(), key=lambda kv: (-kv[1], kv[0])))
    rest = list(entries)
    for (on, what), n in planted.items():
        rest.append({"on": on, "kind": "planted", "what": "Planting", "notes": "%d %s" % (n, what), "where": None, "qty": None})
    # Harvests: the harvest register's lots (shared lots once each), and harvests written as moments before it.
    lots = []
    for code, d, crop, kg, cnt, fate, notes in con.execute(
            "SELECT code, day, crop, weight_kg, count, fate, notes FROM harvest_lots WHERE deleted_at IS NULL "
            "AND day >= ? AND day < ? ORDER BY day", (a, b)):
        qty = "%g kg" % kg if kg else "%d pcs" % cnt if cnt else None
        lots.append({"on": d, "kind": "harvest", "what": "Harvest", "where": crop,
                     "notes": " · ".join(x for x in (code, (fate or "").capitalize(), (notes or "").strip()[:100]) if x),
                     "qty": qty, "sold": qty if fate == "sold" else None})
    rest += lots
    rest.sort(key=lambda e: e["on"])
    months: Dict[str, List[Dict[str, Any]]] = {}
    for e in rest:
        months.setdefault(e["on"][:7], []).append(e)
    inputs = [e for e in rest if e["kind"] in ("input_applied", "compost_made")]
    bought = []
    try:
        bought = [{"on": d, "what": w or c, "category": c, "supplier": s, "qty": ("%g %s" % (q, u or "")).strip() if q else None, "organic": o}
                  for d, c, w, s, q, u, o in con.execute(
                      "SELECT day, category, what, supplier, quantity, unit, organic FROM expenses WHERE deleted_at IS NULL AND day >= ? AND day < ? "
                      "AND kind='expense' AND (lower(category) LIKE '%seed%' OR lower(category) LIKE '%plant%' OR lower(category) LIKE '%fert%' "
                      "OR lower(category) LIKE '%spray%' OR lower(category) LIKE '%pest%' OR lower(category) LIKE '%manure%' OR lower(category) LIKE '%compost%') "
                      "ORDER BY day", (a, b))]
    except sqlite3.OperationalError:
        pass
    harvests = [e for e in rest if e["kind"] == "harvest"]
    try:
        sold = [{"on": d, "what": w, "qty": ("%g %s" % (q, u or "")).strip() if q else None}
                for d, w, q, u in con.execute("SELECT day, what, quantity, unit FROM expenses WHERE deleted_at IS NULL AND kind='sale' "
                                              "AND day >= ? AND day < ? ORDER BY day", (a, b))]
    except sqlite3.OperationalError:
        sold = []
    alive = _c.living_plants(con)
    kinds = _c.plant_kinds(con)
    kg = round(sum(float(x.split()[0]) for x in (l["qty"] for l in lots) if x and x.endswith(" kg")), 2)
    # nor is it named in the words of a note, a harvest, a bill or the checklist
    return _connector.hide_kinds(con)({"year": year, "made_on": today.isoformat(), "cert": {k: cert[k] for k in ("name", "body", "number", "status", "certified_on", "expires_on", "scope")} if cert else None,
            "area_ha": _ha(con), "area_from": _ha_from(con), "alive": alive, "kinds": kinds, "harvest_kg": kg,
            "months": [{"month": m, "entries": es} for m, es in sorted(months.items())],
            "entries": len(rest), "inputs": inputs, "bought": bought, "material": [{"what": k, "n": v} for k, v in material.items()],
            "harvests": harvests, "sold": sold, "checklist": year_status(con, year, today),
            "flags": [f for f in _certs.flags(con, a) if f["at"] < b][:20]})
