# Developing Farm Stories

Farm Stories has four parts, in one repository:

| Folder | What it is | Made with |
|---|---|---|
| `engine/` | The engine: reads and writes the farm file, answers the apps, runs the background jobs | Python 3.10+ (standard library first) |
| `app/` | The desktop app, and the same app as a web page for a server | React + TypeScript (Vite), in a Tauri window |
| `mobile/` | The phone app | Expo (React Native) + TypeScript |
| `shared/` | Plain TypeScript both apps use (the story's words, the brand icons, the project's links) | TypeScript |

Everything about a farm lives in one file, `<farm>.gpkg` (a GeoPackage, which is SQLite), with its photos in
`<farm>.media/` beside it. [DATA-MODEL.md](DATA-MODEL.md) describes the tables. Read
[PRINCIPLES.md](PRINCIPLES.md) before changing how anything looks or behaves: those rules decide design questions.

## The engine

```bash
cd engine
uv venv --seed --python 3.13 .venv            # or: python3.13 -m venv .venv
uv pip install --python .venv/bin/python --require-hashes -r requirements.lock   # or: .venv/bin/pip install -r requirements.txt
.venv/bin/python -m farmstories demo /tmp/demo.gpkg                 # a made-up farm to work on
.venv/bin/python -m farmstories serve /tmp/demo.gpkg --port 8787    # prints the address and pairing code
```

Use Python 3.13 for work on the engine: the apps carry 3.13 and the test workflow runs on it, so a problem only 3.13
shows (its warning about a database connection left open, for one) shows here too. The engine itself still runs on
3.10 and later, for servers that have an older Python.

Other commands: `farmstories new FILE --name NAME` (an empty farm), `import SOURCE.gpkg FARM.gpkg` (a QGIS project),
`export`, `computer-code FARM`, `serve --remote` (on a server, see [SELF-HOSTING.md](SELF-HOSTING.md)).

The app builds install `engine/requirements.lock`: every package pinned, with its hashes, for every platform. After
changing `requirements.txt`, or to take newer versions (add `--upgrade`), run from the repository root
`uv pip compile engine/requirements.txt --universal --generate-hashes --python-version 3.13 -o engine/requirements.lock`
and commit both files. The bundled Pythons are pinned by sha256 too: `PYTHON_SHA256` in `scripts/build_linux_engine.py`
(Mac and Linux), and `EMBED_SHA256` in `scripts/build_windows_engine.py` with `PYTHON_VERSION` in `windows.yml`.

Tests (about 420, four minutes):

```bash
cd engine && .venv/bin/python -m unittest discover -s tests -t .
```

Tests use made-up farms only. Never put a real farm's name, places, people or codes in a test or a commit.

### Routes

`engine/farmstories/sync.py` is the engine's web server: it checks every request (the pairing code in `_authed()`,
the device's role in `_gate()`) and answers it with `_send()`. The routes themselves live in modules of their own,
one per part of the farm. Each module's opening comment lists its paths.

