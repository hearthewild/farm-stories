"""A farm that lives on the phone (Simple mode, docs/studies/SIMPLE-PHONE.md).

The phone keeps the same farm file as the computer: it makes it from `schema_sql()`, the SQL of an empty farm, written
into the phone app as `mobile/src/farm/schema.gen.ts` (`python -m farmstories phone-schema`). It writes the same
tables (workers, work_days, expenses, harvest_lots, journal) with the same rules as `book.py` and `expenses.py`, so a
computer opens a phone's farm like any other farm file.

`simple_totals()` are the numbers the phone works out for itself in TypeScript: money, wages and harvests, taken from
the engine's own pages. `mobile/tests/fixtures/simple-*.json` hold a small farm's records and these answers; both the
engine's tests and the phone's must give the same answers from the same records.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from typing import Any, Dict, List

from . import book as _book
from . import gpkg as _gpkg
from . import expenses as _ex
from . import farmwork as _fw
from . import newfarm

# farm_meta keys that belong to one farm: the phone writes its own
OWN_KEYS = ("farm_name", "created_at", "created_by_device", "timezone")


def schema_sql() -> str:
    """The SQL that makes an empty farm file, without the farm's own name, day and time zone. Foreign keys are off,
    as the engine has them: the dump makes tables in name order, before the ones they point at."""
    d = tempfile.mkdtemp()
    try:
        path = newfarm.new_farm(os.path.join(d, "empty.gpkg"), "Empty", "Asia/Kolkata")["path"]
        con = sqlite3.connect(path)
        try:
            app_id = con.execute("PRAGMA application_id").fetchone()[0]
            version = con.execute("PRAGMA user_version").fetchone()[0]
            lines = ["PRAGMA foreign_keys=OFF;", "PRAGMA application_id=%d;" % app_id, "PRAGMA user_version=%d;" % version]
            for line in con.iterdump():
                if line in ("BEGIN TRANSACTION;", "COMMIT;"):
                    continue
                if line.startswith('INSERT INTO "farm_meta"') and any("('%s'," % k in line for k in OWN_KEYS):
                    continue
                if line.startswith('INSERT INTO "gpkg_contents"'):     # the day it was made: the phone's own
                    line = re.sub(r"'\d{4}-\d\d-\d\dT[\d:.]+Z'", "'2000-01-01T00:00:00.000Z'", line, count=1)
                lines.append(line)
        finally:
            con.close()
        return "\n".join(lines) + "\n"
    finally:
        for f in os.listdir(d):
            p = os.path.join(d, f)
            if os.path.isdir(p):
                os.rmdir(p)
            else:
                os.remove(p)
        os.rmdir(d)


def schema_ts() -> str:
    """schema_sql() as the phone app's TypeScript module."""
    return ("// Made by `python -m farmstories phone-schema`: the SQL of an empty farm file. Don't edit by hand.\n"
            "export const FARM_SQL = %s\n" % json.dumps(schema_sql(), ensure_ascii=False))


def simple_totals(con: sqlite3.Connection, first: str = "", last: str = "9999") -> Dict[str, Any]:
    """Money, wages and harvests between two days, as the phone shows them in Simple mode."""
    m = _ex.lines(con, first, last)
    lab = _fw.labour(con, first, last)
    h = _fw.harvests(con, first, last)
    return {
        "money": {"spent": m["totals"]["spent"], "sold": m["totals"]["sold"], "net": m["totals"]["net"],
                  "lines": m["totals"]["lines"], "by_category": m["by_category"], "by_month": m["by_month"]},
        "work": {"days": lab["totals"]["days"], "pay": lab["totals"]["register"], "unpaid": lab["totals"]["unpaid"],
                 "people": lab["totals"]["people"],
                 "by_person": [{k: p[k] for k in ("name", "days", "cost", "unpaid")} for p in lab["by_person"]],
                 "by_month": [{k: p[k] for k in ("name", "days", "cost", "unpaid")} for p in lab["by_month"]]},
        "harvest": {"kg": h["total_kg"], "lots": len(h["lots"]),
                    "by_crop": [{"crop": c["crop"], "kg": c["kg"]} for c in h["by_crop"]]},
    }


def apply(con: sqlite3.Connection, ops: List[Dict[str, Any]]) -> None:
    """Write a list of records the way the computer does (the shared test cases' `ops`)."""
    for o in ops:
        kind, body = o["op"], dict(o.get("body") or {})
        if kind == "expense":
            _ex.add(con, body, fetch=lambda *a: None)
        elif kind in ("workers", "work_days", "harvest_lots"):
            if o.get("update"):
                _book.update(con, kind, o["update"], body)
            elif o.get("remove"):
                _book.remove(con, kind, o["remove"])
            else:
                _book.add(con, kind, body, device="phone-test")
        else:
            raise ValueError("no such op: %s" % kind)


