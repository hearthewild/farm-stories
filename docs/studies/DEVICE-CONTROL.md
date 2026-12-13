# Study: switching valves and motors from Farm Stories

Status: study, December 2026. Phase 1 built 13 Dec 2026 (docs/SWITCHES.md). Tracked in the GitHub enhancement issue "Control valves, motors and
sensors from the app".

## What was asked

A farmers' group that is trying Farm Stories asked for this first: open and close solenoid valves, start and stop the
borewell or pump motor, and read sensors, all from the app on the phone or the computer.

## What Farm Stories already has

- **Valves and pumps on the map.** Valve, tank, borewell and sensor spots (`shapes.py`), drip zones that know which
  valve waters them and how many litres an hour they take (`farmwork.py`, `book.zone_flow_lph`).
- **How much water each zone needs** this week, from the farm's own weather station and the season (`water.watering`).
- **Sensors as a source kind** (`mqtt-sensor` in the schema), and a farm engine that keeps running on the farm's home
  (a server or a computer) and is reached by the phones.

So the missing piece is only the last step: telling a real relay to switch, and reading back what it did.

## The ways to do it

| | Home Assistant in between | Farm Stories talks to the devices (MQTT) | GSM motor starters |
|---|---|---|---|
| What the farm needs | Home Assistant on a Raspberry Pi or mini PC at the farm | Wi-Fi relay boards flashed with ESPHome or Tasmota, and an MQTT broker (Farm Stories can bundle one) | The starter many farms already own: it is switched by a phone call or SMS |
| Devices it covers | Thousands (Shelly, Sonoff, Tuya, ESPHome, Zigbee, OpenSprinkler and more) | Anything that speaks MQTT; ESPHome and Tasmota boards cost a few hundred rupees | Only the starter's own commands; most brands publish no API |
| What we build | One driver: Home Assistant's REST API (`GET /api/states/<entity>`, `POST /api/services/switch/turn_on` with a long-lived token) | A driver for MQTT topics, plus a guide to flash and wire a relay board | An SMS driver per brand, later |
| Farmer's work | Install and look after a second system | Flash a board once (or buy it ready) | None beyond adding the number |
| Keeps working when Farm Stories is down | Yes: Home Assistant runs its own timers and automations | Only if the timer lives on the board (ESPHome can do this) | Yes: the starter has its own timer |
| Good for | Farms or groups with a technical helper, mixed gear, the demo | Small farms that want the fewest parts | Farms that already have a starter |

## Recommendation

**Don't make Home Assistant the only way.** Build one "farm controls" layer in the engine with small drivers behind it:

1. **Home Assistant driver first.** It is the quickest way to reach the most devices, it suits the demo and the group's
   technical members, and Home Assistant keeps running timers even if the farm engine is offline. One token and
   one address in Settings; each valve or motor on the map gets "which Home Assistant switch is this".
2. **Direct MQTT driver next**, for farms that won't run a second system: an ESPHome relay board talks to the broker,
   and Farm Stories does the rest. This is also how the sensors (soil moisture, tank level, flow meter) come in.
3. **GSM starters later**, brand by brand, if the group's farmers own them. (Ask at the demo which ones they have.)

The phone never talks to the devices itself. It asks the farm engine, which reaches the devices on the farm's own
network (or over the farm's private Tailscale link). That way one place checks who may switch what, keeps the log, and
applies the safety rules.

## Safety rules (these matter more than the buttons)

- **Every switch-on has an end.** "Open valve 2 for 40 minutes", not "open valve 2". The off-timer runs on the device
  or in Home Assistant, so a lost connection or a crashed app can't leave water running.
- **Power cuts are common.** After power comes back, relays stay off until told otherwise (ESPHome `restore_mode:
  ALWAYS_OFF`); Farm Stories shows "power came back, nothing is running" rather than guessing.
- **Pump and valve order.** Open a valve before the motor starts; stop the motor before the last valve closes; never
  run the motor with every valve shut (it would run against a closed pipe).
- **Show what the device says, not what we asked.** The button turns green only when Home Assistant or the board
  reports the relay on; otherwise "asked, no answer yet".
- **Who may switch.** The owner decides which people (and which phones) can switch which devices.
- **Everything is written down.** Each start and stop goes into the journal with who did it, and the water it
  delivered (minutes × the zone's flow) counts towards the watering plan.

## What it looks like in the app

- On the map, a valve or motor that is connected gets a small live dot (on, off, no answer).
- Tapping it: "Open for 15 / 30 / 60 minutes" and "Stop now", with time left while running.
- On the Water page, "This week zone A needs about 40 minutes a day" gets a "Water now" button next to it.
- Later: schedules sent to Home Assistant or the board ("every morning at 6, 40 minutes"), skipped when it rained
  (the farm's own rain gauge already knows).

## For the demo

On the table: a Raspberry Pi (or this Mac) running Home Assistant, an ESP32 relay board with ESPHome, a 12 V solenoid
valve and a small 12 V pump in a bucket of water. On the projector: tap the valve on the farm map, the valve clicks,
water flows, the dot turns green, the journal shows the line. Then pull the Wi-Fi: the off-timer still closes the
valve.

Keep a fallback ready: the same map wired to Home Assistant's pretend switches (`input_boolean`), in case the
hardware or the hall's Wi-Fi misbehaves.

Shopping list (rough Indian retail): ESP32 4-relay board ₹600–900, 12 V normally-closed solenoid valve ₹400–900,
12 V mini pump ₹300–500, 12 V 2 A adapter ₹250, tubing. A Raspberry Pi 4/5 if Home Assistant shouldn't run on the Mac.

## Rough plan

| Phase | What | Size |
|---|---|---|
| 1 (for the demo) | Home Assistant driver: read states, on-for-N-minutes, stop; map dots and buttons; journal lines; settings page; the demo rig | about 1 week |
| 2 | Safety rules in full (order, who may switch), "Water now" from the watering plan, schedules into Home Assistant | 1–2 weeks |
| 3 | Direct MQTT driver and a relay-board guide; sensors (soil moisture, tank level, flow) feeding the watering plan | 2 weeks |
| 4 | GSM starters, by brand, if the farmers have them | depends on the brand |

## Questions to settle

- Which devices do the group's farmers already have (starters, timers, Wi-Fi at the borewell)?
- Is there Wi-Fi or mobile data where the valves are? If not, the relay board needs a long-range link (LoRa) or a
  GSM board.
- Who in the group could look after Home Assistant for the others?
