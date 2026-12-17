"""Who shares the farm, and the weather: iNaturalist sightings, and the farm's
Hear The Wild place (its microphones, BirdNET-Go included). Weather comes from the farm's own station (station.py).

Both become ordinary events (kind 'observation') with how they are known:
  iNaturalist   -> how 'seen',  origin 'import', uid 'inat-<id>'
  Hear The Wild -> how 'heard', origin 'birds',  uid 'htw-<day>-<species>' (one per species per day)
  Weather       -> kind 'weather', how 'measured' (the farm's own station) or
                   'estimated' (Hear The Wild's fill-in when the station has no
                   data), origin 'station', uid 'htwx-<day>' (one per day)
so the journal, stories and reports treat them like anything else. Fetching
again never makes duplicates.

Rules kept here (same as Hear The Wild):
- Threatened species are counted but never stored by name: only a mark made from the name (hidden_id) and the status
  are kept, so the kind is still known as threatened whichever recorder hears it next.
- A bird from a recorder read directly (birds.py), whose status nobody has looked up yet, shows on the farm's own
  screens and stays unnamed in anything meant to leave the farm (unchecked()).
- iNaturalist records whose place is hidden (obscured/private) are skipped,
  and only sightings within FARM_RADIUS_M of the farm are kept.
- Neighbours (an iNaturalist project for the surrounding area) are kept
  apart as a credited list, never mixed into the farm's own sightings.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import datetime as dt
import json
import math
import re
import sqlite3
import struct
import urllib.parse
import urllib.request
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Tuple

from .gpkg import blob_to_geojson, make_blob

FARM_RADIUS_M = 600
INAT = "https://api.inaturalist.org/v1"
UA = "FarmStories/0.1"
THREAT = {"NT", "VU", "EN", "CR", "EW", "EX"}
HTW_DAYS = 400

Fetch = Callable[[str], Any]


def http_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _meta(con: sqlite3.Connection, key: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else None


def _set(con: sqlite3.Connection, key: str, value: Optional[str]) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?,?)", (key, value))


def settings(con: sqlite3.Connection) -> Dict[str, Any]:
    nb = json.loads(_meta(con, "inat_neighbours") or "null")
    return {"inat_user": _meta(con, "inat_user") or "", "inat_project": _meta(con, "inat_project") or "",
            "htw_link": _meta(con, "htw_link") or "", "inat_synced": _meta(con, "inat_synced"),
            "htw_synced": _meta(con, "htw_synced"), "neighbours": len(nb["species"]) if nb else 0}


def save_settings(con: sqlite3.Connection, body: Dict[str, Any]) -> Dict[str, Any]:
    if "inat_user" in body:
        u = str(body["inat_user"] or "").strip()
        if u and not re.match(r"^[A-Za-z0-9_-]{1,40}$", u):
            raise ValueError("that isn't an iNaturalist user name")
        _set(con, "inat_user", u)
    if "inat_project" in body:
        p = str(body["inat_project"] or "").strip()
        m = re.search(r"inaturalist\.org/projects/([A-Za-z0-9_-]+)", p)
        p = m.group(1) if m else p
        if p and not re.match(r"^[A-Za-z0-9_-]{1,120}$", p):
            raise ValueError("that isn't an iNaturalist project")
        _set(con, "inat_project", p)
    if "htw_link" in body:
        link = str(body["htw_link"] or "").strip()
        if link:
            htw_parts(link)  # check it
        _set(con, "htw_link", link)
    con.commit()
    return settings(con)


# ------------------------------------------------------------------ where the farm is
def farm_centre(con: sqlite3.Connection) -> Optional[Tuple[float, float]]:
    """(lon, lat) of the farm: the location typed in Settings, else the middle of the farm map's points."""
    from .location import typed
    t = typed(con)
    if t:
        return (float(t["lon"]), float(t["lat"]))
    return map_centre(con)