# ====================================================================== the phone and a computer, both ways
# The Simple records live on the phone and, once a computer is paired, on the computer too: each side sends the rows
# changed since it last looked, and the newer change of a row (updated_at) wins on both. Removed rows travel too
# (deleted_at), so a removal reaches the other side. The phone keeps every Simple record, so the farm carries on from
# the phone when a computer is switched off for good.
SIMPLE_TABLES = ("workers", "work_days", "harvest_lots", "expenses")
# Lite's plants (docs/studies/LITE-PLANTS.md): the kinds of plant, the plantings, the plots and places they are in, the
# plant points and each planting's notes (a death, a height, a note). Geometry travels as GeoJSON, never as bytes.
# For Lite's map the computer also sends its lines (fences, pipes) and other points (valves, tanks), to be looked at:
# a phone sends back only plant points and plant notes, and nothing else of those tables is taken from it.
PLANT_TABLES = ("species", "areas", "spots", "plantings", "events", "lines")
SEND_ONLY = {"events": "subject_type = 'planting'"}           # the weather's daily events stay the computer's
# Lite's map draws areas, lines and points as Advanced's does, so they all come; of the events only plant notes
TAKE = {"events": lambda r: r.get("subject_type") == "planting"}
TABLES = SIMPLE_TABLES + PLANT_TABLES


def _came(con: sqlite3.Connection) -> None:
    """When each row last came from a phone. A phone away from the farm sends what it wrote hours ago: another phone that
    has synced since would otherwise never be told of it, as the row's own stamp is older than its last look."""
    con.execute("CREATE TABLE IF NOT EXISTS phone_came (tbl TEXT NOT NULL, uid TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (tbl, uid))")
    # The stamps of phones whose clock is ahead. Their rows are kept here at the farm's own time instead, so the same row
    # sent again is known by its first stamp and never overwrites what was changed since.
    con.execute("CREATE TABLE IF NOT EXISTS phone_ahead (tbl TEXT NOT NULL, row TEXT NOT NULL, stamp TEXT NOT NULL, PRIMARY KEY (tbl, row, stamp))")


AHEAD = 5                      # seconds a stamp may be ahead of this computer before the clock it came from is wrong
MAX_BATCH = 64 * 1024 * 1024   # phones up to 0.9.10 send a big farm back in one piece: more than sync.MAX_JSON


def _now() -> str:
    import datetime as dt
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _later(stamp: Any, seconds: int) -> str:
    """A stamp some seconds on; one that can't be read as a time stays as it is."""
    import datetime as dt
    try:
        t = dt.datetime.fromisoformat(str(stamp or "").replace("Z", "+00:00"))
    except ValueError:
        return str(stamp or "")
    return (t.astimezone(dt.timezone.utc) + dt.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def restored_id(con: sqlite3.Connection) -> str:
    """Which restored backup this farm is ('' when none): a phone then sends again what the backup was too old for."""
    r = con.execute("SELECT value FROM farm_meta WHERE key='restored'").fetchone()
    try:
        return str(json.loads(r[0]).get("id") or "") if r and r[0] else ""
    except (ValueError, AttributeError):
        return ""


def changed_since(con: sqlite3.Connection, since: str = "") -> Dict[str, Any]:
    """Every Simple row (and Lite's plant rows) changed at or after `since` (a time stamp), table by table."""
    out: Dict[str, Any] = {}
    now = _now()
    if since > _later(now, AHEAD) and not since.startswith("9999"):   # 9999: a phone only asking if this farm shares
        since = ""   # a wrong clock's stamp, kept by an older phone: what is changed until then would never be sent
    stamp = since
    late = bool(con.execute("SELECT 1 FROM sqlite_master WHERE name='phone_came'").fetchone())
    if late and since:
        stamp = max(stamp, con.execute("SELECT COALESCE(MAX(at), '') FROM phone_came").fetchone()[0])
    for t in TABLES:
        cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % t) if r[1] != "fid"]
        if not cols:
            continue
        only = (" AND " + SEND_ONLY[t]) if t in SEND_ONLY else ""
        came = " OR uid IN (SELECT uid FROM phone_came WHERE tbl='%s' AND at >= ?)" % t if late else ""
        rows = con.execute('SELECT %s FROM "%s" WHERE (updated_at >= ?%s)%s ORDER BY updated_at' % (",".join('"%s"' % c for c in cols), t, came, only),
                           (since or "",) * (2 if late else 1)).fetchall()
        if rows:
            g = cols.index("geom") if "geom" in cols else -1
            out[t] = {"cols": cols, "rows": [[*r[:g], _gpkg.blob_to_geojson(r[g]), *r[g + 1:]] for r in rows] if g >= 0 else [tuple(r) for r in rows]}
            stamp = max(stamp, max(r[cols.index("updated_at")] for r in rows))
    if out:
        stamp = min(stamp, now)   # a row stamped by a clock ahead must not hide what is changed here until then
    return {"since": since, "stamp": stamp, "tables": out, "restored": restored_id(con), "plants": 2}   # plants: 1 shares Lite's plants, 2 also sends lines and points for its map


