"""Snapshots of a farm served from a server: a checked copy of the farm file, and its photos and papers, kept in one
or more backup stores: a plain folder (another disk, a NAS, a synced folder), any S3-compatible bucket (AWS S3 in
any region, Cloudflare R2, Backblaze B2, Wasabi, Hetzner, MinIO...), or anything rclone reaches (Google Drive,
OneDrive, Dropbox, SFTP, ...). Snapshots are plain files, so moving them between stores is a copy. See
docs/SELF-HOSTING.md.

  python -m farmstories.snapshot run              copy the farm file with SQLite's backup API (safe while it is in
                                                  use), check the copy, gzip it, lock it if a key is set, and keep it
                                                  as snapshots/YYYY/MM/farm-YYYYMMDD-HHMMSS.gpkg.gz; the month's first
                                                  also as monthly/farm-YYYYMM.gpkg.gz; then every media file the store
                                                  doesn't have yet under media/. The vault is never sent.
  python -m farmstories.snapshot list [--monthly] what is kept, newest first
  python -m farmstories.snapshot get NAME|latest OUT.gpkg
                                                  fetch one, unlock, unzip and check it into OUT (a new file: it never
                                                  overwrites). Copy first, look at it, switch only then.
  python -m farmstories.snapshot get-media DIR    every media file the store has and DIR lacks
  python -m farmstories.snapshot get-vault DIR    the same for the vault's files (only with FARM_SEND_VAULT=1)
  python -m farmstories.snapshot new-key          make the own-key lock (FARM_BACKUP_KEY), readable by this user only.
                                                  Keep a copy somewhere safe: without it no locked snapshot opens.
  python -m farmstories.snapshot prune            thin snapshots older than FARM_KEEP_ALL_DAYS to one a day, drop
                                                  those past FARM_KEEP_DAYS and monthly ones past
                                                  FARM_KEEP_MONTHS (folders always; S3 only with FARM_PRUNE=1 - a
                                                  bucket can do this itself with lifecycle rules, and then the server
                                                  needs no right to delete)

Settings, from the environment (a server keeps them in server.env):
  FARM_FILE         the farm file (default $FARM_HOME/farm/farm.gpkg); its photos and papers are <farm>.media
  FARM_BACKUP_TO    where snapshots go, one or more separated by spaces, each written every time:
                      /a/folder                 a folder (local disk, NAS mount)
                      s3://bucket/prefix        an S3-compatible bucket
                      rclone:REMOTE:path        any rclone remote (set up with `rclone config` as the same user)
                    Restores read from the first store that has the snapshot, so put the nearest first.
  FARM_S3_ENDPOINT  for S3-compatible stores other than AWS (empty for AWS)
  FARM_S3_REGION    the bucket's region
  FARM_BACKUP_KEY   a key file: snapshots and media are locked with it (AES-256-GCM) before they leave the server,
                    so the store only ever holds locked files. Empty: no own lock (the store's own encryption only)
  FARM_SEND_VAULT   1: the vault's files go too, under vault/ (default 0). They are locked with the farmer's
                    password before they ever reach a server (see vault.py), and locked again here; the password and
                    the opened vault never leave the farmer's computer.
  FARM_KEEP_ALL_DAYS (7): every snapshot for this many days, then one a day;  FARM_KEEP_DAYS (30);
  FARM_KEEP_MONTHS (12);  FARM_PRUNE (0): 1 lets S3 and rclone stores be pruned from here too (folders always are)

Credentials for S3 come the usual way (an instance role, AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY, a profile).

Locked file format (FSS1): b"FSS1" | header length (4, big-endian) | header (JSON) | pieces of up to 1 MiB, each
length (4) | nonce (12) | AES-256-GCM ciphertext, bound to the header, its number and whether it is the last, so a
piece can't be swapped, reordered or cut off unnoticed. File names carry no farm name.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import os
import re
import secrets
import shutil
import sqlite3
import struct
import sys
import tempfile
from typing import Dict, Iterator, List, Optional, Tuple

from .places import sqlite_uri

MAGIC = b"FSS1"
PIECE = 1 << 20
LOCKED = ".fss"
SNAP_RE = re.compile(r"farm-(\d{8})-(\d{6})\.gpkg\.gz(?:\.fss)?$")
MONTH_RE = re.compile(r"farm-(\d{6})\.gpkg\.gz(?:\.fss)?$")


class SnapshotError(RuntimeError):
    pass


# ------------------------------------------------------------------ settings
def settings(env: Optional[Dict[str, str]] = None) -> Dict[str, object]:
    e = os.environ if env is None else env
    home = e.get("FARM_HOME", "/srv/farmstories")
    farm = e.get("FARM_FILE") or os.path.join(home, "farm", "farm.gpkg")
    return {
        "farm": farm,
        "to": (e.get("FARM_BACKUP_TO") or "").strip(),
        "endpoint": (e.get("FARM_S3_ENDPOINT") or "").strip() or None,
        "region": (e.get("FARM_S3_REGION") or "").strip() or None,
        "key": (e.get("FARM_BACKUP_KEY") or "").strip() or None,
        "keep_all_days": int(e.get("FARM_KEEP_ALL_DAYS") or 7),
        "keep_days": int(e.get("FARM_KEEP_DAYS") or 30),
        "keep_months": int(e.get("FARM_KEEP_MONTHS") or 12),
        "prune": (e.get("FARM_PRUNE") or "0") == "1",
        "vault": (e.get("FARM_SEND_VAULT") or "0") == "1",
    }


def media_dir(farm: str) -> str:
    return os.path.splitext(farm)[0] + ".media"


# ------------------------------------------------------------------ stores
class FolderStore:
    def __init__(self, root: str) -> None:
        self.root = os.path.abspath(os.path.expanduser(root))
        os.makedirs(self.root, mode=0o700, exist_ok=True)

    def _p(self, key: str) -> str:
        p = os.path.abspath(os.path.join(self.root, key))
        if not p.startswith(self.root + os.sep):
            raise SnapshotError("bad name: %s" % key)
        return p

    def put(self, key: str, path: str) -> None:
        dst = self._p(key)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(path, dst + ".part")
        os.replace(dst + ".part", dst)

    def get(self, key: str, path: str) -> None:
        shutil.copyfile(self._p(key), path)

    def keys(self, prefix: str) -> List[str]:
        base = self._p(prefix.rstrip("/") or ".") if prefix else self.root
        out = []
        for d, _, files in os.walk(base):
            for f in files:
                if not f.endswith(".part"):
                    out.append(os.path.relpath(os.path.join(d, f), self.root).replace(os.sep, "/"))
        return out

    def delete(self, key: str) -> None:
        os.remove(self._p(key))

    can_delete = True


class S3Store:
    def __init__(self, url: str, endpoint: Optional[str], region: Optional[str], prune: bool) -> None:
        try:
            import boto3  # only needed for S3 stores
        except ImportError as ex:
            raise SnapshotError("S3 needs boto3: pip install boto3") from ex
        m = re.fullmatch(r"s3://([^/]+)/?(.*)", url)
        if not m:
            raise SnapshotError("FARM_BACKUP_TO should look like s3://bucket/prefix")
        self.bucket, self.prefix = m.group(1), m.group(2).strip("/")
        self.s3 = boto3.client("s3", endpoint_url=endpoint, region_name=region)
        self.can_delete = prune

    def _k(self, key: str) -> str:
        return "%s/%s" % (self.prefix, key) if self.prefix else key

    def put(self, key: str, path: str) -> None:
        self.s3.upload_file(path, self.bucket, self._k(key))

    def get(self, key: str, path: str) -> None:
        self.s3.download_file(self.bucket, self._k(key), path)

    def keys(self, prefix: str) -> List[str]:
        out = []
        cut = len(self.prefix) + 1 if self.prefix else 0
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=self._k(prefix)):
            out += [o["Key"][cut:] for o in page.get("Contents", [])]
        return out

    def delete(self, key: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=self._k(key))


class RcloneStore:
    """Any rclone remote ("rclone:gdrive:FarmBackups"). rclone is one program (apt install rclone); its remote is
    set up once with `rclone config` by the user that runs the snapshots."""

    def __init__(self, url: str, prune: bool) -> None:
        self.remote = url[len("rclone:"):].rstrip("/")
        if ":" not in self.remote:
            raise SnapshotError("an rclone store looks like rclone:REMOTE:path")
        own = os.path.expanduser("~/.local/bin/rclone")  # setup-server.sh --with-rclone puts it here
        self.exe = shutil.which("rclone") or (own if os.access(own, os.X_OK) else "")
        if not self.exe:
            raise SnapshotError("rclone is not installed (setup-server.sh --with-rclone, or apt install rclone)")
        self.can_delete = prune

    def _run(self, *args: str) -> str:
        import subprocess
        r = subprocess.run([self.exe, *args], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise SnapshotError("rclone %s: %s" % (args[0], (r.stderr or "").strip()[-300:]))
        return r.stdout

    def _k(self, key: str) -> str:
        if ".." in key.split("/"):
            raise SnapshotError("bad name: %s" % key)
        return "%s/%s" % (self.remote, key)

    def put(self, key: str, path: str) -> None:
        self._run("copyto", path, self._k(key))

    def get(self, key: str, path: str) -> None:
        self._run("copyto", self._k(key), path)

    def keys(self, prefix: str) -> List[str]:
        base = prefix.rstrip("/")
        try:
            out = self._run("lsf", "-R", "--files-only", self._k(base) if base else self.remote)
        except SnapshotError as ex:
            if "not found" in str(ex).lower():
                return []
            raise
        return [(base + "/" + l if base else l) for l in out.splitlines() if l and not l.endswith(".part")]

    def delete(self, key: str) -> None:
        self._run("deletefile", self._k(key))


def open_stores(s: Dict[str, object]) -> list:
    tos = str(s["to"] or "").split()
    if not tos:
        raise SnapshotError("FARM_BACKUP_TO is not set (a folder, s3://bucket/prefix or rclone:REMOTE:path)")
    out = []
    for to in tos:
        try:
            if to.startswith("s3://"):
                out.append(S3Store(to, s["endpoint"], s["region"], bool(s["prune"])))  # type: ignore[arg-type]
            elif to.startswith("rclone:"):
                out.append(RcloneStore(to, bool(s["prune"])))
            else:
                out.append(FolderStore(to))
        except Exception as ex:
            if len(tos) == 1:
                if isinstance(ex, SnapshotError):
                    raise
                raise SnapshotError("%s: %s" % (to, ex)) from ex
            out.append(_Unreachable(to, ex))  # the others still get the snapshot
    return out


class _Unreachable:
    """A store that couldn't be opened (a missing disk, no rclone): every use fails with the reason."""
    can_delete = False

    def __init__(self, to: str, ex: Exception) -> None:
        self.why = "%s: %s" % (to, ex)

    def _fail(self, *_a: object) -> List[str]:
        raise SnapshotError(self.why)

    put = get = keys = delete = _fail


