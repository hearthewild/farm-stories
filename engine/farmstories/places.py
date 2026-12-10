"""Where things go on this computer, the same on a Mac, Linux and Windows.

- private_dir(): the person's own folder for keys (never the farm folder): ~/.farmstories or ~/.config/farmstories
  on a Mac or Linux, as before; %APPDATA%\\Farm Stories on Windows.
- sqlite_uri(): a file: URI that SQLite opens for any path: spaces, #, %, ?, letters from any script, a Windows drive
  (C:\\...) or a network share (\\\\server\\share\\...). A path pasted in after "file:" breaks on #, ? and %.
- inside(): a path stays inside a folder (case-blind on Windows; another drive is outside).
- drive_root(), windows_drives(): the drive a Windows folder is on, and the drives plugged into this computer.

Windows-style paths are handled with ntpath on purpose, so the tests check them on a Mac too.
"""
from __future__ import annotations

import ntpath
import os
import posixpath
from typing import Dict, List, Mapping, Optional
from urllib.parse import quote

IS_WINDOWS = os.name == "nt"


def private_dir(unix: str, home: Optional[str] = None, windows: Optional[bool] = None,
                env: Optional[Mapping[str, str]] = None) -> str:
    """A private folder for this person's keys. `unix` is its place in the home folder on a Mac or Linux
    (".farmstories", ".config/farmstories"); Windows keeps them all in %APPDATA%\\Farm Stories. A `home` given
    (the tests) is used on Windows too, as home\\AppData\\Roaming."""
    windows = IS_WINDOWS if windows is None else windows
    env = os.environ if env is None else env
    h = home or os.path.expanduser("~")
    if windows:
        base = (None if home else env.get("APPDATA")) or os.path.join(h, "AppData", "Roaming")
        return os.path.join(base, "Farm Stories")
    return os.path.join(h, *unix.split("/"))


def same_file_key(path: str) -> str:
    """A path written the same way every time for one file: absolute, and on Windows in one case with backslashes
    (C:\\Farm and c:/farm are the same folder there). On a Mac or Linux it is only made absolute."""
    return os.path.normcase(os.path.abspath(path))


def sqlite_uri(path: str, mode: str = "ro", windows: Optional[bool] = None) -> str:
    """file:///Users/a/Farm%20Stories/farm.gpkg?mode=ro, file:///C:/Users/a/farm.gpkg?mode=ro,
    file:////server/share/farm.gpkg?mode=ro (SQLite on Windows drops the slash before C:)."""
    windows = IS_WINDOWS if windows is None else windows
    if windows:
        p = ntpath.abspath(path).replace("\\", "/")
    else:
        p = posixpath.abspath(path)   # posixpath, not os.path: windows=False means a Mac or Linux path on any system
    if not p.startswith("/"):
        p = "/" + p
    return "file://%s?mode=%s" % (quote(p, safe="/:"), mode)


def inside(path: str, folder: str, p=os.path) -> bool:
    """True when `path` is `folder` or somewhere under it. `p` is os.path, or ntpath to check Windows paths."""
    a, b = p.normcase(p.abspath(path)), p.normcase(p.abspath(folder))
    try:
        return p.commonpath([a, b]) == b
    except ValueError:  # another drive on Windows ("Paths don't have the same drive")
        return False


def drive_root(folder: str) -> str:
    """The Windows drive a folder is on: "E:\\" or "\\\\server\\share\\"; "" for a path with no drive."""
    d = ntpath.splitdrive(folder)[0]
    return d + "\\" if d else ""


def windows_drives() -> List[Dict[str, str]]:
    """The drives on this Windows computer other than its own system disk (C:), with their kind: removable (a USB
    stick or card), fixed (a second or external disk) or network. Empty on a Mac or Linux."""
    if not IS_WINDOWS:
        return []
    import ctypes
    kinds = {2: "removable", 3: "fixed", 4: "network"}
    system = (os.environ.get("SystemDrive") or "C:").rstrip("\\").upper() + "\\"
    lister = getattr(os, "listdrives", None)
    if lister:
        roots = lister()
    else:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        roots = ["%s:\\" % chr(65 + i) for i in range(26) if mask >> i & 1]
    out = []
    for r in roots:
        if r.upper() == system:
            continue
        kind = kinds.get(ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(r)))
        if kind and os.path.isdir(r):  # a card reader with no card in it is not offered
            out.append({"root": r, "kind": kind})
    return out
