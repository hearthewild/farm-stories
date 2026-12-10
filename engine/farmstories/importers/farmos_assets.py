"""farmOS equipment, sensors and structures into the machines and buildings register (book 'assets').

farmOS keeps a machine's purchase in its notes, as people write it: "Purchased on 3-Jun-2022 from Rs. 6650 from
<shop>" or "for Rs. 16,000". This reads the day, the price and the shop out of those words; anything it cannot read
stays in the notes for the farmer to fill in. Safe to run again: each farmOS asset becomes one register entry, linked
to its map item, and an entry the farmer already changed is left alone."""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from typing import Any, Dict, Optional, Tuple

from .. import book as _book

MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
# Words in a name that say which kind of asset it is, first match wins.
KIND_WORDS = [("battery", "battery"), ("batteries", "battery"), ("inverter", "inverter"), ("solar water heater", "water heater"),
              ("heater", "water heater"), ("solar panel structure", "building"), ("solar", "solar panels"), ("pump", "pump"),
              ("motor", "pump"), ("drip", "irrigation"), ("brushcutter", "machine"), ("brush cutter", "machine"),
              ("tractor", "vehicle"), ("tiller", "machine"), ("wheel barrow", "tool"), ("wheelbarrow", "tool"),
              ("bin", "tool"), ("fence", "fence"), ("house", "house"), ("home", "house"), ("room", "building"),
              ("shed", "building"), ("structure", "building"), ("raspberry", "sensor"), ("weather", "sensor"), ("sensor", "sensor")]


def kind_of(name: str, farmos_type: str) -> str:
    low = (name or "").lower()
    k = next((k for w, k in KIND_WORDS if w in low), None)
    return k or {"sensor": "sensor", "structure": "building", "material": "irrigation"}.get(farmos_type, "other")


def purchase(notes: str) -> Dict[str, Any]:
    """{bought_on, cost, supplier, installed_on} read from farmOS notes, as far as they go."""
    out: Dict[str, Any] = {}
    t = notes or ""
    m = re.search(r"(?:purchased|bought|installed|inaugurated|started use)\s+(?:on\s+)?(\d{1,2})(?:st|nd|rd|th)?[-\s]([A-Za-z]{3})[a-z]*[-\s,]+(\d{4})", t, re.I)
    if m and m.group(2).lower() in MONTHS:
        day = dt.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))).isoformat()
        out["installed_on" if re.match(r"(installed|inaugurated|started)", m.group(0), re.I) else "bought_on"] = day
    m = re.search(r"Rs\.?\s*([\d,]+(?:\.\d+)?)", t, re.I)
    if m:
        out["cost"] = float(m.group(1).replace(",", ""))
    m = re.search(r"Rs\.?\s*[\d,.]+\s+from\s+(.+?)(?:\s+in the name|\s+by\s|[.\n]|$)", t, re.I)
    if m:
        out["supplier"] = m.group(1).strip()
    hp = re.search(r"(\d+(?:\.\d+)?)\s*HP", t + " " , re.I)
    if hp:
        out.setdefault("attrs", {})["hp"] = float(hp.group(1))
    return out


def from_spots(con: sqlite3.Connection) -> Dict[str, int]:
    rep = {"added": 0, "kept": 0}
    items = [("spots", u, n, l, no, a) for u, n, l, no, a in con.execute(
        "SELECT uid, name, layer, notes, attrs FROM spots WHERE deleted_at IS NULL AND layer IN ('equipment','sensor','material') "
        "AND json_extract(attrs,'$.from')='farmOS'")]
    items += [("areas", u, n, l, no, a) for u, n, l, no, a in con.execute(
        "SELECT uid, name, layer, notes, attrs FROM areas WHERE deleted_at IS NULL AND layer='building' AND uid LIKE 'farmos-asset-%'")]
    for table, uid, name, layer, notes, attrs in items:
        a = json.loads(attrs or "{}")
        auid = "asset-" + uid
        if con.execute("SELECT 1 FROM assets WHERE uid=?", (auid,)).fetchone():
            rep["kept"] += 1
            continue
        p = purchase((notes or "") + " " + (name or ""))
        body: Dict[str, Any] = {"uid": auid, "name": name, "kind": kind_of(name, {"equipment": "equipment"}.get(layer, layer if layer != "building" else "structure")),
                                "status": "active", "notes": notes,
                                ("spot_uid" if table == "spots" else "area_uid"): uid,
                                "attrs": dict(p.pop("attrs", {}), farmos_id=a.get("farmos_id"), **{"from": "farmOS"})}
        body.update(p)
        _book.add(con, "assets", body)
        rep["added"] += 1
    return rep
