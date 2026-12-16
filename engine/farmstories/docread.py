"""Reading the farm's papers into data: soil reports into soil test rows, certificates into their dates, land papers
into survey numbers and extents, maps into their scale and contour interval, site analyses into monthly climate.

Nothing is filed unseen: a reading waits on "Papers to check" until the farmer accepts it (perhaps after changing it)
or throws it away. Community and association papers hold other people's details and are never read. A land paper's
reading is kept encrypted, like the paper itself, and land_parcels keeps only the extent in plain text.

The reader is the farmer's choice: Claude reads PDFs and photos as they are; the computer model reads only the text
in a PDF or spreadsheet (a scan needs Claude)."""
import base64
import datetime as dt
import io
import json
import re
import sqlite3
from typing import Any, Callable, Dict, List, Optional

from . import docs as _docs
from . import journal as _journal
from . import planner as _planner
from . import ids as _ids
from . import plainjson as _plain

READABLE = ("soil_report", "certificate", "land_paper", "contour_map", "survey_map", "site")
NEVER = ("community",)
MAX_TEXT = 60000
IMAGE = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}

N = {"type": ["number", "null"]}
S = {"type": ["string", "null"]}


def _obj(props: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "properties": props, "required": list(props)}


SCHEMAS: Dict[str, Dict[str, Any]] = {
    "soil_report": _obj({
        "lab": S, "report_no": S, "day": S, "collected_on": S, "notes": S,
        "samples": {"type": "array", "items": _obj({
            "sample": S, "ph": N, "ec": N, "oc_pct": N, "n": N, "p": N, "k": N,
            "units": S, "others": {"type": "array", "items": _obj({"name": {"type": "string"}, "value": N,
                                                                   "unit": S, "range": S})}})}}),
    "certificate": _obj({
        "body": S, "standard": S, "number": S, "issued": S, "expires": S,
        "scope": {"type": "array", "items": {"type": "string"}}, "notes": S}),
    "land_paper": _obj({
        "paper": S, "day": S, "village": S, "taluk": S, "district": S,
        "parcels": {"type": "array", "items": _obj({"survey_no": S, "extent_ha": N, "extent_acres": N, "notes": S})},
        "owners": {"type": "array", "items": {"type": "string"}},
        "encumbrances": {"type": "array", "items": {"type": "string"}}, "notes": S}),
    "contour_map": _obj({"scale": S, "contour_interval_m": N, "north_arrow": {"type": ["boolean", "null"]},
                         "highest_m": N, "lowest_m": N, "survey_numbers": {"type": "array", "items": {"type": "string"}},
                         "notes": S}),
    "site": _obj({"summary": S, "monthly": {"type": "array", "items": _obj({
        "month": {"type": "integer"}, "rain_mm": N, "rain_days": N, "t_max": N, "t_min": N, "wind": S})}, "notes": S}),
}
SCHEMAS["survey_map"] = SCHEMAS["contour_map"]

ASK = {
    "soil_report": "This is a soil (or water) test report. Give one sample per row. Match each value to its own column "
                   "heading, counting columns carefully: pH; EC (dS/m); organic carbon (%); n only if a nitrogen value is "
                   "printed (else null); p from available P or P2O5; k from available K or K2O; units = the unit printed "
                   "for P and K. Every other measured value (Ca, Mg, S, Zn, Fe, Cu, Mn, B...) goes in others, "
                   "named by its own column heading, the number alone in value, its unit, and the normal range printed "
                   "under that same column (e.g. '> 4.51'); check each value sits under its own heading. sample = the sample's own reference. day = the report date "
                   "(YYYY-MM-DD). Put the normal ranges, if printed, in notes.",
    "certificate": "This is a certificate. Give the certifying body, the standard or scheme, the certificate number, "
                   "issue and expiry dates (YYYY-MM-DD), and what it covers (crops, products, area).",
    "land_paper": "This is an Indian land record (patta, chitta, adangal, FMB, EC, sale deed, tax receipt or similar). "
                  "Give the kind of paper, its date (YYYY-MM-DD), village, taluk, district, each survey or subdivision "
                  "number with its extent in hectares and acres as printed (convert only if one is missing: 1 ha = "
                  "2.471 acres; 1 cent = 0.01 acre), the owners as printed, and any encumbrances.",
    "contour_map": "This is a contour or survey map. Give the printed scale, the contour interval in metres (convert "
                   "from feet if printed in feet), whether there is a north arrow, the highest and lowest heights in "
                   "metres if printed, and any survey numbers shown.",
    "site": "This is a site or climate analysis. Give a one-sentence summary, and, if it shows monthly figures, one "
            "row per month (1-12) with rain in mm, rainy days, mean daily max and min in °C, and wind.",
}
ASK["survey_map"] = ASK["contour_map"]

