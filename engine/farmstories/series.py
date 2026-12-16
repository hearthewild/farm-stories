"""Every number the farm keeps, as a series over time, for dashboards and reports you build yourself.

Like WeeWX, where one table holds every reading and a graph only names a value, how to combine it and over what
(Belchertown's graphs.conf), every number here is a *series*: a key, a label, a unit and a way to read (time, value)
pairs between two moments. A card or a report block then names series, a period, a step and how to combine.

Two kinds of source:

- Readings, many a day: the weather station's archive (WeeWX's columns), solar inverters, linked sensors. Days are
  summed up in `series_days` (count, sum, min, max, last), like WeeWX's archive_day_* tables, so a year of them
  is read from 365 rows, not 100,000. The summary is brought up to date when it is asked for: only the days from the
  last one summed (which may have been part-done) onwards; if older readings were added since (an import of old
  inverter logs), the series is summed again from the start. It has no uid, so it is never part of the undo history,
  and the route writes it as a quiet write (a copy doesn't download the farm again because of it).
- Records, a few a day: money, wages, harvests, watering, planting, deaths, heights, tasks, notes, compost, soil and
  water tests, birds heard, NASA's daily rain. Read live: they are small.

A station reading closes its interval: the one at 00:00 belongs to the day before (station.py), so it is counted at
at - 1. Records on a day count at that day's local midnight. Steps are in the farm's time zone.

Routes: GET /series (what can be shown, with the farm's own names for filters) and GET /series/data?q=<json>
({"series": [{"key", "how"?, "filters"?}], "period" | "from"/"to", "step"?}).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from . import counts as _c

HOWS = ("sum", "avg", "min", "max", "count", "last", "distinct")
STEPS = ("hour", "day", "week", "month", "year", "all")
PERIODS = ("today", "7d", "30d", "90d", "this_month", "last_month", "this_year", "last_year", "12m", "5y", "all")
MAX_BUCKETS = 3000
_KEY = re.compile(r"^[a-z0-9_.:-]{1,120}$", re.I)

Point = Tuple[float, Any]


# ------------------------------------------------------------------ time
def _off(con: sqlite3.Connection) -> int:
    return _c.tz_minutes(con) * 60


def _day0(day: str, off: int) -> float:
    """A farm date's local midnight, as epoch seconds."""
    d = dt.date.fromisoformat(day[:10])
    return dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp() - off


def _local(t: float, off: int) -> dt.datetime:
    return dt.datetime.fromtimestamp(t + off, dt.timezone.utc).replace(tzinfo=None)


def _epoch(local: dt.datetime, off: int) -> float:
    return local.replace(tzinfo=dt.timezone.utc).timestamp() - off


def _bucket(t: float, step: str, off: int) -> dt.datetime:
    x = _local(t, off)
    if step == "hour":
        return x.replace(minute=0, second=0, microsecond=0)
    x = x.replace(hour=0, minute=0, second=0, microsecond=0)
    if step == "week":
        return x - dt.timedelta(days=x.weekday())
    if step == "month":
        return x.replace(day=1)
    if step == "year":
        return x.replace(month=1, day=1)
    return x


