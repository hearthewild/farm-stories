"""The farm's story: what the records say, year by year, and where the farm is heading.

facts(con) gathers it from the farm file only: trees planted (and which still grow), wild life first recorded each
year (seen, heard, written down), the farm's work, the station's weather, and ahead: the plan, the certifications and
the farmer's training. write(con, use) turns those facts into a story with Claude (or the computer model), told never
to add events, names of people or the farm's name. use='plain' builds a simple story from the facts with no AI.

Left out, always: land records and documents, threatened species, map positions, the farm's name and people's names
from notes (notes are cut to short excerpts and the writer is told to say "a neighbour" or "the family").
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Optional

from . import counts as _c
from . import ai as _ai
from . import journal as _journal
from . import planner as _planner
from .sightings import THREAT, Hidden

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "opening", "chapters", "ahead"],
    "properties": {
        "title": {"type": "string"},
        "opening": {"type": "string"},
        "chapters": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["years", "heading", "text"],
            "properties": {"years": {"type": "string"}, "heading": {"type": "string"}, "text": {"type": "string"}}}},
        "ahead": {"type": "string"},
    },
}

SYSTEM = """You write the story of a small farm in the hills of southern India for the family who keep it.
You get facts from the farm's own records, year by year, and where the farm is heading.

Rules:
- Use only the facts given. Never add an event, a number, a plant, an animal or a date that is not in them. If a year
  has little, say little. Numbers may be rounded but not changed.
- Never name a person. Notes may mention people: say "a neighbour", "the family", "a friend", or leave them out.
  Never name the farm, a village or any place smaller than "the hills"; never mention money, deeds or documents.
- Plain, warm English for a farmer: short sentences, concrete things (a tree, a bird call, a wet March), no jargon,
  no praise words like "amazing" or "journey". Past tense for the years, present for now.
- 'title': short (under 9 words), no numbers.
- Group quiet years together. 4 to 7 chapters. Each chapter 80 to 180 words.
- 'opening': 2 or 3 sentences on what the farm is today. 'ahead': 100 to 180 words on where it is heading, from the
  plan, the certifications and the goals only; say "is working towards", never "is certified" unless the facts say so.
