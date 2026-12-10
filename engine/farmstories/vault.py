"""The locked vault for papers that name owners, survey numbers or other people: patta, chitta, FMB, EC, deeds, tax
receipts, association and community lists.

How it is locked:
- A random 256-bit master key encrypts each paper's own random key (AES-256-GCM); each paper's key encrypts the
  paper and, separately, its title and file name. So a paper's name is as private as the paper.
- The master key is kept only wrapped twice: by a key made from the farmer's password (scrypt) and by a one-time
  recovery key shown when the vault is set up. Neither the password nor the master key is ever written down here.
- Opening the vault holds the master key in this process's memory for 15 minutes (each use extends it); Lock, or
  stopping the farm server, forgets it.
- A forgotten password and a lost recovery key cannot be got round: the papers stay locked for ever.

Files: <farm>.vault/<uid>.fsv
  b"FSV1" | key nonce (12) | wrapped key (48) | meta length (4, big-endian) | meta nonce (12) | meta | data nonce (12) | data
The paper's uid is bound into every encryption, so a file can't be swapped for another.
"""
import base64
import datetime as dt
import json
import os
import re
import secrets
import sqlite3
import struct
import threading
import time
from typing import Any, Dict, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"FSV1"
OPEN_FOR = 15 * 60
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
MIN_PASSWORD = 10
_lock = threading.Lock()
_open: Dict[str, Any] = {}  # vault path -> (master key, until)


class Locked(PermissionError):
    pass


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _b(x: bytes) -> str:
    return base64.b64encode(x).decode()


def _u(x: str) -> bytes:
    return base64.b64decode(x)


