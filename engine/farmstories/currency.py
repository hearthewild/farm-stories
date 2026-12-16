"""Base and display currency.

The farm's books are kept in one base currency (farm_meta 'money': {base, display}). Each bill keeps the currency it
was paid in; it is turned into the base at the rate of its own day, so changing the base partway through still adds
up correctly. Screens show the display currency at today's rate.

Rates: the European Central Bank's daily reference rates (free to reuse, credited), through Frankfurter
(api.frankfurter.dev, open source, no key). Only dates are sent. They are cached per day in `fx_rates` as units per
euro, so any currency pair can be worked out from one table. A farm that only uses its base currency never asks.
A currency the bank does not publish can be given a rate by hand on the bill (attrs.rate, attrs.rate_to).
"""
import datetime as dt
import json
import re
import sqlite3
from typing import Any, Callable, Dict, Optional

from .weather import http_json

FRANKFURTER = "https://api.frankfurter.dev/v1/%s?base=EUR"
CREDIT = "Exchange rates: European Central Bank reference rates, via Frankfurter."
# The currencies the European Central Bank publishes every working day.
ECB = ("AUD", "BGN", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK", "EUR", "GBP", "HKD", "HUF", "IDR", "ILS", "INR", "ISK",
       "JPY", "KRW", "MXN", "MYR", "NOK", "NZD", "PHP", "PLN", "RON", "SEK", "SGD", "THB", "TRY", "USD", "ZAR")
Fetch = Callable[[str], Any]


def _table(con: sqlite3.Connection) -> None:
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fx_rates'").fetchone():
        return    # looked up first: CREATE TABLE IF NOT EXISTS would take the write lock on every read
    con.execute("CREATE TABLE IF NOT EXISTS fx_rates (day TEXT NOT NULL, cur TEXT NOT NULL, per_eur REAL NOT NULL, "
                "bank_day TEXT, PRIMARY KEY (day, cur))")


def settings(con: sqlite3.Connection) -> Dict[str, str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='money'").fetchone()
    s = json.loads(r[0]) if r else {}
    base = s.get("base") or "INR"
    return {"base": base, "display": s.get("display") or base}


def _code(v: Any) -> str:
    c = str(v or "").strip().upper()
    if not re.match(r"^[A-Z]{3}$", c):
        raise ValueError("a currency is three letters, like INR or USD")
    return c


def save_settings(con: sqlite3.Connection, body: Dict[str, Any], fetch: Optional[Fetch] = None) -> Dict[str, Any]:
    s = settings(con)
    for k in ("base", "display"):
        if k in body:
            s[k] = _code(body[k])
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('money', ?)", (json.dumps(s),))
    con.commit()
    ensure(con, fetch)
    return info(con)


def _cached(con: sqlite3.Connection, day: str, cur: str) -> Optional[float]:
    if cur == "EUR":
        return 1.0
    try:
        r = con.execute("SELECT per_eur FROM fx_rates WHERE day=? AND cur=?", (day, cur)).fetchone()
    except sqlite3.OperationalError:
        return None
    return r[0] if r else None


def _fetch_day(con: sqlite3.Connection, day: str, fetch: Optional[Fetch]) -> bool:
    """All the bank's rates for one day (the nearest working day before it), cached under that day."""
    _table(con)
    try:
        d = (fetch or http_json)(FRANKFURTER % day)
    except Exception:  # offline: the line shows "rate missing" until next time
        return False
    rates = dict((d or {}).get("rates") or {})   # None: the caller didn't want to go online now
    if not rates:
        return False
    rates["EUR"] = 1.0
    con.executemany("INSERT OR REPLACE INTO fx_rates VALUES (?,?,?,?)",
                    [(day, c, float(v), d.get("date")) for c, v in rates.items()])
    con.commit()
    return True


def today_key() -> str:
    return dt.date.today().isoformat()


def ensure(con: sqlite3.Connection, fetch: Optional[Fetch] = None, today: Optional[str] = None) -> int:
    """Fetch the rates still missing: the day of every bill in another currency, and today's for the display.
    Asks nothing when everything is in the base currency."""
    s = settings(con)
    today = today or today_key()
    days = set()
    try:
        for day, cur in con.execute("SELECT DISTINCT day, currency FROM expenses WHERE deleted_at IS NULL AND currency != ?",
                                    (s["base"],)):
            if cur in ECB and (_cached(con, day, cur) is None or _cached(con, day, s["base"]) is None):
                days.add(day)
    except sqlite3.OperationalError:
        pass
    if s["display"] != s["base"] and (_cached(con, today, s["display"]) is None or _cached(con, today, s["base"]) is None):
        days.add(today)
    got = 0
    for day in sorted(days)[:400]:
        got += _fetch_day(con, min(day, today), fetch)
    return got


def rate(con: sqlite3.Connection, day: str, frm: str, to: str) -> Optional[float]:
    """How many `to` one `frm` was worth on `day`, from the cache (None if not known)."""
    if frm == to:
        return 1.0
    a, b = _cached(con, day, frm), _cached(con, day, to)
    return b / a if a and b else None


def to_base(con: sqlite3.Connection, amount: float, cur: str, day: str, attrs: Optional[Dict[str, Any]] = None,
            base: Optional[str] = None) -> Optional[float]:
    base = base or settings(con)["base"]
    if cur == base:        # a rate left from before the bill's currency was corrected must not touch it
        return round(amount, 2)
    a = attrs or {}
    if a.get("rate") and a.get("rate_to") == base:          # a rate the farmer gave by hand
        return round(amount * float(a["rate"]), 2)
    r = rate(con, day, cur, base)
    return round(amount * r, 2) if r is not None else None


def fresh(con: sqlite3.Connection) -> bool:
    """Nobody has chosen a currency and nothing is written in one yet, so the app may start the farm in its own."""
    if con.execute("SELECT 1 FROM farm_meta WHERE key='money'").fetchone():
        return False
    return not any(con.execute("SELECT 1 FROM %s LIMIT 1" % t).fetchone()
                   for t in ("expenses", "assets", "workers", "work_days", "stock_items", "budgets", "animal_groups"))


def info(con: sqlite3.Connection, today: Optional[str] = None) -> Dict[str, Any]:
    s = settings(con)
    today = today or today_key()
    r = rate(con, today, s["base"], s["display"])
    if r is None:   # the newest rates we have
        try:
            row = con.execute("SELECT max(day) FROM fx_rates WHERE cur IN (?, ?)", (s["base"], s["display"])).fetchone()
            if row and row[0]:
                today = row[0]
                r = rate(con, today, s["base"], s["display"])
        except sqlite3.OperationalError:
            pass
    return {**s, "fresh": fresh(con), "rate": r, "rate_day": today if r is not None else None, "currencies": list(ECB),
            "credit": CREDIT if s["display"] != s["base"] else None}
