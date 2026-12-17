"""Certifications: each standard's requirements as data, checked against the farm's own records where they can be.

The rules are explicit data with their source and the date they were checked (never guessed by an AI). Each item is:
- auto: the farm file answers it (conversion months, layers of shade, kinds of tree, inputs written in the journal),
- manual: the farmer marks it done and can attach proof (a signed pledge, a buffer-zone map, a peer appraisal).
The farmer's own mark (cert_items) always wins over an automatic answer.

"On track": every input written in the journal or imported (input_applied, pest, disease, work) is checked against
words for inputs that organic standards do not allow. A hit is listed with its date and words, as a question, never
a verdict: "urea" in a note may be about a neighbour.

Wording: "towards", "looks like", never "meets" or "certified" unless the certifications table says certified.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from . import ids as _ids

CHECKED = "2026-12-09"
SOURCES = {
    "pgs": [("PGS-India guidelines (revised), NCOF", "https://pgsindia-ncof.gov.in/uploads/operational_manuals/165217720544Revised_PGS_India_Guidlines.pdf"),
            ("PGS-India FAQ", "https://pgsindia-ncof.gov.in/faqs")],
    "npop": [("NPOP standards, 8th edition (2024), APEDA", "https://npop.apeda.gov.in/sites/default/files/2024-10/NPOP_Eight_Edition_2024.pdf")],
    "bf": [("Bird Friendly farm criteria, Smithsonian Migratory Bird Center", "https://nationalzoo.si.edu/migratory-birds/bird-friendly-coffee-criteria")],
}

# Inputs organic standards do not allow (words as farmers write them). Allowed ones (neem, compost, jeevamrutha,
# panchagavya, Bordeaux in limits) are not listed.
PROHIBITED = [
    ("urea", "synthetic nitrogen fertiliser"), ("dap", "synthetic fertiliser (DAP)"), ("diammonium", "synthetic fertiliser"),
    ("npk", "synthetic NPK fertiliser"), ("17:17:17", "synthetic NPK fertiliser"), ("19:19:19", "synthetic NPK fertiliser"),
    ("muriate of potash", "synthetic potash"), ("mop", "synthetic potash (MOP)"), ("super phosphate", "synthetic phosphate"),
    ("superphosphate", "synthetic phosphate"), ("ammonium sulphate", "synthetic fertiliser"), ("ammonium nitrate", "synthetic fertiliser"),
    ("glyphosate", "herbicide"), ("roundup", "herbicide (glyphosate)"), ("paraquat", "herbicide"), ("2,4-d", "herbicide"),
    ("weedicide", "herbicide"), ("herbicide", "herbicide"), ("chlorpyrifos", "synthetic insecticide"),
    ("monocrotophos", "synthetic insecticide"), ("imidacloprid", "synthetic insecticide"), ("carbofuran", "synthetic insecticide"),
    ("cypermethrin", "synthetic insecticide"), ("quinalphos", "synthetic insecticide"), ("mancozeb", "synthetic fungicide"),
    ("carbendazim", "synthetic fungicide"), ("chemical fertiliser", "synthetic fertiliser"), ("chemical fertilizer", "synthetic fertiliser"),
    ("chemical spray", "synthetic pesticide"),
]
_WHOLE = r"(?<![a-z0-9])(?:%s)(?![a-z0-9])"
_ANY_PROHIBITED = re.compile(_WHOLE % "|".join(re.escape(w) for w, _ in PROHIBITED))


@functools.lru_cache(maxsize=4096)
def not_allowed(text: str) -> Optional[Tuple[str, str]]:
    """The first of PROHIBITED written as a whole word in the text, and what it is. One search for them all first: few
    texts have any, and a farm has tens of thousands. The answer hangs on the text alone, so it can be remembered."""
    low = " %s " % text.lower()
    if not _ANY_PROHIBITED.search(low):
        return None
    return next((word, what) for word, what in PROHIBITED if re.search(_WHOLE % re.escape(word), low))


INPUT_KINDS = ("input_applied", "pest", "disease", "work", "maintenance", "observation", "compost_made")

# Each item: key, what, proof (what a certifier looks for), how ("auto" or "manual"), source key.
STANDARDS: Dict[str, Dict[str, Any]] = {
    "pgs-india": {
        "title": "PGS-India Organic", "short": "PGS-India", "source": "pgs",
        "about": "A group guarantee: local farmers check each other's farms. Produce is 'PGS-India Green' while "
                 "converting and 'PGS-India Organic' after.",
        "items": [
            ("group", "Member of a local group of at least 5 farmers from the same or nearby villages", "Group registration with the Regional Council", "manual"),
            ("pledge", "Farmer's pledge and registration form signed", "The signed form", "manual"),
            ("conversion", "Conversion: 36 months for perennials, 24 for annual crops (the Regional Council can shorten it)", "Start date and the farm diary since", "auto"),
            ("inputs", "No synthetic fertilisers, pesticides or herbicides", "Input records with no prohibited inputs", "auto"),
            ("diary", "A farm diary of inputs, work and harvests", "Entries every month", "auto"),
            ("map", "A farm map with plots and what grows in each", "The farm map", "auto"),
            ("appraisal", "Peer appraisal visit by group members", "The appraisal sheet, signed", "manual"),
            ("buffer", "Protection from neighbours' sprays (border plants, distance)", "A note or map of the border", "manual"),
        ]},
    "npop": {
        "title": "NPOP Organic (India)", "short": "NPOP", "source": "npop",
        "about": "Third-party organic certification by an accredited certification body, needed for 'India Organic' "
                 "and for export.",
        "items": [
            ("body", "An accredited certification body chosen and applied to", "Application and contract", "manual"),
            ("conversion", "Conversion: at least 3 years for perennials (first harvest), 2 years for annual crops", "Start date and records since", "auto"),
            ("pgs_credit", "Three years under PGS just before applying can count towards conversion", "PGS certificates for those years", "auto"),
            ("inputs", "No prohibited inputs", "Input records", "auto"),
            ("buffer", "An adequate buffer zone against conventional neighbours; nothing from it sold as organic", "Buffer-zone map", "manual"),
            ("diary", "Records of inputs, work, harvests and sales", "The farm diary", "auto"),
            ("map", "A farm map with fields and buffer zones", "The farm map", "auto"),
            ("label", "Nothing sold as organic, or with the India Organic logo, during conversion", "Sales records", "manual"),
        ]},
    "bird-friendly": {
        "title": "Smithsonian Bird Friendly coffee", "short": "Bird Friendly", "source": "bf",
        "about": "Shade-grown coffee under a tall, mixed, layered native canopy. The farm must be certified organic first.",
        "items": [
            ("organic", "Certified organic first", "An organic certificate", "auto"),
            ("woody", "At least 10 woody species besides the main shade tree, spread through the coffee", "Tree survey", "auto"),
            ("strata", "Layers of shade: preferably three", "Tree survey by height", "auto"),
            ("height", "Main canopy at least 12 m tall", "Tree heights", "auto"),
            ("cover", "At least 40% foliage cover, measured in the dry season after pruning", "Shade measurement (densiometer or photos)", "manual"),
        ]},
    "apiculture": {
        "title": "Organic beekeeping", "short": "Bees", "source": "npop",
        "about": "Bees kept to organic rules. The detailed checklist is not filled in yet: its rules have not been "
                 "checked against the standard.",
        "items": [
            ("forage", "Bees forage mainly on organic or wild land around the hives", "Map of hives and the land around", "manual"),
            ("hives", "Hives of natural materials; no synthetic treatments", "Hive records", "manual"),
        ]},
}
MATCH = [("apiculture", ("apicult", "beekeep", "bees")), ("bird-friendly", ("bird",)), ("npop", ("npop",)), ("pgs-india", ("pgs",))]


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _months(a: str, b: dt.date) -> int:
    d = dt.date.fromisoformat(a[:10])
    return (b.year - d.year) * 12 + b.month - d.month - (1 if b.day < d.day else 0)


def _say(day: str) -> str:
    """"2021-06-01" as people write it: "1 June 2021"."""
    d = dt.date.fromisoformat(day[:10])
    return "%d %s" % (d.day, d.strftime("%B %Y"))


def _add_months(a: str, n: int) -> str:
    d = dt.date.fromisoformat(a[:10])
    y, m = divmod(d.month - 1 + n, 12)
    return dt.date(d.year + y, m + 1, min(d.day, 28)).isoformat()


def flags(con: sqlite3.Connection, since: str = "") -> List[Dict[str, Any]]:
    """Inputs in the farm's records that organic standards do not allow: a question for the farmer, never a verdict."""
    out = []
    where = ("FROM events WHERE deleted_at IS NULL AND notes IS NOT NULL AND at >= ? AND kind IN (%s)"
             % ",".join("?" * len(INPUT_KINDS)))
    # each different note once: the birds heard alone are hundreds of thousands of rows with the same few words
    asked = [t for (t,) in con.execute("SELECT DISTINCT notes " + where, (since,) + INPUT_KINDS) if not_allowed(t)]
    rows = [tuple(r) for r in con.execute("SELECT uid, at, kind, notes %s AND notes IN (SELECT value FROM json_each(?))" % where,
                                          (since,) + INPUT_KINDS + (json.dumps(asked),))] if asked else []
    try:
        rows += [(u, a, "journal", t) for u, a, t in con.execute(
            "SELECT uid, at, text FROM journal WHERE deleted_at IS NULL AND kind IS NULL AND at >= ?", (since,))]
    except sqlite3.OperationalError:
        pass
    from .inspection import own_steps
    own = own_steps()     # the app's own to-dos, ticked off: "what was done about: chemical fertiliser" is the cure
    for uid, at, kind, text in rows:
        if kind == "work" and (text or "").strip() in own:
            continue
        hit = not_allowed(text or "")
        if hit:
            i = (" %s " % text.lower()).find(hit[0])
            out.append({"uid": uid, "at": at[:10], "kind": kind, "word": hit[0], "what": hit[1],
                        "words": text[max(0, i - 60): i + 60].strip()})
    return sorted(out, key=lambda f: f["at"], reverse=True)


