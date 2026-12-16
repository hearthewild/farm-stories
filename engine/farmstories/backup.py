"""Backups of the farm: the farm file, and (each one by choice) its photos, videos, documents and vault papers,
packed into one encrypted file in a folder that a cloud app (Google Drive, iCloud Drive, Dropbox, OneDrive) syncs.

What is backed up:
- <farm>.gpkg, the farm file itself: a GeoPackage (an SQLite database) holding every record, always.
- <farm>.media: photos, videos and documents (papers, bills' PDFs, readings), each kind only if chosen.
- <farm>.vault: the vault's papers, already encrypted with the vault password, if chosen.

How it is locked: the farmer chooses a backup password. scrypt turns it and a random salt into a 256-bit key; the
backup is a zip, encrypted in 1 MiB pieces with AES-256-GCM. Each piece is bound to the header, its number and
whether it is the last, so a piece can't be swapped, reordered or cut off unnoticed. The password is never kept;
the key is kept in a private file in the farmer's own folder (never in the farm folder, never in a backup), so
backups can run on their own. Without the password a backup can't be opened, and the page says so.

File: farm-stories-YYYYMMDD-HHMM-<tag>.fsb, the tag six letters from the farm's backup key (its salt), so farms
sharing a folder never overwrite or clean up each other's backups. Older backups have no tag.
  b"FSB1" | header length (4, big-endian) | header (JSON: format, salt, scrypt, piece size, made, what's in it)
  then pieces: length (4) | nonce (12) | ciphertext. The farm's name is only inside, never in the header or file name.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import struct
import tempfile
import threading
import zipfile
from typing import Any, Dict, Iterator, List, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import places as _places

MAGIC = b"FSB1"
PIECE = 1 << 20
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
MIN_PASSWORD = 10
NAME_RE = re.compile(r"^farm-stories-\d{8}-\d{4}(-[0-9a-f]{6})?\.fsb$")
EVERY = {"off": None, "daily": dt.timedelta(days=1), "weekly": dt.timedelta(days=7)}
PHOTO = {"jpg", "jpeg", "png", "heic", "heif", "webp", "gif", "tif", "tiff", "bmp"}
VIDEO = {"mp4", "mov", "m4v", "webm", "3gp", "avi", "mkv"}
KINDS = ("photos", "videos", "docs", "vault")
DEFAULTS = {"folder": None, "every": "daily", "keep": 10, "photos": True, "videos": True, "docs": True, "vault": True}
_running = threading.Lock()
# the backup being made now, for Settings to show: {stage, done, total} in bytes (empty when none is running)
PROGRESS: Dict[str, Any] = {}


class BackupError(ValueError):
    pass


# ------------------------------------------------------------------ settings and the kept key
def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _put(con: sqlite3.Connection, k: str, v: Any) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)", (k, json.dumps(v)))
    con.commit()


def key_path(farm_path: str, home: Optional[str] = None) -> str:
    """Where this farm's backup key is kept: the farmer's own config folder, private to them (~/.config/farmstories
    on a Mac or Linux, %APPDATA%\\Farm Stories on Windows). On Windows C:\\Farm and c:/farm find the same key."""
    fid = hashlib.sha256(_places.same_file_key(farm_path).encode()).hexdigest()[:16]
    return os.path.join(_places.private_dir(".config/farmstories", home), "backup-keys", fid + ".key")


def _derive(password: str, salt: bytes, sc: Dict[str, int]) -> bytes:
    return Scrypt(salt=salt, length=32, n=sc["n"], r=sc["r"], p=sc["p"]).derive(password.encode("utf-8"))


def _load_key(farm_path: str, home: Optional[str] = None) -> Optional[Tuple[bytes, bytes, Dict[str, int]]]:
    try:
        with open(key_path(farm_path, home), encoding="utf-8") as f:
            k = json.load(f)
        return bytes.fromhex(k["key"]), bytes.fromhex(k["salt"]), k["scrypt"]
    except (OSError, ValueError, KeyError):
        return None


def settings(con: sqlite3.Connection, farm_path: str, home: Optional[str] = None) -> Dict[str, Any]:
    s = dict(DEFAULTS, **json.loads(_meta(con, "backup") or "{}"))
    s["password_set"] = _load_key(farm_path, home) is not None
    s["status"] = json.loads(_meta(con, "backup_status") or "{}")
    if _running.locked():
        s["status"]["running"] = True
        s["status"]["progress"] = dict(PROGRESS)
    elif s["status"].get("running"):
        s["status"]["running"] = False   # a backup cut off (the app closed): not running any more
    s["sizes"] = sizes(farm_path)
    s["suggested"] = cloud_folders(home)
    s["backups"] = listing(s.get("folder"))
    s["next"] = _next(s)
    back = json.loads(_meta(con, "restored") or "{}")
    if back.get("was") and not back.get("seen"):   # this farm came from a backup and may live on elsewhere: said until OK'd
        s["restored"] = {k: back.get(k) for k in ("at", "made", "was")}
    return s


def save(con: sqlite3.Connection, farm_path: str, body: Dict[str, Any], home: Optional[str] = None) -> Dict[str, Any]:
    """Change the settings. A `password` (typed by the farmer) makes a new key: later backups use it; older backups
    still need the password they were made with."""
    s = dict(DEFAULTS, **json.loads(_meta(con, "backup") or "{}"))
    if "folder" in body:
        folder = (str(body.get("folder") or "").strip()) or None
        if folder:
            folder = os.path.abspath(os.path.expanduser(folder))
            farm_dir = os.path.dirname(os.path.abspath(farm_path))
            if _places.inside(folder, farm_dir):  # also right on Windows, where the folder may be on another drive
                raise BackupError("choose a folder outside the farm's own folder")
        s["folder"] = folder
    if "every" in body:
        if body["every"] not in EVERY:
            raise BackupError("every can be: off, daily, weekly")
        s["every"] = body["every"]
    if "keep" in body:
        try:
            s["keep"] = max(1, min(100, int(body["keep"])))
        except (TypeError, ValueError):
            raise BackupError("keep should be a number of backups")
    for k in KINDS:
        if k in body:
            s[k] = bool(body[k])
    if body.get("restored_seen"):
        con.execute("UPDATE farm_meta SET value=json_set(value, '$.seen', 1) WHERE key='restored'")
    if body.get("password") is not None:
        pw = str(body["password"])
        if len(pw) < MIN_PASSWORD:
            raise BackupError("the backup password needs at least %d characters" % MIN_PASSWORD)
        salt = secrets.token_bytes(16)
        p = key_path(farm_path, home)
        os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        fd = os.open(p + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"key": _derive(pw, salt, SCRYPT).hex(), "salt": salt.hex(), "scrypt": SCRYPT}, f)
        os.replace(p + ".new", p)
    _put(con, "backup", s)
    return settings(con, farm_path, home)


def _next(s: Dict[str, Any]) -> Optional[str]:
    gap = EVERY.get(s.get("every") or "off")
    if not gap or not s.get("folder") or not s.get("password_set"):
        return None
    last = (s.get("status") or {}).get("last_ok")
    if not last:
        return "now"
    return (dt.datetime.fromisoformat(last) + gap).isoformat(timespec="minutes")


def due(con: sqlite3.Connection, farm_path: str, now: Optional[dt.datetime] = None, home: Optional[str] = None) -> bool:
    s = settings(con, farm_path, home)
    n = _next(s)
    if not n:
        return False
    if n == "now":
        return True
    now = now or dt.datetime.now()
    tried = (s["status"] or {}).get("last_try")
    if tried and (s["status"] or {}).get("error") and now - dt.datetime.fromisoformat(tried) < dt.timedelta(hours=1):
        return False                                     # after a failure, try again an hour later
    return now >= dt.datetime.fromisoformat(n)


# ------------------------------------------------------------------ what there is to back up
def _kind(rel: str) -> str:
    ext = rel.rsplit(".", 1)[-1].lower() if "." in rel else ""
    if rel.replace(os.sep, "/").startswith("docs/"):
        return "docs"
    return "photos" if ext in PHOTO else "videos" if ext in VIDEO else "docs"


def _files(farm_path: str) -> Iterator[Tuple[str, str, str]]:
    """(kind, path on disk, path in the backup) for every file beside the farm file."""
    base = os.path.splitext(farm_path)[0]
    for part, kind in ((".media", None), (".vault", "vault")):
        root = base + part
        if not os.path.isdir(root):
            continue
        for d, _, names in os.walk(root):
            for n in sorted(names):
                if n.startswith("."):
                    continue
                full = os.path.join(d, n)
                rel = os.path.relpath(full, root)
                yield (kind or _kind(rel)), full, "farm%s/%s" % (part, rel.replace(os.sep, "/"))


def sizes(farm_path: str) -> Dict[str, Dict[str, int]]:
    out = {k: {"files": 0, "bytes": 0} for k in ("farm",) + KINDS}
    try:
        out["farm"] = {"files": 1, "bytes": os.path.getsize(farm_path)}
    except OSError:
        pass
    for kind, full, _ in _files(farm_path):
        try:
            out[kind]["bytes"] += os.path.getsize(full)
            out[kind]["files"] += 1
        except OSError:
            pass
    return out


def drive_ready(folder: str, volumes: str = "/Volumes", windows: Optional[bool] = None) -> None:
    """A folder on a plugged-in drive (/Volumes/<drive>/... on a Mac, E:\\... on Windows) is only used while that
    drive is there: otherwise a Mac would write the backup onto its own disk under the drive's name."""
    try:
        rel = os.path.relpath(os.path.abspath(folder), volumes)
    except ValueError:  # Windows: the folder is on another drive than `volumes`
        rel = os.pardir
    if not rel.startswith(".."):
        drive = os.path.join(volumes, rel.split(os.sep)[0])
        if not os.path.ismount(drive) and os.path.realpath(drive) != "/":
            raise BackupError("the drive %s is not plugged in; the backup will be made when it is" % os.path.basename(drive))
        return
    if _places.IS_WINDOWS if windows is None else windows:
        root = _places.drive_root(folder)
        if root and not os.path.isdir(root):
            if root.startswith("\\\\"):
                raise BackupError("the shared folder %s can't be reached; the backup will be made when it can" % root.rstrip("\\"))
            raise BackupError("the drive %s is not plugged in; the backup will be made when it is" % root.rstrip("\\"))


