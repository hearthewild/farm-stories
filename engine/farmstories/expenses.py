"""Money in and out, kept for the certifier.

Organic certification (PGS-India, NPOP) asks for the farm's records of inputs bought and produce sold: what came in,
from whom, when, how much, and the bill that proves it. This module keeps those lines (table `expenses`, version 5
of the farm file) and their receipts (rows in `media` with kind 'document' or 'photo', files in the farm's media
folder next to the farm file, so they travel with it).

Each line that buys an input (seed, manure, spray, fertiliser) is checked against the same list of inputs organic
standards don't allow as the journal is (certs.PROHIBITED). A hit is a question for the farmer, never a verdict.
"""
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .certs import not_allowed
from . import plainjson as _plain
from . import currency as _cur
from . import ids as _ids

KINDS = ("expense", "sale")
CATEGORIES = {
    "expense": ["Seeds and plants", "Manure and compost", "Organic sprays", "Fertiliser", "Pest control", "Tools and equipment",
                "Labour", "Water and irrigation", "Animal feed", "Fuel and power", "Certification fees", "Transport",
                "Repairs and servicing", "Machinery and buildings", "Land", "Taxes", "Other"],
    "sale": ["Coffee", "Pepper", "Fruit", "Vegetables", "Honey", "Spices", "Other produce"],
}
# Categories whose purchases go on the land: these are the inputs a certifier reads line by line.
INPUT_CATEGORIES = {"Seeds and plants", "Manure and compost", "Organic sprays", "Fertiliser", "Pest control", "Animal feed"}
# Which part of the books a bill belongs to, so the farm's running costs are not buried under what it cost to own.
GROUPS = {"place": "Land and house", "setup": "Setting up the farm", "running": "Running the farm"}
PLACE_KINDS = {"land", "house"}


def group_of(d: Dict[str, Any], kinds: Dict[str, str]) -> str:
    """place: land, the house, their taxes and the costs of buying them; setup: machines, buildings, pumps, solar,
    fences (anything kept in Machines and buildings); running: everything else, the farm's day-to-day costs."""
    if d["kind"] != "expense":
        return "running"
    linked = kinds.get(d.get("asset_uid") or d.get("cost_of") or d.get("tax_of") or "")
    if d["category"] in ("Land", "Taxes") or linked in PLACE_KINDS:
        return "place"
    if d["category"] == "Machinery and buildings" or linked:
        return "setup"
    return "running"


RECEIPT_EXT = {"jpg": "photo", "jpeg": "photo", "png": "photo", "heic": "photo", "heif": "photo", "webp": "photo",
               "gif": "photo", "bmp": "photo", "tif": "photo", "tiff": "photo", "avif": "photo", "pdf": "document"}
FIELDS = ("day", "kind", "amount", "currency", "category", "supplier", "what", "quantity", "unit", "invoice_no",
          "organic", "notes")  # plus "rate": a hand-given rate to the base currency, kept in attrs
ORGANIC = ("certified", "allowed", "not_allowed", "unsure", "")
# Money put into the farm itself (land, buildings, machines): kept in the books but left out of a season's running
# costs; the cost-and-profit page spreads it over the years instead (book.KINDS assets.life_years).
CAPITAL_CATEGORIES = {"Machinery and buildings", "Land"}
# Kept in attrs and given back on each line: the block and crop a line was for, and the record it mirrors.
LINKS = ("area_uid", "areas", "crop", "asset_uid", "work_uid", "stock_uid", "unpaid", "group_uid", "cost_of", "date_unsure",
         "tax_of", "tax_year", "tax_kind", "receipt_docs", "animal_event_uid", "group_uid_bought")
# Bills another register makes and keeps in step: the link, its table, and the page where the numbers are changed.
MADE_BY = (("work_uid", "work_days", "Work and labour"), ("asset_uid", "assets", "Machines and buildings"),
           ("animal_event_uid", "animal_events", "Animals"), ("group_uid_bought", "animal_groups", "Animals"))
