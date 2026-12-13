"""Import a farm GeoPackage made in QGIS / QField into a Farm Stories farm file.

Known layer names (plots, groves, plants, plant_photos, observations, soil_tests,
certifications, ...) are mapped to the Farm Stories model. Any other layer is
kept as a *custom layer*: every column goes into attrs, so nothing is lost.

The import also cleans up:
- exact duplicate plant points (same place, same name) are merged;
- support trees and "Cutting from mother plant FID n" become real links;
- plants are linked to the plot (and grove, if drawn) they stand in;
- photos are copied next to the farm file.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import uuid
from typing import Any, Dict, List, Optional, Tuple

from ..gpkg import blob_to_geojson, geometry_kind, polygon_contains
from ..places import sqlite_uri
from ..schema import BUILTIN_LAYERS, create_farm_file

QGIS_MEASURE_NOTE = "As recorded in QGIS by %s, the day the QGIS file was last saved (QGIS keeps no date for it)"
NOT_SENSITIVE = {"", "not threatened", "least concern", "lc", "none", "unknown"}

# source layer -> (target table, layer key)
AREA_LAYERS = {
    "plots": "plot", "groves": "grove", "water_features": "water",
    "infrastructure_areas": "building", "roads": "road", "compost_units": "compost",
    "land_areas": "land", "beds": "bed",
}
SPOT_LAYERS = {
    "borewells": "borewell", "irrigation_tanks": "tank", "apiary": "hive",
    "infrastructure_points": "structure_point",
}
LINE_LAYERS = {"irrigation_lines": "irrigation_line", "walking_paths": "path"}
HANDLED = set(AREA_LAYERS) | set(SPOT_LAYERS) | set(LINE_LAYERS) | {
    "plants", "plant_photos", "observations", "soil_tests", "certifications",
    "inventory_baseline", "activities", "compost_activities", "birds", "fish_stock",
}
# Columns that are references to source fids; resolved, not copied to attrs.
FK_COLS = {
    "plant_fid": "planting", "grove_fid": "area", "water_fid": "area",
    "compost_fid": "area", "infra_fid": "area", "apiary_fid": "spot",
    "used_in_grove_fid": "area",
}
NAME_COLS = ("name", "line_name", "hive_id", "plot", "certification_name")


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _uid() -> str:
    return uuid.uuid4().hex


def _clean(v: Any) -> Any:
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _lifecycle(growth_form: Optional[str]) -> Optional[str]:
    """Trees, vines, shrubs and bamboo are perennial; herbs are left for the user to set."""
    g = (growth_form or "").lower()
    if any(w in g for w in ("tree", "vine", "climber", "shrub", "bamboo", "palm")):
        return "perennial"
    return None


def _base_name(common: Optional[str]) -> Optional[str]:
    """'Silver Oak 41' -> 'Silver Oak'."""
    if not common:
        return None
    return re.sub(r"\s+\d+[A-Za-z]?$", "", common).strip() or common


def _number(common: Optional[str]) -> Optional[int]:
    """'Silver Oak 41' -> 41: the plant's number among those of its kind (None if it has none; the farm file then
    gives it the next one)."""
    m = re.search(r"\s#?(\d{1,5})[A-Za-z]?$", common or "")
    return int(m.group(1)) if m else None


class Importer:
    def __init__(self, src_path: str, out_path: str, farm_name: str, device_uid: str,
                 photo_root: Optional[str] = None):
        self.src_path = src_path
        self.out_path = out_path
        self.farm_name = farm_name
        self.device = device_uid
        self.photo_root = photo_root or os.path.dirname(os.path.abspath(src_path))
        self.media_dir = os.path.splitext(out_path)[0] + ".media"
        self.now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        # QGIS keeps no date for a plant's height or health: the latest they can be is the day the file was saved.
        self.saved_on = _dt.datetime.fromtimestamp(os.path.getmtime(src_path), _dt.timezone.utc).date().isoformat()
        self.fidmap: Dict[Tuple[str, int], Tuple[str, str]] = {}  # (layer,fid) -> (type,uid)
        self.report: Dict[str, Any] = {"layers": {}, "warnings": [], "fixes": []}

    # ------------------------------------------------------------ helpers
    def _row(self, **kw: Any) -> Dict[str, Any]:
        kw.setdefault("uid", _uid())
        kw.setdefault("created_at", self.now)
        kw.setdefault("updated_at", self.now)
        kw.setdefault("device_uid", self.device)
        return kw

    def _insert(self, table: str, row: Dict[str, Any]) -> str:
        cols = list(row)
        self.out.execute(
            "INSERT INTO %s (%s) VALUES (%s)" % (table, ",".join(cols), ",".join("?" * len(cols))),
            [row[c] for c in cols],
        )
        return row["uid"]

    def _rows(self, layer: str) -> List[sqlite3.Row]:
        return list(self.src.execute('SELECT * FROM "%s" ORDER BY fid' % layer))

    @staticmethod
    def _attrs(row: sqlite3.Row, skip: set) -> str:
        d = {}
        for k in row.keys():
            if k in skip or k in ("fid", "geom") or k in FK_COLS:
                continue
            v = _clean(row[k])
            if v is not None:
                d[k] = v
        return json.dumps(d, ensure_ascii=False, sort_keys=True)

    def _ref(self, row: sqlite3.Row) -> Tuple[str, Optional[str]]:
        """Pick the most specific subject a record points at."""
        order = [("plant_fid", "plants"), ("apiary_fid", "apiary"), ("compost_fid", "compost_units"),
                 ("water_fid", "water_features"), ("infra_fid", "infrastructure_areas"),
                 ("grove_fid", "groves")]
        keys = row.keys()
        for col, layer in order:
            if col in keys and row[col] is not None:
                hit = self.fidmap.get((layer, int(row[col])))
                if hit:
                    return hit
        return "farm", None

    def _copy_media(self, rel: Optional[str]) -> Optional[Tuple[str, str]]:
        if not rel:
            return None
        root = os.path.realpath(self.photo_root)
        candidates = [os.path.join(self.photo_root, rel)]
        candidates.append(os.path.join(self.photo_root, "files", os.path.basename(rel)))
        # only photos inside the project's own folder: a path in the file (absolute, or with ..) never reaches
        # anything else on this computer
        src = next((c for c in candidates if os.path.isfile(c)
                    and os.path.commonpath([root, os.path.realpath(c)]) == root), None)
        if not src:
            self.report["media_missing"] = self.report.get("media_missing", 0) + 1
            return None
        h = _sha256(src)
        os.makedirs(self.media_dir, exist_ok=True)
        name = h[:16] + os.path.splitext(src)[1].lower()
        dest = os.path.join(self.media_dir, name)
        if not os.path.exists(dest):
            shutil.copy2(src, dest)
        self.report["media_copied"] = self.report.get("media_copied", 0) + 1
        return os.path.basename(self.media_dir) + "/" + name, h

    def _add_media(self, event_uid: str, rel: Optional[str], caption: Optional[str], taken: Optional[str]) -> None:
        got = self._copy_media(_clean(rel))
        if got:
            path, h = got
            kind = "video" if path.lower().endswith((".mp4", ".mov", ".3gp", ".webm")) else "photo"
            self._insert("media", self._row(event_uid=event_uid, kind=kind, path=path, sha256=h,
                                            caption=_clean(caption), taken_at=taken))

    # ------------------------------------------------------------ main
    def run(self) -> Dict[str, Any]:
        if os.path.exists(self.out_path):
            raise FileExistsError(self.out_path)
        self.src = sqlite3.connect(sqlite_uri(self.src_path), uri=True)
        self.src.row_factory = sqlite3.Row
        self.out = sqlite3.connect(self.out_path)
        try:
            create_farm_file(self.out, self.farm_name, self.device, self.now)
            for key, name, geom in BUILTIN_LAYERS:
                self._insert("layer_defs", self._row(uid=key, name=name, geometry=geom, origin="builtin"))
            layers = [r[0] for r in self.src.execute("SELECT table_name FROM gpkg_contents ORDER BY table_name")]
            # A farm keeps longitude and latitude (EPSG:4326). A map drawn in another projection (UTM, a state grid)
            # would land in the wrong place with areas billions of times too big: say so instead of importing it.
            other = [(t, s) for t, s in self.src.execute("SELECT table_name, srs_id FROM gpkg_geometry_columns")
                     if s not in (4326, 0, -1)]
            if other:
                raise ValueError("these layers are not in longitude and latitude (EPSG:4326): %s. In QGIS, export them "
                                 "with Save Features As… and CRS EPSG:4326, then import again."
                                 % ", ".join("%s (EPSG:%s)" % (t, s) for t, s in other))
            self.layers = set(layers)
            for layer in layers:
                n = self.src.execute('SELECT count(*) FROM "%s"' % layer).fetchone()[0]
                self.report["layers"][layer] = {"rows": n}
            self._import_features()
            self._import_plants()
            self._import_records()
            self._import_custom(sorted(self.layers - HANDLED))
            self._insert("import_runs", self._row(
                source_name=os.path.basename(self.src_path),
                source_sha256=_sha256(self.src_path),
                report_json=json.dumps(self.report, ensure_ascii=False)))
            self.out.commit()
        except Exception:
            self.out.close()
            os.remove(self.out_path)
            raise
        finally:
            self.src.close()        # the source is closed whether the import worked or not
        self.out.close()
        return self.report

    def _import_features(self) -> None:
        self.areas_geo: List[Tuple[str, str, Optional[str], Dict[str, Any]]] = []
        for groups, table in ((AREA_LAYERS, "areas"), (SPOT_LAYERS, "spots"), (LINE_LAYERS, "lines")):
            for layer, key in groups.items():
                if layer not in self.layers:
                    continue
                no_geom = 0
                for r in self._rows(layer):
                    name = next((_clean(r[c]) for c in NAME_COLS if c in r.keys() and _clean(r[c])), None)
                    blob = r["geom"] if "geom" in r.keys() else None
                    g = blob_to_geojson(blob)
                    if g is None:
                        no_geom += 1
                    row = self._row(layer=key, name=name, notes=_clean(r["notes"]) if "notes" in r.keys() else None,
                                    attrs=self._attrs(r, {"name", "notes"}), geom=blob if g else None)
                    uid = self._insert(table, row)
                    self.fidmap[(layer, r["fid"])] = (table[:-1] if table != "areas" else "area", uid)
                    if table == "areas" and g and geometry_kind(g) == "area":
                        self.areas_geo.append((uid, key, name, g))
                if no_geom and layer != "land_areas":
                    self.report["warnings"].append(
                        "%d of %d '%s' have no shape drawn on the map yet" % (no_geom, self.report["layers"][layer]["rows"], layer))

    def _species(self, sci: Optional[str], common: Optional[str], extra: Dict[str, Any]) -> Optional[str]:
        key = (sci or common or "").lower()
        if not key:
            return None
        cache = self.__dict__.setdefault("_sp", {})
        if key in cache:
            return cache[key]
        cons = (extra.pop("conservation_status", None) or "").strip()
        extra["growth_form_hint"] = extra.get("growth_form")
        uid = self._insert("species", self._row(
            scientific_name=sci, common_name=common, growth_form=extra.pop("growth_form", None),
            canopy_layer=extra.pop("layer_type", None), native_status=extra.pop("native_status", None),
            lifecycle=_lifecycle(extra.pop("growth_form_hint", None)),
            sensitive=0 if cons.lower() in NOT_SENSITIVE else 1,
            attrs=json.dumps({"conservation_status": cons} if cons else {})))
        cache[key] = uid
        return uid

    def _import_plants(self) -> None:
        if "plants" not in self.layers:
            return
        rows = self._rows("plants")
        seen: Dict[Tuple[Any, ...], int] = {}
        keep: List[sqlite3.Row] = []
        alias: Dict[int, int] = {}
        for r in rows:
            sig = (bytes(r["geom"] or b""), _clean(r["common_name"]), _clean(r["species"]))
            if sig in seen and r["geom"]:
                alias[r["fid"]] = seen[sig]
                continue
            seen[sig] = r["fid"]
            keep.append(r)
        if alias:
            self.report["fixes"].append("Merged %d duplicate plant points (same place, same name)" % len(alias))

        plot_by_name = {}
        for uid, key, name, _g in self.areas_geo:
            if key == "plot" and name:
                plot_by_name[name.lower()] = uid
        plot_rows = {r["name"].lower(): self.fidmap[("plots", r["fid"])][1]
                     for r in (self._rows("plots") if "plots" in self.layers else []) if r["name"]}
        plot_by_name.update(plot_rows)

        planting_of: Dict[int, str] = {}
        linked_plot = linked_grove = 0
        func_cols = [c for c in rows[0].keys() if c.startswith("func_")] if rows else []
        for r in keep:
            g = blob_to_geojson(r["geom"])
            x = y = None
            if g and g["type"] == "Point":
                x, y = g["coordinates"][0], g["coordinates"][1]
            area_uid = None
            grove = next((a for a in self.areas_geo if a[1] == "grove" and x is not None
                          and polygon_contains(a[3], x, y)), None)
            plot = next((a for a in self.areas_geo if a[1] == "plot" and x is not None
                         and polygon_contains(a[3], x, y)), None)
            if grove:
                area_uid, linked_grove = grove[0], linked_grove + 1
            elif plot:
                area_uid, linked_plot = plot[0], linked_plot + 1
            elif _clean(r["plot"]) and _clean(r["plot"]).lower() in plot_by_name:
                area_uid, linked_plot = plot_by_name[_clean(r["plot"]).lower()], linked_plot + 1
            if r["grove_fid"] is not None and ("groves", r["grove_fid"]) in self.fidmap and not grove:
                area_uid = self.fidmap[("groves", r["grove_fid"])][1]
                linked_grove += 1

            common = _clean(r["common_name"])
            sp_uid = self._species(_clean(r["species"]), _base_name(common), {
                "growth_form": _clean(r["growth_form"]), "layer_type": _clean(r["layer_type"]),
                "native_status": _clean(r["native_status"]),
                "conservation_status": _clean(r["conservation_status"])})
            spot_uid = self._insert("spots", self._row(
                layer="plant_spot", name=common, area_uid=area_uid, geom=r["geom"],
                attrs=json.dumps({k: r[k] for k in ("planned_spacing_m",) if r[k] is not None})))
            functions = [c[5:] for c in func_cols if str(r[c] or "").lower() in ("1", "true", "yes")]
            attrs = {"functions": functions} if functions else {}
            for k in ("bf_shade_species",):
                if _clean(r[k]):
                    attrs[k] = _clean(r[k])
            planted = _clean(r["planting_date"])
            p_uid = self._insert("plantings", self._row(
                spot_uid=spot_uid, area_uid=area_uid, species_uid=sp_uid, label=_base_name(common),
                number=_number(common),
                source=_clean(r["source"]), count=int(r["count"] or 1), planted_on=planted,
                status="alive", notes=_clean(r["notes"]), attrs=json.dumps(attrs, sort_keys=True)))
            planting_of[r["fid"]] = p_uid
            self.fidmap[("plants", r["fid"])] = ("planting", p_uid)
            if planted:
                self._insert("events", self._row(at=planted, kind="planted", subject_type="planting",
                                                 subject_uid=p_uid, origin="import", geom=r["geom"],
                                                 attrs=json.dumps({"source": _clean(r["source"])})))
            m = {k: r[k] for k in ("height_m", "health_status") if r[k] not in (None, "")}
            if m:
                self._insert("events", self._row(at=self.saved_on, kind="measured", subject_type="planting",
                                                 subject_uid=p_uid, origin="import",
                                                 notes=QGIS_MEASURE_NOTE % self.saved_on,
                                                 attrs=json.dumps(m)))
        for a, b in alias.items():
            planting_of[a] = planting_of[b]
            self.fidmap[("plants", a)] = ("planting", planting_of[b])

        support = mother = 0
        for r in keep:
            p = planting_of[r["fid"]]
            if r["support_plant_fid"] is not None and int(r["support_plant_fid"]) in planting_of:
                self.out.execute("UPDATE plantings SET support_uid=? WHERE uid=?",
                                 (planting_of[int(r["support_plant_fid"])], p))
                support += 1
            mm = re.search(r"mother plant\s*(?:FID|#)?\s*(\d+)", r["source"] or "", re.I)
            if mm and int(mm.group(1)) in planting_of:
                self.out.execute("UPDATE plantings SET mother_uid=? WHERE uid=?",
                                 (planting_of[int(mm.group(1))], p))
                mother += 1
        self.report["plants"] = {
            "rows": len(rows), "kept": len(keep), "duplicates_merged": len(alias),
            "support_links": support, "mother_links": mother,
            "linked_to_grove": linked_grove, "linked_to_plot_only": linked_plot,
            "not_linked": len(keep) - linked_grove - linked_plot,
        }
        if support:
            self.report["fixes"].append("Linked %d climbers to their support tree" % support)
        if mother:
            self.report["fixes"].append("Linked %d cuttings to their mother plant (from the source notes)" % mother)

    def _event_from(self, layer: str, r: sqlite3.Row, kind: str, at_col: str = "date",
                    skip: Optional[set] = None, photo_col: Optional[str] = "photo") -> Optional[str]:
        stype, suid = self._ref(r)
        if kind == "photo" and photo_col and photo_col in r.keys() and _clean(r[photo_col]):
            # Duplicate plant rows often carry the same photo twice: keep it once per subject.
            key = (suid, _clean(r[photo_col]))
            seen = self.__dict__.setdefault("_photos_seen", set())
            if key in seen:
                self.report["duplicate_photos_skipped"] = self.report.get("duplicate_photos_skipped", 0) + 1
                return None
            seen.add(key)
        at = _clean(r[at_col]) if at_col in r.keys() else None
        geom = r["geom"] if "geom" in r.keys() and blob_to_geojson(r["geom"]) else None
        uid = self._insert("events", self._row(
            at=at or self.now[:10], kind=kind, subject_type=stype, subject_uid=suid,
            quantity=r["quantity"] if "quantity" in r.keys() and isinstance(r["quantity"], (int, float)) else None,
            notes=_clean(r["notes"]) if "notes" in r.keys() else (_clean(r["note"]) if "note" in r.keys() else None),
            origin="import", geom=geom,
            attrs=self._attrs(r, {at_col, "notes", "note", "photo"} | (skip or set()))))
        if photo_col and photo_col in r.keys():
            self._add_media(uid, r[photo_col], r["caption"] if "caption" in r.keys() else None, at)
        return uid

    def _import_records(self) -> None:
        simple = [("plant_photos", "photo"), ("observations", "observation"),
                  ("activities", "activity"), ("compost_activities", "compost_activity"),
                  ("birds", "bird_sighting"), ("fish_stock", "fish_stocked")]
        for layer, kind in simple:
            if layer in self.layers:
                for r in self._rows(layer):
                    at_col = "stocking_date" if layer == "fish_stock" else "date"
                    self._event_from(layer, r, kind, at_col=at_col)
        if "soil_tests" in self.layers:
            plots = {}
            if "plots" in self.layers:
                plots = {(_clean(p["name"]) or "").lower(): self.fidmap[("plots", p["fid"])][1] for p in self._rows("plots")}
            for r in self._rows("soil_tests"):
                puid = plots.get((_clean(r["plot"]) or "").lower())
                self._insert("events", self._row(
                    at=_clean(r["sample_date"]) or self.now[:10], kind="soil_test",
                    subject_type="area" if puid else "farm", subject_uid=puid, origin="import",
                    notes=_clean(r["notes"]), attrs=self._attrs(r, {"sample_date", "notes", "plot"})))
        if "certifications" in self.layers:
            for r in self._rows("certifications"):
                name = _clean(r["certification_name"]) or "Certification"
                low = name.lower()
                std = ("bird-friendly" if "bird friendly" in low else "pgs-india" if "pgs" in low and "api" not in low
                       else "npop" if "npop" in low else "apiculture" if "api" in low else "other")
                self._insert("certifications", self._row(
                    standard=std, name=name, scope=_clean(r["scope"]), status=_clean(r["status"]),
                    applied_on=_clean(r["applied_date"]), certified_on=_clean(r["certified_date"]),
                    expires_on=_clean(r["expiry_date"]), body=_clean(r["certifying_body"]),
                    number=_clean(r["certificate_number"]), notes=_clean(r["notes"])))
        if "inventory_baseline" in self.layers:
            for r in self._rows("inventory_baseline"):
                sp = self._species(_clean(r["species"]), None, {
                    "growth_form": _clean(r["growth_form"]), "native_status": _clean(r["native_status"])})
                self._insert("events", self._row(
                    at=self.now[:10], kind="baseline_count", subject_type="species", subject_uid=sp,
                    quantity=r["count"], origin="import", attrs=self._attrs(r, {"species"})))

    def _import_custom(self, layers: List[str]) -> None:
        for layer in layers:
            rows = self._rows(layer) if self._has_fid(layer) else []
            kinds = {geometry_kind(blob_to_geojson(r["geom"])) for r in rows if "geom" in r.keys()} - {"none"}
            geom = kinds.pop() if len(kinds) == 1 else "none"
            cols = [c for c in (rows[0].keys() if rows else []) if c not in ("fid", "geom")]
            key = "custom_" + re.sub(r"[^a-z0-9]+", "_", layer.lower()).strip("_")
            self._insert("layer_defs", self._row(uid=key, name=layer.replace("_", " ").title(), geometry=geom,
                                                 origin="custom", fields_json=json.dumps(
                                                     [{"key": c, "label": c.replace("_", " ")} for c in cols])))
            table = {"point": "spots", "line": "lines", "area": "areas"}.get(geom)
            for r in rows:
                if table:
                    name = next((_clean(r[c]) for c in NAME_COLS if c in r.keys() and _clean(r[c])), None)
                    self._insert(table, self._row(layer=key, name=name, attrs=self._attrs(r, set()), geom=r["geom"]))
                else:
                    self._insert("events", self._row(at=self.now[:10], kind="record", subject_type="farm",
                                                     origin="import", attrs=json.dumps(
                                                         {"layer": key, **json.loads(self._attrs(r, set()))})))
            self.report["fixes"].append("Kept your custom layer '%s' (%d rows)" % (layer, len(rows)))

    def _has_fid(self, layer: str) -> bool:
        return any(c[1] == "fid" for c in self.src.execute('PRAGMA table_info("%s")' % layer))


def import_gpkg(src: str, out: str, farm_name: str, device_uid: str = "import",
                photo_root: Optional[str] = None) -> Dict[str, Any]:
    return Importer(src, out, farm_name, device_uid, photo_root).run()
