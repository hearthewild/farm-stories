"""Soil tests: one record per sample in a lab's report, every value the report gives, with the lab's normal range
and whether each value is low, within range or high, and how it changed since the last test of the same place.

pH, EC, organic carbon and N, P, K have their own columns in `soil_tests`; the other values (calcium, magnesium,
sulphur and the micronutrients) and the report's details (lab, report number, date collected, the units N, P and K
are given in, and the lab's own ranges) are kept in `attrs`.
"""
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Dict, List, Optional

from . import plainjson as _plain

# key, label, unit, normal range (low, high; None = no limit), what a low value usually means.
# Ranges are the usual Indian soil-test ranges (as printed by most labs); a report's own ranges win when given.
# N, P and K are "available" N, P2O5 and K2O, in kg per acre here (kg/ha is converted).
PARAMS = (
    ("ph", "pH", "", 6.3, 8.3, "acid soil: lime or dolomite, and more organic matter"),
    ("ec", "Salts (EC)", "dS/m", None, 1.0, ""),
    ("oc_pct", "Organic carbon", "%", 0.51, 0.75, "little organic matter: compost, mulch and green manure"),
    ("n", "Nitrogen (N)", "kg/acre", 113.0, 227.0, "nitrogen: legumes, compost, jeevamrutham"),
    ("p", "Phosphorus (P₂O₅)", "kg/acre", 10.0, 25.0, "phosphorus: rock phosphate or bone meal, with compost"),
    ("k", "Potash (K₂O)", "kg/acre", 61.0, 120.0, "potash: wood ash, compost"),
    ("ca", "Calcium", "mg/kg", 301.0, None, "calcium: lime or gypsum"),
    ("mg", "Magnesium", "mg/kg", 120.01, None, "magnesium: dolomite"),
    ("s", "Sulphur", "mg/kg", 10.01, None, "sulphur: gypsum"),
    ("zn", "Zinc", "mg/kg", 1.0, None, "zinc: zinc sulphate, little and often"),
    ("fe", "Iron", "mg/kg", 4.51, None, "iron"),
    ("cu", "Copper", "mg/kg", 0.21, None, "copper"),
    ("mn", "Manganese", "mg/kg", 2.01, None, "manganese"),
    ("b", "Boron", "mg/kg", 0.51, None, "boron: borax, a very little"),
)
KEYS = tuple(p[0] for p in PARAMS)
# The texture groups crop advice speaks in (a lab's "sandy loam" or "clay loam" is filed under the nearest).
TEXTURES = ("sandy", "loamy", "clayey")
COLUMNS = ("ph", "ec", "oc_pct", "n", "p", "k")
KG_HA_PER_ACRE = 2.4711

# How labs name the values, to file a report read from a paper or a spreadsheet.
NAMES = (("ph", r"^p\s*h\b"), ("ec", r"\be\.?\s*c\b|conductiv|salt"), ("oc_pct", r"organic|\bo\.?\s*c\b"),
         ("n", r"nitrogen|\bn\b"), ("p", r"phosph|p2o5|\bp\b"), ("k", r"potas|k2o|\bk\b"), ("ca", r"calcium|\bca\b"),
         ("mg", r"magnes|\bmg\b"), ("s", r"sulph|sulf|\bs\b"), ("zn", r"zinc|\bzn\b"), ("fe", r"iron|\bfe\b"),
         ("cu", r"copper|\bcu\b"), ("mn", r"mangan|\bmn\b"), ("b", r"boron|\bb\b"))


def key_for(name: str) -> Optional[str]:
    """The key for a value as a lab names it ("Available. K2O" → "k"), or None."""
    n = re.sub(r"\b(available|avail|total)\b\.?", " ", str(name or "").lower()).strip(" .:")
    for key, rx in NAMES:
        if re.search(rx, n):
            return key
    return None


def _num(v: Any) -> Optional[float]:
    try:
        return _plain.number(str(v).replace(",", "")) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _range(text: Any) -> Optional[List[Optional[float]]]:
    """A lab's printed range ("6.3 to 8.3", "61 - 120", "> 301") as [low, high]."""
    s = str(text or "").strip()
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]
    if not nums:
        return None
    if s.startswith(">"):
        return [nums[0], None]
    if s.startswith("<"):
        return [None, nums[0]]
    return [nums[0], nums[1] if len(nums) > 1 else None]


def _row(con: sqlite3.Connection, r: sqlite3.Row) -> Dict[str, Any]:
    d = dict(r)
    d["attrs"] = json.loads(d.get("attrs") or "{}")
    return d