def cloud_folders(home: Optional[str] = None, volumes: str = "/Volumes", env: Optional[Dict[str, str]] = None,
                  drives: Optional[List[Dict[str, str]]] = None) -> List[Dict[str, str]]:
    """Places on this computer for backups to go: folders a cloud app keeps in step, and drives plugged into it.
    On a Mac: ~/Library/CloudStorage, iCloud Drive and /Volumes. On Windows: the OneDrive folders Windows names in
    %OneDrive% and %OneDriveCommercial%, iCloud for Windows (~/iCloudDrive), Google Drive's own drive letter, and the
    other drives (E:, a USB disk, a network drive). Dropbox, OneDrive, Google Drive and Box in the home folder on both."""
    h = home or os.path.expanduser("~")
    env = os.environ if env is None else env
    found: List[Dict[str, str]] = []
    cs = os.path.join(h, "Library", "CloudStorage")
    if os.path.isdir(cs):
        for n in sorted(os.listdir(cs)):
            p = os.path.join(cs, n)
            if n.startswith("GoogleDrive-") and os.path.isdir(os.path.join(p, "My Drive")):
                found.append({"name": "Google Drive (%s)" % n[len("GoogleDrive-"):], "path": os.path.join(p, "My Drive", "Farm Stories backups")})
            elif n.startswith(("Dropbox", "OneDrive", "Box")) and os.path.isdir(p):
                found.append({"name": n.split("-")[0], "path": os.path.join(p, "Farm Stories backups")})
    icloud = os.path.join(h, "Library", "Mobile Documents", "com~apple~CloudDocs")
    if os.path.isdir(icloud):
        found.append({"name": "iCloud Drive", "path": os.path.join(icloud, "Farm Stories backups")})
    for var, name in (("OneDriveConsumer", "OneDrive"), ("OneDrive", "OneDrive"), ("OneDriveCommercial", "OneDrive (work)")):
        p = env.get(var)
        if p and os.path.isdir(p) and not any(_places.inside(f["path"], p) for f in found):
            found.append({"name": name, "path": os.path.join(p, "Farm Stories backups")})
    if os.path.isdir(os.path.join(h, "iCloudDrive")) and not any(f["name"] == "iCloud Drive" for f in found):
        found.append({"name": "iCloud Drive", "path": os.path.join(h, "iCloudDrive", "Farm Stories backups")})
    for n in ("Dropbox", "OneDrive", "Google Drive", "Box"):
        p = os.path.join(h, n)
        if os.path.isdir(p) and not any(f["name"].startswith(n.split()[0]) for f in found):
            found.append({"name": n, "path": os.path.join(p, "Farm Stories backups")})
    if os.path.isdir(volumes):
        for n in sorted(os.listdir(volumes)):
            p = os.path.join(volumes, n)
            # the computer's own disk shows up here as a link to "/"; skip it, hidden entries and recovery
            if n.startswith(".") or n in ("Recovery", "Preboot", "VM") or os.path.realpath(p) == "/" or not os.path.isdir(p):
                continue
            found.append({"name": "%s (drive)" % n, "path": os.path.join(p, "Farm Stories backups"), "drive": "1"})
    for d in (_places.windows_drives() if drives is None else drives):
        r, letter = d["root"], d["root"].rstrip("\\/")
        if os.path.isdir(os.path.join(r, "My Drive")):  # Google Drive for desktop on Windows: a drive of its own (G:)
            found.append({"name": "Google Drive (%s)" % letter, "path": os.path.join(r, "My Drive", "Farm Stories backups")})
        else:
            found.append({"name": "%s (%s)" % (letter, "network drive" if d.get("kind") == "network" else "drive"),
                          "path": os.path.join(r, "Farm Stories backups"), "drive": "1"})
    return found