def open_store(s: Dict[str, object]):
    """The first store: the one listings and restores read."""
    return open_stores(s)[0]


# ------------------------------------------------------------------ the own-key lock
def new_key(path: str) -> None:
    if os.path.exists(path):
        raise SnapshotError("%s already exists: a new key would leave the older snapshots locked for good" % path)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(secrets.token_bytes(32).hex() + "\n")


def load_key(path: str) -> bytes:
    with open(path, encoding="utf-8") as f:
        k = bytes.fromhex(f.read().strip())
    if len(k) != 32:
        raise SnapshotError("the key file should hold 64 hex characters")
    return k


def _aad(header: bytes, i: int, last: bool) -> bytes:
    return MAGIC + header + struct.pack(">QB", i, 1 if last else 0)


def lock(src: str, dst: str, key: bytes) -> None:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    aes = AESGCM(key)
    header = json.dumps({"format": "FSS1", "piece": PIECE, "made": dt.datetime.now(dt.timezone.utc).isoformat()},
                        separators=(",", ":")).encode()
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        fo.write(MAGIC + struct.pack(">I", len(header)) + header)
        i, cur = 0, fi.read(PIECE)
        while True:
            nxt = fi.read(PIECE)
            last = not nxt
            nonce = secrets.token_bytes(12)
            ct = aes.encrypt(nonce, cur, _aad(header, i, last))
            fo.write(struct.pack(">I", len(ct)) + nonce + ct)
            if last:
                break
            i, cur = i + 1, nxt


