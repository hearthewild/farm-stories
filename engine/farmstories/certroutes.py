"""The engine's routes for certification (certs.py, certplan.py, guidelines.py, inspection.py). sync.py hands them every
request (handle_get, handle_post, handle_put); they answer their own paths and return False for any other.

GET  /certs                             certifications: checklists checked against the farm's records, flags, what's due
GET  /certs/plan?cert=&key=             a step's plan: researched options, AI ideas, the to-dos made from it
GET  /certs/guidelines                  the weekly look at the organic standards' documents
GET  /inspection?year=                  the yearly inspection checklist against the records, with alerts
GET  /inspection/diary?year=            the year's farm diary for the inspector to sign
POST /certs/plan/adopt                  {cert, key, options}: makes to-dos
POST /certs/plan/ideas                  {cert, key, use}: asks the farmer's chosen AI for more options
POST /certs/plan/forget                 {cert, key, option}: drops an idea
POST /certs/guidelines/check            looks now; POST /certs/guidelines/seen {i} marks a change seen
POST /inspection/mark, /inspection/sign, /inspection/seen
PUT  /certs/item                        the farmer's mark on a requirement {cert, key, status, evidence, notes}
PUT  /certs/cert                        a certification's status, dates, body, number, organic_since"""
import datetime as _dt
from typing import Any
from urllib.parse import parse_qs

from . import certplan as _certplan
from . import certs as _certs
from . import guidelines as _guidelines
from . import inspection as _inspection
from . import journal as _journal


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    if url.path == "/certs/plan":
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            h._send(200, sync.write(_certplan.plan, q.get("cert", ""), q.get("key", "")))
        except KeyError:
            h._send(404, {"error": "no such certification step"})
        return True
    if url.path in ("/inspection", "/inspection/diary"):
        q = parse_qs(url.query)
        y = int((q.get("year") or [0])[0] or 0) or None
        if url.path == "/inspection":
            h._send(200, dict(sync.read(_inspection.year_status, y), alerts=sync.read(_inspection.alerts)))
        else:
            h._send(200, sync.read(_inspection.diary, y or _dt.date.today().year))
        return True
    if url.path == "/certs/guidelines":
        h._send(200, sync.read(_guidelines.status))
        return True
    if url.path == "/certs":
        h._send(200, sync.read(_certs.overview))
        return True
    return False


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path in ("/certs/plan/adopt", "/certs/plan/ideas", "/certs/plan/forget"):
        body = h._json()
        if body is None:
            return True
        cert, key = str(body.get("cert") or ""), str(body.get("key") or "")
        try:
            if path == "/certs/plan/adopt":
                h._send(200, sync.write(_certplan.adopt, cert, key, [str(o) for o in body.get("options") or []]))
            elif path == "/certs/plan/forget":
                h._send(200, sync.write(_certplan.forget_idea, cert, key, str(body.get("option") or "")))
            else:
                use = str(body.get("use") or "auto")
                if use not in ("auto", "claude", "local"):
                    h._send(400, {"error": "use is auto, claude or local"})
                    return True
                con = sync._con()          # slow: the model is asked without holding the lock
                try:
                    h._send(200, _certplan.ideas(con, cert, key, use))
                finally:
                    con.close()
        except KeyError:
            h._send(404, {"error": "no such certification step"})
        except _journal.ReaderUnavailable as ex:
            h._send(503, {"error": str(ex)})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path in ("/inspection/mark", "/inspection/sign", "/inspection/seen"):
        body = h._json()
        if body is None:
            return True
        try:
            if path == "/inspection/seen":
                h._send(200, {"alerts": sync.write(_inspection.seen, int(body.get("i", -1)))})
            else:
                r = sync.write(_inspection.mark if path == "/inspection/mark" else _inspection.sign, body)
                h._send(200, dict(r, alerts=sync.read(_inspection.alerts)))
        except KeyError as ex:
            h._send(404, {"error": str(ex)})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path in ("/certs/guidelines/check", "/certs/guidelines/seen"):
        body = h._json()
        if body is None:
            return True
        try:
            if path.endswith("/seen"):
                h._send(200, sync.write(_guidelines.mark_seen, int(body.get("i", -1))))
            else:
                con = sync._con()
                try:
                    _guidelines.check(con, sync.media_dir)
                    h._send(200, _guidelines.status(con))
                finally:
                    con.close()
        except KeyError as ex:
            h._send(404, {"error": str(ex)})
        return True
    return False


def handle_put(sync: Any, h: Any, path: str) -> bool:
    if path not in ("/certs/item", "/certs/cert"):
        return False
    body = h._json()
    if body is None:
        return True
    try:
        h._send(200, sync.write(_certs.mark if path == "/certs/item" else _certs.set_cert, body))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True
