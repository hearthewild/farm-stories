#!/usr/bin/env python3
"""Make the engine the Linux AppImage and .deb carry, in one folder that Tauri bundles as <app>/engine:

  bin/python3, lib/libpython3.XX.so, lib/python3.XX/   a standalone Python for Linux from astral-sh/python-build-standalone
                                                      (PSF licence for Python; its own libraries' licences are listed in
                                                      the download): relocatable, needs only glibc 2.17 or newer, never
                                                      the computer's own Python
  lib/python3.XX/site-packages/                       engine/requirements.txt, as manylinux wheels (rasterio carries GDAL),
                                                      and tzdata: time zone names even where the system has none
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
# One standalone Python, pinned: the release (a date) and the Python version in it. Change both together, from
# https://github.com/astral-sh/python-build-standalone/releases (the same Python 3.13 line as the Windows build).
RELEASE = "20261208"
VERSION = "3.13.18"
CHECK = ("import farmstories.sync, farmstories.backup, cryptography, rasterio, numpy, pypdf, openpyxl, anthropic, "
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
    base = "https://github.com/astral-sh/python-build-standalone/releases/download/%s/" % release
    out = os.path.abspath(out)
    if os.path.exists(out):
        shutil.rmtree(out)
    with tempfile.TemporaryDirectory() as tmp:
        if not tarball:
            tarball = os.path.join(tmp, name)
            _download(base + name, tarball)
            sums = os.path.join(tmp, "SHA256SUMS")
            _download(base + "SHA256SUMS", sums)
            want = {}
            with open(sums, encoding="ascii") as f:
                for line in f:
                    bits = line.split()
                    if len(bits) == 2:
                        want[bits[1].lstrip("*")] = bits[0]
            got = _sha256(tarball)
            if want.get(name) != got:
                raise SystemExit("%s: sha256 %s is not the release's own %s" % (name, got, want.get(name)))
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
        cmd = [py, "-I", "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--no-compile",
               "--only-binary=:all:", "-r", os.path.join(ENGINE, "requirements.txt"), "tzdata"]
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
    ap.add_argument("--no-packages", action="store_true", help="leave out engine/requirements.txt (a quick look only)")
    a = ap.parse_args(argv)
    m = platform.machine().lower()
    arch = a.arch or ("aarch64" if m in ("arm64", "aarch64") else "x86_64")
    build(a.out, a.release, a.python_version, arch, a.tarball, not a.no_packages)
    return 0


if __name__ == "__main__":
    sys.exit(main())