def listing(folder: Optional[str]) -> List[Dict[str, Any]]:
    if not folder or not os.path.isdir(folder):
        return []
    out = []
    for n in sorted(os.listdir(folder), reverse=True):
        if NAME_RE.match(n):
            p = os.path.join(folder, n)
            try:
                h = read_header(p)
            except (OSError, BackupError):
                h = {}
            out.append({"file": n, "bytes": os.path.getsize(p), "made": h.get("made"), "has": h.get("has")})
    return out


# ------------------------------------------------------------------ the encrypted stream
class _Sealer:
    """A write-only file that encrypts what is written, piece by piece, into `out`."""

    def __init__(self, out, key: bytes, head: bytes) -> None:
        self.out, self.aes, self.head, self.buf, self.n, self.size = out, AESGCM(key), head, bytearray(), 0, 0

    def _seal(self, chunk: bytes, last: bool) -> None:
        nonce = secrets.token_bytes(12)
        ct = self.aes.encrypt(nonce, chunk, self.head + struct.pack(">Q?", self.n, last))
        self.out.write(struct.pack(">I", len(ct)) + nonce + ct)
        self.n += 1

    def write(self, b) -> int:
        self.buf += b
        self.size += len(b)
        while len(self.buf) > PIECE:
            self._seal(bytes(self.buf[:PIECE]), False)
            del self.buf[:PIECE]
        return len(b)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self._seal(bytes(self.buf), True)
        self.buf = bytearray()