def unlock(src: str, dst: str, key: bytes) -> None:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    aes = AESGCM(key)
    size = os.path.getsize(src)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        if fi.read(4) != MAGIC:
            raise SnapshotError("not a locked Farm Stories snapshot")
        (n,) = struct.unpack(">I", fi.read(4))
        header = fi.read(n)
        i = 0
        while True:
            head = fi.read(4)
            if len(head) != 4:
                raise SnapshotError("the file is cut short")
            (ln,) = struct.unpack(">I", head)
            nonce, ct = fi.read(12), fi.read(ln)
            if len(ct) != ln:
                raise SnapshotError("the file is cut short")
            last = fi.tell() == size  # a file cut at a piece boundary fails here: that piece was sealed as not last
            try:
                fo.write(aes.decrypt(nonce, ct, _aad(header, i, last)))
            except InvalidTag:
                raise SnapshotError("wrong key, or the file was changed or cut short") from None
            if last:
                return
            i += 1


# ------------------------------------------------------------------ the farm file
def check(path: str) -> None:
    con = sqlite3.connect(sqlite_uri(path), uri=True)
    try:
        r = con.execute("PRAGMA integrity_check").fetchone()
    finally:
        con.close()
    if not r or r[0] != "ok":
        raise SnapshotError("integrity check failed: %s" % (r[0] if r else "no answer"))


