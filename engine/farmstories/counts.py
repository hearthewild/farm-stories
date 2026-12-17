"""One rule for each number the farm shows, so every page and report gives the same answer.

- Living plants: the plant rows that are alive and not deleted, each counting its `count` (a row of 5 silver oaks
  is 5 plants). Threatened kinds are left out, as everywhere the app shows plants.
- Planted in a year: the same rows by their planting day (`planted_on`), living or not, each counting its `count`;
  planned rows and rows deleted as a mistake never count. "Still growing" is those rows that are alive today.
  Planting moments (events) are not counted: one plant can have several of them.
- Kinds of plant: different scientific names (lower case), or the kind's own record when it has none, so one kind
  entered twice under two common names counts once.
- Events of a plant deleted as a mistake never count anywhere (`live_event_sql`).
- Days: the farm's own calendar day (India, +05:30, unless the farm file says another time zone). Times kept in UTC
  ("...Z") are moved to that day before they are counted.
"""
from __future__ import annotations

import datetime as dt
import re
import sqlite3
from collections import Counter
from functools import lru_cache
from typing import Any, Dict, Optional

DEFAULT_TZ_MIN = 330          # India Standard Time, +05:30
TZ_KEYS = ("timezone", "time_zone", "tz", "utc_offset")


# ------------------------------------------------------------------ the farm's own day
def tz_minutes(con: Optional[sqlite3.Connection] = None) -> int:
    """Minutes the farm's clock is ahead of UTC: a time zone kept in the farm file ("+05:30" or "Asia/Kolkata"),
    else India's."""
    if con is not None:
        try:
            for k in TZ_KEYS:
                r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
                if r and r[0]:
                    m = _parse_tz(str(r[0]).strip().strip('"'))
                    if m is not None:
                        return m
        except sqlite3.OperationalError:
            pass
    return DEFAULT_TZ_MIN