def read_header(path: str) -> Dict[str, Any]:
    with open(path, "rb") as f:
        if f.read(4) != MAGIC:
            raise BackupError("this is not a Farm Stories backup")
        (n,) = struct.unpack(">I", f.read(4))
        return json.loads(f.read(n))


def _open_pieces(path: str, key: bytes, out) -> None:
    with open(path, "rb") as f:
        if f.read(4) != MAGIC:
            raise BackupError("this is not a Farm Stories backup")
        (n,) = struct.unpack(">I", f.read(4))
        head = f.read(n)
        aes, i, last = AESGCM(key), 0, False
        while not last:
            raw = f.read(4)
            if len(raw) < 4:
                raise BackupError("the backup is cut short: it was not copied whole")
            (ln,) = struct.unpack(">I", raw)
            nonce, ct = f.read(12), f.read(ln)
            for flag in (False, True):
                try:
                    out.write(aes.decrypt(nonce, ct, head + struct.pack(">Q?", i, flag)))
                    last = flag
                    break
                except InvalidTag:
                    continue
            else:
                raise BackupError("wrong password, or the backup was changed or damaged" if i == 0 else
                                  "the backup was changed or damaged at piece %d" % i)
            i += 1
        if f.read(1):
            raise BackupError("the backup has something added after its end")


