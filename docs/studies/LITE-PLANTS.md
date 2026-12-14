# Plants in Lite

Beta testers asked for the plant logging that Advanced has, in Lite, which kept only money, work and harvests.

## What a farmer can do

- See what is growing, by kind, with how many, and how many died or were taken out.
- Add a planting: what (a kind on the farm, or a new name with its form: tree, shrub, palm, climber, herb or grass,
  other), how many (one plant, or a group like 200 coffee), the day, the plot (a name; optional), and if wanted the
  spot where they stand (GPS), with a first note.
- Open a planting: when and where it was planted, its notes; add a note; say it died or was taken out, and why.

## Defaults chosen with the owner (14 Dec 2026)

1. A plot name is enough; the GPS spot is optional.
2. No map in Lite. Advanced keeps the map; plants with a spot show on the computer's map.
3. Groups and single plants both.
4. Notes are text only: no height charts.

## How it is kept

The farm file's own plant tables, the way the computer keeps them, so a computer opens a Lite farm's plants as its
own: `species`, `areas`, `spots` (layer `plant_spot`), `plantings`, and `events` about a planting (`note`, `died`).
The phone and a computer share them at each sync through `/phone/farm`, with the Simple tables; only plant points and
plant notes of the shared tables travel. See RUNBOOK "Plants in Lite (14 Dec 2026)".

## Not yet

- A worker's phone in Lite: the computer refuses it `/phone/farm` because that also carries money. A worker logs
  plants from Advanced.
- Photos on a plant's note in Lite.
