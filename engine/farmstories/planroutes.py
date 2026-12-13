"""The engine's routes for Plan my farm (planner.py), the farm's story (story.py) and the Planner chat (assistant.py).
sync.py hands them every request (handle_get, handle_post, handle_put, handle_delete); they answer their own paths and
return False for any other.

GET    /plan                            drafts, their lines and the goals to choose from
GET    /story                           the farm's story (kept in the file) and its facts by year
GET    /assistant                       the Planner chat so far
POST   /plan/draft                      ask for a plan {goals, note, use: auto|claude|local}
POST   /plan/<uid>/talk {text, use}     talk the plan over; POST /plan/<uid>/talk/undo goes one step back
POST   /plan/<uid>/copy {name?}         a copy to try another version
POST   /plan/<uid>/planner {items?}     its lines become Planner tasks
POST   /story/write {use}               write a new version from the records (earlier ones are kept)
POST   /story/pick {at}, /story/forget {at}   show an earlier version again; delete one
POST   /assistant {text, use}           ask the farmer's chosen AI
POST   /assistant/apply {msg, idx, accept}   accept or turn down a proposed change
POST   /assistant/forget                clear the chat
PUT    /plan/<uid> {name}               name a plan
PUT    /plan/item/<uid> {status}        accept, decline or undo a line
PUT    /designer                        the farmer's training {pdc, pdc_year, pdc_course}
DELETE /plan/<uid>"""
import re
from typing import Any

from . import assistant as _assistant
from . import journal as _journal
from . import planner as _planner
from . import story as _story
from . import sync as _s


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    if url.path == "/assistant":
        h._send(200, {"messages": sync.read(_assistant.history)})
    elif url.path == "/story":
        h._send(200, sync.read(_story.get))
    elif url.path == "/plan":
        h._send(200, sync.read(_planner.plans))
    else:
        return False
    return True


def _assistant_post(sync: Any, h: Any, path: str) -> None:
    body = h._json()
    if body is None:
        return
    try:
        if path == "/assistant/forget":
            return h._send(200, sync.write(_assistant.forget))
        if path == "/assistant/apply":
            return h._send(200, sync.write(_assistant.apply, int(body.get("msg", -1)), int(body.get("idx", -1)),
                                           bool(body.get("accept", True))))
        use = str(body.get("use") or "auto")
        if use not in ("auto", "claude", "local"):
            return h._send(400, {"error": "use is auto, claude or local"})
        con = sync._con()          # slow: the model is asked without holding the lock
        try:
            h._send(200, _assistant.chat(con, str(body.get("text") or ""), use))
        finally:
            con.close()
    except KeyError as ex:
        h._send(404, {"error": str(ex)})
    except _journal.ReaderUnavailable as ex:
        h._send(503, {"error": str(ex)})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})


def _body_then(h: Any, errors: Any, answer: Any) -> bool:
    """Reads the JSON body, then sends answer(body); errors (the exceptions it may raise) are a 400."""
    body = h._json()
    if body is None:
        return True
    try:
        h._send(200, answer(body))
    except errors as ex:
        h._send(400, {"error": str(ex)})
    return True


def _to_planner(sync: Any, uid: str, body: Any) -> Any:
    items = body.get("items")
    if items is not None and not (isinstance(items, list) and all(isinstance(i, str) and _s.UID_RE.match(i) for i in items)):
        raise _s.SyncError("items is a list of plan lines")
    return sync.write(_planner.to_planner, uid, items)


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path in ("/assistant", "/assistant/apply", "/assistant/forget"):
        _assistant_post(sync, h, path)
        return True
    if path in ("/story/pick", "/story/forget"):
        fn = _story.pick if path == "/story/pick" else _story.forget
        return _body_then(h, ValueError, lambda body: sync.write(fn, str(body.get("at") or "")))
    if path == "/story/write":
        return _body_then(h, _s.SyncError, sync.story_write)
    m = re.fullmatch(r"/plan/([0-9a-f]{32})/talk(/undo)?", path)
    if m:
        if m.group(2):
            return _body_then(h, (_s.SyncError, ValueError), lambda body: sync.write(_planner.refine_undo, m.group(1)))
        return _body_then(h, (_s.SyncError, ValueError), lambda body: sync.plan_talk(m.group(1), body))
    m = re.fullmatch(r"/plan/([0-9a-f]{32})/(copy|planner)", path)
    if m:
        if m.group(2) == "copy":
            return _body_then(h, (_s.SyncError, ValueError),
                              lambda body: sync.write(_planner.copy, m.group(1), str(body.get("name") or "")))
        return _body_then(h, (_s.SyncError, ValueError), lambda body: _to_planner(sync, m.group(1), body))
    if path == "/plan/draft":
        return _body_then(h, _s.SyncError, sync.plan_draft)
    return False


def handle_put(sync: Any, h: Any, path: str) -> bool:
    m = re.fullmatch(r"/plan/([0-9a-f]{32})", path)
    if m:
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.write(_planner.rename, m.group(1), str(body.get("name") or "")))
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path.startswith("/plan/item/") or path == "/designer":
        body = h._json()
        if body is None:
            return True
        try:
            if path == "/designer":
                h._send(200, sync.write(_planner.set_designer, body))
            else:
                uid = path[len("/plan/item/"):]
                if not _s.UID_RE.match(uid):
                    raise _s.SyncError("bad plan line")
                h._send(200, sync.write(_planner.decide, uid, str(body.get("status"))))
        except (_s.SyncError, ValueError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.fullmatch(r"/plan/([0-9a-f]{32})", path)
    if not m:
        return False
    try:
        h._send(200, sync.write(_planner.remove, m.group(1)))
    except ValueError:
        h._send(404, {"error": "no such plan"})
    return True