def _live(alias: str) -> str:
    from .counts import live_event_sql
    return live_event_sql(alias)


def _farm_facts(con: sqlite3.Connection) -> Dict[str, Any]:
    trees = con.execute(
        "SELECT count(DISTINCT COALESCE(lower(NULLIF(trim(s.scientific_name), '')), s.uid)) FROM plantings p "
        "JOIN species s ON s.uid=p.species_uid "
        "WHERE p.status='alive' AND p.deleted_at IS NULL AND (s.canopy_layer IN ('Canopy','Sub-canopy','Emergent') "
        "OR lower(COALESCE(s.growth_form,'')) LIKE '%tree%')").fetchone()[0]
    layers = [r[0] for r in con.execute(
        "SELECT DISTINCT s.canopy_layer FROM plantings p JOIN species s ON s.uid=p.species_uid WHERE p.status='alive' "
        "AND p.deleted_at IS NULL AND s.canopy_layer IN ('Emergent','Canopy','Sub-canopy','Understory','Shrub')")]
    heights = [r[0] for r in con.execute(
        "SELECT CAST(json_extract(e.attrs,'$.height_m') AS REAL) FROM events e JOIN plantings p ON p.uid=e.subject_uid "
        "WHERE e.kind='measured' AND e.deleted_at IS NULL AND p.status='alive' AND p.deleted_at IS NULL "
        "AND json_extract(e.attrs,'$.height_m') IS NOT NULL") if r[0] is not None]
    areas = con.execute("SELECT count(*) FROM areas WHERE deleted_at IS NULL AND geom IS NOT NULL").fetchone()[0]
    months = [r[0] for r in con.execute(
        "SELECT DISTINCT substr(at,1,7) FROM events e WHERE %s AND origin IN ('manual','import') "
        "AND kind NOT IN ('observation','photo','weather') AND at >= ?" % _live("e"),
        ((dt.date.today() - dt.timedelta(days=365)).isoformat(),))]
    return {"tree_kinds": trees, "layers": layers, "tallest_m": max(heights) if heights else None, "areas": areas,
            "diary_months": len(months)}


