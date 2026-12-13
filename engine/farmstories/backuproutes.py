"""The engine's routes for backups (backup.py) and email alerts (mail.py). sync.py hands them every request (handle_get,
handle_post, handle_put); they answer their own paths and return False for any other.

GET  /backup                            where backups go, how often, what's in them, the last one and those kept
GET  /mail                              email alert settings (never the password)
GET  /mail/preview                      what would be sent now
POST /backup/run                        a backup now
POST /backup/check {file, password?}    is a backup whole, and what's in it
POST /backup/restore {file, password?}  the farm back from a backup
POST /mail/test                         send a test
PUT  /backup                            {folder, every, keep, photos, videos, docs, vault, password}
PUT  /mail                              the settings (the farmer types the password)"""
import os
from smtplib import SMTPException
from typing import Any

from . import backup as _backup
from . import mail as _mail


def handle_get(sync: Any, h: Any, url: Any) -> bool:
    if url.path == "/mail":
        h._send(200, sync.read(_mail.settings))
    elif url.path == "/backup":
        h._send(200, sync.read(_backup.settings, sync.farm_path))
    elif url.path == "/mail/preview":
        h._send(200, {"alerts": sync.read(_mail.alerts)})
    else:
        return False
    return True


def handle_post(sync: Any, h: Any, path: str) -> bool:
    if path in ("/backup/run", "/backup/check", "/backup/restore"):
        body = h._json() if path != "/backup/run" else {}
        if body is None:
            return True
        if path == "/backup/run":
            h._send(200, sync.backup_now())
            return True
        folder = sync.read(_backup.settings, sync.farm_path).get("folder") or ""
        name = str(body.get("file") or "")
        if not _backup.NAME_RE.match(name) or not os.path.isfile(os.path.join(folder, name)):
            h._send(404, {"error": "no such backup in the backup folder"})
            return True
        try:
            p, pw = os.path.join(folder, name), (body.get("password") or None)
            if path == "/backup/check":
                h._send(200, _backup.check(p, pw, sync.farm_path))
            else:
                h._send(200, _backup.restore(p, os.path.dirname(os.path.abspath(sync.farm_path)), pw, sync.farm_path))
        except (_backup.BackupError, OSError, ValueError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path == "/mail/test":
        try:
            h._send(200, sync.write(_mail.test))
        except (ValueError, OSError, SMTPException) as ex:
            h._send(400, {"error": "couldn't send: %s" % ex})
        return True
    return False


def handle_put(sync: Any, h: Any, path: str) -> bool:
    if path == "/backup":
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.write(_backup.save, sync.farm_path, body))
        except (_backup.BackupError, OSError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    if path == "/mail":
        body = h._json()
        if body is None:
            return True
        try:
            h._send(200, sync.write(_mail.save_settings, body))
        except (ValueError, TypeError) as ex:
            h._send(400, {"error": str(ex)})
        return True
    return False
