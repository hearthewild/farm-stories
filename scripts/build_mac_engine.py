#!/usr/bin/env python3
"""Make the engine the Mac app carries, in one folder that Tauri bundles as Farm Stories.app/Contents/Resources/engine:

  bin/python3, bin/python3.XX, lib/libpython3.XX.dylib   a standalone Python for macOS from astral-sh/python-build-standalone
                                                       (PSF licence for Python; its own libraries' licences are listed in
                                                       the download): relocatable, never the Mac's own Python or Homebrew's
  lib/python3.XX/site-packages/                        engine/requirements.txt as macOS wheels (rasterio carries GDAL),
                                                       and tzdata, like the Linux and Windows engines
  lib/python3.XX/site-packages/farmstories/            the engine itself, compiled ahead: nothing is ever written into the
                                                       signed app later, which would break its signature

The app starts it as  engine/bin/python3 -X utf8 -u -m farmstories serve FARM.gpkg  (app/src-tauri/src/farm.rs,
bundled_python), the same place as the Linux packages' engine.

One build per kind of Mac, on that kind of Mac: arm64 (Apple silicon, aarch64-apple-darwin) and x86_64 (Intel). Run it
before `npm run desktop:build:mac`:
    python3 scripts/build_mac_engine.py
The GitHub Actions build (.github/workflows/mac.yml) does, on both kinds. It shares the pinned Python, the download
check and the import check with scripts/build_linux_engine.py.
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_linux_engine import CHECK, ENGINE, RELEASE, ROOT, VERSION, _download, _no_links, _sha256  # noqa: E402

DEFAULT_OUT = os.path.join(ROOT, "app", "src-tauri", "engine-mac")
# and what the farm's own server needs as it starts: http.server names the computer with socket.getfqdn, which needs
# the idna codec; every codec this Python has must load (mbcs and oem are Windows only)
SERVER_CHECK = ("import http.server, pkgutil, encodings, encodings.idna; "
                "s = http.server.HTTPServer(('127.0.0.1', 0), http.server.BaseHTTPRequestHandler); s.server_close(); "
                "[__import__('encodings.' + m.name) for m in pkgutil.iter_modules(encodings.__path__) "
                "if m.name not in ('mbcs', 'oem')]; print('server ok:', s.server_name)")
CONF = os.path.join(ROOT, "app", "src-tauri", "tauri.mac-bundle.conf.json")  # its minimumSystemVersion


def _sums(base: str, tmp: str) -> dict:
    path = os.path.join(tmp, "SHA256SUMS")
    _download(base + "SHA256SUMS", path)
    want = {}
    with open(path, encoding="ascii") as f:
        for line in f:
            bits = line.split()
            if len(bits) == 2:
                want[bits[1].lstrip("*")] = bits[0]
    return want


def build(out: str, release: str, version: str, arch: str, tarball: str = "", packages: bool = True) -> dict:
    parts = version.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise SystemExit("the Python version looks like 3.13.18, not %r" % version)
    short = "python%s.%s" % (parts[0], parts[1])
    here = "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"
    native = sys.platform == "darwin" and here == arch
    name = "cpython-%s+%s-%s-apple-darwin-install_only_stripped.tar.gz" % (version, release, arch)
    base = "https://github.com/astral-sh/python-build-standalone/releases/download/%s/" % release
    out = os.path.abspath(out)
    if os.path.exists(out):
        shutil.rmtree(out)
    with tempfile.TemporaryDirectory() as tmp:
        if not tarball:
            tarball = os.path.join(tmp, name)
            _download(base + name, tarball)
            want = _sums(base, tmp).get(name)
            got = _sha256(tarball)
            if want != got:
                raise SystemExit("%s: sha256 %s is not the release's own %s" % (name, got, want))
        print("Standalone Python %s (%s macOS, release %s), sha256 %s" % (version, arch, release, _sha256(tarball)),
              flush=True)
        with tarfile.open(tarball) as t:
            t.extractall(tmp, filter="tar") if hasattr(tarfile, "data_filter") else t.extractall(tmp)
        src = os.path.join(tmp, "python")
        if not os.path.isfile(os.path.join(src, "bin", short)):
            raise SystemExit("%s is not a standalone Python (no python/bin/%s)" % (tarball, short))
        shutil.move(src, out)
    links = _no_links(out)  # Tauri copies resources file by file; an app must not point outside itself
    for n in ("python", "python3"):  # copies of the same program, after _no_links
        p = os.path.join(out, "bin", n)
        if os.path.exists(p):
            os.remove(p)
    py = os.path.join(out, "bin", "python3")
    # bin/python3 (the one the app runs) clears PYTHONHOME and PYTHONPATH, from a Terminal start, and never writes
    # .pyc files: the app is signed, and a file added inside it later breaks the signature macOS checks.
    with open(py, "w", encoding="ascii", newline="\n") as f:
        f.write('#!/bin/sh\n# Farm Stories: the bundled Python, never with PYTHONHOME or PYTHONPATH from elsewhere\n'
                'unset PYTHONHOME PYTHONPATH\nexport PYTHONDONTWRITEBYTECODE=1\nexec "${0%%/*}/%s" "$@"\n' % short)
    os.chmod(py, 0o755)
    real = os.path.join(out, "bin", short)
    site = os.path.join(out, "lib", short, "site-packages")

    if not native:
        print("Not on a %s Mac: the packages, the compiling and the check need one. "
              "This folder is for looking at only." % arch)
    elif packages:
        cmd = [real, "-I", "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--no-compile",
               "--only-binary=:all:", "-r", os.path.join(ENGINE, "requirements.txt"), "tzdata"]
        print(" ".join(cmd), flush=True)
        subprocess.run(cmd, check=True)
    # pip's command launchers (bin/pip, bin/normalizer...) name this build folder in their first line: of no use later
    # and python3.XX-config, which names the machine Python was built on: only the two the app runs stay
    for n in os.listdir(os.path.join(out, "bin")):
        if n not in ("python3", short):
            os.remove(os.path.join(out, "bin", n))
    # pip itself: the app never installs anything, and it is the largest thing left that the engine never imports
    for n in os.listdir(site):
        if n == "pip" or (n.startswith("pip-") and n.endswith(".dist-info")):
            shutil.rmtree(os.path.join(site, n))

    shutil.copytree(os.path.join(ENGINE, "farmstories"), os.path.join(site, "farmstories"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))

    if native:
        # unchecked-hash: the compiled files are used as they are, and Python never tries to write new ones
        subprocess.run([real, "-I", "-X", "utf8", "-m", "compileall", "-q", "-f", "--invalidation-mode",
                        "unchecked-hash", os.path.join(out, "lib", short)], check=True)
        if packages:  # -I and a folder of its own: only the bundled engine and packages can be found
            for check in (CHECK, SERVER_CHECK):
                subprocess.run([py, "-I", "-X", "utf8", "-c", check], check=True, cwd=tempfile.gettempdir())

    files, size, oldest = 0, 0, ""
    for d, _, fs in os.walk(out):
        for n in fs:
            p = os.path.join(d, n)
            files += 1
            size += os.path.getsize(p)
    if native:  # the newest macOS any library asks for is the oldest macOS the app runs on
        oldest = _oldest_macos(out)
        said = _app_minimum()
        if oldest and said and _v(oldest) > _v(said):
            raise SystemExit("The engine needs macOS %s, but %s says the app runs on %s or newer: raise "
                             "minimumSystemVersion there, or build on an older macOS" % (oldest, CONF, said))
    print("Mac engine: %s (%d files, %.0f MB, %d links made into files%s)"
          % (out, files, size / 1e6, links, ", needs macOS %s or newer" % oldest if oldest else ""))
    return {"out": out, "files": files, "bytes": size, "compiled": native, "macos": oldest}


def _v(s: str) -> tuple:
    return tuple(int(x) for x in (s.split(".") + ["0"])[:2])


def _app_minimum() -> str:
    import json
    with open(CONF, encoding="utf-8") as f:
        return json.load(f)["bundle"]["macOS"].get("minimumSystemVersion", "")


def _oldest_macos(top: str) -> str:
    """The highest minimum macOS among the engine's programs and libraries (from `otool -l`)."""
    best = (0, 0)
    for d, _, fs in os.walk(top):
        for n in fs:
            if not (n.endswith((".so", ".dylib")) or d.endswith(os.sep + "bin")):
                continue
            p = os.path.join(d, n)
            r = subprocess.run(["otool", "-l", p], capture_output=True, text=True)
            lines = r.stdout.splitlines()
            for i, line in enumerate(lines):
                s = line.strip()
                if s in ("cmd LC_BUILD_VERSION", "cmd LC_VERSION_MIN_MACOSX"):
                    for nxt in lines[i + 1:i + 5]:
                        bits = nxt.split()
                        if bits and bits[0] in ("minos", "version"):
                            best = max(best, _v(bits[1]))
                            break
    return "%d.%d" % best if best > (0, 0) else ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=DEFAULT_OUT, help="the folder to make (default app/src-tauri/engine-mac)")
    ap.add_argument("--release", default=RELEASE, help="python-build-standalone release (default %s)" % RELEASE)
    ap.add_argument("--python-version", default=VERSION, help="default %s" % VERSION)
    ap.add_argument("--arch", choices=("aarch64", "x86_64"), help="default: this Mac's")
    ap.add_argument("--tarball", default="", help="the install_only_stripped .tar.gz already downloaded")
    ap.add_argument("--no-packages", action="store_true", help="leave out engine/requirements.txt (a quick look only)")
    a = ap.parse_args(argv)
    arch = a.arch or ("aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64")
    build(a.out, a.release, a.python_version, arch, a.tarball, not a.no_packages)
    return 0


if __name__ == "__main__":
    sys.exit(main())
