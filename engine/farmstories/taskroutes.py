"""The engine's routes for the planner's tasks (tasks.py). sync.py hands them every request (handle_get, handle_post,
handle_put, handle_delete); they answer their own paths and return False for any other.

GET    /tasks?from=&to=&list=&done=1     the planner
GET    /tasks/suggested                  work the farm's records suggest
GET    /tasks/parse?text=                what a typed line would become
POST   /tasks                            {text | title, due, due_time, repeat, list_uid, priority, steps, notes}
POST   /tasks/lists                      {uid?, name, colour, delete?}
POST   /tasks/suggested/take|dismiss     {key}
POST   /tasks/<uid>/done|undo
PUT    /tasks/<uid>                      change a task
DELETE /tasks/<uid>"""
import re
from typing import Any
from urllib.parse import parse_qs

from . import tasks as _tasks


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    if url.path == "/tasks":
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        h._send(200, sync.write(_tasks.listing, q.get("from"), q.get("to"), q.get("list", ""), q.get("done") == "1"))
        return True
    if url.path == "/tasks/suggested":
        h._send(200, {"suggestions": sync.read(_tasks.suggestions)})
        return True
    if url.path == "/tasks/parse":
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        h._send(200, sync.read(lambda con: _tasks.parse(q.get("text", ""), _tasks._today(con))))
        return True
    return False


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if not (path in ("/tasks", "/tasks/lists", "/tasks/suggested/take", "/tasks/suggested/dismiss") or
            re.match(r"^/tasks/[0-9a-f-]{36}/(done|undo)$", path)):
        return False
    body = h._json()
    if body is None:
        return True
    try:
        if path == "/tasks":
            h._send(200, sync.write(_tasks.add, body))
        elif path == "/tasks/lists":
            h._send(200, {"lists": sync.write(_tasks.save_list, body)})
        elif path == "/tasks/suggested/take":
            h._send(200, sync.write(_tasks.take_suggestion, str(body.get("key") or "")))
        elif path == "/tasks/suggested/dismiss":
            h._send(200, sync.write(_tasks.dismiss, str(body.get("key") or "")))
        else:
            h._send(200, sync.write(_tasks.done, path.split("/")[2], path.endswith("/undo"), None, body))
    except KeyError:
        h._send(404, {"error": "not found"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_put(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/tasks/([0-9a-f-]{36})$", path)
    if not m:
        return False
    body = h._json()
    if body is None:
        return True
    try:
        h._send(200, sync.write(_tasks.change, m.group(1), body))
    except KeyError:
        h._send(404, {"error": "not found"})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/tasks/([0-9a-f-]{36})$", path)
    if not m:
        return False
    try:
        h._send(200, sync.write(_tasks.remove, m.group(1)))
    except KeyError:
        h._send(404, {"error": "not found"})
    return True
