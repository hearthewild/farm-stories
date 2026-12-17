"""Animals, compost and where the water goes: what the version 8 registers add up to.

- animals: each group's head count now (from what it started with, what came and went, or the last count), what was
  lost and to what (a snake, disease), the feed it ate and what the group has cost and earned, with the photos and
  videos of what happened;
- compost: each batch of solid or liquid manure, where it is made and from what (the fish pond's water, cow dung,
  leaves), the work done on it and how much was made and used;
- water: the chain the water follows on the farm (rain, the open well and the borewell to the pond, the pond to the
  tanks), as links between places on the map.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from collections import defaultdict
from typing import Any, Dict, List, Optional

from . import book as _book

# Where something can be: an area, a spot or a line on the farm map, or a word for what isn't on it (rain).
NOT_ON_MAP = {"rain": "Rain", "borewell": "Borewell", "open well": "Open well", "stream": "Stream", "town water": "Town water"}


def _today(t: Optional[dt.date], con: Optional[sqlite3.Connection] = None) -> dt.date:
    from .counts import today as _farm_today
    return t or _farm_today(con)


def place_names(con: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for t in ("areas", "spots", "lines"):
        for u, n, layer, attrs in con.execute("SELECT uid, name, layer, attrs FROM %s WHERE deleted_at IS NULL" % t):
            a = json.loads(attrs or "{}")
            out[u] = {"uid": u, "name": n or layer, "layer": layer, "on": t,
                      "litres": a.get("capacity_liters") or a.get("capacity_l") or a.get("capacity_litres")}
    for k, v in NOT_ON_MAP.items():
        out[k] = {"uid": k, "name": v, "layer": "source", "on": "word", "litres": None}
    return out


def _name(names: Dict[str, Dict[str, Any]], uid: Optional[str]) -> Optional[str]:
    return (names.get(uid) or {}).get("name") if uid else None


# ------------------------------------------------------------------ animals
def head_count(group: Dict[str, Any], events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """How many there are: the last count, plus what came and less what went after it (or from the start). `events` come
    newest first (book.rows); of one day's, the one written down first happened first."""
    n = group.get("started_count") or 0
    came = went = 0
    counted_on = None
    for e in sorted(reversed(events), key=lambda e: e["day"]):
        c = e.get("count") or 0
        if e["what"] == "counted":
            n, counted_on = c, e["day"]
        elif e["what"] in _book.ANIMAL_IN:
            n += c
            came += c
        elif e["what"] in _book.ANIMAL_OUT:
            n -= c
            went += c
    return {"now": max(0, n), "came": came, "went": went, "counted_on": counted_on}


