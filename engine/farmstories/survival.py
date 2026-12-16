"""How the farm's plants fare over the years: survival and trends, for the Survival report.

A plant that dies or is taken out stays in the farm file with its story (its status says "dead" or "removed", and
the day it ended), so it still counts here: planted, then lost, on a day, for a reason. Only plants deleted as a
mistake (`deleted_at`) and planned ones are left out, and threatened species, as on every report. A row's `count`
is how many plants it stands for (a row of 20 banana suckers counts 20).

How a plant was lost:
- "died": marked dead, or it has a "died" moment (a dead plant later taken out still died);
- "not found": checked on the ground and not there (carried over from an older record);
- "taken out": taken out while living (moved, cleared, thinned).
"""
from __future__ import annotations

import datetime as dt
import sqlite3
from typing import Any, Dict, List, Optional

from .plants import GONE_REASON

MILESTONES = (1, 2, 3, 5)  # survival this many years after planting
NO_REASON = "No reason written"


def _day(v: Any) -> Optional[dt.date]:
    try:
        return dt.date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _plus_years(d: dt.date, n: int) -> dt.date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 February
        return d.replace(year=d.year + n, day=28)


def _pct(part: float, whole: float) -> Optional[float]:
    return round(100.0 * part / whole, 1) if whole else None


def records(con: sqlite3.Connection, kind: Optional[str] = None, area: Optional[str] = None,
            today: Optional[dt.date] = None) -> List[Dict[str, Any]]:
    """One record per plant row: what it is, where, how many, when planted and, if lost, when, how and why."""
    today = today or dt.date.today()
    out = []
    for r in con.execute(
            "SELECT p.uid, COALESCE(sp.common_name, sp.scientific_name, p.label, 'Plant') AS kind, sp.canopy_layer, "
            "a.name, p.source, COALESCE(p.count, 1), p.status, p.planted_on, p.created_at, p.ended_on, p.end_reason, "
            # its death, unless it was put right afterwards (marked died by mistake, then living again)
            "(SELECT min(substr(e.at, 1, 10)) FROM events e WHERE e.subject_type='planting' AND e.subject_uid=p.uid "
            "  AND e.kind='died' AND e.deleted_at IS NULL AND NOT EXISTS (SELECT 1 FROM events c "
            "  WHERE c.subject_type='planting' AND c.subject_uid=p.uid AND c.kind='changed' AND c.deleted_at IS NULL "
            "  AND json_extract(c.attrs, '$.changes.status[1]') IN ('alive', 'planned') "
            "  AND (c.created_at > e.created_at OR (c.created_at = e.created_at AND c.fid > e.fid)))), p.updated_at "
            "FROM plantings p LEFT JOIN species sp ON sp.uid=p.species_uid LEFT JOIN areas a ON a.uid=p.area_uid "
            "WHERE p.deleted_at IS NULL AND COALESCE(sp.sensitive, 0)=0 AND p.status IN ('alive', 'dead', 'removed')"):
        uid, k, layer, where, source, n, status, planted_on, created, ended_on, reason, died_on, updated = r
        if (kind and k != kind) or (area and where != area):
            continue
        planted = _day(planted_on)
        start = planted or _day(created) or today
        how = None
        lost_on = None
        if status in ("dead", "removed"):
            how = "died" if status == "dead" or died_on else "not found" if reason == GONE_REASON else "taken out"
            # a dead plant's own day is the one on its card (it can be put right); one taken out later died before that
            lost_on = (_day(died_on) if how == "died" and status != "dead" else None) or _day(ended_on) or _day(died_on) or _day(updated) \
                or today
        out.append({"uid": uid, "kind": k, "layer": layer, "area": where, "source": (source or "").strip() or None,
                    "n": max(int(n or 1), 1), "planted": planted, "start": start, "how": how, "lost_on": lost_on,
                    "reason": (reason or "").strip() or None})
    return out


