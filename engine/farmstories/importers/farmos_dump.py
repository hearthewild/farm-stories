"""Make a plain bundle from a farmOS 3 database, for importers/farmos.py.

farmOS keeps its records in MySQL or PostgreSQL (Drupal tables) and its uploads in the site's private files folder.
This reads the database through the `mysql` command line (any command that takes a query on stdin and prints tab-
separated rows, e.g. `docker exec -i farmos-db mysql -uroot farmdb`) and writes:

  <out>/farmos.json   assets, logs, quantities, terms and files, with their links, exactly as farmOS had them
  <out>/files/...     copied separately (the caller copies the private files folder; paths here are relative to it)

Nothing is changed in farmOS. Usage:

  python3 -m farmstories.importers.farmos_dump --mysql "docker exec -i farmos-db mysql -uroot farmdb" --out BUNDLE
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
from typing import Any, Dict, List


def _unescape(v: str) -> str:
    out, i = [], 0
    while i < len(v):
        c = v[i]
        if c == "\\" and i + 1 < len(v):
            out.append({"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\"}.get(v[i + 1], v[i + 1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def query(cmd: List[str], sql: str) -> List[Dict[str, Any]]:
    # --batch escapes tabs, newlines and backslashes inside values, so one line is one row.
    out = subprocess.run(cmd + ["--batch"], input=sql.encode(), capture_output=True, check=True).stdout.decode("utf-8")
    lines = [l for l in out.split("\n") if l]
    if not lines:
        return []
    head = lines[0].split("\t")
    rows = []
    for l in lines[1:]:
        vals = [None if v == "NULL" else _unescape(v) for v in l.split("\t")]
        rows.append(dict(zip(head, vals)))
    return rows


def _many(cmd: List[str], table: str, col: str) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for r in query(cmd, "SELECT entity_id, %s FROM %s WHERE deleted=0 ORDER BY entity_id, delta" % (col, table)):
        out.setdefault(r["entity_id"], []).append(r[col])
    return out


def dump(cmd: List[str]) -> Dict[str, Any]:
    terms = {r["tid"]: {"vocabulary": r["vid"], "name": r["name"]} for r in query(cmd,
             "SELECT tid, vid, name FROM taxonomy_term_field_data")}
    files = {r["fid"]: {"name": r["filename"], "path": r["uri"].split("://", 1)[-1], "mime": r["filemime"],
                        "size": int(r["filesize"] or 0), "created": int(r["created"])}
             for r in query(cmd, "SELECT fid, filename, uri, filemime, filesize, created FROM file_managed")}
    a_geom = {r["entity_id"]: r["intrinsic_geometry_value"] for r in query(cmd,
              "SELECT entity_id, intrinsic_geometry_value FROM asset__intrinsic_geometry WHERE deleted=0")}
    a_parent = _many(cmd, "asset__parent", "parent_target_id")
    a_type = _many(cmd, "asset__plant_type", "plant_type_target_id")
    a_img = _many(cmd, "asset__image", "image_target_id")
    a_file = _many(cmd, "asset__file", "file_target_id")
    assets = []
    for r in query(cmd, "SELECT id, type, name, status, notes__value AS notes, created, changed, is_location, is_fixed "
                        "FROM asset_field_data ORDER BY id"):
        i = r["id"]
        assets.append({"id": int(i), "type": r["type"], "name": (r["name"] or "").strip(), "status": r["status"],
                       "notes": r["notes"], "created": int(r["created"]), "changed": int(r["changed"]),
                       "is_location": r["is_location"] == "1", "geometry": a_geom.get(i),
                       "parents": [int(x) for x in a_parent.get(i, [])],
                       "plant_types": [terms.get(x, {}).get("name") for x in a_type.get(i, [])],
                       "images": [int(x) for x in a_img.get(i, [])], "files": [int(x) for x in a_file.get(i, [])]})
    qty = {}
    for r in query(cmd, "SELECT id, measure, value__numerator AS n, value__denominator AS d, units, label, "
                        "inventory_adjustment AS adj, inventory_asset AS inv FROM quantity"):
        qty[r["id"]] = {"measure": r["measure"], "value": (float(r["n"]) / float(r["d"])) if r["n"] and r["d"] else None,
                        "unit": terms.get(r["units"], {}).get("name") if r["units"] else None, "label": r["label"],
                        "inventory": r["adj"], "inventory_asset": int(r["inv"]) if r["inv"] else None}
    l_asset = _many(cmd, "log__asset", "asset_target_id")
    l_loc = _many(cmd, "log__location", "location_target_id")
    l_qty = _many(cmd, "log__quantity", "quantity_target_id")
    l_cat = _many(cmd, "log__category", "category_target_id")
    l_img = _many(cmd, "log__image", "image_target_id")
    l_file = _many(cmd, "log__file", "file_target_id")
    l_geom = {r["entity_id"]: r["geometry_value"] for r in query(cmd,
              "SELECT entity_id, geometry_value FROM log__geometry WHERE deleted=0")}
    logs = []
    for r in query(cmd, "SELECT id, type, name, status, notes__value AS notes, timestamp, created, is_movement "
                        "FROM log_field_data ORDER BY timestamp, id"):
        i = r["id"]
        logs.append({"id": int(i), "type": r["type"], "name": (r["name"] or "").strip(), "status": r["status"],
                     "notes": r["notes"], "timestamp": int(r["timestamp"]), "created": int(r["created"]),
                     "is_movement": r["is_movement"] == "1", "geometry": l_geom.get(i),
                     "assets": [int(x) for x in l_asset.get(i, [])], "locations": [int(x) for x in l_loc.get(i, [])],
                     "quantities": [qty[x] for x in l_qty.get(i, []) if x in qty],
                     "categories": [terms.get(x, {}).get("name") for x in l_cat.get(i, [])],
                     "images": [int(x) for x in l_img.get(i, [])], "files": [int(x) for x in l_file.get(i, [])]})
    return {"format": "farmos-bundle/1", "farmos": "3.x", "terms": terms, "files": files, "assets": assets, "logs": logs}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mysql", required=True, help="command that runs mysql on the farmOS database")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    b = dump(shlex.split(a.mysql))
    with open(os.path.join(a.out, "farmos.json"), "w", encoding="utf-8") as f:
        json.dump(b, f, ensure_ascii=False, indent=1)
    print("assets %d, logs %d, files %d" % (len(b["assets"]), len(b["logs"]), len(b["files"])))


if __name__ == "__main__":
    main()
