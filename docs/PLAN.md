# Plan (agreed 8 December 2026)


This is the working summary.

## Decisions

| Topic | Decision |
|---|---|
| Name / repo | Farm Stories, `hearthewild/farm-stories` |
| Shape | Desktop app with one local GeoPackage farm file, plus a phone app built in parallel |
| Desktop stack | Tauri + React + MapLibre GL; Python engine bundled as a helper |
| Phone stack | Expo (React Native), the same as the Hear The Wild phone app; SQLite on the phone; sync over home Wi-Fi |
| Internet | Only to fetch maps, weather, bird data, and cloud AI when the user turns it on |
| AI | Offline (local open model) and cloud (on request) from the start; never invents events |
| Licence | AGPL-3.0-or-later. Stays open source: map and name choices below don't need a non-commercial licence (and one wouldn't unlock Google or Bing tiles) |
| Map backgrounds | Plain (offline); Map from OpenStreetMap via OpenFreeMap; Satellite from the farm's own Sentinel-2 pictures, kept in the farm folder; next, your own drone/photo map stored in the farm file for offline use. Never Google or Bing tiles |
| Look | Same family as Hear The Wild: warm paper, pigment colours (sap green, ochre, vermilion), Gelasio + DM Sans, numbers shown as figures not paragraphs |
| Plant nicknames | Optional, fun, part of the story ("named" event). Neutral themes that work worldwide and are free to use; no trademarked characters shipped |
| Focus | Perennials and plantations first; annuals use the same model (area plantings, crop cycles, rotation) |
| Certifications | PGS-India first; Bird Friendly planned at the same time (it takes years: canopy height, shade) |
| Sensors / IoT | Received directly on the farm via MQTT on the local network; later a farm hub for automation |
| Open standards | Farm file is a GeoPackage (OGC) with ready-made map layers (`plants_now`, `plant_history`, `event_map`) for QGIS and others. Exports: GeoJSON, KML, CSV, and Darwin Core for biodiversity (GBIF/iNaturalist), never including threatened species |
| Permaculture planner | Few inputs → draft plan as *planned* areas and plantings: zones 0–5, sectors (sun, monsoon wind/rain, fire, wildlife), water (contours from open elevation data, swales, ponds), guilds and stacking, succession. Rules run offline; deeper planning sends a farm summary to cloud AI only on request |

## Roadmap

0. **Import and see** *(in progress)*: QGIS GeoPackage importer with clean-up,
   farm file schema, desktop map viewer with plant stories, phone logging screen.
1. **Daily records**: draw and edit the map (groves, beds), custom layers and
   fields, plant pages, quick logs, phone ↔ computer sync, Replant here,
   annual crop cycles, GeoPackage/KML export.
2. **Planners**: certification planner (PGS-India and NPOP rule files, gaps and
   dated plans, auto farm diary and input register, peer-review export, Bird
   Friendly long-lead tasks) and the permaculture planner (zones, sectors,
   water, guilds, succession) writing *planned* layers you can accept or change.
   KML, CSV and Darwin Core exports.
3. **Weather, birds, AI**: WeeWX, BirdNET-Go/Pi and Hear The Wild intake,
   pattern engine, weekly farm stories, questions in plain English.
4. **Sensors**: MQTT intake from ESP32/LoRa/ESPHome sensors, readings
   summarised into stories, disease-risk and dry-tank alerts.
5. **Automation and release**: farm hub with pump and valve rules, safety
   limits, installers, docs, sensor build guides, open-source release.
6. **More places to run it** *(asked for 10 Dec 2026)*:
   - **Windows**: the desktop app built and signed for Windows (Tauri builds
     an .msi and an .exe; the engine as a bundled Python, as on the Mac), with
     the farm file, media folder and backups in the usual Windows places.
     *Built 10 Dec 2026:* both installers come from a GitHub Actions run
     (by hand), with python.org's embeddable Python inside; Windows paths,
     keys, backup places and a clean stop are fixed and tested. Still to do:
     a first run on a real Windows PC (DEVELOPING.md lists what to check), then
     signing. (The Mac app doesn't bundle its Python yet; it runs the engine
     from the source folder.)
   - **Android**: the phone app on Android (it is Expo / React Native, so the
     same code; an Android build, the camera, GPS and offline store checked on
     a real phone, then Play Store or a direct download).
   - **A demo farm**: a made-up farm file that shows everything the software
     can do (plants with stories and names, a few years of rings, journal and
     the farm's own days, harvests, water, weather, birds, nature score and
     web of life, plans and tasks), with invented names and places only and
     no real farm's data, opened from the start screen as "Try a demo farm".

## Rules for contributors

- Never commit real farm data, photos, owner names or real farm names (`.gitignore` blocks `*.gpkg` and media).
- Never show threatened species in shared views or exports.
- Every change also updates docs/DEVELOPING.md where it affects how to run things.
