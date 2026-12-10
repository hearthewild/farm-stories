"""The plant list: plants common on farms in India, so a kind typed or picked brings its details with it.

Each plant has a name, other names it goes by (local names, spellings), its scientific name, its type (tree, palm,
bamboo or grass, shrub, climber or vine, herb, ground cover), its layer in a food forest (canopy, sub-canopy,
understory, ground cover, climber), whether it is native to India ("Verify" where that isn't clear) and the jobs it
does on a farm. The list lives in plantdb.json. A farm's own records always win: details are only filled where the
farm has none, and a name that means different plants in different places ("unsure") is never filled in by itself.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from functools import lru_cache
from typing import Any, Dict, List, Optional

FORMS = ("Tree", "Palm", "Bamboo/Grass", "Shrub", "Climber/Vine", "Herb", "Ground cover")
LAYERS = ("Canopy", "Sub-canopy", "Understory", "Ground cover", "Climber")
NATIVE = ("Native", "Non-native", "Verify")


@lru_cache(maxsize=None)
def plants() -> List[Dict[str, Any]]:
    with open(os.path.join(os.path.dirname(__file__), "plantdb.json"), encoding="utf-8") as f:
        return json.load(f)["plants"]


def _key(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[‘’'`\"]", "", str(s or ""))).strip().lower()


@lru_cache(maxsize=None)
def _index() -> Dict[str, Dict[str, Any]]:
    ix: Dict[str, Dict[str, Any]] = {}
    for p in plants():  # names first, so a plant's own name always wins over another's other name
        ix.setdefault(_key(p["name"]), p)
    for p in plants():
        for a in p.get("also", []):
            ix.setdefault(_key(a), p)
    for p in plants():
        ix.setdefault(_key(p["sci"]), p)
    return ix


def find(name: Optional[str]) -> Optional[Dict[str, Any]]:
    """The plant a name stands for: its name, any other name, or its scientific name ("Silver Oak #14" too)."""
    k = _key(name)
    if not k:
        return None
    ix = _index()
    return ix.get(k) or ix.get(re.sub(r"\s+#?\d+[a-z]?$", "", k))


def is_climber(form: Optional[str], layer: Optional[str]) -> bool:
    return "climb" in str(form or "").lower() or str(layer or "").lower() == "climber"


def traits(name: Optional[str]) -> Dict[str, Any]:
    """Details for a new kind on the farm: its usual name and scientific name, type, layer and native status. Nothing
    for a name the list doesn't know, or one that means different plants in different places."""
    p = find(name)
    if not p or p.get("unsure"):
        return {}
    return {"common_name": p["name"], "scientific_name": p["sci"], "growth_form": p["form"],
            "canopy_layer": p["layer"], "native_status": p["native"]}


def fill_species(con: sqlite3.Connection) -> int:
    """Fills in what the farm's kinds are missing (type, layer, native status, scientific name) from the list. Only
    empty details are filled. A kind that came with only one name (farmOS kept "Grapefruit" as its scientific name)
    gets that name as its common name, and the real scientific name. Returns how many kinds changed."""
    changed = 0
    rows = con.execute("SELECT uid, common_name, scientific_name, growth_form, canopy_layer, native_status FROM species "
                       "WHERE deleted_at IS NULL").fetchall()
    for uid, common, sci, form, layer, native in rows:
        p = find(common) or find(sci)
        if not p or p.get("unsure"):
            continue
        new: Dict[str, Any] = {}
        if not common and sci and _key(sci) != _key(p["sci"]):
            new["common_name"], new["scientific_name"] = sci, p["sci"]  # its one name was a common name
        elif not common:
            new["common_name"] = p["name"]
        elif not sci:
            new["scientific_name"] = p["sci"]
        for col, cur, v in (("growth_form", form, p["form"]), ("canopy_layer", layer, p["layer"]),
                            ("native_status", native, p["native"])):
            if not cur:
                new[col] = v
        if new:
            con.execute("UPDATE species SET %s, updated_at=strftime('%%Y-%%m-%%dT%%H:%%M:%%SZ','now') WHERE uid=?"
                        % ", ".join("%s=?" % k for k in new), (*new.values(), uid))
            changed += 1
    return changed


def kinds(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Kinds to choose from as a name is typed: the farm's own first (with how many are growing), then the list's.
    Threatened species are left out."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for r in con.execute(
            "SELECT COALESCE(sp.common_name, sp.scientific_name) AS name, sp.scientific_name, sp.growth_form, "
            "sp.canopy_layer, sp.native_status, sp.common_name IS NULL AS one_name, "
            "(SELECT count(*) FROM plantings p WHERE p.species_uid=sp.uid AND p.deleted_at IS NULL "
            " AND p.status='alive') AS growing "
            "FROM species sp WHERE sp.deleted_at IS NULL AND COALESCE(sp.sensitive,0)=0 "
            "AND COALESCE(sp.common_name, sp.scientific_name) IS NOT NULL ORDER BY growing DESC, name"):
        name, sci, form, layer, native, one_name, growing = r
        if _key(name) in seen:
            continue
        p = find(name) or find(sci)
        seen.add(_key(name))
        if p:
            seen.add(_key(p["name"]))
        out.append({"name": name, "sci": (None if one_name else sci) or (p or {}).get("sci"),
                    "form": form or (p or {}).get("form"), "layer": layer or (p or {}).get("layer"),
                    "native": native or (p or {}).get("native"), "also": (p or {}).get("also", []),
                    "jobs": (p or {}).get("jobs", []), "note": (p or {}).get("note"), "growing": growing,
                    "on_farm": True})
    for p in plants():
        if _key(p["name"]) in seen:
            continue
        out.append({"name": p["name"], "sci": p["sci"], "form": p["form"], "layer": p["layer"], "native": p["native"],
                    "also": p.get("also", []), "jobs": p.get("jobs", []), "note": p.get("note"), "growing": 0,
                    "on_farm": False})
    return out
