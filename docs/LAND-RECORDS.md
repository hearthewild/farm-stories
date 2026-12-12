# A farm's boundary from the land records

A tester asked whether Farm Stories could find a farm's boundary from its survey number, because drawing it by hand is
slow. This note says what we found for the main farming states (looked at on 11 Dec 2026), and what the app does
instead.

**In short:** only **Karnataka** documents a public service that gives a parcel's outline for a survey number:
K-GIS's Web API, offered to outside developers, free, but with "no commercial use" in its policy. **Tamil Nadu's**
TNGIS has a public API too, but it stops at village boundaries and its terms ask for TNeGA's approval before data is
shared. The other states show parcels only through their own pages, often behind a login, with no reuse licence.
So the app **brings in a boundary from a file** (KML, KMZ or GeoJSON) that the farmer gets from wherever they can,
and in Karnataka it can also **find a survey number on K-GIS** (the owner agreed, 11 Dec 2026; see below).

The rules we held to: no scraping a site against its terms, never typing a farmer's login into a government portal
for them, and knowing the licence of anything we use. A survey number is private: it lives in the vault's Farm
papers and is never sent anywhere unless the farmer presses a button that says so.

## State by state

"Checked" means we opened the page ourselves; "reported" means we only found it in guides or search results. Many
`.gov.in` pages were down or refused us, so some things are unchecked.