def _group(rs: List[Dict[str, Any]], today: dt.date) -> Dict[str, Any]:
    planted = sum(r["n"] for r in rs)
    growing = sum(r["n"] for r in rs if not r["how"])
    died = sum(r["n"] for r in rs if r["how"] == "died")
    out = sum(r["n"] for r in rs if r["how"] in ("taken out", "not found"))
    # first-year survival: of the plants planted at least a year ago, how many lived a year
    old = [r for r in rs if r["planted"] and _plus_years(r["planted"], 1) <= today]
    lived = sum(r["n"] for r in old if not r["how"] or r["lost_on"] >= _plus_years(r["planted"], 1))
    spans = [((r["lost_on"] - r["planted"]).days / 365.25, r["n"]) for r in rs if r["how"] and r["planted"]]
    return {"planted": planted, "growing": growing, "died": died, "taken_out": out,
            "survival": _pct(growing, planted), "first_year": _pct(lived, sum(r["n"] for r in old)),
            "lost_after_years": round(sum(y * n for y, n in spans) / sum(n for _, n in spans), 1) if spans else None,
            "lost_last_year": sum(r["n"] for r in rs if r["how"] and (today - r["lost_on"]).days < 365)}


def _by(rs: List[Dict[str, Any]], key: str, today: dt.date, blank: str) -> List[Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rs:
        groups.setdefault(r[key] or blank, []).append(r)
    rows = [dict(_group(v, today), name=k) for k, v in groups.items()]
    return sorted(rows, key=lambda x: (-x["planted"], x["name"]))


def report(con: sqlite3.Connection, kind: Optional[str] = None, area: Optional[str] = None,
           today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Survival and trends for every plant, or one kind, or one place."""
    today = today or dt.date.today()
    every = records(con, today=today)
    rs = [r for r in every if (not kind or r["kind"] == kind) and (not area or r["area"] == area)]
    lost = [r for r in rs if r["how"]]

    # Each year: planted, lost and growing at its end (this year: growing now).
    years = []
    if rs:
        for y in range(min(r["start"].year for r in rs), today.year + 1):
            end = min(dt.date(y, 12, 31), today)
            years.append({
                "year": y,
                "planted": sum(r["n"] for r in rs if r["start"].year == y),
                "died": sum(r["n"] for r in lost if r["lost_on"].year == y and r["how"] == "died"),
                "taken_out": sum(r["n"] for r in lost if r["lost_on"].year == y and r["how"] != "died"),
                "growing": sum(r["n"] for r in rs if r["start"] <= end and not (r["how"] and r["lost_on"] <= end)),
            })

    # By the year they were planted: how many lived 1, 2, 3 and 5 years (only once that many years have passed).
    cohorts = []
    for y in sorted({r["planted"].year for r in rs if r["planted"]}):
        c = [r for r in rs if r["planted"] and r["planted"].year == y]
        row: Dict[str, Any] = {"year": y, "planted": sum(r["n"] for r in c),
                               "growing": sum(r["n"] for r in c if not r["how"])}
        for m in MILESTONES:
            due = [r for r in c if _plus_years(r["planted"], m) <= today]
            ok = sum(r["n"] for r in due if not r["how"] or r["lost_on"] >= _plus_years(r["planted"], m))
            row["after_%d" % m] = _pct(ok, sum(r["n"] for r in due)) if len(due) == len(c) else None
        row["survival"] = _pct(row["growing"], row["planted"])
        cohorts.append(row)

    reasons: Dict[tuple, int] = {}
    for r in lost:
        key = (r["how"], r["reason"] if r["how"] != "not found" else "Not found on the ground")
        reasons[key] = reasons.get(key, 0) + r["n"]
    months = [0] * 12
    for r in lost:
        if r["how"] == "died":
            months[r["lost_on"].month - 1] += r["n"]

    return {
        "today": today.isoformat(), "kind": kind, "area": area,
        "kinds": sorted({r["kind"] for r in every}), "areas": sorted({r["area"] for r in every if r["area"]}),
        "totals": dict(_group(rs, today), not_found=sum(r["n"] for r in lost if r["how"] == "not found"),
                       undated=sum(r["n"] for r in rs if not r["planted"])),
        "years": years, "cohorts": cohorts, "milestones": list(MILESTONES),
        "by_kind": _by(rs, "kind", today, "Plant"), "by_area": _by(rs, "area", today, "Not in an area"),
        "by_source": _by(rs, "source", today, "Not written down"), "by_layer": _by(rs, "layer", today, "Not set"),
        "reasons": sorted(({"how": h, "reason": w or NO_REASON, "count": n} for (h, w), n in reasons.items()),
                          key=lambda x: (-x["count"], x["how"], x["reason"])),
        "died_by_month": months,
    }
