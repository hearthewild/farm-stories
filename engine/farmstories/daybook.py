"""The farm's own day: a short entry in the journal for each day, written from the farm's records, so the journal is
a living diary even on days nobody writes. What the microphones heard, wildlife seen (iNaturalist and the journal's
own sightings), plants planted and lost, work recorded, watering, harvests, tasks ticked off, the weather from the
farm's station, and once a week the biodiversity meter.

- One entry a day (uid farm-day-<day>, kind 'farm'), on days with something beyond the weather.
- It is written again whenever the records for its day change: a day the computer was closed or offline is filled in
  when the app opens and the feeds come back, and today's entry grows through the day ("so far").
- An entry a person changes becomes theirs and is no longer rewritten; one they delete is not written again.
- No AI writes or reads these: they are counts and names straight from the records. They are never read for
  records either (that would count everything twice).
- It can be switched off, or any part left out, in the journal's settings (farm_meta 'journal_auto'). Switched off,
  the farm's days are hidden and no more are written; switched on again, they come back and the gaps are filled.

Threatened species are never named (the microphone's copy has no name for them; iNaturalist sightings of them are
left out when imported; one a person wrote down is counted). A bird whose status nobody has looked up yet is counted
without its name too, as these days can be printed; the day is written again once it is looked up. Sightings "around
the farm" don't count.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from . import nature as _nature
from . import sightings as _sight

PARTS = {
    "weather": "The weather from the farm's station",
    "birds": "What the microphones heard",
    "wildlife": "Wildlife seen: iNaturalist and the journal's sightings",
    "plants": "Plants planted and plants lost",
    "work": "Work recorded: feeding, mulching, weeding, upkeep, measuring, photos",
    "water": "Watering",
    "harvests": "Harvests",
    "tasks": "Tasks ticked off in the Planner",
    "nature": "The biodiversity meter, on Sundays",
}
DEFAULT = {"on": True, "parts": list(PARTS)}
# iNaturalist identifications above the genus say "a bird", "a fly": seen, but not a kind to count or name.
BROAD = {"kingdom", "subkingdom", "phylum", "subphylum", "superclass", "class", "subclass", "infraclass", "superorder",
         "order", "suborder", "infraorder", "parvorder", "zoosection", "zoosubsection", "superfamily", "epifamily",
         "family", "subfamily", "supertribe", "tribe", "subtribe", "complex", "section", "subsection"}
# Work in plain words: what was done once, and with how many when it was done more than once.
WORK = {"mulched": ("mulched", None), "pruned": ("pruned", None), "weeded": ("weeded", None),
        "watered": ("watered by hand", None), "input_applied": ("fed the plants", None),
        "maintenance": ("upkeep", None), "work": ("other work", None), "pest": ("pests seen", None),
        "disease": ("disease seen", None), "compost_made": ("made %s", "compost heap"),
        "soil_test": ("tested the soil", None), "measured": ("measured %s", "plant"),
        "photo": ("took %s", "photo"), "named": ("named %s", "plant")}


def _work(kind: str, n: int) -> str:
    verb, noun = WORK.get(kind, (kind, None))
    if noun:
        return verb % ("%d %s%s" % (n, noun, "" if n == 1 else "s") if n != 1 or noun != "compost heap" else "a compost heap")
    return verb if n == 1 else "%s (%d times)" % (verb, n)


def uid_of(day: str) -> str:
    return "farm-day-" + day


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    try:
        r = con.execute("SELECT value FROM farm_meta WHERE key='journal_auto'").fetchone()
        s = json.loads(r[0]) if r and r[0] else {}
    except (sqlite3.OperationalError, ValueError):
        s = {}
    on = s.get("on", DEFAULT["on"])
    parts = [p for p in (s.get("parts") if isinstance(s.get("parts"), list) else DEFAULT["parts"]) if p in PARTS]
    return {"on": bool(on), "parts": parts, "all": [{"id": k, "title": v} for k, v in PARTS.items()]}


def set_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    s = settings(con)
    if "on" in body:
        s["on"] = bool(body["on"])
    if "parts" in body:
        if not isinstance(body["parts"], list) or any(p not in PARTS for p in body["parts"]):
            raise ValueError("unknown part")
        s["parts"] = list(body["parts"])
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('journal_auto', ?)",
                (json.dumps({"on": s["on"], "parts": s["parts"]}),))
    con.commit()
    return settings(con)


def _q(con: sqlite3.Connection, sql: str, *a: Any) -> List[tuple]:
    try:
        return con.execute(sql, a).fetchall()
    except sqlite3.OperationalError:   # an older farm file without that table
        return []


def _local_day(at: Optional[str]) -> Optional[str]:
    if not at:
        return None
    try:
        t = dt.datetime.fromisoformat(str(at).replace("Z", "+00:00"))
    except ValueError:
        return str(at)[:10]
    return (t.astimezone() if t.tzinfo else t).date().isoformat()


def _names(xs: List[str], n: int = 3) -> str:
    xs = [x for x in xs if x][:n]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _num(x: float) -> str:
    return format(round(x, 1), "g") if x < 100 else format(round(x), ",")


def first_day(con: sqlite3.Connection) -> Optional[str]:
    """The first day the records have anything beyond the weather."""
    found = []
    for sql in ("SELECT min(day) FROM sound_hours",
                "SELECT min(substr(at, 1, 10)) FROM events WHERE deleted_at IS NULL AND kind NOT IN ('weather', 'weather_note', "
                "'baseline_count', 'document', 'changed', 'planted', 'died') AND uid NOT LIKE 'htw-%'",
                "SELECT min(planted_on) FROM plantings WHERE deleted_at IS NULL AND status != 'planned'",
                "SELECT min(day) FROM irrigation_runs WHERE deleted_at IS NULL",
                "SELECT min(day) FROM harvest_lots WHERE deleted_at IS NULL",
                "SELECT min(substr(done_at, 1, 10)) FROM tasks WHERE deleted_at IS NULL AND status = 'done'"):
        r = _q(con, sql)
        if r and r[0][0]:
            found.append(str(r[0][0])[:10])
    return min(found) if found else None


def facts(con: sqlite3.Connection, first: str, last: str, parts: List[str],
          keep_nature: Optional[Dict[str, Any]] = None, today: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """What each day's records say, for the days first..last (both included), by part."""
    D: Dict[str, Dict[str, Any]] = {}
    nxt = (dt.date.fromisoformat(last) + dt.timedelta(days=1)).isoformat()

    def put(day: Optional[str], part: str) -> Dict[str, Any]:
        return D.setdefault(day or "", {}).setdefault(part, {})

    if "weather" in parts:
        for w in _sight.weather(con, first, nxt):
            if w.get("rain_mm") is None and w.get("t_max") is None:
                continue
            put(w["day"], "weather").update({k: w.get(k) for k in ("rain_mm", "t_min", "t_max")})
            if w.get("how") == "estimated":      # no station record that day: NASA's estimate for the area
                put(w["day"], "weather")["estimated"] = True

    if "birds" in parts:
        tr = _nature.traits(con)
        waiting = _sight.unchecked(con)
        firsts: Dict[str, str] = {}
        per: Dict[str, List[tuple]] = {}
        for day, bid, sci, common, grp, calls, best in _q(
                con, "SELECT day, bid, scientific, common, grp, calls, best FROM sound_hours ORDER BY day"):
            t = tr.get(sci or "", {})
            if t.get("domestic") or _nature.sureness(best or 0, calls or 0) == "check":
                continue
            firsts.setdefault(bid, day)
            if first <= day <= last:
                per.setdefault(day, []).append((bid, sci, common, grp, calls or 0))
        for day, rows in per.items():
            rows.sort(key=lambda r: -r[4])
            birds = [r for r in rows if (r[3] or "Aves") == "Aves"]
            new = [r for r in rows if firsts.get(r[0]) == day]
            if any(r[1] in waiting for r in new):
                put(day, "birds")["new_unchecked"] = sum(1 for r in new if r[1] in waiting)
            put(day, "birds").update({
                "kinds": len(rows), "birds": len(birds), "others": len(rows) - len(birds),
                "calls": sum(r[4] for r in rows),
                "loudest": [r[2] for r in rows if r[1] and r[2] and r[1] not in waiting][:3],
                "new": [r[2] for r in new if r[1] and r[2] and r[1] not in waiting][:5],
                "new_unnamed": sum(1 for r in new if not r[1]),
                "unnamed": sum(1 for r in rows if not r[1])})

    if "wildlife" in parts:
        seen: Dict[str, Dict[str, Optional[str]]] = {}
        from .story import _threatened
        hide = _threatened(con)
        from . import counts as _c          # the farm's own day: a time kept in UTC can be the day before
        tz = _c.tz_minutes(con)
        before = (dt.date.fromisoformat(first) - dt.timedelta(days=1)).isoformat()
        known: Dict[str, Optional[Tuple[str, Optional[str]]]] = {}

        def kind_of(said: str) -> Optional[Tuple[str, Optional[str]]]:
            """The kind a sighting names and the name to show; None when it isn't a kind of the farm's own."""
            what, sci, rank, where = json.loads(said)
            if where == "around":
                return None
            if (rank or "species") in BROAD:      # "Birds", "Flies": not a kind of its own
                return None
            name = what or sci
            key = (sci or name or "").strip().lower()
            return (key, None if key in hide or (name or "").lower() in hide else name) if key else None

        # only the words that name a kind: the same ones come back day after day, and are read once. Not through _q: a
        # sighting that can't be read stops the fill, or every day's wildlife would be taken out of the diary
        for at, said in con.execute(
                "SELECT at, json_extract(COALESCE(NULLIF(attrs, ''), '{}'), '$.what', '$.scientific', '$.rank', '$.where') "
                "FROM events e WHERE kind='observation' AND %s AND uid NOT LIKE 'htw-%%' AND at >= ? AND at < ?"
                % _c.live_event_sql("e"), (before, nxt)):
            day = _c.local_day(at, tz)
            if not day or day < first or day > last:
                continue
            if said not in known:
                known[said] = kind_of(said)
            k = known[said]
            if k:
                seen.setdefault(day, {}).setdefault(*k)
        for day, kinds in seen.items():
            put(day, "wildlife").update({"kinds": len(kinds), "names": sorted((n for n in kinds.values() if n), key=str.lower)[:8]})
            hid = sum(1 for n in kinds.values() if not n)
            if hid:
                put(day, "wildlife")["unnamed"] = hid

    if "plants" in parts:
        for day, kind, n in _q(con, "SELECT p.planted_on, COALESCE(sp.common_name, sp.scientific_name, p.label), "
                                    "sum(COALESCE(p.count, 1)) FROM plantings p LEFT JOIN species sp ON sp.uid = p.species_uid "
                                    "WHERE p.deleted_at IS NULL AND p.status != 'planned' AND COALESCE(sp.sensitive, 0) = 0 "
                                    "AND p.planted_on BETWEEN ? AND ? GROUP BY 1, 2", first, last):
            put(day, "plants").setdefault("planted", []).append({"what": kind, "n": int(n)})
        for day, kind, n in _q(con, "SELECT p.ended_on, COALESCE(sp.common_name, sp.scientific_name, p.label), "
                                    "sum(COALESCE(p.count, 1)) FROM plantings p LEFT JOIN species sp ON sp.uid = p.species_uid "
                                    "WHERE p.deleted_at IS NULL AND p.status IN ('dead', 'removed') AND COALESCE(sp.sensitive, 0) = 0 "
                                    "AND p.ended_on BETWEEN ? AND ? GROUP BY 1, 2", first, last):
            put(day, "plants").setdefault("lost", []).append({"what": kind, "n": int(n)})

    if "work" in parts:
        lo = (dt.date.fromisoformat(first) - dt.timedelta(days=1)).isoformat()
        hi = (dt.date.fromisoformat(nxt) + dt.timedelta(days=1)).isoformat()
        for at, kind in _q(con, "SELECT e.at, e.kind FROM events e "
                                "LEFT JOIN plantings p ON e.subject_type = 'planting' AND p.uid = e.subject_uid "
                                "WHERE e.deleted_at IS NULL AND p.deleted_at IS NULL AND e.uid NOT LIKE 'htw-%%' "
                                "AND COALESCE(e.origin, '') != 'station' AND e.at >= ? AND e.at < ? AND e.kind IN (%s) "
                                # work made by ticking a task is already in "Done" (when that part is on)
                                "AND NOT (? AND COALESCE(e.attrs, '') LIKE '%%\"from_task\"%%')"
                                % ",".join("?" * len(WORK)), lo, hi, *WORK, 1 if "tasks" in parts else 0):
            day = _local_day(at)
            if day and first <= day <= last:
                w = put(day, "work")
                w[kind] = w.get(kind, 0) + 1
        # the work register: who worked, on what and where, with the day's photos
        from . import book as _book
        names = {u: n for u, n in _q(con, "SELECT uid, name FROM workers")}
        from .farmwork import Blocks
        then = Blocks(con, {u: {"name": n} for u, n in _q(con, "SELECT uid, name FROM areas WHERE deleted_at IS NULL")})
        wds = _book.rows(con, "work_days", "day BETWEEN ? AND ?", (first, last))
        media = _book.media_of(con, [d["uid"] for d in wds])
        for d in reversed(wds):          # rows come newest first: this is the order they were written down
            lab = put(d["day"], "labour")
            lab.setdefault("days", []).append({
                "who": names.get(d.get("worker_uid") or "") or d.get("person") or "Someone",
                "task": d.get("task"), "areas": [n for n in (then.name(u) for u in then.now(_book.work_areas(d))) if n],
                "days": d.get("days") if d.get("days") is not None else round((d.get("hours") or 0) / 8, 2)})
            for m in media.get(d["uid"], []):
                lab.setdefault("photos", []).append({**m, "from": "work"})

    if "water" in parts:
        for day, runs, mins, litres in _q(con, "SELECT day, count(*), sum(minutes), sum(litres) FROM irrigation_runs "
                                               "WHERE deleted_at IS NULL AND day BETWEEN ? AND ? GROUP BY day", first, last):
            put(day, "water").update({"runs": int(runs), "minutes": round(mins or 0), "litres": round(litres) if litres else None})

    if "harvests" in parts:
        for day, crop, kg, n in _q(con, "SELECT h.day, COALESCE(sp.common_name, h.crop), sum(h.weight_kg), sum(h.count) "
                                        "FROM harvest_lots h LEFT JOIN species sp ON sp.uid = h.species_uid "
                                        "WHERE h.deleted_at IS NULL AND h.day BETWEEN ? AND ? GROUP BY 1, 2", first, last):
            put(day, "harvests").setdefault("crops", []).append(
                {"what": crop, "kg": round(kg, 2) if kg else None, "count": int(n) if n else None})

    if "tasks" in parts:
        for title, done in _q(con, "SELECT title, done_at FROM tasks WHERE deleted_at IS NULL AND status = 'done' "
                                   "AND done_at >= ? AND done_at < ?", (dt.date.fromisoformat(first) - dt.timedelta(days=1)).isoformat(),
                              (dt.date.fromisoformat(nxt) + dt.timedelta(days=1)).isoformat()):
            day = _local_day(done)
            if day and first <= day <= last:
                put(day, "tasks").setdefault("done", []).append((title or "").strip().rstrip(".") or "a task")

    if "nature" in parts:
        from . import biodiversity as _bio
        today_d = dt.date.fromisoformat(today) if today else dt.date.today()
        d = dt.date.fromisoformat(first)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)          # the first Sunday
        year_ago = today_d - dt.timedelta(days=365)
        while d.isoformat() <= last and d <= today_d:
            k = d.isoformat()
            old = (keep_nature or {}).get(k)
            if old and d < today_d - dt.timedelta(days=14):
                put(k, "nature").update(old)                    # an old week: the meter as it was worked out then
            elif d >= year_ago:
                m = _bio.meter(con, d)
                if m.get("index") is not None:
                    put(k, "nature").update({"index": round(m["index"]), "band": m.get("band"), "measured": m.get("measured")})
            d += dt.timedelta(days=7)

    D.pop("", None)
    return D


