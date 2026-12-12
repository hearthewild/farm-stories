#!/usr/bin/env python3
"""Make the engine the Linux AppImage and .deb carry, in one folder that Tauri bundles as <app>/engine:

  bin/python3, lib/libpython3.XX.so, lib/python3.XX/   a standalone Python for Linux from astral-sh/python-build-standalone
                                                      (PSF licence for Python; its own libraries' licences are listed in
                                                      the download): relocatable, needs only glibc 2.17 or newer, never
                                                      the computer's own Python
  lib/python3.XX/site-packages/                       engine/requirements.lock, as manylinux wheels (rasterio carries GDAL),
                                                      tzdata among them: time zone names even where the system has none
  lib/python3.XX/site-packages/farmstories/           the engine itself, compiled ahead (no __pycache__ written later)

The app starts it as  engine/bin/python3 -X utf8 -u -m farmstories serve FARM.gpkg  (app/src-tauri/src/farm.rs,
bundled_python): the same place the Windows installer's engine\\python.exe has.

Run it on Linux, on the machine type you are building for (x86_64 or aarch64), before `npm run desktop:build:linux`:
    python3 scripts/build_linux_engine.py
The GitHub Actions build (.github/workflows/linux.yml) and the container build (scripts/linux-desktop.Dockerfile) do.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "engine")
DEFAULT_OUT = os.path.join(ROOT, "app", "src-tauri", "engine-linux")
# One standalone Python, pinned: the release (a date), the Python version in it, and the sha256 of each download the
# builds take (from the release's SHA256SUMS; the v0.9.1 builds saw the same for both Macs and Linux x86_64). Change all
# three together, from
# https://github.com/astral-sh/python-build-standalone/releases (the same Python 3.13 line as the Windows build).
RELEASE = "20261208"
VERSION = "3.13.18"
PYTHON_SHA256 = {
    "cpython-3.13.18+20261208-aarch64-apple-darwin-install_only_stripped.tar.gz":
        "84822e190b61355cb221ae0f376a29e386f0017e908876914c6bc0a15886b45a",
    "cpython-3.13.18+20261208-x86_64-apple-darwin-install_only_stripped.tar.gz":
        "6680a3d717b40d522eb4b5bc3ee564b12d78e1b9dfb4a04630d8f158640aa1d0",
    "cpython-3.13.18+20261208-aarch64-unknown-linux-gnu-install_only_stripped.tar.gz":
        "a430cb35e503b93af0722a968e98e04eeb708b088de08b5c9961efe345cd7083",
    "cpython-3.13.18+20261208-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz":
        "7bbc44ee15a9fc40f164506682064d1014695a9cbec99e3c1cba7ae7e37a2f4b",
}
# The engine's packages and all they need, each pinned with its hashes (engine/requirements.lock, made from
# requirements.txt: docs/DEVELOPING.md). A build installs exactly these, never whatever PyPI has that day.
LOCK = os.path.join(ENGINE, "requirements.lock")
PIP_LOCKED = ["--only-binary=:all:", "--require-hashes", "-r", LOCK]
CHECK = ("import farmstories.sync, farmstories.backup, cryptography, rasterio, numpy, pypdf, openpyxl, ezdxf, anthropic, "
         "sqlite3, ssl, zoneinfo; zoneinfo.ZoneInfo('Asia/Kolkata'); "
         "print('engine ok: Python', __import__('platform').python_version(), 'SQLite', sqlite3.sqlite_version)")


def _download(url: str, dest: str) -> None:
    print("Downloading", url, flush=True)
    with urllib.request.urlopen(url, timeout=300) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def python_tarball(name: str, release: str, tmp: str, tarball: str = "") -> str:
    """The standalone Python's .tar.gz (downloaded into tmp, or the one given), checked against PYTHON_SHA256. One that
    isn't pinned there is checked against its release's own SHA256SUMS only, and never on GitHub Actions."""
    base = "https://github.com/astral-sh/python-build-standalone/releases/download/%s/" % release
    if not tarball:
        tarball = os.path.join(tmp, name)
        _download(base + name, tarball)
    want = PYTHON_SHA256.get(name)
    if not want:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            raise SystemExit("%s is not pinned in PYTHON_SHA256 (scripts/build_linux_engine.py): a build on GitHub "
                             "takes only a pinned Python" % name)
        sums = os.path.join(tmp, "SHA256SUMS")
        _download(base + "SHA256SUMS", sums)
        with open(sums, encoding="ascii") as f:
            want = {b[1].lstrip("*"): b[0] for b in (line.split() for line in f) if len(b) == 2}.get(name)
        print("%s is not pinned in PYTHON_SHA256: checked against its release's own SHA256SUMS only" % name)
    got = _sha256(tarball)
    if got != want:
        raise SystemExit("%s: sha256 %s, not the expected %s" % (name, got, want))
    return tarball


def _no_links(top: str) -> int:
    """Turn symbolic links into the files they point to: Tauri copies a bundle's resources file by file, and an
    AppImage or .deb must not point outside itself. Returns how many there were."""
    n = 0
    for d, dirs, fs in os.walk(top):
        for name in dirs + fs:
            p = os.path.join(d, name)
            if os.path.islink(p):
                real = os.path.realpath(p)
                os.unlink(p)
                if os.path.isdir(real):
                    shutil.copytree(real, p, symlinks=False)
                elif os.path.exists(real):
                    shutil.copy2(real, p)
                n += 1
    return n


def build(out: str, release: str, version: str, arch: str, tarball: str = "", packages: bool = True) -> dict:
    parts = version.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise SystemExit("the Python version looks like 3.13.18, not %r" % version)
    short = "python%s.%s" % (parts[0], parts[1])
    native = sys.platform.startswith("linux") and platform.machine() == arch
    name = "cpython-%s+%s-%s-unknown-linux-gnu-install_only_stripped.tar.gz" % (version, release, arch)
    out = os.path.abspath(out)
    if os.path.exists(out):
        shutil.rmtree(out)
    with tempfile.TemporaryDirectory() as tmp:
        tarball = python_tarball(name, release, tmp, tarball)
        print("Standalone Python %s (%s, release %s), sha256 %s" % (version, arch, release, _sha256(tarball)), flush=True)
        with tarfile.open(tarball) as t:
            t.extractall(tmp, filter="tar") if hasattr(tarfile, "data_filter") else t.extractall(tmp)
        src = os.path.join(tmp, "python")
        if not os.path.isfile(os.path.join(src, "bin", "python3")):
            raise SystemExit("%s is not a standalone Python (no python/bin/python3)" % tarball)
        shutil.move(src, out)
    links = _no_links(out)
    real = os.path.join(out, "bin", short)
    if not os.path.isfile(real):
        raise SystemExit("%s has no bin/%s" % (tarball, short))
    os.remove(os.path.join(out, "bin", "python"))  # a second copy of the same program
    py = os.path.join(out, "bin", "python3")
    # bin/python3 (the one the app runs) clears PYTHONHOME and PYTHONPATH first: an AppImage's start-up sets both for
    # its own use, and with them this Python looks for its standard library in the wrong place and cannot start.
    with open(py, "w", encoding="ascii", newline="\n") as f:
        f.write('#!/bin/sh\n# Farm Stories: the bundled Python, never with the PYTHONHOME or PYTHONPATH of an AppImage or a shell\n'
                'unset PYTHONHOME PYTHONPATH\nexec "$(dirname "$(readlink -f "$0")")/%s" "$@"\n' % short)
    os.chmod(py, 0o755)
    site = os.path.join(out, "lib", short, "site-packages")

    if not native:
        print("Not on Linux %s: the packages, the compiling and the check need that machine. "
              "This folder is for looking at only." % arch)
    elif packages:
        cmd = [py, "-I", "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--no-compile"] + PIP_LOCKED
        print(" ".join(cmd), flush=True)
        subprocess.run(cmd, check=True)
    # pip's command launchers (bin/pip, bin/normalizer...) name this build folder in their first line: of no use later
    for n in os.listdir(os.path.join(out, "bin")):
        if not n.startswith("python"):
            os.remove(os.path.join(out, "bin", n))

    shutil.copytree(os.path.join(ENGINE, "farmstories"), os.path.join(site, "farmstories"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))

    if native:
        # unchecked-hash: the compiled files are used as they are, and Python never tries to write new ones into the
        # read-only AppImage or /usr/lib
        subprocess.run([py, "-I", "-X", "utf8", "-m", "compileall", "-q", "-f", "--invalidation-mode", "unchecked-hash",
                        os.path.join(out, "lib", short)], check=True)
        if packages:  # -I and a folder of its own: only the bundled engine and packages can be found
            subprocess.run([py, "-I", "-X", "utf8", "-c", CHECK], check=True, cwd=tempfile.gettempdir())

    files, size = 0, 0
    for d, _, fs in os.walk(out):
        for n in fs:
            files += 1
            size += os.path.getsize(os.path.join(d, n))
    print("Linux engine: %s (%d files, %.0f MB, %d links made into files)" % (out, files, size / 1e6, links))
    return {"out": out, "files": files, "bytes": size, "compiled": native}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=DEFAULT_OUT, help="the folder to make (default app/src-tauri/engine-linux)")
    ap.add_argument("--release", default=RELEASE, help="python-build-standalone release (default %s)" % RELEASE)
    ap.add_argument("--python-version", default=VERSION, help="default %s" % VERSION)
    ap.add_argument("--arch", choices=("x86_64", "aarch64"), help="default: this computer's")
    ap.add_argument("--tarball", default="", help="the install_only_stripped .tar.gz already downloaded")
    ap.add_argument("--no-packages", action="store_true", help="leave out the engine's packages (a quick look only)")
    a = ap.parse_args(argv)
    m = platform.machine().lower()
    arch = a.arch or ("aarch64" if m in ("arm64", "aarch64") else "x86_64")
    build(a.out, a.release, a.python_version, arch, a.tarball, not a.no_packages)
    return 0


if __name__ == "__main__":
    sys.exit(main())
