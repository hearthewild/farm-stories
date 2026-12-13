"""The engine's routes for AI settings (ai.py), offline AI (offline_ai.py), the Claude Desktop connector (connector.py)
and the farmOS import (importers/farmos_job.py). All of them are for the farm's computers only, never a phone
(h._computers_only). sync.py hands them every request (handle_get, handle_post, handle_put, handle_delete); they answer
their own paths and return False for any other.

GET    /ai                              Settings › AI (the key only as where it comes from and its last 4 characters)
GET    /journal/offline-ai              Ollama, its models, this computer's memory and disk, each model's fit
GET    /import/farmos                   how a farmOS import is going (never the password)
GET    /claude/setup                    the lines for claude_desktop_config.json
GET    /claude/<part>[?days=]           the connector's reads: layout, growing, weather, tasks, journal (refused with AI off)
POST   /ai/key/test                     does the key work
POST   /journal/offline-ai/pull         {model, confirm: true[, update: true]}: download one model, only when asked
POST   /journal/offline-ai/delete       {model, confirm: true}
POST   /journal/offline-ai/updates      {auto?, check?}
POST   /import/farmos                   {url, username, password}: read farmOS once, in the background
POST   /claude/plan                     {plan, goals?, note?, name?}: a draft plan by claude-desktop
PUT    /ai                              the AI settings
PUT    /ai/key                          {key}
DELETE /ai/key                          forget the key"""
from typing import Any
from urllib.parse import parse_qs

from . import ai as _ai
from . import connector as _connector
from . import journal as _journal
from . import offline_ai as _offline_ai
from . import sync as _s
from .importers import farmos_job as _farmos_job

AI_ONLY = "AI settings are kept on the farm's computer."
OFFLINE = "Set up offline AI on the farm's computer."
CLAUDE = "The Claude Desktop connector works on the farm's computer."


def _claude_get(sync: Any, h: Any, url: Any) -> None:
    part = url.path[len("/claude/"):]
    if part == "setup":
        return h._send(200, {"config": _connector.desktop_config()})
    if part not in _connector.PARTS:
        return h._send(404, {"error": "not found"})
    kw = {}
    if part == "journal":
        try:
            kw["days"] = int((parse_qs(url.query).get("days") or ["60"])[0])
        except ValueError:
            return h._send(400, {"error": "days is a number"})
    try:
        h._send(200, sync.read(lambda con: _connector.read(con, part, **kw)))
    except _journal.ReaderUnavailable as ex:
        h._send(403, {"error": str(ex), "ai_off": True})


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    p = url.path
    if p == "/ai":
        if h._computers_only(AI_ONLY):
            h._send(200, dict(sync.ai_settings(), on_server=h.on_server))
    elif p == "/journal/offline-ai":   # (docs/JOURNAL.md)
        if h._computers_only(OFFLINE):
            h._send(200, dict(sync.read(_offline_ai.check), on_server=h.on_server))
    elif p == "/import/farmos":
        if h._computers_only("Only the farm's computers can see the farmOS import."):
            h._send(200, dict(_farmos_job.status(sync), on_server=h.on_server))
    elif p.startswith("/claude/"):   # the Claude Desktop connector: never a phone
        if h._computers_only(CLAUDE):
            _claude_get(sync, h, url)
    else:
        return False
    return True


def _offline_post(sync: Any, h: Any, path: str) -> None:
    if not h._computers_only(OFFLINE):
        return
    body = h._json()
    if body is None:
        return
    try:
        if path.endswith("/pull"):
            return h._send(202, _offline_ai.PULL.start(str(body.get("model") or ""), body.get("confirm") is True,
                                                       update=body.get("update") is True))
        if path.endswith("/delete"):
            return h._send(200, sync.write(_offline_ai.delete, str(body.get("model") or ""), body.get("confirm") is True))
        if "auto" in body:
            sync.write(_offline_ai.set_auto_updates, bool(body["auto"]))
        if body.get("check") is True:
            _offline_ai.UPDATES.check(force=True)
        h._send(200, dict(sync.read(_offline_ai.check), on_server=h.on_server))
    except (_s.SyncError, ValueError) as ex:
        h._send(400, {"error": str(ex)})


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path in ("/journal/offline-ai/pull", "/journal/offline-ai/delete", "/journal/offline-ai/updates"):
        _offline_post(sync, h, path)   # only when the farmer asks
        return True
    if path == "/import/farmos":   # read farmOS once, in the background
        if not h._computers_only("Bring in from farmOS on the farm's computer."):   # (a computer's copy never
            return True                                                              # gets here: the server does)
        body = h._json()
        if body is None:
            return True
        try:
            h._send(202, dict(_farmos_job.start(sync, str(body.get("url") or ""), str(body.get("username") or ""),
                                                str(body.get("password") or "")), on_server=h.on_server))
        except _s.SyncError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path == "/ai/key/test":
        if h._computers_only(AI_ONLY) and h._json() is not None:
            h._send(200, _ai.test_key())
        return True
    if path == "/claude/plan":   # Claude Desktop proposes a plan: drafts only
        if not h._computers_only(CLAUDE):
            return True
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.write(_connector.propose, body.get("plan"), body.get("goals") or [],
                                    str(body.get("note") or ""), str(body.get("name") or "")))
        except _journal.ReaderUnavailable as ex:
            h._send(403, {"error": str(ex), "ai_off": True})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_put(sync: Any, h: Any, path: str) -> bool:
    if path not in ("/ai", "/ai/key"):
        return False
    if not h._computers_only(AI_ONLY):
        return True
    body = h._json()
    if body is None:
        return True
    try:
        if path == "/ai/key":
            _ai.set_key(str(body.get("key") or ""))
            h._send(200, dict(sync.ai_settings(), on_server=h.on_server))
        else:
            h._send(200, dict(sync.ai_settings(body), on_server=h.on_server))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    if path != "/ai/key":
        return False
    if h._computers_only(AI_ONLY):
        _ai.forget_key()
        h._send(200, dict(sync.ai_settings(), on_server=h.on_server))
    return True