# ------------------------------------------------------------------ making one
def run(farm_path: str, home: Optional[str] = None, now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """Make one backup now (one at a time). Returns what was written; the status is kept in the farm file."""
    if not _running.acquire(blocking=False):
        raise BackupError("a backup is already being made")
    now = now or dt.datetime.now()
    con = sqlite3.connect(farm_path, timeout=30)
    try:
        s = dict(DEFAULTS, **json.loads(_meta(con, "backup") or "{}"))
        status = json.loads(_meta(con, "backup_status") or "{}")
        status.update(last_try=now.isoformat(timespec="minutes"), running=True, error=None)
        _put(con, "backup_status", status)
        PROGRESS.clear()
        PROGRESS.update(stage="starting", done=0, total=0)
        try:
            out = _make(farm_path, s, home, now)
            status.update(last_ok=now.isoformat(timespec="minutes"), file=out["file"], bytes=out["bytes"],
                          has=out["has"], counts=out["counts"], removed=out["removed"])
        except Exception as ex:  # noqa: BLE001 - kept for Settings to show
            status["error"] = str(ex)
            raise
        finally:
            status["running"] = False
            PROGRESS.clear()
            _put(con, "backup_status", status)
        return out
    finally:
        con.close()
        _running.release()


def _make(farm_path: str, s: Dict[str, Any], home: Optional[str], now: dt.datetime) -> Dict[str, Any]:
    folder = s.get("folder")
    if not folder:
        raise BackupError("choose a folder for the backups first")
    k = _load_key(farm_path, home)
    if not k:
        raise BackupError("set a backup password first")
    key, salt, sc = k
    PROGRESS["stage"] = "checking the drive"
    drive_ready(folder)
    os.makedirs(folder, exist_ok=True)
    has = ["farm"] + [x for x in KINDS if s.get(x)]
    name = "farm-stories-%s-%s.fsb" % (now.strftime("%Y%m%d-%H%M"), hashlib.sha256(salt).hexdigest()[:6])
    head = json.dumps({"format": 1, "salt": salt.hex(), "scrypt": sc, "piece": PIECE,
                       "made": now.isoformat(timespec="minutes"), "has": has}).encode()
    counts = {x: 0 for x in has}
    tmp_dir = tempfile.mkdtemp(prefix="fs-backup-")
    part = os.path.join(folder, "." + name + ".part")
    try:
        snap = os.path.join(tmp_dir, "farm.gpkg")
        PROGRESS["stage"] = "copying the farm file"
        src = sqlite3.connect(farm_path, timeout=30)
        dst = sqlite3.connect(snap)
        try:
            src.backup(dst)                  # a consistent copy, even while the farm is being written to
        finally:
            dst.close()
            src.close()
        todo = [(kind, full, arc) for kind, full, arc in _files(farm_path) if kind in has]
        sz = lambda f: os.path.getsize(f) if os.path.exists(f) else 0  # noqa: E731
        PROGRESS.update(total=sz(snap) + sum(sz(f) for _k, f, _a in todo), done=0)
        with open(part, "wb") as raw:
            raw.write(MAGIC + struct.pack(">I", len(head)) + head)
            sealer = _Sealer(raw, key, head)
            with zipfile.ZipFile(sealer, "w", allowZip64=True) as z:  # type: ignore[arg-type]
                z.writestr("manifest.json", json.dumps({"farm_file": os.path.basename(farm_path), "made": now.isoformat(),
                                                        "has": has}), zipfile.ZIP_DEFLATED)
                PROGRESS["stage"] = "the farm file"
                z.write(snap, "farm.gpkg", zipfile.ZIP_DEFLATED)
                counts["farm"] = 1
                PROGRESS["done"] = sz(snap)
                for kind, full, arc in todo:
                    PROGRESS["stage"] = kind
                    z.write(full, arc, zipfile.ZIP_STORED if kind in ("photos", "videos", "vault") else zipfile.ZIP_DEFLATED)
                    counts[kind] += 1
                    PROGRESS["done"] = PROGRESS.get("done", 0) + sz(full)
            sealer.close()
        os.replace(part, os.path.join(folder, name))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if os.path.exists(part):
            os.remove(part)
    removed = []
    # the oldest of THIS farm's backups beyond the number to keep (one made with its key); another farm's in the same
    # folder, or one made before the password changed, is never removed here
    mine = []
    for b in listing(folder):
        try:
            if read_header(os.path.join(folder, b["file"])).get("salt") == salt.hex():
                mine.append(b)
        except (OSError, BackupError):
            pass
    for b in mine[int(s.get("keep") or 10):]:
        os.remove(os.path.join(folder, b["file"]))
        removed.append(b["file"])
    return {"file": name, "folder": folder, "bytes": os.path.getsize(os.path.join(folder, name)), "has": has,
            "counts": counts, "removed": removed}


# ------------------------------------------------------------------ checking and restoring
def _key_for(path: str, password: Optional[str], farm_path: Optional[str], home: Optional[str]) -> bytes:
    h = read_header(path)
    if password:
        return _derive(password, bytes.fromhex(h["salt"]), h["scrypt"])
    k = _load_key(farm_path, home) if farm_path else None
    if k and k[1].hex() == h["salt"]:
        return k[0]
    raise BackupError("this backup was made with another password: type it to open the backup")


def mark_restored(farm_file: str, made: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """A farm file just back from a backup becomes a farm of its own here: it takes changes again, though the farm had
    moved to a server by the time of the backup. Its new id tells the phones to send again what the backup is too old
    for (phonefarm.restored_id). Returns where the farm was when that is somewhere else: it may still be alive there."""
    from . import homecopy as _hc
    con = sqlite3.connect(farm_file)
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='farm_meta'").fetchone():
            return None
        home = _hc.home_of(con, "")
        was = None
        if home["where"] == "server" or (home["where"] and home.get("name") not in (None, _hc.computer_name())):
            was = {k: home.get(k) for k in ("where", "name", "since")}
        if home["where"]:
            _put(con, "home", {k: v for k, v in home.items() if k not in ("where", "device", "name", "since")})
        _put(con, "restored", {"id": secrets.token_hex(8), "made": made, "was": was,
                               "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        return was
    finally:
        con.close()


def restore(path: str, dest_parent: str, password: Optional[str] = None, farm_path: Optional[str] = None,
            home: Optional[str] = None, now: Optional[dt.datetime] = None) -> Dict[str, Any]:
    """Unpack a backup into a new folder (nothing is overwritten): open the farm file there to check it, then use it."""
    key = _key_for(path, password, farm_path, home)
    now = now or dt.datetime.now()
    dest = os.path.join(dest_parent, "Restored farm %s" % now.strftime("%Y-%m-%d %H%M"))
    if os.path.exists(dest):
        raise BackupError("%s is already there" % dest)
    with tempfile.TemporaryFile() as plain:
        _open_pieces(path, key, plain)
        plain.seek(0)
        with zipfile.ZipFile(plain) as z:
            man = json.loads(z.read("manifest.json"))
            farm_file = os.path.basename(man.get("farm_file") or "farm.gpkg")
            stem = os.path.splitext(farm_file)[0]
            os.makedirs(dest)
            n = 0
            for info in z.infolist():
                name = info.filename
                if name == "manifest.json" or name.endswith("/"):
                    continue
                parts = name.split("/")
                if any(p in ("", ".", "..") for p in parts) or name.startswith("/"):
                    raise BackupError("the backup holds a path that is not allowed: %s" % name)
                top = parts[0]
                if top == "farm.gpkg":
                    target = os.path.join(dest, farm_file)
                elif top in ("farm.media", "farm.vault"):
                    target = os.path.join(dest, stem + top[4:], *parts[1:])
                else:
                    continue
                if not _places.inside(target, dest):  # Windows reads \ and C: in a name as a way out of the folder
                    raise BackupError("the backup holds a path that is not allowed: %s" % name)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
                n += 1
    con = sqlite3.connect(os.path.join(dest, farm_file))
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    if ok != "ok":
        raise BackupError("the restored farm file did not pass its check: %s" % ok)
    was = mark_restored(os.path.join(dest, farm_file), man.get("made"))
    return {"was": was, "folder": dest, "farm_file": os.path.join(dest, farm_file), "files": n, "has": man.get("has"), "made": man.get("made")}


def check(path: str, password: Optional[str] = None, farm_path: Optional[str] = None, home: Optional[str] = None) -> Dict[str, Any]:
    """Open a backup all the way through without unpacking it: the password is right and nothing is damaged."""
    key = _key_for(path, password, farm_path, home)

    class _Count:
        n = 0

        def write(self, b: bytes) -> None:
            self.n += len(b)
    c = _Count()
    _open_pieces(path, key, c)
    return {"ok": True, "bytes": c.n, **read_header(path)}
