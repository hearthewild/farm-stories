#!/usr/bin/env python3
"""Make the engine the Windows installer carries, in one folder that Tauri bundles as <install folder>\\engine:

  python.exe, python3XX.dll, python3XX.zip   Python's own embeddable build for Windows, from python.org (PSF licence):
                                             no installer, nothing written to the registry, the standard library zipped
  python3XX._pth                             which folders Python looks in: only these, never the computer's own
  Lib/site-packages/                         engine/requirements.lock (tzdata among them: the time zones Windows lacks)
  Lib/site-packages/farmstories/             the engine itself, compiled ahead (no __pycache__ written on a farmer's PC)

The app starts it as  engine\\python.exe -X utf8 -u -m farmstories serve FARM.gpkg  (app/src-tauri/src/farm.rs).

On Windows, with the Python of the version to bundle (the GitHub Actions build, .github/workflows/windows.yml):
    python scripts/build_windows_engine.py
From a Mac or Linux, to look inside only (packages fetched for Windows, nothing run or compiled):
    python3 scripts/build_windows_engine.py --python-version 3.13.17
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "engine")
DEFAULT_OUT = os.path.join(ROOT, "app", "src-tauri", "engine-windows")
ON_WINDOWS = os.name == "nt"
# Python's embeddable build, pinned by its sha256 (python.org's download, the same the v0.9.2 build saw). windows.yml's
# PYTHON_VERSION names the same version: change both together.
EMBED_SHA256 = {
    "python-3.13.17-embed-amd64.zip": "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38",
}
# The engine's packages and all they need, each pinned with its hashes (docs/DEVELOPING.md)
LOCK = os.path.join(ENGINE, "requirements.lock")
CHECK = ("import farmstories.sync, farmstories.backup, cryptography, rasterio, numpy, pypdf, openpyxl, ezdxf, anthropic, "
         "sqlite3, ssl, zoneinfo; zoneinfo.ZoneInfo('Asia/Kolkata'); "
         "print('engine ok: Python', __import__('platform').python_version(), 'SQLite', sqlite3.sqlite_version)")


def pth_lines(tag: str) -> list:
    """The ._pth file: the zipped standard library, the folder itself, site-packages, and `import site` (so packages'
    own .pth files work). With a ._pth file Python ignores PYTHONPATH, PYTHONHOME and the registry."""
    return ["%s.zip" % tag, ".", "Lib\\site-packages", "import site"]


def _download(url: str, dest: str) -> None:
    print("Downloading", url, flush=True)
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def build(out: str, version: str, arch: str, embed_zip: str = "", packages: bool = True) -> dict:
    parts = version.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise SystemExit("the Python version looks like 3.13.9, not %r" % version)
    tag = "python%s%s" % (parts[0], parts[1])
    native = ON_WINDOWS and platform.python_version() == version
    out = os.path.abspath(out)
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    with tempfile.TemporaryDirectory() as tmp:
        name = "python-%s-embed-%s.zip" % (version, arch)
        if not embed_zip:
            embed_zip = os.path.join(tmp, name)
            _download("https://www.python.org/ftp/python/%s/%s" % (version, name), embed_zip)
        got, want = _sha256(embed_zip), EMBED_SHA256.get(name)
        print("Embeddable Python %s (%s), sha256 %s" % (version, arch, got), flush=True)
        if want and got != want:
            raise SystemExit("%s: sha256 %s, not the expected %s" % (name, got, want))
        if not want:
            if os.environ.get("GITHUB_ACTIONS") == "true":
                raise SystemExit("%s is not pinned in EMBED_SHA256 (scripts/build_windows_engine.py): a build on GitHub "
                                 "takes only a pinned Python" % name)
            print("%s is not pinned in EMBED_SHA256: not checked" % name)
        with zipfile.ZipFile(embed_zip) as z:
            names = z.namelist()
            if "%s._pth" % tag not in names or "python.exe" not in names:
                raise SystemExit("%s is not Python %s's embeddable build (no %s._pth / python.exe)" % (embed_zip, version, tag))
            z.extractall(out)
    with open(os.path.join(out, "%s._pth" % tag), "w", encoding="ascii", newline="\r\n") as f:
        f.write("\n".join(pth_lines(tag)) + "\n")
    site = os.path.join(out, "Lib", "site-packages")
    os.makedirs(site)

    if packages:
        cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--no-compile",
               "--only-binary=:all:", "--require-hashes", "--target", site, "-r", LOCK]
        if not native:  # wheels for Windows, fetched from another computer (markers are read as this computer's)
            cmd += ["--platform", "win_%s" % arch, "--implementation", "cp", "--python-version", "%s.%s" % tuple(parts[:2])]
        print(" ".join(cmd), flush=True)
        subprocess.run(cmd, check=True)
        shutil.rmtree(os.path.join(site, "bin"), ignore_errors=True)  # pip's command launchers point at this Python

    shutil.copytree(os.path.join(ENGINE, "farmstories"), os.path.join(site, "farmstories"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))

    if native:
        py = os.path.join(out, "python.exe")
        # unchecked-hash: the compiled files are used as they are, whatever times the installer gives the sources, and
        # Python never tries to write new ones into the (perhaps read-only) install folder
        subprocess.run([py, "-X", "utf8", "-m", "compileall", "-q", "-f", "--invalidation-mode", "unchecked-hash", site], check=True)
        if packages:  # run from a folder of its own, so only the bundled engine and packages can be found
            subprocess.run([py, "-X", "utf8", "-c", CHECK], check=True, cwd=tempfile.gettempdir())
    else:
        print("Not on Windows with Python %s: nothing compiled or run. This folder is for looking at only." % version)

    files, size = 0, 0
    for d, _, fs in os.walk(out):
        for n in fs:
            files += 1
            size += os.path.getsize(os.path.join(d, n))
    print("Windows engine: %s (%d files, %.0f MB)" % (out, files, size / 1e6))
    return {"out": out, "tag": tag, "files": files, "bytes": size, "compiled": native}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=DEFAULT_OUT, help="the folder to make (default app/src-tauri/engine-windows)")
    ap.add_argument("--python-version", help="for example 3.13.17; on Windows the default is this Python's own")
    ap.add_argument("--arch", choices=("amd64", "arm64"), help="default: this computer's on Windows, else amd64")
    ap.add_argument("--embed-zip", default="", help="python-X.Y.Z-embed-ARCH.zip already downloaded (else from python.org)")
    ap.add_argument("--no-packages", action="store_true", help="leave out the engine's packages (a quick look only)")
    a = ap.parse_args(argv)
    version = a.python_version or (platform.python_version() if ON_WINDOWS else "")
    if not version:
        ap.error("--python-version is needed when not on Windows")
    arch = a.arch or ("arm64" if ON_WINDOWS and platform.machine().lower() in ("arm64", "aarch64") else "amd64")
    build(a.out, version, arch, a.embed_zip, not a.no_packages)
    return 0


if __name__ == "__main__":
    sys.exit(main())