def tests(con: sqlite3.Connection) -> Dict[str, Any]:
    """Every soil test, newest first, each value with its unit, range, low/ok/high and the change since the place's
    previous test."""
    con.row_factory = sqlite3.Row
    try:
        rows = [_row(con, r) for r in con.execute(
            "SELECT * FROM soil_tests WHERE deleted_at IS NULL ORDER BY day, fid")]
    finally:
        con.row_factory = None
    names = {u: n for t in ("areas", "spots") for u, n in con.execute("SELECT uid, name FROM %s" % t)}
    docs = {u: t for u, t, v in con.execute("SELECT uid, title, vault FROM docs WHERE deleted_at IS NULL") if not v}
    last: Dict[str, Dict[str, float]] = {}
    out = []
    for t in rows:
        a = t["attrs"]
        per_ha = str(a.get("npk_unit") or "").lower().replace(" ", "") in ("kg/ha", "kg/hectare")
        own = a.get("ranges") or {}
        vals = []
        place = t.get("area_uid") or t.get("sample") or ""
        before = last.get(place, {})
        now: Dict[str, float] = {}
        for key, label, unit, lo, hi, low_means in PARAMS:
            v = t.get(key) if key in COLUMNS else _num(a[key] if key in a else (a.get("values") or {}).get(key))
            if v is None:
                continue
            if key in ("n", "p", "k") and per_ha:
                v = round(v / KG_HA_PER_ACRE, 2)
            rg = own.get(key)
            if key in ("n", "p", "k") and per_ha and isinstance(rg, list):      # the report's range is in its own unit
                rg = [x if x is None else round(x / KG_HA_PER_ACRE, 2) for x in rg]
            lo2, hi2 = (rg[0], rg[1]) if isinstance(rg, list) and len(rg) == 2 else (lo, hi)
            status = "low" if lo2 is not None and v < lo2 else "high" if hi2 is not None and v > hi2 else "ok"
            prev = before.get(key)
            vals.append({"key": key, "label": label, "unit": unit, "value": v, "low": lo2, "high": hi2,
                         "status": status, "lab_range": isinstance(rg, list), "change": None if prev is None else round(v - prev, 3),
                         "advice": low_means if status == "low" else ""})
            now[key] = v
        last[place] = {**before, **now}
        out.append({"uid": t["uid"], "day": t.get("day"), "sample": t.get("sample"), "area_uid": t.get("area_uid"),
                    "place": names.get(t.get("area_uid") or ""), "doc_uid": t.get("doc_uid"),
                    "doc": docs.get(t.get("doc_uid") or ""), "lab": a.get("lab"), "report_no": a.get("report_no"),
                    "collected_on": a.get("collected_on"), "notes": a.get("notes"), "values": vals,
                    # N, P, K as the report gives them, for the form (the ranges kept with them are in that unit)
                    "npk_unit": "kg/ha" if per_ha else "kg/acre", "npk": {k: t.get(k) for k in ("n", "p", "k")},
                    "texture": a.get("texture") if a.get("texture") in TEXTURES else None, "depth_cm": a.get("depth_cm"),
                    "low": [x["label"] for x in vals if x["status"] == "low"],
                    "high": [x["label"] for x in vals if x["status"] == "high"],
                    "missing": [p[1] for p in PARAMS if p[0] not in now]})
    out.reverse()
    return {"tests": out, "params": [{"key": k, "label": l, "unit": u, "low": lo, "high": hi} for k, l, u, lo, hi, _ in PARAMS],
            "how": "Each value is compared with the lab's own normal range when the report prints one, else with the "
                   "usual range Indian labs use. N, P and K are available N, P₂O₅ and K₂O per acre (reports in kg/ha "
                   "are converted). The change is since the last test of the same place."}


def from_reading(sample: Dict[str, Any]) -> Dict[str, Any]:
    """A sample as a model or a spreadsheet read it ({ph, ec, ..., others: [{name, value, unit, range}]}) as the
    fields of a soil test record. Values are filed by their names, never by their order."""
    body: Dict[str, Any] = {k: _num(sample.get(k)) for k in COLUMNS if _num(sample.get(k)) is not None}
    values: Dict[str, float] = {}
    ranges: Dict[str, List[Optional[float]]] = {}
    for o in sample.get("others") or []:
        k = key_for(o.get("name"))
        v = _num(o.get("value"))
        if not k or v is None:
            continue
        if k in COLUMNS:
            body.setdefault(k, v)
        else:
            values[k] = v
        rg = _range(o.get("range"))
        if rg:
            ranges[k] = rg
    body["values"] = values
    if ranges:
        body["ranges"] = ranges
    return body


