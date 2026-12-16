"""Bird sounds straight from the farm's own recorder: BirdNET-Go (its web API) or BirdNET-Pi (its database, over SSH).

Hear The Wild (sightings.htw_sync) is the third way in, for farms whose recorder already sends to it. All three fill
the same tables: sound_hours (calls by species and hour, per day), listening (hours that heard anything, 'estimated')
and one 'heard' observation per species per day.

One source per farm ('use'): a farm whose BirdNET-Go streams to Hear The Wild has the same calls in both, so only the
chosen source is read, and a day written by one source replaces that day from any other.

- BirdNET-Go: GET <url>/api/v2/analytics/species/daily?date=YYYY-MM-DD (species, 24 hourly counts, best confidence).
  The first time, days are walked back until a week of silence (at most MAX_DAYS); after that, the last two days.
- BirdNET-Pi: its SQLite database (~/BirdNET-Pi/scripts/birds.db, table detections) read with the Pi's own Python,
  opened read-only, over SSH with a key (station.ssh_run). Nothing on the Pi changes.

Threatened species (by species_traits: from Hear The Wild when linked, else looked up on iNaturalist after each read,
sightings.check_names) are kept only as unnamed counts, and people, dogs, engines and other noises are left out, as
with Hear The Wild. Until a bird's status is looked up it shows on the farm's own screens only.
Settings: farm_meta 'birds': {"use": "htw"|"go"|"pi", "go": "<BirdNET-Go address>", "pi": {"host", "user", "key", "db"}}.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import urllib.parse
from typing import Any, Callable, Dict, List, Optional

from . import counts as _c
from . import sightings as _sight
from . import station as _station

MAX_DAYS = 400
QUIET_STOP = 7
NOISE = re.compile(r"^(human|dog|engine|siren|gun|power tools|fireworks|environmental|noise|canis familiaris|homo sapiens)",
                   re.I)
DIRECT = ("birdnet-go", "birdnet-pi")
PI_DBS = "/home/*/BirdNET-Pi/scripts/birds.db"

Fetch = Callable[[str], Any]


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _set(con: sqlite3.Connection, k: str, v: str) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (k, v))


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    s = json.loads(_meta(con, "birds") or "{}")
    days = {src: n for src, n in con.execute("SELECT source, count(*) FROM listening GROUP BY source")}
    return {"use": use(con), "go": s.get("go") or "", "pi": s.get("pi") or {}, "htw_link": _meta(con, "htw_link") or "",
            "days": days, "synced": {k: _meta(con, "birds_synced_" + k) for k in ("go", "pi", "htw")},
            "problems": {k: _meta(con, "birds_problem_" + k) or "" for k in ("go", "pi", "htw")}}


def save_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    s = json.loads(_meta(con, "birds") or "{}")
    if "use" in body:
        if body["use"] not in ("htw", "go", "pi", None, ""):
            raise ValueError("birds come from htw, go or pi")
        s["use"] = body["use"] or None
    if "go" in body:
        go = str(body["go"] or "").strip().rstrip("/")
        if go and not re.match(r"^https?://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?$", go):
            raise ValueError("BirdNET-Go's address should look like http://birdnet.local:8080")
        s["go"] = go
    if "pi" in body:
        p = body["pi"] or {}
        host, user = str(p.get("host") or "").strip(), str(p.get("user") or "").strip()
        key, db = str(p.get("key") or "").strip(), str(p.get("db") or "").strip()
        if host and not re.match(r"^[A-Za-z0-9.-]{1,120}$", host):
            raise ValueError("that isn't a computer name")
        if user and not re.match(r"^[a-z_][a-z0-9_-]{0,31}$", user):
            raise ValueError("that isn't a user name")
        if key and not re.match(r"^~/\.ssh/[A-Za-z0-9._-]{1,80}$", key):
            raise ValueError("the key should be a file in ~/.ssh")
        if db and not re.match(r"^/[A-Za-z0-9._/-]{1,200}$", db):
            raise ValueError("the database path should look like /home/pi/BirdNET-Pi/scripts/birds.db")
        s["pi"] = {"host": host, "user": user or None, "key": key or None, "db": db or None} if host else {}
    _set(con, "birds", json.dumps(s))
    if "htw_link" in body:
        _sight.save_settings(con, {"htw_link": body["htw_link"]})
    con.commit()
    return settings(con)


# ------------------------------------------------------------------ writing a day
def _traits(con: sqlite3.Connection, sci: str) -> Dict[str, Any]:
    # a threatened kind is kept without its name (sightings.hidden_id): that answer wins
    r = con.execute("SELECT traits FROM species_traits WHERE scientific IN (?, ?) ORDER BY scientific=? DESC",
                    (sci, _sight.hidden_id(sci), _sight.hidden_id(sci))).fetchone()
    return json.loads(r[0]) if r else {}


def write_day(con: sqlite3.Connection, day: str, species: List[Dict[str, Any]], source: str) -> int:
    """species: [{scientific, common, hours[24], best}]. Replaces the day from any other source. Returns kinds kept."""
    rows = []
    for sp in species:
        sci = str(sp.get("scientific") or "").strip()
        if not sci or NOISE.match(sci) or NOISE.match(str(sp.get("common") or "")) or " " not in sci:
            continue
        tr = _traits(con, sci)
        if tr.get("domestic"):
            continue
        hours = [int(h or 0) for h in (sp.get("hours") or [])][:24]
        hours += [0] * (24 - len(hours))
        rows.append({"scientific_name": sci, "common_name": sp.get("common"), "group": "Aves", "hours": hours,
                     "events": sum(hours), "max_confidence": sp.get("best"), "traits": tr})
    con.execute("DELETE FROM sound_hours WHERE day=? AND source != ?", (day, source))
    hourly = [{"events": sum(r["hours"][h] for r in rows)} for h in range(24)]
    _sight._sound_day(con, day, {"species": rows, "hourly": hourly}, source)
    now = _sight._now()
    con.execute("UPDATE events SET deleted_at=?, updated_at=? WHERE uid LIKE ? AND deleted_at IS NULL",
                (now, now, "htw-%s-%%" % day))
    prefix = "bng" if source == "birdnet-go" else "bnp"
    off = _c.offset_text(con)
    kept = 0
    for r in rows:
        if r["traits"].get("status") in _sight.THREAT or sum(r["hours"]) <= 0:
            continue
        bid = re.sub(r"[^A-Za-z0-9]", "", r["scientific_name"])[:40]
        first = next((h for h in range(24) if r["hours"][h]), 0)
        _sight._upsert(con, "%s-%s-%s" % (prefix, day, bid), "%sT%02d:00:00%s" % (day, first, off), r["common_name"] or "",
                       "birds", {"source": source, "how": "heard", "what": r["common_name"], "scientific": r["scientific_name"],
                                 "group": "Aves", "day": day, "detections": r["events"]}, None)
        kept += 1
    return kept


# ------------------------------------------------------------------ BirdNET-Go
def go_sync(con: sqlite3.Connection, fetch: Optional[Fetch] = None, today: Optional[dt.date] = None) -> Dict[str, Any]:
    url = json.loads(_meta(con, "birds") or "{}").get("go")
    if not url:
        raise ValueError("no BirdNET-Go address set")
    if fetch is None:
        from .weather import http_json as fetch  # noqa: F811
    today = today or dt.date.today()
    have = {r[0] for r in con.execute("SELECT day FROM listening WHERE source='birdnet-go'")}
    rep = {"days": 0, "kinds": 0}
    quiet = 0
    newest = max(have) if have else None
    for i in range(MAX_DAYS):
        day = (today - dt.timedelta(days=i)).isoformat()
        if i > 1 and newest and day < newest:
            break                                  # settled days were read before
        got = fetch("%s/api/v2/analytics/species/daily?%s" % (url, urllib.parse.urlencode({"date": day, "limit": 1000})))
        got = got if isinstance(got, list) else []
        if not got:
            quiet += 1
            if quiet >= QUIET_STOP and not have:
                break
            continue
        quiet = 0
        rep["kinds"] += write_day(con, day, [{"scientific": s.get("scientific_name"), "common": s.get("common_name"),
                                               "hours": s.get("hourly_counts"), "best": s.get("max_confidence")} for s in got],
                                  "birdnet-go")
        rep["days"] += 1
        con.commit()
    _set(con, "birds_synced_go", _sight._now())
    _set(con, "birds_problem_go", "")
    con.commit()
    return rep


# ------------------------------------------------------------------ BirdNET-Pi
def pi_sync(con: sqlite3.Connection, run: Optional[_station.Run] = None) -> Dict[str, Any]:
    p = json.loads(_meta(con, "birds") or "{}").get("pi") or {}
    if run is None:
        if not p.get("host"):
            raise ValueError("no BirdNET-Pi set up")
        run = _station.ssh_run(p["host"], p.get("user"), p.get("key"))
    db = p.get("db")
    if not db:
        found = [x.strip() for x in run(["sh", "-c", "ls %s 2>/dev/null; true" % PI_DBS]).splitlines() if x.strip()]
        if not found:
            raise OSError("no BirdNET-Pi database found (looked for %s)" % PI_DBS)
        db = found[0]
    last = con.execute("SELECT max(day) FROM listening WHERE source='birdnet-pi'").fetchone()[0]
    since = (dt.date.fromisoformat(last) - dt.timedelta(days=1)).isoformat() if last else "0000"
    rows = _station.query(run, db, "SELECT Date, Sci_Name, Com_Name, CAST(substr(Time,1,2) AS INTEGER), count(*), "
                                   "max(Confidence) FROM detections WHERE Date >= '%s' GROUP BY 1,2,3,4" % since)
    days: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for d, sci, com, h, n, best in rows:
        sp = days.setdefault(d, {}).setdefault(sci, {"scientific": sci, "common": com, "hours": [0] * 24, "best": 0.0})
        sp["hours"][int(h) % 24] += int(n)
        sp["best"] = max(sp["best"], float(best or 0))
    rep = {"days": 0, "kinds": 0}
    for d in sorted(days):
        rep["kinds"] += write_day(con, d, list(days[d].values()), "birdnet-pi")
        rep["days"] += 1
    _set(con, "birds_synced_pi", _sight._now())
    _set(con, "birds_problem_pi", "")
    con.commit()
    return rep


# ------------------------------------------------------------------ all of them
def sync(con: sqlite3.Connection, which: str) -> Dict[str, Any]:
    fn = {"go": go_sync, "pi": pi_sync, "htw": _sight.htw_sync}[which]
    try:
        out = fn(con)
        if which != "htw":
            try:
                _sight.check_names(con)
            except (OSError, ValueError):     # offline: they stay unnamed outside the farm until the next time
                pass
        if which == "htw":
            _set(con, "birds_synced_htw", _sight._now())
            _set(con, "birds_problem_htw", "")
            con.commit()
        return out
    except (OSError, ValueError) as ex:
        _set(con, "birds_problem_" + which, str(ex))
        con.commit()
        raise


def _configured(con: sqlite3.Connection) -> List[str]:
    s = json.loads(_meta(con, "birds") or "{}")
    return [k for k, on in (("htw", bool(_meta(con, "htw_link"))), ("go", bool(s.get("go"))),
                            ("pi", bool((s.get("pi") or {}).get("host")))) if on]


def use(con: sqlite3.Connection) -> Optional[str]:
    """The one source birds come from: the farmer's choice, else the only one set up, else Hear The Wild."""
    chosen = json.loads(_meta(con, "birds") or "{}").get("use")
    have = _configured(con)
    if chosen in have:
        return chosen
    return have[0] if have else None


def ready(con: sqlite3.Connection) -> List[str]:
    """The source to read now (one at most, so the same calls are never counted twice)."""
    u = use(con)
    return [u] if u else []