# What a bill was for, so Nature's invoice can price the work wild helpers do (kept in attrs).
TASKS = ("spray", "rat control", "weeding", "planting", "harvest", "pollination", "other", "")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _check(line: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """A word on the bill that organic standards don't allow."""
    hit = not_allowed("%s %s %s" % (line.get("what") or "", line.get("notes") or "", line.get("supplier") or ""))
    return {"word": hit[0], "what": hit[1]} if hit else None


def _clean(body: Dict[str, Any], old: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = dict(old or {})
    for k in FIELDS:
        if k in body:
            out[k] = body[k]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(out.get("day") or "")):
        raise ValueError("the day looks like 2026-12-09")
    if out.get("kind", "expense") not in KINDS:
        raise ValueError("kind is expense or sale")
    out["kind"] = out.get("kind") or "expense"
    try:
        out["amount"] = round(_plain.number(out.get("amount")), 2)
    except (TypeError, ValueError):
        raise ValueError("the amount is a number")
    if out["amount"] < 0 or out["amount"] > 1e10:
        raise ValueError("the amount is a positive number")
    if out.get("quantity") not in (None, ""):
        try:
            out["quantity"] = _plain.number(out["quantity"])
        except (TypeError, ValueError):
            raise ValueError("the quantity is a number")
    else:
        out["quantity"] = None
    if (out.get("organic") or "") not in ORGANIC:
        raise ValueError("organic is certified, allowed, not_allowed or unsure")
    out["currency"] = _cur._code(out.get("currency") or "INR")
    rt = body.get("rate", (old or {}).get("rate"))
    if rt in (None, ""):
        out["rate"] = None
    else:
        try:
            out["rate"] = _plain.number(rt)
        except (TypeError, ValueError):
            raise ValueError("the rate is a number")
        if out["rate"] <= 0:
            raise ValueError("the rate is more than zero")
    tk = body.get("task", (old or {}).get("task")) or ""
    if tk not in TASKS:
        raise ValueError("the task is one of: %s" % ", ".join(t for t in TASKS if t))
    out["task"] = tk or None
    for k in ("category", "supplier", "what", "unit", "invoice_no", "notes"):
        v = out.get(k)
        out[k] = str(v).strip()[:500] if v not in (None, "") else None
    if not out.get("what") and not out.get("category"):
        raise ValueError("say what it was for")
    return out


COLUMNS = ("uid", "day", "kind", "amount", "currency", "category", "supplier", "what", "quantity", "unit", "invoice_no",
           "organic", "notes", "updated_at")


def _row(con: sqlite3.Connection, r: sqlite3.Row, base: Optional[str] = None, sums: bool = False) -> Dict[str, Any]:
    """A line as the page shows it. `sums`: only what adding up needs, without the receipts, the question about its words
    and the page it came from."""
    d = {k: r[k] for k in COLUMNS}
    attrs = json.loads(r["attrs"] or "{}")
    d["rate"], d["rate_to"], d["task"] = attrs.get("rate"), attrs.get("rate_to"), attrs.get("task")
    for k in LINKS:
        d[k] = attrs.get(k)
    if not sums:
        d["made_by"] = made_by(con, d)
    d["amount_base"] = _cur.to_base(con, d["amount"], d["currency"], d["day"], attrs, base)
    d["input"] = d["kind"] == "expense" and (d["category"] in INPUT_CATEGORIES)
    if sums:
        return d
    d["flag"] = _check(d) if d["kind"] == "expense" else None
    d["receipts"] = [{"uid": m["uid"], "name": os.path.basename(m["path"]), "kind": m["kind"], "caption": m["caption"]}
                     for m in con.execute("SELECT uid, path, kind, caption FROM media WHERE event_uid=? AND deleted_at IS NULL "
                                          "ORDER BY created_at", (d["uid"],))]
    return d


def made_by(con: sqlite3.Connection, d: Dict[str, Any]) -> Optional[str]:
    """The page whose record keeps this bill, while that record is there: the next save there would undo a change here."""
    for link, table, page in MADE_BY:
        if not d.get(link) or (link == "asset_uid" and d.get("category") not in CAPITAL_CATEGORIES):
            continue           # a repair hangs on a machine too, but is a bill of its own
        if link == "animal_event_uid":       # Animals shows a sale only while its animals are there
            there = con.execute("SELECT 1 FROM animal_events e JOIN animal_groups g ON g.uid=e.group_uid "
                                "WHERE e.uid=? AND e.deleted_at IS NULL AND g.deleted_at IS NULL", (d[link],)).fetchone()
        else:
            there = con.execute("SELECT 1 FROM %s WHERE uid=? AND deleted_at IS NULL" % table, (d[link],)).fetchone()
        if there:
            return page
    return None


def farmer_update(con: sqlite3.Connection, uid: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """A bill changed by hand. One that another register makes keeps that register's day and amount."""
    r = _one(con, uid)
    if r:
        page, was = made_by(con, dict(json.loads(r["attrs"] or "{}"), category=r["category"])), dict(r)
        con.row_factory = None
        if page:
            for k in ("day", "kind", "amount", "currency", "category"):
                if k not in body:
                    continue
                try:
                    same = abs(float(body[k]) - float(was[k])) < 0.005 if k == "amount" else body[k] == was[k]
                except (TypeError, ValueError):
                    same = False
                if not same:
                    raise ValueError("this bill comes from %s: change it there" % page)
    return update(con, uid, body)


def farmer_remove(con: sqlite3.Connection, uid: str) -> Dict[str, Any]:
    r = _one(con, uid)
    page = made_by(con, dict(json.loads(r["attrs"] or "{}"), category=r["category"])) if r else None
    con.row_factory = None
    if page:
        raise ValueError("this bill comes from %s: delete it there" % page)
    return remove(con, uid)


def _one(con: sqlite3.Connection, uid: str) -> Optional[sqlite3.Row]:
    con.row_factory = sqlite3.Row
    return con.execute("SELECT * FROM expenses WHERE uid=? AND deleted_at IS NULL", (uid,)).fetchone()


def bills(con: sqlite3.Connection, first: str = "", last: str = "9999", where: str = "1", args: Tuple[Any, ...] = (),
          sums: bool = True) -> List[Dict[str, Any]]:
    """The lines between two days, newest first, for another page's sums (see _row). `where`: only the lines it adds up."""
    base = _cur.settings(con)["base"]
    con.row_factory = sqlite3.Row
    rows = [_row(con, r, base, sums) for r in con.execute(
        "SELECT * FROM expenses WHERE deleted_at IS NULL AND day >= ? AND day <= ? AND (%s) ORDER BY day DESC, created_at DESC"
        % where, (first, last) + args)]
    con.row_factory = None
    kinds = dict(con.execute("SELECT uid, kind FROM assets WHERE deleted_at IS NULL"))
    for r in rows:
        r["group"] = group_of(r, kinds)
    return rows


def linked(*links: str) -> str:
    """For `bills`: the lines that carry one of these links (attrs is written by _attrs, so a key is always quoted)."""
    return " OR ".join("instr(attrs, '\"%s\"')" % k for k in links)


def lines(con: sqlite3.Connection, first: str = "", last: str = "9999") -> Dict[str, Any]:
    """The lines between two days, newest first, with totals the certifier and the farmer both want."""
    rows = bills(con, first, last, sums=False)
    val = lambda r: r["amount_base"] or 0.0  # noqa: E731  (a line with no rate yet counts as 0 and is listed below)
    spent = sum(val(r) for r in rows if r["kind"] == "expense")
    sold = sum(val(r) for r in rows if r["kind"] == "sale")
    by_cat: Dict[str, float] = {}
    by_month: Dict[str, Dict[str, float]] = {}
    for r in rows:
        if r["kind"] == "expense":
            by_cat[r["category"] or "Other"] = by_cat.get(r["category"] or "Other", 0) + val(r)
        m = by_month.setdefault(r["day"][:7], {"expense": 0.0, "sale": 0.0})
        m[r["kind"]] += val(r)
    inputs = [r for r in rows if r["input"]]
    groups = [{"key": k, "label": l, "spent": round(sum(val(r) for r in rows if r["kind"] == "expense" and r["group"] == k), 2),
               "lines": sum(1 for r in rows if r["kind"] == "expense" and r["group"] == k)} for k, l in GROUPS.items()]
    running = groups[2]["spent"]
    span = con.execute("SELECT MIN(day), MAX(day) FROM expenses WHERE deleted_at IS NULL").fetchone()
    return {
        "groups": groups,
        "farming": {"spent": running, "sold": round(sold, 2), "net": round(sold - running, 2),
                    "how": "Running the farm: seeds, manure, sprays, labour, feed, fuel, repairs and the like. Land, the "
                           "house and their taxes, and machines and buildings, are kept apart: they are what it cost "
                           "to own and set up the farm, not to run it."},
        "years": list(range(int(span[0][:4]), int(span[1][:4]) + 1)) if span and span[0] else [],
        "lines": rows,
        "totals": {"spent": round(spent, 2), "sold": round(sold, 2), "net": round(sold - spent, 2),
                   "lines": len(rows), "with_receipt": sum(1 for r in rows if r["receipts"]),
                   "inputs": len(inputs), "inputs_with_receipt": sum(1 for r in inputs if r["receipts"]),
                   "flags": sum(1 for r in rows if r["flag"]),
                   "no_rate": sum(1 for r in rows if r["amount_base"] is None),
                   "inputs_unsure": sum(1 for r in inputs if (r["organic"] or "unsure") == "unsure")},
        "by_category": sorted(({"category": k, "amount": round(v, 2)} for k, v in by_cat.items()), key=lambda x: -x["amount"]),
        "by_month": [{"month": k, **{kk: round(vv, 2) for kk, vv in v.items()}} for k, v in sorted(by_month.items())],
        "categories": CATEGORIES,
        "money": _cur.info(con),
        "suppliers": sorted({r["supplier"] for r in rows if r["supplier"]}),
    }


def _attrs(d: Dict[str, Any], base: str, old: Optional[Dict[str, Any]] = None, body: Optional[Dict[str, Any]] = None) -> str:
    a: Dict[str, Any] = {k: v for k, v in (old or {}).items() if k not in ("rate", "rate_to", "task")}
    if d.get("rate"):
        a.update(rate=d["rate"], rate_to=base)
    if d.get("task"):
        a["task"] = d["task"]
    for k, v in dict((body or {}).get("attrs") or {}, **{k: (body or {})[k] for k in ("area_uid", "crop") if k in (body or {})}).items():
        if v in (None, "", False):
            a.pop(k, None)
        else:
            a[k] = v
    return json.dumps(a)


def add(con: sqlite3.Connection, body: Dict[str, Any], fetch: Optional[_cur.Fetch] = None) -> Dict[str, Any]:
    base = _cur.settings(con)["base"]
    uid, now = str(body.get("uid") or _ids.uuid4()), _now()
    if body.get("uid"):
        if not re.match(r"^[A-Za-z0-9_-]{8,64}$", uid):
            raise ValueError("an expense's id is letters, numbers, - and _")
        if con.execute("SELECT 1 FROM expenses WHERE uid=?", (uid,)).fetchone():   # sent again by a phone
            r = _one(con, uid)
            if r is None:
                con.row_factory = None
                raise ValueError("this expense was removed on the computer")
            out = _row(con, r, base)
            con.row_factory = None
            return out
    d = _clean({"currency": base, **body})
    con.execute("INSERT INTO expenses (uid, created_at, updated_at, day, kind, amount, currency, category, supplier, what, "
                "quantity, unit, invoice_no, organic, notes, attrs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid, now, now, d["day"], d["kind"], d["amount"], d["currency"], d["category"], d["supplier"], d["what"],
                 d["quantity"], d["unit"], d["invoice_no"], d.get("organic") or None, d["notes"], _attrs(d, base, None, body)))
    con.commit()
    _cur.ensure(con, fetch)
    out = _row(con, _one(con, uid), base)
    con.row_factory = None
    return out


def update(con: sqlite3.Connection, uid: str, body: Dict[str, Any], fetch: Optional[_cur.Fetch] = None) -> Dict[str, Any]:
    r = _one(con, uid)
    if not r:
        raise KeyError(uid)
    base = _cur.settings(con)["base"]
    old = {k: r[k] for k in FIELDS}
    a = json.loads(r["attrs"] or "{}")
    old["rate"] = a.get("rate") if a.get("rate_to") == base else None
    old["task"] = a.get("task")
    d = _clean(body, old)
    con.execute("UPDATE expenses SET updated_at=?, day=?, kind=?, amount=?, currency=?, category=?, supplier=?, what=?, "
                "quantity=?, unit=?, invoice_no=?, organic=?, notes=?, attrs=? WHERE uid=?",
                (_now(), d["day"], d["kind"], d["amount"], d["currency"], d["category"], d["supplier"], d["what"],
                 d["quantity"], d["unit"], d["invoice_no"], d.get("organic") or None, d["notes"], _attrs(d, base, a, body), uid))
    con.commit()
    _cur.ensure(con, fetch)
    out = _row(con, _one(con, uid), base)
    con.row_factory = None
    return out


def remove(con: sqlite3.Connection, uid: str) -> Dict[str, Any]:
    """Marked deleted, never wiped: records kept for a certifier should leave a trace."""
    now = _now()
    n = con.execute("UPDATE expenses SET deleted_at=?, updated_at=? WHERE uid=? AND deleted_at IS NULL", (now, now, uid)).rowcount
    con.commit()
    if not n:
        raise KeyError(uid)
    return {"deleted": uid}


def add_receipt(con: sqlite3.Connection, media_dir: str, uid: str, name: str, data: bytes) -> Dict[str, Any]:
    """A bill or receipt for one line: stored in the farm's media folder, listed in `media`."""
    if not _one(con, uid):
        con.row_factory = None
        raise KeyError(uid)
    con.row_factory = None
    ext = (name.rsplit(".", 1)[-1] if "." in name else "").lower()
    if ext not in RECEIPT_EXT:
        raise ValueError("a receipt is a photo (jpg, png, heic, webp) or a PDF")
    if not data:
        raise ValueError("the file is empty")
    if ext == "pdf" and not data.startswith(b"%PDF"):
        raise ValueError("that is not a PDF")
    sha = hashlib.sha256(data).hexdigest()
    again = con.execute("SELECT uid, path, kind, caption FROM media WHERE event_uid=? AND sha256=? AND deleted_at IS NULL",
                        (uid, sha)).fetchone()
    if again:   # the same file sent again (a phone that never heard the first answer): kept once
        return {"uid": again[0], "name": again[1], "kind": again[2], "caption": again[3]}
    muid, now = str(_ids.uuid4()), _now()
    fname = "%s.%s" % (muid, ext)
    os.makedirs(media_dir, exist_ok=True)
    dest = os.path.join(media_dir, fname)
    with open(dest + ".part", "wb") as f:
        f.write(data)
    os.replace(dest + ".part", dest)
    caption = re.sub(r"[^\w .,()-]", "", os.path.basename(name))[:120] or None
    con.execute("INSERT INTO media (uid, created_at, updated_at, event_uid, kind, path, sha256, caption, taken_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (muid, now, now, uid, RECEIPT_EXT[ext], fname, sha, caption, now))
    con.commit()
    return {"uid": muid, "name": fname, "kind": RECEIPT_EXT[ext], "caption": caption}


def remove_receipt(con: sqlite3.Connection, muid: str) -> Dict[str, Any]:
    now = _now()
    n = con.execute("UPDATE media SET deleted_at=?, updated_at=? WHERE uid=? AND deleted_at IS NULL AND event_uid IN "
                    "(SELECT uid FROM expenses)", (now, now, muid)).rowcount
    con.commit()
    if not n:
        raise KeyError(muid)
    return {"deleted": muid}


# ------------------------------------------------------------------ the books feed Nature's invoice
FACT_KEYS = ("acres", "sprays", "skip", "crop", "handDays", "seedlings", "survey", "upkeep")
# Starter values until the farm's own records, bills or typed numbers replace them. The survey (a naturalist's summer
# and winter bird counts) and sapling figures follow Sneha Thapliyal's review (Dec 2026).
STARTER = {"acres": 2, "sprays": 6, "skip": 2, "crop": 6, "handDays": 10, "seedlings": 40, "survey": 50000, "upkeep": 50,
           "chem": 1500, "labour": 600, "rat": 300, "harvest": 80000, "wage": 500, "sapling": 200}
RUPEES = ("survey", "upkeep", "chem", "labour", "rat", "harvest", "wage", "sapling")    # prices, not counts


def starter(con: sqlite3.Connection) -> Dict[str, float]:
    """The starter values. Their prices are India's, in rupees: for a farm that counts in other money they say nothing
    (80,000 dollars an acre), so there they start at 0 until the farmer or the bills give one."""
    return STARTER if _cur.settings(con)["base"] == "INR" else {k: 0 if k in RUPEES else v for k, v in STARTER.items()}
SELF_SOWN = re.compile(r"self[- ]?sown|volunteer|came up (by )?(it|them)sel(f|ves)|on its own|wildling|natural(ly)? (regen|seeded)|bird[- ]sown|sown by birds", re.I)
SPRAY = re.compile(r"spray|pesticide|insecticide|fungicide|herbicide|weedicide", re.I)


def records(con: sqlite3.Connection, today: str) -> Dict[str, Any]:
    """Nature's invoice numbers the farm's own records give, so they need no guessing: the land from the land records,
    young trees recorded as come up by themselves, the main crop picked, and the sprays written down, all in the last
    12 months. Each says where it came from."""
    from . import water as _water
    first = (dt.date.fromisoformat(today) - dt.timedelta(days=365)).isoformat()
    out: Dict[str, Any] = {}
    ha, ha_from = _water.land_ha(con)
    if ha:
        out["acres"] = {"value": round(ha * 2.47105, 2), "how": "%s ha, from %s" % (round(ha, 2), ha_from)}
    sown = 0
    for src, notes, attrs, n in con.execute(
            "SELECT source, notes, attrs, COALESCE(count, 1) FROM plantings WHERE deleted_at IS NULL "
            "AND substr(COALESCE(planted_on, created_at), 1, 10) BETWEEN ? AND ?", (first, today)):
        a = json.loads(attrs or "{}")
        if a.get("self_sown") or SELF_SOWN.search(" ".join(x or "" for x in (src, notes))):
            sown += n
    if sown:
        out["seedlings"] = {"value": sown, "how": "%d young %s recorded as come up by %s in the last 12 months" % (
            sown, "tree" if sown == 1 else "trees", "itself" if sown == 1 else "themselves")}
    crops: Dict[str, float] = {}
    for crop, kg in con.execute("SELECT crop, sum(weight_kg) FROM harvest_lots WHERE deleted_at IS NULL AND crop IS NOT NULL "
                                "AND day BETWEEN ? AND ? GROUP BY lower(crop)", (first, today)):
        crops[crop.strip()] = kg or 0
    if crops:
        main = max(crops, key=lambda k: crops[k])
        out["crop_name"] = {"value": main, "how": "the biggest crop picked in the last 12 months (%s kg)" % round(crops[main], 1)}
    n = sum(1 for (t,) in con.execute(
        "SELECT COALESCE(notes, '') || ' ' || COALESCE(attrs, '') FROM events WHERE deleted_at IS NULL "
        "AND kind='input_applied' AND substr(at, 1, 10) BETWEEN ? AND ?", (first, today)) if SPRAY.search(t))
    out["sprays_done"] = {"value": n, "how": "sprays written down in the last 12 months"}
    return out
RAT = re.compile(r"\b(rat|rats|mouse|mice|rodent|trap|traps|bait|poison)\b", re.I)
SAPLING = re.compile(r"\b(sapling|saplings|seedling|seedlings|plant|plants|cutting|cuttings|grafts?)\b", re.I)
DAYS = re.compile(r"^(day|days|man-?days?|person-?days?|worker-?days?)$", re.I)


def _facts(con: sqlite3.Connection) -> Dict[str, Any]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='farm_numbers'").fetchone()
    return json.loads(r[0]) if r else {}


def farm_costs(con: sqlite3.Connection, today: Optional[str] = None) -> Dict[str, Any]:
    """The numbers Nature's invoice prices work with, from the farm's own bills over the last 12 months where there are
    any (in the base currency), else the farmer's starter values. Each says where it came from."""
    today = today or dt.date.today().isoformat()
    first = (dt.date.fromisoformat(today) - dt.timedelta(days=365)).isoformat()
    start = starter(con)
    # a rupee starter value an older app saved along with another number is still only the starter
    # (one the farmer typed, the same by chance, is theirs: sync._set_farm_numbers keeps which were typed)
    r = con.execute("SELECT value FROM farm_meta WHERE key='farm_numbers_typed'").fetchone()
    typed = set(json.loads(r[0])) if r else set()
    saved = {k: v for k, v in _facts(con).items() if k in typed or not (k in RUPEES and v == STARTER[k] and start[k] == 0)}
    facts = {k: saved.get(k, start[k]) for k in FACT_KEYS}
    rec = records(con, today)
    # what the records give wins over a typed or starter guess
    for k in ("acres", "seedlings"):
        if k in rec:
            facts[k] = rec[k]["value"]
    acres = max(0.01, float(facts["acres"] or 0.01))
    sprays = max(1, int(facts["sprays"] or 1))
    ls = [l for l in bills(con, first, today) if l["amount_base"] is not None]
    exp = [l for l in ls if l["kind"] == "expense"]
    text = lambda l: " ".join(x or "" for x in (l["what"], l["notes"], l["supplier"]))  # noqa: E731
    rat = [l for l in exp if l["task"] == "rat control" or (l["category"] == "Pest control" and RAT.search(text(l)))]
    rat_ids = {l["uid"] for l in rat}
    chem = [l for l in exp if l["uid"] not in rat_ids and (l["task"] == "spray" and l["category"] != "Labour"
                                                           or l["category"] in ("Organic sprays", "Pest control"))]
    lab = [l for l in exp if l["category"] == "Labour" and l["task"] == "spray"]
    wage = [l for l in exp if l["category"] == "Labour" and l["quantity"] and DAYS.match((l["unit"] or "").strip())]
    sap = [l for l in exp if l["category"] == "Seeds and plants" and l["quantity"] and SAPLING.search(text(l) + " " + (l["unit"] or ""))]
    sold = [l for l in ls if l["kind"] == "sale"]
    tot = lambda xs: sum(l["amount_base"] for l in xs)  # noqa: E731

    def one(key: str, xs: List[Dict[str, Any]], value: Optional[float], how: str) -> Dict[str, Any]:
        if xs and value is not None:
            return {"value": round(value, 2), "bills": len(xs), "from": "books", "how": how}
        return {"value": saved.get(key, start[key]), "bills": 0, "from": "starter" if key not in saved else "typed",
                "how": how}

    costs = {
        "chem": one("chem", chem, tot(chem) / (acres * sprays) if chem else None,
                    "sprays, pest control and spray inputs ÷ acres ÷ sprays a season"),
        "labour": one("labour", lab, tot(lab) / (acres * sprays) if lab else None,
                      "labour bills marked 'spray' ÷ acres ÷ sprays a season"),
        "rat": one("rat", rat, tot(rat) / acres if rat else None, "traps, bait and rat-control labour ÷ acres"),
        "harvest": one("harvest", sold, tot(sold) / acres if sold else None, "all produce sold ÷ acres"),
        "wage": one("wage", wage, tot(wage) / sum(l["quantity"] for l in wage) if wage else None,
                    "labour bills counted in days: amount ÷ days"),
        "sapling": one("sapling", sap, tot(sap) / sum(l["quantity"] for l in sap) if sap else None,
                       "saplings and seedlings bought: amount ÷ how many"),
    }
    return {"facts": facts, "costs": costs, "records": rec, "typed": sorted(k for k in saved if k in FACT_KEYS),
            "first": first, "last": today, "starter": start,
            "numbers": {**facts, **{k: v["value"] for k, v in costs.items()}}}


_FORMULA = re.compile(r"^[=+\-@\t\r]")
_NUMBER = re.compile(r"^[-+]?\d[\d.,]*( [A-Z]{3})?$")


def _cell(v: Any) -> Any:
    """Words that a spreadsheet would run as a formula (=, +, -, @ first; a supplier's name typed on any phone) are
    kept as words; numbers stay numbers."""
    return "'" + v if isinstance(v, str) and _FORMULA.match(v) and not _NUMBER.match(v) else v


def csv_text(con: sqlite3.Connection, first: str = "", last: str = "9999") -> str:
    """The same lines as a spreadsheet, for a certifier or an accountant."""
    import csv
    import io
    buf = io.StringIO()
    out = csv.writer(buf)

    class _Safe:
        def writerow(self, row: List[Any]) -> None:
            out.writerow([_cell(v) for v in row])
    w = _Safe()
    w.writerow(["Date", "Money", "Category", "What", "Quantity", "Unit", "Supplier or buyer", "Bill number", "Amount",
                "Currency", "In base currency", "Organic status", "Receipts", "Question", "Notes"])
    base = _cur.settings(con)["base"]
    for r in reversed(lines(con, first, last)["lines"]):
        w.writerow([r["day"], "spent" if r["kind"] == "expense" else "sold", r["category"] or "", r["what"] or "",
                    "" if r["quantity"] is None else r["quantity"], r["unit"] or "", r["supplier"] or "", r["invoice_no"] or "",
                    "%.2f" % r["amount"], r["currency"], "" if r["amount_base"] is None else "%.2f %s" % (r["amount_base"], base), (r["organic"] or "").replace("_", " "),
                    "; ".join(x["name"] for x in r["receipts"]),
                    ("%s: %s" % (r["flag"]["word"], r["flag"]["what"])) if r["flag"] else "", r["notes"] or ""])
    return buf.getvalue()


__all__ = ["lines", "add", "update", "remove", "add_receipt", "remove_receipt", "csv_text", "CATEGORIES"]
