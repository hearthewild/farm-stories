"""Offline AI: is Ollama here, is a model there, can this computer run one, and (only when asked) download one.

The journal and the Planner read with a model on the computer that runs the engine (through Ollama), or with Claude.
Farm Stories never downloads a model on its own: `pull` runs only when the farmer presses the button, after seeing the
size, the data warning and what this computer can manage.

  GET  /journal/offline-ai        check(): Ollama, the models there, this computer's memory and disk, each model's fit
  POST /journal/offline-ai/pull   {model, confirm: true}: download one model from the table, in the background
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
              run: Optional[Any] = None) -> Dict[str, Any]:
        m = row(model)
        if not m:
            raise ValueError("choose one of the models listed")
        if not confirm:
            raise ValueError("nothing downloads without your yes: press Download again to confirm")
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
        except Exception as ex:   # noqa: BLE001 - every failure becomes words on the page
            self._set(running=False, error="The download stopped: %s. Press Download to carry on where it "
                                           "left off." % (str(ex) or ex.__class__.__name__))


PULL = Pull()


def check(con: Any = None) -> Dict[str, Any]:
    """Everything the setup card shows. Reads nothing from the internet."""
    o = ollama()
    have = _journal.local_models() if o["running"] else []
    s = system()
    fits = [fit(m, s) for m in MODELS]
    for f in fits:
        f["installed"] = any(h == f["model"] or h.startswith(f["model"] + "-") for h in have)
    return {"ollama": o, "installed": have, "system": s, "models": fits, "suggest": suggest(fits),
            "heavy": HEAVY, "data": DATA, "install_steps": INSTALL, "pull": PULL.status(),
            "chosen": _journal.get_local_model(con) if con is not None and have else ""}