def take(con: sqlite3.Connection, got: Dict[str, Any]) -> Dict[str, int]:
    """Rows from the other side: new ones added, newer changes taken, older ones left. Nothing is wiped."""
    n = {"added": 0, "changed": 0, "kept": 0}
    _came(con)
    now = _now()
    ahead = _later(now, AHEAD)
    again = got.get("again") is True   # rows the phone had sent before: added where missing
    for t, data in (got.get("tables") or {}).items():
        if t not in TABLES or not isinstance(data, dict):
            continue
        mine = [r[1] for r in con.execute('PRAGMA table_info("%s")' % t) if r[1] != "fid"]
        cols = [c for c in (data.get("cols") or []) if c in mine]
        if "uid" not in cols or "updated_at" not in cols:
            continue
        idx = [data["cols"].index(c) for c in cols]
        for row in data.get("rows") or []:
            vals = [row[i] for i in idx]
            rec = dict(zip(cols, vals))
            if not isinstance(rec["uid"], str) or not _book.CLIENT_UID.match(rec["uid"]):
                continue
            if t in TAKE and not TAKE[t](rec):
                continue   # from a phone, of the events only plant notes come this way
            if "geom" in rec:
                try:
                    rec["geom"] = _gpkg.make_blob(_gpkg.geojson_to_wkb(rec["geom"])) if isinstance(rec["geom"], dict) else None
                except (KeyError, TypeError, ValueError, IndexError):
                    rec["geom"] = None
                vals = [rec[c] for c in cols]
            have = con.execute('SELECT updated_at FROM "%s" WHERE uid=?' % t, (rec["uid"],)).fetchone()
            stamp = str(rec["updated_at"] or "")
            if have and (stamp > ahead and again or con.execute(
                    "SELECT 1 FROM phone_ahead WHERE tbl=? AND row=? AND stamp=?", (t, rec["uid"], stamp)).fetchone()):
                n["kept"] += 1           # the same version as before: what was changed here since stands
                continue
            if stamp > ahead and not (have and stamp == have[0]):
                # the phone's clock is ahead: changed now, as far as anyone can tell
                con.execute("INSERT OR IGNORE INTO phone_ahead VALUES (?,?,?)", (t, rec["uid"], stamp))
                rec["updated_at"] = max(now, _later(have[0], 1)) if have else now
                vals = [rec[c] for c in cols]
            if not have:
                con.execute('INSERT INTO "%s" (%s) VALUES (%s)' % (t, ",".join('"%s"' % c for c in cols), ",".join("?" * len(cols))), vals)
                n["added"] += 1
            elif str(rec["updated_at"] or "") > str(have[0] or ""):
                sets = [c for c in cols if c != "uid"]
                con.execute('UPDATE "%s" SET %s WHERE uid=?' % (t, ",".join('"%s"=?' % c for c in sets)),
                            [rec[c] for c in sets] + [rec["uid"]])
                n["changed"] += 1
            else:
                n["kept"] += 1
                continue
            con.execute("INSERT OR REPLACE INTO phone_came VALUES (?,?,?)", (t, rec["uid"], now))
    con.commit()
    return n


def handle_get(sync: Any, h: Any, where: Any) -> bool:
    url = where if hasattr(where, "path") else None
    if not url or url.path != "/phone/farm":
        return False
    from urllib.parse import parse_qs
    since = (parse_qs(url.query).get("since") or [""])[0][:32]
    h._send(200, sync.read(changed_since, since))
    return True


def handle_post(sync: Any, h: Any, path: Any) -> bool:
    if path != "/phone/farm":
        return False
    body = h._json(MAX_BATCH)
    if body is None:
        return True
    try:
        h._send(200, sync.write(take, body))
    except (sqlite3.Error, ValueError, TypeError, IndexError) as ex:
        h._send(400, {"error": "these records could not be taken: %s" % ex})
    return True