SYSTEM = ("You read one farm paper and give its contents as data. Copy what is printed; never guess. Leave a value "
          "null when the paper doesn't show it. Dates as YYYY-MM-DD.")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bytes(d: Dict[str, Any], media_dir: str, vault_dir: Optional[str]) -> bytes:
    if d["vault"]:
        return _docs.vault_bytes(vault_dir, d)
    with open(_docs.path_of(media_dir, d), "rb") as f:
        return f.read()


def _ext(d: Dict[str, Any]) -> str:
    name = (d.get("name") or d["file"]) if d["vault"] else d["file"]
    return str(name).rsplit(".", 1)[-1].lower()


def text_of(data: bytes, ext: str) -> str:
    """The text in a PDF, spreadsheet or text file ("" for a scan or photo)."""
    if ext == "pdf":
        from pypdf import PdfReader
        out = []
        for page in PdfReader(io.BytesIO(data)).pages[:40]:
            out.append(page.extract_text() or "")
        return "\n".join(out).strip()[:MAX_TEXT]
    if ext in ("xlsx", "xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        out, n = [], 0
        for ws in wb.worksheets[:10]:
            out.append("## " + ws.title)
            for row in ws.iter_rows(values_only=True):
                if any(c is not None for c in row):
                    line = ",".join("" if c is None else str(c) for c in row)
                    out.append(line)
                    n += len(line) + 1
                    if n > MAX_TEXT:            # enough to read: a huge sheet is never held whole
                        break
            if n > MAX_TEXT:
                break
        return "\n".join(out)[:MAX_TEXT]
    if ext in ("csv", "txt", "md", "kml", "geojson"):
        return data.decode("utf-8", "replace")[:MAX_TEXT]
    return ""


def _blocks(data: bytes, ext: str, text: str, ask: str) -> List[Dict[str, Any]]:
    if ext == "pdf":
        src = {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(data).decode()}
        return [{"type": "document", "source": src}, {"type": "text", "text": ask}]
    if ext in IMAGE:
        src = {"type": "base64", "media_type": IMAGE[ext], "data": base64.b64encode(data).decode()}
        return [{"type": "image", "source": src}, {"type": "text", "text": ask}]
    return [{"type": "text", "text": "The paper:\n" + text + "\n\n" + ask}]


def _store(con: sqlite3.Connection, d: Dict[str, Any], vault_dir: Optional[str], value: Optional[Dict[str, Any]],
           status: str) -> None:
    raw = json.dumps(value, ensure_ascii=False) if value is not None else None
    if raw is not None and d["vault"]:
        from . import vault as _vault
        raw = _vault.seal_text(vault_dir, d["uid"], "extracted", raw)
    con.execute("UPDATE docs SET extracted=?, status=?, updated_at=? WHERE uid=?", (raw, status, _now(), d["uid"]))
    con.commit()


def reading(d: Dict[str, Any], vault_dir: Optional[str]) -> Optional[Dict[str, Any]]:
    raw = d.get("extracted")
    if not raw:
        return None
    if isinstance(raw, dict):
        return raw
    if d["vault"]:
        from . import vault as _vault
        raw = _vault.open_text(vault_dir, d["uid"], "extracted", raw)
    return json.loads(raw)


def read(con: sqlite3.Connection, uid: str, media_dir: str, vault_dir: Optional[str], use: str = "auto",
         ask: Optional[Callable] = None) -> Dict[str, Any]:
    """Read one paper and keep the reading for the farmer to check. use: auto (Claude, then the computer), claude, local."""
    d = _docs.one(con, uid, vault_dir)
    if d["kind"] in NEVER:
        raise PermissionError("community papers hold other people's details and are never read by the AI")
    if d["kind"] not in READABLE:
        raise ValueError("papers of this kind aren't read into data: soil reports, certificates, land papers, maps and site analyses are")
    if d["vault"] and d.get("locked"):
        raise PermissionError("open the vault to read a land paper")
    data, ext = _bytes(d, media_dir, vault_dir), _ext(d)
    try:
        text = text_of(data, ext) if ext in ("pdf", "xlsx", "xlsm", "csv", "txt", "md", "kml", "geojson") else ""
    except Exception:  # noqa: BLE001 - a damaged or unusual file still goes to Claude as it is
        text = ""
    schema, q = SCHEMAS[d["kind"]], ASK[d["kind"]]
    if ask is not None:
        out, by = ask(SYSTEM, _blocks(data, ext, text, q)), "test"
    else:
        from . import ai as _ai
        _ai.require(con)
        def local():
            m = _journal.get_local_model(con)
            if not m:
                raise _journal.ReaderUnavailable("no computer model chosen in Settings")
            if len(text) < 40:
                raise _journal.ReaderUnavailable("this paper is a scan or photo: the computer model reads only text, so choose Claude for it")
            return _planner._local(m, schema)(SYSTEM, "The paper:\n" + text + "\n\n" + q), "local:" + m
        if use == "local" or (use == "auto" and _journal.get_model(con) == "local"):
            out, by = local()
        else:
            model = _journal.get_model(con)
            try:
                out, by = _planner._claude(model, schema, "low")(SYSTEM, _blocks(data, ext, text, q)), model
            except _journal.ReaderUnavailable:
                if use == "claude":
                    raise
                out, by = local()
    # a paper read again: what was checked and filed before is kept until this reading is checked (throw_away)
    old = reading(d, vault_dir) if d["status"] in ("checked", "read") else None
    before = old if d["status"] == "checked" else (old or {}).get("before")
    _store(con, d, vault_dir, {"kind": d["kind"], "by": by, "at": _now(), "data": out, **({"before": before} if before else {})},
           "read")
    return dict(_docs.one(con, uid, vault_dir), reading=reading(_docs.one(con, uid, vault_dir), vault_dir))


def to_check(con: sqlite3.Connection, vault_dir: Optional[str]) -> List[Dict[str, Any]]:
    """Readings waiting for the farmer. Vault papers' readings show only while the vault is open."""
    out = []
    for r in con.execute("SELECT uid FROM docs WHERE status='read' AND deleted_at IS NULL ORDER BY updated_at DESC"):
        d = _docs.one(con, r[0], vault_dir)
        if d.get("locked"):
            out.append(dict(d, reading=None))
            continue
        out.append(dict(d, reading=reading(d, vault_dir)))
    return out


def _num(v: Any) -> Optional[float]:
    try:
        return _plain.number(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def accept(con: sqlite3.Connection, uid: str, data: Dict[str, Any], vault_dir: Optional[str]) -> Dict[str, Any]:
    """File a checked reading (as the farmer left it): soil rows, a certificate's dates, land parcels, a map's facts."""
    d = _docs.one(con, uid, vault_dir)
    if d.get("locked"):
        raise PermissionError("open the vault to file a land paper's reading")
    kept = reading(d, vault_dir) or {"kind": d["kind"]}
    data = data if data is not None else kept.get("data") or {}
    now, filed = _now(), {}
    if d["kind"] == "soil_report":
        # A report filed again keeps where each sample was put on the farm (matched by the sample's name).
        where = {r[0] or "": r[1] for r in con.execute(
            "SELECT sample, area_uid FROM soil_tests WHERE doc_uid=? AND deleted_at IS NULL AND area_uid IS NOT NULL", (uid,))}
        con.execute("UPDATE soil_tests SET deleted_at=? WHERE doc_uid=? AND deleted_at IS NULL", (now, uid))
        day = _docs._date(data.get("day")) or d.get("day")
        n = 0
        from . import soil as _soil
        for s in data.get("samples") or []:
            f = _soil.from_reading(s)            # values filed by their names, never by their order
            attrs = {"values": f.pop("values"), "ranges": f.pop("ranges", None), "lab": data.get("lab"),
                     "report_no": data.get("report_no"), "collected_on": _docs._date(data.get("collected_on")),
                     "npk_unit": s.get("units") or data.get("npk_unit")}
            con.execute("INSERT INTO soil_tests (uid, day, doc_uid, sample, area_uid, ph, ec, oc_pct, n, p, k, attrs, "
                        "created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'desktop')",
                        (str(_ids.uuid4()), day, uid, s.get("sample"), where.get(s.get("sample") or ""),
                         f.get("ph"), f.get("ec"), f.get("oc_pct"),
                         f.get("n"), f.get("p"), f.get("k"), json.dumps({k: v for k, v in attrs.items() if v}), now, now))
            n += 1
        filed = {"soil_samples": n}
        if day and not d.get("day"):
            con.execute("UPDATE docs SET day=? WHERE uid=?", (day, uid))
    elif d["kind"] == "certificate":
        exp, iss = _docs._date(data.get("expires")), _docs._date(data.get("issued"))
        con.execute("UPDATE docs SET expires_on=COALESCE(?, expires_on), day=COALESCE(?, day) WHERE uid=?", (exp, iss, uid))
        if d.get("cert_uid"):
            fill_cert(con, d["cert_uid"], data)
        filed = {"expires_on": exp, "issued": iss}
    elif d["kind"] == "land_paper":
        from . import vault as _vault
        con.execute("UPDATE land_parcels SET deleted_at=? WHERE doc_uid=? AND deleted_at IS NULL", (now, uid))
        n = 0
        for p in data.get("parcels") or []:
            pid = str(_ids.uuid4())
            ha = _num(p.get("extent_ha"))
            if ha is None and _num(p.get("extent_acres")) is not None:
                ha = round(_num(p.get("extent_acres")) / 2.4711, 4)
            seal = lambda f, v: _vault.seal_text(vault_dir, pid, f, str(v)) if v not in (None, "") else None  # noqa: E731
            con.execute("INSERT INTO land_parcels (uid, survey_no, doc_uid, extent_ha, village, taluk, district, attrs, "
                        "created_at, updated_at, device_uid) VALUES (?,?,?,?,?,?,?,?,?,?,'desktop')",
                        (pid, seal("survey_no", p.get("survey_no")), uid, ha, seal("village", data.get("village")),
                         seal("taluk", data.get("taluk")), seal("district", data.get("district")),
                         json.dumps({"sealed": seal("attrs", json.dumps({"paper": data.get("paper"), "day": data.get("day"),
                                                                          "owners": data.get("owners"), "notes": p.get("notes"),
                                                                          "encumbrances": data.get("encumbrances")}))}),
                         now, now))
            n += 1
        filed = {"parcels": n}
    else:
        filed = {"kept": True}
    _store(con, d, vault_dir, dict({k: v for k, v in kept.items() if k != "before"}, data=data, checked=now, filed=filed), "checked")
    return dict(_docs.one(con, uid, vault_dir), filed=filed)


def fill_cert(con: sqlite3.Connection, cert_uid: str, data: Dict[str, Any]) -> None:
    """The certification takes the newest certificate's facts; an older certificate never overwrites a newer one."""
    exp, iss, now = _docs._date(data.get("expires")), _docs._date(data.get("issued")), _now()
    cur = con.execute("SELECT expires_on FROM certifications WHERE uid=?", (cert_uid,)).fetchone()
    if cur and (not cur[0] or not exp or exp >= cur[0]):
        live = bool(exp and exp >= dt.date.today().isoformat())
        con.execute("UPDATE certifications SET expires_on=COALESCE(?, expires_on), certified_on=COALESCE(?, certified_on), "
                    "number=COALESCE(?, number), body=COALESCE(?, body), status=CASE WHEN ? THEN 'Certified' ELSE status END, "
                    "updated_at=? WHERE uid=?", (exp, iss, data.get("number"), data.get("body"), live, now, cert_uid))


def throw_away(con: sqlite3.Connection, uid: str, vault_dir: Optional[str]) -> Dict[str, Any]:
    """Drop a reading. What an earlier one filed is still filed, so the paper goes back to that reading, not to new."""
    d = _docs.one(con, uid, vault_dir)
    if d.get("locked"):
        raise PermissionError("open the vault to throw a land paper's reading away")
    before = (reading(d, vault_dir) or {}).get("before")
    _store(con, d, vault_dir, before, "checked" if before else "new")
    return _docs.one(con, uid, vault_dir)


def soil(con: sqlite3.Connection) -> List[Dict[str, Any]]:
    cols = ("uid", "day", "doc_uid", "sample", "ph", "ec", "oc_pct", "n", "p", "k", "attrs")
    return [dict(zip(cols, r), attrs=json.loads(r[-1] or "{}")) for r in con.execute(
        "SELECT %s FROM soil_tests WHERE deleted_at IS NULL ORDER BY day DESC, sample" % ", ".join(cols))]


def parcels(con: sqlite3.Connection, vault_dir: Optional[str]) -> Dict[str, Any]:
    """The land parcels: total extent always; survey numbers, places and owners only while the vault is open."""
    from . import vault as _vault
    rows = con.execute("SELECT uid, survey_no, doc_uid, extent_ha, village, taluk, district, attrs FROM land_parcels "
                       "WHERE deleted_at IS NULL").fetchall()
    open_ = bool(vault_dir) and _vault.is_open(vault_dir)
    out = []
    for uid, sn, doc, ha, vil, tal, dis, attrs in rows:
        p = {"uid": uid, "doc_uid": doc, "extent_ha": ha}
        if open_:
            o = lambda f, v: _vault.open_text(vault_dir, uid, f, v)  # noqa: E731
            more = json.loads(o("attrs", json.loads(attrs or "{}").get("sealed")) or "{}")
            p.update(survey_no=o("survey_no", sn), village=o("village", vil), taluk=o("taluk", tal),
                     district=o("district", dis), **more)
        out.append(p)
    # One parcel is often on several papers (the land record, a mutation, a tax receipt): the total counts each
    # survey number in each village once. The survey numbers can be read only while the vault is open, so the total
    # worked out then is kept, and shown while it is locked (the plain sum only before the vault has ever been open).
    if open_:
        seen: Dict[Any, float] = {}
        for p in out:
            key = (re.sub(r"\s+", "", str(p.get("survey_no") or "")).lower(), str(p.get("village") or "").strip().lower())
            if not key[0]:
                key = ("#" + p["uid"], "")
            seen[key] = max(seen.get(key) or 0, p["extent_ha"] or 0)
        total = round(sum(seen.values()), 4)
        keep = json.dumps({"ha": total, "rows": sorted(p["uid"] for p in out)})
        was = con.execute("SELECT value FROM farm_meta WHERE key='land_total_ha'").fetchone()
        if not was or was[0] != keep:   # written only when it changed (this is a read)
            try:
                con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('land_total_ha', ?)", (keep,))
                con.commit()
            except sqlite3.OperationalError:   # busy: kept next time
                con.rollback()
    else:
        kept = con.execute("SELECT value FROM farm_meta WHERE key='land_total_ha'").fetchone()
        k = json.loads(kept[0]) if kept else None
        total = k["ha"] if k and k.get("rows") == sorted(p["uid"] for p in out) else \
            round(sum(p["extent_ha"] or 0 for p in out), 4)
    return {"parcels": out, "locked": not open_, "total_ha": total}