def _next(b: dt.datetime, step: str) -> dt.datetime:
    if step == "hour":
        return b + dt.timedelta(hours=1)
    if step == "day":
        return b + dt.timedelta(days=1)
    if step == "week":
        return b + dt.timedelta(days=7)
    if step == "month":
        return (b.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return b.replace(year=b.year + 1)


def _label(b: dt.datetime, step: str) -> str:
    return b.strftime("%Y-%m-%dT%H:00") if step == "hour" else b.strftime("%Y-%m-%d")


def period_range(con: sqlite3.Connection, period: str, today: Optional[dt.date] = None) -> Tuple[dt.date, dt.date]:
    """A named period as (first day, last day), both counted, in the farm's dates. "all" starts in 2000 and is
    narrowed to the data by `query`."""
    t = today or _c.today(con)
    if period == "today":
        return t, t
    m = re.fullmatch(r"(\d+)([dy])", period)
    if m and period in PERIODS:
        n = int(m.group(1))
        return (t - dt.timedelta(days=n - 1) if m.group(2) == "d" else _years_back(t, n) + dt.timedelta(days=1)), t
    if period == "this_month":
        return t.replace(day=1), t
    if period == "last_month":
        end = t.replace(day=1) - dt.timedelta(days=1)
        return end.replace(day=1), end
    if period == "this_year":
        return t.replace(month=1, day=1), t
    if period == "last_year":
        return dt.date(t.year - 1, 1, 1), dt.date(t.year - 1, 12, 31)
    if period == "12m":
        return _months_back(t, 11), t
    if period == "all":
        return dt.date(2000, 1, 1), t
    raise ValueError("a period is one of: %s, or from and to" % ", ".join(PERIODS))


def _years_back(t: dt.date, n: int) -> dt.date:
    try:
        return t.replace(year=t.year - n)
    except ValueError:                   # 29 February
        return t.replace(year=t.year - n, day=28)


def _months_back(t: dt.date, n: int) -> dt.date:
    y, m = t.year, t.month - n
    while m < 1:
        y, m = y - 1, m + 12
    return dt.date(y, m, 1)


def auto_step(first: dt.date, last: dt.date) -> str:
    days = (last - first).days + 1
    return "hour" if days <= 2 else "day" if days <= 92 else "week" if days <= 200 else "month" if days <= 1100 else "year"


# ------------------------------------------------------------------ sources
class Series:
    """One thing that can be shown over time."""

    def __init__(self, key: str, label: str, unit: str, group: str, how: str, *, money: bool = False,
                 hows: Iterable[str] = ("sum", "avg", "min", "max", "count", "last"), by: Iterable[str] = (),
                 read: Optional[Callable[..., Iterable[Point]]] = None, reading: Optional[Dict[str, Any]] = None,
                 about: str = "", measured: bool = False) -> None:
        self.key, self.label, self.unit, self.group, self.how, self.money = key, label, unit, group, how, money
        # measured: a reading of the world (as NASA's rain), where a step with nothing is "not known", never a nought
        self.measured = measured or reading is not None
        self.hows, self.by, self._read, self.reading, self.about = tuple(hows), tuple(by), read, reading, about

    def info(self) -> Dict[str, Any]:
        return {"key": self.key, "label": self.label, "unit": self.unit, "group": self.group, "how": self.how,
                "hows": list(self.hows), "by": list(self.by), "money": self.money, "about": self.about,
                "many": self.reading is not None}

    # readings: SQL over a big table, with a day summary
    def raw(self, con: sqlite3.Connection, start: float, end: float, filters: Dict[str, str]) -> List[Point]:
        if self.reading is None:
            return [p for p in (self._read(con, start, end, filters) if self._read else []) if p[1] is not None]
        r = self.reading
        lo, hi = r["range"](con, start, end)
        sql = "SELECT %s, %s FROM %s WHERE %s AND %s IS NOT NULL AND %s ORDER BY 1" % (
            r["t"] % {"off": _off(con)}, r["v"], r["table"], r["where"], r["v"], lo)
        try:
            return [(float(t), v) for t, v in con.execute(sql, tuple(r["params"]) + tuple(hi))]
        except sqlite3.OperationalError:     # the table isn't there yet (no station, no sensor kept)
            return []


def _exists(con: sqlite3.Connection, table: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _iso_utc(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


STATION = [  # column, key, label, unit, how
    ("t_c", "temp", "Temperature", "°C", "avg"), ("rh", "humidity", "Humidity", "%", "avg"),
    ("rain_mm", "rain", "Rain", "mm", "sum"), ("wind_ms", "wind", "Wind", "m/s", "avg"),
    ("gust_ms", "gust", "Gusts", "m/s", "max"), ("pressure_hpa", "pressure", "Air pressure", "hPa", "avg"),
    ("solar_wm2", "sun", "Sunshine", "W/m²", "avg"), ("uv", "uv", "UV index", "", "max"),
    ("dew_c", "dew", "Dew point", "°C", "avg"),
]
SOLAR = [
    ("pv_w", "pv_w", "Solar panels' power", "W", "avg"), ("pv_v", "pv_v", "Solar panels' voltage", "V", "avg"),
    ("batt_pct", "battery", "Battery charge", "%", "last"), ("batt_v", "batt_v", "Battery voltage", "V", "avg"),
    ("out_w", "load_w", "Power used", "W", "avg"), ("load_pct", "load_pct", "Inverter load", "%", "avg"),
    ("grid_v", "grid_v", "Mains voltage", "V", "avg"),
]


def _station_series() -> List[Series]:
    def rng(con: sqlite3.Connection, a: float, b: float) -> Tuple[str, List[Any]]:
        return "at > ? AND at <= ?", [int(a), int(b)]      # a reading closes its interval: t = at - 1
    return [Series("station." + k, label, unit, "Weather", how, reading={
        "table": "station_archive", "t": "at - 1", "v": col, "where": "1", "params": [], "range": rng,
        "day": "date(at - 1 + %(off)d, 'unixepoch')", "day_from": "at - 1 >= %(t0)d"},
        about="From the farm's weather station") for col, k, label, unit, how in STATION]


def _solar_series() -> List[Series]:
    def rng(con: sqlite3.Connection, a: float, b: float) -> Tuple[str, List[Any]]:
        off = _off(con)
        f = lambda t: _local(t, off).strftime("%Y-%m-%dT%H:%M:%S")  # noqa: E731
        return "at >= ? AND at < ?", [f(a), f(b)]
    return [Series("solar." + k, label, unit, "Solar", how, reading={
        "table": "solar_readings", "t": "CAST(strftime('%%s', at) AS INTEGER) - %(off)d", "v": col, "where": "1",
        "params": [], "range": rng, "day": "substr(at, 1, 10)", "day_from": "substr(at, 1, 10) >= '%(d0)s'"},
        about="From the solar inverter's logs") for col, k, label, unit, how in SOLAR]


def _sensor_series(con: sqlite3.Connection, names: Dict[str, str]) -> List[Series]:
    if not _exists(con, "sensor_readings"):
        return []
    out = []
    for spot, ent, unit in con.execute("SELECT spot, entity, max(unit) FROM sensor_readings GROUP BY spot, entity"):
        def rng(con: sqlite3.Connection, a: float, b: float) -> Tuple[str, List[Any]]:
            return "at >= ? AND at < ?", [_iso_utc(a), _iso_utc(b)]
        name = names.get(spot) or "A sensor"
        kind = ent.split(".", 1)[-1].replace("_", " ")
        out.append(Series("sensor:%s:%s" % (spot, ent), "%s (%s)" % (name, kind), unit or "", "Sensors",
                          "last" if (unit or "") == "%" else "avg", reading={
                              "table": "sensor_readings", "t": "CAST(strftime('%%s', at) AS INTEGER)", "v": "value",
                              "where": "spot = ? AND entity = ?", "params": [spot, ent], "range": rng,
                              "day": "date(CAST(strftime('%%s', at) AS INTEGER) + %(off)d, 'unixepoch')",
                              "day_from": "CAST(strftime('%%s', at) AS INTEGER) >= %(t0)d"},
                          about="Kept every 5 minutes from the switch it is linked to"))
    return out


def _records(table: str, day: str, value: str, where: str = "1", by: Optional[Dict[str, str]] = None,
             conv: Optional[Callable[[sqlite3.Connection, sqlite3.Row], Any]] = None) -> Callable[..., Iterable[Point]]:
    """A reader for a register: rows between two days, as (local midnight, value)."""
    by = by or {}

    def read(con: sqlite3.Connection, start: float, end: float, filters: Dict[str, str]) -> Iterable[Point]:
        if not _exists(con, table):
            return []
        off = _off(con)
        d0, d1 = _local(start, off).date().isoformat(), _local(end - 1, off).date().isoformat()
        conds, params = ["deleted_at IS NULL", "%s IS NOT NULL" % day, "substr(%s,1,10) >= ?" % day,
                         "substr(%s,1,10) <= ?" % day, where], [d0, d1]
        for k, v in filters.items():
            if k in by and v not in (None, ""):
                conds.append("%s = ?" % by[k])
                params.append(v)
        con.row_factory = sqlite3.Row
        sql = "SELECT *, %s AS _d, %s AS _v FROM %s WHERE %s" % (day, value, table, " AND ".join(conds))
        out = []
        for r in con.execute(sql, params):
            v = conv(con, r) if conv else r["_v"]
            if v is not None:
                out.append((_day0(r["_d"], off), v))
        return out
    return read


def _money(con: sqlite3.Connection, r: sqlite3.Row) -> Optional[float]:
    from . import currency as _cur
    try:
        return _cur.to_base(con, r["amount"], r["currency"] or "INR", r["day"], json.loads(r["attrs"] or "{}"))
    except Exception:  # noqa: BLE001
        return r["amount"]


def _attr(k: str) -> str:
    return "json_extract(attrs, '$.%s')" % k


def _nasa(i: int) -> Callable[..., Iterable[Point]]:
    def read(con: sqlite3.Connection, start: float, end: float, filters: Dict[str, str]) -> Iterable[Point]:
        r = con.execute("SELECT value FROM farm_meta WHERE key='wx_history'").fetchone()
        kept = json.loads(r[0]) if r and r[0] else None
        if not kept:
            return []
        off, base = _off(con), dt.date.fromisoformat(kept["start"])
        col = kept[("rain", "tmax", "tmin")[i]]
        out = []
        for n, v in enumerate(col):
            t = _day0((base + dt.timedelta(days=n)).isoformat(), off)
            if start <= t < end and v is not None:
                out.append((t, v))
        return out
    return read


def _birds(what: str) -> Callable[..., Iterable[Point]]:
    def read(con: sqlite3.Connection, start: float, end: float, filters: Dict[str, str]) -> Iterable[Point]:
        if not _exists(con, "sound_hours"):
            return []
        off = _off(con)
        d0, d1 = _local(start, off).date().isoformat(), _local(end - 1, off).date().isoformat()
        if what == "hours":
            q = "SELECT day, hours_heard FROM listening WHERE day >= ? AND day <= ?"
        else:
            q = "SELECT day, %s FROM sound_hours WHERE day >= ? AND day <= ?" % ("calls" if what == "calls" else "bid")
        return [(_day0(d, off), v) for d, v in con.execute(q, (d0, d1))]
    return read


def catalog(con: sqlite3.Connection) -> List[Series]:
    names = _names(con)
    work_days = "coalesce(days, hours / 8.0)"
    out: List[Series] = _station_series() + [
        Series("nasa.rain", "Rain (NASA, since 1981)", "mm", "Weather", "sum", read=_nasa(0), measured=True,
               about="NASA POWER's daily rain for the farm's place"),
        Series("nasa.tmax", "Hottest of the day (NASA)", "°C", "Weather", "max", read=_nasa(1), measured=True),
        Series("nasa.tmin", "Coolest of the day (NASA)", "°C", "Weather", "min", read=_nasa(2), measured=True),
        Series("money.spent", "Spent", "money", "Money", "sum", money=True,
               by=("category", "supplier", "crop", "area"),
               read=_records("expenses", "day", "amount", "kind='expense'",
                             {"category": "category", "supplier": "supplier", "crop": _attr("crop"),
                              "area": _attr("area_uid")}, _money)),
        Series("money.earned", "Earned (sales)", "money", "Money", "sum", money=True,
               by=("category", "crop", "area"),
               read=_records("expenses", "day", "amount", "kind='sale'",
                             {"category": "category", "crop": _attr("crop"), "area": _attr("area_uid")}, _money)),
        Series("work.wages", "Wages paid", "money", "Work", "sum", money=True, by=("person", "task", "area", "crop"),
               read=_records("work_days", "day", "wage", "wage IS NOT NULL",
                             {"person": "worker_uid", "task": "task", "area": "area_uid", "crop": "crop"})),
        Series("work.days", "Days worked", "days", "Work", "sum", by=("person", "task", "area", "crop"),
               read=_records("work_days", "day", work_days, "1",
                             {"person": "worker_uid", "task": "task", "area": "area_uid", "crop": "crop"})),
        Series("harvest.kg", "Harvest", "kg", "Harvest", "sum", by=("crop", "area", "grade"),
               read=_records("harvest_lots", "day", "weight_kg", "weight_kg IS NOT NULL",
                             {"crop": "crop", "area": "area_uid", "grade": "grade"})),
        Series("harvest.count", "Harvest (pieces)", "pieces", "Harvest", "sum", by=("crop", "area", "grade"),
               read=_records("harvest_lots", "day", "count", "count IS NOT NULL",
                             {"crop": "crop", "area": "area_uid", "grade": "grade"})),
        Series("water.litres", "Water given", "L", "Water", "sum", by=("zone",),
               read=_records("irrigation_runs", "day", "coalesce(litres, minutes * flow_lph / 60.0)", "1",
                             {"zone": "zone_uid"})),
        Series("water.minutes", "Watering time", "min", "Water", "sum", by=("zone",),
               read=_records("irrigation_runs", "day", "minutes", "minutes IS NOT NULL", {"zone": "zone_uid"})),
        Series("water.level", "Water level", "m", "Water", "last", by=("spot",),
               read=_records("readings", "at", "value", "metric='water_level_m'", {"spot": "source_uid"})),
        Series("water.depth", "Water below the ground", "m", "Water", "last", by=("spot",),
               read=_records("readings", "at", "value", "metric='water_depth_below_m'", {"spot": "source_uid"})),
        Series("plants.planted", "Plants planted", "plants", "Plants", "sum", by=("species", "area"),
               read=_records("plantings", "planted_on", "coalesce(count, 1)", "status <> 'planned'",
                             {"species": "species_uid", "area": "area_uid"})),
        Series("plants.died", "Plants lost", "plants", "Plants", "sum", by=("species", "area"),
               read=_records("plantings", "ended_on", "coalesce(count, 1)", "status = 'dead'",
                             {"species": "species_uid", "area": "area_uid"})),
        Series("plants.height", "Height of a plant", "m", "Plants", "last", by=("plant",),
               hows=("last", "max", "avg"),
               read=_records("events", "at", _attr("height_m"),
                             "kind='measured' AND %s IS NOT NULL" % _attr("height_m"), {"plant": "subject_uid"})),
        Series("tasks.done", "To-dos done", "to-dos", "Work", "count",
               read=_records("tasks", "done_at", "1", "status = 'done'")),
        Series("journal.notes", "Journal notes", "notes", "Nature", "count",
               read=_records("journal", "at", "1", "kind IS NULL")),
        Series("nature.sightings", "Wild life seen", "sightings", "Nature", "count",
               read=_records("events", "at", "1", "kind='observation'")),
        Series("birds.calls", "Bird calls heard", "calls", "Nature", "sum", read=_birds("calls"),
               about="From the farm's microphones"),
        Series("birds.kinds", "Kinds of bird heard", "kinds", "Nature", "distinct", hows=("distinct",),
               read=_birds("kinds"), about="Each kind counted once in a step"),
        Series("birds.listened", "Hours listened", "h", "Nature", "sum", read=_birds("hours")),
        Series("compost.temp", "Compost heat", "°C", "Soil", "avg", by=("batch",),
               read=_records("compost_logs", "day", "temp_c", "temp_c IS NOT NULL", {"batch": "batch_uid"})),
    ] + [Series("soil." + k, label, unit, "Soil", "last", hows=("last", "avg", "min", "max"), by=("area",),
                read=_records("soil_tests", "day", col, "%s IS NOT NULL" % col, {"area": "area_uid"}))
         for col, k, label, unit in (("ph", "ph", "Soil pH", ""), ("ec", "ec", "Soil EC", "dS/m"),
                                      ("oc_pct", "oc", "Soil organic carbon", "%"), ("n", "n", "Soil nitrogen", "kg/ha"),
                                      ("p", "p", "Soil phosphorus", "kg/ha"), ("k", "k", "Soil potassium", "kg/ha"))] \
      + [Series("watertest." + k, label, unit, "Water", "last", hows=("last", "avg", "min", "max"), by=("spot",),
                read=_records("water_tests", "day", col, "%s IS NOT NULL" % col, {"spot": "spot_uid"}))
         for col, k, label, unit in (("ph", "ph", "Water pH", ""), ("ec", "ec", "Water EC", "dS/m"),
                                      ("tds", "tds", "Water TDS", "ppm"))] \
      + _solar_series() + _sensor_series(con, names)
    return out


def find(con: sqlite3.Connection, key: str) -> Optional[Series]:
    return next((s for s in catalog(con) if s.key == key), None)


# ------------------------------------------------------------------ names for filters
def _names(con: sqlite3.Connection) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for t in ("areas", "spots", "lines"):
        if _exists(con, t):
            for u, n in con.execute("SELECT uid, name FROM %s WHERE deleted_at IS NULL AND name IS NOT NULL" % t):
                out[u] = n
    return out


def choices(con: sqlite3.Connection) -> Dict[str, List[Dict[str, str]]]:
    """What each filter can be, in the farm's own names."""
    def q(sql: str, params: Tuple[Any, ...] = ()) -> List[Dict[str, str]]:
        try:
            return [{"value": str(v), "label": str(lab or v)} for v, lab in con.execute(sql, params) if v not in (None, "")]
        except sqlite3.OperationalError:
            return []
    live = "deleted_at IS NULL"
    return {
        "category": q("SELECT DISTINCT category, category FROM expenses WHERE %s ORDER BY 1" % live),
        "supplier": q("SELECT DISTINCT supplier, supplier FROM expenses WHERE %s ORDER BY 1" % live),
        "crop": q("SELECT DISTINCT crop, crop FROM (SELECT crop FROM harvest_lots WHERE %s UNION "
                  "SELECT crop FROM work_days WHERE %s UNION SELECT %s FROM expenses WHERE %s) ORDER BY 1"
                  % (live, live, _attr("crop"), live)),
        "area": q("SELECT uid, name FROM areas WHERE %s AND layer NOT IN ('irrigation_zone') AND name IS NOT NULL "
                  "ORDER BY name" % live),
        "zone": q("SELECT uid, name FROM areas WHERE %s AND layer = 'irrigation_zone' ORDER BY name" % live),
        "person": q("SELECT uid, name FROM workers WHERE %s ORDER BY name" % live),
        "task": q("SELECT DISTINCT task, task FROM work_days WHERE %s ORDER BY 1" % live),
        "grade": q("SELECT DISTINCT grade, grade FROM harvest_lots WHERE %s ORDER BY 1" % live),
        "species": q("SELECT uid, coalesce(common_name, scientific_name) FROM species WHERE %s ORDER BY 2" % live),
        "plant": q("SELECT p.uid, coalesce(p.nickname, coalesce(p.label, s.common_name, 'Plant') || "
                   "coalesce(' #' || p.number, '')) FROM plantings p LEFT JOIN species s ON s.uid = p.species_uid "
                   "WHERE p.deleted_at IS NULL AND p.uid IN (SELECT subject_uid FROM events WHERE kind='measured' "
                   "AND deleted_at IS NULL) ORDER BY 2"),
        "spot": q("SELECT uid, name FROM spots WHERE %s AND name IS NOT NULL AND layer <> 'plant_spot' ORDER BY name"
                  % live),
        "batch": q("SELECT uid, coalesce(name, kind, uid) FROM compost_batches WHERE %s" % live)
        if _has_col(con, "compost_batches", "name") else q("SELECT uid, coalesce(kind, uid) FROM compost_batches WHERE %s"
                                                             % live),
    }


def _has_col(con: sqlite3.Connection, table: str, col: str) -> bool:
    try:
        return any(r[1] == col for r in con.execute("PRAGMA table_info(%s)" % table))
    except sqlite3.OperationalError:
        return False


def listing(con: sqlite3.Connection) -> Dict[str, Any]:
    from . import counts as _counts
    money = None
    r = con.execute("SELECT value FROM farm_meta WHERE key='money'").fetchone()
    if r and r[0]:
        try:
            money = (json.loads(r[0]) or {}).get("base")
        except ValueError:
            pass
    return {"series": [s.info() for s in catalog(con)], "choices": choices(con), "hows": list(HOWS),
            "steps": list(STEPS), "periods": list(PERIODS), "currency": money or "INR",
            "today": _counts.today(con).isoformat()}


# ------------------------------------------------------------------ the day summary (readings only)
def _summary_schema(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS series_days (key TEXT NOT NULL, day TEXT NOT NULL, n INTEGER, sum REAL, "
                "min REAL, max REAL, last REAL, PRIMARY KEY (key, day))")
    con.execute("CREATE TABLE IF NOT EXISTS series_marks (key TEXT PRIMARY KEY, upto TEXT, before INTEGER)")


def refresh(con: sqlite3.Connection, s: Series) -> bool:
    """Bring a reading series' day summary up to date. Returns whether anything was written."""
    r = s.reading
    if r is None or not _exists(con, r["table"]):
        return False
    _summary_schema(con)
    off = _off(con)
    mark = con.execute("SELECT upto, before FROM series_marks WHERE key=?", (s.key,)).fetchone()
    upto, before = (mark[0], mark[1]) if mark else (None, None)
    where = "%s AND %s IS NOT NULL" % (r["where"], r["v"])
    day = r["day"] % {"off": off}
    if upto is not None:       # older rows added since? then sum it all again
        n = con.execute("SELECT count(*) FROM %s WHERE %s AND %s < ?" % (r["table"], where, day),
                        tuple(r["params"]) + (upto,)).fetchone()[0]
        if n != before:
            con.execute("DELETE FROM series_days WHERE key=?", (s.key,))
            upto = None
    t0 = int(_day0(upto, off)) if upto else -(10 ** 12)
    frm = r["day_from"] % {"off": off, "t0": t0, "d0": upto or "0000"}
    t = r["t"] % {"off": off}
    rows = _day_rows(con, r, where, day, frm, t)
    if not rows and upto is not None:
        return False
    for d, n, sm, mn, mx, last in rows:
        con.execute("INSERT OR REPLACE INTO series_days VALUES (?,?,?,?,?,?,?)", (s.key, d, n, sm, mn, mx, last))
    new_upto = max([d for d, *_ in rows], default=upto)
    if new_upto:
        nb = con.execute("SELECT count(*) FROM %s WHERE %s AND %s < ?" % (r["table"], where, day),
                         tuple(r["params"]) + (new_upto,)).fetchone()[0]
        con.execute("INSERT OR REPLACE INTO series_marks VALUES (?,?,?)", (s.key, new_upto, nb))
    con.commit()
    return True


def _day_rows(con: sqlite3.Connection, r: Dict[str, Any], where: str, day: str, frm: str, t: str) -> List[Tuple]:
    """Each day's count, sum, min, max and last value, from the given day on."""
    out: Dict[str, List[Any]] = {}
    for d, tt, v in con.execute("SELECT %s, %s, %s FROM %s WHERE %s AND %s ORDER BY 2"
                                % (day, t, r["v"], r["table"], where, frm), tuple(r["params"])):
        x = out.get(d)
        if x is None:
            out[d] = [1, v, v, v, v]
        else:
            x[0] += 1
            x[1] += v
            x[2] = min(x[2], v)
            x[3] = max(x[3], v)
            x[4] = v
    return [(d, *x) for d, x in sorted(out.items())]


def stale(con: sqlite3.Connection, keys: Iterable[str]) -> List[Series]:
    """The reading series among `keys` (their summaries are brought up to date before reading)."""
    byk = {s.key: s for s in catalog(con)}
    return [byk[k] for k in keys if k in byk and byk[k].reading is not None]


def prepare(con: sqlite3.Connection, keys: Iterable[str]) -> bool:
    wrote = False
    for s in stale(con, keys):
        wrote = refresh(con, s) or wrote
    return wrote


# ------------------------------------------------------------------ query
def _combine(how: str, vals: List[Any]) -> Optional[float]:
    if how == "distinct":
        return float(len(set(vals)))
    if how == "count":
        return float(len(vals))
    nums = [float(v) for v in vals if isinstance(v, (int, float))]
    if not nums:
        return None
    return {"sum": sum(nums), "avg": sum(nums) / len(nums), "min": min(nums), "max": max(nums),
            "last": nums[-1]}[how]


def _from_days(how: str, days: List[Tuple[Any, ...]]) -> Optional[float]:
    """Combine day summaries (n, sum, min, max, last) into one value."""
    if not days:
        return None
    if how == "sum":
        return sum(d[1] for d in days)
    if how == "count":
        return float(sum(d[0] for d in days))
    if how == "avg":
        n = sum(d[0] for d in days)
        return sum(d[1] for d in days) / n if n else None
    if how == "min":
        return min(d[2] for d in days)
    if how == "max":
        return max(d[3] for d in days)
    return days[-1][4]


def _rnd(v: Optional[float]) -> Optional[float]:
    if v is None:
        return None
    return round(v, 3 if abs(v) < 10 else 2 if abs(v) < 1000 else 0)


def _clean_filters(s: Series, f: Any) -> Dict[str, str]:
    if not isinstance(f, dict):
        return {}
    return {k: str(v) for k, v in f.items() if k in s.by and v not in (None, "")}


def query(con: sqlite3.Connection, spec: Dict[str, Any], today: Optional[dt.date] = None) -> Dict[str, Any]:
    """Points for each series asked for, in steps."""
    want = spec.get("series")
    if not isinstance(want, list) or not want:
        raise ValueError("say which series")
    if len(want) > 12:
        raise ValueError("at most 12 series at once")
    byk = {s.key: s for s in catalog(con)}
    if spec.get("from") or spec.get("to"):
        try:
            first = dt.date.fromisoformat(str(spec.get("from") or spec.get("to"))[:10])
            last = dt.date.fromisoformat(str(spec.get("to") or spec.get("from"))[:10])
        except ValueError:
            raise ValueError("from and to are dates (YYYY-MM-DD)")
        if last < first:
            first, last = last, first
        period = None
    else:
        period = str(spec.get("period") or "30d")
        first, last = period_range(con, period, today)
    off = _off(con)
    step = str(spec.get("step") or "") or None
    if step and step not in STEPS:
        raise ValueError("a step is one of: %s" % ", ".join(STEPS))
    out_series = []
    starts: List[dt.date] = []
    asked = []
    for w in want:
        k = str((w or {}).get("key") or "")
        s = byk.get(k)
        if not s:
            raise ValueError("there is no series %s" % k[:60])
        how = str(w.get("how") or s.how)
        if how not in s.hows and how != s.how:
            raise ValueError("%s can't be combined by %s" % (s.label, how))
        asked.append((s, how, _clean_filters(s, w.get("filters"))))
    if period == "all":    # narrow "all" to where the data starts
        for s, how, f in asked:
            pts = _first_day(con, s, f, off)
            if pts:
                starts.append(pts)
        if starts:
            first = max(first, min(starts))
    step = step or auto_step(first, last)
    start, end = _day0(first.isoformat(), off), _day0((last + dt.timedelta(days=1)).isoformat(), off)
    buckets: List[dt.datetime] = []
    if step != "all":
        b = _bucket(start, step, off)
        while _epoch(b, off) < end and len(buckets) <= MAX_BUCKETS:
            buckets.append(b)
            b = _next(b, step)
        if len(buckets) > MAX_BUCKETS:
            raise ValueError("too many steps: choose a longer step")
    for s, how, f in asked:
        use_days = s.reading is not None and step != "hour" and how != "distinct" and not f
        vals: Dict[dt.datetime, List[Any]] = {}
        total: Optional[float]
        if use_days:
            rows = con.execute("SELECT day, n, sum, min, max, last FROM series_days WHERE key=? AND day >= ? AND day <= ? "
                               "ORDER BY day", (s.key, first.isoformat(), last.isoformat())).fetchall() \
                if _exists(con, "series_days") else []
            for d, *x in rows:
                b = _bucket(_day0(d, off), step, off) if step != "all" else None
                vals.setdefault(b, []).append(tuple(x))
            points = [[_label(b, step), _rnd(_from_days(how, vals.get(b, [])))] for b in buckets]
            total = _from_days(how, [x for d, *x in rows])
        else:
            raw = s.raw(con, start, end, f)
            for t, v in raw:
                b = _bucket(t, step, off) if step != "all" else None
                vals.setdefault(b, []).append(v)
            points = [[_label(b, step), _rnd(_combine(how, vals.get(b, [])))] for b in buckets]
            total = _combine(how, [v for _, v in raw]) if raw else None
        if how in ("sum", "count", "distinct") and not s.measured:   # nothing recorded in a step is a nought
            points = [[p[0], 0.0 if p[1] is None else p[1]] for p in points]
        if how == "count" and total is None:
            total = 0.0
        out_series.append({"key": s.key, "label": s.label, "unit": s.unit, "group": s.group, "how": how, "filters": f,
                           "money": s.money, "points": points, "total": _rnd(total)})
    return {"series": out_series, "from": first.isoformat(), "to": last.isoformat(), "step": step,
            "period": period}


def _first_day(con: sqlite3.Connection, s: Series, f: Dict[str, str], off: int) -> Optional[dt.date]:
    r = s.reading
    if r is not None:
        try:
            v = con.execute("SELECT min(%s) FROM %s WHERE %s AND %s IS NOT NULL" % (r["t"] % {"off": off}, r["table"],
                                                                                    r["where"], r["v"]),
                            tuple(r["params"])).fetchone()[0]
        except sqlite3.OperationalError:
            return None
        return _local(float(v), off).date() if v is not None else None
    pts = s.raw(con, _day0("2000-01-01", off), _day0((_c.today(con) + dt.timedelta(days=1)).isoformat(), off), f)
    return _local(min(t for t, _ in pts), off).date() if pts else None


def parse_q(qs: str) -> Dict[str, Any]:
    from urllib.parse import parse_qs
    q = parse_qs(qs).get("q", [""])[0]
    try:
        spec = json.loads(q) if q else None
    except ValueError:
        raise ValueError("q is the question as JSON")
    if not isinstance(spec, dict):
        raise ValueError("q is the question as JSON")
    return spec


# ------------------------------------------------------------------ routes
def handle_get(sync: Any, h: Any, url: Any) -> bool:
    if url.path not in ("/series", "/series/data"):
        return False
    try:
        if url.path == "/series":
            h._send(200, sync.read(listing))
            return True
        spec = parse_q(url.query)
        keys = [str((w or {}).get("key") or "") for w in (spec.get("series") or []) if isinstance(w, dict)]
        sync.quiet_write(lambda: sync.read(prepare, keys))
        h._send(200, sync.read(query, spec))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
