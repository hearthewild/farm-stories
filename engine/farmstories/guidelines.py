"""The guideline watcher: once a week, look at each organic standard's official documents (certs.SOURCES) and say when
they change.

For each source it keeps a fingerprint of the text (PDFs read with pypdf, web pages with the tags stripped) and the
text itself in <farm>.media/guidelines/. The first look is the baseline. When the text changes, the old and new are
compared line by line and the farmer sees "PGS-India guidelines (revised) changed on <date>: 14 lines added, 3 gone",
with the changed lines, a link to the document, and an email if alerts are on. The farmer marks it seen once they have
checked their checklist against it; the checklist itself is never changed by the watcher.

Kept in farm_meta: "guide_state" {url: {hash, etag, modified, checked_on, file, error}}, "guide_changes" [...],
"guide_checked" (the date of the last weekly look)."""
import datetime as dt
import difflib
import hashlib
import html
import io
import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

EVERY_DAYS = 7
Fetch = Callable[[str, Dict[str, str]], Tuple[int, bytes, Dict[str, str]]]


def _meta(con: sqlite3.Connection, k: str) -> Optional[str]:
    r = con.execute("SELECT value FROM farm_meta WHERE key=?", (k,)).fetchone()
    return r[0] if r else None


def _put(con: sqlite3.Connection, k: str, v: Any) -> None:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def http_get(url: str, headers: Dict[str, str]) -> Tuple[int, bytes, Dict[str, str]]:
    from .weather import UA
    req = urllib.request.Request(url, headers=dict(headers, **{"User-Agent": UA}))
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, r.read(), {k.lower(): v for k, v in r.headers.items()}
    except urllib.error.HTTPError as ex:
        if ex.code == 304:
            return 304, b"", {}
        raise


def text_of(data: bytes, url: str, ctype: str = "") -> List[str]:
    """The document's words as lines, with spacing and page furniture evened out so only real changes show."""
    if data[:5] == b"%PDF-" or url.lower().endswith(".pdf") or "pdf" in ctype:
        from pypdf import PdfReader
        raw = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    else:
        t = data.decode("utf-8", "replace")
        t = re.sub(r"(?is)<(script|style|nav|footer|header|noscript)\b.*?</\1>", " ", t)
        t = re.sub(r"(?i)<(br|/p|/div|/li|/h[1-6]|/tr)\s*/?>", "\n", t)
        raw = html.unescape(re.sub(r"<[^>]+>", " ", t))
    out = []
    for line in raw.splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if len(line) < 3 or re.fullmatch(r"(page )?\d+( of \d+)?", line, re.I) or \
                re.search(r"(?i)visitor|last (updated|modified|reviewed)|copyright|©|all rights reserved|skip to (main )?content", line):
            continue
        out.append(line)
    return out


# Parts of a document watched on their own: the inspection form inside the PGS-India guidelines (pages 60-68), so a
# change to the form itself is told apart from edits elsewhere in the 200-page document.
SECTIONS = {"pgs": [("format9", "PGS-India inspection form (Format-9)", r"^Format\s*-\s*9$", r"^Format\s*-\s*10$")]}
# The form's 10 subjects, as their headings read in the text (see inspection.SUBJECTS).
SUBJECT_HEADS = [("habitat", "1. Habitat management", r"^Habitat\b"), ("diversity", "2. Diversity", r"^Diversity\b"),
                 ("livestock", "3. Integration of livestock", r"^Integration of\b"), ("soil", "4. Soil and water conservation", r"^Soil and water\b"),
                 ("contamination", "5. Contamination control", r"^Contamination\b"), ("seeds", "6. Seed and planting material", r"^Seed\b"),
                 ("fertility", "7. Fertilisation", r"^Fertili[sz]ation\b"), ("pests", "8. Pest management", r"^Pest\b"),
                 ("cleaning", "9. Cleaning of tools and equipment", r"^Cleaning of\b"), ("storage", "10. Storage and transport", r"^Storage and\b"),
                 ("closing", "The closing rule and declaration", r"^List of Non Comp")]


def section(lines: List[str], start: str, end: str) -> List[str]:
    """The lines from the heading matching `start` up to (not including) the one matching `end`; page footers dropped."""
    a = next((i for i, l in enumerate(lines) if re.match(start, l, re.I)), None)
    if a is None:
        return []
    b = next((i for i in range(a + 1, len(lines)) if re.match(end, lines[i], re.I)), len(lines))
    return [l for l in lines[a:b] if not re.fullmatch(r"\d+\s*\|\s*P\s*a\s*g\s*e", l)]