def text_of(f: Dict[str, Any]) -> str:
    """The day in a few plain lines (Markdown, bold labels), the way the journal and the phone show it."""
    lines = []
    w = f.get("weather")
    if w:
        bits = []
        if w.get("rain_mm") is not None:
            bits.append("no rain" if not w["rain_mm"] else "%s mm of rain" % _num(w["rain_mm"]))
        if w.get("t_min") is not None and w.get("t_max") is not None:
            bits.append("%s to %s °C" % (_num(w["t_min"]), _num(w["t_max"])))
        if bits:
            # a day the station kept no record: NASA's estimate for the area, said as one (never as measured)
            lines.append("**Weather** " + ("about " if w.get("estimated") else "") + ", ".join(bits)
                         + (" (NASA's estimate for the area; the station kept no record)." if w.get("estimated") else "."))
    b = f.get("birds")
    if b:
        s = "%d kinds of bird" % b["birds"] if b["birds"] != 1 else "1 kind of bird"
        if b["others"]:
            s += " and %d other %s" % (b["others"], "animal" if b["others"] == 1 else "animals")
        if b.get("loudest"):
            s += ", most of all %s" % _names(b["loudest"])
        s += "."
        new = list(b.get("new") or [])
        if b.get("new_unnamed"):
            new.append("%d protected species (not named)" % b["new_unnamed"])
        if b.get("new_unchecked"):
            new.append("%d not named until checked as not protected" % b["new_unchecked"])
        if new:
            s += " New to the farm: %s." % _names(new, 6)
        lines.append("**Heard** " + s)
    x = f.get("wildlife")
    if x:
        hid = x.get("unnamed") or 0
        more = x["kinds"] - hid - min(4, len(x["names"]))
        lines.append("**Seen** %d %s: %s." % (x["kinds"], "kind" if x["kinds"] == 1 else "kinds",
                                              _names(x["names"][:4] + (["%d more" % more] if more > 0 else [])
                                                     + (["%d protected species (not named)" % hid] if hid else []), 6)))
    p = f.get("plants")
    if p:
        if p.get("planted"):
            lines.append("**Planted** " + _names(["%d %s" % (i["n"], i["what"]) for i in p["planted"]], 6) + ".")
        if p.get("lost"):
            lines.append("**Lost** " + _names(["%d %s" % (i["n"], i["what"]) for i in p["lost"]], 6) + ".")
    wk = f.get("work")
    if wk:
        bits = []
        bits = [_work(k, n) for k, n in wk.items()]
        lines.append("**Work** " + _names(bits, 8)[0].upper() + _names(bits, 8)[1:] + ".")
    lb = f.get("labour")
    if lb:
        def one(x: Dict[str, Any]) -> str:
            s = x["who"]
            if x.get("task"):
                s += ", %s" % x["task"]
            if x.get("areas"):
                s += " in %s" % _names(x["areas"], 3)
            if x.get("days") not in (None, 1, 1.0):
                s += " (%s %s)" % (_num(x["days"]), "day" if x["days"] == 1 else "days")
            return s
        ds = lb.get("days") or []
        s = "; ".join(one(x) for x in ds[:6]) + ("; and %d more" % (len(ds) - 6) if len(ds) > 6 else "")
        n = len(lb.get("photos") or [])
        lines.append("**Work days** " + s + "." + (" %d %s of the work." % (n, "photo" if n == 1 else "photos") if n else ""))
    wt = f.get("water")
    if wt:
        lines.append("**Watered** %d %s, %d minutes%s." % (wt["runs"], "time" if wt["runs"] == 1 else "times", wt["minutes"],
                                                          ", %s litres" % format(wt["litres"], ",") if wt.get("litres") else ""))
    h = f.get("harvests")
    if h:
        lines.append("**Harvest** " + _names(["%s of %s" % (("%s kg" % _num(c["kg"])) if c.get("kg") else
                                                             "%d" % (c.get("count") or 0), c["what"]) for c in h["crops"]], 6) + ".")
    t = f.get("tasks")
    if t:
        # one sentence: a capital at its start only ("Water plants and make compost"), names like "NPK" left alone
        items = [x if i == 0 or not (x[:1].isupper() and x[1:2].islower()) else x[0].lower() + x[1:] for i, x in enumerate(t["done"])]
        done = _names(items, 5) + ("" if len(items) <= 5 else " and %d more" % (len(items) - 5))
        lines.append("**Done** " + done[:1].upper() + done[1:] + ".")
    nm = f.get("nature")
    if nm:
        lines.append("**Biodiversity** %d out of 100, %s." % (nm["index"], (nm.get("band") or "").lower()))
    return "\n\n".join(lines)