def animals(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    t = _today(today, con)
    names = place_names(con)
    groups = _book.rows(con, "animal_groups")
    evs = _book.rows(con, "animal_events")
    by_group: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for e in evs:
        by_group[e["group_uid"]].append(e)
    stock = {s["uid"]: s for s in _book.rows(con, "stock_items")}
    from . import expenses as _ex
    bills = _ex.bills(con, where=_ex.linked("group_uid"))
    media = _book.media_of(con, [e["uid"] for e in evs] + [g["uid"] for g in groups])
    out = []
    for g in groups:
        es = by_group.get(g["uid"], [])
        hc = head_count(g, es)
        start = (g.get("started_count") or 0) + hc["came"]
        losses: Dict[str, Dict[str, Any]] = {}
        for e in es:
            if e["what"] in ("died", "killed", "given", "sold", "eaten"):
                key = e["what"] if e["what"] != "killed" else "killed by %s" % (e.get("cause") or "a predator")
                if e["what"] == "given" and e.get("to_whom"):
                    key = "given to %s" % e["to_whom"]
                x = losses.setdefault(key, {"why": key, "what": e["what"], "count": 0, "times": 0})
                x["count"] += e.get("count") or 0
                x["times"] += 1
        feed: Dict[str, Dict[str, Any]] = {}
        for e in es:
            if e["what"] == "fed" and e.get("qty"):
                s = stock.get(e.get("stock_uid") or "") or {}
                k = s.get("name") or "feed"
                f = feed.setdefault(k, {"name": k, "qty": 0.0, "unit": s.get("unit") or e.get("unit") or "kg", "times": 0})
                f["qty"] += e["qty"]
                f["times"] += 1
        mine = [b for b in bills if b.get("group_uid") == g["uid"]]
        spent = round(sum(b["amount_base"] or 0 for b in mine if b["kind"] == "expense"), 2)
        earned = round(sum(b["amount_base"] or 0 for b in mine if b["kind"] == "sale"), 2)
        feed_bills = [b for b in mine if b["kind"] == "expense" and b["category"] == "Animal feed"]
        days = (t - dt.date.fromisoformat(g["started_on"])).days if g.get("started_on") else None
        events = []
        for e in es:          # newest first already
            s = stock.get(e.get("stock_uid") or "")
            events.append({**e, "feed": s.get("name") if s else None, "media": media.get(e["uid"], [])})
        out.append({**g, "home": _name(names, g.get("home_area_uid")) or _name(names, g.get("home_spot_uid")),
                    **hc, "had": start, "survival_pct": round(100 * hc["now"] / start) if start else None,
                    # Counted fewer than the records explain: losses nobody wrote down (deaths, fish given away).
                    "unrecorded": max(0, start - hc["went"] - hc["now"]) if hc["counted_on"] else 0,
                    "losses": sorted(losses.values(), key=lambda x: -x["count"]),
                    "feed": [dict(f, qty=round(f["qty"], 2)) for f in feed.values()],
                    "feed_bought": [{"day": b["day"], "what": b["what"], "qty": b["quantity"], "unit": b["unit"],
                                     "amount": b["amount_base"], "date_unsure": bool(b.get("date_unsure"))}
                                    for b in sorted(feed_bills, key=lambda b: b["day"])],
                    "spent": spent, "earned": earned, "days": days,
                    "cost_each": round(spent / hc["now"], 2) if hc["now"] and spent else None,
                    "events": events, "media": media.get(g["uid"], []),
                    "photos": [m for e in events for m in e["media"]] + media.get(g["uid"], [])})
    return {"groups": out, "kinds": list(_book.ANIMAL_KINDS), "whats": list(_book.ANIMAL_WHAT),
            "how": "How many now: the last count, plus what was added or born after it, less what died, was taken, given "
                   "away, sold or eaten (or from the number they started with, if never counted). Costs: bills marked "
                   "for the group (buying them, their feed), and feed given from stock."}


# ------------------------------------------------------------------ compost and manure
def compost(con: sqlite3.Connection, today: Optional[dt.date] = None) -> Dict[str, Any]:
    t = _today(today, con)
    names = place_names(con)
    batches = _book.rows(con, "compost_batches")
    logs = _book.rows(con, "compost_logs")
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for l in logs:
        by[l["batch_uid"]].append(l)
    groups = {g["uid"]: g for g in _book.rows(con, "animal_groups")}
    stock = {s["uid"]: s for s in _book.rows(con, "stock_items")}
    media = _book.media_of(con, [b["uid"] for b in batches] + [l["uid"] for l in logs])
    out = []
    for b in batches:
        ls = sorted(by.get(b["uid"], []), key=lambda l: l["day"], reverse=True)
        applied = sum(l.get("qty") or 0 for l in ls if l["what"] == "applied")
        age = (t - dt.date.fromisoformat(b["started_on"])).days if b.get("started_on") else None
        left = (dt.date.fromisoformat(b["ready_on"]) - t).days if b.get("ready_on") and b.get("status") == "making" else None
        last_turn = next((l["day"] for l in ls if l["what"] in ("turned", "stirred")), None)
        out.append({**b, "place": _name(names, b.get("spot_uid")) or _name(names, b.get("area_uid")),
                    "place_litres": (names.get(b.get("spot_uid") or "") or {}).get("litres"),
                    "source": (groups.get(b.get("source_group_uid") or "") or {}).get("name"),
                    "stock": (stock.get(b.get("stock_uid") or "") or {}).get("name"),
                    "logs": [dict(l, area=_name(names, l.get("area_uid")), media=media.get(l["uid"], [])) for l in ls],
                    "applied": round(applied, 2), "age_days": age, "days_to_ready": left, "last_turned": last_turn,
                    "media": media.get(b["uid"], [])})
    y = str(t.year)
    made = lambda kind: round(sum(b.get("volume") or 0 for b in out if b["kind"] == kind
                                  and (b.get("ready_on") or b.get("started_on") or "")[:4] == y), 1)
    places = [p for p in names.values() if p["layer"] in ("compost", "tank")]
    return {"batches": out, "kinds": list(_book.COMPOST_KINDS), "methods": list(_book.COMPOST_METHODS),
            "statuses": list(_book.COMPOST_STATUS), "log_whats": list(_book.COMPOST_LOG),
            "places": sorted(places, key=lambda p: (p["layer"], p["name"] or "")),
            "totals": {"making": sum(1 for b in out if b["status"] == "making"),
                       "ready": sum(1 for b in out if b["status"] == "ready"),
                       "liquid_l": made("liquid"), "solid_kg": made("solid"), "year": t.year},
            "how": "Made: each batch's amount when it is ready, counted into Stock if the batch names a stock item, "
                   "so using it on a block (Applied) takes it out again."}


# ------------------------------------------------------------------ where the water goes
def water_flow(con: sqlite3.Connection) -> Dict[str, Any]:
    names = place_names(con)
    links = _book.rows(con, "water_links")
    used = {u for l in links for u in (l["from_uid"], l["to_uid"])}
    nodes = [dict(names.get(u) or {"uid": u, "name": u, "layer": "?", "on": "word", "litres": None}) for u in used]
    # A rank for drawing left to right: sources first, then whatever they feed.
    rank = {n["uid"]: 0 for n in nodes}
    for _ in range(len(nodes)):
        for l in links:
            if rank.get(l["to_uid"], 0) <= rank.get(l["from_uid"], 0):
                rank[l["to_uid"]] = rank.get(l["from_uid"], 0) + 1
    for n in nodes:
        n["rank"] = min(rank.get(n["uid"], 0), 6)
    animals_in = defaultdict(list)
    for g in _book.rows(con, "animal_groups", "status='active'"):
        for u in (g.get("home_area_uid"), g.get("home_spot_uid")):
            if u:
                animals_in[u].append(g["name"])
    for n in nodes:
        n["animals"] = animals_in.get(n["uid"], [])
    return {"nodes": sorted(nodes, key=lambda n: (n["rank"], n["name"] or "")),
            "links": [dict(l, from_name=_name(names, l["from_uid"]), to_name=_name(names, l["to_uid"])) for l in links],
            "carries": list(_book.CARRIES)}