def copy_farm(farm: str, dst: str) -> None:
    """A consistent copy of a farm file that may be in use (WAL mode): SQLite's backup API, then checked."""
    src = sqlite3.connect(farm, timeout=60)
    out = sqlite3.connect(dst)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    con = sqlite3.connect(dst)
    try:
        con.execute("PRAGMA journal_mode=DELETE")  # one plain file
    finally:
        con.close()
    check(dst)


def _gzip(src: str, dst: str) -> None:
    with open(src, "rb") as fi, gzip.open(dst, "wb", compresslevel=6) as fo:
        shutil.copyfileobj(fi, fo, PIECE)


def _gunzip(src: str, dst: str) -> None:
    with gzip.open(src, "rb") as fi, open(dst, "wb") as fo:
        shutil.copyfileobj(fi, fo, PIECE)


def _media_files(farm: str, root: Optional[str] = None) -> Iterator[Tuple[str, str]]:
    root = root or media_dir(farm)
    for d, _, files in os.walk(root):
        for f in files:
            if f.startswith(".") or f.endswith((".part", ".tmp")):
                continue
            p = os.path.join(d, f)
            yield os.path.relpath(p, root).replace(os.sep, "/"), p


# ------------------------------------------------------------------ commands
def run(s: Dict[str, object], now: Optional[dt.datetime] = None) -> Dict[str, object]:
    farm = str(s["farm"])
    if not os.path.exists(farm):
        raise SnapshotError("no farm file at %s" % farm)
    stores = open_stores(s)
    key = load_key(str(s["key"])) if s["key"] else None
    now = now or dt.datetime.now(dt.timezone.utc)
    sfx = LOCKED if key else ""
    out: Dict[str, object] = {}
    failed: List[str] = []
    with tempfile.TemporaryDirectory(prefix="farm-snapshot-") as tmp:
        copy = os.path.join(tmp, "farm.gpkg")
        copy_farm(farm, copy)
        gz = copy + ".gz"
        _gzip(copy, gz)
        os.remove(copy)
        final = gz
        if key:
            final = gz + LOCKED
            lock(gz, final, key)
        name = "snapshots/%s/farm-%s.gpkg.gz%s" % (now.strftime("%Y/%m"), now.strftime("%Y%m%d-%H%M%S"), sfx)
        month = "monthly/farm-%s.gpkg.gz%s" % (now.strftime("%Y%m"), sfx)
        out["snapshot"] = name
        out["bytes"] = os.path.getsize(final)
        sent = pruned = 0
        for i, store in enumerate(stores):
            try:
                store.put(name, final)
                if month not in set(store.keys("monthly/")):
                    store.put(month, final)
                    out["monthly"] = month
                have = set(store.keys("media/"))
                todo = [("media/" + rel, p) for rel, p in _media_files(farm)]
                if s.get("vault"):  # each paper is a new file (a changed paper gets a new uid); vault.json may change
                    have |= set(store.keys("vault/"))
                    vroot = os.path.splitext(farm)[0] + ".vault"
                    for rel, p in _media_files(farm, vroot):
                        todo.append(("vault/" + rel, p))
                        if rel == "vault.json":  # its wrapped keys change with a new password: always the latest
                            have.discard("vault/" + rel + sfx)
                for k0, path in todo:
                    k = k0 + sfx
                    if k in have:
                        continue
                    if key:
                        lp = os.path.join(tmp, "media" + LOCKED)
                        lock(path, lp, key)
                        store.put(k, lp)
                        os.remove(lp)
                    else:
                        store.put(k, path)
                    sent += 1
                if store.can_delete:
                    pruned += prune(s, store=store, now=now)
            except Exception as ex:  # one store down (no network, full disk) must not stop the others
                failed.append("%s: %s" % (str(s["to"]).split()[i], ex))
        out["media_sent"] = sent
        out["pruned"] = pruned
    out["stores"] = [_shown(t) for t in str(s["to"]).split()]
    if failed:
        out["failed"] = failed
        if len(failed) == len(stores):
            _note(farm, out, False, "no store took the snapshot")
            raise SnapshotError("no store took the snapshot: " + "; ".join(failed))
    _note(farm, out, True)
    return out


