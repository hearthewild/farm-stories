"""The farm's working records, kept one way: machines and buildings, harvest lots, stock, nursery batches, the people
who work, the days they worked, irrigation runs and season budgets (version 7 of the farm file).

Every kind is a table with its own fields (KINDS says which, and what each may hold). `listing`, `add`, `update` and
`remove` work for all of them; what is particular to a kind happens in its hook:

- an asset with a cost goes into the books as a bill (category "Machinery and buildings", or "Land" for land), so the
  money pages see what the farm paid for it; changing or removing the asset changes or removes that bill;
- a work day with a wage goes into the books as a Labour bill, with the block and crop it was for, so labour is
  counted once, in the books, and can be told apart there;
- an irrigation run works out the water it gave from its minutes and the flow (typed, or the zone's design flow);
- a stock move is only use, making or counting: what was bought comes from the bills.

Money is in the farm's base currency. Removing a record marks it deleted (deleted_at), as everywhere in the farm file.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import plainjson as _plain
from . import counts as _counts
from . import ids as _ids

ASSET_KINDS = ("land", "house", "building", "fence", "pump", "solar panels", "inverter", "battery", "water heater",
               "irrigation", "machine", "tool", "vehicle", "sensor", "other")
FATES = ("sold", "kept", "processed", "given", "lost", "")
STOCK_WHY = ("used", "made", "counted", "lost", "bought")
METHODS = ("seed", "cutting", "graft", "air layer", "division", "bought in", "other")
NURSERY_STATUS = ("growing", "ready", "planted", "failed")
WORK_TASKS = ("weeding", "planting", "harvest", "pruning", "spraying", "watering", "mulching", "manure", "building",
              "fencing", "nursery", "repairs", "other")
SOURCES = ("borewell", "open well", "pond", "tank", "rain tank", "stream", "other")
ASSET_STATUS = ("active", "retired", "broken", "sold")
ANIMAL_KINDS = ("fish", "poultry", "duck", "cattle", "goat", "sheep", "pig", "rabbit", "bees", "other")
# What can happen to a group of animals. The first set changes how many there are.
ANIMAL_IN = ("added", "born")
ANIMAL_OUT = ("died", "killed", "given", "sold", "eaten")
ANIMAL_WHAT = ANIMAL_IN + ANIMAL_OUT + ("counted", "fed", "treated", "seen", "note")
COMPOST_KINDS = ("solid", "liquid")
COMPOST_METHODS = ("heap", "pit", "vermicompost", "leaf mould", "biochar", "jeevamrutham", "ghanajeevamrutham",
                   "panchagavya", "fish pond water", "fish amino acid", "beejamrutham", "plant tea", "other")
COMPOST_STATUS = ("making", "ready", "used", "failed")
COMPOST_LOG = ("added", "turned", "stirred", "watered", "checked", "topped up", "drained", "applied", "measured")
CARRIES = ("water", "manure water", "overflow", "rain")
WATER_SOURCES = ("borewell", "open well", "pond", "tank", "rain tank", "stream", "canal", "tap", "other")
FEEDS = ("compost", "vermicompost", "manure", "bird droppings", "bat guano", "poultry litter", "green manure", "mulch",
         "chop and drop", "wood ash", "biochar", "liquid manure", "lime", "rock phosphate", "other")

# field: (type, required, choices).  Types: text, day, num, int, bool, json
F = Tuple[str, bool, Optional[Tuple[str, ...]]]
KINDS: Dict[str, Dict[str, Any]] = {
    "assets": {"label": "Machines and buildings", "order": "COALESCE(bought_on, installed_on, '') DESC", "fields": {
        "name": ("text", True, None), "kind": ("text", True, ASSET_KINDS), "make": ("text", False, None),
        "model": ("text", False, None), "serial": ("text", False, None), "bought_on": ("day", False, None),
        "cost": ("num", False, None), "supplier": ("text", False, None), "invoice_no": ("text", False, None),
        "installed_on": ("day", False, None), "warranty_until": ("day", False, None), "warranty_ref": ("text", False, None),
        "life_years": ("num", False, None), "status": ("text", False, ASSET_STATUS), "retired_on": ("day", False, None),
        "spot_uid": ("text", False, None), "area_uid": ("text", False, None), "notes": ("text", False, None)}},
    "harvest_lots": {"label": "Harvest lots", "order": "day DESC, fid DESC", "fields": {
        "code": ("text", False, None), "day": ("day", True, None), "crop": ("text", True, None),
        "species_uid": ("text", False, None), "area_uid": ("text", False, None), "planting_uid": ("text", False, None),
        "weight_kg": ("num", False, None), "count": ("int", False, None), "grade": ("text", False, None),
        "moisture_pct": ("num", False, None), "fate": ("text", False, FATES), "dry_kg": ("num", False, None),
        "dried_on": ("day", False, None), "notes": ("text", False, None)}},
    "stock_items": {"label": "Stock", "order": "lower(name)", "fields": {
        "name": ("text", True, None), "category": ("text", False, None), "unit": ("text", False, None),
        "organic": ("text", False, None), "reorder_at": ("num", False, None), "notes": ("text", False, None)}},
    "stock_moves": {"label": "Stock used and made", "order": "day DESC, fid DESC", "fields": {
        "item_uid": ("text", True, None), "day": ("day", True, None), "qty": ("num", True, None),
        "why": ("text", True, STOCK_WHY), "area_uid": ("text", False, None), "notes": ("text", False, None)}},
    "nursery_batches": {"label": "Nursery", "order": "COALESCE(started_on,'') DESC", "fields": {
        "code": ("text", False, None), "crop": ("text", True, None), "species_uid": ("text", False, None),
        "variety": ("text", False, None), "method": ("text", False, METHODS), "started_on": ("day", False, None),
        "started_count": ("int", False, None), "alive_count": ("int", False, None), "source": ("text", False, None),
        "mother_uid": ("text", False, None), "status": ("text", False, NURSERY_STATUS), "ready_on": ("day", False, None),
        "notes": ("text", False, None)}},
    "workers": {"label": "People", "order": "active DESC, lower(name)", "fields": {
        "name": ("text", True, None), "role": ("text", False, None), "day_wage": ("num", False, None),
        "active": ("bool", False, None), "notes": ("text", False, None)}},
    "work_days": {"label": "Work days", "order": "day DESC, fid DESC", "fields": {
        "day": ("day", True, None), "worker_uid": ("text", False, None), "person": ("text", False, None),
        "days": ("num", False, None), "hours": ("num", False, None), "task": ("text", False, None),
        "area_uid": ("text", False, None), "crop": ("text", False, None), "wage": ("num", False, None),
        "paid": ("bool", False, None), "notes": ("text", False, None)}},
    "irrigation_runs": {"label": "Watering", "order": "day DESC, COALESCE(start,'') DESC", "fields": {
        "day": ("day", True, None), "start": ("text", False, None), "minutes": ("num", True, None),
        "zone_uid": ("text", False, None), "line_uid": ("text", False, None), "source": ("text", False, SOURCES),
        "pump_uid": ("text", False, None), "flow_lph": ("num", False, None), "notes": ("text", False, None)}},
    "animal_groups": {"label": "Animals", "order": "status, COALESCE(started_on,'') DESC", "fields": {
        "name": ("text", True, None), "kind": ("text", True, ANIMAL_KINDS), "breed": ("text", False, None),
        "scientific": ("text", False, None), "started_on": ("day", False, None), "started_count": ("int", False, None),
        "source": ("text", False, None), "cost": ("num", False, None), "home_area_uid": ("text", False, None),
        "home_spot_uid": ("text", False, None), "status": ("text", False, ("active", "ended")),
        "notes": ("text", False, None)}},
    "animal_events": {"label": "Animal records", "order": "day DESC, fid DESC", "fields": {
        "day": ("day", True, None), "group_uid": ("text", True, None), "what": ("text", True, ANIMAL_WHAT),
        "count": ("int", False, None), "qty": ("num", False, None), "unit": ("text", False, None),
        "stock_uid": ("text", False, None), "cause": ("text", False, None), "to_whom": ("text", False, None),
        "amount": ("num", False, None), "notes": ("text", False, None)}},
    "compost_batches": {"label": "Compost and manure", "order": "COALESCE(started_on,'') DESC", "fields": {
        "code": ("text", False, None), "name": ("text", False, None), "kind": ("text", True, COMPOST_KINDS),
        "method": ("text", False, COMPOST_METHODS), "started_on": ("day", False, None), "ready_on": ("day", False, None),
        "spot_uid": ("text", False, None), "area_uid": ("text", False, None), "source_group_uid": ("text", False, None),
        "inputs": ("json", False, None), "volume": ("num", False, None), "unit": ("text", False, None),
        "status": ("text", False, COMPOST_STATUS), "stock_uid": ("text", False, None), "notes": ("text", False, None)}},
    "compost_logs": {"label": "Compost work", "order": "day DESC, fid DESC", "fields": {
        "batch_uid": ("text", True, None), "day": ("day", True, None), "what": ("text", True, COMPOST_LOG),
        "qty": ("num", False, None), "unit": ("text", False, None), "temp_c": ("num", False, None),
        "area_uid": ("text", False, None), "notes": ("text", False, None)}},
    "water_links": {"label": "Where water goes", "order": "fid", "fields": {
        "from_uid": ("text", True, None), "to_uid": ("text", True, None), "carries": ("text", False, CARRIES),
        "how": ("text", False, None), "notes": ("text", False, None)}},
    # Soil tests: pH, EC, organic carbon, N, P, K in columns; calcium, magnesium, sulphur and the micronutrients
    # (ca, mg, s, zn, fe, cu, mn, b), lab, report_no, collected_on, npk_unit and the lab's ranges go to attrs.
    "soil_tests": {"label": "Soil tests", "order": "day DESC, fid DESC", "fields": {
        "day": ("day", True, None), "sample": ("text", False, None), "area_uid": ("text", False, None),
        "doc_uid": ("text", False, None), "ph": ("num", False, None), "ec": ("num", False, None),
        "oc_pct": ("num", False, None), "n": ("num", False, None), "p": ("num", False, None), "k": ("num", False, None)}},
    # Water tests: pH, EC (dS/m) and TDS (mg/L) in columns; hardness, nitrate, chloride, sodium, SAR, boron, iron,
    # bicarbonate, lab, report_no and notes go to attrs.
    "water_tests": {"label": "Water tests", "order": "day DESC, fid DESC", "fields": {
        "day": ("day", True, None), "source": ("text", False, WATER_SOURCES), "spot_uid": ("text", False, None),
        "area_uid": ("text", False, None), "doc_uid": ("text", False, None), "ph": ("num", False, None),
        "ec": ("num", False, None), "tds": ("num", False, None)}},
    "fertility_inputs": {"label": "Feeding the soil", "order": "day DESC, fid DESC", "fields": {
        "day": ("day", True, None), "what": ("text", True, FEEDS), "area_uid": ("text", False, None),
        "spot_uid": ("text", False, None), "qty": ("num", False, None), "unit": ("text", False, None),
        "notes": ("text", False, None)}},
    "budgets": {"label": "Budgets", "order": "first DESC", "fields": {
        "name": ("text", True, None), "first": ("day", True, None), "last": ("day", True, None),
        "spend": ("json", False, None), "earn": ("json", False, None), "notes": ("text", False, None)}},
}


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _table(kind: str) -> Dict[str, Any]:
    if kind not in KINDS:
        raise ValueError("no such record kind: %s" % kind)
    return KINDS[kind]


def _day(v: Any, name: str) -> Optional[str]:
    if v in (None, ""):
        return None
    s = str(v)[:10]
    try:
        dt.date.fromisoformat(s)
    except ValueError:
        raise ValueError("%s should be a date like 2026-12-09" % name.replace("_", " "))
    return s


SAY = {"group_uid": "which animals", "batch_uid": "which batch", "from_uid": "where it comes from", "to_uid": "where it goes",
       "item_uid": "which item in stock", "qty": "how much", "what": "what happened", "why": "what happened",
       "first": "the first day", "last": "the last day"}


def _say(k: str) -> str:
    """A field's name as a person would say it, for "... is needed"."""
    return SAY.get(k) or k.replace("_uid", "").replace("_", " ")


