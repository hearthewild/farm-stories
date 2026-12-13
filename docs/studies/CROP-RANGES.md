# Checking the crop table against published sources (issue #5)

`engine/farmstories/crops.json` was written from general knowledge. This compares nine plantation crops with published
guidance, preferring Indian sources. Ranges are `[too little, best from, best to, too much]`. A change is suggested
only where sources clearly disagree; fields not listed matched well enough. **Not yet applied to crops.json.**

Main sources: FAO ECOCROP datasheets (`https://ecocrop.apps.fao.org/ecocrop/srv/en/dataSheet?id=<id>`), the Coffee
Board (https://coffeeboard.gov.in/coffee-regions-india.html), TNAU's agritech portal, KAU, CPCRI, IISR and Vikaspedia
package-of-practices pages (linked per crop). DCR (cashew), NRCB (banana), CISH (mango), the Rubber Board and the Spices
Board pages could not be read, so those crops lean on TNAU and ECOCROP.

**What no source settles:** soil salt (EC) limits. ECOCROP only says "low (<4 dS/m)" for all of these except coconut
("medium", 4–10). The `salt_ec` values are neither confirmed nor contradicted. The table has no altitude, which
matters for coffee, cardamom, tea, cashew and coconut; altitudes are noted below.

## Suggested changes

| Crop (ECOCROP id) | Field | Now | Suggested | Sources |
|---|---|---|---|---|
| Coffee arabica (749) | ph | 4.5, 5.0, 6.5, 7.5 | 4.5, **5.5**, 6.5, 7.5 | Coffee Board 6.0–6.5; ECOCROP best 5.5–7 |
| | rain_mm | 1200, 1500, 2200, 3000 | **1000, 1600, 2500, 4000** | Coffee Board 1600–2500; ECOCROP limits 750–4200 |
| | temp_c | 15, 18, 24, 27 | **10, 15, 25, 30** | Coffee Board 15–25; ECOCROP limits 10–34 |
| Coffee robusta (750) | rain_mm | 1200, 1500, 2500, 3500 | **900**, 1500, 2500, **4000** | Coffee Board 1000–2000; ECOCROP limits 900–4000 |
| | temp_c | 20, 22, 28, 32 | **14, 20, 30, 36** | Coffee Board 20–30; ECOCROP limits 12–36 |
| | shade | shade | **some** | lighter shade than arabica in India; ECOCROP: full sun |
| Black pepper (1714) | ph | 4.5, 5.0, 6.5, 7.5 | 4.5, **5.5**, 6.5, 7.5 | IISR / Vikaspedia 5.5–6.5 |
| | rain_mm | 1500, 2000, 3500, 5000 | **1000, 1250, 2800**, 5000 | IISR 1250–2000 ideal; spices directorate 1250–2800; TNAU 1500–2500 |
| | temp_c | 18, 22, 30, 35 | **10, 23, 32, 40** | IISR / Vikaspedia: 10–40 tolerated, 23–32 ideal |
| | shade | shade | **some** | TNAU; ECOCROP: clear skies to light shade |
| Cardamom (984) | temp_c | 10, 18, 25, 32 | 10, 18, **28, 35** | KAU 10–35; TNAU 18–28 |
| | rain_mm | 1500, 2000, 4000, 5000 | 1500, 2000, 4000, **6000** | KAU/TNAU 1500–4000; ECOCROP limits to 7000 |
| Arecanut (449) | ph | 5.0, 5.5, 6.5, 7.5 | **4.5**, 5.5, **7.0**, 7.5 | CPCRI 5.2–7.0 |
| | rain_mm | 1500, 2000, 4000, 5000 | **750, 1500**, 4000, 5000 | CPCRI: 750 mm (Maidan, irrigated) to 4500 (Malnad) |
| | temp_c | 18, 20, 30, 35 | **10, 14, 36, 40** | CPCRI best 14–36, tolerates 4–40 |
| | shade | some | **none** | grown in the open; only young palms need shading |
| Coconut (744) | ph | 5.0, 5.5, 7.5, 8.0 | **4.5, 5.2, 8.0, 8.6** | TNAU 5.2–8.6; ECOCROP limits 4.3–8.7 |
| | temp_c | 20, 25, 30, 35 | **15, 20, 32, 38** | TNAU best 20–32; ECOCROP limits 14–38 |
| | rain_mm | 1000, 1500, 2500, 4000 | **650**, 1300, **2300**, 4000 | TNAU: Kerala best 1300–2300; ECOCROP limits 650–4000 |
| Cashew (401) | temp_c | 20, 24, 30, 36 | **15, 20, 32, 40** | ECOCROP best 15–35; TNAU/NABARD 20–30 ideal |
| | rain_mm | 600, 1000, 2000, 3500 | 600, 1000, 2000, **4000** | ECOCROP limits 400–4000 |
| Banana (2483) | ph | 4.5, 5.5, 7.0, 8.0 | 4.5, **6.0, 7.5**, 8.0 | TNAU best 6.5–7.5 (another page 6–7.5); NHB 6.5–7.5 |
| | temp_c | 16, 22, 30, 35 | **13**, 22, 30, **38** | TNAU 13–38; ECOCROP limits 13–38 |
| Mango (1416) | temp_c | 18, 22, 30, 35 | **10, 24**, 30, **45** | ECOCROP limits 8–48; north Indian orchards pass 40 °C |
| | rain_mm | 500, 750, 2000, 3000 | **300**, 750, 2000, 3000 | ECOCROP limits 300–2600; TNAU 250–2500 |

Per-crop pages: [pepper, IISR](https://agritech.tnau.ac.in/horticulture/pdf/cultivation_practices-pepper_1.pdf),
[pepper, TNAU](https://agritech.tnau.ac.in/horticulture/horti_spice%20crops_pepper.html),
[pepper, Vikaspedia](https://en.vikaspedia.in/viewcontent/agriculture/crop-production/package-of-practices/spices/black-pepper),
[cardamom, KAU](https://celkau.in/crops/spices/cardamom/climate.php),
[cardamom, TNAU](https://agritech.tnau.ac.in/banking/pdf/Cardamom.pdf),
[arecanut, CPCRI](https://cpcri.gov.in/filemgr/webfs/publication/calareca012.pdf),
[coconut, TNAU](https://agritech.tnau.ac.in/expert_system/coconut/coconut/coconut_planting_seasons.html),
[cashew, TNAU/NABARD](https://agritech.tnau.ac.in/banking/nabard_pdf/Plantation%20and%20Horticulture/2.%20Cashewnut_Cultivation.pdf),
[banana, TNAU](https://agritech.tnau.ac.in/expert_system/banana/cli.html),
[mango, TNAU](https://agritech.tnau.ac.in/horticulture/horti_fruits_mango.html).

**Where sources disagree:** robusta rainfall (Coffee Board lower than ECOCROP); pepper and banana rainfall (ECOCROP
much wetter than Indian guidance: the Indian figures are used above); arecanut's upper pH (ECOCROP 6.8); mango pH
(TNAU pages differ). **Altitudes:** arabica 1000–1500 m, robusta 500–1000 m, pepper up to 1500 m, cardamom 600–1200 m,
arecanut up to 1000 m, coconut up to 600 m (900 at most), cashew up to 750 m (1000 at most), banana up to 1200 m.

## Patterns

- Upper temperature limits are too low for mango, cashew, pepper, arecanut and coconut, by 3–10 °C.
- Lower rainfall limits are too high for arecanut, coconut and robusta: they grow in drier places with irrigation.
  Advice could take the farm's irrigation into account before calling rainfall short.

## Crops the table lacks (proposed entries)

| Crop | ph | rain_mm | temp_c | Other | Sources |
|---|---|---|---|---|---|
| Tea (599) | 4.0, 4.5, 5.5, 6.0 | 1000, 1500, 3000, 5000 | 8, 20, 27, 35 | loamy, well drained, some shade, heavy feeder; 1000–2500 m in the south | [TNAU](https://agritech.tnau.ac.in/horticulture/horti_plantation%20crops_tea.html), ECOCROP |
| Rubber (1212) | 3.5, 4.5, 6.0, 8.0 | 1200, 2000, 4500, 6000 | 10, 24, 34, 45 | deep laterite loam or clay, well drained, no shade; best below 300 m | TNAU (snippets), ECOCROP |
| Cocoa (2074) | 4.5, 6.0, 7.0, 8.0 | 900, 1500, 2500, 4000 | 15, 21, 32, 39 | shade (about half light, under coconut or arecanut), irrigate in dry spells; up to 300 m | [CPCRI](https://cpcri.gov.in/filemgr/webfs/publication/COCOA_GUIDE_2018.pdf), [Vikaspedia](https://en.vikaspedia.in/viewcontent/agriculture/crop-production/package-of-practices/plantation-crops/cocoa) |
| Vanilla (2131) | 4.5, 5.5, 7.0, 8.0 | 1500, 2000, 2500, 3000 | 10, 21, 30, 33 | organic loam, shade, light feeder; weakest evidence (no Indian figures found) | ECOCROP, [Vikaspedia](https://en.vikaspedia.in/viewcontent/agriculture/crop-production/package-of-practices/spices/vanilla) |
| Nutmeg (1514) | 5.0, 6.0, 7.0, 7.5 | 1200, 1500, 3500, 4500 | 12, 22, 34, 38 | loam or laterite, well drained, shade (under coconut older than 15 years) | [Vikaspedia](https://en.vikaspedia.in/viewcontent/agriculture/crop-production/package-of-practices/spices/nutmeg), ECOCROP |

Researched 13 Dec 2026. An agronomist's eye is still welcome: comment on issue #5.
