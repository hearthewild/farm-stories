# Install Farm Stories

Farm Stories is free and has no account to make. Every download is on the
[latest release](https://github.com/hearthewild/farm-stories/releases/latest) page.

!!! info "Why does my computer warn me?"
    Apple and Microsoft charge every year to sign apps. Farm Stories is free and made by volunteers, so its downloads
    are not signed, and your computer warns you the first time. The steps below are the safe way past that warning.
    All the code is [open to read](https://github.com/hearthewild/farm-stories).

=== "Mac"

    Works on macOS 15 (Sequoia) or newer.

    1. Download **Farm-Stories-mac.dmg** (Macs with Apple silicon, M1 and newer). For an older Intel Mac, download
       **Farm-Stories-mac-intel.dmg**. Not sure which you have? Apple menu › **About This Mac**: "Chip: Apple" is
       Apple silicon, "Processor: Intel" is Intel.
    2. Open it and drag **Farm Stories** into **Applications**.
    3. Open Farm Stories from Applications. macOS says it could not check the app: press **Done** (not "Move to Bin").
    4. Open **System Settings › Privacy & Security**, scroll down to the line about Farm Stories and press
       **Open Anyway**. Enter your Mac password if asked.
    5. Farm Stories opens. From now on it opens normally.

=== "Windows"

    Works on Windows 10 and 11.

    1. Get it from the [**Microsoft Store**](https://apps.microsoft.com/detail/9MWPJ9M0JM8R) and press **Get**: nothing more to do.
    2. Or download **Farm-Stories-windows-setup.exe** and open it. If a blue box says **"Windows protected your PC"**,
       press **More info**, then **Run anyway**, and follow the installer.

    If your browser says the file "isn't commonly downloaded", choose **Keep** (in Edge: **… › Keep › Keep anyway**).

=== "Linux"

    For most 64-bit Linux desktops.

    - **Debian, Ubuntu, Mint, Pop!_OS:** download the `.deb`, then run `sudo apt install ./Farm-Stories-linux.deb`.
    - **Any other Linux:** download the `.AppImage`, make it runnable with `chmod +x Farm-Stories-linux.AppImage`,
      then open it.

=== "Android phone"

    Works on Android 8 or newer.

    1. On the phone, open the [latest release](https://github.com/hearthewild/farm-stories/releases/latest) and
       download **FarmStories-<version>.apk**.
    2. Open the downloaded file. Android asks to allow installs from your browser: press **Settings**, turn on
       **Allow from this source**, then go back.
    3. Press **Install**. If Play Protect warns about an unknown app, press **More details › Install anyway**.

    Then [pair it with your computer](phone.md).

=== "iPhone"

    There is no iPhone app to download: Apple only allows apps from its App Store. Two free ways instead are in
    [Installing › iPhone](https://github.com/hearthewild/farm-stories/blob/main/docs/INSTALL.md#iphone): open your
    farm in Safari from your own small server, or build the app yourself on a Mac.

## Start your farm

When Farm Stories opens for the first time you can:

- press **Try a demo farm** to look round Sunbird Hollow, or
- press **Start a new farm…**, give it a name and choose a folder for it. A cloud folder such as iCloud Drive, Dropbox
  or OneDrive keeps a copy safe. The new farm opens empty, ready for you to draw your land on the [map](../land/map.md).

!!! tip "Keep your farm safe"
    Your whole farm is one file (`farm.gpkg`) with a folder of photos beside it (`farm.media`). Farm Stories keeps its
    own backups, but now and then copy both to a USB drive or another computer too.

## Updating

Download the new version and install it over the old one. Your farm is kept, and Farm Stories makes its own copy
before it upgrades anything.