def clean(kind: str, body: Dict[str, Any], old: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The fields of `body` this kind keeps, checked and turned into their types. Unknown keys go to attrs."""
    fields = _table(kind)["fields"]
    out: Dict[str, Any] = {}
    for k, (typ, req, choices) in fields.items():
        if k not in body:
            if old is None and req:
                raise ValueError("%s is needed" % _say(k))
            continue
        v = body[k]
        if typ == "day":
            v = _day(v, k)
        elif typ in ("num", "int"):
            if v in (None, ""):
                v = None
            else:
                try:
                    v = _plain.number(v) if typ == "num" else int(round(_plain.number(v)))
                    if abs(v) > 1e15:
                        raise ValueError(k)
                except (TypeError, ValueError):
                    raise ValueError("%s should be a number" % k.replace("_", " "))
        elif typ == "bool":
            v = 1 if v in (True, 1, "1", "true", "yes") else 0
        elif typ == "json":
            if isinstance(v, str):
                try:
                    v = json.loads(v or "{}")
                except ValueError:
                    raise ValueError("%s is not readable" % k)
            v = json.dumps(v or {})
        else:
            v = None if v is None else str(v).strip() or None
        if req and v in (None, ""):
            raise ValueError("%s is needed" % _say(k))
        if choices and v not in (None, "") and v not in choices:
            raise ValueError("%s can be: %s" % (k.replace("_", " "), ", ".join(c for c in choices if c)))
        out[k] = v
    extra = body.get("attrs")
    if isinstance(extra, dict):
        a = dict((old or {}).get("attrs") or {})
        a.update(extra)
        if kind == "assets":
            _keep_rates(a)
        out["attrs"] = json.dumps(a)
    return out


def _keep_rates(a: Dict[str, Any]) -> None:
    """Land rates are a history: a rate typed for a day joins `rates` (replacing one of the same day), older ones are
    kept, and rate_sqft / rate_on always show the latest."""
    rates = [r for r in a.get("rates") or [] if isinstance(r, dict) and r.get("day") and r.get("rate") not in (None, "")]
    try:
        rate = float(a["rate_sqft"]) if a.get("rate_sqft") not in (None, "") else None
    except (TypeError, ValueError):
        raise ValueError("today's rate should be a number")
    if rate is not None:
        day = _day(a.get("rate_on") or dt.date.today().isoformat(), "rate_on")
        rates = [r for r in rates if r["day"] != day] + [{"day": day, "rate": rate}]
    rates.sort(key=lambda r: r["day"])
    if rates:
        a["rates"] = rates
        a["rate_sqft"], a["rate_on"] = rates[-1]["rate"], rates[-1]["day"]
    else:
        for k in ("rates", "rate_sqft", "rate_on"):
            a.pop(k, None)


def _row(kind: str, cur: sqlite3.Cursor, r: tuple) -> Dict[str, Any]:
    d = {c[0]: v for c, v in zip(cur.description, r)}
    for k in ("attrs", "spend", "earn"):
        if k in d:
            try:
                d[k] = json.loads(d[k] or "{}")
            except ValueError:
                d[k] = {}
    for k in ("fid", "created_at", "device_uid", "deleted_at"):
        d.pop(k, None)
    return d


def rows(con: sqlite3.Connection, kind: str, where: str = "", args: tuple = ()) -> List[Dict[str, Any]]:
    t = _table(kind)
    cur = con.execute("SELECT * FROM %s WHERE deleted_at IS NULL %s ORDER BY %s" % (kind, ("AND " + where) if where else "", t["order"]), args)
    return [_row(kind, cur, r) for r in cur.fetchall()]


def one(con: sqlite3.Connection, kind: str, uid: str) -> Optional[Dict[str, Any]]:
    xs = rows(con, kind, "uid=?", (uid,))
    return xs[0] if xs else None


# ------------------------------------------------------------------ hooks
ASSET_NOTE = "From the machines and buildings register."


def _expense(con: sqlite3.Connection, link: str, uid: str, line: Optional[Dict[str, Any]]) -> Optional[str]:
    """Keep the one bill that mirrors record `uid` (attrs[link] = uid) as `line`, or remove it when line is None."""
    from . import expenses as _ex
    # a repair hangs on a machine too, but is a bill of its own: never the one that says what the machine cost (found by
    # its category, or by its note where the farmer has put the purchase under another category)
    own = " AND (category IN ('Machinery and buildings', 'Land') OR notes='%s')" % ASSET_NOTE if link == "asset_uid" else ""
    r = con.execute("SELECT uid, amount FROM expenses WHERE deleted_at IS NULL AND instr(attrs, ?) > 0 "   # the text first: every bill is read
                    "AND json_extract(attrs, '$.%s')=?%s" % (link, own), (uid, uid)).fetchone()
    if line is None:
        if r:
            _ex.remove(con, r[0])
        return None
    line = dict(line, attrs=dict(line.get("attrs") or {}, **{link: uid}))
    if r:
        # the farm's currency was changed since: the same amount is still the currency it was paid in
        if r[1] is not None and abs(float(r[1]) - float(line["amount"])) < 0.005:
            line.pop("currency", None)
        _ex.update(con, r[0], line, fetch=lambda *a: None)
        return r[0]
    return _ex.add(con, line, fetch=lambda *a: None)["uid"]


def _base(con: sqlite3.Connection) -> str:
    from . import currency as _cur
    try:
        return _cur.settings(con)["base"]
    except Exception:
        return "INR"


def _area_name(con: sqlite3.Connection, uid: Optional[str]) -> Optional[str]:
    if not uid:
        return None
    r = con.execute("SELECT name FROM areas WHERE uid=?", (uid,)).fetchone()
    return r[0] if r else None


def _after_asset(con: sqlite3.Connection, a: Dict[str, Any]) -> None:
    if (a.get("attrs") or {}).get("no_books") or not a.get("cost") or not (a.get("bought_on") or a.get("installed_on")):
        _expense(con, "asset_uid", a["uid"], None)
        return
    _expense(con, "asset_uid", a["uid"], {
        "day": a.get("bought_on") or a.get("installed_on"), "kind": "expense", "amount": a["cost"], "currency": _base(con),
        "category": "Land" if a["kind"] == "land" else "Machinery and buildings",
        "supplier": a.get("supplier"), "invoice_no": a.get("invoice_no"),
        "what": " ".join(x for x in (a["name"], a.get("make") and "(%s %s)" % (a["make"], a.get("model") or "")) if x).strip(),
        "notes": ASSET_NOTE, "organic": ""})


def _after_work(con: sqlite3.Connection, w: Dict[str, Any]) -> None:
    if not w.get("wage"):
        _expense(con, "work_uid", w["uid"], None)
        return
    # by name, also when the worker's card has been taken away since: the bill must not lose who was paid
    card = con.execute("SELECT name FROM workers WHERE uid=?", (w["worker_uid"],)).fetchone() if w.get("worker_uid") else None
    who = w.get("person") or (card[0] if card else None)
    _expense(con, "work_uid", w["uid"], {
        "day": w["day"], "kind": "expense", "amount": w["wage"], "currency": _base(con), "category": "Labour",
        "supplier": who, "what": "%s: %s" % (who or "Work", w.get("task") or "farm work"),
        "quantity": w.get("days"), "unit": "days" if w.get("days") else None, "organic": "",
        "notes": "From the work register." + ("" if w.get("paid", 1) else " Not paid yet."),
        "task": {"spraying": "spray", "weeding": "weeding", "planting": "planting", "harvest": "harvest"}.get(w.get("task") or "", "other"),
        "attrs": {"area_uid": w.get("area_uid"), "areas": work_areas(w), "crop": w.get("crop"), "unpaid": not w.get("paid", 1)}})


def zone_flow_lph(con: sqlite3.Connection, zone_uid: Optional[str], line_uid: Optional[str]) -> Optional[float]:
    for t, u in (("areas", zone_uid), ("lines", line_uid)):
        if not u:
            continue
        r = con.execute("SELECT attrs FROM %s WHERE uid=?" % t, (u,)).fetchone()
        if r:
            a = json.loads(r[0] or "{}")
            for k, f in (("flow_lph", 1), ("flow_m3h", 1000), ("design_flow_m3h", 1000), ("flow_lpm", 60)):
                if a.get(k):
                    return float(a[k]) * f
    return None


def _before_run(con: sqlite3.Connection, d: Dict[str, Any], old: Optional[Dict[str, Any]]) -> None:
    m = {**(old or {}), **d}
    flow = m.get("flow_lph") or zone_flow_lph(con, m.get("zone_uid"), m.get("line_uid"))
    if not flow and m.get("pump_uid"):
        a = one(con, "assets", m["pump_uid"]) or {}
        lpm = (a.get("attrs") or {}).get("flow_lpm")
        flow = float(lpm) * 60 if lpm else None
    d["litres"] = round(flow * float(m["minutes"]) / 60.0) if flow and m.get("minutes") else None
    if not m.get("flow_lph") and flow:
        d.setdefault("attrs", json.dumps(dict((old or {}).get("attrs") or {}, flow_from="design")))


def lot_plants(lot: Dict[str, Any]) -> List[str]:
    """The plants a harvest lot came from: `attrs.plants` (one or several), or its single `planting_uid`."""
    a = lot.get("attrs") or {}
    if isinstance(a, str):
        a = json.loads(a or "{}") if a.startswith("{") else {}
    ps = [u for u in (a.get("plants") or []) if isinstance(u, str) and u]
    return ps or ([lot["planting_uid"]] if lot.get("planting_uid") else [])


def _before_lot(con: sqlite3.Connection, d: Dict[str, Any], old: Optional[Dict[str, Any]]) -> None:
    # the plants it came from: one is also its planting_uid; their place and kind fill in what wasn't said
    at = json.loads(d["attrs"]) if isinstance(d.get("attrs"), str) and d["attrs"].startswith("{") else {}
    if "plants" in at:
        ps = lot_plants({"attrs": at})
        # one that has since been taken off the farm still counts: the record must stay open to correction
        known = {r[0] for r in con.execute("SELECT uid FROM plantings WHERE uid IN (%s)" % ",".join("?" * len(ps)), ps)} if ps else set()
        if set(ps) - known:
            raise ValueError("a plant it came from isn't on the farm")
        d["planting_uid"] = ps[0] if len(ps) == 1 else None
        if ps:
            area, sp = con.execute("SELECT area_uid, species_uid FROM plantings WHERE uid=?", (ps[0],)).fetchone()
            if not d.get("area_uid") and not (old or {}).get("area_uid"):
                d["area_uid"] = area
            if not d.get("species_uid") and (not (old or {}).get("species_uid") or ps != lot_plants(old or {})):
                d["species_uid"] = sp
    # dried: never heavier than when it was picked, and dried on a day after it was picked (today if not said)
    fresh = d["weight_kg"] if "weight_kg" in d else (old or {}).get("weight_kg")
    dry = d["dry_kg"] if "dry_kg" in d else (old or {}).get("dry_kg")
    if dry is not None:
        if float(dry) <= 0:
            raise ValueError("the dry weight must be more than 0 kg")
        if fresh is not None and float(dry) > float(fresh):
            raise ValueError("the dry weight can't be more than the weight when it was picked")
        if not d.get("dried_on") and not (old or {}).get("dried_on"):
            from . import counts as _c
            d["dried_on"] = _c.today(con).isoformat()
    picked, dried = d.get("day") or (old or {}).get("day"), d.get("dried_on") or (old or {}).get("dried_on")
    if dry is not None and picked and dried and dried < picked:
        raise ValueError("it can't be dried before it was picked")
    if old is None and not d.get("code"):
        y = (d.get("day") or "")[:4]
        n = con.execute("SELECT count(*) FROM harvest_lots WHERE substr(day,1,4)=?", (y,)).fetchone()[0]
        d["code"] = "H%s-%03d" % (y, n + 1)


def _before_batch(con: sqlite3.Connection, d: Dict[str, Any], old: Optional[Dict[str, Any]]) -> None:
    if old is None:
        if not d.get("code"):
            y = (d.get("started_on") or _counts.today(con).isoformat())[:4]
            n = con.execute("SELECT count(*) FROM nursery_batches WHERE code LIKE ?", ("N%s-%%" % y,)).fetchone()[0]
            d["code"] = "N%s-%03d" % (y, n + 1)
        if d.get("alive_count") is None:
            d["alive_count"] = d.get("started_count")


def _before_worker(con: sqlite3.Connection, d: Dict[str, Any], old: Optional[Dict[str, Any]]) -> None:
    # a change of day wage is kept with the day it began (attrs.rates, "rate_from" typed with it, else today), so the
    # history of what was agreed survives. Days already worked keep what they paid: each work day holds its own pay.
    a = json.loads(d["attrs"]) if isinstance(d.get("attrs"), str) and d["attrs"].startswith("{") else dict((old or {}).get("attrs") or {})
    since = str(a.pop("rate_from", None) or "")[:10]
    if "attrs" in d:
        d["attrs"] = json.dumps(a)
    new, was = d.get("day_wage"), (old or {}).get("day_wage")
    if "day_wage" not in d or new is None:
        return
    if was is not None and float(was) == float(new):
        # the same wage with a day: the day it began is being put right
        rates = [dict(r) for r in (a.get("rates") or []) if isinstance(r, dict) and r.get("wage") is not None]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", since) and rates and since != (rates[-1].get("from") or ""):
            if float(rates[-1]["wage"]) == float(new):
                rates[-1]["from"] = since
                a["rates"] = sorted([r for r in rates[:-1] if (r.get("from") or "") < since], key=lambda r: r.get("from") or "") + [rates[-1]]
                d["attrs"] = json.dumps(a)
        return
    from . import counts as _c
    ok = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", since))
    rates = [r for r in (a.get("rates") or []) if isinstance(r, dict) and r.get("wage") is not None]
    if old is not None and was is not None and not rates:
        rates.append({"from": None, "wage": float(was)})          # what it was before changes were kept
    day = since if ok else (_c.today(con).isoformat() if old is not None else None)   # a new person: from the start
    rates = [r for r in rates if r.get("from") != day] + [{"from": day, "wage": float(new)}]
    a["rates"] = sorted(rates, key=lambda r: r.get("from") or "")
    d["attrs"] = json.dumps(a)


def wage_on(w: Dict[str, Any], day: Optional[str]) -> Optional[float]:
    """The day wage agreed for `day`: the latest kept rate that began on or before it, else the day wage. None once
    the day wage is taken away."""
    if w.get("day_wage") is None:
        return None
    rates = [r for r in ((w.get("attrs") or {}).get("rates") or []) if isinstance(r, dict) and r.get("wage") is not None]
    if day and rates:
        before = [r for r in rates if (r.get("from") or "") <= day]
        if before:
            return float(max(before, key=lambda r: r.get("from") or "")["wage"])
        return float(min(rates, key=lambda r: r.get("from") or "")["wage"])
    return float(w["day_wage"]) if w.get("day_wage") is not None else None


def work_areas(w: Dict[str, Any]) -> List[str]:
    """The blocks a work day was spent on: `attrs.areas` (one or several), or its single `area_uid`."""
    a = w.get("attrs") or {}
    if isinstance(a, str):
        a = json.loads(a or "{}") if a.startswith("{") else {}
    xs = [u for u in (a.get("areas") or []) if isinstance(u, str) and u]
    return list(dict.fromkeys(xs)) or ([w["area_uid"]] if w.get("area_uid") else [])


def _before_work(con: sqlite3.Connection, d: Dict[str, Any], old: Optional[Dict[str, Any]]) -> None:
    # the blocks it was spent on: the first is also its area_uid, so older readers still find one
    at = json.loads(d["attrs"]) if isinstance(d.get("attrs"), str) and d["attrs"].startswith("{") else {}
    if "areas" in at:
        xs = work_areas({"attrs": at})
        # a block joined to another or taken off the map since still counts, as for a harvest's plants
        known = {r[0] for r in con.execute("SELECT uid FROM areas WHERE uid IN (%s)" % ",".join("?" * len(xs)), xs)} if xs else set()
        if set(xs) - known:
            raise ValueError("a block it was spent on isn't on the farm map")
        at["areas"] = xs
        d["attrs"] = json.dumps(at)
        d["area_uid"] = xs[0] if xs else None
    m = {**(old or {}), **d}
    if not m.get("worker_uid") and not m.get("person"):
        raise ValueError("say who worked")
    # a pay that was worked out (day wage × days) follows a change of days, hours, person or day; a pay typed by hand
    # (anything else) stays as typed
    if old and m.get("worker_uid") and old.get("wage") is not None and m.get("wage") is not None \
            and float(m["wage"]) == float(old["wage"]) and any(k in d and d[k] != old.get(k) for k in ("days", "hours", "worker_uid", "day")):
        ow = one(con, "workers", old.get("worker_uid")) or {} if old.get("worker_uid") else {}
        orate = wage_on(ow, old.get("day")) if ow else None
        odays = float(old.get("days") or (float(old["hours"]) / 8 if old.get("hours") else 1))
        if orate is not None and abs(float(old["wage"]) - orate * odays) < 0.01:
            m["wage"] = d["wage"] = None
    # an empty Paid box (the desktop sends null, the phone leaves it out) means: their day wage × the days. A day saved
    # without pay stays so when something else about it changes, such as ticking Paid.
    moved = old is None or any(k in d and d[k] != old.get(k) for k in ("wage", "days", "hours", "worker_uid", "day"))
    if moved and m.get("worker_uid") and m.get("wage") in (None, ""):
        w = one(con, "workers", m["worker_uid"]) or {}
        rate = wage_on(w, m.get("day"))                 # the wage agreed on that day, not today's: a late entry pays right
        if rate is not None:
            d["wage"] = round(rate * float(m.get("days") or (float(m["hours"]) / 8 if m.get("hours") else 1)), 2)
    if old is None and m.get("days") is None and m.get("hours") is None:
        d["days"] = 1.0


def _stock_move(con: sqlite3.Connection, uid: str, move: Optional[Dict[str, Any]]) -> None:
    """Keep the one stock move that mirrors record `uid` (fish fed from a feed bag, compost made or applied)."""
    mid = "m-" + uid
    have = con.execute("SELECT 1 FROM stock_moves WHERE uid=?", (mid,)).fetchone()
    now = _now()
    if move is None:
        con.execute("UPDATE stock_moves SET deleted_at=?, updated_at=? WHERE uid=? AND deleted_at IS NULL", (now, now, mid))
    elif have:
        con.execute("UPDATE stock_moves SET item_uid=?, day=?, qty=?, why=?, area_uid=?, notes=?, deleted_at=NULL, updated_at=? "
                    "WHERE uid=?", (move["item_uid"], move["day"], move["qty"], move["why"], move.get("area_uid"),
                                    move.get("notes"), now, mid))
    else:
        con.execute("INSERT INTO stock_moves (uid, created_at, updated_at, item_uid, day, qty, why, area_uid, notes, attrs) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)", (mid, now, now, move["item_uid"], move["day"], move["qty"], move["why"],
                                                    move.get("area_uid"), move.get("notes"), json.dumps({"from": uid})))


def _before_animal(con: sqlite3.Connection, d: Dict[str, Any], old: Optional[Dict[str, Any]]) -> None:
    m = {**(old or {}), **d}
    if not one(con, "animal_groups", m["group_uid"]):
        raise ValueError("which animals? that group isn't on the farm")
    if m["what"] in ANIMAL_IN + ANIMAL_OUT + ("counted",) and m.get("count") is None:
        raise ValueError("say how many")


def _after_animal(con: sqlite3.Connection, e: Dict[str, Any]) -> None:
    g = one(con, "animal_groups", e["group_uid"]) or {}
    fed = e["what"] == "fed" and e.get("stock_uid") and e.get("qty")
    _stock_move(con, e["uid"], {"item_uid": e["stock_uid"], "day": e["day"], "qty": e["qty"], "why": "used",
                                "notes": "Fed to %s" % (g.get("name") or "the animals")} if fed else None)
    money = e.get("amount") if e["what"] in ("sold", "added") else None
    _expense(con, "animal_event_uid", e["uid"], None if not money else {
        "day": e["day"], "kind": "sale" if e["what"] == "sold" else "expense", "amount": money, "currency": _base(con),
        "category": "Other produce" if e["what"] == "sold" else "Other",
        "supplier": e.get("to_whom") if e["what"] == "sold" else e.get("cause"),
        "what": "%s %s: %s" % (e.get("count") or "", g.get("name") or "animals", e["what"]),
        "quantity": e.get("count"), "unit": "animals" if e.get("count") else None, "organic": "",
        "notes": "From the animals register.", "attrs": {"group_uid": e["group_uid"]}})


def _after_group(con: sqlite3.Connection, g: Dict[str, Any]) -> None:
    _expense(con, "group_uid_bought", g["uid"], None if not (g.get("cost") and g.get("started_on")) else {
        "day": g["started_on"], "kind": "expense", "amount": g["cost"], "currency": _base(con), "category": "Other",
        "supplier": g.get("source"), "what": "%s %s" % (g.get("started_count") or "", g["name"]),
        "quantity": g.get("started_count"), "unit": "animals" if g.get("started_count") else None, "organic": "",
        "notes": "From the animals register.", "attrs": {"group_uid": g["uid"]}})


def _before_compost(con: sqlite3.Connection, d: Dict[str, Any], old: Optional[Dict[str, Any]]) -> None:
    if old is None:
        if not d.get("code"):
            y = (d.get("started_on") or _counts.today(con).isoformat())[:4]
            n = con.execute("SELECT count(*) FROM compost_batches WHERE code LIKE ?", ("C%s-%%" % y,)).fetchone()[0]
            d["code"] = "C%s-%03d" % (y, n + 1)
        d.setdefault("status", "making")
        d.setdefault("unit", "L" if d.get("kind") == "liquid" else "kg")


def _after_compost(con: sqlite3.Connection, b: Dict[str, Any]) -> None:
    made = b.get("stock_uid") and b.get("volume") and b.get("status") in ("ready", "used")
    _stock_move(con, b["uid"], {"item_uid": b["stock_uid"], "day": b.get("ready_on") or b.get("started_on") or _counts.today(con).isoformat(),
                                "qty": b["volume"], "why": "made", "notes": "Batch %s" % b.get("code")} if made else None)


def _after_compost_log(con: sqlite3.Connection, l: Dict[str, Any]) -> None:
    b = one(con, "compost_batches", l["batch_uid"]) or {}
    used = l["what"] == "applied" and b.get("stock_uid") and l.get("qty")
    _stock_move(con, l["uid"], {"item_uid": b["stock_uid"], "day": l["day"], "qty": l["qty"], "why": "used",
                                "area_uid": l.get("area_uid"), "notes": "From batch %s" % b.get("code")} if used else None)


BEFORE: Dict[str, Callable[..., None]] = {"irrigation_runs": _before_run, "harvest_lots": _before_lot,
                                          "nursery_batches": _before_batch, "work_days": _before_work,
                                          "animal_events": _before_animal, "compost_batches": _before_compost,
                                          "workers": _before_worker}
AFTER: Dict[str, Callable[..., None]] = {"assets": _after_asset, "work_days": _after_work, "animal_events": _after_animal,
                                         "animal_groups": _after_group, "compost_batches": _after_compost,
                                         "compost_logs": _after_compost_log}
GONE: Dict[str, Tuple[str, str]] = {"assets": ("asset_uid", ""), "work_days": ("work_uid", ""),
                                    "animal_events": ("animal_event_uid", ""), "animal_groups": ("group_uid_bought", "")}
MIRRORED_MOVES = ("animal_events", "compost_batches", "compost_logs")


# ------------------------------------------------------------------ the four verbs
def listing(con: sqlite3.Connection, kind: str, first: str = "", last: str = "9999") -> Dict[str, Any]:
    t = _table(kind)
    dayf = next((k for k in ("day", "started_on", "first") if k in t["fields"]), None)
    xs = rows(con, kind, "COALESCE(%s,'') BETWEEN ? AND ?" % dayf, (first, last)) if dayf and (first or last != "9999") else rows(con, kind)
    return {"kind": kind, "label": t["label"], "rows": xs,
            "fields": {k: {"type": v[0], "required": v[1], "choices": list(v[2]) if v[2] else None} for k, v in t["fields"].items()}}


CLIENT_UID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def add(con: sqlite3.Connection, kind: str, body: Dict[str, Any], device: str = "") -> Dict[str, Any]:
    uid = body.get("uid") or _ids.uuid4().hex
    if not CLIENT_UID.match(str(uid)):
        raise ValueError("a record's id is letters, numbers, - and _")
    _table(kind)
    have = con.execute("SELECT 1 FROM %s WHERE uid=?" % kind, (uid,)).fetchone()
    if have:                      # a phone sending again what got through last time: it is already here
        return one(con, kind, uid)
    d = clean(kind, body)
    if kind in BEFORE:
        BEFORE[kind](con, d, None)
    now = _now()
    d.setdefault("attrs", "{}")
    cols = ["uid", "created_at", "updated_at", "device_uid"] + list(d)
    con.execute("INSERT INTO %s (%s) VALUES (%s)" % (kind, ",".join(cols), ",".join("?" * len(cols))),
                [uid, now, now, device or None] + list(d.values()))
    r = one(con, kind, uid)
    if kind in AFTER:
        AFTER[kind](con, r)
    con.commit()
    return one(con, kind, uid)


def update(con: sqlite3.Connection, kind: str, uid: str, body: Dict[str, Any]) -> Dict[str, Any]:
    old = one(con, kind, uid)
    if not old:
        raise KeyError(uid)
    d = clean(kind, body, old)
    if kind in BEFORE:
        BEFORE[kind](con, d, old)
    if d:
        con.execute("UPDATE %s SET %s, updated_at=? WHERE uid=?" % (kind, ",".join("%s=?" % k for k in d)), list(d.values()) + [_now(), uid])
    r = one(con, kind, uid)
    if kind in AFTER:
        AFTER[kind](con, r)
    con.commit()
    return one(con, kind, uid)


def remove(con: sqlite3.Connection, kind: str, uid: str) -> Dict[str, Any]:
    _table(kind)
    now = _now()
    con.execute("UPDATE %s SET deleted_at=?, updated_at=? WHERE uid=? AND deleted_at IS NULL" % kind, (now, now, uid))
    if kind in GONE:
        _expense(con, GONE[kind][0], uid, None)
    if kind in MIRRORED_MOVES:
        _stock_move(con, uid, None)
    if kind == "compost_batches":      # its work goes with it, and what that work took from the stock comes back
        for (log,) in con.execute("SELECT uid FROM compost_logs WHERE batch_uid=? AND deleted_at IS NULL", (uid,)).fetchall():
            con.execute("UPDATE compost_logs SET deleted_at=?, updated_at=? WHERE uid=?", (now, now, log))
            _stock_move(con, log, None)
    if kind == "stock_items":
        con.execute("UPDATE stock_moves SET deleted_at=?, updated_at=? WHERE item_uid=? AND deleted_at IS NULL", (now, now, uid))
    con.commit()
    return {"removed": uid}


# ------------------------------------------------------------------ photos and videos on a record
MEDIA_EXT = {"jpg": "photo", "jpeg": "photo", "png": "photo", "heic": "photo", "heif": "photo", "webp": "photo",
             "gif": "photo", "bmp": "photo", "tif": "photo", "tiff": "photo", "avif": "photo",
             "mp4": "video", "mov": "video", "m4v": "video", "webm": "video", "3gp": "video", "pdf": "document"}


def add_media(con: sqlite3.Connection, media_dir: str, kind: str, uid: str, name: str, data: bytes,
              caption: Optional[str] = None, taken_at: Optional[str] = None) -> Dict[str, Any]:
    """A photo or video of a record (a snake at the fish pond, a compost heap): a file in the farm's media folder and a
    row in `media` pointing at the record, the way bills keep their receipts."""
    import hashlib
    import os
    _table(kind)
    if not one(con, kind, uid):
        raise KeyError(uid)
    ext = (name.rsplit(".", 1)[-1] if "." in name else "").lower()
    if ext not in MEDIA_EXT:
        raise ValueError("a photo (jpg, png, heic, webp), a video (mp4, mov, webm) or a PDF")
    if not data:
        raise ValueError("the file is empty")
    sha = hashlib.sha256(data).hexdigest()
    again = con.execute("SELECT uid, path, kind, caption FROM media WHERE event_uid=? AND sha256=? AND deleted_at IS NULL",
                        (uid, sha)).fetchone()
    if again:   # the same file sent again (a phone that never heard the first answer): kept once
        return {"uid": again[0], "name": again[1], "kind": again[2], "caption": again[3]}
    muid = _ids.uuid4().hex
    fname = "%s.%s" % (muid, ext)
    os.makedirs(media_dir, exist_ok=True)
    dest = os.path.join(media_dir, fname)
    with open(dest + ".part", "wb") as f:
        f.write(data)
    os.replace(dest + ".part", dest)
    now = _now()
    cap = caption or re.sub(r"[^\w .,()-]", "", os.path.basename(name))[:160] or None
    con.execute("INSERT INTO media (uid, created_at, updated_at, event_uid, kind, path, sha256, caption, taken_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)", (muid, now, now, uid, MEDIA_EXT[ext], fname,
                                               sha, cap, taken_at or now))
    con.commit()
    return {"uid": muid, "name": fname, "kind": MEDIA_EXT[ext], "caption": cap}


def media_of(con: sqlite3.Connection, uids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for i in range(0, len(uids), 400):
        part = uids[i:i + 400]
        for eu, mu, path, k, cap, at in con.execute(
                "SELECT event_uid, uid, path, kind, caption, taken_at FROM media WHERE deleted_at IS NULL AND event_uid IN "
                "(%s) ORDER BY COALESCE(taken_at, created_at)" % ",".join("?" * len(part)), part):
            out.setdefault(eu, []).append({"uid": mu, "name": path, "kind": k, "caption": cap, "taken_at": at})
    return out


def remove_media(con: sqlite3.Connection, muid: str) -> Dict[str, Any]:
    now = _now()
    if not con.execute("UPDATE media SET deleted_at=?, updated_at=? WHERE uid=? AND deleted_at IS NULL", (now, now, muid)).rowcount:
        raise KeyError(muid)
    con.commit()
    return {"removed": muid}