def _blocks(lines: List[str]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {"top": []}
    cur = "top"
    for l in lines:
        hit = next((k for k, _, rx in SUBJECT_HEADS if re.match(r"(?:\d+\.?\s+)?" + rx[1:], l, re.I)), None)
        if hit and hit not in out:
            cur = hit
            out[cur] = []
        out[cur].append(l)
    return out


def _watch_sections(std: str, url: str, lines: List[str], st: Dict[str, Any], changes: List[Dict[str, Any]],
                    today: dt.date, media_dir: str) -> List[str]:
    """Check each watched section of this document; returns what was found for each (baseline, same, changed, missing)."""
    res = []
    secs = st.setdefault("sections", {})
    for key, title, a, b in (SECTIONS.get(std, []) if url.lower().endswith(".pdf") else []):
        part = section(lines, a, b)
        prev = secs.get(key) or {}
        if not part:
            secs[key] = dict(prev, missing=today.isoformat())
            if prev.get("hash"):
                changes.append({"std": std, "title": title, "url": url, "seen_on": today.isoformat(), "state": "new", "section": key,
                                "added": 0, "gone": 0, "sample_added": [], "sample_gone": [], "subjects": [],
                                "summary": "The form could not be found in the document any more: it may have been moved, renumbered or removed."})
                res.append("%s missing" % key)
            continue
        h = hashlib.sha256("\n".join(part).encode()).hexdigest()
        if prev.get("hash") == h:
            res.append("%s same" % key)
            continue
        name = "%s-%s-%s.txt" % (std, key, h[:12])
        with open(os.path.join(_dir(media_dir), name), "w", encoding="utf-8") as f:
            f.write("\n".join(part))
        if prev.get("hash"):
            try:
                with open(os.path.join(_dir(media_dir), prev["file"]), encoding="utf-8") as f:
                    old = f.read().splitlines()
            except OSError:
                old = []
            ob, nb = _blocks(old), _blocks(part)
            subjects = [t for k, t, _ in SUBJECT_HEADS if ob.get(k) != nb.get(k)]
            diff = [d for d in difflib.unified_diff(old, part, lineterm="", n=0) if d[:1] in "+-" and d[:3] not in ("+++", "---")]
            plus = [d[1:] for d in diff if d[0] == "+"]
            minus = [d[1:] for d in diff if d[0] == "-"]
            changes.append({"std": std, "title": title, "url": url, "seen_on": today.isoformat(), "state": "new", "section": key,
                            "added": len(plus), "gone": len(minus), "sample_added": plus[:12], "sample_gone": minus[:12], "subjects": subjects,
                            "summary": "The inspection form itself changed%s: %d lines added, %d gone. The checklist in the app follows the "
                                       "old form until it is updated." % (" under " + ", ".join(subjects) if subjects else "", len(plus), len(minus))})
            res.append("%s changed" % key)
        else:
            res.append("%s baseline" % key)
        secs[key] = {"hash": h, "file": name, "since": today.isoformat(), "lines": len(part)}
    return res


def _dir(media_dir: str) -> str:
    return os.path.join(media_dir, "guidelines")


def check(con: Union[sqlite3.Connection, Callable[[], sqlite3.Connection]], media_dir: str, fetch: Optional[Fetch] = None,
          today: Optional[dt.date] = None, stop: Optional[Callable[[], bool]] = None) -> Dict[str, Any]:
    """Look at every source now. Returns what was found. `stop` (the farm closing) ends the look between documents
    without saving anything, so the whole look runs again next time. `con` may be a function that opens the farm
    file: then it is open only to read the last look and to save this one, never during the downloads (each can take
    up to 90 s, and Windows can't move or delete a file that is open)."""
    own = callable(con) and not isinstance(con, sqlite3.Connection)
    from . import certs as _certs
    fetch = fetch or http_get
    today = today or dt.date.today()
    c = con() if own else con
    try:
        state = json.loads(_meta(c, "guide_state") or "{}")
        changes = json.loads(_meta(c, "guide_changes") or "[]")
    finally:
        if own:
            c.close()
    os.makedirs(_dir(media_dir), exist_ok=True)
    found = []
    for std, sources in _certs.SOURCES.items():
        for title, url in sources:
            if stop and stop():
                return {"checked_on": None, "found": found, "stopped": True}
            st = state.get(url, {})
            head = {}
            if st.get("etag"):
                head["If-None-Match"] = st["etag"]
            if st.get("modified"):
                head["If-Modified-Since"] = st["modified"]
            try:
                code, data, hdrs = fetch(url, head)
            except Exception as ex:  # noqa: BLE001 - the site may be down; try next week
                st.update(error=str(ex)[:200], checked_on=today.isoformat())
                state[url] = st
                found.append({"url": url, "result": "not reached"})
                continue
            st.update(checked_on=today.isoformat(), error=None)
            if code == 304:
                if SECTIONS.get(std) and url.lower().endswith(".pdf") and st.get("file") and not st.get("sections"):
                    try:
                        with open(os.path.join(_dir(media_dir), st["file"]), encoding="utf-8") as f:
                            _watch_sections(std, url, f.read().splitlines(), st, changes, today, media_dir)
                    except OSError:
                        pass
                state[url] = st
                found.append({"url": url, "result": "same"})
                continue
            try:
                lines = text_of(data, url, hdrs.get("content-type", ""))
            except Exception as ex:  # noqa: BLE001 - a broken file
                st["error"] = "couldn't read it: %s" % str(ex)[:150]
                state[url] = st
                found.append({"url": url, "result": "unreadable"})
                continue
            h = hashlib.sha256("\n".join(lines).encode()).hexdigest()
            st.update(etag=hdrs.get("etag"), modified=hdrs.get("last-modified"))
            parts = _watch_sections(std, url, lines, st, changes, today, media_dir)
            if st.get("hash") == h:
                state[url] = st
                found.append({"url": url, "result": "same", "sections": parts})
                continue
            name = "%s-%s.txt" % (std, h[:12])
            with open(os.path.join(_dir(media_dir), name), "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            if st.get("hash"):
                old = []
                try:
                    with open(os.path.join(_dir(media_dir), st["file"]), encoding="utf-8") as f:
                        old = f.read().splitlines()
                except OSError:
                    pass
                diff = [d for d in difflib.unified_diff(old, lines, lineterm="", n=0) if d[:1] in "+-" and d[:3] not in ("+++", "---")]
                plus = [d[1:] for d in diff if d[0] == "+"]
                minus = [d[1:] for d in diff if d[0] == "-"]
                form = [p for p in parts if p.endswith("same")]
                changes.append({"std": std, "title": title, "url": url, "seen_on": today.isoformat(), "state": "new",
                                "added": len(plus), "gone": len(minus), "sample_added": plus[:8], "sample_gone": minus[:8],
                                "summary": "%d lines added, %d gone.%s" % (len(plus), len(minus), " The inspection form (Format-9) is unchanged." if form else "") +
                                           ("\nNew: " + " / ".join(x[:160] for x in plus[:3]) if plus else "")})
                found.append({"url": url, "result": "changed", "sections": parts})
            else:
                found.append({"url": url, "result": "baseline", "sections": parts})
            st.update(hash=h, file=name, since=today.isoformat())
            state[url] = st
    if stop and stop():
        return {"checked_on": None, "found": found, "stopped": True}
    c = con() if own else con
    try:
        _put(c, "guide_state", state)
        _put(c, "guide_changes", changes[-100:])
        _put(c, "guide_checked", today.isoformat())
        c.commit()
    finally:
        if own:
            c.close()
    return {"checked_on": today.isoformat(), "found": found}


def due(con: sqlite3.Connection, today: Optional[dt.date] = None) -> bool:
    last = _meta(con, "guide_checked")
    today = today or dt.date.today()
    return not last or (today - dt.date.fromisoformat(json.loads(last))).days >= EVERY_DAYS


def status(con: sqlite3.Connection) -> Dict[str, Any]:
    from . import certs as _certs
    state = json.loads(_meta(con, "guide_state") or "{}")
    last = _meta(con, "guide_checked")
    return {"checked_on": json.loads(last) if last else None,
            "sources": [{"std": std, "title": t, "url": u, "checked_on": state.get(u, {}).get("checked_on"),
                         "since": state.get(u, {}).get("since"), "error": state.get(u, {}).get("error"),
                         "sections": [{"key": k, "title": t, **(state.get(u, {}).get("sections", {}).get(k) or {})} for k, t, _, _ in (SECTIONS.get(std, []) if u.lower().endswith(".pdf") else [])]}
                        for std, src in _certs.SOURCES.items() for t, u in src],
            "changes": [dict(c, i=i) for i, c in enumerate(json.loads(_meta(con, "guide_changes") or "[]"))][::-1]}


def mark_seen(con: sqlite3.Connection, i: int) -> Dict[str, Any]:
    changes = json.loads(_meta(con, "guide_changes") or "[]")
    if not 0 <= i < len(changes):
        raise KeyError("no such change")
    changes[i]["state"] = "seen"
    _put(con, "guide_changes", changes)
    con.commit()
    return status(con)
