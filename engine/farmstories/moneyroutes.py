"""The engine's routes for money (expenses.py, currency.py) and the farmer's own numbers. sync.py hands them every
request (handle_get, handle_post, handle_put, handle_delete); they answer their own paths and return False for any other.

GET    /expenses?from=&to=              money spent and produce sold, with receipts and totals
GET    /expenses.csv?from=&to=          the same as a spreadsheet
GET    /money                           base and display currency, today's rate
GET    /farm/numbers                    the farmer's own facts and starter values
GET    /farm/costs                      Nature's invoice numbers from the bills of the last 12 months
POST   /expenses                        a new line {day, kind, amount, category, supplier, what, ...}
POST   /expenses/export?from=&to=       save the spreadsheet beside the farm file (<farm>.exports/)
PUT    /expenses/<uid>                  change a line
PUT    /expenses/<uid>/receipt?name=    a bill or photo of it (body = the file)
PUT    /money                           {base, display}
PUT    /farm/numbers                    {acres, sprays, ...}
DELETE /expenses/<uid>, /expenses/receipt/<media uid>"""
import os
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from . import currency as _currency
from . import expenses as _exp
from . import sync as _s


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    if url.path in ("/expenses", "/expenses.csv"):
        q = parse_qs(url.query)
        lo, hi = (q.get("from") or [""])[0], (q.get("to") or [""])[0] or "9999"
        if not all(re.match(r"^(\d{4}(-\d{2}(-\d{2})?)?)?$", x) for x in (lo, hi if hi != "9999" else "")):
            h._send(400, {"error": "dates look like 2026-12-01"})
            return True
        if url.path == "/expenses":
            sync.write(_currency.ensure)          # rates still missing (none needed in the base currency)
            h._send(200, sync.read(_exp.lines, lo, hi))
            return True
        data = sync.read(_exp.csv_text, lo, hi).encode("utf-8-sig")
        h.send_response(200)
        h._cors()
        h.send_header("Content-Type", "text/csv; charset=utf-8")
        h.send_header("Content-Disposition", 'attachment; filename="farm-money.csv"')
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        h.wfile.write(data)
        return True
    if url.path == "/money":
        sync.write(_currency.ensure)
        h._send(200, sync.read(_currency.info))
        return True
    if url.path == "/farm/numbers":
        h._send(200, sync.read(_s._farm_numbers))
        return True
    if url.path == "/farm/costs":
        h._send(200, sync.read(_exp.farm_costs))
        return True
    return False


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path == "/expenses":
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.write(_exp.add, body))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path.startswith("/expenses/export"):
        q = parse_qs(urlsplit(path).query)
        lo, hi = (q.get("from") or [""])[0], (q.get("to") or [""])[0]
        if not all(re.match(r"^(\d{4}-\d{2}-\d{2})?$", x) for x in (lo, hi)):
            h._send(400, {"error": "dates look like 2026-12-01"})
            return True
        text = sync.read(_exp.csv_text, lo, hi or "9999")
        folder = os.path.splitext(sync.farm_path)[0] + ".exports"
        os.makedirs(folder, exist_ok=True)
        name = "farm-money-%s%s.csv" % (lo[:4] or "all", ("-to-" + hi) if hi and hi[:4] != lo[:4] else "")
        with open(os.path.join(folder, name), "w", encoding="utf-8-sig", newline="") as f:
            f.write(text)
        h._send(200, {"saved": os.path.join(folder, name)})
        return True
    return False


def _put_json(sync: Any, h: Any, fn: Any) -> bool:
    body = h._json()
    if body is None:
        return True
    try:
        h._send(200, sync.write(fn, body))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_put(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/expenses/([0-9a-f-]{36})/receipt\?name=([^&]{1,160})$", path)
    if m:
        raw = h._body(50 * 1024 * 1024)
        if raw is None:
            return True
        try:
            h._send(200, sync.write(_exp.add_receipt, sync.media_dir, m.group(1), unquote(m.group(2)), raw))
        except KeyError:
            h._send(404, {"error": "no such line"})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.match(r"^/expenses/([0-9a-f-]{36})$", path)
    if m:
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.write(_exp.farmer_update, m.group(1), body))
        except KeyError:
            h._send(404, {"error": "no such line"})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path == "/money":
        return _put_json(sync, h, _currency.save_settings)
    if path == "/farm/numbers":
        return _put_json(sync, h, _s._set_farm_numbers)
    return False


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/expenses/(receipt/)?([0-9a-f-]{36})$", path)
    if not m:
        return False
    try:
        fn = _exp.remove_receipt if m.group(1) else _exp.farmer_remove
        h._send(200, sync.write(fn, m.group(2)))
    except KeyError:
        h._send(404, {"error": "not found"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
