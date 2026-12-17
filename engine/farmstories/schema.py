"""The Farm Stories farm file: one GeoPackage holding the whole farm.

Design rules (see docs/DATA-MODEL.md):
- A planting sits on a *spot* (one tree or vine) or in an *area* (a bed or
  patch of annuals, with a count or seed amount). Perennials and annuals use the
  same model: an annual's story is sown -> ... -> harvested -> 'finished', and
  an area's plantings over time are its rotation record. Several live plantings
  in one area is intercropping.
- A *spot* is a place on the map that stays (e.g. a pepper position on a
  support tree). A *planting* is one plant's life at a spot. When it dies the
  planting ends; "Replant here" starts a new planting at the same spot, linked
  by previous_uid. Nothing is overwritten.
- Everything that happens is an *event* (planted, mulched, harvest, photo,
  bird heard, sensor reading...). Events are append-only: corrections are new
  events. Stories are written from events.
- Every row has a random uid and created/updated timestamps plus the device
  that wrote it, so the phone and computer can sync without a server.
- Custom layers and fields (the QGIS freedom) live in layer_defs + attrs JSON,
  so adding a field never needs a schema change.
"""
from __future__ import annotations

import os
import re
import sqlite3

from .gpkg import init_geopackage, register_table

SCHEMA_VERSION = 13

_SYNC_COLS = """
  uid TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  device_uid TEXT,
  deleted_at TEXT
"""

