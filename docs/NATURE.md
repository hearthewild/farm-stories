# How the nature numbers are made

Everything here is worked out by the engine on the farmer's own computer from the farm file. The methods are ported from Hear The Wild (`web/app/reports.py`, `farm.py`, `targets.py`, `station.py`), so the same data gives the same answer on both. Wording rule: *measured progress towards nature positive*, never "nature positive", "certified" or "meets".

## Data and where it comes from

| Data | Source | Licence | Kept as |
|---|---|---|---|
| Calls per species per hour, per day | Hear The Wild share link (public summary) | the farm's own data | `sound_hours` |
| Hours listened | hours that heard anything (estimated) | — | `listening` |
| Species roles, movement, status | Hear The Wild traits (from AVONET and Wikidata) | AVONET CC BY 4.0; Wikidata CC0 | `species_traits` |
| Seen on and around the farm | iNaturalist API (observations, project totals) | each photo's own licence, credited; the farm's own observations | `events` `inat-<id>`, `farm_meta inat_project_stats` |
| Weather (station) | the farm's WeeWX station, read directly (station.py) | the farm's own data | `station_archive`, `events` `wx-<day>` |
| Weather (area) | NASA POWER daily and climatology | public domain | `farm_meta wx_area` |
| Weather now | MET Norway locationforecast | CC BY 4.0 | `farm_meta wx_now` |

Not used: State of India's Birds ratings (licence for commercial use not confirmed).

## Privacy

- Threatened species (IUCN Near Threatened or worse, or marked threatened) are stored only under a stand-in id (a hash of the name) with their counts. They add to totals; they are never named on screen, in reports or to the AI.
- Birds heard by the farm's own recorder (BirdNET-Go, BirdNET-Pi) come without a status. Each new kind's scientific name is looked up once on iNaturalist. Until then it is "unchecked": named on the farm's own screens only, and left out of reports, the story, the farm's day and the AI, which say how many wait.
- iNaturalist observations with a hidden place are skipped; "around the farm" ones keep no place.
- Weather services get the farm's middle rounded to 0.01°, never the boundary or exact point.

## Numbers

- **Sure enough to count**: best confidence 0.8, or 0.65 with 5+ calls (sure); 0.6 (likely). Below that, "check" and not counted.
- **Full listening day**: 20+ hours of audio; from the public summary, about 18 hours that heard anything (estimated).
- **Starting year**: a month is *ready* with 20+ full days; the baseline is ready at 12 such months.
- **Kinds by year**: heard ∪ seen on the farm (iNaturalist, within 600 m) ∪ written in the journal.
- **Richness estimate**: Chao2 over days. **Change between periods**: calls per 10 hours of listening, quasi-Poisson test; only a clear result is called a change.
- **Direction**: needs two full years; until then *too early*.
- **Pest patrol**: share of bird calls from birds marked as eating crop pests; strong ≥ 35%, steady ≥ 20%.
- **Crop raiders**: a fixed, conservative list (wild boar, macaques, langurs, peafowl, parakeets, fruit bats, palm squirrels, rats, spotted deer, sambar, barking deer); advice is non-lethal only.
- **Weather**: rain day ≥ 2.5 mm (India Meteorological Department); evaporation by Hargreaves (FAO-56 radiation); growing degree-days above 10 °C; spray "wait" for wind > 3 m/s, rain, > 32 °C or humidity ≥ 95%.
