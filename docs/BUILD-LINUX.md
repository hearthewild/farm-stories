# Farm Stories on Linux: building the desktop app

The desktop app builds for Linux as an **AppImage** (one file, runs on most distributions, nothing installed) and a
**.deb** (Debian, Ubuntu, Mint, Pop!_OS). Both carry their own engine, so the computer needs no Python of its own.

## What the packages need on the computer

- A 64-bit PC (x86_64) or an ARM computer (aarch64), with a desktop (X11 or Wayland).
- glibc 2.35 or newer: Ubuntu 22.04 and newer, Debian 12 and newer, Fedora 36 and newer, Mint 21 and newer.
- The .deb asks apt for what it needs (WebKitGTK 4.1, GTK 3). The AppImage carries WebKitGTK itself and uses the
  libraries every Linux desktop already has (GTK 3, OpenGL ES, the Wayland and X11 client libraries); on a bare server
  install they would be missing.
- The AppImage needs FUSE 2 to start (`sudo apt install libfuse2` on Ubuntu 22.04, `libfuse2t64` on 24.04). Without
  it, `./"Farm Stories_0.9.0_amd64.AppImage" --appimage-extract-and-run` works too.
- An emoji font for the little pictures on cards (`fonts-noto-color-emoji`; Ubuntu, Fedora and Mint have one).

```bash
sudo apt install "./Farm Stories_0.9.0_amd64.deb"      # then "Farm Stories" is in the app menu
# or
chmod +x "Farm Stories_0.9.0_amd64.AppImage" && "./Farm Stories_0.9.0_amd64.AppImage"
```

## The engine inside

`scripts/build_linux_engine.py` makes `app/src-tauri/engine-linux/` (git-ignored), which the packages carry as
`engine/`:

- a **standalone Python** from [python-build-standalone](https://github.com/astral-sh/python-build-standalone)
  (Python itself under the PSF licence; the libraries it carries, such as OpenSSL and SQLite, are listed with each
  download). It is relocatable and needs only glibc 2.17, and it never uses the computer's own Python. The release and
  version are pinned at the top of the script (`RELEASE`, `VERSION`: Python 3.13, the same line as the Windows build);
  the download is checked against the sha256 written next to that pin in the script, so a changed file stops the build.
- the packages in `engine/requirements.lock` as manylinux wheels, each checked against its hash (`pip install
  --require-hashes`; rasterio's wheel carries GDAL and PROJ). `docs/DEVELOPING.md` says how to update the lock.
- the engine (`farmstories`), compiled ahead with unchecked-hash `.pyc` files, so nothing is written into the
  read-only AppImage or `/usr/lib` later.

Symbolic links in the Python are turned into files (Tauri copies resources file by file). `bin/python3`, the
program the app starts, is a three-line shell script that clears `PYTHONHOME` and `PYTHONPATH` and runs
`bin/python3.13`: an AppImage's own start-up sets both for itself, and the bundled Python, given them, looked for its
standard library in the wrong place and could not start ("No module named 'encodings'"). `exec` keeps it one process,
so the app still stops the farm by closing its input. The folder is about 350 MB (rasterio's GDAL and numpy are most
of it); the AppImage is about 175 MB and the .deb about 120 MB. The script ends by
importing the engine's heavy parts with `-I` from a folder of its own, so only the bundled packages can be found.
It must run on Linux, on the machine type being built for; anywhere else it only unpacks the Python, for looking at.

The app finds it at `<resources>/engine/bin/python3` (`bundled_python` in `app/src-tauri/src/farm.rs`): for the .deb
that is `/usr/lib/Farm Stories/engine/`, for the AppImage the same path inside it. The order is the same as on
Windows: the `engine` named in `farms.json`, then the bundled engine, then `engine/` beside the app's source.

## Three ways to build

**GitHub Actions** (x86_64): Actions › *Linux packages* › Run workflow, or push a `v*` tag
(`.github/workflows/linux.yml`). It builds on Ubuntu 22.04, runs the remote-server tests with the bundled Python, and
keeps the AppImage and the .deb as the run's artifact for 14 days. It never publishes or signs anything.

**In a container, from any computer with Docker** (the machine type of that computer: arm64 on an Apple-silicon Mac):

```bash
docker build -f scripts/linux-desktop.Dockerfile --output out/linux .
```

The packages land in `out/linux/` (git-ignored). Only `app/`, `engine/`, `scripts/` and `shared/` go into the build, never a farm
file (`scripts/linux-desktop.Dockerfile.dockerignore`). Add `--platform linux/amd64` for x86_64 packages from an arm64
Mac: it works, emulated, but takes several times longer. The first build downloads about 2–3 GB (Ubuntu's WebKitGTK
development packages, Rust, Node, the crates); later builds reuse Docker's cache.

**On a Linux computer itself** (Ubuntu 22.04 or newer):

```bash
sudo apt install build-essential curl file patchelf libwebkit2gtk-4.1-dev libgtk-3-dev \
  libayatana-appindicator3-dev librsvg2-dev libssl-dev libxdo-dev
# Rust from https://rustup.rs, Node 24 from https://nodejs.org
python3 scripts/build_linux_engine.py
cd app && npm ci && npm run desktop:build:linux
# app/src-tauri/target/release/bundle/appimage/*.AppImage and .../deb/*.deb
```

## What has been tried (10 Dec 2026)

Built in the container on an Apple-silicon Mac (arm64), from the last commit plus the Linux files. The .deb installed on
a clean Ubuntu 24.04 and the AppImage ran on Ubuntu 22.04 (`--appimage-extract-and-run`), each under a virtual display
(Xvfb): the window opened, the app started its bundled engine on a made-up farm (Sunbird Hollow), Home showed the farm,
`/sync/hello` answered, and closing the app stopped the engine.

Then on a UTM virtual machine (Ubuntu Server 24.04 arm64, 4 cores, 4 GB, no GPU, other services running
beside it), with the .deb built from commit 514b88c and a virtual screen (Xvfb): the app opened the made-up farm;
Home, the farm map (MapLibre, drawn in software) and the journal all worked; a journal entry was written, saved,
and was still there after closing and reopening the app (read back from the farm file too); closing the app stopped
the engine and left no `-wal` file. **Slow on that VM:** about 70 seconds from start to Home (the page waits on
"Opening your farm…"), and typing lags several seconds behind the keys. Software drawing with no GPU on a busy
4-core VM; a real PC with a graphics card should be far quicker, but it hasn't been measured.

x86_64: the first GitHub Actions run (10 Dec, commit ebc20f8) passed every step on Ubuntu 22.04. It built
`Farm Stories_0.9.0_amd64.AppImage` (195 MB) and `Farm Stories_0.9.0_amd64.deb` (123 MB), and the bundled Python
passed the whole engine suite (388 tests). Those packages have not yet been opened on a PC.

Not yet tried: opening the x86_64 packages, a real desktop with a mouse (the file window, the map, the phone pairing
over Wi-Fi), Wayland, Fedora and Arch.

For day-to-day work on Linux, `npm run desktop` runs the app from source with `engine/.venv`
(`python3 -m venv engine/.venv && engine/.venv/bin/pip install -r engine/requirements.txt`), as on a Mac.

## On Linux, compared with a Mac

- The farm file and folder windows are the system's own (GTK or the desktop portal), as on Windows.
- Recent farms (`farms.json`) live in `~/.config/org.hearthewild.farmstories/`; the farm server's log in
  `~/.local/share/org.hearthewild.farmstories/logs/`; backup keys and the email key in `~/.farmstories` and `~/.config/farmstories`, as on a Mac.
- The farm stops when the app closes or crashes: the app closes the engine's input, the engine folds its log back into
  the farm file and exits.
- The packages are not signed. An AppImage can be checked against the sha256 shown in the Actions run.
