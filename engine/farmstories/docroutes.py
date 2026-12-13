"""The engine's routes for the farm's papers (docs.py, docread.py) and the vault (vault.py). sync.py hands them every
request (handle_get, handle_post, handle_put, handle_delete); they answer their own paths and return False for any other.
The vault answers only this computer (h._here()), never a phone or a server's computers.

GET    /docs?kind=&cert=                the farm's papers
GET    /docs/<uid>/file                 one paper's file (a vault paper only here, only while the vault is open)
GET    /docs/to-check                   papers read into data, waiting for the farmer to check
GET    /land                            land parcels (survey numbers and places only while the vault is open here)
GET    /vault                           is the vault set up, open, and for how long
POST   /vault/setup {password}          gives the recovery key, once
POST   /vault/open {password}, /vault/lock, /vault/recover {recovery_key, password}, /vault/password {old, password}
POST   /docs/<uid>/read {use}           read a paper into data
POST   /docs/<uid>/accept {data}        file what was read; /docs/<uid>/throw drops it
PUT    /docs/upload?name=&kind=&title=&day=&cert_uid=&folder=&tags=&expires_on=&notes=&source=   (body = the file)
PUT    /docs/<uid>                      {title, kind, day, expires_on, cert_uid, tags, status, extracted}
DELETE /docs/<uid>"""
import os
import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import docread as _docread
from . import docs as _docs
from . import journal as _journal
from . import vault as _vault

VAULT = ("/vault/setup", "/vault/open", "/vault/lock", "/vault/recover", "/vault/password")


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    p = url.path
    if p == "/docs":
        q = parse_qs(url.query)
        h._send(200, sync.read(_docs.listing, (q.get("kind") or [""])[0], (q.get("cert") or [""])[0], h._vault_dir()))
        return True
    if p == "/vault":
        h._send(200, sync.read(_vault.status, sync.vault_dir))
        return True
    if p == "/docs/to-check":
        h._send(200, {"papers": sync.read(_docread.to_check, h._vault_dir())})
        return True
    if p == "/land":
        h._send(200, sync.read(_docread.parcels, h._vault_dir()))
        return True
    m = re.match(r"^/docs/([0-9a-f-]{36})/file$", p)
    if m:
        try:
            d = sync.read(_docs.one, m.group(1), h._vault_dir())
            if d["vault"]:
                if not h._here():
                    h._send(403, {"error": "vault papers open only on the farm's own computer"})
                else:
                    h._send_bytes(_docs.vault_bytes(sync.vault_dir, d), _docs.content_type(d))
                return True
            path = _docs.path_of(sync.media_dir, d)
        except KeyError:
            h._send(404, {"error": "not found"})
            return True
        except PermissionError as ex:
            h._send(403, {"error": str(ex)})
            return True
        if not os.path.isfile(path):
            h._send(404, {"error": "the file is missing from the media folder"})
        else:
            h._send_file(path, _docs.content_type(d))
        return True
    return False


def _vault_post(sync: Any, h: Any, path: str) -> None:
    if not h._here():
        return h._send(403, {"error": "the vault opens only on the farm's own computer"})
    body = h._json() if path != "/vault/lock" else {}
    if body is None:
        return
    act = {"/vault/setup": lambda c, p: _vault.set_up(c, p, body.get("password") or ""),
           "/vault/open": lambda c, p: _vault.open_vault(c, p, body.get("password") or ""),
           "/vault/lock": lambda c, p: _vault.lock(c, p),
           "/vault/recover": lambda c, p: _vault.recover(c, p, body.get("recovery_key") or "", body.get("password") or ""),
           "/vault/password": lambda c, p: _vault.change_password(c, p, body.get("old") or "", body.get("password") or "")}[path]
    try:
        h._send(200, sync.write(act, sync.vault_dir))
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    except PermissionError as ex:
        h._send(403, {"error": str(ex)})


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path in VAULT:
        _vault_post(sync, h, path)
        return True
    m = re.match(r"^/docs/([0-9a-f-]{36})/(read|accept|throw)$", path)
    if not m:
        return False
    body = h._json()
    if body is None:
        return True
    uid, act = m.group(1), m.group(2)
    try:
        if act == "read":   # slow: the reader is asked without holding the lock, like the story
            use = str(body.get("use") or "auto")
            if use not in ("auto", "claude", "local"):
                h._send(400, {"error": "use is auto, claude or local"})
                return True
            con = sync._con()
            try:
                h._send(200, _docread.read(con, uid, sync.media_dir, h._vault_dir(), use))
            finally:
                con.close()
        elif act == "accept":
            h._send(200, sync.write(_docread.accept, uid, body.get("data"), h._vault_dir()))
        else:
            h._send(200, sync.write(_docread.throw_away, uid, h._vault_dir()))
    except KeyError:
        h._send(404, {"error": "not found"})
    except PermissionError as ex:
        h._send(403, {"error": str(ex)})
    except _journal.ReaderUnavailable as ex:
        h._send(503, {"error": str(ex)})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_put(sync: Any, h: Any, path: str) -> bool:
    if path.startswith("/docs/upload?"):
        q = {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
        if not q.get("name"):
            h._send(400, {"error": "name the file: ?name=paper.pdf"})
            return True
        raw = h._body(_docs.MAX_BYTES)
        if raw is None:
            return True
        meta = {k: q.get(k) for k in ("kind", "title", "day", "cert_uid", "folder", "expires_on", "notes", "source")}
        meta["tags"] = [t for t in (q.get("tags") or "").split(",") if t]
        try:
            h._send(200, sync.write(_docs.add, sync.media_dir, meta, q["name"][:160], raw, h._vault_dir()))
        except PermissionError as ex:
            h._send(403, {"error": str(ex)})
        except ValueError as ex:
            h._send(400, {"error": str(ex)})
        return True
    m = re.match(r"^/docs/([0-9a-f-]{36})$", path)
    if not m:
        return False
    body = h._json()
    if body is None:
        return True
    try:
        h._send(200, sync.write(_docs.change, m.group(1), body, h._vault_dir(), sync.media_dir))
    except KeyError:
        h._send(404, {"error": "not found"})
    except PermissionError as ex:
        h._send(403, {"error": str(ex)})
    except ValueError as ex:
        h._send(400, {"error": str(ex)})
    return True


def handle_delete(sync: Any, h: Any, path: str) -> bool:
    m = re.match(r"^/docs/([0-9a-f-]{36})$", path)
    if not m:
        return False
    try:
        h._send(200, sync.write(_docs.remove, m.group(1)))
    except KeyError:
        h._send(404, {"error": "not found"})
    return True