def _kek(secret: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(secret.encode("utf-8"))


def _wrap(kek: bytes, key: bytes, aad: bytes) -> Dict[str, str]:
    nonce = os.urandom(12)
    return {"nonce": _b(nonce), "ct": _b(AESGCM(kek).encrypt(nonce, key, aad))}


def _unwrap(kek: bytes, w: Dict[str, str], aad: bytes) -> bytes:
    return AESGCM(kek).decrypt(_u(w["nonce"]), _u(w["ct"]), aad)


def _meta(con: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='vault'").fetchone()
    return json.loads(r[0]) if r else None


def _check_password(pw: str) -> None:
    if not isinstance(pw, str) or len(pw) < MIN_PASSWORD:
        raise ValueError("the vault password needs at least %d characters" % MIN_PASSWORD)
    if len(pw) > 1024:
        raise ValueError("that password is too long")


def _recovery_text(raw: bytes) -> str:
    s = base64.b32encode(raw).decode().rstrip("=")
    return "-".join(s[i:i + 4] for i in range(0, len(s), 4))


def _recovery_raw(text: str) -> str:
    return re.sub(r"[^A-Z2-7]", "", (text or "").upper())


def status(con: sqlite3.Connection, path: str) -> Dict[str, Any]:
    m = _meta(con)
    with _lock:
        held = _open.get(path)
        left = int(held[1] - time.time()) if held and held[1] > time.time() else 0
        if held and not left:
            _open.pop(path, None)
    return {"set_up": bool(m), "open": left > 0, "seconds_left": left, "created": (m or {}).get("created"),
            "papers": con.execute("SELECT count(*) FROM docs WHERE vault=1 AND deleted_at IS NULL").fetchone()[0]}


def set_up(con: sqlite3.Connection, path: str, password: str) -> Dict[str, Any]:
    """Make the vault. Returns the recovery key, shown this once."""
    if _meta(con):
        raise ValueError("the vault is already set up")
    _check_password(password)
    master, rec = os.urandom(32), os.urandom(20)
    salt, rsalt = os.urandom(16), os.urandom(16)
    m = {"v": 1, "created": _now(), "kdf": dict(SCRYPT, salt=_b(salt)), "rkdf": dict(SCRYPT, salt=_b(rsalt)),
         "by_password": _wrap(_kek(password, salt, **SCRYPT), master, b"password"),
         "by_recovery": _wrap(_kek(_recovery_raw(_recovery_text(rec)), rsalt, **SCRYPT), master, b"recovery")}
    con.execute("INSERT INTO farm_meta VALUES ('vault', ?)", (json.dumps(m),))
    con.commit()
    os.makedirs(path, exist_ok=True)
    _hold(path, master)
    return {"recovery_key": _recovery_text(rec), **status(con, path)}


def _hold(path: str, master: bytes) -> None:
    with _lock:
        _open[path] = (master, time.time() + OPEN_FOR)


def open_vault(con: sqlite3.Connection, path: str, password: str) -> Dict[str, Any]:
    m = _meta(con)
    if not m:
        raise ValueError("the vault isn't set up yet")
    k = m["kdf"]
    try:
        master = _unwrap(_kek(password or "", _u(k["salt"]), k["n"], k["r"], k["p"]), m["by_password"], b"password")
    except InvalidTag:
        time.sleep(1)  # a little slower for anyone guessing
        raise PermissionError("that isn't the vault password")
    _hold(path, master)
    return status(con, path)


def lock(con: sqlite3.Connection, path: str) -> Dict[str, Any]:
    with _lock:
        _open.pop(path, None)
    return status(con, path)


def recover(con: sqlite3.Connection, path: str, recovery_key: str, new_password: str) -> Dict[str, Any]:
    """Forgotten password: the recovery key sets a new one. The recovery key stays the same."""
    m = _meta(con)
    if not m:
        raise ValueError("the vault isn't set up yet")
    _check_password(new_password)
    k = m["rkdf"]
    try:
        master = _unwrap(_kek(_recovery_raw(recovery_key), _u(k["salt"]), k["n"], k["r"], k["p"]), m["by_recovery"], b"recovery")
    except InvalidTag:
        time.sleep(1)
        raise PermissionError("that isn't the recovery key")
    return _set_password(con, path, m, master, new_password)


def change_password(con: sqlite3.Connection, path: str, old: str, new: str) -> Dict[str, Any]:
    _check_password(new)
    open_vault(con, path, old)
    return _set_password(con, path, _meta(con), _master(path), new)


def _set_password(con, path, m, master, password) -> Dict[str, Any]:
    salt = os.urandom(16)
    m["kdf"] = dict(SCRYPT, salt=_b(salt))
    m["by_password"] = _wrap(_kek(password, salt, **SCRYPT), master, b"password")
    con.execute("UPDATE farm_meta SET value=? WHERE key='vault'", (json.dumps(m),))
    con.commit()
    _hold(path, master)
    return status(con, path)


def _master(path: str) -> bytes:
    with _lock:
        held = _open.get(path)
        if not held or held[1] <= time.time():
            _open.pop(path, None)
            raise Locked("the vault is locked: open it with its password")
        _open[path] = (held[0], time.time() + OPEN_FOR)  # each use keeps it open a little longer
        return held[0]


def is_open(path: str) -> bool:
    try:
        _master(path)
        return True
    except Locked:
        return False


def seal(path: str, uid: str, data: bytes, meta: Dict[str, Any]) -> str:
    """Encrypt one paper and its title and name. Returns its file name in the vault."""
    master = _master(path)
    if not re.match(r"^[0-9a-f-]{36}$", uid):
        raise ValueError("bad paper id")
    aad = uid.encode()
    key = os.urandom(32)
    kn, mn, dn = os.urandom(12), os.urandom(12), os.urandom(12)
    wrapped = AESGCM(master).encrypt(kn, key, aad + b"|key")
    mct = AESGCM(key).encrypt(mn, json.dumps(meta, ensure_ascii=False).encode(), aad + b"|meta")
    dct = AESGCM(key).encrypt(dn, data, aad + b"|data")
    os.makedirs(path, exist_ok=True)
    name = "%s.fsv" % uid
    dest = os.path.join(path, name)
    with open(dest + ".part", "wb") as f:
        f.write(MAGIC + kn + wrapped + struct.pack(">I", len(mct)) + mn + mct + dn + dct)
    os.replace(dest + ".part", dest)
    return name


def _read(path: str, uid: str, name: str, data: bool):
    if not re.match(r"^[0-9a-f-]{36}\.fsv$", name or ""):
        raise ValueError("bad vault file name")
    master = _master(path)
    aad = uid.encode()
    with open(os.path.join(path, name), "rb") as f:
        head = f.read(4 + 12 + 48 + 4)
        if head[:4] != MAGIC:
            raise ValueError("not a vault file")
        kn, wrapped, (mlen,) = head[4:16], head[16:64], struct.unpack(">I", head[64:68])
        key = AESGCM(master).decrypt(kn, wrapped, aad + b"|key")
        mn = f.read(12)
        meta = json.loads(AESGCM(key).decrypt(mn, f.read(mlen), aad + b"|meta"))
        if not data:
            return meta, None
        dn = f.read(12)
        return meta, AESGCM(key).decrypt(dn, f.read(), aad + b"|data")


def read_meta(path: str, uid: str, name: str) -> Dict[str, Any]:
    return _read(path, uid, name, False)[0]


def read_file(path: str, uid: str, name: str) -> bytes:
    return _read(path, uid, name, True)[1]


TEXT_MARK = "vault:"


def seal_text(path: str, uid: str, field: str, text: Optional[str]) -> Optional[str]:
    """A vault paper's title or notes, kept encrypted in its column."""
    if text is None:
        return None
    nonce = os.urandom(12)
    ct = AESGCM(_master(path)).encrypt(nonce, text.encode(), ("%s|%s" % (uid, field)).encode())
    return TEXT_MARK + _b(nonce + ct)


def open_text(path: str, uid: str, field: str, value: Optional[str]) -> Optional[str]:
    if not value or not value.startswith(TEXT_MARK):
        return value
    raw = _u(value[len(TEXT_MARK):])
    return AESGCM(_master(path)).decrypt(raw[:12], raw[12:], ("%s|%s" % (uid, field)).encode()).decode()