# (table, spatial, description, columns)
TABLES = [
    ("layer_defs", False, "Built-in and custom layers with their fields", """
  name TEXT NOT NULL,
  geometry TEXT NOT NULL CHECK (geometry IN ('point','line','area','none')),
  origin TEXT NOT NULL DEFAULT 'builtin',
  fields_json TEXT NOT NULL DEFAULT '[]',
  style_json TEXT,"""),
    ("areas", True, "Plots, groves, blocks, beds, water, buildings", """
  layer TEXT NOT NULL,
  name TEXT,
  parent_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',
  geom BLOB,"""),
    ("spots", True, "Fixed points: plant positions, borewells, tanks, hives, sensors", """
  layer TEXT NOT NULL,
  name TEXT,
  area_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',
  geom BLOB,"""),
    ("lines", True, "Irrigation lines, paths, fences", """
  layer TEXT NOT NULL,
  name TEXT,
  area_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',
  geom BLOB,"""),
    ("species", False, "Species list", """
  scientific_name TEXT,
  common_name TEXT,
  growth_form TEXT,
  canopy_layer TEXT,
  lifecycle TEXT CHECK (lifecycle IN ('perennial','annual','biennial') OR lifecycle IS NULL),
  native_status TEXT,
  sensitive INTEGER NOT NULL DEFAULT 0,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("plantings", False, "One plant's life at a spot or in an area", """
  spot_uid TEXT,
  area_uid TEXT,
  species_uid TEXT,
  label TEXT,
  number INTEGER,
  nickname TEXT,
  variety TEXT,
  source TEXT,
  count INTEGER NOT NULL DEFAULT 1,
  planted_on TEXT,
  status TEXT NOT NULL DEFAULT 'alive' CHECK (status IN ('planned','alive','finished','dead','removed')),
  ended_on TEXT,
  end_reason TEXT,
  previous_uid TEXT,
  support_uid TEXT,
  mother_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("events", True, "Everything that happened: the raw material of stories", """
  at TEXT NOT NULL,
  kind TEXT NOT NULL,
  subject_type TEXT NOT NULL CHECK (subject_type IN ('farm','area','spot','line','planting','species')),
  subject_uid TEXT,
  quantity REAL,
  unit TEXT,
  person TEXT,
  notes TEXT,
  origin TEXT NOT NULL DEFAULT 'manual' CHECK (origin IN ('manual','import','sensor','auto','station','birds')),
  attrs TEXT NOT NULL DEFAULT '{}',
  geom BLOB,"""),
    ("sources", False, "Data sources: weather station, BirdNET-Go/Pi, Hear The Wild, sensors", """
  kind TEXT NOT NULL CHECK (kind IN ('weewx','birdnet-go','birdnet-pi','hearthewild','mqtt-sensor','manual','other')),
  name TEXT NOT NULL,
  spot_uid TEXT,
  config_json TEXT NOT NULL DEFAULT '{}',
  last_seen_at TEXT,"""),
    ("readings", False, "Raw time series from sources (summarised into events for stories)", """
  source_uid TEXT NOT NULL,
  at TEXT NOT NULL,
  metric TEXT NOT NULL,
  value REAL,
  unit TEXT,
  attrs TEXT,"""),
    ("media", False, "Photos, videos and sound clips attached to events", """
  event_uid TEXT,
  kind TEXT NOT NULL DEFAULT 'photo' CHECK (kind IN ('photo','video','audio','document')),
  path TEXT NOT NULL,
  sha256 TEXT,
  caption TEXT,
  taken_at TEXT,"""),
    ("certifications", False, "Certification goals and their status", """
  standard TEXT NOT NULL,
  name TEXT NOT NULL,
  scope TEXT,
  status TEXT,
  applied_on TEXT,
  certified_on TEXT,
  expires_on TEXT,
  body TEXT,
  number TEXT,
  notes TEXT,"""),
    ("journal", False, "Journal entries in the farmer's own words, kept exactly as written", """
  at TEXT NOT NULL,
  text TEXT NOT NULL,
  person TEXT,
  status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting','read','failed')),
  read_at TEXT,
  reader TEXT,
  error TEXT,
  kind TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("journal_items", False, "What the reader found in a journal entry, and what was saved from it", """
  journal_uid TEXT NOT NULL,
  kind TEXT NOT NULL,
  summary TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('saved','question','answered','skipped')),
  question TEXT,
  options_json TEXT NOT NULL DEFAULT '[]',
  data_json TEXT NOT NULL DEFAULT '{}',
  made_json TEXT NOT NULL DEFAULT '[]',"""),
    ("import_runs", False, "Each import, with its report", """
  source_name TEXT,
  source_sha256 TEXT,
  report_json TEXT,"""),
]


def create_farm_file(con: sqlite3.Connection, farm_name: str, device_uid: str, now: str) -> None:
    init_geopackage(con)
    for table, spatial, desc, cols in TABLES:
        con.execute(
            "CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
            % (table, cols, _SYNC_COLS)
        )
        register_table(con, table, spatial, desc)
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS farm_meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE INDEX IF NOT EXISTS ix_events_subject ON events(subject_type, subject_uid, at);
        CREATE INDEX IF NOT EXISTS ix_events_at ON events(at);
        CREATE INDEX IF NOT EXISTS ix_plantings_spot ON plantings(spot_uid);
        CREATE INDEX IF NOT EXISTS ix_media_event ON media(event_uid);
        CREATE INDEX IF NOT EXISTS ix_readings ON readings(source_uid, metric, at);
        CREATE INDEX IF NOT EXISTS ix_journal_at ON journal(at);
        CREATE INDEX IF NOT EXISTS ix_journal_items ON journal_items(journal_uid);
        """
    )
    register_table(con, "farm_meta", False, "Farm name, schema version, settings")
    add_v4(con)
    add_v5(con)
    add_v6(con)
    add_v7(con)
    add_v8(con)
    add_v9(con)
    add_v10(con)
    add_v13(con)
    create_views(con)
    con.executemany(
        "INSERT OR REPLACE INTO farm_meta VALUES (?,?)",
        [
            ("schema_version", str(SCHEMA_VERSION)),
            ("farm_name", farm_name),
            ("created_at", now),
            ("created_by_device", device_uid),
            ("app", "Farm Stories"),
        ],
    )


# Built-in layers. Users can add their own (origin='custom').
BUILTIN_LAYERS = [
    ("plot", "Plots", "area"),
    ("grove", "Groves and blocks", "area"),
    ("bed", "Beds", "area"),
    ("water", "Water", "area"),
    ("building", "Buildings and structures", "area"),
    ("road", "Roads", "area"),
    ("compost", "Compost", "area"),
    ("land", "Land records", "none"),
    ("plant_spot", "Plant spots", "point"),
    ("borewell", "Borewells", "point"),
    ("tank", "Tanks", "point"),
    ("hive", "Bee hives", "point"),
    ("structure_point", "Structures (points)", "point"),
    ("sensor", "Sensors", "point"),
    ("irrigation_line", "Irrigation lines", "line"),
    ("path", "Paths", "line"),
]


# Flat, ready-to-map views so QGIS (or any GeoPackage reader) shows clean
# layers without knowing about uids or attrs JSON. GeoPackage allows views
# registered as feature tables. Sensitive species are hidden in these views.
VIEWS = [
    ("plants_now", "Living plants with species, support tree and mother plant", """
      SELECT s.fid AS fid, s.geom AS geom, p.label AS label, p.number AS number, p.nickname AS nickname,
             sp.common_name AS common_name, sp.scientific_name AS scientific_name, sp.canopy_layer AS canopy_layer,
             sp.lifecycle AS lifecycle, p.status AS status, p.planted_on AS planted_on,
             p.source AS source, sup.label || COALESCE(' #' || sup.number, '') AS climbs_on,
             mom.label || COALESCE(' #' || mom.number, '') AS cutting_from,
             a.name AS area, p.uid AS planting_uid
      FROM spots s
      JOIN plantings p ON p.spot_uid = s.uid AND p.status IN ('alive','planned') AND p.deleted_at IS NULL
      LEFT JOIN species sp ON sp.uid = p.species_uid
      LEFT JOIN plantings sup ON sup.uid = p.support_uid
      LEFT JOIN plantings mom ON mom.uid = p.mother_uid
      LEFT JOIN areas a ON a.uid = p.area_uid
      WHERE s.deleted_at IS NULL AND COALESCE(sp.sensitive, 0) = 0"""),
    ("plant_history", "Every planting ever made at each spot, including dead and removed", """
      SELECT p.fid AS fid, s.geom AS geom, p.label AS label, p.number AS number, p.nickname AS nickname,
             sp.common_name AS common_name, p.status AS status, p.planted_on AS planted_on, p.ended_on AS ended_on,
             p.end_reason AS end_reason, s.name AS spot
      FROM plantings p
      JOIN spots s ON s.uid = p.spot_uid
      LEFT JOIN species sp ON sp.uid = p.species_uid
      WHERE p.deleted_at IS NULL AND COALESCE(sp.sensitive, 0) = 0"""),
    ("event_map", "Events that have a location (sightings, logs made in the field)", """
      SELECT e.fid AS fid, e.geom AS geom, e.at AS at, e.kind AS kind, e.notes AS notes,
             e.origin AS origin, e.subject_type AS subject_type
      FROM events e
      WHERE e.geom IS NOT NULL AND e.deleted_at IS NULL"""),
]


def add_journal_tables(con: sqlite3.Connection) -> None:
    """Version 3: the journal (plain words in, records out)."""
    for table, spatial, desc, cols in TABLES:
        if table in ("journal", "journal_items"):
            con.execute(
                "CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
                % (table, cols, _SYNC_COLS)
            )
            register_table(con, table, spatial, desc)
    con.execute("CREATE INDEX IF NOT EXISTS ix_journal_at ON journal(at)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_journal_items ON journal_items(journal_uid)")


# Version 4 (9 Dec 2026): the farm's plan, certification checklists, and what the microphones heard.
# plan_items and cert_items are the owner's own records, so they sync like every other table.
V4_SYNCED = [
    ("plan_items", "Plan my farm: lines of a plan, drafted with help and accepted one by one", """
  plan_uid TEXT,
  status TEXT NOT NULL DEFAULT 'draft',
  what TEXT,
  species_uid TEXT,
  count INTEGER,
  where_json TEXT,
  season TEXT,
  why TEXT,
  goal TEXT,
  planting_uids TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("cert_items", "Certification checklists: each requirement, its proof and its status", """
  cert_uid TEXT,
  item_key TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'todo',
  evidence TEXT,
  notes TEXT,
  checked_on TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
]
# Copies of what the microphones heard, rebuilt from the source on every fetch (never edited by hand).
V4_CACHE = """
CREATE TABLE IF NOT EXISTS sound_hours (
  day TEXT NOT NULL, bid TEXT NOT NULL, scientific TEXT, common TEXT, grp TEXT,
  hours TEXT NOT NULL, calls INTEGER NOT NULL, best REAL, source TEXT,
  PRIMARY KEY (day, bid));
CREATE TABLE IF NOT EXISTS listening (
  day TEXT PRIMARY KEY, hours_heard INTEGER NOT NULL, audio_hours REAL, how TEXT NOT NULL, source TEXT);
CREATE TABLE IF NOT EXISTS species_traits (
  scientific TEXT PRIMARY KEY, common TEXT, traits TEXT NOT NULL, fetched_at TEXT);
"""


# Version 5 (9 Dec 2026): money in and out, kept for the certifier. Receipts are rows in `media` (event_uid = the
# line's uid) with their files in the farm's media folder.
V5_SYNCED = [
    ("expenses", "Money spent and produce sold, with the bills a certifier asks for", """
  day TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'expense' CHECK (kind IN ('expense','sale')),
  amount REAL NOT NULL,
  currency TEXT NOT NULL DEFAULT 'INR',
  category TEXT,
  supplier TEXT,
  what TEXT,
  quantity REAL,
  unit TEXT,
  invoice_no TEXT,
  organic TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
]


# Version 6 (9 Dec 2026): the farm's papers in one place (certificates, maps, soil reports; land papers encrypted in
# the vault), what was read out of them, and the planner's tasks.
V6_SYNCED = [
    ("docs", "The farm's papers: certificates, maps, soil reports, land papers (those encrypted in the vault)", """
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  day TEXT,
  cert_uid TEXT,
  tags TEXT NOT NULL DEFAULT '[]',
  vault INTEGER NOT NULL DEFAULT 0,
  source TEXT,
  file TEXT NOT NULL,
  name TEXT,
  size INTEGER,
  sha256 TEXT NOT NULL,
  expires_on TEXT,
  extracted TEXT,
  status TEXT NOT NULL DEFAULT 'new',
  notes TEXT,"""),
    ("soil_tests", "Soil test results, one row per sample, read from soil reports", """
  day TEXT,
  doc_uid TEXT,
  sample TEXT,
  area_uid TEXT,
  ph REAL, ec REAL, oc_pct REAL, n REAL, p REAL, k REAL,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("land_parcels", "Survey numbers and land records read from land papers (encrypted copies stay in the vault)", """
  survey_no TEXT,
  doc_uid TEXT,
  extent_ha REAL,
  village TEXT, taluk TEXT, district TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("task_lists", "The planner's lists", """
  name TEXT NOT NULL,
  colour TEXT,
  sort INTEGER NOT NULL DEFAULT 0,"""),
    ("tasks", "To-dos and planned farm work: the farmer's own and those the farm suggests", """
  title TEXT NOT NULL,
  notes TEXT,
  list_uid TEXT,
  due TEXT,
  due_time TEXT,
  repeat TEXT,
  priority INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'open',
  done_at TEXT,
  subject_uid TEXT,
  source TEXT NOT NULL DEFAULT 'user',
  reason TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
]


# Version 7 (9 Dec 2026): the farm's working records. Machines and buildings with their bills and warranties,
# harvest lots, stock of inputs, nursery batches, the people who work and the days they worked, irrigation runs,
# and season budgets. Each table keeps its own fields; anything extra goes in attrs (book.py says what is where).
V7_SYNCED = [
    ("assets", "Machines, buildings and equipment, with their bills and warranties", """
  name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'other',
  make TEXT, model TEXT, serial TEXT,
  bought_on TEXT, cost REAL, supplier TEXT, invoice_no TEXT,
  installed_on TEXT, warranty_until TEXT, warranty_ref TEXT, life_years REAL,
  status TEXT NOT NULL DEFAULT 'active',
  retired_on TEXT,
  spot_uid TEXT, area_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("harvest_lots", "Each picking or harvest as a lot: what, from where, how much", """
  code TEXT, day TEXT NOT NULL, crop TEXT NOT NULL, species_uid TEXT, area_uid TEXT, planting_uid TEXT,
  weight_kg REAL, count INTEGER, grade TEXT, moisture_pct REAL, fate TEXT, dry_kg REAL, dried_on TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("stock_items", "Inputs kept in stock: manure, sprays, seed, feed", """
  name TEXT NOT NULL, category TEXT, unit TEXT, organic TEXT, reorder_at REAL,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("stock_moves", "Stock used, made on the farm or counted (what was bought comes from the bills)", """
  item_uid TEXT NOT NULL, day TEXT NOT NULL, qty REAL NOT NULL, why TEXT NOT NULL, area_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("nursery_batches", "Seedlings, cuttings and grafts raised on the farm until they are planted out", """
  code TEXT, crop TEXT NOT NULL, species_uid TEXT, variety TEXT, method TEXT, started_on TEXT,
  started_count INTEGER, alive_count INTEGER, planted_count INTEGER NOT NULL DEFAULT 0,
  source TEXT, mother_uid TEXT, status TEXT NOT NULL DEFAULT 'growing', ready_on TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("workers", "The people who work on the farm", """
  name TEXT NOT NULL, role TEXT, day_wage REAL, active INTEGER NOT NULL DEFAULT 1,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("work_days", "Who worked which day, on what and where, and what they were paid", """
  day TEXT NOT NULL, worker_uid TEXT, person TEXT, days REAL, hours REAL, task TEXT, area_uid TEXT, crop TEXT,
  wage REAL, paid INTEGER NOT NULL DEFAULT 1,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("irrigation_runs", "Each time a zone or line was watered, and for how long", """
  day TEXT NOT NULL, start TEXT, minutes REAL NOT NULL, zone_uid TEXT, line_uid TEXT, source TEXT, pump_uid TEXT,
  flow_lph REAL, litres REAL,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("budgets", "A season's budget: what is planned to be spent and earned, by category", """
  name TEXT NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL,
  spend TEXT NOT NULL DEFAULT '{}', earn TEXT NOT NULL DEFAULT '{}',
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
]


V8_SYNCED = [
    ("animal_groups", "Animals kept on the farm (fish in a pond, hens, cows), a group at a time", """
  name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'other', breed TEXT, scientific TEXT,
  started_on TEXT, started_count INTEGER, source TEXT, cost REAL,
  home_area_uid TEXT, home_spot_uid TEXT, status TEXT NOT NULL DEFAULT 'active',
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("animal_events", "What happened to the animals: added, died, taken by a predator, given, sold, fed, counted", """
  day TEXT NOT NULL, group_uid TEXT NOT NULL, what TEXT NOT NULL,
  count INTEGER, qty REAL, unit TEXT, stock_uid TEXT, cause TEXT, to_whom TEXT, amount REAL,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("compost_batches", "Compost and manure made on the farm, solid and liquid", """
  code TEXT, name TEXT, kind TEXT NOT NULL DEFAULT 'solid', method TEXT,
  started_on TEXT, ready_on TEXT, spot_uid TEXT, area_uid TEXT, source_group_uid TEXT,
  inputs TEXT NOT NULL DEFAULT '[]', volume REAL, unit TEXT, status TEXT NOT NULL DEFAULT 'making', stock_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("compost_logs", "Work on a compost batch: turned, watered, checked, applied", """
  batch_uid TEXT NOT NULL, day TEXT NOT NULL, what TEXT NOT NULL,
  qty REAL, unit TEXT, temp_c REAL, area_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("water_links", "Where water goes on the farm: rain and wells to the pond, the pond to the tanks", """
  from_uid TEXT NOT NULL, to_uid TEXT NOT NULL, carries TEXT, how TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
]


# v9: every change to a shape on the map keeps what it was before, so a boundary moved by mistake can be put back and
# the map can be replayed over time. The geometry is a GeoPackage blob like the shape's own.
V9_SYNCED = [
    ("shape_versions", "Earlier versions of areas, lines and spots on the map, kept on every change", """
  shape_table TEXT NOT NULL,
  shape_uid TEXT NOT NULL,
  at TEXT NOT NULL,
  why TEXT NOT NULL DEFAULT 'changed',
  layer TEXT,
  name TEXT,
  parent_uid TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',
  was_deleted TEXT,
  geom BLOB,"""),
]


# "Silver Oak 14": a plant's kind, then its number among the plants of that kind
NUMBERED = re.compile(r"^(.*\S)\s+#?(\d{1,5})$")
# Every new plant gets the next number for its kind, whoever adds it (the app, the phone, an import, QGIS).
NUMBER_TRIGGER = """
CREATE TRIGGER IF NOT EXISTS plantings_number AFTER INSERT ON plantings WHEN NEW.number IS NULL
BEGIN
  UPDATE plantings SET number = (
    SELECT COALESCE(MAX(q.number), 0) + 1 FROM plantings q
    WHERE (NEW.species_uid IS NOT NULL AND q.species_uid = NEW.species_uid)
       OR (NEW.species_uid IS NULL AND q.species_uid IS NULL AND lower(q.label) IS lower(NEW.label)))
  WHERE fid = NEW.fid;
END;
CREATE INDEX IF NOT EXISTS ix_plantings_number ON plantings(species_uid, number);
"""


def split_number(label: str | None, kind: str | None) -> tuple:
    """("Silver Oak 14", "Silver Oak") -> ("Silver Oak", 14). Only when the words before the number are its kind's
    name (or it has no kind), so a name like "Bed 3 tomatoes" is left as it is."""
    m = NUMBERED.match((label or "").strip())
    if m and (not kind or m.group(1).strip().lower() == kind.strip().lower()):
        return m.group(1).strip(), int(m.group(2))
    return label, None


def add_v11(con: sqlite3.Connection) -> None:
    """Version 11: the journal keeps more. `kind` is NULL for words a person wrote and 'farm' for the farm's own day,
    written each day from its records (birds heard, wildlife seen, work, weather). `attrs` holds a star, the earlier
    versions of an entry that was changed (nothing written is thrown away) and, for the farm's day, its facts."""
    cols = {row[1] for row in con.execute("PRAGMA table_info(journal)")}
    if "kind" not in cols:
        con.execute("ALTER TABLE journal ADD COLUMN kind TEXT")
    if "attrs" not in cols:
        con.execute("ALTER TABLE journal ADD COLUMN attrs TEXT NOT NULL DEFAULT '{}'")
    con.execute("CREATE INDEX IF NOT EXISTS ix_journal_kind ON journal(kind)")


def add_v12(con: sqlite3.Connection) -> None:
    """Version 12: a harvest dried before it is sold or kept (pepper, coffee, cardamom) keeps its dry weight
    (`dry_kg`) and the day it was dry (`dried_on`) beside the weight when it was picked."""
    lots = {row[1] for row in con.execute("PRAGMA table_info(harvest_lots)")}
    if lots and "dry_kg" not in lots:
        con.execute("ALTER TABLE harvest_lots ADD COLUMN dry_kg REAL")
    if lots and "dried_on" not in lots:
        con.execute("ALTER TABLE harvest_lots ADD COLUMN dried_on TEXT")


# Version 13 (10 Dec 2026): soil and water, area by area. Water tests (a well's, a pond's or the rain tank's water,
# from a lab or a kit) and what was put on the land to feed it (compost, manure, bird droppings under perches, green
# manure...), so crop advice can use the farm's own records.
V13_SYNCED = [
    ("water_tests", "Water quality tests: a well's, a pond's or a tank's water, from a lab or a kit", """
  day TEXT,
  source TEXT,
  spot_uid TEXT,
  area_uid TEXT,
  doc_uid TEXT,
  ph REAL, ec REAL, tds REAL,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
    ("fertility_inputs", "What was put on the land to feed the soil: compost, manure, bird droppings, green manure", """
  day TEXT,
  what TEXT NOT NULL,
  area_uid TEXT,
  spot_uid TEXT,
  qty REAL,
  unit TEXT,
  notes TEXT,
  attrs TEXT NOT NULL DEFAULT '{}',"""),
]


def add_v13(con: sqlite3.Connection) -> None:
    for table, desc, cols in V13_SYNCED:
        con.execute("CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
                    % (table, cols, _SYNC_COLS))
        register_table(con, table, False, desc)
    con.execute("CREATE INDEX IF NOT EXISTS ix_fertility_inputs_area ON fertility_inputs(area_uid, day)")


def add_v10(con: sqlite3.Connection) -> None:
    """Version 10: a plant's number among those of its kind, apart from its name ("Silver Oak", number 14, instead of
    "Silver Oak 14"), so plants can be counted and filtered by kind. Plants without a number get the next ones for
    their kind: living plants first, oldest first. Two plants with the same number keep the first; the other gets
    the next free one."""
    cols = {row[1] for row in con.execute("PRAGMA table_info(plantings)")}
    if "number" not in cols:
        con.execute("ALTER TABLE plantings ADD COLUMN number INTEGER")
    taken = set()
    rows = con.execute(
        "SELECT p.fid, p.label, COALESCE(sp.common_name, sp.scientific_name), p.species_uid FROM plantings p "
        "LEFT JOIN species sp ON sp.uid = p.species_uid WHERE p.number IS NULL ORDER BY p.fid").fetchall()
    for fid, label, kind, sp in rows:
        name, n = split_number(label, kind)
        key = (sp or "", (name or "").lower() if not sp else "")
        if n is not None and (key, n) not in taken:
            taken.add((key, n))
            con.execute("UPDATE plantings SET label=?, number=? WHERE fid=?", (name, n, fid))
        elif n is not None:
            con.execute("UPDATE plantings SET label=? WHERE fid=?", (name, fid))
    rest = con.execute(
        "SELECT fid, species_uid, label FROM plantings WHERE number IS NULL "
        "ORDER BY deleted_at IS NOT NULL, status NOT IN ('alive','planned'), COALESCE(planted_on, '9999'), "
        "created_at, fid").fetchall()
    for fid, sp, label in rest:
        if sp:
            top = con.execute("SELECT MAX(number) FROM plantings WHERE species_uid=?", (sp,)).fetchone()[0]
        else:
            top = con.execute("SELECT MAX(number) FROM plantings WHERE species_uid IS NULL AND lower(label) IS lower(?)",
                              (label,)).fetchone()[0]
        con.execute("UPDATE plantings SET number=? WHERE fid=?", ((top or 0) + 1, fid))
    con.executescript(NUMBER_TRIGGER)
    # Kinds missing their type, layer or native status get them from the plant list (only what's empty).
    from . import plantdb
    plantdb.fill_species(con)


def add_v9(con: sqlite3.Connection) -> None:
    for table, desc, cols in V9_SYNCED:
        con.execute("CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
                    % (table, cols, _SYNC_COLS))
        register_table(con, table, False, desc)
    con.execute("CREATE INDEX IF NOT EXISTS ix_shape_versions_shape ON shape_versions(shape_uid, at)")


def add_v8(con: sqlite3.Connection) -> None:
    for table, desc, cols in V8_SYNCED:
        con.execute("CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
                    % (table, cols, _SYNC_COLS))
        register_table(con, table, False, desc)
    for t, c in (("animal_events", "group_uid"), ("compost_logs", "batch_uid")):
        con.execute("CREATE INDEX IF NOT EXISTS ix_%s_%s ON %s(%s)" % (t, c, t, c))


def add_v7(con: sqlite3.Connection) -> None:
    for table, desc, cols in V7_SYNCED:
        con.execute("CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
                    % (table, cols, _SYNC_COLS))
        register_table(con, table, False, desc)
    for t, c in (("harvest_lots", "day"), ("stock_moves", "item_uid"), ("work_days", "day"), ("irrigation_runs", "day")):
        con.execute("CREATE INDEX IF NOT EXISTS ix_%s_%s ON %s(%s)" % (t, c, t, c))


def add_v6(con: sqlite3.Connection) -> None:
    for table, desc, cols in V6_SYNCED:
        con.execute("CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
                    % (table, cols, _SYNC_COLS))
        register_table(con, table, False, desc)
    con.execute("CREATE INDEX IF NOT EXISTS ix_docs_kind ON docs(kind)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_tasks_due ON tasks(due)")


def add_v5(con: sqlite3.Connection) -> None:
    for table, desc, cols in V5_SYNCED:
        con.execute("CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
                    % (table, cols, _SYNC_COLS))
        register_table(con, table, False, desc)
    con.execute("CREATE INDEX IF NOT EXISTS ix_expenses_day ON expenses(day)")
    con.execute("CREATE TABLE IF NOT EXISTS fx_rates (day TEXT NOT NULL, cur TEXT NOT NULL, per_eur REAL NOT NULL, "
                "bank_day TEXT, PRIMARY KEY (day, cur))")
    register_table(con, "fx_rates", False, "Exchange rates by day (European Central Bank, a copy)")


def add_v4(con: sqlite3.Connection) -> None:
    for table, desc, cols in V4_SYNCED:
        con.execute("CREATE TABLE IF NOT EXISTS %s (\n  fid INTEGER PRIMARY KEY AUTOINCREMENT,\n%s%s)"
                    % (table, cols, _SYNC_COLS))
        register_table(con, table, False, desc)
    con.executescript(V4_CACHE)
    for t in ("sound_hours", "listening", "species_traits"):
        register_table(con, t, False, "What the microphones heard (a copy, rebuilt on each fetch)")


def create_views(con: sqlite3.Connection) -> None:
    for name, desc, sql in VIEWS:
        con.execute("DROP VIEW IF EXISTS %s" % name)
        con.execute("CREATE VIEW %s AS %s" % (name, sql))
        register_table(con, name, True, desc)


def _copy_before(con: sqlite3.Connection, version: int) -> None:
    """A copy of the farm file as it was, beside it (<farm>.gpkg.before-v<N>), before a new version of the app changes
    it: some steps can't be undone (v10 renames plants). Made once; a copy that can't be made doesn't stop the farm."""
    try:
        row = con.execute("PRAGMA database_list").fetchone()
        path = row[2] if row else ""
        if not path:
            return                                   # a farm in memory (tests)
        dest = "%s.before-v%d" % (path, version)
        if os.path.exists(dest):
            return
        out = sqlite3.connect(dest + ".part")
        try:
            con.backup(out)
        finally:
            out.close()
        os.replace(dest + ".part", dest)
    except (OSError, sqlite3.Error):
        pass


def add_indexes(con: sqlite3.Connection) -> None:
    """Indexes added since version 13. They change no answer, so a farm file gets them when it is opened, with no new
    version (which would copy the whole file first)."""
    try:
        # what climbs each tree: without it, every tree near a new plant reads every plant
        con.execute("CREATE INDEX IF NOT EXISTS ix_plantings_support ON plantings(support_uid)")
        # the days' weather, asked by most pages: a few rows a day among all the birds heard
        con.execute("CREATE INDEX IF NOT EXISTS ix_events_weather ON events(at) WHERE kind='weather'")
        con.commit()
    except sqlite3.OperationalError:   # a farm file that can only be read (a backup on a locked disk) still opens
        con.rollback()


def upgrade(con: sqlite3.Connection) -> bool:
    """Bring an older farm file up to SCHEMA_VERSION. Safe to run every time.

    Returns True if anything changed. Only ever adds things: no data is lost.
    """
    r = con.execute("SELECT value FROM farm_meta WHERE key='schema_version'").fetchone()
    version = int(r[0]) if r and str(r[0]).isdigit() else 1
    if version >= SCHEMA_VERSION:
        add_indexes(con)
        return False
    _copy_before(con, version)
    cols = {row[1] for row in con.execute("PRAGMA table_info(plantings)")}
    if "nickname" not in cols:
        con.execute("ALTER TABLE plantings ADD COLUMN nickname TEXT")
    if version < 3:
        add_journal_tables(con)
    if version < 4:
        add_v4(con)
    if version < 5:
        add_v5(con)
    if version < 6:
        add_v6(con)
    if version < 7:
        add_v7(con)
    if version < 8:
        add_v8(con)
    if version < 9:
        add_v9(con)
    if version < 10:
        add_v10(con)
    if version < 11:
        add_v11(con)
    if version < 12:
        add_v12(con)
    if version < 13:
        add_v13(con)
    create_views(con)
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    con.commit()
    add_indexes(con)
    return True
