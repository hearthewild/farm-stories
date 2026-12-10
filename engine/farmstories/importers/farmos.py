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
so importing again adds only what is new. Dates are farmOS times shown in the farm's time zone (India, UTC+5:30).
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

from ..gpkg import blob_to_geojson, make_blob

MATCH_M = 12.0
TZ = dt.timezone(dt.timedelta(hours=5, minutes=30))
PRIVATE_DOC = re.compile(r"deed|tax|receipt|invoice|bill|directory|developer|our docs|sale|patta|khata|survey|"
                         r"architecture|interior|fence|borewell", re.I)
WORK = [  # (pattern on the log name, event kind)
    (r"^prepare manure|manure with|initial preparation of manure", "compost_made"),
    (r"^distribute manure", "input_applied"),
    (r"^weeding", "weeded"),
    (r"distilled water|clean solar|junction box", "maintenance"),
]


# ------------------------------------------------------------------ small helpers
def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%dT%H:%M:%S+05:30")


def _norm(s: Optional[str]) -> str:
    s = (s or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b(sapling|saplings|cuttings?|grove|tree|initial planting|plant)\b", " ", s)
    return re.sub(r"[^a-z]+", " ", s).strip()


def _words(s: Optional[str]) -> set:
    w = set(re.sub(r"[^a-z]+", " ", (s or "").lower()).split())
    return w - {"the", "and", "of", "a", "sapling", "grove", "plant", "tree", "wild"}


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
    def __init__(self, con: sqlite3.Connection, bundle: str, farm_path: str, device: str = "farmos-import"):
        self.con = con
        self.bundle = bundle
        with open(os.path.join(bundle, "farmos.json"), encoding="utf-8") as f:
            self.b = json.load(f)
        self.media_dir = os.path.splitext(farm_path)[0] + ".media"
        self.device = device
        self.now = _now()
        self.assets = {a["id"]: a for a in self.b["assets"]}
        self.files = {int(k): v for k, v in self.b["files"].items()}
        self.report: Dict[str, Any] = {"plants_matched": 0, "plants_added": [], "date_differs": [], "areas_matched": [],
                                       "areas_added": [], "events": 0, "photos": 0, "documents": 0, "private_documents": 0,
                                       "skipped_existing": 0, "species_added": []}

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
    def _species(self, name: str, plant_types: List[str]) -> str:
        # Every way the name is written: "Wrightia Tinctoria (Beppali)" is also "Beppali"; "Ram Phal" is "Ramphal".
        wants = {_norm(name)} | {_norm(x) for x in re.findall(r"\((.*?)\)", name)} | {_norm(x) for x in name.split("/")}
        wants = {w for w in wants if w}
        best, score = None, 0.0
        for uid, common, sci in self.con.execute("SELECT uid, common_name, scientific_name FROM species"):
            for n in {_norm(common), _norm(sci)} - {""}:
                for want in wants:
                    a, b = set(want.split()), set(n.split())
                    s = len(a & b) / max(1, len(a | b))
                    if want == n or want.replace(" ", "") == n.replace(" ", ""):
                        s = 2
                    elif want.replace(" ", "") in n.replace(" ", "") or n.replace(" ", "") in want.replace(" ", ""):
                        s = max(s, 0.8)
                    if s > score:
                        best, score = uid, s
        if best and score >= 0.5:
            return best
        uid = "farmos-species-" + re.sub(r"[^a-z]+", "-", name.lower()).strip("-")
        if not self._has("species", uid):
            layer = "Canopy" if {"Tree", "Timber"} & set(plant_types) else "Climber" if "Climber" in plant_types else None
            self._insert("species", uid=uid, common_name=name, canopy_layer=layer,
                         growth_form=(plant_types or [None])[0],
                         attrs=json.dumps({"farmos_types": plant_types}, ensure_ascii=False))
            self.report["species_added"].append(name)
        return uid

    def _area(self, a: Dict[str, Any]) -> Optional[str]:
        """A farmOS location asset (group, land, structure, water, compost) as a farm-file area."""
        if a["type"] == "land":
            return None                                   # the whole farm
        uid = "farmos-asset-%d" % a["id"]
        if self._has("areas", uid):
            return uid
        want = _words(a["name"])
        best, score = None, 0.0
        for auid, name in self.con.execute("SELECT uid, name FROM areas WHERE deleted_at IS NULL"):
            have = _words(name)
            if not have or not want:
                continue
            s = len(want & have) / len(want | have)
            if s > score:
                best, score = auid, s
        if best and score >= 0.5:
            pair = [a["name"], self.con.execute("SELECT name FROM areas WHERE uid=?", (best,)).fetchone()[0]]
            if pair not in self.report["areas_matched"]:
                self.report["areas_matched"].append(pair)
            return best
        layer = {"group": "grove", "structure": "building", "water": "water", "compost": "compost"}.get(a["type"], "grove")
        self._insert("areas", uid=uid, layer=layer, name=a["name"], notes=a["notes"],
                     attrs=json.dumps({"from": "farmOS", "farmos_id": a["id"]}), geom=wkt_to_blob(a["geometry"]))
        self.report["areas_added"].append(a["name"])
        return uid

    def _subject(self, log: Dict[str, Any]) -> Tuple[str, Optional[str]]:
        for i in log["locations"] + log["assets"]:
            a = self.assets.get(i)
            if a and a["type"] in ("group", "structure", "water", "compost"):
                return "area", self._area(a)
        return "farm", None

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
            if not os.path.isfile(src):
                continue
            h = _sha(src)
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
    def plantings(self) -> None:
        spots: Dict[str, List[Tuple[str, Tuple[float, float], Optional[str]]]] = {}
        for p_uid, sp_uid, geom, planted in self.con.execute(
                "SELECT p.uid, p.species_uid, s.geom, p.planted_on FROM plantings p JOIN spots s ON s.uid=p.spot_uid "
                "WHERE p.deleted_at IS NULL AND p.status IN ('alive','dead','finished','removed')"):
            pt = _point(geom)
            if pt:
                spots.setdefault(sp_uid, []).append((p_uid, pt, planted))
        used = {r[0] for r in self.con.execute("SELECT subject_uid FROM events WHERE uid LIKE 'farmos-log-%' AND kind='planted'")}
        for log in self.b["logs"]:
            if not re.match(r"^(plant\b|.*initial planting)", log["name"], re.I):
                continue
            uid = "farmos-log-%d" % log["id"]
            plant = next((self.assets[i] for i in log["assets"] if self.assets.get(i, {}).get("type") == "plant"), None)
            kind_name = plant["name"] if plant else re.sub(r"(?i)^plant\s+|\s+(sapling|cuttings?)$|initial planting", "", log["name"]).strip()
            sp = self._species(kind_name, plant["plant_types"] if plant else [])
            at = _local(log["timestamp"])
            grove = next((self.assets[i] for i in log["locations"] if self.assets.get(i, {}).get("type") == "group"), None)
            area_uid = self._area(grove) if grove else None
            src = re.search(r"(?:from|got this from|got these cuttings from)\s+([^.\n]+)", log["notes"] or "", re.I)
            points = wkt_points(log["geometry"]) or [None]
            count = next((q["value"] for q in log["quantities"] if q.get("value")), None)
            first = uid if len(points) == 1 else uid + "-1"
            for n, blob in enumerate(points):
                one = uid if len(points) == 1 else "%s-%d" % (uid, n + 1)
                if self._has("events", one):
                    self.report["skipped_existing"] += 1
                    continue
                pt = _point(blob)
                attrs = {"farmos_log": log["id"], "farmos_name": log["name"], "from": src.group(1).strip() if src else None,
                         "count": count, "of_points": len(points) if len(points) > 1 else None}
                cands = sorted(((c, _metres(pt, c[1])) for c in spots.get(sp, []) if c[0] not in used), key=lambda x: x[1]) if pt else []
                if cands and cands[0][1] <= MATCH_M:
                    (p_uid, _, planted), d = cands[0]
                    used.add(p_uid)
                    self._event(one, at, "planted", ("planting", p_uid), log["notes"], dict(attrs, matched_m=round(d, 1)), blob)
                    self.report["plants_matched"] += 1
                    if planted and planted[:10] != at[:10]:
                        self.report["date_differs"].append({"plant": p_uid, "kind": kind_name, "map": planted[:10], "farmos": at[:10]})
                else:
                    tail = one.split("farmos-log-")[1]
                    spot, p_uid = "farmos-spot-%s" % tail, "farmos-planting-%s" % tail
                    if blob is not None and not self._has("spots", spot):
                        self._insert("spots", uid=spot, layer="plant_spot", name=kind_name, area_uid=area_uid,
                                     attrs=json.dumps({"from": "farmOS"}), geom=blob)
                    self._insert("plantings", uid=p_uid, spot_uid=spot if blob is not None else None, area_uid=area_uid,
                                 species_uid=sp, label=kind_name, planted_on=at[:10], source=attrs["from"], status="alive",
                                 notes="From farmOS; not on the map before this import. Check it is still there.",
                                 attrs=json.dumps({"from": "farmOS", "farmos_log": log["id"], "check": True}))
                    self._event(one, at, "planted", ("planting", p_uid), log["notes"], attrs, blob)
                    self.report["plants_added"].append(kind_name)
            self._media(first, log["images"] + log["files"], at)

    def other_logs(self) -> None:
        for log in self.b["logs"]:
            if re.match(r"^(plant\b|.*initial planting)", log["name"], re.I):
                continue
            kind = "observation" if log["type"] == "observation" else next(
                (k for pat, k in WORK if re.search(pat, log["name"], re.I)), "work")
            if log["type"] == "observation" and re.match(r"^(weather|rain)", log["name"], re.I):
                kind = "weather_note"
            uid = "farmos-log-%d" % log["id"]
            at = _local(log["timestamp"])
            q = next((x for x in log["quantities"] if x.get("value") is not None), None)
            made = self._event(uid, at, kind, self._subject(log), "\n".join(x for x in (log["name"], log["notes"]) if x),
                               {"farmos_log": log["id"], "farmos_type": log["type"], "categories": log["categories"],
                                "quantities": log["quantities"]}, wkt_to_blob(log["geometry"]), q)
            if made:
                self._media(uid, log["images"] + log["files"], at)

    def assets_in(self) -> None:
        for a in self.b["assets"]:
            if a["type"] in ("group", "structure", "water", "compost"):
                area = self._area(a)
                subject = ("area", area)
            elif a["type"] in ("equipment", "sensor", "material"):
                spot = "farmos-asset-%d" % a["id"]
                if not self._has("spots", spot):
                    self._insert("spots", uid=spot, layer=a["type"], name=a["name"], notes=a["notes"],
                                 attrs=json.dumps({"from": "farmOS", "farmos_id": a["id"]}))
                subject = ("spot", spot)
            elif a["type"] == "land":
                subject = ("farm", None)
            else:
                continue
            if not (a["images"] or a["files"] or (a["type"] == "land" and a["notes"])):
                continue
            uid = "farmos-asset-%d-record" % a["id"]
            made = self._event(uid, _local(a["created"]), "document" if a["files"] else "photo", subject,
                               a["notes"] if a["type"] != "land" else None,
                               {"farmos_asset": a["id"], "about": a["name"], "land_record": a["type"] == "land"})
            if made:
                self._media(uid, a["images"] + a["files"], _local(a["created"]), private=a["type"] == "land")

    def run(self) -> Dict[str, Any]:
        self.assets_in()
        self.plantings()
        self.other_logs()
        from .farmos_assets import from_spots
        self.con.commit()
        self.report["assets_register"] = from_spots(self.con)
        self._insert("import_runs", uid="farmos-%s-%s" % (self.now, os.urandom(3).hex()), source_name="farmOS bundle",
                     source_sha256=_sha(os.path.join(self.bundle, "farmos.json")), report_json=json.dumps(self.report))
        self.con.commit()
        return self.report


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
