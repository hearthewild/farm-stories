"""Bring a farmOS history into an existing farm file (bundle from importers/farmos_dump.py).

What comes in, and how:
- Planting logs ("Plant Avocado Sapling", one per plant, with a map point): matched to the plant of the same kind
  whose spot is nearest, within MATCH_M metres, each plant used once. The plant gets a 'planted' event with the
  date, where it came from and the photos. Its planting date on the map is NOT changed: a different date is listed
  in the report for the farmer to decide. A planting with no plant near enough becomes a new plant at that point,
  marked as coming from farmOS so it can be checked on the map.
- Groves and land, buildings, water, compost: matched to areas by name, otherwise added with their shape.
- Equipment and sensors: added as spots (no place), their notes and documents kept.
- Other logs (manure, weeding, battery water, observations, weather notes): events on their grove or the farm,
  with quantities and photos.
- Files: photos become media; documents (PDF, ZIP, spreadsheets, CSV) are kept as private documents. Land and
  money records (deeds, tax receipts, bills, invoices, directories) are marked land_record: they never leave the
  farm file (not in reports, not sent to any AI, not shared with Hear The Wild).

Every record keeps its farmOS id in its uid ('farmos-log-<id>', 'farmos-asset-<id>', 'farmos-file-<id>-<event>'),
so importing again adds only what is new. Dates are farmOS times shown in the farm's own time zone (Settings ›
Location; India's if the farm has none yet).

Any farm, not only the one this was first written for:
- farmOS's log types decide what each log becomes: a seeding or transplanting of a plant is a planting; a harvest is a
  harvest lot (Harvests page) on that plant; an input is feeding; maintenance, observations and lab tests keep their
  meaning. An activity is "work", or what its name says (weeding, manure, ...). A log not done yet is a to-do.
- A plant asset with no planting log is still a plant: at the place and point farmOS last moved it to.
- A land asset of type "property" (or the only land asset) is the whole farm; fields, beds and paddocks are areas.
- A plant's kind is its farmOS plant type ("Tomato"), unless the type only says its form ("Tree"): then its name.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import struct
from typing import Any, Dict, List, Optional, Tuple

from .. import book as _book
from .farmos_api import inside as _inside
from ..gpkg import blob_to_geojson, make_blob

MATCH_M = 12.0
# A plant type that only says what form the plant takes: its kind is then in the plant's name.
FORM_WORDS = {"tree", "trees", "timber", "shrub", "shrubs", "climber", "climbers", "vine", "vines", "herb", "herbs",
              "grass", "grasses", "palm", "palms", "creeper", "bush", "vegetable", "vegetables", "fruit", "fruits",
              "flower", "flowers", "medicinal", "other", "plant", "plants", "crop", "crops"}
# farmOS log type -> event kind (an activity is decided by its name, below)
TYPE_KIND = {"input": "input_applied", "maintenance": "maintenance", "observation": "observation",
             "lab_test": "measured", "medical": "observation", "birth": "observation", "purchase": "work", "sale": "work"}
PLANTING_TYPES = ("seeding", "transplanting")
UNIT_KG = {"kg": 1.0, "kgs": 1.0, "kilogram": 1.0, "kilograms": 1.0, "g": 0.001, "gram": 0.001, "grams": 0.001,
           "lb": 0.45359237, "lbs": 0.45359237, "pound": 0.45359237, "pounds": 0.45359237, "t": 1000.0,
           "tonne": 1000.0, "tonnes": 1000.0, "ton": 1000.0, "tons": 1000.0, "quintal": 100.0, "quintals": 100.0,
           "oz": 0.028349523, "ounce": 0.028349523, "ounces": 0.028349523}
PRIVATE_DOC = re.compile(r"deed|tax|receipt|invoice|bill|directory|developer|our docs|sale|patta|khata|survey|"
                         r"architecture|interior|fence|borewell", re.I)
WORK = [  # (pattern on the log name, event kind)
    (r"^prepare manure|manure with|initial preparation of manure", "compost_made"),
    (r"^distribute manure|^(spread|apply|applied) (manure|compost|mulch)", "input_applied"),
    (r"^weeding|^weed\b", "weeded"),
    (r"^prun(e|ing)\b", "pruned"),
    (r"^mulch(ing)?\b", "mulched"),
    (r"^water(ing)?\b|^irrigat", "watered"),
    (r"distilled water|clean solar|junction box", "maintenance"),
]


# ------------------------------------------------------------------ small helpers
def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def farm_zone(con: sqlite3.Connection) -> dt.tzinfo:
    """The farm's own clock: its named zone (summer time and all) when it has one, else its fixed offset."""
    from ..counts import TZ_KEYS, tz_minutes
    for k in TZ_KEYS:
        try:
            r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
        except sqlite3.OperationalError:
            break
        v = str(r[0]).strip().strip('"') if r and r[0] else ""
        if "/" in v:
            try:
                from zoneinfo import ZoneInfo
                return ZoneInfo(v)
            except Exception:  # noqa: BLE001 - not a zone this computer knows: use the offset
                pass
    return dt.timezone(dt.timedelta(minutes=tz_minutes(con)))