| Module | Routes |
|---|---|
| `taskroutes.py` | the Planner's tasks: `/tasks…` |
| `journalroutes.py` | the journal: `/journal…` (not offline AI) |
| `waterroutes.py` | water works, terrain, catchments, rain harvesting: `/water…` |
| `moneyroutes.py` | bills and sales, currency, the farmer's numbers: `/expenses…`, `/money`, `/farm/numbers`, `/farm/costs` |
| `certroutes.py` | certification and inspection: `/certs…`, `/inspection…` |
| `maproutes.py` | the map's shapes, areas and fields, outlines from files, K-GIS, the farm's place, satellite pictures: `/map…`, `/sync/shapes`, `/farm/location`, `/places/search`, `/farm/satellite…` |
| `landroutes.py` | drone maps, contours and elevation: `/map/drone…`, `/map/contours`, `/map/elevation…` |
| `docroutes.py` | the farm's papers and the vault: `/docs…`, `/vault…`, `/land` |
| `backuproutes.py` | backups and email alerts: `/backup…`, `/mail…` |
| `airoutes.py` | AI settings, offline AI, the Claude Desktop connector, the farmOS import (the farm's computers only): `/ai…`, `/journal/offline-ai…`, `/claude/…`, `/import/farmos` |
| `planroutes.py` | Plan my farm, the farm's story, the Planner chat: `/plan…`, `/designer`, `/story…`, `/assistant…` |
| `bookroutes.py` | the working registers and their sums: `/book…`, `/work…` |
| `plantroutes.py` | plants, nicknames, soil and harvests: `/plants…`, `/sync/names`, `/soil…`, `/harvest/insights` |
| `natureroutes.py` | sightings, iNaturalist, Hear The Wild, the nature score: `/sources…`, `/farm/sightings`, `/farm/kind…`, `/farm/nature`, … |
| `weatherroutes.py` | weather, the station's settings, bird sources, solar: `/farm/weather`, `/weather…`, `/station…`, `/birds`, `/forecast`, `/seasons`, `/solar…` |
| `controls.py`, `approvals.py`, `series.py`, `boards.py`, `talk.py`, `whatsapp.py`, `homecopy.py` | switches, workers' entries waiting for the owner's OK, dashboards and reports, the farm assistant, WhatsApp, the farm's home and its copies (called by name in sync.py, before the others) |

What stays in sync.py: the sync itself (`/sync/hello`, `/sync/plants`, `/sync/events`, `/sync/media/…`,
`/sync/status`, devices and roles), Recent changes and undo (`/changes…`), `/farm/all.json`, `/farm/media/…`, and the
weather station's uploader (`/station/upload…`, which has its own key instead of the pairing code).

To add a group, make `engine/farmstories/<name>routes.py` with any of

```python
def handle_get(sync, h, url) -> bool:       # url = urlsplit(path): url.path, url.query
def handle_post(sync, h, path) -> bool:     # path = the request's path with its query
def handle_put(sync, h, path) -> bool:
def handle_delete(sync, h, path) -> bool:
```

each answering its own paths with `h._send(status, body)` and returning True, and False for any other path. Then
import it in sync.py and add it to `ROUTES`. `sync` is the `FarmSync` (`sync.read(fn, …)`, `sync.write(fn, …)`); `h`
is the request: `h._json()` reads a JSON body (None when it has already answered 400), `h._body(limit)` a file,
`h.headers`, `h._vault_dir()`, `h._here()` (this computer itself), `h.on_server` and `h.is_copy`. For something only
the farm's computers may do (never a phone), start with `if not h._computers_only("…why…"): return True`: it answers
403 for anyone else. Saving requests are recorded for undo, and a worker's phone is refused what its role may not see,
before any module is asked; a new path a worker may use goes in `roles.py`. Two modules must not answer the same path:
modules are asked in the order of `ROUTES`. Test new routes through the server, as `tests/test_sync.py` does.

## The desktop app

```bash
cd app
npm ci
npm run dev          # the app in a browser at http://localhost:5173; connect it to an engine in Settings › Your farm
npm run desktop      # the desktop window (needs Rust: https://rustup.rs); it starts and stops the engine itself
npx tsc -b           # type check
npm test             # path tests
```

The desktop window looks for the engine in `../engine/.venv`. Installers carry their own Python and engine:

- Mac: the **Mac app** workflow (`.github/workflows/mac.yml`), or `npm run desktop:build:mac` after
  `python3 scripts/build_mac_engine.py` (on the same kind of Mac, Apple silicon or Intel, as the app is for); it
  builds into `app/src-tauri/target-mac`, apart from the everyday build in `target`. The
  app is signed ad hoc only, so a downloaded copy needs **Open Anyway** once (INSTALL.md). `npm run desktop:build`
  (`scripts/build-desktop.sh`) is the developer's own build: no engine inside, it uses `../engine/.venv`.
- Windows: the **Windows installer** workflow (`.github/workflows/windows.yml`), or `npm run desktop:build:windows`
  after `python scripts/build_windows_engine.py`.
- Linux: [BUILD-LINUX.md](BUILD-LINUX.md).

## The phone app

```bash
cd mobile
npm ci
npx tsc --noEmit && npx expo lint
npx expo run:android            # a phone plugged in, or an emulator
npx expo run:ios                # the iPhone simulator (a Mac with Xcode)
```

`ios/` and `android/` are made by `npx expo prebuild` from `app.json`: change `app.json` and its plugins, never those
folders by hand.

### The phone app on your own iPhone

Apple lets anyone put their own build on their own iPhone with a free Apple ID:

1. On a Mac, install Xcode from the App Store and open it once. In **Xcode › Settings › Accounts**, add your Apple ID.
2. In `mobile/`, run `npm ci` and `npx expo prebuild -p ios`, then open `ios/FarmStories.xcworkspace` in Xcode.
3. Choose the **FarmStories** target › **Signing & Capabilities**: tick **Automatically manage signing**, choose your
   own team (**Personal Team**), and change the **Bundle Identifier** to something of your own, such as
   `org.yourname.farmstories`.
4. Plug in the iPhone, choose it at the top of the window, and press **Run**. The first time, on the iPhone, open
   **Settings › General › VPN & Device Management** and trust your developer app. iOS 16 and newer also ask you to turn
   on **Developer Mode** (Settings › Privacy & Security).
5. With a free Apple ID the app stops opening after 7 days. Press **Run** again to renew it; the farm on the phone is
   kept.

### Android releases and the signing key

The **Android phone app** workflow builds one APK. Every published APK must be signed with the same private key, or
phones refuse the update. Make the key once and keep it safe (a password manager and an offline copy). Lose it, and
everyone has to uninstall and install again.

```bash
keytool -genkeypair -v -keystore farm-stories-release.jks -alias farm-stories -keyalg RSA -keysize 4096 -validity 10000
base64 -i farm-stories-release.jks | pbcopy        # on Linux: base64 -w0 farm-stories-release.jks
```

Then, in the repository's **Settings › Secrets and variables › Actions**, add `ANDROID_KEYSTORE_B64` (the base64 text),
`ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS` (`farm-stories`) and `ANDROID_KEY_PASSWORD`. Without them the APK
keeps Expo's shared debug key, which is fine for trying the app but must never be published.

## Releases

1. Update `CHANGELOG.md`, and set the version in `app/package.json`, `app/src-tauri/tauri.conf.json`,
   `app/src-tauri/Cargo.toml`, `mobile/app.json`, `mobile/package.json` and `engine/farmstories/__init__.py`.
2. Tag it: `git tag v0.9.1 && git push origin v0.9.1`.
3. `release.yml` makes the tag's **draft** release at once; the Windows, Linux, Mac, Android and browser-page
   workflows build, and each adds its files to it (`scripts/release-upload.sh`, which makes the draft only if it is
   truly missing, stops if the tag ever has two, and retries when GitHub answers 500).
4. Read the draft, try the files, then publish it by hand, as the **latest release** (not "pre-release"): the
   website's download buttons point at `releases/latest/download/` with fixed file names
   (`Farm-Stories-windows-setup.exe`, `Farm-Stories-windows.msi`, `Farm-Stories-linux.AppImage`,
   `Farm-Stories-linux.deb`, `Farm-Stories-mac.dmg` (Apple silicon), `Farm-Stories-mac-intel.dmg`,
   `Farm-Stories-android.apk`, `Farm-Stories-web.zip`).

## Before a pull request

- `engine`: the whole test suite passes. `app`: `npx tsc -b`. `mobile`: `npx tsc --noEmit` and `npx expo lint`.
- A change to how things run also changes the docs that describe it.
- The words in the app are plain and short, for a farmer, not a programmer. Threatened species are never named in
  anything shared or exported.