def _auto(std: str, key: str, cert: Dict[str, Any], facts: Dict[str, Any], hits: List[Dict[str, Any]],
          certs: List[Dict[str, Any]], today: dt.date) -> Dict[str, Any]:
    start = cert.get("organic_since") or cert.get("applied_on")
    if key == "conversion":
        # With no start date typed in, conversion counts from the scope certificate's issue date.
        start = start or cert.get("certified_on")
        if not start:
            return {"status": "todo", "says": "Set the date organic management started to count the months."}
        whence = "organic since" if cert.get("organic_since") else "applied" if cert.get("applied_on") else "the scope certificate of"
        need = 36
        done = max(0, _months(start, today))
        due = _add_months(start, need)
        annual = _add_months(start, 24)
        return {"status": "done" if done >= need else "going",
                "says": "%d of %d months since %s %s. Perennials complete %s; annual crops %s (the Regional Council can "
                        "shorten it). Change the start under Dates and status." % (
                            min(done, need), need, whence, _say(start), _say(due), _say(annual)),
                "progress": min(1, done / need), "due": due, "start": start[:10]}
    if key == "inputs":
        recent = [h for h in hits if not start or h["at"] >= start[:10]]
        if recent:
            return {"status": "warn", "says": "%d note%s mention%s an input organic rules do not allow. Check them below." % (
                len(recent), "" if len(recent) == 1 else "s", "s" if len(recent) == 1 else "")}
        return {"status": "done", "says": "No prohibited inputs in the farm's records%s." % (" since %s" % _say(start) if start else "")}
    if key == "diary":
        m = facts["diary_months"]
        return {"status": "done" if m >= 10 else "going" if m else "todo",
                "says": "Work written down in %d of the last 12 months." % m, "progress": m / 12}
    if key == "map":
        return {"status": "done" if facts["areas"] else "todo", "says": "%d mapped areas on the farm map." % facts["areas"]}
    if key == "pgs_credit":
        pgs = next((c for c in certs if c["std"] == "pgs-india"), None)
        got = pgs and (pgs.get("status") or "").lower() == "certified" and pgs.get("certified_on")
        if got:
            yrs = _months(pgs["certified_on"], today) / 12
            return {"status": "done" if yrs >= 3 else "going", "says": "PGS certified for %.1f years (3 needed)." % yrs,
                    "progress": min(1, yrs / 3)}
        return {"status": "info", "says": "Not yet: PGS-India must be certified first; after three years it can shorten NPOP conversion."}
    if key == "organic":
        org = [c for c in certs if c["std"] in ("pgs-india", "npop") and (c.get("status") or "").lower() == "certified"]
        return {"status": "done" if org else "todo", "says": "Certified: %s." % ", ".join(c["name"] for c in org) if org
                else "Not yet: organic certification comes first."}
    if key == "woody":
        n = facts["tree_kinds"]
        return {"status": "done" if n >= 11 else "going", "says": "%d kinds of tree on the farm map (whole farm, not only the coffee)." % n,
                "progress": min(1, n / 11)}
    if key == "strata":
        n = len(facts["layers"])
        return {"status": "done" if n >= 3 else "going", "says": "Layers with plants: %s." % (", ".join(facts["layers"]) or "none recorded"),
                "progress": min(1, n / 3)}
    if key == "height":
        t = facts["tallest_m"]
        if t is None:
            return {"status": "todo", "says": "No tree heights recorded yet. Measure the tallest shade trees."}
        return {"status": "done" if t >= 12 else "going",
                "says": "Tallest measured tree: %.0f m. Measure again as the canopy grows." % t, "progress": min(1, t / 12)}
    return {"status": "todo", "says": ""}


