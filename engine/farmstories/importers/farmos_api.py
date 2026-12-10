"""Read a farmOS 3 farm through its own API into a plain bundle, for importers/farmos.py.

This is how most farmers can bring their farmOS history across: it needs only the farmOS address and a farmOS
username and password (any farmOS 3: on your own server, or hosted). The password is used once, to ask farmOS for a
key that lasts an hour; it is never saved. Nothing is changed in farmOS: every request is a read.

It writes the same bundle as farmos_dump.py (which reads the database directly):

  <out>/farmos.json   assets, logs, quantities, terms and files, with their links, as farmOS has them
  <out>/files/...     every photo and document an asset or log points to

farmOS's sign-in for apps: its standard client "farm" with a password (the "Default API Consumer" and "OAuth2
password grant" modules; an administrator turns them on). A farm that only allows other sign-ins can pass a key
it made instead (FARMOS_TOKEN).
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterator, List, Optional

TIMEOUT = 60
AGENT = "FarmStories-farmOS-import"
MAX_PAGE = 32 * 1024 ** 2          # one page of records; farmOS's own are well under 1 MB
MAX_PAGES = 20000                  # pages of one kind (50 records each: a million records)
MAX_FILE = 300 * 1024 ** 2         # one photo or document
ROOM = 1024 ** 3                   # leave at least this much free on the disk
MAX_TIME = 4 * 3600                # the whole read
SAFE_EXT = re.compile(r"^\.[a-z0-9]{1,8}$")


class FarmOSError(Exception):
    """Something the farmer can act on, in plain words."""


NOT_FARMOS = ("That address answered, but not like farmOS. Check it is your farmOS address, "
              "e.g. https://myfarm.farmos.net.")
TOO_SLOW = ("The connection to farmOS was too slow or dropped. Nothing was added yet. Try again on a steadier "
            "connection: what was already fetched is kept.")


def _trouble(code: int) -> str:
    return ("farmOS had a problem (error %d). Try again later; if it keeps happening, tell whoever runs your farmOS."
            % code)


def _slow(e: BaseException) -> bool:
    """Too slow or cut off, as against nothing there at all (refused, no such name): those mean a wrong address."""
    r = getattr(e, "reason", e)
    if isinstance(r, ConnectionRefusedError):
        return False
    return isinstance(r, (TimeoutError, ConnectionResetError, ConnectionAbortedError, BrokenPipeError)) \
        or "timed out" in str(r).lower()


class FarmOSStop(FarmOSError):
    """Stops the whole import (not just one file): out of time, out of room, or farmOS going round in circles."""


def _ts(v: Optional[str]) -> int:
    """farmOS's '2025-07-20T10:00:00+00:00' as seconds since 1970 (what the database keeps)."""
    if not v:
        return 0
    return int(dt.datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp())


def _text(v: Any) -> Optional[str]:
    """A long text field ({'value': ..., 'format': ...}) as plain text."""
    if isinstance(v, dict):
        v = v.get("value")
    return v.strip() if isinstance(v, str) and v.strip() else None


def _geom(v: Any) -> Optional[str]:
    return v.get("value") if isinstance(v, dict) and v.get("value") else None


def _ids(rel: Dict[str, Any], name: str) -> List[int]:
    """The drupal ids a relationship points to (one or many)."""
    d = (rel.get(name) or {}).get("data")
    if not d:
        return []
    out = []
    for x in d if isinstance(d, list) else [d]:
        i = (x.get("meta") or {}).get("drupal_internal__target_id")
        if isinstance(i, int) or (isinstance(i, str) and i.isdigit()):
            out.append(int(i))
    return out


def base_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not url:
        raise FarmOSError("Type your farmOS address, e.g. https://myfarm.farmos.net")
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    u = urllib.parse.urlsplit(url)                       # host names have no capitals: farmOS's own links never do
    return urllib.parse.urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path, "", "")).rstrip("/")


def file_name(fid: int, filename: Optional[str], uri: Optional[str]) -> str:
    """The name a farmOS file is saved under: its number and a plain extension. Never a name farmOS chose, which could
    hold folders, '..', a drive or a backslash (on Windows that would reach outside the bundle)."""
    for n in (filename, uri):
        ext = os.path.splitext((n or "").replace("\\", "/").rsplit("/", 1)[-1])[1].lower()
        if SAFE_EXT.match(ext):
            return "%d%s" % (fid, ext)
    return str(fid)