def _worth(f: Dict[str, Any]) -> bool:
    """A day is worth an entry when there is something beyond the weather."""
    return any(k != "weather" for k in f)


def fill(con: sqlite3.Connection, today: Optional[str] = None) -> Dict[str, int]:
    """Write the farm's day for every day with records, and write again any whose records changed. Safe to run as
    often as wanted: unchanged days are left alone. Returns how many were made and changed."""
    s = settings(con)
    out = {"made": 0, "changed": 0, "days": 0, "put_away": 0}
    if not s["on"]:
        return out
    today = today or dt.date.today().isoformat()
    first = first_day(con)
    if not first or first > today:
        return out
    have: Dict[str, Tuple[str, Dict[str, Any], Optional[str]]] = {}
    for uid, text, raw, deleted in con.execute("SELECT uid, text, attrs, deleted_at FROM journal WHERE kind = 'farm'"):
        try:
            a = json.loads(raw or "{}")
        except ValueError:
            a = {}
        have[uid] = (text, a, deleted)
    keep = {u[len("farm-day-"):]: a.get("facts", {}).get("nature") for u, (_, a, _d) in have.items()
            if a.get("facts", {}).get("nature")}
    F = facts(con, first, today, s["parts"], keep, today)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    worth = {d for d, f in F.items() if _worth(f)}
    for uid, (_t, a, deleted) in have.items():   # a day with nothing left beyond the weather (records deleted, a part
        day = uid[len("farm-day-"):]               # switched off) is put away; it comes back if its records do
        if not deleted and not a.get("edited") and day not in worth:
            a["retired"] = True
            con.execute("UPDATE journal SET deleted_at=?, attrs=?, updated_at=? WHERE uid=?",
                        (now, json.dumps(a, ensure_ascii=False), now, uid))
            out["put_away"] += 1
    for day in sorted(worth):
        f = F[day]
        out["days"] += 1
        uid = uid_of(day)
        text = text_of(f)
        partial = day >= today
        if uid in have:
            old_text, a, deleted = have[uid]
            if (deleted and not a.get("retired")) or a.get("edited"):
                continue                     # deleted or changed by a person: theirs now
            if deleted:
                a.pop("retired", None)
                con.execute("UPDATE journal SET deleted_at=NULL WHERE uid=?", (uid,))
                old_text = None
            if old_text == text and bool(a.get("partial")) == partial and a.get("facts") == f:
                continue
            a.update({"facts": f, "partial": partial})
            if not partial:
                a.pop("partial", None)
            con.execute("UPDATE journal SET text=?, attrs=?, updated_at=? WHERE uid=?",
                        (text, json.dumps(a, ensure_ascii=False), now, uid))
            out["changed"] += 1
            continue
        at = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(21, 0)).astimezone().isoformat(timespec="seconds")
        a = {"facts": f}
        if partial:
            a["partial"] = True
        con.execute("INSERT INTO journal (uid, created_at, updated_at, device_uid, at, text, status, reader, kind, attrs) "
                    "VALUES (?,?,?,?,?,?, 'read', 'farm', 'farm', ?)",
                    (uid, now, now, "farm", at, text, json.dumps(a, ensure_ascii=False)))
        out["made"] += 1
    con.commit()
    return out