def map_centre(con: sqlite3.Connection) -> Optional[Tuple[float, float]]:
    xs, ys = [], []
    for (g,) in con.execute("SELECT s.geom FROM spots s WHERE s.deleted_at IS NULL AND s.geom IS NOT NULL"):
        j = blob_to_geojson(g)
        if j and j["type"] == "Point":
            xs.append(j["coordinates"][0])
            ys.append(j["coordinates"][1])
    if not xs:
        return None
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def metres(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def _point(lon: float, lat: float) -> bytes:
    return make_blob(struct.pack("<BIdd", 1, 1, float(lon), float(lat)))


def _upsert(con: sqlite3.Connection, uid: str, at: str, notes: str, origin: str, attrs: Dict[str, Any],
            geom: Optional[bytes]) -> bool:
    """Insert, or refresh a record we made before. Returns True if new."""
    now = _now()
    a = json.dumps(attrs, ensure_ascii=False)
    if con.execute("SELECT 1 FROM events WHERE uid=?", (uid,)).fetchone():
        # its place only when the record has none (one hidden before has lost it: _hide_inat)
        con.execute("UPDATE events SET at=?, notes=?, attrs=?, updated_at=?, deleted_at=NULL, geom=COALESCE(geom, ?) WHERE uid=?",
                    (at, notes, a, now, geom, uid))
        return False
    con.execute("INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, notes, origin, "
                "attrs, geom) VALUES (?,?,?,?,?, 'observation', 'farm', ?,?,?,?)",
                (uid, now, now, origin, at, notes, origin, a, geom))
    return True


# ------------------------------------------------------------------ iNaturalist
def _hidden_taxon(t: Dict[str, Any]) -> bool:
    """Threatened, or a taxon iNaturalist itself hides the place of."""
    if not t:
        return False
    cs = t.get("conservation_status") or {}
    status = str(cs.get("status") or cs.get("iucn_status") or "").upper()
    return bool(t.get("threatened") or status in THREAT or cs.get("iucn", 0) >= 20
                or str(t.get("name", "")).startswith("Elephas"))


def inat_sync(con: sqlite3.Connection, fetch: Fetch = http_json, quick: bool = False) -> Dict[str, int]:
    """Copy the owner's and the project's iNaturalist observations into the farm file. quick: only those added or
    changed since the last check (iNaturalist's updated_since), and no project totals; the automatic check every 30
    minutes is quick, and a full one runs once a day."""
    since = _meta(con, "inat_synced") if quick else None
    user = _meta(con, "inat_user")
    if not user and not _meta(con, "inat_project"):
        raise ValueError("set your iNaturalist user name or project first")
    centre = farm_centre(con)
    if centre is None:
        raise ValueError("the farm has no plants on the map yet, so sightings can't be matched to it")
    rep = {"added": 0, "updated": 0, "hidden_place": 0, "threatened": 0, "too_far": 0, "around": 0}
    # The farmer's own sightings: only those on the farm are kept.
    started = _now()
    extra = {"updated_since": since} if since else {}
    if user:
        _inat_pages(con, {"user_login": user, **extra}, centre, rep, fetch, keep_around=False)
    project = _meta(con, "inat_project")
    if project:
        # The project's sightings: on the farm (within FARM_RADIUS_M) count as the farm's own; the rest are kept
        # as "around the farm" and never counted as the farm's biodiversity.
        _inat_pages(con, {"project_id": project, **extra}, centre, rep, fetch, keep_around=True)
        if not since:
            _inat_project_totals(con, project, fetch)
            rep["neighbours"] = _inat_neighbours(con, project, fetch)
    _set(con, "inat_synced", started)      # when this check began, so nothing changed during it is missed next time
    if not since:
        _set(con, "inat_full_synced", started)
    con.commit()
    return rep


def inat_due(con: sqlite3.Connection, now: Optional[dt.datetime] = None) -> Optional[str]:
    """What the automatic check should do now: 'full' once a day, 'quick' otherwise, None when iNaturalist isn't set
    up or the farm has no place on the map yet."""
    if not (_meta(con, "inat_user") or _meta(con, "inat_project")) or farm_centre(con) is None:
        return None
    now = now or dt.datetime.now(dt.timezone.utc)
    full = _meta(con, "inat_full_synced") or _meta(con, "inat_synced")
    try:
        old = not full or now - dt.datetime.fromisoformat(full.replace("Z", "+00:00")) > dt.timedelta(hours=24)
    except ValueError:
        old = True
    return "full" if old else "quick"


def inat_feed(con: sqlite3.Connection, limit: int = 30) -> Dict[str, Any]:
    """The newest iNaturalist sightings in the farm file (on the farm and around it), newest seen first, each with
    its link, and links to the farmer's iNaturalist pages and the project."""
    user, project = _meta(con, "inat_user") or "", _meta(con, "inat_project") or ""
    items = []
    for uid, at, made, attrs in con.execute(
            "SELECT uid, at, created_at, attrs FROM events WHERE kind='observation' AND deleted_at IS NULL "
            "AND uid LIKE 'inat-%' ORDER BY at DESC, uid DESC LIMIT ?", (max(1, min(int(limit), 200)),)):
        a = json.loads(attrs or "{}")
        items.append({"id": uid[5:], "at": at, "added": made, "what": a.get("what"), "scientific": a.get("scientific"),
                      "group": a.get("group"), "where": a.get("where") or "farm", "quality": a.get("quality"),
                      "observer": a.get("observer"), "url": a.get("url") or "https://www.inaturalist.org/observations/%s" % uid[5:],
                      "photo": a.get("photo"), "photo_credit": a.get("photo_credit")})
    pstats = json.loads(_meta(con, "inat_project_stats") or "null") or {}
    links = []
    if user:
        links += [{"label": "Your profile", "url": "https://www.inaturalist.org/people/%s" % user},
                  {"label": "Your observations", "url": "https://www.inaturalist.org/observations/%s" % user}]
    if project:
        links.append({"label": pstats.get("title") or "The project", "url": "https://www.inaturalist.org/projects/%s" % project})
    return {"items": items, "links": links, "user": user, "project": project,
            "checked": _meta(con, "inat_synced"), "every_min": 30,
            "note": "Threatened species and sightings with a hidden place are never copied here."}


def _hide_inat(con: sqlite3.Connection, oid: int) -> None:
    """A sighting copied earlier whose place iNaturalist now hides, or whose kind is now threatened: our copy goes,
    with its name and exact place. The sighting itself is still on iNaturalist, and comes back here if it is shown again."""
    con.execute("UPDATE events SET deleted_at=?, updated_at=?, notes='', attrs='{\"source\": \"inaturalist\"}', geom=NULL "
                "WHERE uid=? AND (deleted_at IS NULL OR geom IS NOT NULL OR notes != '')", (_now(), _now(), "inat-%d" % oid))


def _inat_pages(con: sqlite3.Connection, query: Dict[str, Any], centre: Tuple[float, float], rep: Dict[str, int],
                fetch: Fetch, keep_around: bool) -> None:
    """Every observation matching query, paged by id. Each is filed as on the farm or around it."""
    last = 0
    for _ in range(100):  # 100 pages of 200
        q = urllib.parse.urlencode({**query, "per_page": 200, "order": "asc", "order_by": "id", "id_above": last,
                                    "locale": "en"})
        page = fetch("%s/observations?%s" % (INAT, q)).get("results", [])
        if not page:
            break
        for o in page:
            last = max(last, int(o["id"]))
            t = o.get("taxon") or {}
            if o.get("obscured") or o.get("geoprivacy") in ("obscured", "private") or o.get("taxon_geoprivacy") in ("obscured", "private"):
                rep["hidden_place"] += 1
                _hide_inat(con, int(o["id"]))
                continue
            if _hidden_taxon(t):
                rep["threatened"] += 1
                _hide_inat(con, int(o["id"]))
                continue
            c = (o.get("geojson") or {}).get("coordinates")
            if not c:
                rep["too_far"] += 1
                continue
            where = "farm" if metres(centre, (c[0], c[1])) <= FARM_RADIUS_M else "around"
            if where == "around" and not keep_around:
                rep["too_far"] += 1
                continue
            photo = (o.get("photos") or [{}])[0]
            attrs = {"source": "inaturalist", "how": "seen", "what": t.get("preferred_common_name") or t.get("name"),
                     "scientific": t.get("name"), "group": t.get("iconic_taxon_name"), "url": o.get("uri"),
                     "quality": o.get("quality_grade"), "where": where,
                     "observer": (o.get("user") or {}).get("login"), "taxon_id": t.get("id"), "rank": t.get("rank"),
                     "photo": (photo.get("url") or "").replace("/square.", "/medium.") or None,
                     "photo_credit": photo.get("attribution"), "photo_license": photo.get("license_code")}
            at = o.get("time_observed_at") or o.get("observed_on") or o.get("created_at") or _now()
            # Places "around the farm" are not stored, only that it was around.
            geom = _point(c[0], c[1]) if where == "farm" else None
            new = _upsert(con, "inat-%d" % o["id"], str(at)[:40], attrs["what"] or "", "import", attrs, geom)
            if where == "around":
                rep["around"] += 1
            rep["added" if new else "updated"] += 1
        con.commit()     # each page saved by itself: a long import never holds the farm file for long
        if len(page) < 200:
            break


def _inat_project_totals(con: sqlite3.Connection, project: str, fetch: Fetch) -> None:
    """The project's own totals as iNaturalist counts them (whole project, not only the farm)."""
    def total(path: str, extra: Dict[str, Any]) -> int:
        q = urllib.parse.urlencode({"project_id": project, "per_page": 0, **extra})
        return int(fetch("%s/%s?%s" % (INAT, path, q)).get("total_results") or 0)
    info = (fetch("%s/projects/%s" % (INAT, urllib.parse.quote(project))).get("results") or [{}])[0]
    q = urllib.parse.urlencode({"project_id": project, "per_page": 50})
    obs = fetch("%s/observations/observers?%s" % (INAT, q)).get("results", [])
    q = urllib.parse.urlencode({"project_id": project, "interval": "year", "date_field": "observed"})
    hist = (fetch("%s/observations/histogram?%s" % (INAT, q)).get("results") or {}).get("year") or {}
    q = urllib.parse.urlencode({"project_id": project})
    groups = fetch("%s/observations/iconic_taxa_species_counts?%s" % (INAT, q)).get("results", [])
    stats = {
        "project": project, "title": info.get("title"), "fetched_at": _now(),
        "url": "https://www.inaturalist.org/projects/%s" % project,
        "observations": total("observations", {}),
        "research_grade": total("observations", {"quality_grade": "research"}),
        "species": total("observations/species_counts", {}),
        "contributors": [{"login": (r.get("user") or {}).get("login"), "observations": r.get("observation_count", 0),
                          "species": r.get("species_count", 0)} for r in obs],
        "by_year": {k[:4]: v for k, v in sorted(hist.items())},
        "groups": {(g.get("taxon") or {}).get("name") or "Other": g.get("count", 0) for g in groups},
    }
    _set(con, "inat_project_stats", json.dumps(stats, ensure_ascii=False))


def inat_stats(con: sqlite3.Connection) -> Dict[str, Any]:
    """iNaturalist by year, from the farm file: on the farm and around it, kinds, research grade, who recorded."""
    years: Dict[str, Dict[str, Any]] = {}
    for at, attrs in con.execute("SELECT at, attrs FROM events WHERE kind='observation' AND deleted_at IS NULL "
                                 "AND uid LIKE 'inat-%'"):
        a = json.loads(attrs or "{}")
        w = a.get("where") or "farm"
        y = years.setdefault(at[:4], {"year": at[:4], "farm": _blank_year(), "around": _blank_year()})[w]
        y["observations"] += 1
        y["research_grade"] += a.get("quality") == "research"
        if a.get("scientific"):
            y["species"].add(a["scientific"])
        if a.get("group"):
            y["groups"].setdefault(a["group"], set()).add(a.get("scientific") or a.get("what"))
        if a.get("observer"):
            y["observers"][a["observer"]] = y["observers"].get(a["observer"], 0) + 1
    out, seen_farm = [], set()
    for k in sorted(years):
        row = years[k]
        new_here = row["farm"]["species"] - seen_farm
        seen_farm |= row["farm"]["species"]
        for w in ("farm", "around"):
            d = row[w]
            d["kinds"] = len(d.pop("species"))
            d["groups"] = {g: len(v) for g, v in d["groups"].items()}
        row["farm"]["new_kinds"] = len(new_here)
        row["farm"]["kinds_so_far"] = len(seen_farm)
        out.append(row)
    return {"years": out, "project": json.loads(_meta(con, "inat_project_stats") or "null"),
            "radius_m": FARM_RADIUS_M}


def _blank_year() -> Dict[str, Any]:
    return {"observations": 0, "research_grade": 0, "species": set(), "groups": {}, "observers": {}}


def _inat_neighbours(con: sqlite3.Connection, project: str, fetch: Fetch) -> int:
    q = urllib.parse.urlencode({"project_id": project, "per_page": 500, "locale": "en"})
    res = fetch("%s/observations/species_counts?%s" % (INAT, q)).get("results", [])
    out, hidden = [], 0
    for r in res:
        t = r.get("taxon") or {}
        if _hidden_taxon(t):
            hidden += 1
            continue
        ph = t.get("default_photo") or {}
        out.append({"what": t.get("preferred_common_name") or t.get("name"), "scientific": t.get("name"),
                    "group": t.get("iconic_taxon_name"), "count": r.get("count", 0),
                    "photo": ph.get("medium_url"), "photo_credit": ph.get("attribution")})
    _set(con, "inat_neighbours", json.dumps({"project": project, "fetched_at": _now(), "species": out,
                                             "threatened_left_out": hidden}, ensure_ascii=False))
    return len(out)


# ------------------------------------------------------------------ Hear The Wild
def htw_parts(link: str) -> Tuple[str, str]:
    """'https://hearthewild.org/p/<token>' (or any share link) -> (base, token)."""
    u = urllib.parse.urlsplit(link if "://" in link else "https://hearthewild.org/p/" + link)
    m = re.search(r"/(?:p|share|s)/([A-Za-z0-9_-]{6,})", u.path)
    if u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("the share link must start with https://")
    if not m or not u.hostname:
        raise ValueError("paste the place's share link from Hear The Wild")
    return "%s://%s" % (u.scheme, u.netloc), m.group(1)


def htw_sync(con: sqlite3.Connection, fetch: Fetch = http_json) -> Dict[str, int]:
    link = _meta(con, "htw_link")
    if not link:
        raise ValueError("paste the Hear The Wild share link first")
    base, token = htw_parts(link)
    api = "%s/api/public/%s" % (base, urllib.parse.quote(token))
    days = fetch(api + "/days").get("days", [])[:HTW_DAYS]
    have = {r[0] for r in con.execute("SELECT day FROM listening WHERE source='hearthewild'")}
    rep = {"days": 0, "added": 0, "updated": 0, "threatened": 0}
    for i, day in enumerate(days):
        if day in have and i > 1:  # today and yesterday may still change; older days are settled
            continue
        s = fetch("%s/summary?day=%s" % (api, day))
        rep["days"] += 1
        _sound_day(con, day, s)
        # One source per day: this day from a recorder read directly (birds.py) goes.
        con.execute("DELETE FROM sound_hours WHERE day=? AND source != 'hearthewild'", (day,))
        con.execute("UPDATE events SET deleted_at=?, updated_at=? WHERE (uid LIKE ? OR uid LIKE ?) AND deleted_at IS NULL",
                    (_now(), _now(), "bng-%s-%%" % day, "bnp-%s-%%" % day))
        for sp in s.get("species", []):
            tr = sp.get("traits") or {}
            if _status(con, str(sp.get("scientific_name") or ""), tr) in THREAT:
                rep["threatened"] += 1
                continue
            if tr.get("domestic"):
                continue
            bid = re.sub(r"[^A-Za-z0-9]", "", str(sp.get("birdnet_id") or sp.get("scientific_name") or ""))[:40]
            if not bid:
                continue
            first = sp.get("first_ts")
            at = (_dt.datetime.fromtimestamp(first, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                  if isinstance(first, (int, float)) else day)
            attrs = {"source": "hearthewild", "how": "heard", "what": sp.get("common_name"),
                     "scientific": sp.get("scientific_name"), "group": sp.get("group"), "day": day,
                     "detections": sp.get("events")}
            ph = sp.get("photo")
            if isinstance(ph, dict) and isinstance(ph.get("url"), str):
                attrs["photo"] = ph["url"] if ph["url"].startswith("https://") else base + "/" + ph["url"].lstrip("/")
                attrs["photo_credit"] = ph.get("credit")
            new = _upsert(con, "htw-%s-%s" % (day, bid), at, sp.get("common_name") or "", "birds", attrs, None)
            rep["added" if new else "updated"] += 1
    _set(con, "htw_synced", _now())
    con.commit()
    return rep


# What a species does, kept from Hear The Wild's answer (roles from AVONET, CC BY 4.0; status from IUCN via
# Wikidata, CC0). The State of India's Birds block is left out until its licence is checked for commercial use.
TRAIT_KEYS = ("job", "job_text", "pest_patrol", "family", "crop_note", "eats", "diet_niche", "habitat", "lifestyle",
              "movement", "movement_text", "status", "status_level", "mass_g", "domestic", "services")


def hidden_id(scientific: str) -> str:
    """A stable stand-in for a threatened species: lets it be counted day after day without ever naming it."""
    return "x" + hashlib.sha1(("farmstories:" + scientific).encode()).hexdigest()[:12]


def _words(name: str) -> List[str]:
    return re.findall(r"\w+", name.lower())


@lru_cache(maxsize=4096)          # worked out from the name alone; the same few hundred names come with every record
def _mark(name: str) -> str:
    return hidden_id(" ".join(_words(name)))


class Hidden(set):
    """Names that are never shown: plain lower-case names (kinds marked sensitive), and marks made from the names of
    threatened kinds, which the farm file never holds as words."""

    def __contains__(self, name: object) -> bool:
        return set.__contains__(self, name) or (isinstance(name, str) and bool(name)
                                                and set.__contains__(self, _mark(name)))

    def said_in(self, text: Optional[str]) -> bool:
        """Is any of them named anywhere in a text (one or several of the kind)?"""
        low = (text or "").lower()
        if not self or not low:
            return False
        if any(n in low for n in self):
            return True
        ws = _words(low)
        return any(hidden_id(x) in self for n in range(1, 6) for i in range(len(ws) - n + 1)
                   for x in [" ".join(ws[i:i + n])] for x in {x, re.sub(r"e?s$", "", x), re.sub(r"s$", "", x)})


def _keep_hidden(con: sqlite3.Connection, sci: str, common: Optional[str], status: str) -> None:
    """Remember that a kind is threatened, without its name, and hide what was kept by name before its status was
    known: the calls stay, counted unnamed, and its daily 'heard' sightings are put away."""
    hid, now = hidden_id(sci), _now()
    old = con.execute("SELECT common FROM species_traits WHERE scientific=?", (sci,)).fetchone()
    was = con.execute("SELECT traits FROM species_traits WHERE scientific=?", (hid,)).fetchone()
    names = set(json.loads(was[0]).get("names") or []) if was else set()
    names |= {hidden_id(" ".join(_words(n))) for n in (sci, common, old and old[0]) if n}
    con.execute("INSERT OR REPLACE INTO species_traits VALUES (?,NULL,?,?)",
                (hid, json.dumps({"status": status, "names": sorted(names)}), now))
    con.execute("DELETE FROM species_traits WHERE scientific=?", (sci,))
    n = con.execute("UPDATE OR REPLACE sound_hours SET bid=?, scientific=NULL, common=NULL WHERE scientific=?", (hid, sci)).rowcount
    if n or old:
        con.execute("UPDATE events SET deleted_at=?, updated_at=? WHERE kind='observation' AND origin='birds' "
                    "AND deleted_at IS NULL AND json_extract(attrs, '$.scientific')=?", (now, now, sci))


def _status(con: sqlite3.Connection, sci: str, tr: Dict[str, Any]) -> Optional[str]:
    """A kind's status from this answer, else the one kept for a threatened kind: an answer without a status never
    brings a hidden name back."""
    if tr.get("status"):
        return tr["status"]
    r = con.execute("SELECT traits FROM species_traits WHERE scientific=?", (hidden_id(sci),)).fetchone()
    return json.loads(r[0]).get("status") if r else None


def unchecked(con: sqlite3.Connection) -> set:
    """Scientific names heard by a recorder read directly (BirdNET-Go, BirdNET-Pi) whose status nobody has looked up."""
    return {r[0] for r in con.execute(
        "SELECT DISTINCT h.scientific FROM sound_hours h LEFT JOIN species_traits t ON t.scientific=h.scientific "
        "WHERE h.source IN ('birdnet-go', 'birdnet-pi') AND h.scientific IS NOT NULL AND COALESCE(t.traits, '{}')='{}'")}


ASK_AGAIN_DAYS = 30


def check_names(con: sqlite3.Connection, fetch: Fetch = http_json, today: Optional[dt.date] = None, most: int = 60) -> int:
    """Look up the status of birds nobody has checked, on iNaturalist (only the bird's scientific name is sent, never
    anything about the farm). A threatened one loses its name here; the others are marked checked. One iNaturalist
    doesn't know stays unchecked and is asked about again after a month. Returns how many were answered."""
    day = (today or dt.date.today()).isoformat()
    again = ((today or dt.date.today()) - dt.timedelta(days=ASK_AGAIN_DAYS)).isoformat()
    tried = {k: v for k, v in json.loads(_meta(con, "birds_asked") or "{}").items() if v > again}
    done = 0
    for sci in sorted(unchecked(con) - set(tried))[:most]:
        q = urllib.parse.urlencode({"taxon_name": sci, "per_page": 30, "locale": "en"})
        res = fetch("%s/observations/species_counts?%s" % (INAT, q)).get("results", [])
        t = next((x for x in ((r.get("taxon") or {}) for r in res) if str(x.get("name") or "").lower() == sci.lower()), None)
        if t is None:
            tried[sci] = day
            _set(con, "birds_asked", json.dumps(tried))
        elif _hidden_taxon(t):
            common = con.execute("SELECT max(common) FROM sound_hours WHERE scientific=?", (sci,)).fetchone()[0]
            cs = str((t.get("conservation_status") or {}).get("status") or "").upper()
            _keep_hidden(con, sci, common, cs if cs in THREAT else "VU")
            done += 1
        else:
            con.execute("INSERT OR REPLACE INTO species_traits VALUES (?,?,?,?)",
                        (sci, None, json.dumps({"checked": "inaturalist"}), _now()))
            done += 1
        con.commit()     # each answer by itself, so the farm file is never held while waiting for the next
    return done


def _sound_day(con: sqlite3.Connection, day: str, s: Dict[str, Any], source: str = "hearthewild") -> None:
    """One day's calls by species and hour. Threatened species are kept only as unnamed counts."""
    con.execute("DELETE FROM sound_hours WHERE day=? AND source=?", (day, source))
    now = _now()
    for sp in s.get("species", []):
        tr = sp.get("traits") or {}
        if tr.get("domestic") or sp.get("group") in ("Anthropogenic", "Music", "Weather", "Geophony", "Human"):
            continue
        sci = str(sp.get("scientific_name") or "")
        hours = [int(h or 0) for h in (sp.get("hours") or [0] * 24)][:24]
        hours += [0] * (24 - len(hours))
        calls = int(sp.get("events") or sum(hours))
        if not sci or calls <= 0:
            continue
        status = _status(con, sci, tr)
        if status in THREAT:
            _keep_hidden(con, sci, sp.get("common_name"), status)
            row = (day, hidden_id(sci), None, None, sp.get("group"), json.dumps(hours), calls, sp.get("max_confidence"), source)
        else:
            row = (day, sci, sci, sp.get("common_name"), sp.get("group"), json.dumps(hours), calls,
                   sp.get("max_confidence"), source)
            if source == "hearthewild":     # a recorder read directly says nothing about the kind: what is kept stays
                keep = {k: tr.get(k) for k in TRAIT_KEYS if tr.get(k) is not None}
                con.execute("INSERT OR REPLACE INTO species_traits VALUES (?,?,?,?)",
                            (sci, sp.get("common_name"), json.dumps(keep, ensure_ascii=False), now))
                con.execute("DELETE FROM species_traits WHERE scientific=?", (hidden_id(sci),))   # no longer threatened
        con.execute("INSERT OR REPLACE INTO sound_hours VALUES (?,?,?,?,?,?,?,?,?)", row)
    # How long the place was listened to: the public summary has no audio hours, so count the hours that heard
    # anything (marked estimated: a quiet night hour looks the same as the mic being off).
    heard = sum(1 for h in s.get("hourly", []) if (h.get("events") or 0) > 0)
    con.execute("INSERT OR REPLACE INTO listening VALUES (?,?,?,?,?)", (day, heard, None, "estimated", source))


WEATHER_KEYS = ("t_min", "t_max", "t_mean", "rain_mm", "humidity", "wind_ms", "hours_logged")


def weather(con: sqlite3.Connection, since: str = "", until: str = "9999", fill: bool = True) -> List[Dict[str, Any]]:
    """Daily weather in a period [since, until), oldest first: ONE a day. The farm's own station (uid wx-<day>) comes
    first, whatever part of the day it logged; Hear The Wild's copy of it (htwx-<day>) only fills days the station
    record is missing. Days with no station record at all are filled from NASA POWER's estimate for the area (how
    'estimated'), the same rule as the weather card and the Weather page. Both station copies are kept in the file
    for the same days, so adding up every record counted that rain twice."""
    from . import counts as _c
    days: Dict[str, tuple] = {}
    lo = since[:10] if since else ""
    hi = until[:10] if until and until[:4] != "9999" else "9999"
    for uid, at, attrs in con.execute("SELECT uid, at, attrs FROM events WHERE kind='weather' AND origin='station' "
                                      "AND deleted_at IS NULL AND at >= ? AND at < ? ORDER BY at", (lo, hi)):
        a = json.loads(attrs or "{}")
        rank = 2 if uid.startswith("wx-") else 1 if a.get("how") == "measured" else 0
        d = at[:10]
        if d not in days or rank > days[d][0]:
            days[d] = (rank, dict({k: a.get(k) for k in WEATHER_KEYS}, day=d, how=a.get("how")))
    from .history import _nasa_days, use_online
    if fill and use_online(con):          # unless the farmer left NASA's estimates out (as history.daily)
        end = min(hi, _c.next_day(_c.today(con).isoformat()))
        for d, (rain, tmax, tmin) in _nasa_days(con).items():
            if d in days or d < lo or d >= end or rain is None:
                continue
            days[d] = (-1, {"t_min": tmin, "t_max": tmax, "t_mean": None, "rain_mm": rain, "humidity": None,
                            "wind_ms": None, "hours_logged": None, "day": d, "how": "estimated"})
    return [days[d][1] for d in sorted(days)]


# ------------------------------------------------------------------ reading back
def sightings(con: sqlite3.Connection, since: str = "", until: str = "9999", limit: int = 500,
              around: bool = False) -> Dict[str, Any]:
    """Everything seen or heard on the farm in a period, newest first, plus neighbours.
    iNaturalist sightings "around the farm" are left out unless around is True."""
    from . import counts as _c
    tz = _c.tz_minutes(con)
    lo = (dt.date.fromisoformat(since[:10]) - dt.timedelta(days=1)).isoformat() if len(since) >= 10 else since
    hi = _c.next_day(until[:10]) if len(until) >= 10 else until
    rows = con.execute(
        "SELECT uid, at, notes, attrs FROM events e WHERE kind='observation' AND at >= ? AND at < ? AND %s "
        "ORDER BY at DESC" % _c.live_event_sql("e"), (lo, hi))
    out = []
    for uid, at, notes, attrs in rows:
        if len(out) >= limit:
            break
        a = json.loads(attrs or "{}")
        day = a.get("day") or _c.local_day(at, tz)
        if day < since[:10] or day >= until[:10]:
            continue
        src = a.get("source") or ("journal" if a.get("journal_uid") else "log")
        if a.get("where") == "around" and not around:
            continue
        if src in ("journal", "log") and not a.get("what") and a.get("how") != "seen":
            continue
        out.append({"uid": uid, "at": at, "what": a.get("what") or notes, "scientific": a.get("scientific"),
                    "group": a.get("group"), "source": src, "how": a.get("how") or "seen", "photo": a.get("photo"),
                    "photo_credit": a.get("photo_credit"), "url": a.get("url"), "detections": a.get("detections"),
                    "day": day, "quality": a.get("quality"),
                    "where": a.get("where") or "farm", "observer": a.get("observer")})
    nb = json.loads(_meta(con, "inat_neighbours") or "null")
    return {"sightings": out, "neighbours": nb}


WORK = ("mulched", "pruned", "watered", "input_applied", "harvest", "pest", "disease", "died", "planted", "measured")


JOB_LABEL = {"insects": "Insect hunter", "hunters": "Rat and reptile hunter", "wetland": "Wetland hunter",
             "fruit": "Fruit eater and seed planter", "seeds": "Seed eater", "nectar": "Pollinator",
             "cleanup": "Clean-up crew", "allround": "All-rounder", "plants": "Plant eater"}
# For animals without traits (most of iNaturalist's): a job only where the whole group does it, worded as such.
GROUP_JOBS = [
    (r"\bbees?\b|xylocopa|apis\b", "nectar", "Bees carry pollen from flower to flower"),
    (r"butterfl|moth\b|moths\b|skipper", "nectar", "Butterflies and moths visit flowers for nectar and carry pollen"),
    (r"dragonfl|damselfl", "insects", "Dragonflies catch mosquitoes and flies on the wing"),
    (r"ladybird|lady beetle|coccinell", "insects", "Ladybirds eat aphids and scale insects"),
    (r"spider", "insects", "Spiders catch insects in webs and on the ground"),
    (r"\bsnake\b|keelback|cobra|krait|python", "hunters", "Snakes eat rats, frogs and lizards"),
    (r"mongoose", "hunters", "Mongooses hunt rats and snakes"),
    (r"\bfrog|\btoad", "insects", "Frogs and toads eat insects, slugs and snails"),
    (r"lizard|skink|gecko|chameleon|calotes", "insects", "Lizards eat insects"),
    (r"earthworm", "plants", "Earthworms turn fallen leaves into soil"),
    (r"\bbat\b|bats\b", "insects", "Bats eat night-flying insects"),
]


def job_of(con: sqlite3.Connection, scientific: Optional[str], what: str, cache: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """The work a kind does on the farm: from its traits (Hear The Wild, AVONET roles), else from its group."""
    if scientific:
        if scientific not in cache:
            r = con.execute("SELECT traits FROM species_traits WHERE scientific=?", (scientific,)).fetchone()
            cache[scientific] = json.loads(r[0]) if r else {}
        tr = cache[scientific]
        if tr.get("job") in JOB_LABEL:
            return {"job": tr["job"], "label": JOB_LABEL[tr["job"]], "text": tr.get("job_text") or "", "by": "traits"}
    for rx, job, text in GROUP_JOBS:
        if re.search(rx, "%s %s" % (what, scientific or ""), re.I):
            return {"job": job, "label": JOB_LABEL[job], "text": text, "by": "group"}
    return None


def kind(con: sqlite3.Connection, name: str) -> Optional[Dict[str, Any]]:
    """One kind's own page: what it does on the farm, when it calls (by hour and by month), when it was first and
    last recorded, and every sighting. From the farm file only."""
    key = (name or "").strip().lower()
    if not key:
        return None
    seen = [x for x in sightings(con, "", "9999", 100000)["sightings"]
            if (x["what"] or "").strip().lower() == key or (x.get("scientific") or "").lower() == key]
    sci = next((x["scientific"] for x in seen if x.get("scientific")), None)
    rows = con.execute("SELECT day, scientific, common, grp, hours, calls, best, source, bid FROM sound_hours WHERE "
                       "lower(common)=? OR lower(scientific)=? OR (? IS NOT NULL AND scientific=?) ORDER BY day",
                       (key, key, sci, sci)).fetchall()
    if not seen and not rows:
        return None
    sci = sci or next((r[1] for r in rows if r[1]), None)
    what = next((r[2] for r in rows if r[2]), None) or (seen[0]["what"] if seen else name)
    hourly, months, days, best, sources = [0] * 24, {}, set(), 0.0, set()
    for day, _s, _c, _g, hours, calls, b, src, _bid in rows:
        for h, n in enumerate(json.loads(hours or "[]")[:24]):
            hourly[h] += n
        months[day[:7]] = months.get(day[:7], 0) + calls
        days.add(day)
        best = max(best, b or 0)
        sources.add(src or "microphone")
    tr = {}
    if sci:
        r = con.execute("SELECT traits FROM species_traits WHERE scientific=?", (sci,)).fetchone()
        tr = json.loads(r[0]) if r else {}
    photo = next(((x["photo"], x["photo_credit"]) for x in seen if x.get("photo")), (None, None))
    all_days = sorted(days | {x["day"] for x in seen})
    peak = max(range(24), key=lambda h: hourly[h]) if any(hourly) else None
    keep = ("eats", "habitat", "movement_text", "family", "crop_note", "status", "mass_g")
    out = {
        "what": what, "scientific": sci, "group": next((r[3] for r in rows if r[3]), None) or (seen[0]["group"] if seen else None),
        "job": job_of(con, sci, what, {}), "traits": {k: tr[k] for k in keep if tr.get(k) not in (None, "")},
        "photo": photo[0], "photo_credit": photo[1],
        "first": all_days[0] if all_days else None, "last": all_days[-1] if all_days else None,
        "days_heard": len(days), "calls": sum(months.values()), "best": round(best, 2) if best else None,
        "hourly": hourly, "peak_hour": peak, "months": [{"month": m, "calls": n} for m, n in sorted(months.items())],
        "sources": sorted(sources), "sightings": seen[:60], "seen_times": len(seen),
    }
    out["bid"] = next((m.group(1) for x in seen if x["source"] == "hearthewild"
                       for m in [re.match(r"^htw-\d{4}-\d{2}-\d{2}-(BN\d+)$", x["uid"])] if m), None)
    out["links"] = _kind_links(con, sci, out["bid"])
    return out


HTW_CARD_TTL = 12 * 3600
_htw_cards: Dict[str, Any] = {}


def htw_card(con: sqlite3.Connection, bid: str, fetch: Fetch = http_json) -> Dict[str, Any]:
    """What Hear The Wild's page says about one bird, read through the farm's own share link (public, read-only),
    for a card inside the app with a link to the page. Kept for 12 hours. The State of India's Birds block is left
    out until its licence is checked for commercial use."""
    if not re.match(r"^BN\d{1,8}$", bid or ""):
        raise ValueError("a Hear The Wild bird id looks like BN08311")
    link = _meta(con, "htw_link")
    if not link:
        raise ValueError("no Hear The Wild share link yet: paste it on the Nature page")
    base, token = htw_parts(link)
    key = "%s|%s" % (token, bid)
    hit = _htw_cards.get(key)
    if hit and _dt.datetime.now().timestamp() - hit[0] < HTW_CARD_TTL:
        return hit[1]
    api = "%s/api/public/%s/species/%s" % (base, urllib.parse.quote(token), bid)
    sp = fetch(api)
    try:
        about = fetch(api + "/about")
    except Exception:  # noqa: BLE001 - the card still shows without the summary
        about = {}
    tr = sp.get("traits") or {}
    if tr.get("status") in THREAT:
        raise PermissionError("this bird's details aren't shown: it is a threatened species")
    absu = lambda u: (u if str(u).startswith("https://") else base + "/" + str(u).lstrip("/")) if u else None  # noqa: E731
    pic = lambda d: ({"url": absu(d.get("url")), "credit": d.get("credit") or d.get("artist"), "license": d.get("license"),  # noqa: E731
                      "license_url": d.get("license_url"), "source": d.get("source")} if isinstance(d, dict) and d.get("url") else None)
    keep = ("job_text", "eats", "habitat", "movement_text", "status_text", "status_level", "crop_note", "watch_out",
            "family", "mass_g")
    card = {
        "bid": bid, "common": sp.get("common_name"), "scientific": sp.get("scientific_name"),
        "photo": pic(sp.get("photo")), "art": pic(sp.get("art")),
        "about": (about.get("extract") or "")[:1200] or None, "wikipedia": about.get("wikipedia"),
        "ebird": ("https://ebird.org/species/%s" % urllib.parse.quote(about["ebird"])) if about.get("ebird") else None,
        "traits": {k: tr[k] for k in keep if tr.get(k) not in (None, "")},
        "calls_total": sp.get("events_total"), "last_7_days": sp.get("events_by_day") or {},
        "hours_recent": sp.get("hours_recent") or [],
        "page": "%s/share/%s/bird/%s" % (base, token, bid), "fetched": _now(),
    }
    _htw_cards[key] = (_dt.datetime.now().timestamp(), card)
    return card


def _kind_links(con: sqlite3.Connection, sci: Optional[str], bid: Optional[str]) -> List[Dict[str, str]]:
    """Where to read more: the farm's own Hear The Wild page for a bird it heard (through the farm's share link, so
    it opens without signing in), and iNaturalist's page for any kind. Links only: nothing is fetched from them."""
    out = []
    link = (_meta(con, "htw_link") or "").strip()
    m = re.match(r"^(https://[^/]+/share/[A-Za-z0-9_-]+)", link)
    if m and bid:
        out.append({"name": "Hear The Wild", "text": "This bird on your farm's Hear The Wild page",
                    "url": "%s/bird/%s" % (m.group(1), urllib.parse.quote(bid, safe=""))})
    if sci:
        out.append({"name": "iNaturalist", "text": "About this kind on iNaturalist",
                    "url": "https://www.inaturalist.org/taxa/search?q=%s" % urllib.parse.quote(sci)})
    return out


def period(con: sqlite3.Connection, since: str, until: str) -> Dict[str, Any]:
    """Everything a report needs for one period [since, until): the farm's own days, from the farm file only.
    Wild kinds follow nature.wild_kinds (the same rule as the Nature pages and Home): one kind per scientific name;
    threatened kinds counted but never named (`unnamed`); every record added up, however many there are. Birds whose
    status nobody has looked up yet come apart (`unchecked`): the farm's own screens may show them, a report never."""
    from . import counts as _c
    from . import nature as _nature
    tz = _c.tz_minutes(con)
    first = since[:10] if len(since) >= 10 else (since + "-01-01")[:10] if since else ""
    if len(until) >= 10:
        last = (dt.date.fromisoformat(until[:10]) - dt.timedelta(days=1)).isoformat()
    else:
        last = "9999-12-31" if not until or until[:4] == "9999" else \
            (dt.date.fromisoformat((until + "-01-01")[:10]) - dt.timedelta(days=1)).isoformat()
    recs = _nature.wild_records(con, first, last, own=True)
    kinds = _nature.wild_kinds(recs)
    # a picture for heard kinds: any photo of that kind on the farm (Hear The Wild's first, then sightings)
    pics: Dict[str, tuple] = {}
    need = {(k["scientific"] or k["name"] or "").lower() for k in kinds.values() if not k["hidden"] and not k["photo"]} - {""}
    for which in ("uid >= 'htw-' AND uid < 'htw.' ORDER BY +fid", "uid NOT LIKE 'htw-%' ORDER BY fid"):
        if not need:
            break
        done: set = set()              # the same kind comes back day after day: its picture is read once
        for said, attrs in con.execute("SELECT json_extract(attrs, '$.scientific', '$.what'), attrs FROM events "
                                       "WHERE kind='observation' AND deleted_at IS NULL AND attrs LIKE '%\"photo\"%' AND " + which):
            if said in done:
                continue
            x = json.loads(attrs or "{}")
            if x.get("photo"):
                done.add(said)
            for k in ((x.get("scientific") or "").strip().lower(), (x.get("what") or "").strip().lower()):
                if k and x.get("photo") and k not in pics:
                    pics[k] = (x["photo"], x.get("photo_credit"))
                    need.discard(k)
            if not need:
                break                  # every kind has its picture: the rest of the years needn't be read
    cache: Dict[str, Any] = {}
    species: List[Dict[str, Any]] = []
    waiting: List[Dict[str, Any]] = []      # birds whose status isn't looked up yet: for the farm's own screens only
    groups: Dict[str, int] = {}
    jobs: Dict[str, Dict[str, Any]] = {}
    unnamed = 0
    for k in kinds.values():
        groups[k["group"] or "Other"] = groups.get(k["group"] or "Other", 0) + 1
        if k["hidden"]:
            unnamed += 1
            continue
        how = sorted(({"heard"} if "heard" in k["how"] else set()) | (k["said"] if k["how"] - {"heard"} else set()))
        photo = (k["photo"], k["photo_credit"]) if k["photo"] else pics.get((k["scientific"] or "").lower()) or pics.get((k["name"] or "").lower(), (None, None))
        d = {"what": k["name"] or k["scientific"] or k["key"], "group": k["group"], "how": how,
             "times": k["records"],
             "photo": photo[0], "photo_credit": photo[1], "detections": k["heard_calls"], "scientific": k["scientific"]}
        d["job"] = job_of(con, d["scientific"], d["what"], cache)
        if d["job"]:
            j = jobs.setdefault(d["job"]["job"], {"job": d["job"]["job"], "label": d["job"]["label"], "kinds": 0, "detections": 0})
            j["kinds"] += 1
            j["detections"] += d["detections"]
        (waiting if k["unchecked"] else species).append(d)
    species.sort(key=lambda d: (-d["times"], d["what"]))
    waiting.sort(key=lambda d: (-d["times"], d["what"]))

    live = _c.live_event_sql("e")
    day = _c.local_day_sql("e.at", tz)
    lo = (dt.date.fromisoformat(first) - dt.timedelta(days=1)).isoformat() if first else ""
    hi = _c.next_day(last) if last[:4] != "9999" else "9999"
    work: Dict[str, int] = {}
    for kind, n in con.execute(
            "SELECT kind, count(*) FROM events e WHERE %s AND origin != 'import' AND at >= ? AND at < ? "
            "AND %s BETWEEN ? AND ? AND kind IN (%s) GROUP BY kind" % (live, day, ",".join("?" * len(WORK))),
            (lo, hi, first, last, *WORK)):
        work[kind] = n
    planted = _c.planted_between(con, first, _c.next_day(last) if last[:4] != "9999" else "9999")

    # Plant health at each living plant's latest check; a row of several plants counts each one.
    health = {"healthy": 0, "not_healthy": 0, "unknown": 0, "by_status": {}}
    for attrs, n in con.execute(
            "SELECT (SELECT e.attrs FROM events e WHERE e.subject_type='planting' AND e.subject_uid=p.uid "
            "AND e.kind='measured' AND e.deleted_at IS NULL ORDER BY e.at DESC, e.fid DESC LIMIT 1), COALESCE(p.count, 1) "
            "FROM plantings p LEFT JOIN species sp ON sp.uid=p.species_uid "
            "WHERE p.status='alive' AND p.deleted_at IS NULL AND COALESCE(sp.sensitive,0)=0"):
        raw = str(json.loads(attrs or "{}").get("health_status") or "").strip()
        h = raw.lower()
        health["unknown" if not h else "healthy" if h == "healthy" else "not_healthy"] += n
        if raw:
            health["by_status"][raw] = health["by_status"].get(raw, 0) + n

    jday = _c.local_day_sql("j.at", tz)
    hunches = [r[0] for r in con.execute(
        "SELECT i.summary FROM journal_items i JOIN journal j ON j.uid=i.journal_uid WHERE i.kind='hunch' "
        "AND i.status != 'skipped' AND i.deleted_at IS NULL AND j.deleted_at IS NULL AND %s BETWEEN ? AND ? "
        "ORDER BY j.at" % jday, (first, last))]
    entries = con.execute("SELECT count(*) FROM journal j WHERE deleted_at IS NULL AND kind IS NULL AND %s BETWEEN ? AND ?" % jday,
                          (first, last)).fetchone()[0]
    wx = weather(con, first, _c.next_day(last) if last[:4] != "9999" else "9999")
    rain = [w["rain_mm"] for w in wx if isinstance(w.get("rain_mm"), (int, float))]
    lows = [w["t_min"] for w in wx if isinstance(w.get("t_min"), (int, float))]
    highs = [w["t_max"] for w in wx if isinstance(w.get("t_max"), (int, float))]
    return {
        "since": since, "until": until, "first": first, "last": last,
        "species": species, "unchecked": waiting, "kinds": len(kinds), "unnamed": unnamed, "groups": groups,
        "calls": sum(r["calls"] for r in recs if r["how"] == "heard"),
        "jobs": sorted(jobs.values(), key=lambda j: -j["kinds"]),
        "seen": sum(1 for r in recs if r["how"] != "heard" and r.get("said") == "seen"),
        "heard_days": len({r["day"] for r in recs if r["how"] == "heard"}),
        "work": work, "planted": planted, "health": health, "hunches": hunches, "journal_entries": entries,
        "weather": {"days": wx, "rain_mm": round(sum(rain), 1) if rain else None,
                    "rain_days": sum(1 for r in rain if r >= 1), "low": min(lows) if lows else None,
                    "high": max(highs) if highs else None,
                    "measured_days": sum(1 for w in wx if w["how"] == "measured")},
    }