def _parse_tz(v: str) -> Optional[int]:
    m = re.match(r"^(?:UTC|GMT)?\s*([+-])(\d{1,2}):?(\d{2})?$", v)
    if m:
        return (1 if m.group(1) == "+" else -1) * (int(m.group(2)) * 60 + int(m.group(3) or 0))
    try:
        from zoneinfo import ZoneInfo
        off = dt.datetime.now(ZoneInfo(v)).utcoffset()
        return int(off.total_seconds() // 60) if off is not None else None
    except Exception:  # noqa: BLE001 - an unknown name: fall back to India
        return None


_clock_is_farms = False


def use_farm_clock(con: sqlite3.Connection, again: bool = False) -> None:
    """This program's own clock shows the farm's time from here on, so "today" is the farm's day everywhere. A server's
    clock is usually UTC: until 5:30 in the morning it would still be yesterday in India. On Windows, which can't be
    told, it stays the computer's own. `again`: the farm's zone was changed; only in a program that has its clock."""
    import os
    import time
    global _clock_is_farms
    if not hasattr(time, "tzset") or (again and not _clock_is_farms):
        return
    name = ""
    for k in TZ_KEYS:
        r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
        if r and r[0]:
            name = str(r[0]).strip().strip('"')
            break
    if not name and time.strftime("%z") != "+0000":
        return                   # no zone was ever said: the farmer's own computer knows better than a guess
    if not (re.fullmatch(r"[A-Za-z]+(/[A-Za-z0-9_+-]+)+", name) and os.path.exists("/usr/share/zoneinfo/" + name)):
        m = tz_minutes(con)      # as TZ wants it: its sign is the other way round
        name = "<%s>%s%02d:%02d" % (offset_text(con).replace(":", ""), "-" if m >= 0 else "+", abs(m) // 60, abs(m) % 60)
    os.environ["TZ"] = name
    time.tzset()
    _clock_is_farms = True


def farm_tz(con: Optional[sqlite3.Connection] = None) -> dt.timezone:
    return dt.timezone(dt.timedelta(minutes=tz_minutes(con)))


def offset_text(con: Optional[sqlite3.Connection] = None) -> str:
    """The farm clock's offset as a time carries it: '+05:30', '-04:00'."""
    m = tz_minutes(con)
    return "%s%02d:%02d" % ("+" if m >= 0 else "-", abs(m) // 60, abs(m) % 60)


def today(con: Optional[sqlite3.Connection] = None, now: Optional[dt.datetime] = None) -> dt.date:
    """The farm's date now (not the UTC date: in India that is still yesterday before 5:30 in the morning)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    return now.astimezone(farm_tz(con)).date()


def said_at(body: Dict[str, Any], after: Optional[str] = None) -> str:
    """When a change was made, as the phone or computer that made it says (`made_at`): it may have waited days for the
    farm to answer. Now, when it doesn't say, or says a time still to come or before `after`."""
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    try:
        t = dt.datetime.fromisoformat(str(body.get("made_at") or "").replace("Z", "+00:00"))
        first = dt.datetime.fromisoformat(str(after).replace("Z", "+00:00")) if after else None
        if t.tzinfo and t <= now and (first is None or first.tzinfo is None or t >= first.replace(microsecond=0)):
            now = t.astimezone(dt.timezone.utc).replace(microsecond=0)
    except ValueError:
        pass
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


@lru_cache(maxsize=8192)         # from its two words alone, never the clock; a day's records share a handful of times
def local_day(at: Optional[str], minutes: int = DEFAULT_TZ_MIN) -> Optional[str]:
    """The farm's calendar day of a stored time: '2026-12-01T20:00:00Z' -> '2026-12-02' in India. A bare day, or a
    time with no zone, is already the farm's."""
    if not at:
        return None
    s = str(at)
    if len(s) <= 10 or not (s.endswith("Z") or re.search(r"[+-]\d{2}:?\d{2}$", s[10:])):
        return s[:10]
    try:
        t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return s[:10]
    return (t.astimezone(dt.timezone.utc) + dt.timedelta(minutes=minutes)).date().isoformat()


def local_day_sql(col: str, minutes: int = DEFAULT_TZ_MIN) -> str:
    """The same in SQL. SQLite turns a time with a zone into UTC first, then the farm's offset is added."""
    return ("(CASE WHEN length(%s) <= 10 OR NOT (%s LIKE '%%Z' OR substr(%s, 20) LIKE '%%+__:__' "
            "OR substr(%s, 20) LIKE '%%-__:__') THEN substr(%s, 1, 10) ELSE date(%s, '%+d minutes') END)"
            % (col, col, col, col, col, col, minutes))


def next_day(d: str) -> str:
    return (dt.date.fromisoformat(d[:10]) + dt.timedelta(days=1)).isoformat()


# ------------------------------------------------------------------ plants
def live_event_sql(alias: str = "e") -> str:
    """An event that is not deleted, and not of a plant deleted as a mistake."""
    return ("%s.deleted_at IS NULL AND NOT (%s.subject_type = 'planting' AND EXISTS (SELECT 1 FROM plantings dp "
            "WHERE dp.uid = %s.subject_uid AND dp.deleted_at IS NOT NULL))" % (alias, alias, alias))


KIND_KEY_SQL = "COALESCE(lower(NULLIF(trim(sp.scientific_name), '')), sp.uid, 'label:' || lower(COALESCE(p.label, '')))"
HIDE_SQL = "COALESCE(sp.sensitive, 0) = 0"


def living_plants(con: sqlite3.Connection, include_sensitive: bool = False) -> int:
    """Plants alive today: every living, non-deleted row with its count."""
    return int(con.execute(
        "SELECT COALESCE(sum(COALESCE(p.count, 1)), 0) FROM plantings p LEFT JOIN species sp ON sp.uid = p.species_uid "
        "WHERE p.status = 'alive' AND p.deleted_at IS NULL" + ("" if include_sensitive else " AND " + HIDE_SQL)
    ).fetchone()[0])


def plant_kinds(con: sqlite3.Connection, include_sensitive: bool = False, woody: Optional[set] = None) -> int:
    """Kinds of plant growing: different scientific names (or kind records without one) among the living rows."""
    rows = con.execute(
        "SELECT DISTINCT %s, lower(COALESCE(sp.growth_form, '')) FROM plantings p LEFT JOIN species sp "
        "ON sp.uid = p.species_uid WHERE p.status = 'alive' AND p.deleted_at IS NULL%s"
        % (KIND_KEY_SQL, "" if include_sensitive else " AND " + HIDE_SQL)).fetchall()
    return len({k for k, form in rows if woody is None or form in woody})


def kind_name_sql() -> str:
    return "COALESCE(sp.common_name, sp.scientific_name, p.label, 'Plant')"


def planted_by_year(con: sqlite3.Connection, include_sensitive: bool = False) -> Dict[int, Dict[str, Any]]:
    """Each year's planting: {year: {"planted": plants, "growing": of them alive today, "kinds": Counter(name)}}.
    From the plant rows' planting day; planned and deleted rows are left out."""
    out: Dict[int, Dict[str, Any]] = {}
    for y, name, status, n in con.execute(
            "SELECT substr(p.planted_on, 1, 4), %s, p.status, COALESCE(p.count, 1) FROM plantings p "
            "LEFT JOIN species sp ON sp.uid = p.species_uid WHERE p.deleted_at IS NULL AND p.status != 'planned' "
            "AND p.planted_on IS NOT NULL%s" % (kind_name_sql(), "" if include_sensitive else " AND " + HIDE_SQL)):
        if not (y and y.isdigit()):
            continue
        d = out.setdefault(int(y), {"planted": 0, "growing": 0, "kinds": Counter()})
        d["planted"] += int(n or 1)
        d["growing"] += int(n or 1) if status == "alive" else 0
        d["kinds"][name] += int(n or 1)
    return out


def planted_between(con: sqlite3.Connection, first: str, until: str, include_sensitive: bool = False) -> Dict[str, int]:
    """Plants put in from first up to (not including) until, by kind, most first."""
    out: Dict[str, int] = {}
    for name, n in con.execute(
            "SELECT %s, sum(COALESCE(p.count, 1)) FROM plantings p LEFT JOIN species sp ON sp.uid = p.species_uid "
            "WHERE p.deleted_at IS NULL AND p.status != 'planned' AND p.planted_on >= ? AND p.planted_on < ?%s "
            "GROUP BY 1 ORDER BY 2 DESC, 1" % (kind_name_sql(), "" if include_sensitive else " AND " + HIDE_SQL),
            (first[:10], until[:10])):
        out[name] = int(n)
    return out
