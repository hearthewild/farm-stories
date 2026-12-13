# The dashboard you arrange

The Home page is a set of **cards** in three columns. Every card can be moved, made wider or narrower, hidden, or
removed, and you can add your own: a chart, a number, a table, a gauge or a note, drawn from any number the farm keeps.
It works the way WeeWX and its Belchertown skin do: every reading and every record is a **series** over time, and a
card names a series, how to combine it and over what time.

## Using it

- **✏️ Arrange** (top right of Home) turns on arranging. Each card gets a bar: ◀ ▶ to move it, its
  width (a third, two thirds, full), **Change** and **Remove**; drag a card by its **⠿** to move it (built-in cards are **hidden**, and come back from
  "Put back a built-in card…").
- **+ Add a card** opens the card editor:
  - the **kind**: Chart (line, bars or area), Number (with the change on the same stretch just before), Table,
    Gauge (the latest against a "full at" value, for a tank or a probe) or Note (your own words);
  - **what to show**: search the list ("rain", "labour", "tank"…), then how to combine it (total, average, lowest,
    highest, latest, how many) and any filter it takes (a category, a person, a crop, an area, a zone, a plant…). A
    chart can carry up to six series; series with different units are drawn as separate charts, never on two axes;
  - **over what time**: today, the last 7, 30 or 90 days, this or last month, this or last year, the last 12 months
    or 5 years, everything, or between two dates; and the steps (by hour, day, week, month or year, or let it choose);
  - the title and width. The preview on the right is the real card.
- **Only on this computer**: a layout is the **farm's** (every computer and phone sees it) unless you tick this; then
  this computer keeps its own and the farm's stays as it was. Untick it to go back to the farm's.
- **Back to the built-in layout** puts the farm's dashboard back as it came.
- Every change is in **Recent changes**, and **⌘Z / Ctrl+Z** undoes it.

No sign-in is needed: each computer and phone is already a known device of the farm. (Hiding money from a worker's
phone is a later, separate feature; today every paired device can read the money pages, as before.)

## The phones' Farm screen

The Farm screen on every paired phone is arranged on the computer: in **Arrange**, choose **Arranging: the phones’
Farm screen**. Its cards (the nature score, the write-up, the assistant, switches, weather, what's due, harvests,
work, money, water) are drawn on the computer as their names; move them, hide them, or add your own chart, number,
table, gauge or note. The phone shows them in that order, one under another. Each card's numbers are read with the rest
of the farm at every sync, so they show in the field too, with "as of your last sync".

A phone can also keep **its own order**: at the bottom of its Farm screen, **✏️ Arrange this screen** lists the cards
with ↑ ↓ to move them and **Hide** to leave one out (hidden ones can be shown again). **Save** keeps that order for this
phone only; the farm's layout and the other phones stay as they are. **Use the farm’s layout again** goes back. Saving
needs the computer (or the farm's server) in reach; adding new charts stays on the computer.

## Reports you build

On **Reports**, under **Your reports**:

- **+ New report** starts an empty one; **Copy and change “…”** starts one from the built-in report on screen, to add
  charts, numbers and words around it.
- A report has a **title** and a **stretch of time** (this month, last month, the last 90 days, this year, last year,
  the last 12 months or 5 years, everything, or between two dates). Every chart, number and table in it follows that
  time.
- Its **blocks**: a heading, your own words, a chart, number, table or gauge (the same editor as the dashboard), and
  any built-in report whole. ▲ ▼ to move them, Change, Remove.
- **Print or save as PDF** prints it like the others. Reports are kept in the farm, so every computer has them;
  **Delete this report** removes one (Recent changes can bring it back).

The demo farm comes with a few example cards and one report, "Rain and harvests".

## About this farm

The first card is a short write-up about the farm: what it grows, how it is farmed, its story. Write it on the card
itself (or in **Settings › Your farm**), and tick or untick **Show it on the dashboard**; the words are kept when it is
hidden. The phone's Farm screen shows it too, offline as well.

## The series

The list grows with the farm: one series per sensor you link (`sensor:<place>:<entity>`), and names (areas, zones,
crops, people, categories) come from the farm.

- **Weather:** Temperature (`station.temp`), Humidity (`station.humidity`), Rain (`station.rain`), Wind (`station.wind`), Gusts (`station.gust`), Air pressure (`station.pressure`), Sunshine (`station.sun`), UV index (`station.uv`), Dew point (`station.dew`), Rain (NASA, since 1981) (`nasa.rain`), Hottest of the day (NASA) (`nasa.tmax`), Coolest of the day (NASA) (`nasa.tmin`).
- **Money:** Spent (`money.spent`), Earned (sales) (`money.earned`), in the farm's currency.
- **Work:** Wages paid (`work.wages`), Days worked (`work.days`), To-dos done (`tasks.done`).
- **Harvest:** Harvest (`harvest.kg`), Harvest (pieces) (`harvest.count`).
- **Water:** Water given (`water.litres`), Watering time (`water.minutes`), Water level (`water.level`), Water below the ground (`water.depth`), Water pH (`watertest.ph`), Water EC (`watertest.ec`), Water TDS (`watertest.tds`).
- **Plants:** Plants planted (`plants.planted`), Plants lost (`plants.died`), Height of a plant (`plants.height`).
- **Nature:** Journal notes (`journal.notes`), Wild life seen (`nature.sightings`), Bird calls heard (`birds.calls`), Kinds of bird heard (`birds.kinds`), Hours listened (`birds.listened`).
- **Soil:** Compost heat (`compost.temp`), Soil pH (`soil.ph`), Soil EC (`soil.ec`), Soil organic carbon (`soil.oc`), Soil nitrogen (`soil.n`), Soil phosphorus (`soil.p`), Soil potassium (`soil.k`).
- **Solar:** Solar panels' power (`solar.pv_w`), Solar panels' voltage (`solar.pv_v`), Battery charge (`solar.battery`), Battery voltage (`solar.batt_v`), Power used (`solar.load_w`), Inverter load (`solar.load_pct`), Mains voltage (`solar.grid_v`).

## For contributors

- `engine/farmstories/series.py` is the catalog. A series either reads a big readings table (`reading=`: the weather
  station, solar, sensors), kept summed a day at a time in `series_days` like WeeWX's daily summaries, or reads a
  register live (`read=`: a function giving `(time, value, filters)` rows). Add one by adding a `Series(...)` to
  `catalog()`; `tests/test_series.py` shows how to test it.
- Steps are in the farm's time zone. A station reading closes its interval, so a reading stamped at midnight belongs to
  the day before. Empty steps are 0 for totals and counts, and blank otherwise.
- `GET /series` lists the catalog and the filter choices; `GET /series/data?q=<json>` answers
  `{series: [{key, how, filters}], period | from+to, step}`.
- `engine/farmstories/boards.py` keeps the layouts in farm_meta `boards` and the write-up in `farm_about` (both
  undoable): `GET /boards` (with the `X-Device` header), `POST /boards/layout`, `POST /boards/report`,
  `GET`/`POST /farm/about`. The server checks every card against the catalog.
- The desktop: `app/src/Board.tsx` (the board, the card editor, the write-up card) and `app/src/lib/Chart.tsx` (one
  chart for every card: a legend when there are several series, and a "Show the numbers" table).