def _kg(q: Dict[str, Any]) -> Optional[float]:
    f = UNIT_KG.get((q.get("unit") or "").strip().lower().rstrip("."))
    return round(q["value"] * f, 3) if f and q.get("value") is not None else None


def _norm(s: Optional[str]) -> str:
    s = (s or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b(sapling|saplings|cuttings?|grove|tree|initial planting|plant)\b", " ", s)
    return re.sub(r"[^a-z]+", " ", s).strip()


def _words(s: Optional[str]) -> set:
    """An area name's words. Numbers and single letters are words too: "Bed 2" is not "Bed 1", nor "Field B" "Field A"."""
    w = set(re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split())
    return w - {"the", "and", "of", "sapling", "grove", "plant", "tree", "wild"}


def _labels(words: set) -> set:
    """The words that tell one area from its neighbours: numbers ("2", "3b") and single letters ("b")."""
    return {w for w in words if len(w) == 1 or any(c.isdigit() for c in w)}


def wkt_to_blob(wkt: Optional[str]) -> Optional[bytes]:
    """POINT and POLYGON (the shapes farmOS draws) as a GeoPackage blob."""
    if not wkt:
        return None
    m = re.match(r"\s*(POINT|POLYGON|MULTIPOLYGON|LINESTRING)\s*(.*)$", wkt, re.I | re.S)
    if not m:
        return None
    kind, body = m.group(1).upper(), m.group(2)
    nums = lambda t: [tuple(float(v) for v in p.split()[:2]) for p in t.split(",")]  # noqa: E731
    if kind == "POINT":
        x, y = nums(body.strip("() "))[0]
        return make_blob(struct.pack("<BIdd", 1, 1, x, y))
    if kind == "LINESTRING":
        pts = nums(body.strip("() "))
        return make_blob(struct.pack("<BII", 1, 2, len(pts)) + b"".join(struct.pack("<dd", *p) for p in pts))
    if kind == "POLYGON":
        rings = [nums(r) for r in re.findall(r"\(([^()]+)\)", body)]
        out = struct.pack("<BII", 1, 3, len(rings))
        for r in rings:
            out += struct.pack("<I", len(r)) + b"".join(struct.pack("<dd", *p) for p in r)
        return make_blob(out)
    return None


def wkt_points(wkt: Optional[str]) -> List[bytes]:
    """Each plant's point: a POINT, or every POINT inside a GEOMETRYCOLLECTION / MULTIPOINT (one log, several plants).
    A POLYGON gives its middle."""
    if not wkt:
        return []
    pts = re.findall(r"POINT\s*\(\s*([-\d.]+)\s+([-\d.]+)", wkt, re.I)
    if pts:
        return [make_blob(struct.pack("<BIdd", 1, 1, float(x), float(y))) for x, y in pts]
    if re.match(r"\s*MULTIPOINT", wkt, re.I):
        return [make_blob(struct.pack("<BIdd", 1, 1, float(x), float(y)))
                for x, y in re.findall(r"([-\d.]+)\s+([-\d.]+)", wkt)]
    blob = wkt_to_blob(wkt)
    pt = _point(blob)
    return [make_blob(struct.pack("<BIdd", 1, 1, *pt))] if pt else []


def _point(blob: Optional[bytes]) -> Optional[Tuple[float, float]]:
    g = blob_to_geojson(blob) if blob else None
    if not g:
        return None
    if g["type"] == "Point":
        return tuple(g["coordinates"][:2])
    ring = g["coordinates"][0] if g["type"] == "Polygon" else None
    if ring:
        return (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
    return None


def _metres(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    k = 111320.0
    return math.hypot((a[0] - b[0]) * k * math.cos(math.radians(a[1])), (a[1] - b[1]) * k)


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ the import
class FarmOSImport:
    def __init__(self, con: sqlite3.Connection, bundle: str, farm_path: str, device: str = "farmos-import",
                 hashes: Optional[Dict[str, str]] = None):
        self.con = con
        self.bundle = bundle
        self.hashes = hashes or {}                        # file path in the bundle -> sha256, from stage_files()
        with open(os.path.join(bundle, "farmos.json"), encoding="utf-8") as f:
            self.b = json.load(f)
        self.media_dir = os.path.splitext(farm_path)[0] + ".media"
        self.device = device
        self.now = _now()
        self.zone = farm_zone(con)
        self.assets = {a["id"]: a for a in self.b["assets"]}
        self.files = {int(k): v for k, v in self.b["files"].items()}
        lands = [a for a in self.b["assets"] if a["type"] == "land"]
        # The whole farm: a land asset of type "property", else the only land asset there is.
        self.farm_land = {a["id"] for a in lands if (a.get("land_type") or "").lower() == "property"} or (
            {lands[0]["id"]} if len(lands) == 1 else set())
        self.plant_of: Dict[int, str] = {}          # farmOS plant asset -> its planting in the farm file
        self.report: Dict[str, Any] = {"plants_matched": 0, "plants_added": [], "date_differs": [], "areas_matched": [],
                                       "areas_added": [], "events": 0, "photos": 0, "documents": 0, "private_documents": 0,
                                       "skipped_existing": 0, "species_added": [], "harvests": 0, "todos": 0,
                                       "files_missing": len(self.b.get("files_missing") or [])}

    def _local(self, ts: int) -> str:
        return dt.datetime.fromtimestamp(ts, self.zone).isoformat(timespec="seconds")

    # --- rows
    def _insert(self, table: str, **kw: Any) -> str:
        kw.setdefault("created_at", self.now)
        kw.setdefault("updated_at", self.now)
        kw.setdefault("device_uid", self.device)
        cols = list(kw)
        self.con.execute("INSERT INTO %s (%s) VALUES (%s)" % (table, ",".join(cols), ",".join("?" * len(cols))),
                         [kw[c] for c in cols])
        return kw["uid"]

    def _has(self, table: str, uid: str) -> bool:
        return self.con.execute("SELECT 1 FROM %s WHERE uid=?" % table, (uid,)).fetchone() is not None

    # --- matching
    def _kind(self, plant: Optional[Dict[str, Any]], fallback: str) -> Tuple[str, Optional[str]]:
        """(the plant's kind, its own name when that says more): a farmOS plant type like "Tomato" is the kind; a type
        that only says the form ("Tree") leaves the kind in the plant's name."""
        if not plant:
            return fallback, None
        kinds = [t for t in plant.get("plant_types") or [] if t and t.strip().lower() not in FORM_WORDS]
        if kinds:
            same = plant["name"].strip().lower() in ("", kinds[0].strip().lower())
            return kinds[0], (None if same else plant["name"].strip())
        return plant["name"] or fallback, None

    def _species(self, name: str, plant_types: List[str]) -> str:
        # Every way the name is written: "Wrightia Tinctoria (Beppali)" is also "Beppali"; "Ram Phal" is "Ramphal".
        wants = {_norm(name)} | {_norm(x) for x in re.findall(r"\((.*?)\)", name)} | {_norm(x) for x in name.split("/")}
        wants = {w for w in wants if w}
        for uid, common, sci in self.con.execute("SELECT uid, common_name, scientific_name FROM species").fetchall():
            for n in {_norm(common), _norm(sci)} - {""}:
                # The same name (spaces and case aside) or the same whole words. A name inside another is another
                # plant: Melon is not Watermelon, Pea not Peach, Pepper not Bell pepper.
                if any(w.replace(" ", "") == n.replace(" ", "") or set(w.split()) == set(n.split()) for w in wants):
                    return uid
        uid = "farmos-species-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if not self._has("species", uid):
            types = set(plant_types)
            layer = "Canopy" if {"Tree", "Timber"} & types else "Climber" if "Climber" in types else None
            forms = [t for t in plant_types if t and t.strip().lower() in FORM_WORDS]
            self._insert("species", uid=uid, common_name=name, canopy_layer=layer, growth_form=(forms or [None])[0],
                         attrs=json.dumps({"farmos_types": plant_types}, ensure_ascii=False))
            self.report["species_added"].append(name)
        return uid

    def _area(self, a: Dict[str, Any]) -> Optional[str]:
        """A farmOS location asset (group, land, structure, water, compost) as a farm-file area."""
        if a["type"] == "land" and a["id"] in self.farm_land:
            return None                                   # the whole farm
        uid = "farmos-asset-%d" % a["id"]
        if self._has("areas", uid):
            return uid
        want, same = _words(a["name"]), " ".join((a["name"] or "").lower().split())
        best, score = None, 0.0
        for auid, name in self.con.execute("SELECT uid, name FROM areas WHERE deleted_at IS NULL"):
            have = _words(name)
            if same and " ".join((name or "").lower().split()) == same:
                s = 2.0
            elif auid.startswith("farmos-asset-"):     # another farmOS area: only ever by the very same name
                continue
            elif not have or not want or _labels(want) != _labels(have):   # "Bed 1" is never "Bed 2"
                continue
            else:
                s = len(want & have) / len(want | have)
            if s > score:
                best, score = auid, s
        if best and score >= 0.5:
            pair = [a["name"], self.con.execute("SELECT name FROM areas WHERE uid=?", (best,)).fetchone()[0]]
            if pair not in self.report["areas_matched"]:
                self.report["areas_matched"].append(pair)
            return best
        layer = {"group": "grove", "structure": "building", "water": "water", "compost": "compost",
                 "land": "plot"}.get(a["type"], "grove")
        self._insert("areas", uid=uid, layer=layer, name=a["name"], notes=a["notes"],
                     attrs=json.dumps({"from": "farmOS", "farmos_id": a["id"]}), geom=wkt_to_blob(a["geometry"]))
        self.report["areas_added"].append(a["name"])
        return uid

    def _place(self, ids: List[int]) -> Optional[str]:
        """The first of these farmOS assets that is a place, as an area (None: the whole farm, or no place)."""
        for i in ids:
            a = self.assets.get(i)
            if a and (a["type"] in ("group", "structure", "water", "compost", "land")):
                return self._area(a)
        return None

    def _subject(self, log: Dict[str, Any]) -> Tuple[str, Optional[str]]:
        for i in log["assets"]:
            if i in self.plant_of:
                return "planting", self.plant_of[i]
        for i in log["assets"]:
            a = self.assets.get(i)
            if a and a["type"] in ("equipment", "sensor", "material") and self._has("spots", "farmos-asset-%d" % i):
                return "spot", "farmos-asset-%d" % i
        area = self._place(log["locations"] + log["assets"])
        return ("area", area) if area else ("farm", None)

    # --- files
    def _media(self, event_uid: str, fids: List[int], taken: Optional[str], private: bool = False) -> None:
        for fid in fids:
            f = self.files.get(fid)
            if not f:
                continue
            uid = "farmos-file-%d-%s" % (fid, event_uid[-12:])
            if self._has("media", uid):
                continue
            src = os.path.join(self.bundle, "files", f["path"])
            if not _inside(os.path.join(self.bundle, "files"), src) or not os.path.isfile(src):
                continue                                         # a file named to reach outside the bundle is left out
            h = self.hashes.get(f["path"]) or _sha(src)
            os.makedirs(self.media_dir, exist_ok=True)
            ext = os.path.splitext(src)[1].lower()
            name = h[:16] + ext
            if not os.path.exists(os.path.join(self.media_dir, name)):
                shutil.copy2(src, os.path.join(self.media_dir, name))
            kind = "photo" if (f["mime"] or "").startswith("image/") else "video" if (f["mime"] or "").startswith("video/") else "document"
            land = kind == "document" and (private or bool(PRIVATE_DOC.search(f["name"])))
            self._insert("media", uid=uid, event_uid=event_uid, kind=kind,
                         path=os.path.basename(self.media_dir) + "/" + name, sha256=h, caption=f["name"],
                         taken_at=taken)
            if kind == "document":
                self.report["documents"] += 1
                if land:
                    self.report["private_documents"] += 1
                    self.con.execute("UPDATE events SET attrs=json_set(attrs, '$.land_record', json('true')) WHERE uid=?", (event_uid,))
            else:
                self.report["photos"] += 1

    def _event(self, uid: str, at: str, kind: str, subject: Tuple[str, Optional[str]], notes: Optional[str],
               attrs: Dict[str, Any], geom: Optional[bytes] = None, qty: Optional[Dict[str, Any]] = None) -> Optional[str]:
        if self._has("events", uid):
            self.report["skipped_existing"] += 1
            return None
        self._insert("events", uid=uid, at=at, kind=kind, subject_type=subject[0], subject_uid=subject[1],
                     quantity=(qty or {}).get("value"), unit=(qty or {}).get("unit"), notes=notes, origin="import",
                     attrs=json.dumps(dict(attrs, source="farmOS"), ensure_ascii=False), geom=geom)
        self.report["events"] += 1
        return uid

    # --- the parts
    def _is_planting(self, log: Dict[str, Any]) -> bool:
        if log["type"] in PLANTING_TYPES and any(self.assets.get(i, {}).get("type") == "plant" for i in log["assets"]):
            return True
        if log["type"] in TYPE_KIND or log["type"] == "harvest":
            return False      # its type says what it is, whatever its name: "Plant health check" is an observation
        return bool(re.match(r"^(plant\b|.*initial planting)", log["name"], re.I))   # an activity: by its name

    def plantings(self) -> None:
        self.spots: Dict[str, List[Tuple[str, Tuple[float, float], Optional[str]]]] = {}
        for p_uid, sp_uid, geom, planted in self.con.execute(
                "SELECT p.uid, p.species_uid, s.geom, p.planted_on FROM plantings p JOIN spots s ON s.uid=p.spot_uid "
                "WHERE p.deleted_at IS NULL AND p.status IN ('alive','dead','finished','removed')"):
            pt = _point(geom)
            if pt:
                self.spots.setdefault(sp_uid, []).append((p_uid, pt, planted))
        self.used = {r[0] for r in self.con.execute(
            "SELECT subject_uid FROM events WHERE uid LIKE 'farmos-%' AND kind='planted'")}
        for log in self.b["logs"]:
            if not self._is_planting(log) or log.get("status") == "pending":
                continue
            uid = "farmos-log-%d" % log["id"]
            # One planting for each plant the log names ("Seed kale and chard"): the first keeps the log's own uid,
            # the others add their farmOS id to it.
            plants = [self.assets[i] for i in dict.fromkeys(log["assets"])
                      if self.assets.get(i, {}).get("type") == "plant"] or [None]
            guess = re.sub(r"(?i)^(plant|seed|sow|transplant)\s+|\s+(sapling|saplings|seedlings?|cuttings?)$|initial planting",
                           "", log["name"]).strip()
            at = self._local(log["timestamp"])
            src = re.search(r"(?:from|got this from|got these cuttings from)\s+([^.\n]+)", log["notes"] or "", re.I)
            points = wkt_points(log["geometry"]) or [None]
            count = next((q["value"] for q in log["quantities"] if q.get("value")), None)
            first = uid if len(points) == 1 else uid + "-1"
            for k, plant in enumerate(plants):
                base = uid + ("-asset-%d" % plant["id"] if k else "")
                kind_name, label = self._kind(plant, guess)
                sp = self._species(kind_name, plant["plant_types"] if plant else [])
                area_uid = self._place(log["locations"]) or (self._place(plant.get("now_locations") or []) if plant else None)
                for n, blob in enumerate(points):
                    one = base if len(points) == 1 else "%s-%d" % (base, n + 1)
                    attrs = {"farmos_log": log["id"], "farmos_name": log["name"], "from": src.group(1).strip() if src else None,
                             "count": count, "of_points": len(points) if len(points) > 1 else None,
                             "farmos_asset": plant["id"] if plant else None}
                    p_uid = self._plant(one, at, sp, kind_name, label, blob, area_uid, attrs, log["notes"],
                                        plant.get("status") if plant else None)
                    if plant and p_uid and plant["id"] not in self.plant_of:
                        self.plant_of[plant["id"]] = p_uid
            self._media(first, log["images"] + log["files"], at)

    def _plant(self, one: str, at: str, sp: str, kind_name: str, label: Optional[str], blob: Optional[bytes],
               area_uid: Optional[str], attrs: Dict[str, Any], notes: Optional[str], status: Optional[str],
               dated: bool = True) -> Optional[str]:
        """One plant's planting: the plant of that kind already on the map within MATCH_M metres, else a new plant.
        `dated` False: farmOS never said when it was planted, so no planting date and no 'planted' moment."""
        if not dated:
            tail = one.split("farmos-", 1)[1]
            if self._has("plantings", "farmos-planting-%s" % tail):
                self.report["skipped_existing"] += 1
                return "farmos-planting-%s" % tail
            r = self.con.execute("SELECT p.uid FROM plantings p WHERE json_extract(p.attrs,'$.farmos_asset')=?",
                                 (attrs.get("farmos_asset"),)).fetchone()
            if r:
                self.report["skipped_existing"] += 1
                return r[0]
        elif self._has("events", one):
            self.report["skipped_existing"] += 1
            r = self.con.execute("SELECT subject_uid FROM events WHERE uid=?", (one,)).fetchone()
            return r[0] if r else None
        else:
            # A plant brought in before from its farmOS plant alone (farmOS had no planting log for it then): this log
            # plants that plant, not a new one. Only once: a plant that has its 'planted' moment is not taken again.
            known = next((r for r in self.con.execute(
                "SELECT uid, planted_on FROM plantings WHERE deleted_at IS NULL AND json_extract(attrs,'$.farmos_asset')=?",
                (attrs.get("farmos_asset"),)).fetchall() if r[0] not in self.used), None)
            if known:
                p_uid, planted = known
                self.used.add(p_uid)
                self._event(one, at, "planted", ("planting", p_uid), notes, attrs, blob)
                self.report["plants_matched"] += 1
                if not planted:
                    self.con.execute("UPDATE plantings SET planted_on=?, updated_at=? WHERE uid=?", (at[:10], self.now, p_uid))
                elif planted[:10] != at[:10]:
                    self.report["date_differs"].append({"plant": p_uid, "kind": kind_name, "map": planted[:10], "farmos": at[:10]})
                return p_uid
        pt = _point(blob)
        cands = sorted(((c, _metres(pt, c[1])) for c in self.spots.get(sp, []) if c[0] not in self.used),
                       key=lambda x: x[1]) if pt else []
        if cands and cands[0][1] <= MATCH_M:
            (p_uid, _, planted), d = cands[0]
            self.used.add(p_uid)
            if not dated:              # the farmOS plant is this plant on the map: remember it, nothing else to say
                self.con.execute("UPDATE plantings SET attrs=json_set(COALESCE(attrs,'{}'), '$.farmos_asset', ?) WHERE uid=?",
                                 (attrs.get("farmos_asset"), p_uid))
                self.report["plants_matched"] += 1
                return p_uid
            self._event(one, at, "planted", ("planting", p_uid), notes, dict(attrs, matched_m=round(d, 1)), blob)
            self.report["plants_matched"] += 1
            if planted and planted[:10] != at[:10]:
                self.report["date_differs"].append({"plant": p_uid, "kind": kind_name, "map": planted[:10], "farmos": at[:10]})
            return p_uid
        tail = one.split("farmos-", 1)[1].replace("log-", "", 1)
        spot, p_uid = "farmos-spot-%s" % tail, "farmos-planting-%s" % tail
        if blob is not None and not self._has("spots", spot):
            self._insert("spots", uid=spot, layer="plant_spot", name=label or kind_name, area_uid=area_uid,
                         attrs=json.dumps({"from": "farmOS"}), geom=blob)
        self._insert("plantings", uid=p_uid, spot_uid=spot if blob is not None else None, area_uid=area_uid,
                     species_uid=sp, label=label or kind_name, planted_on=at[:10] if dated else None,
                     source=attrs.get("from"), status="finished" if status == "archived" else "alive",
                     notes=("From farmOS; not on the map before this import. Check it is still there." if dated else
                            "From farmOS, which has no planting date for it (in farmOS since %s)." % at[:10]) +
                           ("\n" + notes if notes and not dated else ""),
                     attrs=json.dumps({"from": "farmOS", "farmos_log": attrs.get("farmos_log"),
                                       "farmos_asset": attrs.get("farmos_asset"), "check": True}))
        if dated:
            self._event(one, at, "planted", ("planting", p_uid), notes, attrs, blob)
        self.report["plants_added"].append(label or kind_name)
        self.used.add(p_uid)
        return p_uid

    def plant_assets(self) -> None:
        """farmOS plants no planting log names: still plants, where farmOS last put them."""
        named = {i for log in self.b["logs"] if self._is_planting(log) for i in log["assets"]}
        first_seen: Dict[int, int] = {}
        for log in self.b["logs"]:
            for i in log["assets"]:
                first_seen[i] = min(first_seen.get(i, log["timestamp"]), log["timestamp"])
        for a in self.b["assets"]:
            if a["type"] != "plant" or a["id"] in named:
                continue
            kind_name, label = self._kind(a, a["name"])
            sp = self._species(kind_name, a["plant_types"])
            at = self._local(first_seen.get(a["id"], a["created"]))
            blob = (wkt_points(a.get("now_geometry") or a.get("geometry")) or [None])[0]
            area_uid = self._place(a.get("now_locations") or [])
            p_uid = self._plant("farmos-asset-%d" % a["id"], at, sp, kind_name, label, blob, area_uid,
                                {"farmos_asset": a["id"], "farmos_name": a["name"]}, a["notes"], a["status"], dated=False)
            if p_uid:
                self.plant_of[a["id"]] = p_uid
            if p_uid and (a["images"] or a["files"]):          # its photos, as a moment of its own
                rec = "farmos-asset-%d-record" % a["id"]
                if self._event(rec, self._local(a["created"]), "photo", ("planting", p_uid), None,
                               {"farmos_asset": a["id"], "about": a["name"]}):
                    self._media(rec, a["images"] + a["files"], self._local(a["created"]))

    def harvest(self, log: Dict[str, Any]) -> None:
        """A farmOS harvest log as a harvest lot, on its plant when it names one."""
        uid = "farmos-log-%d" % log["id"]
        if self._has("harvest_lots", uid):
            self.report["skipped_existing"] += 1
            return
        plant = next((self.assets[i] for i in log["assets"] if self.assets.get(i, {}).get("type") == "plant"), None)
        crop, _ = self._kind(plant, re.sub(r"(?i)^harvest(ed)?\s+", "", log["name"]).strip() or log["name"])
        planting = self.plant_of.get(plant["id"]) if plant else None
        kg = next((_kg(q) for q in log["quantities"] if (q.get("measure") in (None, "weight")) and _kg(q) is not None), None)
        n = next((int(q["value"]) for q in log["quantities"] if q.get("value") is not None and (
            q.get("measure") == "count" or (q.get("unit") or "").lower() in ("count", "pieces", "nos", "fruits", "units"))), None)
        other = [q for q in log["quantities"] if q.get("value") is not None and _kg(q) is None and q.get("measure") != "count"]
        notes = "\n".join(x for x in (log["name"], log["notes"], "; ".join(
            "%g %s" % (q["value"], q.get("unit") or q.get("measure") or "") for q in other)) if x)
        body = {"uid": uid, "day": self._local(log["timestamp"])[:10], "crop": crop, "notes": notes,
                "species_uid": self._species(crop, plant["plant_types"]) if plant else None, "planting_uid": planting,
                "area_uid": self._place(log["locations"]) or (self._place(plant.get("now_locations") or []) if plant else None),
                "weight_kg": kg, "count": n}
        _book.add(self.con, "harvest_lots", {k: v for k, v in body.items() if v not in (None, "")}, self.device)
        self.report["harvests"] += 1
        self._media(uid, log["images"] + log["files"], self._local(log["timestamp"]))

    def todo(self, log: Dict[str, Any]) -> None:
        """A farmOS log not done yet: a to-do in the planner (once)."""
        if self.con.execute("SELECT 1 FROM tasks WHERE json_extract(attrs,'$.farmos_log')=?", (log["id"],)).fetchone():
            self.report["skipped_existing"] += 1
            return
        from .. import tasks as _tasks
        sub = self._subject(log)
        _tasks.add(self.con, {"title": log["name"] or "farmOS %s" % log["type"], "notes": log["notes"],
                              "due": self._local(log["timestamp"])[:10], "subject_uid": sub[1],
                              "attrs": {"farmos_log": log["id"], "from": "farmOS"}})
        self.report["todos"] += 1

    def todo_done(self, log: Dict[str, Any]) -> None:
        """A log the farm holds as an open to-do, done now in farmOS: ticked off the way the app does it. The diary
        line for it is then the farmOS log's own record (when it made one), not a second line saying the same."""
        r = self.con.execute("SELECT uid FROM tasks WHERE status='open' AND deleted_at IS NULL AND "
                             "json_extract(attrs,'$.farmos_log')=?", (log["id"],)).fetchone()
        if not r:
            return
        from .. import tasks as _tasks
        t = _tasks.done(self.con, r[0])["task"]
        rec = self.con.execute("SELECT uid FROM events WHERE uid=? OR uid LIKE ? ORDER BY uid LIMIT 1",
                               ("farmos-log-%d" % log["id"], "farmos-log-%d-%%" % log["id"])).fetchone()
        mine, now = t["attrs"].get("record_uid"), _now()
        if rec and mine and mine != rec[0]:
            self.con.execute("UPDATE events SET deleted_at=?, updated_at=? WHERE uid=?", (now, now, mine))
            self.con.execute("UPDATE tasks SET attrs=?, updated_at=? WHERE uid=?",
                             (json.dumps(dict(t["attrs"], record_uid=rec[0]), ensure_ascii=False), now, t["uid"]))

    def other_logs(self) -> None:
        for log in self.b["logs"]:
            if self._is_planting(log) and log.get("status") != "pending":
                continue
            if log.get("status") == "pending":
                self.todo(log)
                continue
            if log["type"] == "harvest":
                self.harvest(log)
                continue
            kind = TYPE_KIND.get(log["type"]) or next((k for pat, k in WORK if re.search(pat, log["name"], re.I)), "work")
            if log["type"] == "observation" and re.match(r"^(weather|rain)", log["name"], re.I):
                kind = "weather_note"
            uid = "farmos-log-%d" % log["id"]
            at = self._local(log["timestamp"])
            q = next((x for x in log["quantities"] if x.get("value") is not None), None)
            made = self._event(uid, at, kind, self._subject(log), "\n".join(x for x in (log["name"], log["notes"]) if x),
                               {"farmos_log": log["id"], "farmos_type": log["type"], "categories": log["categories"],
                                "quantities": log["quantities"]}, wkt_to_blob(log["geometry"]), q)
            if made:
                self._media(uid, log["images"] + log["files"], at)
        for log in self.b["logs"]:           # to-dos from an earlier import that farmOS has since done
            if log.get("status") != "pending":
                self.todo_done(log)

    def assets_in(self) -> None:
        for a in self.b["assets"]:
            farm = a["type"] == "land" and a["id"] in self.farm_land
            if a["type"] in ("group", "structure", "water", "compost") or (a["type"] == "land" and not farm):
                area = self._area(a)
                subject = ("area", area)
            elif a["type"] in ("equipment", "sensor", "material"):
                spot = "farmos-asset-%d" % a["id"]
                if not self._has("spots", spot):
                    self._insert("spots", uid=spot, layer=a["type"], name=a["name"], notes=a["notes"],
                                 attrs=json.dumps({"from": "farmOS", "farmos_id": a["id"]}))
                subject = ("spot", spot)
            elif farm:
                subject = ("farm", None)
            else:
                continue
            if not (a["images"] or a["files"] or (farm and a["notes"])):
                continue
            uid = "farmos-asset-%d-record" % a["id"]
            made = self._event(uid, self._local(a["created"]), "document" if a["files"] else "photo", subject,
                               a["notes"] if not farm else None,
                               {"farmos_asset": a["id"], "about": a["name"], "land_record": farm})
            if made:
                self._media(uid, a["images"] + a["files"], self._local(a["created"]), private=farm)

    def run(self) -> Dict[str, Any]:
        self.assets_in()
        self.plantings()
        self.plant_assets()
        self.other_logs()
        from .farmos_assets import from_spots
        self.con.commit()
        self.report["assets_register"] = from_spots(self.con)
        self._insert("import_runs", uid="farmos-%s-%s" % (self.now, os.urandom(3).hex()), source_name="farmOS bundle",
                     source_sha256=_sha(os.path.join(self.bundle, "farmos.json")), report_json=json.dumps(self.report))
        self.con.commit()
        return self.report


def stage_files(bundle: str, media_dir: str) -> Dict[str, str]:
    """Copy the bundle's files into the farm's media folder (named by their contents, as the importer names them)
    before the farm is locked, so the import itself only adds rows. Returns path in the bundle -> sha256."""
    with open(os.path.join(bundle, "farmos.json"), encoding="utf-8") as f:
        files = json.load(f).get("files") or {}
    root, out = os.path.join(bundle, "files"), {}
    for f in files.values():
        src = os.path.join(root, f.get("path") or "")
        if not f.get("path") or not _inside(root, src) or not os.path.isfile(src):
            continue
        h = _sha(src)
        out[f["path"]] = h
        os.makedirs(media_dir, exist_ok=True)
        dest = os.path.join(media_dir, h[:16] + os.path.splitext(src)[1].lower())
        if not os.path.exists(dest):
            shutil.copy2(src, dest + ".part")
            os.replace(dest + ".part", dest)
    return out


def summary(rep: Dict[str, Any]) -> Dict[str, Any]:
    """What came in, in the farmer's words (the app and the command both show this)."""
    priv = rep.get("private_documents", 0)
    lines = [(rep.get("plants_matched"), "plant already on your map got its farmOS history",
              "plants already on your map got their farmOS history"),
             (len(rep.get("plants_added") or []), "new plant (marked 'check it is still there' on the map)",
              "new plants (marked 'check it is still there' on the map)"),
             (len(rep.get("areas_added") or []), "new area", "new areas"),
             (len(rep.get("areas_matched") or []), "area matched by name", "areas matched by name"),
             (rep.get("events"), "entry in the journal and plant stories", "entries in the journal and plant stories"),
             (rep.get("harvests"), "harvest lot", "harvest lots"),
             (rep.get("todos"), "to-do (a log not done yet)", "to-dos (logs not done yet)"),
             (rep.get("photos"), "photo", "photos"),
             (rep.get("documents"), "document" + (" (kept private)" if priv else ""),
              "documents" + (" (%d kept private)" % priv if priv else "")),
             (rep.get("skipped_existing"), "record already here from an earlier import",
              "records already here from an earlier import"),
             (rep.get("files_missing"), "photo or document could not be fetched: run it again to try it",
              "photos or documents could not be fetched: run it again to try them")]
    lines = [(n, one if n == 1 else many) for n, one, many in lines]
    differs = rep.get("date_differs") or []
    return {"lines": [[n, label] for n, label in lines if n],
            "new_plants": (rep.get("plants_added") or [])[:50],
            "new_plants_total": len(rep.get("plants_added") or []),
            "date_differs": [{"kind": d["kind"], "plant": d.get("label") or d["kind"], "map": d["map"], "farmos": d["farmos"]}
                             for d in differs][:50],
            "date_differs_total": len(differs),
            "files_missing": len(rep.get("files_missing") or []) if isinstance(rep.get("files_missing"), list)
            else int(rep.get("files_missing") or 0)}


def import_farmos(farm_path: str, bundle: str) -> Dict[str, Any]:
    con = sqlite3.connect(farm_path)
    try:
        return FarmOSImport(con, bundle, farm_path).run()
    finally:
        con.close()


if __name__ == "__main__":
    import sys
    r = import_farmos(sys.argv[1], sys.argv[2])
    print(json.dumps({k: (v if not isinstance(v, list) or len(v) < 12 else "%d items" % len(v)) for k, v in r.items()}, indent=1))
