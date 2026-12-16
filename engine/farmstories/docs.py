"""The farm's papers in one place: certificates, survey and contour maps, soil reports, spec sheets, and (in the
encrypted vault) land papers. Files live in the farm's media folder under docs/; each is listed in `docs` with its
kind, date, the certification it belongs to and, once read, what was read out of it (`extracted`), which the farmer
checks before it is used anywhere (status new → read → checked)."""
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional

from . import ids as _ids

KINDS = {
    "certificate": "Certificate",
    "cert_record": "Certification record (inspection, pledge, group papers)",
    "survey_map": "Survey or layout map",
    "contour_map": "Contour map",
    "soil_report": "Soil or water report",
    "land_paper": "Land paper (patta, chitta, FMB, EC, deed, tax)",
    "community": "Community or association papers",
    "site": "Site analysis (climate, rain, wind, slope)",
    "building": "Building and architecture drawings",
    "bill": "Bill, invoice or quote",
    "data": "Logs and data (weather, solar, sensors)",
    "photo": "Photo",
    "manual": "Spec sheet or manual",
    "other": "Other",
}
# Kinds kept only in the encrypted vault: they name owners, survey numbers or other people's details.
VAULT_KINDS = ("land_paper", "community")
EXT = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "heic": "image/heic",
       "webp": "image/webp", "tif": "image/tiff", "tiff": "image/tiff", "csv": "text/csv", "txt": "text/plain",
       "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xls": "application/vnd.ms-excel",
       "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "doc": "application/msword",
       "kml": "application/vnd.google-earth.kml+xml", "kmz": "application/vnd.google-earth.kmz",
       "geojson": "application/geo+json", "gpkg": "application/geopackage+sqlite3", "qgz": "application/octet-stream",
       "dxf": "image/vnd.dxf", "md": "text/markdown", "mp4": "video/mp4", "mov": "video/quicktime", "m4a": "audio/mp4", "mp3": "audio/mpeg"}
