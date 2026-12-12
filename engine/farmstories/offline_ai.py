"""Offline AI: is Ollama here, is a model there, can this computer run one, and (only when asked) download one.

The journal and the Planner read with a model on the computer that runs the engine (through Ollama), or with Claude.
Farm Stories never downloads a model on its own: `pull` runs only when the farmer presses the button, after seeing the
size, the data warning and what this computer can manage.

  GET  /journal/offline-ai          check(): Ollama, the models there, this computer's memory and disk, each model's fit
  POST /journal/offline-ai/pull     {model, confirm: true}: download one model from the table, in the background;
                                    {model, confirm: true, update: true}: fetch a newer version of an installed one
  POST /journal/offline-ai/delete   {model, confirm: true}: remove an installed model, only when asked
  POST /journal/offline-ai/updates  {check: true}: ask Ollama's library now; {auto: true|false}: the farm's choice

Updates: once a day (and when asked) the engine asks Ollama's library for each installed model's fingerprint, a few
hundred bytes; a different one means a newer version. It is downloaded only when the farmer presses Update, or by
itself when they turned on "Update models by themselves" (off unless chosen: an update can be several GB).
"""
from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
import threading
import urllib.request
from typing import Any, Dict, List, Optional

from . import journal as _journal

GB = 1024 ** 3

# What each model needs. Easy to update: one row per model, smallest first.
#  download_gb: the download as Ollama lists it (https://ollama.com/library/qwen3/tags, checked 11 Dec 2026).
#  ram_min_gb:  below this the model probably can't run well. Ollama's own guide: "at least 8 GB of RAM available to
#               run the 7B models, 16 GB to run the 13B models" (https://github.com/ollama/ollama#readme).
#  ram_good_gb: comfortable: room for the model, the app and the computer's other work.
MODELS: List[Dict[str, Any]] = [
    {"model": "qwen3:4b", "download_gb": 2.5, "ram_min_gb": 8, "ram_good_gb": 8,
     "about": "small and quick; misses more, so check what it files"},
    {"model": "qwen3:8b", "download_gb": 5.2, "ram_min_gb": 8, "ram_good_gb": 16,
     "about": "a good middle: reads most entries well"},
    {"model": "qwen3:14b", "download_gb": 9.3, "ram_min_gb": 16, "ram_good_gb": 16,
     "about": "the best of these; reads like Claude on most entries, but slowly (about 20 s an entry)"},
]
DISK_SPARE_GB = 2          # room left over after a download, for the farm, updates and the computer itself
HEAVY = ("Offline models are heavy: a download of several gigabytes, and they need a lot of memory. "
         "On a modest computer they run slowly, and the computer may feel slow while one reads.")
DATA = ("Use Wi-Fi or a wired connection for this, not mobile data or a phone's hotspot: "
        "it downloads {gb} GB.")
INSTALL = [
    "Open ollama.com and press Download, for this computer (Mac, Windows or Linux).",
    "Install it like any other app and open it once: it then runs quietly in the background.",
    "Come back here and press Check again.",
]


REGISTRY = "https://registry.ollama.ai/v2/"
UPDATE_EVERY_S = 24 * 3600


def row(model: str) -> Optional[Dict[str, Any]]:
    return next((m for m in MODELS if m["model"] == model), None)


# ------------------------------------------------------------------ this computer

def _ram_gb() -> Optional[float]:
    try:
        if os.name == "nt":
            class MEM(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MEM()
            m.dwLength = ctypes.sizeof(MEM)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):  # type: ignore[attr-defined]
                return round(m.ullTotalPhys / GB, 1)
            return None
        return round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / GB, 1)
    except (AttributeError, ValueError, OSError):
        return None