| State | Public API or map service? | Terms and licence | What the farmer can download | Verdict |
|---|---|---|---|---|
| **Karnataka** (Bhoomi, Dishaank, KGIS, Revenue Maps Online) | **Yes.** The [K-GIS Web API](https://kgis.ksrsac.in/kgis/webapi.aspx) documents "Geometric Polygon Area on Survey No." (`…/ws/geomForSurveyNum/{K-GIS village id}/{survey no}/DD`, a polygon in latitude and longitude, no key), plus village codes from LGD or Bhoomi codes, and the village and nearby survey numbers for a point. It is offered so "external developers" can "build applications". Checked; the service answered on 11 Dec 2026. | The page warns that "misuse" of the data leads to legal action; the policy says the data is not for commercial use "by anyone", and not for legal purposes. No open licence. | A village map as PDF and, for many villages, a geo-referenced KMZ from [Revenue Maps Online](https://landrecords.karnataka.gov.in/service3/). Checked. | **A permitted public service, for non-commercial use.** The KMZ also works with the file import. |
| **Kerala** (Ente Bhoomi, e-Rekha, Bhunaksha) | None. [Ente Bhoomi](https://entebhoomi.kerala.gov.in/) needs a sign-in to see parcel maps. Checked. | Terms page not readable; no licence stated. | A parcel map as a paid PDF ([reported](https://www.bajajfinserv.in/about-e-rekha-kerala-land-records)). No KML found. | No. |
| **Maharashtra** (Mahabhunakasha, MRSAC) | None found. The site wouldn't load for us. | Unchecked; no licence found. | A "plot report" PDF (map, area, owner) ([reported](https://housing.com/news/bhu-naksha-maharashtra)). Not geo-referenced. | No. |
| **Tamil Nadu** (TN e-services FMB, TNGIS) | **Partly.** [TNGIS's API page](https://tngis.tn.gov.in/api.html) lists public "generic" services: district, taluk and revenue-village details and outlines, and layer queries by point. No survey-number or parcel service is listed; department-specific APIs need approval. The [GI viewer](https://www.tngis.tn.gov.in/apps/gi_viewer/) finds survey numbers on screen only. Checked. | [Terms](https://tngis.tn.gov.in/apps.html) (footer): informational use only; not to be "shared / published" in any form without TNGIS/TNeGA's approval; no commercial use without approval. | The FMB sketch as PDF, free, by survey and subdivision number ([reported](https://services.india.gov.in/service/detail/e-services-of-land-records-tamil-nadu)). A sketch with measurements, not geo-referenced. | No parcel service. Village outlines could be used only with TNeGA's approval: ask TNGIS through the contact page on its site. |

### National

- **Bhuvan (ISRO/NRSC):** its [map services](https://bhuvan-app1.nrsc.gov.in/thematic/thematic/help/html/web_services.htm)
  are land use, wasteland and the like, with no parcel layer. Its [terms](https://www.nrsc.gov.in/nrscnew/termsConditions.php)
  allow downloads for non-commercial use only, with the data staying NRSC's, which doesn't fit an AGPL app anyone
  may reuse. A farmer can still draw their own outline on Bhuvan or Google Earth and save it as KML for the app.
- **NIC Bhunaksha** (used by several states): no public API documentation; downloads need a login
  ([bhunaksha.nic.in](https://bhunaksha.nic.in/)).
- **ULPIN / Bhu-Aadhaar:** no public lookup. The [concept note](https://dolr.gov.in/sites/default/files/ULPIN%20or%20Bhu%20Aadhar%20Concept%20Note.pdf)
  says the parcel ID should not be shared publicly (reported).
- **Open licences:** the Government Open Data Licence (GODL-India) covers data.gov.in datasets, and the
  National Geospatial Policy 2022 lists land parcels as a core theme ([PIB](https://pib.gov.in/PressReleasePage.aspx?PRID=2005538)),
  but we found no state's parcel maps actually published under an open licence.

## What the app does

- **Map › File** on the desktop app brings in an outline from a **KML, KMZ or GeoJSON** file: the farmer's own drawing
  from Google Earth or Bhuvan, a QGIS export, or Karnataka's village KMZ. If the file holds several outlines (a whole
  village), the farmer picks theirs from a list, largest first; each shows on the map as the pointer passes over it. It is then saved
  like a drawn area (the farm's boundary, a plot…), marked as brought in from a file.
- The file is only read on the farm's own computer and isn't kept. Nothing goes on the internet.
- The list shows the file's own names, with a search box when there are many, so a farmer can find their survey
  number in a village file. But a name that looks like a survey number ("Sy. No. 123/4A") is **not** used as the
  area's name when it is saved, so it doesn't end up outside the vault.
- **Works offline:** once the outline is in, nothing else is needed. The download from a portal is a one-time step
  the farmer does themselves.
- **Where there is only a PDF or a paper sketch** (Kerala, Maharashtra, Tamil Nadu's FMB, a surveyor's plan):
  **Map › Sketch** shows a PDF page or a photo of the sketch on the map. The farmer puts it in its place with two
  points (a corner on the sketch, then where it really is; then a second), which moves, turns and sizes it; makes it
  see-through; and draws the boundary and plots over it with Area and Line. pdf.js (Mozilla, Apache-2.0) draws the
  PDF on the farm's own computer; the sketch is only shown, never kept or sent. A photo's sideways turn (EXIF) is
  followed. Or walk the boundary with the phone's GPS.
- **A surveyor's CAD drawing (DXF)**: **Map › File** reads it with ezdxf (MIT) in the engine. Closed polylines,
  circles and lines drawn one by one that close a loop become outlines, named by their layer ("BOUNDARY", "PLOT").
  The drawing's unit comes from the file ($INSUNITS; metres when it doesn't say, and the app says so). Where it goes:
  - in **UTM** (WGS 84) within 40 km of the farm's place (the farm's zone or one either side): straight to its place;
  - in **latitude and longitude** near the farm: the same;
  - in the **surveyor's own grid** (or with no farm place set): the farmer places it with the same two points, at its
    real size (only moved and turned; untick to let it be sized too, and the app says how far it had to be stretched).
  Then its shapes are offered like a file's outlines. A layer name that looks like a survey number is treated the
  same way as in a KML.
- **AutoCAD's own DWG** is a closed format with no permissively licensed reader: the app asks for a DXF (every CAD
  program saves one). LibreDWG (GPL-3, compatible with the AGPL) could come later if farmers ask, but it would have
  to be built for each platform and struggles with newer DWG versions.

## Karnataka: "Find by survey number" (built)

K-GIS documents the service for outside developers, and Farm Stories is free and non-commercial, so a farmer looking
up their own parcel fits its terms as written. The owner agreed to build it (11 Dec 2026). Farm Stories' AGPL lets
others reuse the code commercially; they would then be bound by K-GIS's terms themselves, since the app never
redistributes the data.

- **Map › Survey no.** opens a form that says "Karnataka only". The farmer types the survey number and presses
  **Send to K-GIS and find it**. The button sends the farm's place (Settings › Location), or the middle of the map
  if they tick that, to find the village, then the survey number. Nothing is sent before the press. A place outside
  Karnataka is refused without asking K-GIS anything.
- What happens: K-GIS gives the village for the place, then its own id for that village, then the survey number's
  outline. The outline comes in UTM zone 43 North metres even when degrees are asked for, so the engine converts it.
- **Whole survey numbers only.** K-GIS has no subdivisions (hissa): "123/4A" brings all of survey 123, and the app
  says so. If the farm is only part of it, split it on the map.
- **Gaps:** some villages have no outlines in K-GIS yet. Then the app says so and points to the village KMZ (File)
  or drawing.
- The outline is saved like a drawn area, marked as from K-GIS, with a note that it is for records, not legal use.
  The survey number isn't kept as its name. Once saved, it needs no internet.

## Later

Tracked in [issue #44](https://github.com/hearthewild/farm-stories/issues/44) (more states, Karnataka's subdivisions);
tracing over a PDF sketch and DXF drawings are built. Comments there with a state's service and its terms are welcome.

Ask TNGIS (through the contact page on its site) whether a parcel service could be approved for a free farm-records app. Any
other state that publishes a documented parcel service could be added the same way, **for that state only**, with
the app saying which states work.
