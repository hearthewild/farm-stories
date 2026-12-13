# Switches: valves, motors and lights through Home Assistant

Farm Stories switches the farm's devices through [Home Assistant](https://www.home-assistant.io), which talks to
almost any smart plug, relay board, valve or bulb. The farm (the computer or server where it lives) talks to Home
Assistant on the farm's network; phones and other computers ask the farm. Why this way: docs/studies/DEVICE-CONTROL.md.

## Set it up

1. **Home Assistant** on the farm's network: a Raspberry Pi 4 or 5, a mini PC, or a virtual machine (below). A Pi
   Zero is too small for it.
2. **Your devices in Home Assistant**: add them there as usual (Settings › Devices & services). To try without any
   hardware: Settings › Devices & services › Helpers › Create helper › Toggle, called "Shed bulb".
3. **A token**: in Home Assistant, open your profile (bottom left) › Security › Long-lived access tokens › Create
   token. Copy it.
4. **In Farm Stories** (desktop, Farm › Switches): the address (like `http://homeassistant.local:8123`) and the token,
   then Check and save. The token is kept encrypted on the farm's computer and never shown again.
5. **On the map**, draw the valve, borewell or "Light or switch" where it is. Then in Switches, Connect each place to
   its Home Assistant switch.

The switches then show on the Switches page and on the phone's Farm screen whenever the phone can reach the farm.

## How it behaves

- **A valve or motor always has an end**: "Open 15 / 30 / 60 min", never just "on" (at most 4 hours). A light or
  plug may stay on.
- **The motor won't start while every connected valve is closed**, and closing the last open valve stops the
  motor first.
- **What you see is what Home Assistant reports**, refreshed every few seconds; "No answer" when it can't be reached.
- **Time up**: the farm checks every 15 seconds and switches off what's due, after a restart too. If Home Assistant
  can't be reached then, it tries again every 15 seconds and the log shows it.
- **Everything is written down**: who switched what and when (the last 200, on the Switches page). A valve's run
  goes into Watering and pipes › the watering register, with its minutes.
- **Sensors** (a tank level, soil moisture) connected to a place show their reading; they can't be switched.

Not yet: the off-timer living on the device itself, so a valve closes even if the farm and Home Assistant are both
down (phase 2, with ESPHome boards); schedules; direct MQTT without Home Assistant; GSM motor starters.

## Home Assistant in a virtual machine on a Mac (for trying it)

Home Assistant OS has a disk image for Apple silicon: `haos_generic-aarch64-<version>.qcow2.xz` from
github.com/home-assistant/operating-system/releases. Unpack it, and in UTM make a new virtual machine (Virtualize ›
Linux, or `make-ha-vm.applescript` in the VM tools folder) with 2 CPUs, 3 GB of memory, the image as its disk and
Shared Network. Start it; after a few minutes Home Assistant answers at `http://homeassistant.local:8123`.

## For developers

`engine/farmstories/controls.py`; routes `GET /controls`, `GET /controls/entities`, `POST /controls/settings`
`{url, token}`, `POST /controls/link` `{spot, entity}`, `POST /controls/switch` `{spot, on, minutes}`. Tests with a
stand-in Home Assistant: `engine/tests/test_controls.py`.