def _gpu_gb() -> Optional[float]:
    """An NVIDIA card's own memory, where nvidia-smi is there; None otherwise."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=3).stdout
        mb = max(float(x) for x in out.split() if x.strip())
        return round(mb / 1024, 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def models_dir() -> str:
    """Where Ollama keeps its models (OLLAMA_MODELS, else the usual place for this computer)."""
    if os.environ.get("OLLAMA_MODELS"):
        return os.environ["OLLAMA_MODELS"]
    for d in (os.path.expanduser("~/.ollama/models"), "/usr/share/ollama/.ollama/models"):
        if os.path.isdir(d):
            return d
    return os.path.expanduser("~/.ollama/models")


def _disk_free_gb(path: str) -> Optional[float]:
    p = path
    while p and not os.path.exists(p):         # not made yet: the disk it would be on
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    try:
        return round(shutil.disk_usage(p or "/").free / GB, 1)
    except OSError:
        return None


def system() -> Dict[str, Any]:
    apple = platform.system() == "Darwin" and platform.machine() == "arm64"
    d = models_dir()
    return {"ram_gb": _ram_gb(), "apple_silicon": apple, "gpu_gb": None if apple else _gpu_gb(),
            "disk_free_gb": _disk_free_gb(d), "models_dir": d}


# ------------------------------------------------------------------ Ollama

def _installed() -> bool:
    if shutil.which("ollama"):
        return True
    for p in ("/Applications/Ollama.app", os.path.expanduser("~/Applications/Ollama.app"),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")):
        if p and os.path.exists(p):
            return True
    return False


def _version() -> Optional[str]:
    try:
        with urllib.request.urlopen(_journal.OLLAMA + "/api/version", timeout=2) as r:
            return str(json.loads(r.read()).get("version") or "?")
    except (OSError, ValueError):
        return None


def ollama() -> Dict[str, Any]:
    v = _version()
    return {"installed": bool(v) or _installed(), "running": bool(v), "version": v}


# ------------------------------------------------------------------ the fit

def fit(m: Dict[str, Any], sysinfo: Dict[str, Any]) -> Dict[str, Any]:
    """How one model suits this computer: 'good', 'slow' or 'no', whether the disk has room, and why, in words."""
    ram, free = sysinfo.get("ram_gb"), sysinfo.get("disk_free_gb")
    gpu = sysinfo.get("gpu_gb")
    mem = max(ram or 0, gpu or 0) or None       # an NVIDIA card with enough memory of its own carries the model
    need_disk = m["download_gb"] + DISK_SPARE_GB
    disk_ok = free is None or free >= need_disk
    if mem is None:
        level, words = "slow", "Couldn't read this computer's memory; it needs about %d GB to run well." % m["ram_min_gb"]
    elif mem < m["ram_min_gb"]:
        level = "no"
        words = ("This computer probably can't run this model well: it has %s GB of memory, and this model needs "
                 "about %d GB." % (_n(mem), m["ram_min_gb"]))
    elif mem < m["ram_good_gb"]:
        level = "slow"
        words = "It should run, slowly: %s GB of memory, and %d GB is comfortable." % (_n(mem), m["ram_good_gb"])
    else:
        level, words = "good", "This computer can run it (%s GB of memory)." % _n(mem)
    if not disk_ok:
        words += " Not enough free disk: it needs %s GB free and there is %s GB." % (_n(need_disk), _n(free))
    return dict(m, level=level, disk_ok=disk_ok, words=words, can_download=disk_ok and level != "no")


def _n(x: float) -> str:
    return ("%.1f" % x).rstrip("0").rstrip(".")


def suggest(fits: List[Dict[str, Any]]) -> Optional[str]:
    """The biggest model that runs well and fits on the disk; else the biggest that runs at all; else none (Claude)."""
    for level in ("good", "slow"):
        ok = [f for f in fits if f["level"] == level and f["disk_ok"]]
        if ok:
            return ok[-1]["model"]
    return None


# ------------------------------------------------------------------ the download (only when asked)

class Pull:
    """One download at a time, in the background; its progress for the page to show."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state: Dict[str, Any] = {"model": None, "running": False, "done": False, "error": None,
                                      "status": "", "completed": 0, "total": 0}

    def status(self) -> Dict[str, Any]:
        with self.lock:
            return dict(self.state)

    def _set(self, **kw: Any) -> None:
        with self.lock:
            self.state.update(kw)

    def start(self, model: str, confirm: bool, sysinfo: Optional[Dict[str, Any]] = None,
              run: Optional[Any] = None, update: bool = False) -> Dict[str, Any]:
        m = row(model)
        if update:                       # a newer version of a model already here (any model Ollama has)
            have = {x["name"]: x for x in installed()} if run is None else {model: {"size_gb": 0}}
            if model not in have:
                raise ValueError("that model isn't installed")
            m = m or {"model": model, "download_gb": have[model]["size_gb"]}
        if not m:
            raise ValueError("choose one of the models listed")
        if not confirm:
            raise ValueError("nothing downloads without your yes: press Download again to confirm")
        if not update:                   # an update only fetches what changed, and the model already runs here
            f = fit(m, sysinfo if sysinfo is not None else system())
            if not f["disk_ok"]:
                raise ValueError(f["words"])
        if run is None and not ollama()["running"]:
            raise ValueError("Ollama isn't running on this computer: open it, then try again")
        with self.lock:
            if self.state["running"]:
                raise ValueError("a download is already going (%s)" % self.state["model"])
            self.state = {"model": model, "running": True, "done": False, "error": None,
                          "status": "starting", "completed": 0, "total": int(m["download_gb"] * GB)}
        t = threading.Thread(target=run or self._run, args=(model,), daemon=True)
        t.start()
        return self.status()

    def _run(self, model: str) -> None:
        try:
            req = urllib.request.Request(_journal.OLLAMA + "/api/pull", method="POST",
                                         data=json.dumps({"model": model, "stream": True}).encode(),
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                for line in r:
                    if not line.strip():
                        continue
                    msg = json.loads(line)
                    if msg.get("error"):
                        raise RuntimeError(str(msg["error"]))
                    self._set(status=str(msg.get("status") or ""),
                              **({"completed": int(msg["completed"]), "total": int(msg["total"])}
                                 if msg.get("total") else {}))
            self._set(running=False, done=True, status="success")
            UPDATES.forget(model)
        except Exception as ex:   # noqa: BLE001 - every failure becomes words on the page
            self._set(running=False, error="The download stopped: %s. Press Download to carry on where it "
                                           "left off." % (str(ex) or ex.__class__.__name__))


PULL = Pull()


# ------------------------------------------------------------------ installed models: delete, and newer versions

def installed() -> List[Dict[str, Any]]:
    """The models Ollama has: name, size and fingerprint (digest)."""
    try:
        with urllib.request.urlopen(_journal.OLLAMA + "/api/tags", timeout=3) as r:
            ms = json.loads(r.read()).get("models", [])
    except (OSError, ValueError):
        return []
    return sorted(({"name": m["name"], "size_gb": round(int(m.get("size") or 0) / GB, 1), "digest": m.get("digest") or ""}
                   for m in ms), key=lambda x: x["name"])


def _manifest_url(name: str) -> Optional[str]:
    """Where Ollama's library keeps a model's manifest: qwen3:14b -> library/qwen3/manifests/14b."""
    base, _, tag = name.partition(":")
    if not base or "." in base.split("/")[0] and "/" in base:        # another registry: not checked
        return None
    path = base if "/" in base else "library/" + base
    return REGISTRY + "%s/manifests/%s" % (path, tag or "latest")


def latest_digest(name: str, fetch: Optional[Any] = None) -> Optional[str]:
    """The fingerprint of the newest version in Ollama's library (None if it couldn't be asked)."""
    url = _manifest_url(name)
    if not url:
        return None
    if fetch:
        return fetch(url)
    import hashlib
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            head = r.headers.get("ollama-content-digest")
            body = r.read()
        return (head or hashlib.sha256(body).hexdigest()).replace("sha256:", "")
    except (OSError, ValueError):
        return None


class Updates:
    """Which installed models have a newer version, asked at most once a day unless the farmer asks."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.newer: Dict[str, bool] = {}
        self.checked = 0.0
        self.error = ""

    def forget(self, model: str) -> None:
        with self.lock:
            self.newer.pop(model, None)

    def check(self, force: bool = False, have: Optional[List[Dict[str, Any]]] = None,
              fetch: Optional[Any] = None) -> Dict[str, bool]:
        import time
        with self.lock:
            if not force and time.time() - self.checked < UPDATE_EVERY_S:
                return dict(self.newer)
        have = installed() if have is None else have
        newer, asked, failed = {}, 0, 0
        for m in have:
            d = latest_digest(m["name"], fetch)
            if d is None:
                failed += 1
                continue
            asked += 1
            newer[m["name"]] = bool(m["digest"]) and d != m["digest"]
        with self.lock:
            self.newer = newer
            self.checked = time.time() if asked or not have else self.checked
            self.error = "Couldn't reach Ollama's library to look for updates." if failed and not asked else ""
            return dict(self.newer)

    def state(self) -> Dict[str, Any]:
        import datetime as _dt
        with self.lock:
            at = _dt.datetime.fromtimestamp(self.checked, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if self.checked else None
            return {"newer": dict(self.newer), "checked": at, "error": self.error}


UPDATES = Updates()


def auto_updates(con: Any) -> bool:
    """Whether the farmer chose to have models updated by themselves (off unless chosen)."""
    r = con.execute("SELECT value FROM farm_meta WHERE key='ai_model_updates'").fetchone()
    return bool(r and r[0] == "auto")


def set_auto_updates(con: Any, yes: bool) -> bool:
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('ai_model_updates', ?)", ("auto" if yes else "ask",))
    con.commit()
    return yes


def delete(con: Any, model: str, confirm: bool, run: Optional[Any] = None) -> Dict[str, Any]:
    """Remove an installed model from Ollama, only on the farmer's yes. A model the farm had chosen is unchosen, so
    the best one left (if any) is used instead."""
    model = (model or "").strip()
    if not confirm:
        raise ValueError("nothing is deleted without your yes: press Delete again to confirm")
    if PULL.status().get("running") and PULL.status().get("model") == model:
        raise ValueError("this model is downloading: wait for it to finish first")
    if run is None:
        if model not in [m["name"] for m in installed()]:
            raise ValueError("that model isn't installed")
        req = urllib.request.Request(_journal.OLLAMA + "/api/delete", method="DELETE",
                                     data=json.dumps({"model": model}).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30):
                pass
        except OSError as ex:
            raise ValueError("Ollama couldn't delete it: %s" % ex)
    else:
        run(model)
    if con is not None:
        r = con.execute("SELECT value FROM farm_meta WHERE key='journal_local_model'").fetchone()
        if r and r[0] == model:
            con.execute("DELETE FROM farm_meta WHERE key='journal_local_model'")
            con.commit()
    UPDATES.forget(model)
    return {"deleted": model}


def daily(con_fn: Any) -> None:
    """Once a day: look for newer versions; when the farm chose it, fetch them one at a time."""
    if not ollama()["running"]:
        return
    newer = UPDATES.check()
    con = con_fn()
    try:
        auto = auto_updates(con)
    finally:
        con.close()
    if auto and not PULL.status().get("running"):
        for name, yes in sorted(newer.items()):
            if yes:
                try:
                    PULL.start(name, True, update=True)
                    print("offline AI: updating %s by itself (the farm chose automatic updates)" % name)
                except ValueError as ex:
                    print("offline AI: couldn't update %s: %s" % (name, ex))
                break


def check(con: Any = None) -> Dict[str, Any]:
    """Everything the setup card shows. Reads nothing from the internet."""
    o = ollama()
    have = _journal.local_models() if o["running"] else []
    s = system()
    fits = [fit(m, s) for m in MODELS]
    for f in fits:
        f["installed"] = any(h == f["model"] or h.startswith(f["model"] + "-") for h in have)
    chosen = _journal.get_local_model(con) if con is not None and have else ""
    up = UPDATES.state()
    here = [dict(m, listed=bool(row(m["name"])), in_use=m["name"] == chosen, newer=up["newer"].get(m["name"]))
            for m in installed()] if o["running"] else []
    for m in here:
        m.pop("digest", None)
    return {"ollama": o, "installed": have, "system": s, "models": fits, "suggest": suggest(fits),
            "heavy": HEAVY, "data": DATA, "install_steps": INSTALL, "pull": PULL.status(), "chosen": chosen,
            "here": here, "updates": dict(up, auto=auto_updates(con) if con is not None else False, newer=None)}
