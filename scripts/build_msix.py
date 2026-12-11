#!/usr/bin/env python3
"""Make the Microsoft Store package (.msix) from the files the Windows installer ships.

Run on Windows after `npm run desktop:build:windows` (the GitHub Actions build, .github/workflows/windows.yml):

    python scripts/build_msix.py --out store.msix [--name N --publisher P --publisher-name D]

The package holds what the .exe/.msi installs: farm-stories.exe, and the engine (python.exe and the farmstories
package) in engine\\, beside the Store's logos. The manifest is app/src-tauri/msix/AppxManifest.xml.

Name, Publisher and Publisher display name come from Partner Center (Product management > Product identity) once the
app's name is reserved (docs/WINDOWS-SIGNING.md). Without them the package gets stand-ins: it builds and can be tried
on a test computer, but the Store refuses it. The Store signs the package it accepts; nothing is signed here.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAURI = os.path.join(ROOT, "app", "src-tauri")
MANIFEST = os.path.join(TAURI, "msix", "AppxManifest.xml")
LOGOS = ["StoreLogo.png", "Square44x44Logo.png", "Square150x150Logo.png"]
STAND_IN = {"name": "FarmStories.Test", "publisher": "CN=Farm Stories Test", "publisher_name": "Farm Stories (test)"}


def version() -> str:
    """The app's version as the Store wants it: four numbers, the last one 0 (0.9.3 -> 0.9.3.0)."""
    with open(os.path.join(TAURI, "tauri.conf.json"), encoding="utf-8") as f:
        v = json.load(f)["version"]
    parts = re.findall(r"\d+", v.split("-")[0])[:3]
    return ".".join((parts + ["0", "0", "0"])[:3] + ["0"])


def manifest(name: str, publisher: str, publisher_name: str) -> str:
    with open(MANIFEST, encoding="utf-8") as f:
        s = f.read()
    for k, v in (("NAME", name), ("PUBLISHER", publisher), ("PUBLISHER_NAME", publisher_name), ("VERSION", version())):
        s = s.replace("{{%s}}" % k, escape(v, {'"': "&quot;"}))
    left = re.findall(r"\{\{\w+\}\}", s)
    if left:
        raise SystemExit("AppxManifest.xml still has %s" % ", ".join(left))
    return s


def layout(dest: str, name: str, publisher: str, publisher_name: str) -> None:
    exe = os.path.join(TAURI, "target", "release", "farm-stories.exe")
    engine = os.path.join(TAURI, "engine-windows")
    for p in (exe, os.path.join(engine, "python.exe")):
        if not os.path.exists(p):
            raise SystemExit("missing %s: build the installers first (npm run desktop:build:windows)" % p)
    shutil.copy2(exe, dest)
    shutil.copytree(engine, os.path.join(dest, "engine"))
    os.makedirs(os.path.join(dest, "Assets"))
    for logo in LOGOS:
        shutil.copy2(os.path.join(TAURI, "icons", logo), os.path.join(dest, "Assets", logo))
    with open(os.path.join(dest, "AppxManifest.xml"), "w", encoding="utf-8") as f:
        f.write(manifest(name, publisher, publisher_name))


def sdk_tool(name: str) -> str:
    """The newest Windows SDK's x64 copy of makeappx.exe or makepri.exe."""
    found = glob.glob(r"C:\Program Files (x86)\Windows Kits\10\bin\10.*\x64\%s" % name)
    if not found:
        raise SystemExit("%s not found: it comes with the Windows SDK" % name)
    return max(found, key=lambda p: tuple(int(x) for x in re.findall(r"\d+", p.split("\\bin\\")[1].split("\\")[0])))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="the .msix to write")
    ap.add_argument("--name", default=os.environ.get("MSIX_NAME") or STAND_IN["name"])
    ap.add_argument("--publisher", default=os.environ.get("MSIX_PUBLISHER") or STAND_IN["publisher"])
    ap.add_argument("--publisher-name", default=os.environ.get("MSIX_PUBLISHER_NAME") or STAND_IN["publisher_name"])
    ap.add_argument("--print-manifest", action="store_true", help="only print the filled-in manifest (any computer)")
    a = ap.parse_args(argv)
    if a.print_manifest:
        print(manifest(a.name, a.publisher, a.publisher_name))
        return 0
    if os.name != "nt":
        raise SystemExit("this runs on Windows (MakeAppx comes with the Windows SDK)")
    with tempfile.TemporaryDirectory() as tmp:
        dest = os.path.join(tmp, "package")
        os.makedirs(dest)
        layout(dest, a.name, a.publisher, a.publisher_name)
        pri = os.path.join(tmp, "priconfig.xml")
        subprocess.run([sdk_tool("makepri.exe"), "createconfig", "/cf", pri, "/dq", "en-US", "/o"], check=True)
        subprocess.run([sdk_tool("makepri.exe"), "new", "/pr", dest, "/cf", pri,
                        "/of", os.path.join(dest, "resources.pri"), "/o"], check=True)
        subprocess.run([sdk_tool("makeappx.exe"), "pack", "/d", dest, "/p", a.out, "/o"], check=True)
    print("%s: %s %s, %d MB" % (a.out, a.name, version(), os.path.getsize(a.out) // 2 ** 20))
    return 0


if __name__ == "__main__":
    sys.exit(main())
