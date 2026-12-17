"""What the working records add up to: yield per area, the running stock, nursery plants going out to the field,
labour, water given, the season's budget against what was spent, cost and profit per block and crop, the machines'
warranties and worth, and the farm's sustainability numbers (water, energy, carbon).

Every number says where it came from. Money is in the farm's base currency (the books' amount_base)."""
from __future__ import annotations

import datetime as dt
import json
import math
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from . import book as _book
from . import ids as _ids
from . import plainjson as _plain

# kW of a pump by its horsepower, and the pump power a run used when no figure is kept.
HP_KW = 0.746
# kg CO2 a litre: diesel 2.68, petrol 2.31 (IPCC 2006 defaults). Indian grid: 0.71 kg CO2 a kWh (CEA, 2023).
FUEL_CO2 = {"diesel": 2.68, "petrol": 2.31}
GRID_CO2_KWH = 0.71


def _today(today: Optional[dt.date], con: Optional[sqlite3.Connection] = None) -> dt.date:
    from .counts import today as _farm_today
    return today or _farm_today(con)


def _areas(con: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    from .gpkg import blob_to_geojson
    from .water import area_m2
    out = {}
    for uid, name, layer, g in con.execute("SELECT uid, name, layer, geom FROM areas WHERE deleted_at IS NULL"):
        try:
            m2 = area_m2(blob_to_geojson(g)) if g else 0.0
        except Exception:
            m2 = 0.0
        out[uid] = {"uid": uid, "name": name or layer, "layer": layer, "ha": round(m2 / 10000, 4)}
    return out


class Blocks:
    """Where a past record's blocks are now. One joined to another counts as the joined block; one taken off the map
    keeps its name, marked as removed. Worked out when reading, so undoing the join or the removal puts all back."""

    def __init__(self, con: sqlite3.Connection, live: Dict[str, Dict[str, Any]]):
        self.live = live
        self.gone = {u: (name or layer, into) for u, name, layer, into in con.execute(
            "SELECT uid, name, layer, json_extract(attrs, '$.merged_into') FROM areas WHERE deleted_at IS NOT NULL")}

    def now(self, uids: List[str]) -> List[str]:
        """Each block once, in order: a day on two blocks that are one by now is a day on one block."""
        out = []
        for u in uids:
            seen = {u}
            while u not in self.live and u in self.gone and self.gone[u][1] and self.gone[u][1] not in seen:
                u = self.gone[u][1]
                seen.add(u)
            out.append(u)
        return list(dict.fromkeys(out))

    def name(self, uid: str) -> str:
        if uid in self.live:
            return self.live[uid]["name"]
        return "%s (removed)" % self.gone[uid][0] if uid in self.gone else "A block no longer on the map"


def _lines(con: sqlite3.Connection, first: str, last: str, where: str = "1", args: Tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
    from . import expenses as _ex
    return _ex.bills(con, first, last, where, args)


# ------------------------------------------------------------------ machines and buildings
SQFT_PER_ACRE = 43560
TAX_KINDS = {"house": "House tax (panchayat property tax)", "land": "Land tax (land revenue, kist)"}


def tax_year(kind: str, day: dt.date) -> str:
    """The tax year a day falls in: house tax by the April-March year ("2026-27"); land revenue by the fasli year
    (July-June, "1436"), which is how village receipts are written."""
    if kind == "land":
        return str((day.year if day.month >= 7 else day.year - 1) - 590)
    y = day.year if day.month >= 4 else day.year - 1
    return "%d-%02d" % (y, (y + 1) % 100)


def _rate_history(a: Dict[str, Any], acres: Optional[float]) -> Dict[str, Any]:
    """The land's rate per sq ft over time: what it was bought at (all that was paid for it, over its area) and every rate
    typed since, each with the change since the one before and that change as a yearly rate (compound)."""
    pts = []
    paid = a.get("total_cost") or a.get("cost")       # everything paid to get it: price, duty, fees, development charges
    if acres and paid and a.get("bought_on"):
        pts.append({"day": a["bought_on"], "rate": round(paid / (acres * SQFT_PER_ACRE), 2), "bought": True})
    at = a.get("attrs") or {}
    typed = at.get("rates") or ([{"day": at["rate_on"], "rate": at["rate_sqft"]}] if at.get("rate_sqft") and at.get("rate_on") else [])
    for r in typed:
        try:
            pts.append({"day": r["day"], "rate": float(r["rate"]), "bought": False})
        except (KeyError, TypeError, ValueError):
            continue
    pts.sort(key=lambda p: (p["day"], not p["bought"]))

    def yearly(r0: float, r1: float, d0: str, d1: str) -> Optional[float]:
        days = (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days
        if r0 <= 0 or days < 365:          # under a year apart, a yearly figure would mislead: the change is shown
            return None
        return round(100 * ((r1 / r0) ** (365.25 / days) - 1), 1)

    for i, p in enumerate(pts):
        if i:
            q = pts[i - 1]
            p["change_pct"] = round(100 * (p["rate"] / q["rate"] - 1), 1) if q["rate"] else None
            p["yearly_pct"] = yearly(q["rate"], p["rate"], q["day"], p["day"])
    first, last = (pts[0], pts[-1]) if len(pts) > 1 else (None, None)
    return {"points": pts,
            "overall_yearly_pct": yearly(first["rate"], last["rate"], first["day"], last["day"]) if first else None,
            "how": "Yearly growth is compound: the steady growth a year that turns one rate into the next. It is shown only "
                   "for rates at least a year apart; closer ones show the change alone."}


def _tax_years_between(kind: str, first: str, last: str) -> List[str]:
    if kind == "land":
        return [str(y) for y in range(int(first), int(last) + 1)]
    a, b = int(first[:4]), int(last[:4])
    return ["%d-%02d" % (y, (y + 1) % 100) for y in range(a, b + 1)]


def _taxes(con: sqlite3.Connection, uid: str, every: List[Dict[str, Any]], t: dt.date,
           vault_dir: Optional[str]) -> Dict[str, Any]:
    """Tax paid on a house or a plot, year by year, with the receipts, and the years with no payment recorded."""
    lines = sorted((r for r in every if r.get("tax_of") == uid), key=lambda r: (str(r.get("tax_year") or ""), r["day"]))
    paid: List[Dict[str, Any]] = []
    for r in lines:
        ids = [u for u in (r.get("receipt_docs") or []) if isinstance(u, str)]
        paid.append({"uid": r["uid"], "day": r["day"], "year": str(r.get("tax_year") or ""), "kind": r.get("tax_kind") or "land",
                     "amount": r["amount_base"], "what": r["what"], "date_unsure": bool(r.get("date_unsure")),
                     "receipts": _papers(con, "uid IN (%s)" % ",".join("?" * len(ids)), tuple(ids), vault_dir) if ids else []})
    kinds = []
    for k in TAX_KINDS:
        mine = [p for p in paid if p["kind"] == k and p["year"]]
        if not mine:
            continue
        now = tax_year(k, t)
        have = {p["year"] for p in mine}
        every_year = _tax_years_between(k, min(have), now)
        kinds.append({"kind": k, "label": TAX_KINDS[k], "this_year": now, "paid_this_year": now in have,
                      "missing": [y for y in every_year if y not in have and y != now],
                      "total": round(sum(p["amount"] or 0 for p in mine), 2)})
    return {"paid": paid, "kinds": kinds}


def _papers(con: sqlite3.Connection, where: str, args: tuple, vault_dir: Optional[str]) -> List[Dict[str, Any]]:
    """Papers for a page: a vault paper shows its real title only while the vault is open here."""
    from . import docs as _docs
    rows = con.execute("SELECT %s FROM docs WHERE deleted_at IS NULL AND %s ORDER BY day, title"
                       % (", ".join(_docs.COLS), where), args).fetchall()
    out = []
    for r in rows:
        d = _docs._shown(_docs._row(r), vault_dir)
        out.append({"uid": d["uid"], "title": d["title"], "kind": d["kind"], "locked": bool(d.get("locked"))})
    return out


def assets(con: sqlite3.Connection, today: Optional[dt.date] = None, vault_dir: Optional[str] = None) -> Dict[str, Any]:
    from . import expenses as _ex
    t = _today(today, con)
    xs = _book.rows(con, "assets")
    soon = (t + dt.timedelta(days=90)).isoformat()
    every = _lines(con, "", "9999", _ex.linked("asset_uid", "cost_of", "tax_of"))
    for a in xs:
        w = a.get("warranty_until")
        a["warranty"] = None if not w else ("ended" if w < t.isoformat() else "ending" if w <= soon else "ok")
        start = a.get("installed_on") or a.get("bought_on")
        life = a.get("life_years")
        if a.get("cost") and life and start and a["kind"] != "land":
            yrs = max(0.0, (t - dt.date.fromisoformat(start)).days / 365.25)
            a["per_year"] = round(a["cost"] / life, 2)
            a["worth_now"] = round(max(0.0, a["cost"] * (1 - yrs / life)), 2) if a["status"] == "active" else 0.0
            a["age_years"] = round(yrs, 1)
        a["costs_since"] = round(sum(r["amount_base"] or 0 for r in every
                                     if r.get("asset_uid") == a["uid"] and r["category"] != "Machinery and buildings"
                                     and r["category"] != "Land"), 2)
        # What it cost to get, on top of the price: stamp duty and registration for land, delivery, installation.
        a["costs_to_buy"] = [{"day": r["day"], "what": r["what"], "amount": r["amount_base"], "supplier": r["supplier"]}
                             for r in sorted(every, key=lambda r: r["day"]) if r.get("cost_of") == a["uid"]]
        a["total_cost"] = round((a.get("cost") or 0) + sum(x["amount"] or 0 for x in a["costs_to_buy"]), 2)
        # When it was bought, registered, its patta done...: each step may carry the papers for it (doc uids).
        tl = []
        for x in sorted((a.get("attrs") or {}).get("timeline") or [], key=lambda x: x.get("day") or "9999"):  # undated last
            x = dict(x)
            ids = [u for u in (x.get("docs") or []) if isinstance(u, str)]
            x["docs"] = _papers(con, "uid IN (%s)" % ",".join("?" * len(ids)), tuple(ids), vault_dir) if ids else []
            tl.append(x)
        a["timeline"] = tl
        a["taxes"] = _taxes(con, a["uid"], every, t, vault_dir)
        if a["kind"] == "land":
            # Today's value: the going rate per square foot (typed by the owner, with the day it was heard) × the area.
            at = a.get("attrs") or {}
            acres, rate = at.get("acres"), at.get("rate_sqft")
            try:
                acres, rate = _plain.number(acres) if acres not in (None, "") else None, _plain.number(rate) if rate not in (None, "") else None
            except (TypeError, ValueError):
                acres = rate = None
            a["sqft"] = round(acres * SQFT_PER_ACRE) if acres else None
            if acres and rate:
                a["worth_now"] = round(acres * SQFT_PER_ACRE * rate, 2)
                cur = _book._base(con)
                a["worth_how"] = "%s sq ft × %s%s a sq ft%s" % ("{:,}".format(a["sqft"]), "₹" if cur == "INR" else cur + " ", ("%g" % rate),
                                                              " (rate of %s)" % at["rate_on"] if at.get("rate_on") else "")
                a["gain"] = round(a["worth_now"] - a["total_cost"], 2)
            a["rates"] = _rate_history(a, acres)
        in_steps = {d["uid"] for x in tl for d in x["docs"]} | {d["uid"] for p in a["taxes"]["paid"] for d in p["receipts"]}
        a["docs"] = [d for d in _papers(con, "tags LIKE ?", ('%%"asset:%s"%%' % a["uid"],), vault_dir) if d["uid"] not in in_steps]
    active = [a for a in xs if a["status"] == "active"]
    return {"assets": xs, "kinds": list(_book.ASSET_KINDS),
            "totals": {"count": len(active), "retired": len(xs) - len(active),
                       "paid": round(sum(a["total_cost"] for a in xs), 2),
                       "taxes": round(sum(k["total"] for a in xs for k in a["taxes"]["kinds"]), 2),
                       "taxes_due": [{"asset": a["name"], "label": k["label"], "year": k["this_year"]} for a in xs
                                     for k in a["taxes"]["kinds"] if not k["paid_this_year"] and a["status"] == "active"],
                       "costs_to_buy": round(sum(a["total_cost"] - (a.get("cost") or 0) for a in xs), 2),
                       "paid_active": round(sum(a["total_cost"] for a in active), 2),
                       "worth_now": round(sum(a.get("worth_now", a["total_cost"] if a["kind"] == "land" else 0) or 0 for a in active), 2),
                       "per_year": round(sum(a.get("per_year") or 0 for a in active), 2),
                       "warranty_ending": [a["name"] for a in active if a["warranty"] == "ending"]},
            "how": "Worth now: what was paid, less an equal share for each year of its working life (straight-line). "
                   "Land: its area × today's rate per sq ft when one is typed in, else what was paid for it with stamp duty "
                   "and registration. Per year: what it costs the farm each year of that life."}


# ------------------------------------------------------------------ harvest and yield
def plant_names(con: sqlite3.Connection) -> Dict[str, str]:
    """Every plant's name as the farm says it: its nickname, else its kind and number ("Pepper #12")."""
    return {u: n for u, n in con.execute(
        "SELECT uid, COALESCE(nickname, COALESCE(label, 'A plant') || COALESCE(' #' || number, '')) FROM plantings "
        "WHERE deleted_at IS NULL")}


# Crops usually dried before they are sold or kept: a lot of these without its dry weight yet is "drying".
DRIED = ("pepper", "coffee", "cardamom", "cocoa", "cacao", "turmeric", "ginger", "clove", "nutmeg", "mace", "cinnamon",
         "vanilla", "areca", "supari", "copra", "chilli", "chili", "cashew", "allspice", "kokum", "tamarind")


def dries(crop: str) -> bool:
    c = (crop or "").lower()
    return any(w in c for w in DRIED)


def drying(lots: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Wet and dry: what is still drying, and how much each crop kept of its weight when dried, from this farm's own
    lots that have both weights (never a figure from a book)."""
    still = [l for l in lots if l.get("dry_kg") is None and l.get("weight_kg") and (l.get("dries") or dries(l.get("crop", "")))]
    ratio: Dict[str, Dict[str, Any]] = {}
    for l in lots:
        if l.get("dry_kg") is not None and l.get("weight_kg"):
            r = ratio.setdefault(l["crop"], {"crop": l["crop"], "lots": 0, "fresh_kg": 0.0, "dry_kg": 0.0})
            r["lots"] += 1
            r["fresh_kg"] += l["weight_kg"]
            r["dry_kg"] += l["dry_kg"]
    for r in ratio.values():
        r["kept_pct"] = round(100 * r["dry_kg"] / r["fresh_kg"]) if r["fresh_kg"] else None
        r["fresh_kg"], r["dry_kg"] = round(r["fresh_kg"], 2), round(r["dry_kg"], 2)
    return {"lots": [{"uid": l["uid"], "code": l.get("code"), "day": l["day"], "crop": l["crop"], "kg": l["weight_kg"]} for l in still],
            "kg": round(sum(l["weight_kg"] for l in still), 2), "kept": sorted(ratio.values(), key=lambda r: -r["fresh_kg"])}


def harvests(con: sqlite3.Connection, first: str = "", last: str = "9999") -> Dict[str, Any]:
    lots = _book.rows(con, "harvest_lots", "day BETWEEN ? AND ?", (first or "", last))
    for l in lots:
        l["dries"] = l.get("dry_kg") is not None or dries(l.get("crop", ""))
    ar = _areas(con)
    then = Blocks(con, ar)
    place = {u: then.now([u])[0] for u in {l.get("area_uid") for l in lots} if u}
    plants: Dict[Tuple[str, str], int] = {}
    for area, crop, n in con.execute(
            "SELECT p.area_uid, lower(COALESCE(s.common_name, p.label, '')), sum(p.count) FROM plantings p "
            "LEFT JOIN species s ON s.uid=p.species_uid WHERE p.deleted_at IS NULL AND p.status='alive' GROUP BY 1, 2"):
        plants[(area or "", crop)] = n
    groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for l in lots:
        k = (l["crop"], place.get(l.get("area_uid") or "", ""))
        l["area"], l["block_uid"] = then.name(k[1]) if k[1] else None, k[1] or None       # the block as it is today
        g = groups.setdefault(k, {"crop": l["crop"], "area_uid": k[1] or None, "area": l["area"],
                                  "ha": (ar.get(k[1]) or {}).get("ha"), "lots": 0, "kg": 0.0, "count": 0, "dry_kg": None,
                                  "_years": set()})
        g["lots"] += 1
        g["_years"].add(l["day"][:4])
        g["kg"] += l.get("weight_kg") or 0
        if l.get("dry_kg") is not None:
            g["dry_kg"] = round((g["dry_kg"] or 0) + l["dry_kg"], 2)
        g["count"] += l.get("count") or 0
    for (crop, area), g in groups.items():
        g["years"] = len(g.pop("_years"))     # the years it was picked in: over several, the rates are shared out a year
        g["kg"] = round(g["kg"], 2)
        g["kg_per_ha"] = round(g["kg"] / g["ha"], 1) if g.get("ha") else None
        n = plants.get((area, crop.lower()))
        g["plants"] = n
        g["kg_per_plant"] = round(g["kg"] / n, 2) if n else None
    by_crop: Dict[str, float] = {}
    dry_by_crop: Dict[str, float] = {}
    for l in lots:
        by_crop[l["crop"]] = by_crop.get(l["crop"], 0) + (l.get("weight_kg") or 0)
        if l.get("dry_kg") is not None:
            dry_by_crop[l["crop"]] = dry_by_crop.get(l["crop"], 0) + l["dry_kg"]
    # each lot's photos and the plants it came from; a lot from several plants is shared equally between them
    media = _book.media_of(con, [l["uid"] for l in lots])
    names = plant_names(con)
    by_plant: Dict[str, Dict[str, Any]] = {}
    for l in lots:
        l["media"] = media.get(l["uid"], [])
        ps = _book.lot_plants(l)
        l["plants"] = [{"uid": u, "name": names.get(u, "a plant no longer on the farm")} for u in ps]
        for u in ps:
            g = by_plant.setdefault(u, {"uid": u, "name": names.get(u, "a plant no longer on the farm"), "crop": l["crop"],
                                        "lots": 0, "kg": 0.0, "count": 0, "last": ""})
            g["lots"] += 1
            g["kg"] += (l.get("weight_kg") or 0) / len(ps)
            g["count"] += round((l.get("count") or 0) / len(ps))
            g["last"] = max(g["last"], l["day"])
    for g in by_plant.values():
        g["kg"] = round(g["kg"], 2)
    return {"lots": lots, "by_area": sorted(groups.values(), key=lambda g: -g["kg"]),
            "by_plant": sorted(by_plant.values(), key=lambda g: (-g["kg"], -g["count"], g["name"])),
            "by_crop": [{"crop": k, "kg": round(v, 2), "dry_kg": round(dry_by_crop[k], 2) if k in dry_by_crop else None}
                        for k, v in sorted(by_crop.items(), key=lambda kv: -kv[1])],
            "total_kg": round(sum(l.get("weight_kg") or 0 for l in lots), 2),
            "total_dry_kg": round(sum(l["dry_kg"] for l in lots if l.get("dry_kg") is not None), 2),
            "drying": drying(lots), "fates": list(_book.FATES[:-1]),
            "how": "Weights are as picked (fresh); a dried crop also shows its dry weight once it is added. Yield per hectare: "
                   "the lots' weight over the block's area on the farm map. Per plant: over the living plants of that crop "
                   "in the block."}


# ------------------------------------------------------------------ stock
def stock(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    items = _book.rows(con, "stock_items")
    moves = _book.rows(con, "stock_moves")
    from . import expenses as _ex
    # only the bills that name an item or hang on one: the books also hold a line for every day of work
    bought_what = "kind='expense' AND quantity IS NOT NULL"
    called = [i["name"].lower() for i in items if i["name"]]
    named = [w for (w,) in con.execute("SELECT DISTINCT what FROM expenses WHERE deleted_at IS NULL AND what IS NOT NULL AND "
                                       + bought_what) if any(n in w.lower() for n in called)]
    bills = [r for r in _lines(con, "", "9999", "%s AND (%s OR what IN (SELECT value FROM json_each(?)))"
                               % (bought_what, _ex.linked("stock_uid")), (json.dumps(named),)) if r.get("quantity")]
    written = dict(con.execute("SELECT uid, created_at FROM stock_moves WHERE why='counted' UNION ALL SELECT uid, created_at "
                               "FROM expenses WHERE day IN (SELECT day FROM stock_moves WHERE why='counted')"))
    out = []
    for it in items:
        name = it["name"].lower()
        bought = [b for b in bills if b.get("stock_uid") == it["uid"] or
                  (not b.get("stock_uid") and name and name in (b.get("what") or "").lower()
                   and (not it.get("unit") or not b.get("unit") or b["unit"].lower().rstrip("s") == it["unit"].lower().rstrip("s")))]
        mv = [m for m in moves if m["item_uid"] == it["uid"]]
        counted = max((m for m in mv if m["why"] == "counted"), key=lambda m: m["day"], default=None)
        since = counted["day"] if counted else ""
        # What was written down after the count, on later days and on the day of the count itself.
        at = written.get(counted["uid"], "") if counted else ""
        later = {m["uid"] for m in mv[:mv.index(counted)]} if counted else set()      # rows come newest first
        after = lambda m: not counted or m["day"] > since or (m["day"] == since and m["uid"] in later)  # noqa: E731
        q_in = sum(b["quantity"] for b in bought if not counted or b["day"] > since
                   or (b["day"] == since and written.get(b["uid"], "") > at))
        made = sum(m["qty"] for m in mv if m["why"] in ("made", "bought") and after(m))
        used = sum(abs(m["qty"]) for m in mv if m["why"] in ("used", "lost") and after(m))
        have = (counted["qty"] if counted else 0) + q_in + made - used
        spent = sum(b["amount_base"] or 0 for b in bought)
        qb = sum(b["quantity"] for b in bought)
        out.append({**it, "have": round(have, 2), "bought": round(sum(b["quantity"] for b in bought), 2), "made": round(sum(m["qty"] for m in mv if m["why"] == "made"), 2),
                    "used": round(sum(abs(m["qty"]) for m in mv if m["why"] in ("used", "lost")), 2),
                    "counted_on": since or None, "unit_cost": round(spent / qb, 2) if qb else None,
                    "low": it.get("reorder_at") is not None and have <= it["reorder_at"],
                    "bills": len(bought), "moves": sorted(mv, key=lambda m: m["day"], reverse=True)[:20]})
    return {"items": out, "low": [i["name"] for i in out if i["low"]],
            "how": "In stock: the last count (if any), plus what the bills bought since (lines whose 'what' names the item, "
                   "in the same unit), plus what was made on the farm, less what was used."}


# ------------------------------------------------------------------ nursery
def nursery(con: sqlite3.Connection) -> Dict[str, Any]:
    xs = _book.rows(con, "nursery_batches")
    for b in xs:
        b["left"] = max(0, (b.get("alive_count") or 0) - (b.get("planted_count") or 0))
        b["survival_pct"] = round(100 * (b.get("alive_count") or 0) / b["started_count"]) if b.get("started_count") else None
        b["plantings"] = [{"uid": u, "count": c, "planted_on": d, "area": a} for u, c, d, a in con.execute(
            "SELECT p.uid, p.count, p.planted_on, ar.name FROM plantings p LEFT JOIN areas ar ON ar.uid=p.area_uid "
            "WHERE p.deleted_at IS NULL AND json_extract(p.attrs,'$.nursery_uid')=?", (b["uid"],))]
    growing = [b for b in xs if b["status"] in ("growing", "ready")]
    return {"batches": xs, "methods": list(_book.METHODS), "statuses": list(_book.NURSERY_STATUS),
            "totals": {"batches": len(growing), "plants": sum(b["left"] for b in growing),
                       "ready": sum(b["left"] for b in xs if b["status"] == "ready"),
                       "planted_out": sum(b.get("planted_count") or 0 for b in xs)}}


def plant_out(con: sqlite3.Connection, uid: str, body: Dict[str, Any], device: str = "") -> Dict[str, Any]:
    """Move `count` plants of a batch to the field: one planting row in the block (or at a spot)."""
    b = _book.one(con, "nursery_batches", uid)
    if not b:
        raise KeyError(uid)
    left = max(0, (b.get("alive_count") or 0) - (b.get("planted_count") or 0))
    try:
        n = int(body.get("count") or 0)
    except (TypeError, ValueError):
        raise ValueError("how many plants went out?")
    if n <= 0 or n > left:
        raise ValueError("between 1 and %d plants are left in this batch" % left)
    day = _book._day(body.get("day") or _today(None, con).isoformat(), "day")
    if not body.get("area_uid") and not body.get("spot_uid"):
        raise ValueError("say which block or spot they went to")
    now = _book._now()
    puid = _ids.uuid4().hex
    con.execute("INSERT INTO plantings (uid, created_at, updated_at, device_uid, spot_uid, area_uid, species_uid, label, variety, "
                "source, count, planted_on, status, mother_uid, notes, attrs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'alive',?,?,?)",
                (puid, now, now, device or None, body.get("spot_uid"), body.get("area_uid"), b.get("species_uid"), b["crop"],
                 b.get("variety"), "Own nursery, batch %s (%s)" % (b.get("code") or "", b.get("method") or "raised"), n, day,
                 b.get("mother_uid"), body.get("notes"), json.dumps({"nursery_uid": uid})))
    planted = (b.get("planted_count") or 0) + n
    status = "planted" if planted >= (b.get("alive_count") or 0) else b["status"]
    con.execute("UPDATE nursery_batches SET planted_count=?, status=?, updated_at=? WHERE uid=?", (planted, status, now, uid))
    con.commit()
    return {"planting_uid": puid, "batch": _book.one(con, "nursery_batches", uid)}


# ------------------------------------------------------------------ labour
GENDERS = {"woman": "Women", "man": "Men", "other": "Other"}


def labour(con: sqlite3.Connection, first: str = "", last: str = "9999") -> Dict[str, Any]:
    days = _book.rows(con, "work_days", "day BETWEEN ? AND ?", (first or "", last))
    people = {w["uid"]: w for w in _book.rows(con, "workers")}
    names = dict(con.execute("SELECT uid, name FROM workers").fetchall())     # also of one taken away since: they did the work
    then = Blocks(con, _areas(con))
    from . import expenses as _ex
    other_bills = [r for r in _ex.bills(con, first, last, "kind='expense' AND category='Labour' "
                                        "AND COALESCE(json_extract(attrs, '$.work_uid'), '') = ''", sums=False)]

    def tally(key) -> List[Dict[str, Any]]:
        # a key may give several names (a day on several blocks): the day and its pay are shared equally between them
        t: Dict[str, Dict[str, float]] = {}
        for d in days:
            ks = key(d)
            ks = [k for k in ks if k] if isinstance(ks, list) else [ks]
            ks = ks or ["Not said"]
            for k in ks:
                k = k or "Not said"
                x = t.setdefault(k, {"days": 0.0, "cost": 0.0, "unpaid": 0.0})
                x["days"] += (d.get("days") or ((d.get("hours") or 0) / 8)) / len(ks)
                x["cost"] += (d.get("wage") or 0) / len(ks)
                if not d.get("paid", 1):
                    x["unpaid"] += (d.get("wage") or 0) / len(ks)
        return [{"name": k, **{kk: round(vv, 2) for kk, vv in v.items()}} for k, v in sorted(t.items(), key=lambda kv: -kv[1]["cost"])]

    who = lambda d: names.get(d.get("worker_uid") or "") or d.get("person")  # noqa: E731
    gender = lambda d: GENDERS.get(((people.get(d.get("worker_uid") or "") or {}).get("attrs") or {}).get("gender") or "")  # noqa: E731
    media = _book.media_of(con, [d["uid"] for d in days])
    for d in days:
        d["who"] = who(d)
        d["media"] = media.get(d["uid"], [])
        d["areas"] = [then.name(u) for u in then.now(_book.work_areas(d))]
        d["area"] = ", ".join(d["areas"]) or None
    # which bar of "Where the labour went" each day is in, named as the bars are: a click on a bar shows its days
    for d in days:
        g = {"by_person": who(d), "by_task": d.get("task"), "by_area": d["areas"], "by_crop": d.get("crop"),
             "by_gender": gender(d), "by_month": d["day"][:7]}
        d["in"] = {k: ([x for x in v if x] or ["Not said"]) if isinstance(v, list) else [v or "Not said"] for k, v in g.items()}
    total = sum(d.get("wage") or 0 for d in days)
    other = sum(r["amount_base"] or 0 for r in other_bills)
    # each person's year: days, pay, last day and their usual work; and their face, the newest photo of them
    faces = _book.media_of(con, list(people))
    for w in people.values():
        w["gender"] = ((w.get("attrs") or {}).get("gender")) or None
        w["photo"] = face(faces.get(w["uid"], []))
        mine = [d for d in days if d.get("worker_uid") == w["uid"]]
        tasks: Dict[str, int] = {}
        for d in mine:
            if d.get("task"):
                tasks[d["task"]] = tasks.get(d["task"], 0) + 1
        w["year"] = {"days": round(sum(d.get("days") or ((d.get("hours") or 0) / 8) for d in mine), 2),
                     "paid": round(sum(d.get("wage") or 0 for d in mine), 2), "last_day": max((d["day"] for d in mine), default=None),
                     "photos": sum(len(d["media"]) for d in mine), "task": max(tasks, key=lambda k: tasks[k]) if tasks else None}
    # a day's pay by gender, for fair pay: pay ÷ days, over the days with both
    pay: Dict[str, List[float]] = {}
    for d in days:
        g, n = gender(d), d.get("days") or ((d.get("hours") or 0) / 8)
        if g and d.get("wage") and n:
            x = pay.setdefault(g, [0.0, 0.0])
            x[0] += d["wage"]
            x[1] += n
    day_pay = {g: round(v[0] / v[1]) for g, v in pay.items() if v[1]}
    return {"days": days, "workers": list(people.values()), "tasks": list(_book.WORK_TASKS),
            "by_person": tally(who), "by_task": tally(lambda d: d.get("task")),
            "by_area": tally(lambda d: d["areas"]), "by_crop": tally(lambda d: d.get("crop")),
            "by_month": tally(lambda d: d["day"][:7]), "by_gender": tally(gender), "day_pay": day_pay,
            "totals": {"days": round(sum(d.get("days") or ((d.get("hours") or 0) / 8) for d in days), 2), "register": round(total, 2),
                       "other_bills": round(other, 2), "all": round(total + other, 2),
                       "unpaid": round(sum(d.get("wage") or 0 for d in days if not d.get("paid", 1)), 2),
                       "people": len({who(d) for d in days})},
            "other_bills": other_bills,
            "how": "Labour from the work register, plus Labour bills typed straight into Money and bills. Each work day "
                   "with a wage is also a line in the books, so it is counted once."}


def face(media: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """A person's photo to know them by: the newest photo kept with them."""
    photos = [m for m in media if m.get("kind") == "photo"]
    return photos[-1] if photos else None          # media_of gives them oldest first


def wages(con: sqlite3.Connection) -> Dict[str, Any]:
    """What was paid over time, from the work register: each work day keeps the pay it was saved with, so a new day
    wage never changes the past. For the farm and for each person, by month and by year: days, pay, and a day's pay
    (pay ÷ days, over the days that have a pay). Each person's agreed day wages with the day each began (attrs.rates),
    and the day pay actually paid as it changed."""
    days = list(reversed(_book.rows(con, "work_days")))           # oldest first
    people = {w["uid"]: w for w in _book.rows(con, "workers")}
    n = lambda d: d.get("days") or ((d.get("hours") or 0) / 8)  # noqa: E731

    def add(t: Dict[str, Dict[str, float]], k: str, d: Dict[str, Any]) -> None:
        x = t.setdefault(k, {"days": 0.0, "paid": 0.0, "paid_days": 0.0})
        x["days"] += n(d)
        if d.get("wage") and n(d):
            x["paid"] += d["wage"]
            x["paid_days"] += n(d)

    def out(t: Dict[str, Dict[str, float]], key: str) -> List[Dict[str, Any]]:
        return [{key: k, "days": round(v["days"], 2), "paid": round(v["paid"], 2),
                 "day_pay": round(v["paid"] / v["paid_days"]) if v["paid_days"] else None} for k, v in sorted(t.items())]

    months: Dict[str, Dict[str, float]] = {}
    years: Dict[str, Dict[str, float]] = {}
    by_gender: Dict[str, Dict[str, Dict[str, float]]] = {}
    mine: Dict[str, Dict[str, Any]] = {}
    for d in days:
        add(months, d["day"][:7], d)
        add(years, d["day"][:4], d)
        w = people.get(d.get("worker_uid") or "")
        g = GENDERS.get(((w or {}).get("attrs") or {}).get("gender") or "")
        if g:
            add(by_gender.setdefault(g, {}), d["day"][:4], d)
        key = w["uid"] if w else "once"
        p = mine.setdefault(key, {"months": {}, "years": {}, "paid_rates": [], "first_day": d["day"], "last_day": d["day"]})
        add(p["months"], d["day"][:7], d)
        add(p["years"], d["day"][:4], d)
        p["last_day"] = d["day"]
        if w and d.get("wage") and n(d):
            r = round(d["wage"] / n(d))
            if not p["paid_rates"] or p["paid_rates"][-1]["wage"] != r:
                p["paid_rates"].append({"from": d["day"], "wage": r})
    result = []
    faces = _book.media_of(con, list(people))
    for key, p in mine.items():
        w = people.get(key)
        ys = out(p["years"], "year")
        pays = [y["day_pay"] for y in ys if y["day_pay"]]
        result.append({"uid": key if w else None, "name": w["name"] if w else "People who came once",
                       "role": (w or {}).get("role"), "active": (w or {}).get("active", 0),
                       "gender": ((w or {}).get("attrs") or {}).get("gender"), "day_wage": (w or {}).get("day_wage"),
                       "rates": ((w or {}).get("attrs") or {}).get("rates") or [], "paid_rates": p["paid_rates"],
                       "photo": face(faces.get(key, [])) if w else None,
                       "first_day": p["first_day"], "last_day": p["last_day"], "years": ys, "months": out(p["months"], "month"),
                       "change_pct": round(100 * (pays[-1] - pays[0]) / pays[0]) if len(pays) > 1 and pays[0] else None,
                       "paid": round(sum(y["paid"] for y in ys), 2), "days": round(sum(y["days"] for y in ys), 2)})
    result.sort(key=lambda x: (x["uid"] is None, -x["paid"]))
    return {"people": result, "months": out(months, "month"), "years": out(years, "year"),
            "by_gender": {g: out(t, "year") for g, t in by_gender.items()},
            "how": "From the work register. Each work day keeps the pay it was saved with, so a new day wage changes only "
                   "the days after it. A day's pay is the pay divided by the days, over the days that have a pay. "
                   "Labour bills typed straight into Money and bills are not in this page."}


# ------------------------------------------------------------------ irrigation
def pipes(con: sqlite3.Connection) -> Dict[str, Any]:
    from .gpkg import blob_to_geojson
    from .water import length_m
    out, zones, valves = [], [], []
    for uid, name, layer, a, g in con.execute(
            "SELECT uid, name, layer, attrs, geom FROM lines WHERE deleted_at IS NULL AND layer IN ('irrigation_line','pipe') ORDER BY name"):
        a = json.loads(a or "{}")
        try:
            m = length_m(blob_to_geojson(g)) if g else 0
        except Exception:
            m = 0
        out.append({"uid": uid, "name": a.get("line_name") or name, "pipe": a.get("pipe") or a.get("pipe_type"),
                    "diameter_mm": a.get("diameter_mm") or (round(a["diameter_inch"] * 25.4) if a.get("diameter_inch") else None),
                    "length_m": round(m or a.get("length_m") or a.get("length_m_nominal") or 0, 1), "state": a.get("state") or "built",
                    "built_on": a.get("built_on"), "phase": a.get("phase"), "serves": a.get("serves"),
                    "from": a.get("from_source"), "to": a.get("to_target"), "flow_lph": _book.zone_flow_lph(con, None, uid),
                    "notes": a.get("notes"), "placeholder": bool(a.get("placeholder"))})
    seen: Dict[Any, Dict[str, Any]] = {}
    for uid, name, a in con.execute("SELECT uid, name, attrs FROM areas WHERE deleted_at IS NULL AND layer='irrigation_zone' ORDER BY name, uid"):
        a = json.loads(a or "{}")
        key = (name, a.get("valve"))
        if key in seen:      # one zone drawn as more than one shape on the map: shown once, changed together
            seen[key]["parts"].append(uid)
            continue
        z = {"uid": uid, "parts": [uid], "name": name, "valve": a.get("valve"), "flow_lph": _book.zone_flow_lph(con, uid, None),
             "state": a.get("state") or "built", "phase": a.get("phase"), "drippers": a.get("emitters"), "notes": a.get("notes"),
             "placeholder": bool(a.get("placeholder"))}
        seen[key] = z
        zones.append(z)
    for uid, name, a in con.execute("SELECT uid, name, attrs FROM spots WHERE deleted_at IS NULL AND layer='valve' ORDER BY name"):
        a = json.loads(a or "{}")
        valves.append({"uid": uid, "name": name, "zone": a.get("zone"), "state": a.get("state") or "built", "bar": a.get("regulator_bar"),
                       "placeholder": bool(a.get("placeholder"))})
    return {"pipes": out, "zones": zones, "valves": valves,
            "totals": {"built_m": round(sum(p["length_m"] for p in out if p["state"] == "built"), 1),
                       "planned_m": round(sum(p["length_m"] for p in out if p["state"] != "built"), 1)}}


FIELDS = {   # what the page may change -> the key kept on the map item (None: the item's name)
    "name": None, "state": "state", "built_on": "built_on", "pipe": "pipe", "diameter_mm": "diameter_mm",
    "flow_lph": "flow_lph", "serves": "serves", "phase": "phase", "from": "from_source", "to": "to_target",
    "valve": "valve", "drippers": "emitters", "notes": "notes",
}
NUMBERS = {"diameter_mm", "flow_lph", "phase", "drippers"}


def _pipe_rows(con: sqlite3.Connection, uid: str) -> Tuple[str, List[Tuple[str, Dict[str, Any]]]]:
    """The table holding a pipe, zone or valve, and every part of it (a zone drawn as several shapes)."""
    for t in ("lines", "areas", "spots"):
        r = con.execute("SELECT name, attrs, layer FROM %s WHERE uid=? AND deleted_at IS NULL" % t, (uid,)).fetchone()
        if r:
            uids = [uid]
            if t == "areas" and r[2] == "irrigation_zone":
                valve = json.loads(r[1] or "{}").get("valve")
                uids = [u for u, a in con.execute(
                    "SELECT uid, attrs FROM areas WHERE deleted_at IS NULL AND layer='irrigation_zone' AND name IS ?", (r[0],))
                    if json.loads(a or "{}").get("valve") == valve] or [uid]
            return t, [(u, json.loads(con.execute("SELECT attrs FROM %s WHERE uid=?" % t, (u,)).fetchone()[0] or "{}")) for u in uids]
    raise KeyError(uid)


def set_pipe(con: sqlite3.Connection, uid: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """Change a pipe, zone or valve: its name, state (planned, built), sizes and notes; kept on the map item itself.
    A zone drawn as several shapes changes in every part."""
    t, rows = _pipe_rows(con, uid)
    if "state" in body and body["state"] not in (None, "", "planned", "built", "removed"):
        raise ValueError("state is planned, built or removed")
    if "name" in body and not str(body["name"] or "").strip():
        raise ValueError("give it a name")
    for k in NUMBERS & set(body):
        if body[k] not in (None, ""):
            try:
                body[k] = _plain.number(body[k])
                if body[k] < 0:
                    raise ValueError
                if k in ("phase", "drippers"):
                    body[k] = int(body[k])
            except (TypeError, ValueError):
                raise ValueError("%s should be a number" % k.replace("_", " "))
    now = _book._now()
    for u, a in rows:
        for k, v in body.items():
            if k not in FIELDS or k == "name":
                continue
            key = FIELDS[k]
            if v in (None, ""):
                a.pop(key, None)
                if k == "flow_lph":          # an emptied flow falls back to nothing, not the old design figure
                    a.pop("design_flow_m3h", None)
            else:
                a[key] = v.strip() if isinstance(v, str) else v
                if k == "flow_lph":
                    a.pop("design_flow_m3h", None)
        if "name" in body:
            if "line_name" in a:
                a["line_name"] = str(body["name"]).strip()
            con.execute("UPDATE %s SET name=? WHERE uid=?" % t, (str(body["name"]).strip(), u))
        con.execute("UPDATE %s SET attrs=?, updated_at=? WHERE uid=?" % t, (json.dumps(a), now, u))
    con.commit()
    return pipes(con)


PLACE_LAYER = {"pipe": ("lines", "irrigation_line"), "zone": ("areas", "irrigation_zone"), "valve": ("spots", "valve")}


def _farm_middle(con: sqlite3.Connection) -> Optional[Tuple[float, float, float]]:
    """The middle of the farm (its boundary, else everything on the map) and a step of about 8 m in degrees there."""
    from .gpkg import blob_to_geojson
    xs: List[float] = []
    ys: List[float] = []

    def walk(c: Any) -> None:
        if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
            xs.append(float(c[0])); ys.append(float(c[1]))
        elif isinstance(c, (list, tuple)):
            for x in c:
                walk(x)
    for sql in ("SELECT geom FROM areas WHERE deleted_at IS NULL AND layer='land' AND geom IS NOT NULL",
                "SELECT geom FROM areas WHERE deleted_at IS NULL AND geom IS NOT NULL UNION ALL "
                "SELECT geom FROM spots WHERE deleted_at IS NULL AND geom IS NOT NULL"):
        for (g,) in con.execute(sql):
            try:
                walk(blob_to_geojson(g)["coordinates"])
            except Exception:
                pass
        if xs:
            break
    if not xs:
        return None
    lat = (min(ys) + max(ys)) / 2
    return (min(xs) + max(xs)) / 2, lat, 8 / 111320


def add_pipe(con: sqlite3.Connection, body: Dict[str, Any], device: str = "") -> Dict[str, Any]:
    """A new pipeline, zone or valve from the Watering page. It has no shape yet, so a small placeholder is put in the
    middle of the farm map (a short line, a small square or a point), marked to be drawn: move or redraw it there."""
    from . import shapes as _shp
    kind = str(body.get("kind") or "")
    if kind not in PLACE_LAYER:
        raise ValueError("say what it is: a pipe, a zone or a valve")
    name = str(body.get("name") or "").strip()
    if not name:
        raise ValueError("give it a name")
    mid = _farm_middle(con)
    if not mid:
        raise ValueError("draw the farm on the map first, so there is somewhere to put it")
    x, y, d = mid
    n = con.execute("SELECT count(*) FROM %s WHERE deleted_at IS NULL AND attrs LIKE '%%\"placeholder\": true%%'" % PLACE_LAYER[kind][0]).fetchone()[0]
    x += d * 1.5 * (n % 5)          # several placeholders side by side, not on top of each other
    y -= d * 1.5 * (n // 5)
    dx = d / math.cos(math.radians(y))
    geom = {"pipe": {"type": "LineString", "coordinates": [[x, y], [x + 2 * dx, y]]},
            "zone": {"type": "Polygon", "coordinates": [[[x, y], [x + dx, y], [x + dx, y + d], [x, y + d], [x, y]]]},
            "valve": {"type": "Point", "coordinates": [x, y]}}[kind]
    table, layer = PLACE_LAYER[kind]
    uid = _ids.uuid4().hex
    _shp.save_shape(con, {"uid": uid, "table": table, "layer": layer, "name": name, "geometry": geom, "how": "placeholder"}, device, commit=False)
    a = json.loads(con.execute("SELECT attrs FROM %s WHERE uid=?" % table, (uid,)).fetchone()[0] or "{}")
    a["placeholder"] = True
    a.setdefault("state", "planned")
    if str(body.get("state") or "planned") == "planned":
        a["planned"] = True          # the map's own "Planned, not there yet"
    if kind == "pipe":
        a["line_name"] = name
    con.execute("UPDATE %s SET attrs=? WHERE uid=?" % table, (json.dumps(a), uid))
    con.commit()
    rest = {k: v for k, v in body.items() if k in FIELDS and k != "name"}
    out = set_pipe(con, uid, rest) if rest else pipes(con)
    return dict(out, added=uid, table=table)


def remove_pipe(con: sqlite3.Connection, uid: str) -> Dict[str, Any]:
    """Delete a pipe, zone or valve (every part of a zone) from the farm map. Waterings that named it keep their
    water, and show "Not said" for where."""
    t, rows = _pipe_rows(con, uid)
    now = _book._now()
    for u, _ in rows:
        con.execute("UPDATE %s SET deleted_at=?, updated_at=? WHERE uid=?" % t, (now, now, u))
    con.commit()
    return pipes(con)


def irrigation(con: sqlite3.Connection, first: str = "", last: str = "9999", today: Optional[dt.date] = None) -> Dict[str, Any]:
    runs = _book.rows(con, "irrigation_runs", "day BETWEEN ? AND ?", (first or "", last))
    p = pipes(con)
    names = {x["uid"]: x["name"] for x in p["pipes"] + p["zones"]}
    pumps = {a["uid"]: a for a in _book.rows(con, "assets", "kind='pump'")}
    by_month: Dict[str, float] = {}
    by_zone: Dict[str, Dict[str, float]] = {}
    by_source: Dict[str, float] = {}
    kwh = 0.0
    for r in runs:
        r["where"] = names.get(r.get("zone_uid") or "") or names.get(r.get("line_uid") or "") or "Not said"
        l = r.get("litres") or 0
        by_month[r["day"][:7]] = by_month.get(r["day"][:7], 0) + l
        z = by_zone.setdefault(r["where"], {"litres": 0.0, "minutes": 0.0, "runs": 0})
        z["litres"] += l
        z["minutes"] += r["minutes"]
        z["runs"] += 1
        by_source[r.get("source") or "Not said"] = by_source.get(r.get("source") or "Not said", 0) + l
        pump = pumps.get(r.get("pump_uid") or "")
        if pump:
            kw = (pump.get("attrs") or {}).get("kw") or ((pump.get("attrs") or {}).get("hp") or 0) * HP_KW
            kwh += kw * r["minutes"] / 60
    total = sum(r.get("litres") or 0 for r in runs)
    return {"runs": runs, "pipes": p, "pumps": [{"uid": u, "name": a["name"]} for u, a in pumps.items() if a["status"] == "active"],
            "sources": list(_book.SOURCES),
            "totals": {"litres": round(total), "m3": round(total / 1000, 1), "hours": round(sum(r["minutes"] for r in runs) / 60, 1),
                       "runs": len(runs), "pump_kwh": round(kwh, 1), "no_flow": sum(1 for r in runs if not r.get("litres"))},
            "by_month": [{"month": k, "litres": round(v)} for k, v in sorted(by_month.items())],
            "by_zone": [{"name": k, **{kk: round(vv, 1) for kk, vv in v.items()}} for k, v in sorted(by_zone.items(), key=lambda kv: -kv[1]["litres"])],
            "by_source": [{"source": k, "litres": round(v)} for k, v in sorted(by_source.items(), key=lambda kv: -kv[1])],
            "how": "Water given: minutes × the flow. The flow is the one typed for the run, else the zone's design flow "
                   "(drippers × litres an hour), else the pump's. Pump energy: its kW (or HP × 0.746) × the hours it ran."}


# ------------------------------------------------------------------ budget
def budget(con: sqlite3.Connection, uid: Optional[str] = None, today: Optional[dt.date] = None) -> Dict[str, Any]:
    t = _today(today, con)
    all_b = _book.rows(con, "budgets")
    b = next((x for x in all_b if x["uid"] == uid), None) if uid else next(
        (x for x in all_b if x["first"] <= t.isoformat() <= x["last"]), all_b[0] if all_b else None)
    from . import expenses as _ex
    out: Dict[str, Any] = {"budgets": [{"uid": x["uid"], "name": x["name"], "first": x["first"], "last": x["last"]} for x in all_b],
                           "categories": _ex.CATEGORIES, "budget": None}
    if not b:
        return out
    lines = _lines(con, b["first"], b["last"])
    d0, d1 = dt.date.fromisoformat(b["first"]), dt.date.fromisoformat(b["last"])
    gone = min(1.0, max(0.0, ((min(t, d1) - d0).days + 1) / max(1, (d1 - d0).days + 1)))

    def rowsfor(kind: str, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
        act: Dict[str, float] = {}
        for r in lines:
            # land, house and set-up are kept apart, but a budget can plan for taxes, so those it does count
            if r["kind"] == kind and (r.get("group", "running") == "running" or r["category"] == "Taxes"):
                act[r["category"] or "Other"] = act.get(r["category"] or "Other", 0) + (r["amount_base"] or 0)
        cats = list(dict.fromkeys(list(plan) + list(act)))
        out_rows = []
        for c in cats:
            p = float(plan.get(c) or 0)
            a = act.get(c, 0.0)
            pace = a / gone if gone > 0 else a
            out_rows.append({"category": c, "planned": round(p, 2), "actual": round(a, 2), "left": round(p - a, 2),
                             "used_pct": round(100 * a / p) if p else None, "pace": round(pace, 2),
                             "state": "none" if not p else "over" if a > p else "pace" if kind == "expense" and pace > p * 1.1 else "ok"})
        return out_rows

    spend = rowsfor("expense", b.get("spend") or {})
    earn = rowsfor("sale", b.get("earn") or {})
    S = lambda xs, k: round(sum(x[k] for x in xs), 2)  # noqa: E731
    out["budget"] = {**b, "spend_rows": spend, "earn_rows": earn, "gone_pct": round(100 * gone),
                     "totals": {"planned_spend": S(spend, "planned"), "spent": S(spend, "actual"),
                                "planned_earn": S(earn, "planned"), "earned": S(earn, "actual"),
                                "planned_net": round(S(earn, "planned") - S(spend, "planned"), 2),
                                "net": round(S(earn, "actual") - S(spend, "actual"), 2)},
                     "over": [x["category"] for x in spend if x["state"] == "over"],
                     "pace": [x["category"] for x in spend if x["state"] == "pace"],
                     "how": "Actual: the books' lines between the budget's first and last day, taxes too; money put into "
                            "land, buildings and machines is left out. On pace to go over: spent so far ÷ the share of the season "
                            "gone is more than the plan by a tenth."}
    return out


# ------------------------------------------------------------------ cost and profit by block and crop
BLOCK_LEVELS = ("plot", "field", "block", "grove", "bed")


def profit(con: sqlite3.Connection, first: str = "", last: str = "9999", spread: bool = True,
           today: Optional[dt.date] = None) -> Dict[str, Any]:
    from . import expenses as _ex
    t = _today(today, con)
    lines = _lines(con, first, last)
    ar = _areas(con)
    then = Blocks(con, ar)
    lots = _book.rows(con, "harvest_lots", "day BETWEEN ? AND ?", (first or "", last))
    crop_of_sale = {c.lower(): c for c in {l["crop"] for l in lots}}
    # Common costs are shared over ONE level of blocks, so outlines drawn inside others (groves inside a plot) are
    # not counted twice: the biggest level that has outlines with an area.
    level = next((lv for lv in BLOCK_LEVELS if any(a["layer"] == lv and a["ha"] for a in ar.values())), None)
    blocks = {u: a for u, a in ar.items() if a["layer"] == level and a["ha"]}
    block_ha = sum(a["ha"] for a in blocks.values())
    # Each year of the period carries a share of the machines' yearly cost.
    d0 = dt.date.fromisoformat(first) if first else min([dt.date.fromisoformat(l["day"]) for l in lines] or [t])
    d1 = min(dt.date.fromisoformat(last), t) if last != "9999" else t
    # and only for the part of the period the machine was there, within its working life.
    depreciation = 0.0
    for a in assets(con, t)["assets"]:
        if a["status"] != "active" or not a.get("per_year"):
            continue
        start = dt.date.fromisoformat(a.get("installed_on") or a["bought_on"])
        end = start + dt.timedelta(days=round(a["life_years"] * 365.25) - 1)
        depreciation += a["per_year"] * max(0, (min(d1, end) - max(d0, start)).days + 1) / 365.25
    depreciation = round(depreciation, 2)

    def blank(name: str) -> Dict[str, Any]:
        return {"name": name, "income": 0.0, "direct": 0.0, "labour": 0.0, "shared": 0.0, "kg": 0.0}

    by_block: Dict[str, Dict[str, Any]] = {}
    by_crop: Dict[str, Dict[str, Any]] = {}
    shared = 0.0
    capital = 0.0
    for r in lines:
        v = r["amount_base"] or 0
        if r["kind"] == "expense" and r.get("group", "running") != "running":
            capital += v
            continue
        # work on several blocks is shared equally between them, as Work and labour shows it
        areas, crop = then.now(r.get("areas") or ([r["area_uid"]] if r.get("area_uid") else [])), r.get("crop")
        if r["kind"] == "sale" and not crop:
            crop = crop_of_sale.get((r["category"] or "").lower()) or crop_of_sale.get((r["what"] or "").lower()) or r["category"]
        targets = [(by_block.setdefault(a, blank(then.name(a))), v / len(areas)) for a in areas]
        if crop:
            targets.append((by_crop.setdefault(crop, blank(crop)), v))
        if r["kind"] == "sale":
            for x, part in targets:
                x["income"] += part
        elif not targets:
            shared += v
        else:
            for x, part in targets:
                x["labour" if r["category"] == "Labour" else "direct"] += part
    for l in lots:
        if l.get("area_uid"):
            at = then.now([l["area_uid"]])[0]
            by_block.setdefault(at, blank(then.name(at)))["kg"] += l.get("weight_kg") or 0
        by_crop.setdefault(l["crop"], blank(l["crop"]))["kg"] += l.get("weight_kg") or 0
    pool = shared + depreciation
    if spread and block_ha:
        for u, a in blocks.items():
            by_block.setdefault(u, blank(a["name"]))["shared"] = pool * a["ha"] / block_ha

    def finish(d: Dict[str, Dict[str, Any]], keyname: str) -> List[Dict[str, Any]]:
        out = []
        for k, x in d.items():
            cost = x["direct"] + x["labour"] + x["shared"]
            y = {keyname: k, **{kk: round(vv, 2) if isinstance(vv, float) else vv for kk, vv in x.items()},
                 "cost": round(cost, 2), "profit": round(x["income"] - cost, 2),
                 "cost_per_kg": round(cost / x["kg"], 2) if x["kg"] else None}
            if keyname == "area_uid":
                y["ha"] = (ar.get(k) or {}).get("ha")
                y["profit_per_ha"] = round(y["profit"] / y["ha"], 2) if y.get("ha") else None
            out.append(y)
        return sorted(out, key=lambda y: -(y["income"] + y["cost"]))

    return {"blocks": finish(by_block, "area_uid"), "crops": finish(by_crop, "crop"),
            "shared": round(shared, 2), "depreciation": depreciation, "capital": round(capital, 2),
            "untagged_sales": round(sum(r["amount_base"] or 0 for r in lines if r["kind"] == "sale" and not (r.get("area_uid") or r.get("areas"))), 2),
            "spread": spread, "block_ha": round(block_ha, 3), "level": level,
            "how": "Direct costs and labour: the books' lines that name a block or crop (labour from the work register "
                   "names them by itself). Shared: lines that name neither, plus a year's share of the machines and "
                   "buildings for each year of the period, spread over the blocks by their area. Money put into land, "
                   "buildings and machines is not a running cost, so it is left out here. A crop's sales are the sale "
                   "lines in that crop's category or that name it."}


# ------------------------------------------------------------------ sustainability
def sustainability(con: sqlite3.Connection, year: Optional[int] = None, today: Optional[dt.date] = None) -> Dict[str, Any]:
    from . import water as _water
    t = _today(today, con)
    y = year or t.year
    first, last = "%d-01-01" % y, "%d-12-31" % y
    w = _water.summary(con, t)
    irr = irrigation(con, first, last, t)
    hv = harvests(con, first, last)
    fleet = assets(con, t)["assets"]
    active = [a for a in fleet if a["status"] == "active"]
    # kwp is the whole array's; kwh is one battery's, times how many there are.
    kwp = round(sum(float((a.get("attrs") or {}).get("kwp") or 0) for a in active if a["kind"] == "solar panels"), 2)
    kwh_store = round(sum(float((a.get("attrs") or {}).get("kwh") or 0) * float((a.get("attrs") or {}).get("units") or 1)
                          for a in active if a["kind"] == "battery"), 2)
    solar_kwh_year = round(kwp * 4.5 * 365 * 0.8)          # ~4.5 peak sun hours, 80% after losses (southern India)
    lines = _lines(con, first, last)
    fuel_l = {"diesel": 0.0, "petrol": 0.0}
    grid_kwh = 0.0
    for r in lines:
        txt = ("%s %s" % (r.get("what") or "", r.get("notes") or "")).lower()
        u = (r.get("unit") or "").lower()
        if r["category"] == "Fuel and power" and r.get("quantity"):
            for f in fuel_l:
                if f in txt and u.startswith("l"):
                    fuel_l[f] += r["quantity"]
            if u in ("kwh", "units", "unit"):
                grid_kwh += r["quantity"]
    fuel_co2 = sum(v * FUEL_CO2[k] for k, v in fuel_l.items()) / 1000
    inputs = [r for r in lines if r["input"]]
    organic_ok = [r for r in inputs if r["organic"] in ("certified", "allowed")]
    from .certs import flags as _flags
    try:
        flags = _flags(con)
    except Exception:
        flags = []
    from . import counts as _counts
    from . import nature as _nature
    species = _counts.plant_kinds(con)
    # Birds heard or seen on the farm that year, by the Nature pages' rule (nature.wild_kinds): one kind per scientific
    # name, never sightings around the farm, threatened kinds counted but not named, unsure calls left out.
    try:
        birds = sum(1 for k in _nature.wild_kinds(_nature.wild_records(con, first, min(last, t.isoformat()))).values()
                    if k["group"] == "Aves")
    except sqlite3.OperationalError:
        birds = None
    # Rain on the land in that year (up to today in this year), not the last 365 days.
    land = _water.land_year(con, y, t)
    m3 = irr["totals"]["m3"]
    groundwater = round(sum(x["litres"] for x in irr["by_source"] if x["source"] in ("borewell", "open well")) / 1000, 1)
    return {
        "year": y,
        "water": {"irrigation_m3": m3, "groundwater_m3": groundwater, "runs": irr["totals"]["runs"],
                  "rain_m3": land["rain_m3"], "kept_m3": land["kept_m3"], "kept_pct": land["kept_pct"],
                  "stored_l": w["storage"]["built_l"], "roof_l": w["roof"]["litres_year"],
                  "per_kg_l": round(m3 * 1000 / hv["total_kg"]) if hv["total_kg"] and m3 else None,
                  "irrigation_vs_rain_pct": round(100 * m3 / land["rain_m3"], 1) if land["rain_m3"] else None,
                  "by_month": irr["by_month"], "by_source": irr["by_source"],
                  "how": "Irrigation: the watering record (minutes × flow). Rain and what the land keeps: the Water page's "
                         "estimate. " + land["how"]},
        "energy": {"solar_kwp": kwp, "battery_kwh": kwh_store, "solar_kwh_year_est": solar_kwh_year,
                   "pump_kwh": irr["totals"]["pump_kwh"], "grid_kwh": round(grid_kwh, 1), "fuel_l": {k: round(v, 1) for k, v in fuel_l.items()},
                   "how": "Solar: the panels in the machines register × about 4.5 peak sun hours a day × 80% after losses. "
                          "Fuel and grid power: Fuel and power bills with a quantity in litres or kWh."},
        "carbon": {**w["carbon"], "fuel_t_co2": round(fuel_co2, 3), "grid_t_co2": round(grid_kwh * GRID_CO2_KWH / 1000, 3),
                   "solar_avoided_t_co2": round(solar_kwh_year * GRID_CO2_KWH / 1000, 2),
                   "net_yearly_t_co2": round(w["carbon"]["yearly_t_co2"] - fuel_co2 - grid_kwh * GRID_CO2_KWH / 1000, 2)},
        "inputs": {"bought": len(inputs), "organic_ok": len(organic_ok), "flags": len(flags),
                   "organic_pct": round(100 * len(organic_ok) / len(inputs)) if inputs else None},
        "nature": {"plant_species": species, "bird_species": birds},
        "harvest": {"kg": hv["total_kg"], "by_crop": hv["by_crop"]},
        "sources": ["Fuel: IPCC 2006 defaults (diesel 2.68, petrol 2.31 kg CO₂ a litre). Grid: CEA CO₂ baseline, 0.71 kg a kWh.",
                    "These are estimates for the farm's own planning and story, not an audited footprint."],
    }


# ------------------------------------------------------------------ the choices forms offer
def places(con: sqlite3.Connection) -> Dict[str, Any]:
    ar = _areas(con)
    crops = sorted({r[0] for r in con.execute(
        "SELECT DISTINCT COALESCE(s.common_name, p.label) FROM plantings p LEFT JOIN species s ON s.uid=p.species_uid "
        "WHERE p.deleted_at IS NULL AND COALESCE(s.common_name, p.label) IS NOT NULL")} |
                   {r[0] for r in con.execute("SELECT DISTINCT crop FROM harvest_lots WHERE deleted_at IS NULL")})
    p = pipes(con)
    # a land record (the boundary in the papers) often has the name of the plot drawn for it: one "Upper", the plot
    named = {(a["name"] or "").strip().lower() for a in ar.values() if a["layer"] != "land"}
    blocks = [a for a in ar.values() if a["layer"] not in ("irrigation_zone", "road")
              and not (a["layer"] == "land" and (a["name"] or "").strip().lower() in named)]
    return {"areas": sorted(blocks, key=lambda a: (a["layer"], a["name"] or "")),
            "crops": crops,
            "species": [{"uid": u, "name": n} for u, n in con.execute(
                "SELECT uid, COALESCE(common_name, scientific_name) FROM species WHERE deleted_at IS NULL ORDER BY 2")],
            "zones": [{"uid": z["uid"], "name": z["name"], "flow_lph": z["flow_lph"]} for z in p["zones"]],
            "lines": [{"uid": x["uid"], "name": x["name"]} for x in p["pipes"]],
            "pumps": [{"uid": a["uid"], "name": a["name"]} for a in _book.rows(con, "assets", "kind='pump' AND status='active'")],
            "workers": [{"uid": w["uid"], "name": w["name"], "day_wage": w.get("day_wage")} for w in _book.rows(con, "workers", "active=1")],
            "stock": [{"uid": s["uid"], "name": s["name"], "unit": s.get("unit")} for s in _book.rows(con, "stock_items")],
            # living plants, to say which ones a harvest came from (threatened kinds left out, as on the map)
            "plants": [{"uid": u, "name": n, "kind": k, "area_uid": ar_} for u, n, k, ar_ in con.execute(
                "SELECT p.uid, COALESCE(p.nickname, COALESCE(p.label, 'A plant') || COALESCE(' #' || p.number, '')), "
                "COALESCE(s.common_name, p.label, ''), p.area_uid FROM plantings p LEFT JOIN species s ON s.uid=p.species_uid "
                "WHERE p.deleted_at IS NULL AND p.status='alive' AND COALESCE(s.sensitive, 0)=0 "
                "ORDER BY lower(COALESCE(s.common_name, p.label, '')), p.number, p.nickname")],
            "mothers": [{"uid": u, "name": n} for u, n in con.execute(
                "SELECT p.uid, COALESCE(p.nickname || ' (' || p.label || COALESCE(' #' || p.number, '') || ')', "
                "p.label || COALESCE(' #' || p.number, '')) FROM plantings p LEFT JOIN species s ON s.uid=p.species_uid "
                "WHERE p.deleted_at IS NULL AND p.status='alive' AND p.label IS NOT NULL AND COALESCE(s.sensitive, 0)=0 "
                "ORDER BY p.label, p.number LIMIT 600")],
            "categories": __import__("farmstories.expenses", fromlist=["CATEGORIES"]).CATEGORIES,
            "groups": [{"uid": g["uid"], "name": g["name"], "kind": g["kind"]} for g in _book.rows(con, "animal_groups")],
            "waters": [{"uid": u, "name": n, "layer": l} for t in ("areas", "spots") for u, n, l in con.execute(
                "SELECT uid, COALESCE(name, layer), layer FROM %s WHERE deleted_at IS NULL AND layer IN "
                "('water', 'tank', 'well', 'pond', 'compost')" % t)]}