def _shown(to: str) -> str:
    """A store as the desktop shows it: the kind of place, never a path or a bucket name."""
    if to.startswith("s3://"):
        return "S3 bucket"
    if to.startswith("rclone:"):
        return "rclone: " + to.split(":")[1]
    return "folder on this server"


def _note(farm: str, out: Dict[str, object], ok: bool, error: Optional[str] = None) -> None:
    from . import devices as _devices  # the desktop's "Where is my farm" strip shows the last backup
    _devices.note_backup(farm, out, ok, error)


def listing(s: Dict[str, object], monthly: bool = False, store=None) -> List[str]:
    store = store or open_store(s)
    pre, rx = ("monthly/", MONTH_RE) if monthly else ("snapshots/", SNAP_RE)
    names = [k for k in store.keys(pre) if rx.search(k)]
    return sorted(names, key=lambda k: rx.search(k).groups(), reverse=True)  # type: ignore[union-attr]


def get(s: Dict[str, object], name: str, out: str, store=None) -> str:
    if os.path.exists(out):
        raise SnapshotError("%s already exists: a restore never overwrites" % out)
    if store is None:
        for st in open_stores(s):
            try:
                names = listing(s, store=st)
            except Exception:
                continue  # that store is unreachable: try the next
            if names and (name == "latest" or name in names):
                store = st
                break
        else:
            raise SnapshotError("no store has %s" % ("any snapshots yet" if name == "latest" else name))
    if name == "latest":
        names = listing(s, store=store)
        if not names:
            raise SnapshotError("no snapshots yet")
        name = names[0]
    with tempfile.TemporaryDirectory(prefix="farm-restore-", dir=os.path.dirname(os.path.abspath(out))) as tmp:
        got = os.path.join(tmp, "got")
        store.get(name, got)
        gz = got
        if name.endswith(LOCKED):
            if not s["key"]:
                raise SnapshotError("this snapshot is locked: set FARM_BACKUP_KEY to its key file")
            gz = got + ".gz"
            unlock(got, gz, load_key(str(s["key"])))
        part = out + ".part"
        _gunzip(gz, part)
        check(part)
        from .backup import mark_restored
        if mark_restored(part, name):
            print("When this snapshot was made, the farm lived on a server or another computer. If it is still in use there, "
                  "keep using it there: changes made in this file don't reach it.", file=sys.stderr)
        os.replace(part, out)
    return name