def inside(root: str, path: str) -> bool:
    """True if path is root itself or lies inside it, after following any links."""
    root, path = os.path.realpath(root), os.path.realpath(path)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def is_local(url: str) -> bool:
    """A farmOS on this computer or this network, where plain http is all there may be: localhost, a .local name, or an
    address (not a name that merely starts like one) that is loopback or private."""
    h = (urllib.parse.urlparse(url).hostname or "").lower()
    if h == "localhost" or h.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def site(url: str) -> tuple:
    """(scheme, host, port) with the host in small letters: two addresses are the same site only if all three match."""
    u = urllib.parse.urlparse(url)
    scheme = (u.scheme or "").lower()
    try:
        port = u.port or {"https": 443, "http": 80}.get(scheme)
    except ValueError:
        port = None
    return scheme, (u.hostname or "").lower(), port


class _SameSiteOnly(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to the same farmOS; anywhere else (or from https to http) stops the import, so the
    sign-in key never goes along."""

    def __init__(self, base: str):
        super().__init__()
        self.base = base

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001 - urllib's own signature
        newurl = urllib.parse.urljoin(req.full_url, newurl)
        if site(newurl) != site(self.base):
            raise FarmOSError("farmOS sent the import on to another site (%s); stopped, so your farmOS sign-in "
                              "stays with your farmOS." % (urllib.parse.urlparse(newurl).netloc or newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener(base: str) -> Callable[..., Any]:
    return urllib.request.build_opener(_SameSiteOnly(base)).open


class Client:
    def __init__(self, url: str, token: str, opener: Optional[Callable[..., Any]] = None):
        self.url = base_url(url)
        self.token = token
        self.open = opener or _opener(self.url)
        self.deadline = time.monotonic() + MAX_TIME
        self.stopped: Callable[[], bool] = lambda: False      # the engine sets this: True once it is closing
        self.pages = 0                                          # read so far: a refusal after the first means the key ran out

    def _in_time(self) -> None:
        if self.stopped():
            raise FarmOSStop("Farm Stories was closing, so the import stopped. Run it again: what was already "
                             "fetched is kept.")
        if time.monotonic() > self.deadline:
            raise FarmOSStop("Reading farmOS has taken more than %d hours, so it stopped." % (MAX_TIME // 3600))

    @classmethod
    def sign_in(cls, url: str, username: str, password: str, opener: Optional[Callable[..., Any]] = None) -> "Client":
        url = base_url(url)
        if not url.lower().startswith("https://") and not is_local(url):
            raise FarmOSError("That address starts with http://, so your password would cross the internet unprotected. "
                              "Use the https:// address of your farmOS.")
        op = opener or _opener(url)
        body = urllib.parse.urlencode({"grant_type": "password", "client_id": "farm", "username": username,
                                       "password": password}).encode()
        req = urllib.request.Request(url + "/oauth/token", data=body, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": AGENT})
        try:
            with op(req, timeout=TIMEOUT) as r:
                answer = json.load(r)
            tok = answer.get("access_token") if isinstance(answer, dict) else None
        except urllib.error.HTTPError as e:
            try:
                why = json.load(e)
            except Exception:  # noqa: BLE001 - not JSON: farmOS isn't there, or something in front of it answered
                why = {}
            if not isinstance(why, dict):
                why = {}
            if e.code == 404:
                raise FarmOSError("No farmOS answered at %s. Check the address." % url) from None
            if why.get("error") in ("invalid_grant", "invalid_credentials"):
                raise FarmOSError("farmOS did not accept that username and password. Check them and try again.") from None
            if why.get("error") in ("invalid_client", "unauthorized_client", "unsupported_grant_type"):
                raise FarmOSError("This farmOS does not let apps sign in with a password. In farmOS, an administrator "
                                  "can turn on the modules 'Default API Consumer' and 'OAuth2 password grant'.") from None
            if e.code >= 500:
                raise FarmOSError(_trouble(e.code)) from None
            if why.get("error_description") or why.get("message"):
                raise FarmOSError("farmOS said: %s" % (why.get("error_description") or why.get("message"))) from None
            raise FarmOSError(NOT_FARMOS) from None
        except ValueError:                                   # not JSON: a web page, not farmOS's sign-in
            raise FarmOSError(NOT_FARMOS) from None
        except (urllib.error.URLError, OSError) as e:
            if _slow(e):
                raise FarmOSError(TOO_SLOW) from None
            raise FarmOSError("Could not reach %s. Check the address, and that this computer (or your farm's server) "
                              "is online." % url) from None
        if not tok:
            raise FarmOSError(NOT_FARMOS)
        return cls(url, tok, op)

    def _req(self, url: str, accept: str = "application/vnd.api+json") -> urllib.request.Request:
        if not url.startswith("http"):
            url = self.url + url
        # Only ever send the key to the farmOS we signed in to, the same way (a 'next' link or file address could point
        # elsewhere, or to plain http on a farmOS behind a proxy that isn't set up for it).
        if site(url) != site(self.url):
            if site(url)[1:] == site(self.url)[1:] or (site(url)[1] == site(self.url)[1] and site(url)[0] == "http"):
                raise FarmOSError("farmOS gave a plain http:// link (%s), so your sign-in would cross the network "
                                  "unprotected; stopped. Whoever runs your farmOS can set it to give https:// links."
                                  % urllib.parse.urlparse(url).netloc)
            raise FarmOSError("farmOS pointed to another site (%s); stopped." % urllib.parse.urlparse(url).netloc)
        return urllib.request.Request(url, headers={"Authorization": "Bearer " + self.token, "Accept": accept,
                                                    "User-Agent": AGENT})

    def get(self, path: str) -> Dict[str, Any]:
        self._in_time()
        try:
            with self.open(self._req(path), timeout=TIMEOUT) as r:
                body = r.read(MAX_PAGE + 1)
            if len(body) > MAX_PAGE:
                raise FarmOSStop("farmOS sent a page of records far too big to read (over %d MB); stopped."
                                 % (MAX_PAGE // 1024 ** 2))
            d = json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code == 401 and self.pages:
                raise FarmOSError("farmOS stopped accepting the sign-in partway through (it lasts about an hour). "
                                  "Run it again: what was already fetched is kept, and only the rest is fetched.") from None
            if e.code in (401, 403):
                raise FarmOSError("This farmOS account can't read your farm's records. Sign in with a farmOS "
                                  "manager or owner account.") from None
            if e.code == 404 and not self.pages:
                raise FarmOSError(NOT_FARMOS) from None
            if e.code >= 500:
                raise FarmOSError(_trouble(e.code)) from None
            raise FarmOSError("farmOS refused a request (error %d). Try again later." % e.code) from None
        except ValueError:
            raise FarmOSError(NOT_FARMOS) from None
        except (urllib.error.URLError, OSError) as e:
            raise FarmOSError(TOO_SLOW) from None
        if not isinstance(d, dict):
            raise FarmOSError(NOT_FARMOS)
        self.pages += 1
        return d

    def all(self, path: str) -> Iterator[Dict[str, Any]]:
        """Every record of one kind, page after page."""
        nxt: Optional[str] = path + ("&" if "?" in path else "?") + "page%5Blimit%5D=50"
        seen = set()
        while nxt:
            if nxt in seen or len(seen) >= MAX_PAGES:
                raise FarmOSStop("farmOS kept sending more pages of the same records; stopped.")
            seen.add(nxt)
            d = self.get(nxt)
            yield from d.get("data") or []
            nxt = ((d.get("links") or {}).get("next") or {}).get("href")

    def download(self, url: str, dest: str, size: int = 0) -> None:
        """One file, no bigger than farmOS said it is (or MAX_FILE), and never filling the disk."""
        self._in_time()
        if size > MAX_FILE:
            raise FarmOSError("it is over %d MB" % (MAX_FILE // 1024 ** 2))
        if shutil.disk_usage(os.path.dirname(dest) or ".").free < size + ROOM:
            raise FarmOSStop("There isn't enough room left on this disk for farmOS's photos and documents. "
                             "Make some room, then run it again.")
        cap = min(MAX_FILE, size + (1 << 20)) if size > 0 else MAX_FILE
        tmp = dest + ".part"
        got = 0
        try:
            with self.open(self._req(url, "*/*"), timeout=TIMEOUT) as r, open(tmp, "wb") as f:
                while True:
                    self._in_time()
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    got += len(chunk)
                    if got > cap:
                        raise FarmOSError("it is bigger than farmOS said")
                    f.write(chunk)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        os.replace(tmp, dest)


def read(c: Client, out: str, say: Callable[[str], None] = lambda s: None) -> Dict[str, Any]:
    """The whole farm as a bundle in `out` (farmos.json and files/). Files already there are not fetched again."""
    index = c.get("/api").get("links") or {}
    if not isinstance(index, dict) or not any(str(k).startswith("asset--") for k in index):
        raise FarmOSError(NOT_FARMOS)
    kinds = {k: (v.get("href") if isinstance(v, dict) else v) for k, v in index.items()}

    def of(prefix: str) -> List[str]:
        return sorted(k for k in kinds if k.startswith(prefix + "--"))

    terms: Dict[str, Dict[str, Any]] = {}
    for k in of("taxonomy_term"):
        for t in c.all(kinds[k]):
            a = t["attributes"]
            terms[str(a["drupal_internal__tid"])] = {"vocabulary": k.split("--", 1)[1], "name": a.get("name")}
    name = lambda tid: terms.get(str(tid), {}).get("name")  # noqa: E731

    assets = []
    for k in of("asset"):
        for x in c.all(kinds[k]):
            a, r = x["attributes"], x.get("relationships") or {}
            assets.append({"id": a["drupal_internal__id"], "type": k.split("--", 1)[1], "name": (a.get("name") or "").strip(),
                           "status": a.get("status"), "notes": _text(a.get("notes")), "created": _ts(a.get("created")),
                           "changed": _ts(a.get("changed")), "is_location": bool(a.get("is_location")),
                           "geometry": _geom(a.get("intrinsic_geometry")),
                           "land_type": a.get("land_type"),
                           "parents": _ids(r, "parent"),
                           "plant_types": [name(i) for i in _ids(r, "plant_type")],
                           "images": _ids(r, "image"), "files": _ids(r, "file"),
                           # where farmOS says it is now (from its movement logs): only the API gives these
                           "now_geometry": _geom(a.get("geometry")), "now_locations": _ids(r, "location")})
    say("%d assets" % len(assets))

    qty: Dict[int, Dict[str, Any]] = {}
    for k in of("quantity"):
        for x in c.all(kinds[k]):
            a, r = x["attributes"], x.get("relationships") or {}
            v = a.get("value") or {}
            val = v.get("decimal")
            if val is None and v.get("numerator") is not None and v.get("denominator"):
                val = float(v["numerator"]) / float(v["denominator"])
            inv = _ids(r, "inventory_asset")
            qty[a["drupal_internal__id"]] = {"measure": a.get("measure"), "value": float(val) if val not in (None, "") else None,
                                             "unit": (name(_ids(r, "units")[0]) if _ids(r, "units") else None),
                                             "label": a.get("label"), "inventory": a.get("inventory_adjustment"),
                                             "inventory_asset": inv[0] if inv else None}

    logs = []
    for k in of("log"):
        for x in c.all(kinds[k]):
            a, r = x["attributes"], x.get("relationships") or {}
            logs.append({"id": a["drupal_internal__id"], "type": k.split("--", 1)[1], "name": (a.get("name") or "").strip(),
                         "status": a.get("status"), "notes": _text(a.get("notes")), "timestamp": _ts(a.get("timestamp")),
                         "created": _ts(a.get("created")), "is_movement": bool(a.get("is_movement")),
                         "geometry": _geom(a.get("geometry")), "assets": _ids(r, "asset"), "locations": _ids(r, "location"),
                         "quantities": [qty[i] for i in _ids(r, "quantity") if i in qty],
                         "categories": [name(i) for i in _ids(r, "category")],
                         "images": _ids(r, "image"), "files": _ids(r, "file")})
    logs.sort(key=lambda l: (l["timestamp"], l["id"]))
    say("%d logs" % len(logs))

    wanted = {i for x in assets + logs for i in x["images"] + x["files"]}
    files: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []
    if wanted and "file--file" in kinds:
        os.makedirs(os.path.join(out, "files"), exist_ok=True)
        for x in c.all(kinds["file--file"]):
            a = x["attributes"]
            fid = a["drupal_internal__fid"]
            if fid not in wanted:
                continue
            uri = a.get("uri") or {}
            rel = file_name(fid, a.get("filename"), uri.get("value"))
            dest = os.path.join(out, "files", rel)
            if not inside(os.path.join(out, "files"), dest):
                continue
            files[str(fid)] = {"name": a.get("filename"), "path": rel, "mime": a.get("filemime"),
                               "size": int(a.get("filesize") or 0), "created": _ts(a.get("created"))}
            if os.path.isfile(dest) and os.path.getsize(dest) == files[str(fid)]["size"]:
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if uri.get("url"):
                try:
                    c.download(uri["url"], dest, files[str(fid)]["size"])
                except FarmOSStop:
                    raise
                except (urllib.error.URLError, OSError, FarmOSError) as e:
                    missing.append(a.get("filename") or str(fid))
                    say("could not fetch %s: %s" % (a.get("filename"), e))
        say("%d photos and documents" % len(files))

    b = {"format": "farmos-bundle/1", "farmos": "3.x", "via": "api", "url": c.url, "terms": terms, "files": files,
         "assets": assets, "logs": logs, "files_missing": missing}
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "farmos.json"), "w", encoding="utf-8") as f:
        json.dump(b, f, ensure_ascii=False, indent=1)
    return b