# ------------------------------------------------------------------ water tests
# key, label, unit, normal range (low, high), what a value outside it usually means. Ranges follow the usual
# irrigation-water guidelines (FAO Irrigation and Drainage Paper 29); a report's own ranges win when given.
WATER_PARAMS = (
    ("ph", "pH", "", 6.5, 8.4, "outside 6.5 to 8.4: nutrients lock up; acid water eats pipes, alkaline water scales"),
    ("ec", "Salts (EC)", "dS/m", None, 0.7, "salty water: salt-shy crops (beans, citrus, onion, carrot) suffer; drip and mulch help"),
    ("tds", "Dissolved solids (TDS)", "mg/L", None, 450.0, "salty water: salt-shy crops suffer; drip and mulch help"),
    ("sar", "Sodium (SAR)", "", None, 6.0, "sodium closes up clay soil: gypsum and organic matter"),
    ("sodium", "Sodium", "mg/L", None, 70.0, "sodium burns leaves when sprayed on them: water the ground, not the leaves"),
    ("chloride", "Chloride", "mg/L", None, 140.0, "chloride burns the leaves of sensitive crops"),
    ("boron", "Boron", "mg/L", None, 0.7, "boron harms sensitive crops (citrus, beans) above this"),
    ("nitrate", "Nitrate (NO₃)", "mg/L", None, 45.0, "too much nitrate to drink; it does feed crops"),
    ("hardness", "Hardness (as CaCO₃)", "mg/L", None, 300.0, "hard water clogs drippers: flush and clean them often"),
    ("bicarbonate", "Bicarbonate", "mg/L", None, 500.0, "white spots on leaves and drippers; raises the soil's pH"),
    ("iron", "Iron", "mg/L", None, 1.5, "iron clogs drippers: let the water stand or filter it"),
)
WATER_KEYS = tuple(p[0] for p in WATER_PARAMS)
WATER_COLUMNS = ("ph", "ec", "tds")


def water_tests(con: sqlite3.Connection) -> Dict[str, Any]:
    """Every water test, newest first, each value against the usual irrigation range, with the change since the
    previous test of the same source."""
    con.row_factory = sqlite3.Row
    try:
        rows = [_row(con, r) for r in con.execute(
            "SELECT * FROM water_tests WHERE deleted_at IS NULL ORDER BY day, fid")]
    finally:
        con.row_factory = None
    names = {u: n for t in ("areas", "spots") for u, n in con.execute("SELECT uid, name FROM %s" % t)}
    docs = {u: t for u, t, v in con.execute("SELECT uid, title, vault FROM docs WHERE deleted_at IS NULL") if not v}
    last: Dict[str, Dict[str, float]] = {}
    out = []
    for t in rows:
        a = t["attrs"]
        own = a.get("ranges") or {}
        place = t.get("spot_uid") or t.get("area_uid") or t.get("source") or ""
        before = last.get(place, {})
        now: Dict[str, float] = {}
        vals = []
        for key, label, unit, lo, hi, means in WATER_PARAMS:
            v = t.get(key) if key in WATER_COLUMNS else _num(a.get(key))
            if v is None:
                continue
            rg = own.get(key)
            lo2, hi2 = (rg[0], rg[1]) if isinstance(rg, list) and len(rg) == 2 else (lo, hi)
            status = "low" if lo2 is not None and v < lo2 else "high" if hi2 is not None and v > hi2 else "ok"
            prev = before.get(key)
            vals.append({"key": key, "label": label, "unit": unit, "value": v, "low": lo2, "high": hi2, "status": status,
                         "lab_range": isinstance(rg, list), "change": None if prev is None else round(v - prev, 3),
                         "advice": means if status != "ok" else ""})
            now[key] = v
        last[place] = {**before, **now}
        out.append({"uid": t["uid"], "day": t.get("day"), "source": t.get("source"), "spot_uid": t.get("spot_uid"),
                    "area_uid": t.get("area_uid"), "spot": names.get(t.get("spot_uid") or ""),
                    "place": names.get(t.get("area_uid") or ""), "doc_uid": t.get("doc_uid"),
                    "doc": docs.get(t.get("doc_uid") or ""), "lab": a.get("lab"), "kit": bool(a.get("kit")),
                    "notes": a.get("notes"), "values": vals,
                    "flags": [x["label"] for x in vals if x["status"] != "ok"]})
    out.reverse()
    return {"tests": out, "params": [{"key": k, "label": l, "unit": u, "low": lo, "high": hi} for k, l, u, lo, hi, _ in WATER_PARAMS],
            "how": "Each value is compared with the lab's own range when the report prints one, else with the usual "
                   "range for watering crops (FAO Irrigation and Drainage Paper 29). TDS in mg/L is about 640 × EC "
                   "in dS/m. The change is since the last test of the same well, pond or tank."}