def get_media(s: Dict[str, object], dest: str, store=None, prefix: str = "media/") -> int:
    if store is None:
        for st in open_stores(s):
            try:
                st.keys(prefix)
            except Exception:
                continue  # unreachable: try the next
            store = st
            break
        else:
            raise SnapshotError("no store can be reached")
    key = load_key(str(s["key"])) if s["key"] else None
    n = 0
    for k in store.keys(prefix):
        rel = k[len(prefix):]
        locked = rel.endswith(LOCKED)
        if locked:
            rel = rel[: -len(LOCKED)]
        dst = os.path.join(dest, *rel.split("/"))
        if os.path.exists(dst):  # never overwrites: restore into a new folder, look, then switch
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".part"
        store.get(k, tmp)
        if locked:
            if not key:
                raise SnapshotError("media are locked: set FARM_BACKUP_KEY to the key file")
            unlock(tmp, dst + ".part2", key)
            os.replace(dst + ".part2", dst)
            os.remove(tmp)
        else:
            os.replace(tmp, dst)
        n += 1
    return n


def prune(s: Dict[str, object], store=None, now: Optional[dt.datetime] = None) -> int:
    store = store or open_store(s)
    if not store.can_delete:
        raise SnapshotError("this store keeps old snapshots by its own rules (set FARM_PRUNE=1 to prune from here)")
    now = now or dt.datetime.now(dt.timezone.utc)
    n = 0
    day_cut = (now - dt.timedelta(days=int(s["keep_days"]))).strftime("%Y%m%d")  # type: ignore[arg-type]
    all_cut = (now - dt.timedelta(days=int(s.get("keep_all_days", 7)))).strftime("%Y%m%d")  # type: ignore[arg-type]
    seen_days = set()
    for i, k in enumerate(listing(s, store=store)):  # newest first
        day = SNAP_RE.search(k).group(1)  # type: ignore[union-attr]
        if i == 0:  # never the newest
            seen_days.add(day)
            continue
        if day < day_cut or (day < all_cut and day in seen_days):  # too old, or not the day's last
            store.delete(k)
            n += 1
        seen_days.add(day)
    months = int(s["keep_months"])  # type: ignore[arg-type]
    for k in listing(s, monthly=True, store=store)[max(1, months):]:
        store.delete(k)
        n += 1
    return n


def main(argv: Optional[List[str]] = None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    s = settings()
    cmd = a.pop(0)
    try:
        if cmd == "run":
            print(json.dumps(run(s)))
        elif cmd == "list":
            for n in listing(s, monthly="--monthly" in a):
                print(n)
        elif cmd == "get" and len(a) == 2:
            print("restored %s into %s (checked)" % (get(s, a[0], a[1]), a[1]))
        elif cmd == "get-media" and len(a) == 1:
            print("%d media files fetched" % get_media(s, a[0]))
        elif cmd == "get-vault" and len(a) == 1:
            print("%d vault files fetched (still locked with the vault password)" % get_media(s, a[0], prefix="vault/"))
        elif cmd == "new-key":
            if not s["key"]:
                raise SnapshotError("set FARM_BACKUP_KEY to where the key file should go")
            new_key(str(s["key"]))
            print("made %s - keep a copy somewhere safe (a password manager): without it no snapshot opens" % s["key"])
        elif cmd == "prune":
            print("%d removed" % prune(s))
        else:
            print(__doc__)
            return 2
    except SnapshotError as ex:
        print("snapshot: %s" % ex, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