def _certs(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    out = []
    for uid, standard, name, scope, status, applied, certified, expires, body, number, notes in con.execute(
            "SELECT uid, standard, name, scope, status, applied_on, certified_on, expires_on, body, number, notes "
            "FROM certifications WHERE deleted_at IS NULL"):
        low = ("%s %s" % (standard, name)).lower()
        std = next((k for k, words in MATCH if any(w in low for w in words)), None)
        meta = json.loads(con.execute("SELECT value FROM farm_meta WHERE key=?", ("cert:" + uid,)).fetchone()[0]
                          if con.execute("SELECT 1 FROM farm_meta WHERE key=?", ("cert:" + uid,)).fetchone() else "{}")
        out.append({"uid": uid, "std": std, "name": name, "scope": scope, "status": status, "applied_on": applied,
                    "certified_on": certified, "expires_on": expires, "body": body, "number": number, "notes": notes,
                    "organic_since": meta.get("organic_since")})
    return out


def overview(con: sqlite3.Connection, today: Optional[str] = None) -> Dict[str, Any]:
    day = dt.date.fromisoformat(today) if today else dt.date.today()
    certs = _certs(con)
    facts = _farm_facts(con)
    hits = flags(con)
    marks = {(r[0], r[1]): {"status": r[2], "evidence": r[3], "notes": r[4], "checked_on": r[5]} for r in con.execute(
        "SELECT cert_uid, item_key, status, evidence, notes, checked_on FROM cert_items WHERE deleted_at IS NULL")}
    out, due = [], []
    for c in certs:
        std = STANDARDS.get(c["std"] or "")
        items = []
        for key, what, proof, how in (std or {}).get("items", []):
            auto = _auto(c["std"], key, c, facts, hits, certs, day) if how == "auto" else {"status": "todo", "says": ""}
            mark = marks.get((c["uid"], key))
            it = {"key": key, "what": what, "proof": proof, "how": how, **auto}
            if mark and mark["status"] != "auto":
                it.update(status=mark["status"], mine=True, evidence=mark["evidence"], notes=mark["notes"], checked_on=mark["checked_on"])
            items.append(it)
            if it.get("due") and it["status"] not in ("done", "na"):     # nothing due once it's done or not needed
                due.append({"cert": c["name"], "what": "Conversion complete", "on": it["due"]})
        if c.get("expires_on"):
            due.append({"cert": c["name"], "what": "Certificate renewal", "on": c["expires_on"][:10]})
        done = sum(1 for i in items if i["status"] == "done")
        out.append(dict(c, title=(std or {}).get("title", c["name"]), about=(std or {}).get("about"),
                        sources=[{"title": t, "url": u} for t, u in SOURCES.get((std or {}).get("source", ""), [])],
                        checked=CHECKED, items=items, done=done, total=sum(1 for i in items if i["status"] != "na")))
    designer = json.loads((con.execute("SELECT value FROM farm_meta WHERE key='designer'").fetchone() or ['{"pdc": false}'])[0])
    return {"certs": out, "flags": hits[:50], "due": sorted(due, key=lambda d: d["on"]), "designer": designer, "facts": facts}


def mark(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    """The farmer's own mark on an item: done, todo, going or auto (let the farm's records answer again). Notes and
    evidence change only when they are given: marking a step never throws away what was written about it."""
    cert, key, status = str(body.get("cert") or ""), str(body.get("key") or ""), str(body.get("status") or "")
    if status not in ("done", "todo", "going", "auto", "na"):
        raise ValueError("status is done, going, todo, na or auto")
    if not con.execute("SELECT 1 FROM certifications WHERE uid=? AND deleted_at IS NULL", (cert,)).fetchone():
        raise ValueError("no such certification")
    now = _now()
    row = con.execute("SELECT uid, evidence, notes FROM cert_items WHERE cert_uid=? AND item_key=? AND deleted_at IS NULL",
                      (cert, key)).fetchone()
    evidence = str(body["evidence"] or "")[:500] or None if "evidence" in body else row and row[1]
    notes = str(body["notes"] or "")[:2000] or None if "notes" in body else row and row[2]
    vals = (status, evidence, notes, dt.date.today().isoformat(), now)
    if row:
        con.execute("UPDATE cert_items SET status=?, evidence=?, notes=?, checked_on=?, updated_at=? WHERE uid=?", vals + (row[0],))
    else:
        con.execute("INSERT INTO cert_items (uid, cert_uid, item_key, status, evidence, notes, checked_on, updated_at, created_at, "
                    "device_uid) VALUES (?,?,?,?,?,?,?,?,?, 'desktop')", (_ids.uuid4().hex, cert, key) + vals + (now,))
    con.commit()
    return overview(con)


def set_cert(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    """Status, dates, body and number of a certification; 'organic_since' is when organic management began."""
    uid = str(body.get("uid") or "")
    if not con.execute("SELECT 1 FROM certifications WHERE uid=? AND deleted_at IS NULL", (uid,)).fetchone():
        raise ValueError("no such certification")
    from .docs import _date as date
    sets, vals = [], []
    for k in ("status", "body", "number", "notes"):
        if k in body:
            sets.append("%s=?" % k)
            vals.append((str(body[k] or "")[:500]) or None)
    for k in ("applied_on", "certified_on", "expires_on"):
        if k in body:
            sets.append("%s=?" % k)
            vals.append(date(body[k]))
    if sets:
        con.execute("UPDATE certifications SET %s, updated_at=? WHERE uid=?" % ", ".join(sets), vals + [_now(), uid])
    if "organic_since" in body:
        con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", ("cert:" + uid, json.dumps({"organic_since": date(body["organic_since"])})))
    con.commit()
    return overview(con)