MAX_BYTES = 200 * 1024 * 1024
STATUSES = ("new", "read", "checked")
COLS = ("uid", "kind", "title", "day", "cert_uid", "tags", "vault", "source", "file", "name", "size", "sha256",
        "expires_on", "extracted", "status", "notes", "created_at", "updated_at")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _date(v: Any) -> Optional[str]:
    v = str(v or "")[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", v):
        return None
    try:
        return dt.date.fromisoformat(v).isoformat()
    except ValueError:      # a day that isn't there, like 31 June, misread from a paper
        return None


def _row(r: tuple) -> Dict[str, Any]:
    d = dict(zip(COLS, r))
    d["tags"] = json.loads(d["tags"] or "[]")
    x = d["extracted"]
    d["extracted"] = None if not x else x if str(x).startswith("vault:") else json.loads(x)   # a land paper's stays sealed
    d["vault"] = bool(d["vault"])
    d["kind_label"] = KINDS.get(d["kind"], d["kind"])
    return d


def docs_dir(media_dir: str) -> str:
    return os.path.join(media_dir, "docs")


def guess_kind(name: str, folder: str = "") -> str:
    """A first guess from the file and folder names; the farmer can change it."""
    t = ("%s %s" % (folder, name)).lower()
    rules = [
        (r"association|owners? ?list|directory|road ?fund|road ?work|bye-?law|minutes|meeting|members|community",
         "community"),
        (r"patta|chitta|adangal|fmb|\bec\b|encumbrance|sale ?deed|deed|registration|tax|kist|udr|a-?register|title|"
         r"valley ?plot|mutation|khata|land ?record", "land_paper"),
        (r"certificate|certified|scope ?cert", "certificate"),
        (r"pgs|organic|bird ?friendly|smithsonian|pledge|inspection|peer ?review", "cert_record"),
        (r"soil|water ?test|site ?analysis|lab ?report", "soil_report"),
        (r"contour|elevation|dem\b|topo", "contour_map"),
        (r"survey|layout|plot|qgis|map|boundary|road", "survey_map"),
        (r"manual|spec|datasheet|drip|irrigation|catalog", "manual"),
    ]
    for rx, kind in rules:
        if re.search(rx, t):
            return kind
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return "photo" if ext in ("jpg", "jpeg", "png", "heic", "webp") else "other"


CERT_HINTS = (("pgs-india", r"\bpgs\b"), ("bird-friendly", r"bird ?friendly|smithsonian"), ("npop", r"\bnpop\b"),
              ("apiculture", r"apicultur|\bbee"))


def guess_cert(con: sqlite3.Connection, kind: str, text: str) -> Optional[str]:
    """Which of the farm's certifications a certificate or record belongs to, from its folders and name."""
    if kind not in ("certificate", "cert_record"):
        return None
    for std, rx in CERT_HINTS:
        if re.search(rx, text, re.I):
            r = con.execute("SELECT uid FROM certifications WHERE standard=? AND deleted_at IS NULL ORDER BY created_at",
                            (std,)).fetchone()
            if r:
                return r[0]
    return None


def link_to_certs(con: sqlite3.Connection) -> int:
    """Link certificates and records not yet linked (e.g. imported before the certification was added). Safe to repeat."""
    from . import docread as _docread
    n = 0
    for uid, kind, title, tags, status, ext in con.execute(
            "SELECT uid, kind, title, tags, status, extracted FROM docs WHERE cert_uid IS NULL AND vault=0 "
            "AND deleted_at IS NULL AND kind IN ('certificate','cert_record')").fetchall():
        c = guess_cert(con, kind, "%s %s" % (title, " ".join(json.loads(tags or "[]"))))
        if c:
            con.execute("UPDATE docs SET cert_uid=?, updated_at=? WHERE uid=?", (c, _now(), uid))
            if kind == "certificate" and status == "checked" and ext:   # checked before it was linked
                _docread.fill_cert(con, c, (json.loads(ext) or {}).get("data") or {})
            n += 1
    con.commit()
    return n


def add(con: sqlite3.Connection, media_dir: str, meta: Dict[str, Any], name: str, data: bytes,
        vault_dir: Optional[str] = None) -> Dict[str, Any]:
    """Keep one paper. A vault kind is stored encrypted in `vault_dir`, and refused unless the vault is open; its
    title, file name and notes are encrypted too. The same file twice is kept once (by its SHA-256)."""
    ext = (name.rsplit(".", 1)[-1] if "." in name else "").lower()
    if ext not in EXT:
        raise ValueError("that kind of file isn't kept: use PDF, a photo, a spreadsheet, a document or a map file")
    if not data:
        raise ValueError("the file is empty")
    if len(data) > MAX_BYTES:
        raise ValueError("the file is over 200 MB")
    if ext == "pdf" and not data.startswith(b"%PDF"):
        raise ValueError("that is not a PDF")
    kind = str(meta.get("kind") or guess_kind(name, str(meta.get("folder") or "")))
    if kind not in KINDS:
        raise ValueError("the kind is one of: %s" % ", ".join(KINDS))
    sha = hashlib.sha256(data).hexdigest()
    old = con.execute("SELECT %s FROM docs WHERE sha256=? AND deleted_at IS NULL" % ", ".join(COLS), (sha,)).fetchone()
    vault = kind in VAULT_KINDS or bool(meta.get("vault"))
    if old:
        d = _row(old)
        # kept before as an everyday paper, now given as one for the vault: move that copy in, never leave it plain
        if vault and not d["vault"]:
            _move(con, d, kind, media_dir, vault_dir)
            return dict(one(con, d["uid"], vault_dir), duplicate=True, moved_to_vault=True)
        return dict(d, duplicate=True)
    uid, now = str(_ids.uuid4()), _now()
    title = str(meta.get("title") or re.sub(r"[_-]+", " ", os.path.splitext(os.path.basename(name))[0])).strip()[:200]
    clean = re.sub(r"[^\w .,()&+-]", "", os.path.basename(name))[:160]
    # The farm's real name stays out of plain titles, file names and tags (it may be in a downloaded folder's names).
    r = con.execute("SELECT value FROM farm_meta WHERE key='farm_name'").fetchone()
    if r and (r[0] or "").strip():
        rx = re.compile(re.escape(r[0].strip()).replace("\\ ", "[ _-]?"), re.I)
        title, clean = rx.sub("the farm", title), rx.sub("farm", clean)
        meta = dict(meta, tags=[rx.sub("the farm", str(t)) for t in (meta.get("tags") or [])])
    notes = (str(meta.get("notes") or "")[:2000]) or None
    if not meta.get("cert_uid"):
        meta = dict(meta, cert_uid=guess_cert(con, kind, "%s %s %s" % (name, meta.get("folder") or "", " ".join(meta.get("tags") or []))))
    if vault:
        from . import vault as _vault
        if not vault_dir or not _vault.is_open(vault_dir):
            raise PermissionError("open the vault first: land and community papers are kept only encrypted")
        fname = _vault.seal(vault_dir, uid, data, {"name": clean})
        title = _vault.seal_text(vault_dir, uid, "title", title or "Untitled")
        notes = _vault.seal_text(vault_dir, uid, "notes", notes)
        clean = None
    else:
        fname = "%s.%s" % (uid, ext)
        os.makedirs(docs_dir(media_dir), exist_ok=True)
        dest = os.path.join(docs_dir(media_dir), fname)
        with open(dest + ".part", "wb") as f:
            f.write(data)
        os.replace(dest + ".part", dest)
    tags = [str(t)[:60] for t in (meta.get("tags") or [])][:20]
    con.execute("INSERT INTO docs (uid, kind, title, day, cert_uid, tags, vault, source, file, name, size, sha256, "
                "expires_on, status, notes, created_at, updated_at, device_uid) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'new',?,?,?,'desktop')",
                (uid, kind, title or "Untitled", _date(meta.get("day")), meta.get("cert_uid") or None, json.dumps(tags),
                 1 if vault else 0, str(meta.get("source") or "upload")[:200], fname, clean, len(data), sha,
                 _date(meta.get("expires_on")), notes, now, now))
    con.commit()
    return one(con, uid, vault_dir)


def _shown(d: Dict[str, Any], vault_dir: Optional[str]) -> Dict[str, Any]:
    """A vault paper's title, notes and file name, when the vault is open here; else a plain placeholder."""
    if not d["vault"]:
        return d
    from . import vault as _vault
    if vault_dir and _vault.is_open(vault_dir):
        try:
            d["title"] = _vault.open_text(vault_dir, d["uid"], "title", d["title"])
            d["notes"] = _vault.open_text(vault_dir, d["uid"], "notes", d["notes"])
            d["name"] = _vault.read_meta(vault_dir, d["uid"], d["file"]).get("name")
            d["locked"] = False
            return d
        except Exception:  # noqa: BLE001 - a damaged or missing file still lists, as locked
            pass
    d["extracted"] = None
    d["title"], d["notes"], d["name"], d["locked"] = "Locked: %s" % KINDS.get(d["kind"], "paper").split(" (")[0], None, None, True
    return d


def one(con: sqlite3.Connection, uid: str, vault_dir: Optional[str] = None) -> Dict[str, Any]:
    r = con.execute("SELECT %s FROM docs WHERE uid=? AND deleted_at IS NULL" % ", ".join(COLS), (uid,)).fetchone()
    if not r:
        raise KeyError(uid)
    return _shown(_row(r), vault_dir)


def listing(con: sqlite3.Connection, kind: str = "", cert_uid: str = "", vault_dir: Optional[str] = None) -> Dict[str, Any]:
    q, args = "SELECT %s FROM docs WHERE deleted_at IS NULL" % ", ".join(COLS), []
    if kind:
        q += " AND kind=?"
        args.append(kind)
    if cert_uid:
        q += " AND cert_uid=?"
        args.append(cert_uid)
    rows = [_shown(_row(r), vault_dir) for r in con.execute(q + " ORDER BY coalesce(day, created_at) DESC", args)]
    counts: Dict[str, int] = {}
    for d in rows:
        counts[d["kind"]] = counts.get(d["kind"], 0) + 1
    return {"docs": rows, "kinds": KINDS, "counts": counts, "to_check": sum(1 for d in rows if d["status"] == "read")}


def _move(con: sqlite3.Connection, d: Dict[str, Any], kind: str, media_dir: str, vault_dir: Optional[str]) -> None:
    """Move a misfiled paper into the vault (encrypting it and removing the plain copy) or out of it."""
    from . import vault as _vault
    if not vault_dir or not _vault.is_open(vault_dir):
        raise PermissionError("open the vault to move a paper in or out of it")
    uid, now = d["uid"], _now()
    if not d["vault"]:
        src = path_of(media_dir, d)
        with open(src, "rb") as f:
            data = f.read()
        name = d.get("name") or d["file"]
        fname = _vault.seal(vault_dir, uid, data, {"name": name})
        con.execute("UPDATE docs SET kind=?, vault=1, file=?, name=NULL, title=?, notes=?, extracted=NULL, "
                    "status='new', updated_at=? WHERE uid=?",
                    (kind, fname, _vault.seal_text(vault_dir, uid, "title", d["title"]),
                     _vault.seal_text(vault_dir, uid, "notes", d.get("notes")), now, uid))
        con.commit()
        os.remove(src)
    else:
        data = vault_bytes(vault_dir, d)
        ext = str(d.get("name") or "").rsplit(".", 1)[-1].lower()
        fname = "%s.%s" % (uid, ext if ext in EXT else "bin")
        os.makedirs(docs_dir(media_dir), exist_ok=True)
        dest = os.path.join(docs_dir(media_dir), fname)
        with open(dest + ".part", "wb") as f:
            f.write(data)
        os.replace(dest + ".part", dest)
        con.execute("UPDATE docs SET kind=?, vault=0, file=?, name=?, title=?, notes=?, extracted=NULL, status='new', "
                    "updated_at=? WHERE uid=?", (kind, fname, d.get("name"), d["title"], d.get("notes"), now, uid))
        con.commit()
        os.remove(os.path.join(vault_dir, d["file"]))


def change(con: sqlite3.Connection, uid: str, body: Dict[str, Any], vault_dir: Optional[str] = None,
           media_dir: Optional[str] = None) -> Dict[str, Any]:
    d = one(con, uid, vault_dir)
    if d["vault"] and d.get("locked"):
        raise PermissionError("open the vault to change a vault paper")
    sets, vals = [], []
    if "kind" in body:
        k = str(body["kind"])
        if k not in KINDS:
            raise ValueError("the kind is one of: %s" % ", ".join(KINDS))
        if (k in VAULT_KINDS) != bool(d["vault"]):
            if not media_dir:
                raise ValueError("moving a paper in or out of the vault needs the farm's folders")
            _move(con, d, k, media_dir, vault_dir)
            d = one(con, uid, vault_dir)
        sets.append("kind=?"), vals.append(k)
    for k in ("title", "notes"):
        if k in body:
            v = (str(body[k] or "")[:2000]) or None
            if d["vault"]:
                from . import vault as _vault
                v = _vault.seal_text(vault_dir, uid, k, v)
            sets.append("%s=?" % k), vals.append(v)
    for k in ("day", "expires_on"):
        if k in body:
            sets.append("%s=?" % k), vals.append(_date(body[k]))
    if "cert_uid" in body:
        c = body["cert_uid"] or None
        if c and not con.execute("SELECT 1 FROM certifications WHERE uid=? AND deleted_at IS NULL", (c,)).fetchone():
            raise ValueError("no such certification")
        sets.append("cert_uid=?"), vals.append(c)
    if "tags" in body:
        sets.append("tags=?"), vals.append(json.dumps([str(t)[:60] for t in (body["tags"] or [])][:20]))
    if "status" in body:
        if body["status"] not in STATUSES:
            raise ValueError("the status is new, read or checked")
        sets.append("status=?"), vals.append(body["status"])
    if "extracted" in body:
        sets.append("extracted=?"), vals.append(json.dumps(body["extracted"]) if body["extracted"] is not None else None)
    if sets:
        con.execute("UPDATE docs SET %s, updated_at=? WHERE uid=?" % ", ".join(sets), vals + [_now(), uid])
        con.commit()
    return one(con, uid, vault_dir)


def remove(con: sqlite3.Connection, uid: str) -> Dict[str, Any]:
    """Marked deleted; the file stays until the farm file is cleaned, so a mistake can be undone."""
    one(con, uid)
    now = _now()
    con.execute("UPDATE docs SET deleted_at=?, updated_at=? WHERE uid=?", (now, now, uid))
    con.commit()
    return {"ok": True}


def path_of(media_dir: str, d: Dict[str, Any]) -> str:
    if d["vault"] or not re.match(r"^[0-9a-f-]{36}\.[a-z0-9]+$", d["file"]):
        raise PermissionError("vault papers are opened through the vault")
    return os.path.join(docs_dir(media_dir), d["file"])


def vault_bytes(vault_dir: str, d: Dict[str, Any]) -> bytes:
    from . import vault as _vault
    return _vault.read_file(vault_dir, d["uid"], d["file"])


def content_type(d: Dict[str, Any]) -> str:
    name = d.get("name") or d["file"] if d["vault"] else d["file"]
    return EXT.get(str(name).rsplit(".", 1)[-1].lower(), "application/octet-stream")
