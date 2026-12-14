# Installing Farm Stories

Farm Stories is free and has no account to make. Pick your device below. Every download comes from the
[latest release](https://github.com/hearthewild/farm-stories/releases/latest).

> **Why the warnings?** Apple and Microsoft charge every year to sign apps. Farm Stories is free and made by
> volunteers, so its downloads are not signed. Your computer will warn you the first time. The steps below are the
> safe way past that warning. The code is all [here](https://github.com/hearthewild/farm-stories), open for anyone to
> read.

**Just looking?** On the first screen, press **Try a demo farm**. It opens Sunbird Hollow, a made-up farm with years of
records, so you can explore without typing anything.

- [Mac](#mac)
- [Windows](#windows)
- [Linux](#linux)
- [Android](#android)
- [iPhone and iPad](#iphone)
- [Your own server](#your-own-server)
- [Keeping your farm safe](#keeping-your-farm-safe)

## Mac

Works on macOS 15 (Sequoia) or newer. Everything it needs is inside the app: there is nothing else to install.

1. Download `Farm-Stories-mac.dmg` (Macs with Apple silicon: M1 and newer). For an older Mac with an Intel
   processor, download `Farm-Stories-mac-intel.dmg` instead. Not sure? Apple menu › **About This Mac**: "Chip: Apple"
   is Apple silicon, "Processor: Intel" is Intel.
2. Open it and drag **Farm Stories** into **Applications**.
3. Open Farm Stories from Applications. macOS says it could not check the app. Press **Done** (not "Move to Bin").
4. Open **System Settings › Privacy & Security**. Scroll down to the line about Farm Stories and press **Open Anyway**,
   then enter your Mac password if asked.
5. Farm Stories opens (if macOS asks once more, press **Open**). From now on it opens normally.

## Windows

Works on Windows 10 and 11.

**The easy way:** [get it from the Microsoft Store](https://apps.microsoft.com/detail/9MWPJ9M0JM8R) and press **Get**. It installs with no warning and updates
itself. Your farm files are kept in Documents either way.

**Or download the installer:**

1. Download `Farm-Stories-windows-setup.exe` (or `Farm-Stories-windows.msi`, if your workplace installs programs that way).
2. Open it. If Windows says **"Windows protected your PC"**, press **More info**, then **Run anyway**.
3. Follow the installer. Farm Stories is then in the Start menu.

If your browser warns that the file "isn't commonly downloaded", choose **Keep** (in Edge: **…› Keep › Keep anyway**).

## Linux

For most 64-bit Linux desktops.

- **Debian, Ubuntu, Mint, Pop!_OS:** download the `.deb`, then
  ```bash
  sudo apt install ./Farm-Stories-linux.deb
  ```
- **Any other Linux:** download the `.AppImage`, then
  ```bash
  chmod +x Farm-Stories-linux.AppImage
  ./Farm-Stories-linux.AppImage
  ```

## Android

Works on Android 8 or newer. Farm Stories is not on the Play Store yet.

1. On the phone, open the [latest release](https://github.com/hearthewild/farm-stories/releases/latest) and download
   `FarmStories-<version>.apk`.
2. Open the downloaded file. Android asks to allow installs from your browser: press **Settings**, turn on
   **Allow from this source**, then go back.
3. Press **Install**. If Play Protect warns about an unknown app, press **More details › Install anyway**.

The phone app is a companion: it keeps the farm with you in the field and syncs with Farm Stories on your computer or
server. See [Phone and computer together](#phone-and-computer-together).

## iPhone

Apple only lets apps onto an iPhone through the App Store or a developer's own account. Farm Stories isn't on the App
Store, so there are two free ways.

### Option 1: in Safari, from your own server (nothing to install on the phone)

If your farm runs on a [server of your own](SELF-HOSTING.md), the server can also show the whole app in a web
browser, and an iPhone can use it in Safari.

1. Set up the server, then its browser page, as in [SELF-HOSTING.md › Phone and browser](SELF-HOSTING.md#8-phone-and-browser).
   Each release includes the ready-made browser page (`Farm-Stories-web.zip`), so you don't need to build it.
2. On the iPhone, open the server's address in Safari. In **Settings › Your farm**, enter the same address and the
   pairing code.
3. In Safari, press **Share › Add to Home Screen**. Farm Stories now opens like an app.

This needs a connection to the server. In the field with no signal, use the Android app or Option 2.

### Option 2: build the app yourself with a free Apple ID

This needs a Mac with Xcode (free from the App Store) and about half an hour the first time.

1. Follow [DEVELOPING.md › The phone app on your own iPhone](DEVELOPING.md#the-phone-app-on-your-own-iphone).
2. Xcode signs the app with your own Apple ID, at no cost.
3. With a free Apple ID, the app stops opening after **7 days**. Plug the phone in and press Run in Xcode again to
   renew it; your farm on the phone is kept. Tools such as [SideStore](https://sidestore.io) can renew it for you over
   Wi-Fi.

## Start a new farm

In the desktop app, choose **Start a new farm…** (on the first screen, in the farm menu under the app's name, or in
**Settings › Your farm**). Give the farm a name and choose a folder. A cloud folder such as iCloud Drive, Dropbox or
OneDrive keeps a copy safe. The new farm opens empty, ready to draw its land, plots and plants on the map.

Already have your farm mapped in QGIS (a GeoPackage in EPSG:4326)? The engine can turn it into a farm file from a
terminal: `python -m farmstories import your-project.gpkg "My farm.gpkg" --name "My farm"`, then open that file.

## Bring your history from farmOS

Kept your farm in [farmOS](https://farmos.org) 3 (your own or hosted)? Farm Stories can read it all and add it to a
farm file: your plants and fields, plantings, harvests, feeding, work, observations, equipment, photos and documents.
It only reads: nothing changes in farmOS.

1. Set your farm's time zone first, in **Settings › Location**, so farmOS's times land on the right days.
2. Open **Settings › Bring in from farmOS**. Type your farmOS address (e.g. `https://myfarm.farmos.net`), your
   farmOS username and password, and press **Bring in my farmOS history**. The password is used once to sign in and
   is not saved.
3. It runs in the background (photos can take a few minutes; you can close Settings, but keep Farm Stories open) and
   then lists what came in. New plants are marked "check it is still there" on the map. If it stops partway, run it
   again: nothing is added twice, and what was already fetched is kept.

If your farm lives on your own server, the server does the import: it is the server that signs in to farmOS and
fetches your records, and it carries on even if you close this computer.

**From a terminal instead** (for a very large farm, or a server with no screen): close Farm Stories, then run
`python -m farmstories farmos "/path/to/My farm.gpkg" --url https://myfarm.farmos.net --user yourname` with the
engine's Python. It takes the same steps as the button. Run it where the farm lives: it refuses a computer's copy of
a farm kept on a server, since the next refresh would replace what it added.
- **Mac:** `"/Applications/Farm Stories.app/Contents/Resources/engine/bin/python3"`
- **Windows** (PowerShell): `& "$env:LOCALAPPDATA\Farm Stories\engine\python.exe"` (installed with the `.msi`:
  `C:\Program Files\Farm Stories\engine\python.exe`)
- **Linux** (.deb): `"/usr/lib/Farm Stories/engine/bin/python3"`

How your records arrive:
- A **seeding or transplanting** log of a plant is its planting, with its date, place and spot. A plant already on
  your map (same kind, within 12 m) gets the farmOS history instead of a copy.
- A plant's kind is its farmOS **plant type** ("Tomato"). If the type only says its form ("Tree"), the plant's name is
  used.
- A plant with no planting log still comes in, where farmOS last moved it, with no planting date.
- **Harvest** logs become harvest lots (kg, lbs, g and tonnes are turned into kg; counts kept) on their plant.
- **Input** logs are feeding; **maintenance**, **observation** and **lab test** logs keep their meaning; an
  **activity** is work, or pruning, weeding, mulching or watering when its name says so.
- Logs **not done yet** become to-dos in the planner, with their date.
- A land asset of type **property** is the whole farm (its papers are kept private); fields, beds and paddocks become
  areas. Buildings, water and groups become areas too; equipment and sensors go on the map and in the machines list.
- Running it again adds only what is new.

Your farmOS must let apps sign in with a password. If it says it doesn't, a farmOS administrator turns on the
modules **Default API Consumer** and **OAuth2 password grant**. (From a terminal you can instead set
`FARMOS_TOKEN` to a key farmOS gave you, and leave out `--user`.)

## Your own server

To reach your farm from anywhere, from any device, run it on a small server of your own: an old laptop at home, a
Raspberry Pi or a cheap cloud server. See the [self-hosting guide](SELF-HOSTING.md).

## Phone and computer together

1. On the computer: open **Settings › Your farm**. While the farm is running, it shows the **computer address** (the
   computer's name, such as `http://my-laptop.local:8787`, with its Wi-Fi number as a second choice) and the
   **pairing code** for phones. When the farm is on your server, it shows the server's address instead, and where
   this computer keeps its offline copy.
2. On the phone: **Settings › Sync**. Enter the address and pairing code and press **Sync now**.
3. In the field, log as much as you like with no signal. Back home on the same Wi-Fi, press **Sync**.

Nothing goes through anyone else's servers. The phone talks only to your computer or your server.

## Keeping your farm safe

Your whole farm is one file (`farm.gpkg`) with a folder of photos next to it (`farm.media`). Farm Stories keeps
automatic backups, but during the beta, please also:

- copy both to a USB drive or another computer now and then;
- back up before installing a new version (Farm Stories also makes its own copy before any upgrade).

## Updating

Download the new version and install it over the old one. Your farm is kept. The
[changelog](../CHANGELOG.md) says what changed.

## Something not working?

[Report a problem](https://github.com/hearthewild/farm-stories/issues/new/choose) and say which device and version
you have. Screenshots help a lot.
