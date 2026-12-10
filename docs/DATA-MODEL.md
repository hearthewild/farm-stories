# Farm file data model (schema v2)

A farm file is a **GeoPackage** (SQLite). QGIS opens it directly. All tables have
`fid` (GeoPackage key), plus `uid` (random, stable across devices),
`created_at`, `updated_at`, `device_uid` and `deleted_at` for sync. Nothing is
hard-deleted.

| Table | Map? | What |
|---|---|---|
| `layer_defs` | | Built-in and **custom** layers with their fields (`fields_json`). Adding a field never changes the schema; values go in `attrs` |
| `areas` | yes | Plots, groves, blocks, beds, water, buildings, roads (`layer` says which) |
| `spots` | yes | Fixed points: plant positions, borewells, tanks, hives, sensors |
| `lines` | yes | Irrigation lines, paths, fences |
| `species` | | Names, growth form, canopy layer, `lifecycle` (perennial/annual/biennial), `sensitive` (threatened: never shared) |
| `plantings` | | One plant's (or one crop's) life at a spot or in an area. `status` planned/alive/finished/dead/removed; `previous_uid` (replanted after), `support_uid` (climbs on), `mother_uid` (cutting from), `nickname` (a fun personal name, set by a `named` event) |
| `events` | yes (optional) | Everything that happened: planted, mulched, harvest, photo, bird heard, rain, sensor alert. **Append-only**: corrections are new events. Stories are written from events |
| `media` | | Photos, videos, sound clips, documents linked to events; files sit in `<farm>.media/` |
| `sources` | | Data sources: WeeWX, BirdNET-Go, BirdNET-Pi, Hear The Wild, MQTT sensors (linked to a spot) |
| `readings` | | Raw time series from sources. Summarised into events (daily rain, notable moments) so stories stay readable |
| `certifications` | | Goals and status per standard (pgs-india, npop, bird-friendly, apiculture) |
| `import_runs` | | Each import with its clean-up report |
| `farm_meta` | | Farm name, schema version |

Schema upgrades only ever add things. The engine upgrades an older farm file
when it opens it (v1 → v2 added `plantings.nickname`).

## Ready-made map layers (views)

So QGIS and other GeoPackage tools show clean layers with no setup (threatened species left out):

| View | What |
|---|---|
| `plants_now` | Living and planned plants with nickname, species, canopy layer, lifecycle, climbs on, cutting from, area |
| `plant_history` | Every planting ever made at each spot (with nickname), including dead and removed |
| `event_map` | Events with a location (field logs, sightings) |

Plans from the permaculture planner are ordinary rows with `status = 'planned'`
(plantings) or a planned layer (areas), so they show up in the same layers and
in QGIS.

## Perennials and annuals

- A tree or vine is a planting on a **spot**. Its story runs planted → cared for → `dead`/`removed`.
  Replant here = new planting, same spot, `previous_uid` set.
- An annual crop is a planting in an **area** with a `count` or a seed amount.
  Its story runs sown → … → harvested → `finished`. The area's plantings over
  time are its rotation record. Several live plantings in one area = intercropping.

Threatened species are left out entirely: not even a nameless dot, because
where they grow is the secret. Links to them (support, mother) are blanked too.

## Sync (phone ↔ computer)

The phone keeps its own SQLite with the same `uid`s. On home Wi-Fi it sends
new events and media to the computer, which merges by `uid` (events are
append-only, so there's nothing to conflict). Later, edits to plantings and
places merge by `updated_at`, and the computer shows any clash.
