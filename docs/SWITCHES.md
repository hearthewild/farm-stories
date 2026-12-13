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

## Watering by the plan, and schedules

- **The watering plan, zone by zone** (Switches page): for each built drip zone with a valve and a flow, how long
  to open it at the next watering: the young plants' water need in that zone now (worked out as on the Water page)
  × the days between waterings ÷ the zone's flow, to the nearest 5 minutes. **Water now** opens the zone's valve
  for that long. After 10 mm of rain in two days (the farm's own station) it says to skip. On the phone, a valve
  gets an "As planned N min" button.
- **Schedules**: "Valve A at 06:00, as the plan says, every day, not after rain". The farm's computer starts each
  one at its time on the farm's clock, valves before the motor (so the motor's rule is met), once on its day. If the
  computer was off for more than two hours past the time it is noted as missed rather than run late in the day.
  A motor or a light needs its minutes; a valve can go by the plan. Pause, resume or remove them on the Switches
  page. Each start shows in the log as "Schedule (06:00)" and goes off when its minutes are up.

## Pretend switches (the demo farm)

The demo farm has pretend switches in place of Home Assistant: three drip valves, the well pump, a shed light, the
header tank's level and a soil moisture probe. Switching them works as it would for real (rules, timers, log, the
watering register, schedules), and nothing real is switched. The tank's level falls while valves are open and rises
while the pump runs; the soil gets wetter while its zone is watered. Saving a real Home Assistant replaces them.

Not yet: the off-timer living on the device itself, so a valve closes even if the farm and Home Assistant are both
down (with ESPHome boards); direct MQTT without Home Assistant; GSM motor starters.

## Home Assistant in a virtual machine on a Mac (for trying it)

Home Assistant OS has a disk image for Apple silicon: `haos_generic-aarch64-<version>.qcow2.xz` from
github.com/home-assistant/operating-system/releases. Unpack it, and in UTM make a new virtual machine (Virtualize ›
Linux, or `make-ha-vm.applescript` in the VM tools folder) with 2 CPUs, 3 GB of memory, the image as its disk and
Shared Network. Start it; after a few minutes Home Assistant answers at `http://homeassistant.local:8123`.

## For developers

`engine/farmstories/controls.py`; routes `GET /controls`, `GET /controls/entities`, `POST /controls/settings`
`{url, token}`, `POST /controls/link` `{spot, entity}`, `POST /controls/switch` `{spot, on, minutes}`,
`GET /controls/watering` (each zone's minutes, `water.zone_runs`), `POST /controls/schedule` `{uid?, spot, at,
minutes, every_days, skip_rain, on}` or `{uid, delete: true}`. Tests with a stand-in Home Assistant and the pretend
switches: `engine/tests/test_controls.py`.
