"""The engine's routes for the journal (journal.py, daybook.py; the work itself is FarmSync's journal_* methods).
sync.py hands them every request (handle_get, handle_post, handle_put, handle_delete); they answer their own paths and
return False for any other. Offline AI (/journal/offline-ai) is in airoutes.py.

GET    /journal?from=&to=&q=&starred=&kind=&limit=&before=&month=   entries newest first, with what was filed from them
GET    /journal/<uid>/versions          an entry's earlier words
POST   /journal                         a new entry {uid, text, at, photos, starred}
POST   /journal/answer                  answer a question the reader asked {item, option}
POST   /journal/read                    read every entry still waiting
POST   /journal/fill                    write the farm's own days now
POST   /journal/<uid>/read              give an entry no AI read to the reader now
PUT    /journal/auto                    the farm's own days {on, parts}
PUT    /journal/model                   which models read entries, and whether any AI reads the journal
PUT    /journal/<uid>                   change an entry {text, at, starred}
PUT    /journal/<uid>/media?name=&caption=&taken=   a photo or video in an entry (body = the file)
DELETE /journal/<uid>                   delete an entry and undo what it filed (X-Base-Rev: the version seen)"""
import re
from typing import Any
from urllib.parse import parse_qs, unquote

from . import daybook as _daybook
from . import journal as _journal
from . import sync as _s

MEDIA = r"^/journal/([0-9a-zA-Z-]{8,64})/media\?name=([^&]{1,160})(?:&caption=([^&]{0,300}))?(?:&taken=([0-9T:+-]{10,25}))?$"


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    if url.path == "/journal":
        try:
            h._send(200, sync.journal({k: v[0] for k, v in parse_qs(url.query).items()}))
        except (_s.SyncError, ValueError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.fullmatch(r"/journal/([0-9a-zA-Z-]{8,64})/versions", url.path)
    if m:
        try:
            h._send(200, {"versions": sync.read(_journal.versions, m.group(1))})
        except KeyError:
            h._send(404, {"error": "no such entry"})
        return True
    return False


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path == "/journal/read":
        h._send(200, {"waiting": sync.read_waiting()})
        return True
    if path == "/journal/fill":
        h._send(200, sync.write(_daybook.fill))
        return True
    m = re.fullmatch(r"/journal/([0-9a-zA-Z-]{8,64})/read", path)
    if m:
        try:
            h._send(200, sync.journal_read_one(m.group(1)))
        except KeyError:
            h._send(404, {"error": "no such entry, or it was read already"})
        except _s.SyncError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path in ("/journal", "/journal/answer"):
        body = h._json()
        if body is None:
            return True
        device = str(h.headers.get("X-Device", "desktop"))[:64]
        try:
            fn = sync.journal_save if path == "/journal" else sync.journal_answer
            h._send(200, fn(body, device))
        except _s.SyncError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_put(sync: Any, h: Any, path: str) -> bool:
    if path == "/journal/auto":
        body = h._json()
        if body is None:
            return True
        try:
            out = sync.write(_daybook.set_settings, body)
            # the days themselves are written on another thread: not part of this change (nor of its undo)
            sync._watch(lambda: sync.write(_daybook.fill))
            h._send(200, out)
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path == "/journal/model":
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.journal_model(body))
        except _s.SyncError as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.match(MEDIA, path)
    if m:
        raw = h._body(200 * 1024 * 1024)
        if raw is None:
            return True
        try:
            h._send(200, sync.write(_journal.add_media, sync.media_dir, m.group(1), unquote(m.group(2)),
                                    raw, unquote(m.group(3)) if m.group(3) else None, m.group(4)))
        except KeyError:
            h._send(404, {"error": "no such entry"})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.fullmatch(r"/journal/([0-9a-zA-Z-]{8,64})", path)
    if m:
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.journal_change(m.group(1), body))
        except KeyError:
            h._send(404, {"error": "no such entry"})
        except _journal.Stale as ex:  # changed elsewhere since this device saw it: nothing overwritten
            h._send(409, {"error": str(ex)})
        except _s.SyncError as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/journal/([0-9a-zA-Z-]{8,64})$", path)
    if not m:
        return False
    base = str(h.headers.get("X-Base-Rev") or "")[:32] or None
    try:
        h._send(200, sync.write(_journal.delete_entry, m.group(1), base))
    except KeyError:
        h._send(404, {"error": "no such entry"})
    except _journal.Stale as ex:  # changed elsewhere since this device saw it: kept
        h._send(409, {"error": str(ex)})
    return True