- Say what the records show, and where they are thin ("the records from those years are mostly plantings")."""

NOTE_KINDS = ("observation", "weather_note", "weeded", "compost_made", "input_applied", "mulched", "harvested")
WORK = {"compost_made": "compost made", "input_applied": "manure or feed spread", "mulched": "mulching",
        "weeded": "weeding", "maintenance": "upkeep", "harvested": "harvests", "pruned": "pruning", "watered": "watering"}
_NAME = re.compile(r"\b(?:[A-Z][a-z]+(?:'s)?\s){0,2}[A-Z][a-z]+'s\b")


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _threatened(con: sqlite3.Connection) -> set:
    out = Hidden()
    for sci, com, tr in con.execute("SELECT scientific, common, traits FROM species_traits"):
        try:
            t = json.loads(tr or "{}")
            if t.get("status") in THREAT:
                out.update(t.get("names") or (x.lower() for x in (sci, com) if x))
        except ValueError:
            pass
    for sci, com in con.execute("SELECT scientific_name, common_name FROM species WHERE COALESCE(sensitive,0)=1"):
        out.update(x.lower() for x in (sci, com) if x)
    return out


def _clean(text: str, farm: str) -> str:
    t = re.sub(re.escape(farm), "the farm", text, flags=re.I) if farm else text
    t = _NAME.sub("someone's", t)                      # "Dhruv's house" -> "someone's house"
    t = re.sub(r"\s+", " ", t).strip()
    return t[:240] + ("…" if len(t) > 240 else "")


def facts(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    today = today or _c.today(con)
    farm = (_meta(con, "farm_name") or "").strip()
    hide = _threatened(con)
    years: Dict[int, Dict[str, Any]] = defaultdict(lambda: {"planted": 0, "planted_kinds": Counter(), "still_growing": 0,
                                                            "first_seen": [], "work": Counter(), "notes": [],
                                                            "heard_kinds": 0, "calls": 0})
    # Trees and plants: what went in each year, and what of it still grows (counts.planted_by_year: the plant rows by
    # their planting day, a row of several counting each; planting moments are not counted, a plant can have several).
    from . import nature as _nature
    for y, d in _c.planted_by_year(con).items():
        years[y]["planted"] = d["planted"]
        years[y]["still_growing"] = d["growing"]
        years[y]["planted_kinds"] = Counter(d["kinds"])
    # Wild life: the kinds first recorded on the farm each year, and the birds the microphone heard (nature.wild_kinds,
    # the same rule as Home and the reports: threatened kinds counted, never named).
    recs = _nature.wild_records(con)
    by: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for r in recs:
        by[int(r["day"][:4])].append(r)
    so_far: set = set()
    upto: Dict[str, Dict[str, Any]] = {}
    for y in sorted(by):
        ks = _nature.wild_kinds(by[y])
        cum = _nature.shown_kinds(_nature.add_kinds(upto, by[y]))
        new = [cum[k] for k in sorted(set(cum) - so_far)]
        so_far = set(cum)
        years[y]["first_count"] = len(new)
        # names of the new kinds people saw or wrote down first, then the microphone's (never a threatened one)
        named = sorted((k for k in new if not k["hidden"] and k["name"] and (k["name"] or "").lower() not in hide),
                       key=lambda k: ("heard" in k["how"] and len(k["how"]) == 1, min(k["days"])))
        years[y]["first_seen"] = [k["name"] for k in named]
        years[y]["heard_kinds"] = sum(1 for k in ks.values() if "heard" in k["how"] and k["group"] == "Aves")
        years[y]["calls"] = sum(r["calls"] for r in by[y] if r["how"] == "heard")
    # Work, and the farmer's own words (short excerpts, never documents).
    tz = _c.tz_minutes(con)
    for at, kind, notes in con.execute(
            # a sighting's first line is only its name: one without a second line has no words to tell
            "SELECT at, kind, notes FROM events e WHERE %s AND kind IN (%s) "
            "AND (kind != 'observation' OR instr(notes, char(10))) ORDER BY at"
            % (_c.live_event_sql("e"), ",".join("'%s'" % k for k in set(WORK) | set(NOTE_KINDS)))):
        y = int(_c.local_day(at, tz)[:4])
        if kind in WORK:
            years[y]["work"][WORK[kind]] += 1
        body = "\n".join((notes or "").split("\n")[1:]).strip() if kind == "observation" else (notes or "")
        if len(body) > 40 and not hide.said_in(body):
            years[y]["notes"].append({"on": _c.local_day(at, tz), "what": kind.replace("_", " "), "words": _clean(body, farm)})
    for at, text in con.execute("SELECT at, text FROM journal WHERE deleted_at IS NULL AND kind IS NULL ORDER BY at"):
        if text and len(text) > 40 and not hide.said_in(text):
            on = _c.local_day(at, tz)
            years[int(on[:4])]["notes"].append({"on": on, "what": "journal", "words": _clean(text, farm)})
    # What was seen and felt first (wild life, weather, the journal), then the work; at most 8 a year, in date order.
    first = ("observation", "weather note", "journal")
    for d in years.values():
        keep = sorted(d["notes"], key=lambda n: (n["what"] not in first, n["on"]))[:8]
        d["notes"] = sorted(keep, key=lambda n: n["on"])
    # Weather from the farm's own station.
    wx: Dict[int, Dict[str, Any]] = {}
    for day, attrs in con.execute("SELECT substr(at,1,10), attrs FROM events WHERE uid LIKE 'wx-%' AND deleted_at IS NULL"):
        a = json.loads(attrs or "{}")
        w = wx.setdefault(int(day[:4]), {"days": 0, "rain_mm": 0.0, "hottest": None, "coolest": None, "wettest": None})
        w["days"] += 1
        w["rain_mm"] += a.get("rain_mm") or 0
        if a.get("t_max") is not None and (not w["hottest"] or a["t_max"] > w["hottest"][1]):
            w["hottest"] = (day, a["t_max"])
        if a.get("t_min") is not None and (not w["coolest"] or a["t_min"] < w["coolest"][1]):
            w["coolest"] = (day, a["t_min"])
        if (a.get("rain_mm") or 0) > 0 and (not w["wettest"] or a["rain_mm"] > w["wettest"][1]):
            w["wettest"] = (day, a["rain_mm"])
    out_years = []
    for y in sorted(set(years) | set(wx)):
        if y > today.year:
            continue
        d = years[y]
        w = wx.get(y)
        out_years.append({
            "year": y, "planted": d["planted"], "planted_kinds": [k for k, _ in d["planted_kinds"].most_common(8)],
            "kinds_planted": len(d["planted_kinds"]), "still_growing": d["still_growing"],
            "first_recorded": d["first_seen"][:14], "first_recorded_count": d.get("first_count", len(d["first_seen"])),
            "birds_heard_kinds": d["heard_kinds"], "bird_calls": d["calls"],
            "work": dict(d["work"]), "notes": d["notes"],
            "weather": ({"station_days": w["days"], "rain_mm": round(w["rain_mm"]),
                         "hottest": {"day": w["hottest"][0], "c": round(w["hottest"][1], 1)} if w["hottest"] else None,
                         "coolest": {"day": w["coolest"][0], "c": round(w["coolest"][1], 1)} if w["coolest"] else None,
                         "wettest": {"day": w["wettest"][0], "mm": round(w["wettest"][1])} if w["wettest"] else None}
                        if w else None)})
    # Now.
    hid = "COALESCE(sp.sensitive,0)=0"
    layers = [r[0] for r in con.execute(
        "SELECT sp.canopy_layer, sum(COALESCE(p.count,1)) FROM plantings p JOIN species sp ON sp.uid=p.species_uid "
        "WHERE p.status='alive' AND p.deleted_at IS NULL AND %s AND sp.canopy_layer IS NOT NULL GROUP BY 1 "
        "ORDER BY 2 DESC" % hid)]
    top = [r[0] for r in con.execute(
        "SELECT sp.common_name, sum(COALESCE(p.count,1)) FROM plantings p JOIN species sp ON sp.uid=p.species_uid "
        "WHERE p.status='alive' AND p.deleted_at IS NULL AND %s AND sp.common_name IS NOT NULL GROUP BY 1 "
        "ORDER BY 2 DESC LIMIT 8" % hid)]
    since = (today - dt.timedelta(days=89)).isoformat()
    heard90 = sum(1 for k in _nature.wild_kinds(_nature.wild_records(con, since, today.isoformat())).values()
                  if "heard" in k["how"] and k["group"] == "Aves")
    stats = json.loads(_meta(con, "inat_project_stats") or "{}")
    now = {"living_plants": _c.living_plants(con), "kinds": _c.plant_kinds(con), "layers": layers, "most_planted": top,
           "bird_kinds_heard_last_90_days": heard90,
           "inaturalist": {k: stats.get(k) for k in ("observations", "research_grade", "species", "contributors")
                           if not isinstance(stats.get(k), (list, dict))} if stats else None}
    # Ahead.
    plan = None
    for k, v in con.execute("SELECT key, value FROM farm_meta WHERE key LIKE 'plan:%'"):
        p = dict(json.loads(v or "{}"), uid=k[5:])
        if not plan or p.get("at", "") > plan.get("at", ""):
            plan = p
    if plan:
        items = con.execute("SELECT what, status FROM plan_items WHERE plan_uid=? AND deleted_at IS NULL",
                            (plan.get("uid"),)).fetchall() if plan.get("uid") else []
        plan = {"goals": [_planner.GOALS.get(g, g) for g in plan.get("goals", [])], "summary": _clean(plan.get("summary") or "", farm)[:240],
                "lines": [w for w, _ in items][:14], "accepted": sum(1 for _, s in items if s == "accepted")}
    certs = [{"name": n, "status": s} for n, s in con.execute(
        "SELECT name, status FROM certifications WHERE deleted_at IS NULL")]
    des = _planner.designer(con)
    return {"first_year": out_years[0]["year"] if out_years else today.year, "today": today.isoformat(),
            "years": out_years, "now": now,
            "ahead": {"plan": plan, "certifications": certs, "farmer_has_permaculture_design_certificate": bool(des.get("pdc"))}}


def plain(f: Dict[str, Any]) -> Dict[str, Any]:
    """A simple story from the facts, with no AI."""
    chapters = []
    for y in f["years"]:
        bits = []
        if y["planted"]:
            bits.append("%d plants went in%s." % (y["planted"], ", most of them %s" % ", ".join(y["planted_kinds"][:4]) if y["planted_kinds"] else ""))
            if y["still_growing"]:
                bits.append("%d of the plants from that year still grow." % y["still_growing"])
        if y["first_recorded_count"]:
            bits.append("First recorded on the farm: %s." % ", ".join(y["first_recorded"][:8]))
        if y["birds_heard_kinds"]:
            bits.append("The microphone heard %d kinds of bird." % y["birds_heard_kinds"])
        if y["work"]:
            bits.append("Work logged: %s." % ", ".join("%s (%d)" % kv for kv in y["work"].items()))
        if y["weather"]:
            w = y["weather"]
            bits.append("The station logged %d days and %d mm of rain." % (w["station_days"], w["rain_mm"]))
        if bits:
            chapters.append({"years": str(y["year"]), "heading": str(y["year"]), "text": " ".join(bits)})
    n = f["now"]
    a = f["ahead"]
    ahead = []
    if a["plan"]:
        ahead.append("The latest plan aims at: %s." % "; ".join(a["plan"]["goals"]).lower())
    if a["certifications"]:
        ahead.append("Certifications: %s." % ", ".join("%s (%s)" % (c["name"], (c["status"] or "planned").lower()) for c in a["certifications"]))
    return {"title": "The farm's story", "opening": "%d plants of %d kinds grow on the farm today." % (n["living_plants"], n["kinds"]),
            "chapters": chapters, "ahead": " ".join(ahead)}


def write(con: sqlite3.Connection, use: str = "auto", ask: Optional[Callable] = None,
          today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Write the story and keep it in the farm file. use: auto (Claude, then the computer model), claude, local, plain."""
    f = facts(con, today)
    if use == "plain":
        story, by = plain(f), "plain"
    else:
        user = "The farm's records:\n" + json.dumps(f, ensure_ascii=False)
        if ask is not None:
            story, by = ask(SYSTEM, user), "test"
        elif not _ai.on(con):
            raise _journal.ReaderUnavailable(_ai.OFF_WORDS)
        elif use == "local" or (use == "auto" and _journal.get_model(con) == "local"):
            local = _journal.get_local_model(con)
            if not local:
                raise _journal.ReaderUnavailable("no computer model chosen in Settings")
            story, by = _planner._local(local, SCHEMA)(SYSTEM, user), "local:" + local
        else:
            model = _journal.claude_model(con)
            try:
                story, by = _planner._claude(model, SCHEMA, "medium")(SYSTEM, user), model
            except _journal.ReaderUnavailable:
                local = _journal.get_local_model(con)
                if use == "claude" or not local:
                    raise
                story, by = _planner._local(local, SCHEMA)(SYSTEM, user), "local:" + local
    farm = (_meta(con, "farm_name") or "").strip()
    if farm:   # belt and braces: the name never stays in the text
        story = json.loads(re.sub(re.escape(json.dumps(farm)[1:-1]), "the farm", json.dumps(story, ensure_ascii=False), flags=re.I))
    out = {"at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "by": by, "story": story}
    vs = _versions(con)
    vs.append(out)
    _keep(con, vs[-KEEP_VERSIONS:], out["at"])
    return get(con)


KEEP_VERSIONS = 30


def _versions(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Every story written, oldest first. A story kept before versions existed becomes the first version."""
    vs = json.loads(_meta(con, "story_versions") or "[]")
    old = json.loads(_meta(con, "story") or "null")
    if old and not any(v.get("at") == old.get("at") for v in vs):
        vs.insert(0, {k: old[k] for k in ("at", "by", "story") if k in old})
    return vs


def _keep(con: sqlite3.Connection, vs: List[Dict[str, Any]], current: str) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('story_versions', ?)", (json.dumps(vs, ensure_ascii=False),))
    cur = next((v for v in vs if v["at"] == current), vs[-1] if vs else None)
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('story', ?)", (json.dumps(cur, ensure_ascii=False),))
    con.commit()


def pick(con: sqlite3.Connection, at: str) -> Dict[str, Any]:
    """Show an earlier version again: nothing is written, so no credits are spent."""
    vs = _versions(con)
    if not any(v["at"] == at for v in vs):
        raise ValueError("no story written at %s" % at)
    _keep(con, vs, at)
    return get(con)


def forget(con: sqlite3.Connection, at: str) -> Dict[str, Any]:
    vs = _versions(con)
    rest = [v for v in vs if v["at"] != at]
    if len(rest) == len(vs):
        raise ValueError("no story written at %s" % at)
    cur = json.loads(_meta(con, "story") or "null")
    if rest:
        _keep(con, rest, cur["at"] if cur and cur.get("at") != at else rest[-1]["at"])
    else:
        con.execute("DELETE FROM farm_meta WHERE key IN ('story', 'story_versions')")
        con.commit()
    return get(con)


def pictures(con: sqlite3.Connection, per_year: int = 6) -> Dict[int, Dict[str, Any]]:
    """For telling the story in pictures: each year's farm photos, spread through the year, and the faces of the
    wild kinds first recorded that year. Photos of plants whose kind is marked sensitive, and threatened kinds,
    are left out; so are photos of bills (a story never mentions money)."""
    hide = _threatened(con)
    out: Dict[int, Dict[str, Any]] = defaultdict(lambda: {"photos": [], "faces": []})
    rows = con.execute(
        "SELECT m.path, substr(coalesce(m.taken_at, m.created_at),1,10), m.caption, e.notes, e.attrs, j.text, w.notes FROM media m "
        "LEFT JOIN journal j ON j.uid=m.event_uid LEFT JOIN work_days w ON w.uid=m.event_uid "
        "LEFT JOIN events e ON e.uid=m.event_uid LEFT JOIN plantings pl ON e.subject_type='planting' AND pl.uid=e.subject_uid "
        "LEFT JOIN species sp ON sp.uid=pl.species_uid WHERE m.kind='photo' AND m.deleted_at IS NULL "
        "AND COALESCE(sp.sensitive,0)=0 AND COALESCE(m.event_uid, '') NOT IN (SELECT uid FROM expenses) ORDER BY 2").fetchall()
    by: Dict[int, List[Any]] = defaultdict(list)
    for path, day, cap, *words in rows:
        # a photo of a threatened kind seen on the farm: its caption, or what was written with it
        if hide.said_in(" ".join(x for x in (cap, *words) if x)):
            continue
        if day and day[:4].isdigit():
            by[int(day[:4])].append({"path": path, "day": day, "caption": cap})
    for y, ps in by.items():
        step = max(1, len(ps) / per_year)
        out[y]["photos"] = [ps[int(i * step)] for i in range(min(per_year, len(ps)))]
        out[y]["photo_count"] = len(ps)
    seen: set = set()
    done: set = set()                    # words already dealt with: a bird heard every day says the same each time
    for at, notes, said, attrs in con.execute(
            "SELECT at, notes, json_extract(COALESCE(NULLIF(attrs, ''), '{}'), '$.what', '$.scientific', '$.where'), attrs "
            "FROM events WHERE kind='observation' AND deleted_at IS NULL ORDER BY at"):
        if (notes, said) in done:
            continue
        done.add((notes, said))
        a = json.loads(attrs or "{}")
        name = (a.get("what") or (notes or "").split("\n")[0]).strip()
        if not name or a.get("where") == "around" or name.lower() in hide or (a.get("scientific") or "").lower() in hide:
            continue
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        faces = out[int(at[:4])]["faces"]
        if a.get("photo") and len(faces) < 12:
            faces.append({"what": name, "photo": a["photo"], "credit": a.get("photo_credit")})
    return out


def get(con: sqlite3.Connection) -> Dict[str, Any]:
    kept = json.loads(_meta(con, "story") or "null")
    f = facts(con)
    pics = pictures(con)
    versions = [{"at": v["at"], "by": v.get("by"), "title": (v.get("story") or {}).get("title")} for v in _versions(con)]
    return {"story": kept, "versions": versions,
            "facts": {"years": [{k: y[k] for k in ("year", "planted", "still_growing", "first_recorded_count",
                                                   "birds_heard_kinds")}
                                | {"rain_mm": (y["weather"] or {}).get("rain_mm"), "work": y["work"],
                                   "planted_kinds": y["planted_kinds"][:5],
                                   "photos": pics[y["year"]]["photos"] if y["year"] in pics else [],
                                   "photo_count": pics[y["year"]].get("photo_count", 0) if y["year"] in pics else 0,
                                   "faces": pics[y["year"]]["faces"] if y["year"] in pics else []}
                                for y in f["years"]], "now": f["now"]}}
