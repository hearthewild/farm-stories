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
  plug may stay on. Switching on something that already runs keeps whichever end is later.
- **The motor won't start while every connected valve is closed**, and closing the last open valve stops the
  motor first.
- **What you see is what Home Assistant reports**, refreshed every few seconds; "No answer" when it can't be reached.
- **Time up**: the farm checks every 15 seconds and switches off what's due, after a restart too. The end is written
  down before the switch is told to go on, so it still goes off when the answer is lost.
- **Off means the switch says it is off.** Until it does, the farm sends the off again: four times 15 seconds apart,
  then every minute for an hour, then every five minutes. The Switches page shows a note all that time: go and look.
- **Disconnecting** a place switches it off first. A switch that hasn't answered for an hour can be let go all the same.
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
  A start that gets no answer is tried again within those two hours. A schedule that is new, changed or resumed starts
  at its next time, never at once. "As the plan says" is the plan's water shared over the schedule's own days: one that
  runs every day gives half as much each time as one every two days.
  A motor or a light needs its minutes; a valve can go by the plan. Pause, resume or remove them on the Switches
  page. Each start shows in the log as "Schedule (06:00)" and goes off when its minutes are up.

## Sensors that steer the watering

- **A soil moisture probe** linked to a sensor place on the map, inside a drip zone: when it reads at or above 30 %
  (or the place's own `wet_pct`), the zone's line in the plan says "Skip: the soil is still wet", its schedule is
  noted as skipped, and the phone leaves out its "As planned" button.
- **A tank level** (in %) linked to the tank on the map: the Switches page warns when it is under 15 % or full.
- **A motor that fills a tank**: on the motor's card in Switches, pick the tank under "Fills" (it is kept as a
  water link from the motor to the tank). That motor may then run with every valve closed (it is filling the tank, as for gravity drip) and is stopped as soon
  as the tank reads 98 % (or the tank's own `full_pct`).
- **Readings are kept**: with the MQTT driver, each linked sensor's value every 5 minutes (`/controls/readings/<place>`).

## Without Home Assistant: straight to the boards (MQTT)

For a farm that doesn't want to run Home Assistant. Relay and sensor boards flashed with **ESPHome** or **Tasmota**
talk to an MQTT broker on the farm's network, and the farm's computer listens to the same broker.

1. **A broker.** Mosquitto on the farm's computer or a Raspberry Pi (`brew install mosquitto`, `sudo apt install
   mosquitto`). Give it a user and password (`mosquitto_passwd`), and keep it on the farm's own network.
2. **In Farm Stories:** Switches › Change › *Straight to the boards (MQTT)*: the broker's address
   (`mqtt://192.168.1.20:1883`, or `mqtts://` with TLS), user and password. Farm Stories checks it can connect
   before saving; the password is kept encrypted.
3. **The boards show up by themselves** when they publish: from Home Assistant discovery messages (ESPHome and
   Tasmota send them), or from ESPHome's own `<node>/switch/<name>/state` topics, or Tasmota's `stat/<device>/POWER`
   and `tele/<device>/SENSOR`. Link each to its place on the map as with Home Assistant. A device found by discovery
   that speaks on topics of its own (Zigbee2MQTT) is heard there.
4. **No answer:** a board whose last-will message says it is offline shows as not answering, and so does a sensor that
   never says whether it is online and has been silent for 24 hours.

**An ESPHome relay board for a valve** (the important lines: relays start off after a power cut, and the board
switches itself off after 4 hours even if the farm's computer is down):

```yaml
esphome:
  name: field1
esp32:
  board: esp32dev
wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password
mqtt:
  broker: 192.168.1.20
  username: farm
  password: !secret mqtt_password
switch:
  - platform: gpio
    pin: GPIO16
    name: "Zone A valve"
    id: zone_a
    restore_mode: ALWAYS_OFF          # after a power cut the valve stays shut
    on_turn_on:
      - delay: 240min                 # the board's own end, if the farm's computer never says stop
      - switch.turn_off: zone_a
sensor:
  - platform: adc
    pin: GPIO34
    name: "Soil moisture coffee"
    unit_of_measurement: "%"
    update_interval: 60s
    attenuation: 12db
    filters:
      - calibrate_linear: [2.8 -> 0.0, 1.2 -> 45.0]   # dry air -> 0 %, a glass of water -> about 45 %; measure yours
```

**Tasmota**: set the MQTT host, user and password in its web page (Configuration › MQTT). Farm Stories sends
`PulseTime` before each timed start, so the relay switches itself off at the end even if the farm's computer goes down.

**Wiring, safely.** A board's relay is for a 12 V or 24 V solenoid valve, or for the *coil* of the motor's starter
or contactor, never for the motor's own current. Mains wiring (230 V, the starter panel) is for a licensed
electrician. Use normally closed solenoid valves, so a dead board or a power cut leaves the water off. A tank level
sensor (ultrasonic, JSN-SR04T) reports distance: convert it to % in the board (ESPHome `filters`) or Tasmota rules.

## Pretend switches (the demo farm)

The demo farm has pretend switches in place of Home Assistant: three drip valves, the well pump, a shed light, the
header tank's level and a soil moisture probe. Switching them works as it would for real (rules, timers, log, the
watering register, schedules), and nothing real is switched. The tank's level falls while valves are open and rises
while the pump runs; the soil gets wetter while its zone is watered. Saving a real Home Assistant replaces them.

Not yet: GSM motor starters; litres from a flow meter (its readings are kept, not yet counted into the watering
register).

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
switches: `engine/tests/test_controls.py`; the MQTT driver (`engine/farmstories/mqtt.py`, a small MQTT 3.1.1
client on the standard library) against a stand-in broker and boards: `engine/tests/test_mqtt.py`.
