"""Phone <-> computer sync over the farm's own Wi-Fi. No cloud.

The computer runs `python -m farmstories serve FARM.gpkg`. It prints a pairing
code. The phone sends that code with every request.

  GET  /sync/hello                 who is this (farm name); no code needed
  GET  /sync/plants                living plants with labels and positions, for
                                   the phone's offline plant picker (threatened
                                   species left out)
  POST /sync/events                new field logs from the phone (JSON)
  PUT  /sync/media/<uid>.<ext>     the photo/video file for a media uid
  GET  /plants/register?year=      every plant, one row each (kind, number, where, how many, status, health, height,
                                   harvests), for the plants report; threatened species left out
  PUT  /plants/<uid>               change a plant {kind, nickname ("" takes it away), number, count, variety, planted_on,
                                   status (alive|stressed|planned|dead|removed), health, ended_on, end_reason, source,
                                   notes, shade_tree, functions, support, mother, layer and native (for its whole kind),
                                   checked: here|gone (a plant only farmOS knew of, checked on the ground)};
                                   kept in its story as a "changed" (or "died") moment
  DELETE /plants/<uid>/moments/<event uid>   take a moment added by hand back out of its story (marked deleted)
  DELETE /plants/<uid>             a plant added by mistake (marked deleted, with its spot; undo brings it back)
  GET  /plants/kinds               kinds to pick from as a name is typed (the farm's, then the plant list's), with
                                   each one's type, layer and whether it is native
  GET  /plants/near?lon=&lat=&all= living plants near a point, nearest first (trees for a climber; all=1 any plant)
  GET  /changes?limit=             Recent changes (every save is recorded, with its rows before and after); this computer only
  POST /changes/undo, /changes/redo                undo the latest change, or redo the latest undo
  POST /changes/<id>/undo, /changes/<id>/redo      undo or redo one change from the list (409 when a later change
                                   touched the same rows: that one must be undone first)
  GET  /sync/names?planting=<uid>  nickname ideas for one plant
  GET  /farm/all.json              the whole map and every plant's story, live,
                                   for the desktop app (threatened species hidden)
  GET  /farm/media/<file>          a photo or video from the farm's media folder
  GET  /journal                    journal entries newest first and what was filed from them; ?from=&to= (days,
                                   both included), q= (words or #tag), starred=1, kind=written|farm, limit=, before=
                                   (pages back), month=YYYY-MM (the calendar's dots for that month); with the settings,
                                   counts (streak, words, tags) and "on this day"
  POST /journal                    a new entry in plain words {uid, text, at (any day), photos, starred}: saved at once,
                                   read soon (unless no AI reads the journal)
  PUT  /journal/<uid>              change an entry {text, at, starred}: earlier words are kept; changed words are read again
  PUT  /journal/<uid>/media?name=x.jpg&caption=&taken=   a photo or video in an entry (body = the file)
  GET  /journal/<uid>/versions     an entry's earlier words
  POST /journal/<uid>/read         give an entry no AI read to the reader now
  PUT  /journal/auto               the farm's own days {on, parts}; POST /journal/fill writes them now
  POST /journal/read               read every entry still waiting (after being offline)
  POST /journal/answer             answer a question the reader asked {item, option}
  GET  /journal/offline-ai         the farm's computers: Ollama, its models, memory and disk, each model's fit
  POST /journal/offline-ai/pull    {model, confirm: true}: download one model, only when asked (offline_ai.py)
  PUT  /journal/model              which models read entries {model, local_model}, and whether any AI reads the
                                   journal at all {ai: false}
  GET  /sources                    iNaturalist user/project and Hear The Wild link
  PUT  /sources                    change them
  POST /sources/inaturalist/sync   fetch the farm's iNaturalist sightings (+ neighbours)
  POST /sources/hearthewild/sync   fetch what the microphones heard and the weather
  GET  /farm/sightings             seen and heard, newest first, and the neighbours list
  DELETE /journal/<uid>            delete an entry and undo what it filed (plants, records; plants it marked dead live again)
  GET  /farm/kind/htw?bid=BN…       Hear The Wild's card for one bird, through the farm's share link (kept 12 hours)
  GET  /vault                      is the vault set up, open, and for how long; POST /vault/setup {password} (gives the recovery key, once),
                                   /vault/open {password}, /vault/lock, /vault/recover {recovery_key, password}, /vault/password {old, password}.
                                   This computer only (127.0.0.1); vault papers are served decrypted only here, only while open.
  GET  /docs?kind=&cert=           the farm's papers; GET /docs/<uid>/file; PUT /docs/upload?name=&kind=&title=&day=&cert_uid=&folder=&tags= (body = the file);
                                   PUT /docs/<uid> {title, kind, day, expires_on, cert_uid, tags, status, extracted}; DELETE /docs/<uid>
  POST /docs/<uid>/read {use}      read a paper into data (waits on GET /docs/to-check); POST /docs/<uid>/accept {data} files it; /throw drops it
  GET  /tasks?from=&to=&list=&done=1  the planner; POST /tasks {text | title, due, due_time, repeat, list_uid, priority, steps, notes};
                                   PUT /tasks/<uid>; POST /tasks/<uid>/done|undo; DELETE /tasks/<uid>; POST /tasks/lists {uid?, name, colour, delete?}
  GET  /tasks/suggested            work the farm's records suggest; POST /tasks/suggested/take|dismiss {key}; GET /tasks/parse?text=
  GET  /soil, GET /land            soil test rows; land parcels (survey numbers and places only while the vault is open here)
  GET  /farm/kind?name=            one kind's page: its job, calls by hour and month, first and last records, sightings
  GET  /farm/helpers?from=&to=     who works on the farm (last 30 days unless a range is given), pest patrol, raiders, visitors, newcomers, mini forest
  GET  /farm/weather               the weather card: station, or the area's (NASA POWER, MET Norway)
  GET  /book/<kind>?from=&to=       a working register (assets, harvest_lots, stock_items, stock_moves, nursery_batches,
                                   workers, work_days, irrigation_runs, budgets); POST adds, PUT/DELETE /book/<kind>/<uid>
  GET  /work/<what>?from=&to=       what the registers add up to: assets, harvests, stock, nursery, labour, irrigation,
                                   pipes, budget (?uid=), profit (?spread=0), sustainability (?year=)
  POST /work/nursery/<uid>/plant    {count, area_uid|spot_uid, day}: plants out of a nursery batch into the field
  PUT  /book/<kind>/<uid>/media?name=x.jpg&caption=&taken=   a photo or video of a record (body = the file);
                                   DELETE /book/media/<media uid>
  GET  /work/animals | compost | waterflow   animals and what happened to them, compost batches, where the water goes
  POST /work/pipes                 {kind: pipe|zone|valve, name, …}: a new one, with a placeholder on the map to draw
  PUT  /work/pipes/<uid>            {name, state, built_on, pipe, diameter_mm, flow_lph, serves, phase, from, to, valve,
                                   drippers, notes} of a pipe, zone or valve (all parts of a zone); DELETE removes it
  GET  /farm/location              the farm's GPS location (typed in Settings, else the middle of the map);
                                   PUT {text} or {lat, lon, alt_m}, or {clear: true}
  GET  /inspection?year=           the yearly inspection checklist (PGS-India Format-9) against the records, with alerts;
                                   POST /inspection/mark {year, subject, fault?, found?, status?, other?, notes?},
                                   POST /inspection/sign {year, inspector, org, on, result, notes}, POST /inspection/seen {i}
  GET  /inspection/diary?year=     the year's farm diary for the inspector to sign (printable)
  GET  /certs/guidelines           the weekly look at the organic standards' documents: when each was checked and what changed;
                                   POST /certs/guidelines/check looks now, POST /certs/guidelines/seen {i} marks a change seen
  GET  /backup                     backups: where they go, how often, what's in them, the last one and those kept;
                                   PUT /backup {folder, every, keep, photos, videos, docs, vault, password},
                                   POST /backup/run (now), /backup/check {file, password?}, /backup/restore {file, password?}
  GET  /mail                       email alert settings (never the password); PUT /mail saves them (the farmer types the password),
                                   POST /mail/test sends a test, GET /mail/preview lists what would be sent now
  GET  /assistant                  the Planner chat so far; POST /assistant {text, use} asks the farmer's chosen AI (computer by
                                   default), POST /assistant/apply {msg, idx, accept} accepts or turns down a proposed change,
                                   POST /assistant/forget clears the chat
  GET  /seasons                    the rains' start each year, the growing season, the farmer's planting dates and what they show
  GET  /weather/history            rain each year from the station and NASA POWER (1981 on), how they compare, the rains' onset;
                                   PUT /weather/online {online} uses NASA's estimate in the sums or leaves it out
  GET  /station                    the farm's weather station: where it is, how much history is kept
  GET  /station/live               the weather now (the station's web site, else its newest record)
  PUT  /station                    {host, user, key, db, site}; POST /sources/station/sync pulls now (also every 5 minutes)
  POST /station/upload-key         a new key for the station's own uploader (shown once; computers only, never a phone)
  GET  /station/upload/state       for the station's uploader, with its key (Authorization: Bearer fss_...), not the code:
  POST /station/upload             the newest reading kept, then {software, records: [WeeWX archive rows]} (station.py)
  GET  /certs                      certifications: checklists checked against the farm's records, flags, what's due
  PUT  /certs/item                 the farmer's mark on a requirement {cert, key, status, evidence, notes}
  PUT  /certs/cert                 a certification's status, dates, body, number, organic_since
  GET  /certs/plan?cert=&key=      a step's plan: researched options (and AI ideas), the to-dos made from it and how many are done;
                                   POST /certs/plan/adopt {cert, key, options} makes to-dos; /certs/plan/ideas {cert, key, use} asks the
                                   farmer's chosen AI for more options; /certs/plan/forget {cert, key, option} drops an idea
  GET  /birds                      bird sources: BirdNET-Go address, BirdNET-Pi login, Hear The Wild link, days kept
  PUT  /birds                      {go, pi: {host, user, key, db}, htw_link}; POST /sources/birdnet-go|birdnet-pi/sync
                                   {use: htw|go|pi}: the one source birds come from (never two: no double counting).
                                   It is read by itself: a recorder every 10 minutes, Hear The Wild every hour
  GET  /farm/numbers               the farmer's own facts and starter values; PUT /farm/numbers {acres, sprays, ...}
  GET  /farm/costs                 Nature's invoice numbers from the bills of the last 12 months, each with where it came from
  GET  /weather/board              the weather page: now, next 24 h, rain today, this year vs usual, forecast, advice
  GET  /money                      base and display currency, today's rate; PUT /money {base, display}
  GET  /expenses?from=&to=         money spent and produce sold, with receipts and totals; GET /expenses.csv for a spreadsheet
  POST /expenses                   a new line {day, kind, amount, category, supplier, what, quantity, unit, invoice_no, organic}
  POST /expenses/export?from=&to=  save the spreadsheet beside the farm file (<farm>.exports/)
  PUT  /expenses/<uid>             change a line; DELETE /expenses/<uid> marks it deleted
  PUT  /expenses/<uid>/receipt?name=bill.pdf   a bill or photo of it (body = the file); DELETE /expenses/receipt/<media uid>
  GET  /forecast                   forecaster settings; PUT /forecast {provider, url, key, format, name, link}
  GET  /story                      the farm's story (kept in the file) and its facts by year
  POST /story/write                {use: auto|claude|local|plain}: write a new version from the records (earlier ones are kept)
  POST /story/pick {at}            show an earlier version again (nothing is written); POST /story/forget {at} deletes one
  GET  /places/search?q=           find a place by name for the map (OpenStreetMap's Nominatim; only the words go)
  GET  /soil/advice                what to grow, area by area: soil, water, feeding, weather and where each came from
  POST /soil/estimate              fetch ISRIC SoilGrids' soil estimate for the farm's square kilometre (slow; kept)
  GET  /plan                       Plan my farm: drafts, their lines and the goals to choose from
  POST /plan/draft                 ask for a plan {goals, note, use: auto|claude|local}
  PUT  /plan/item/<uid>            accept, decline or undo a line {status}
  GET  /claude/<part>              the Claude Desktop connector (`farmstories mcp`, connector.py, docs/AI.md), this
                                   computer or the farm's computers only: layout, growing, weather, tasks, journal?days=;
                                   POST /claude/plan {plan, goals?, note?, name?} stores a draft plan by claude-desktop;
                                   GET /claude/setup the lines for claude_desktop_config.json. Refused with AI off.
  GET  /harvest/insights           what shaped each crop's harvest: weather, wildlife, plant age and care in its key windows
  PUT  /plan/<uid> {name}          name a plan; POST /plan/<uid>/copy {name?} a copy to try another version;
                                   DELETE /plan/<uid>; POST /plan/<uid>/planner {items?} its lines become Planner tasks
  POST /plan/<uid>/talk {text, use}  talk the plan over: an answer, or the open lines and parts changed (one step
                                   back with POST /plan/<uid>/talk/undo)
  PUT  /designer                   the farmer's training {pdc, pdc_year, pdc_course}
  GET  /farm/inaturalist/feed?limit=  the newest iNaturalist sightings, with links (fetched by themselves every 30 min)
  GET  /farm/nature                nature positive: scorecard, biodiversity by year, the pact's targets
  GET  /farm/biodiversity?from=&to=  the biodiversity meter today and how it moved (0-100, five parts)
  GET  /farm/web                  the web of life from the farm's records: parts found, links and how strong
  GET  /farm/score                the nature score: biodiversity, the web of life, towards nature positive (0-100)
  GET  /farm/inaturalist           iNaturalist by year: on the farm and around it, research grade, contributors
  GET  /farm/period?from=&to=      everything a report needs for that period

A plant gets its nickname through a "named" event, so naming becomes part of
its story ("Named Wren"). The desktop app can talk to this server from its own
window (CORS is allowed only for the app's own origins).

Merging is safe to repeat: everything is keyed by the phone's uids, so sending
the same log twice changes nothing. Events are append-only.
"""
from __future__ import annotations

import datetime as _dt
import gzip
import hashlib
import hmac
import importlib
import importlib.util
import json
import math
import os
import re
import secrets
import sqlite3
import struct
import sys
import collections
import threading
import time
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import ai as _ai
from . import journal as _journal
from . import offline_ai as _offline_ai
from . import devices as _devices
from . import boards as _boards
from . import roles as _roles
from . import controls as _controls
from . import series as _series
from . import mqtt as _mqtt
from . import talk as _talk
from . import whatsapp as _whatsapp
from . import homecopy as _hc
from . import ids as _ids
from . import __version__ as _version
from . import harvestwhy as _harvestwhy
from . import daybook as _daybook
from . import web as _web
from . import plants as _plants
from . import survival as _survival
from . import plantdb as _plantdb
from . import placesearch as _placesearch
from . import changes as _changes
from . import animals as _animals
from . import soil as _soil
from . import soilgrids as _sg
from . import cropfit as _cropfit
from . import backup as _backup
from . import places as _places
from . import names as _names
from . import sightings as _sight
from . import nature as _nature
from . import biodiversity as _bio
from . import weather as _weather
from . import farmer as _farmer
from . import planner as _planner
from . import connector as _connector
from . import certs as _certs
from . import birds as _birds
from . import story as _story
from . import water as _water
from . import certplan as _certplan
from . import history as _history
from . import seasons as _seasons
from .importers import farmos_job as _farmos_job
from . import assistant as _assistant
from . import mail as _mail
from . import guidelines as _guidelines
from . import inspection as _inspection
from . import location as _location
from . import book as _book
from . import farmwork as _fw
from . import shapes as _shp
from . import boundary as _boundary
from . import kgis as _kgis
from . import mapedit as _medit
from . import groves as _groves
from smtplib import SMTPException as smtplib_errors
from . import terrain as _terrain
from xml.etree.ElementTree import ParseError as ET_ParseError
from . import docread as _docread
from . import tasks as _tasks
from . import forecast as _forecast
from . import expenses as _exp
from . import currency as _currency
from . import docs as _docs
from . import vault as _vault
from . import satellite as _sat
# the drone photo and contour routes (/map/drone, /map/contours, /map/elevation), in their own module; skipped only
# while that module doesn't exist yet (an error inside it still stops the engine, so it isn't hidden)
_landroutes = (importlib.import_module(".landroutes", __package__)
               if importlib.util.find_spec(__package__ + ".landroutes") else None)
from . import harvest as _harvest
from . import solar as _solar

NUMBER_KEYS = ("acres", "sprays", "chem", "labour", "skip", "rat", "crop", "harvest", "wage", "handDays", "seedlings",
               "sapling", "upkeep", "survey")


def _farm_numbers(con) -> Dict[str, Any]:
    r = con.execute("SELECT value FROM farm_meta WHERE key='farm_numbers'").fetchone()
    return json.loads(r[0]) if r else {}


def _set_farm_numbers(con, body: Dict[str, Any]) -> Dict[str, Any]:
    """Nature's invoice: the farmer's own numbers (acres, spray costs, harvest...), kept in the farm file."""
    cur = _farm_numbers(con)
    for k, v in body.items():
        if k not in NUMBER_KEYS or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 or v > 1e9:
            raise ValueError("%s is not a farm number" % k)
        cur[k] = v
    con.execute("INSERT OR REPLACE INTO farm_meta VALUES ('farm_numbers', ?)", (json.dumps(cur),))
    con.commit()
    return cur
from . import station as _station
from .export import build_all
from .gpkg import blob_to_geojson, make_blob
from .schema import upgrade

MAX_JSON = 5 * 1024 * 1024
MAX_MEDIA = 200 * 1024 * 1024   # as the phone's own limit (190 MB) and the journal's: held in memory while it arrives
# every kind a phone's photo picker can hand over: one refused would hold back the whole sync
MEDIA_EXT = {"jpg": "photo", "jpeg": "photo", "png": "photo", "heic": "photo", "heif": "photo", "webp": "photo",
             "gif": "photo", "bmp": "photo", "tif": "photo", "tiff": "photo", "avif": "photo",
             "mp4": "video", "mov": "video", "m4v": "video", "3gp": "video", "webm": "video", "m4a": "audio"}
KINDS = {"observation", "planted", "mulched", "pruned", "watered", "input_applied", "harvest",
         "pest", "disease", "died", "photo", "note", "named", "measured"}
UID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
MEDIA_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}\.([a-z0-9]{2,5})$")
CONTENT_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp",
                 "heic": "image/heic", "heif": "image/heif", "gif": "image/gif", "bmp": "image/bmp", "tif": "image/tiff",
                 "tiff": "image/tiff", "avif": "image/avif", "m4v": "video/mp4", "mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm",
                 "3gp": "video/3gpp", "m4a": "audio/mp4", "pdf": "application/pdf"}
# The desktop app's own window, in development and when packaged.
DESKTOP_ORIGINS = {"tauri://localhost", "http://tauri.localhost", "https://tauri.localhost",
                   "http://localhost:5191", "http://127.0.0.1:5191"}


def _centre(g: Dict[str, Any]) -> Tuple[float, float]:
    pts: List[Any] = []
    def walk(c: Any) -> None:
        if c and isinstance(c[0], (int, float)):
            pts.append(c)
        else:
            for x in c:
                walk(x)
    walk(g["coordinates"])
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _point(lon: float, lat: float) -> bytes:
    return make_blob(struct.pack("<BIdd", 1, 1, float(lon), float(lat)))


class _LockWhileWriting:
    """A farm connection for the background downloads (weather station, BirdNET, iNaturalist, Hear The Wild): the
    farm's write lock is taken at its first change and let go at commit, so it is not held while the job waits on the
    network (a station over SSH could keep every save waiting for minutes)."""

    _READS = ("SELECT", "PRAGMA", "WITH", "EXPLAIN")

    def __init__(self, con: sqlite3.Connection, lock: Any) -> None:
        object.__setattr__(self, "_con", con)
        object.__setattr__(self, "_lock", lock)
        object.__setattr__(self, "_held", False)

    def _take(self, sql: str) -> None:
        if not self._held and not sql.lstrip().upper().startswith(self._READS):
            self._lock.acquire()
            object.__setattr__(self, "_held", True)

    def _let_go(self) -> None:
        if self._held:
            object.__setattr__(self, "_held", False)
            self._lock.release()

    def execute(self, sql: str, *a: Any) -> Any:
        self._take(sql)
        return self._con.execute(sql, *a)

    def executemany(self, sql: str, *a: Any) -> Any:
        self._take(sql)
        return self._con.executemany(sql, *a)

    def executescript(self, sql: str) -> Any:
        self._take("SCRIPT")
        return self._con.executescript(sql)

    def commit(self) -> None:
        try:
            self._con.commit()
        finally:
            self._let_go()

    def rollback(self) -> None:
        try:
            self._con.rollback()
        finally:
            self._let_go()

    def close(self) -> None:
        try:
            if self._held:
                self._con.commit()   # what was written is kept, as closing after a commit would
            self._con.close()
        finally:
            self._let_go()

    def __getattr__(self, k: str) -> Any:
        return getattr(self._con, k)

    def __setattr__(self, k: str, v: Any) -> None:
        setattr(self._con, k, v)


class SyncError(ValueError):
    pass


class FarmSync:
    """Merges phone data into a farm file. Thread-safe (one writer at a time)."""

    def __init__(self, farm_path: str):
        self.farm_path = farm_path
        self._kept: Dict[Any, Any] = {}        # kept(): heavy read-only answers until the farm file changes
        self._kept_lock = threading.Lock()
        self.stopping = threading.Event()   # set by stop(): the watchers end instead of waking again
        self.watchers: List[threading.Thread] = []
        self.media_dir = os.path.splitext(farm_path)[0] + ".media"
        self.vault_dir = os.path.splitext(farm_path)[0] + ".vault"
        self.wal()
        try:   # papers imported before their certification existed get linked to it
            con = self._con()
            try:
                _docs.link_to_certs(con)
            finally:
                con.close()
        except Exception:  # noqa: BLE001 - never stops the farm opening
            pass
        self.lock = threading.Lock()
        self._quiet: Dict[str, str] = {}   # file parts after a device sighting -> the parts it stands for (stamp)
        self._quiet_mu = threading.Lock()
        con = self._con()
        try:
            upgrade(con)
            # undo for the whole app: the log tables, and which tables (and columns) a save is recorded on
            _changes.schema(con)
            self.watched = _changes.watch(con)
            self.undo_sql = _changes.trigger_sql(self.watched)
        finally:
            con.close()

    def _con(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.farm_path, timeout=60)
        con.row_factory = sqlite3.Row
        if _changes.current() and getattr(self, "undo_sql", None):
            _changes.arm(con, self.undo_sql)  # a saving request: what it changes can be undone
        return con

    def finish_change(self) -> Optional[Dict[str, Any]]:
        """This request's changes become one action in Recent changes (none if nothing changed)."""
        if not _changes.current():
            return None
        with self.lock:
            con = sqlite3.connect(self.farm_path, timeout=60)
            try:
                return _changes.finish(con)
            finally:
                con.close()

    def changes(self, limit: int) -> Dict[str, Any]:
        con = sqlite3.connect(_places.sqlite_uri(self.farm_path), uri=True, timeout=30)
        try:
            return _changes.listing(con, limit)
        finally:
            con.close()

    def undo_change(self, aid: Optional[int], want: str, device: str) -> Dict[str, Any]:
        """Undo (or redo) one change, or the latest. Recorded as an action of its own, so it can be undone too."""
        with self.lock:
            con = sqlite3.connect(self.farm_path, timeout=60)
            try:
                target = _changes.plan(con, aid, want)
                kind, label = _changes.label_for(target)
            finally:
                con.close()
        _changes.start(device, "/changes", kind=kind, undoes=target["id"], label=label)
        try:
            self.write(_changes.apply, self.watched, target["id"])
            done = self.finish_change()
        finally:
            _changes.stop()
        return {"done": done, "label": label, "kind": kind}

    def wal(self) -> None:
        """Write-ahead log: a page that reads never waits for a save (a long Hear The Wild or station import used to
        hold the whole file for more than 30 s, and a read then failed with "database is locked"). Saves still go one
        at a time. Kept in the file once set; close() folds the log back in so the .gpkg alone is complete."""
        try:
            con = sqlite3.connect(self.farm_path, timeout=60)
            try:
                con.execute("PRAGMA journal_mode=WAL")
            finally:
                con.close()
        except sqlite3.Error as ex:  # a read-only folder: keep the old mode
            print("farm file: write-ahead log not turned on (%s)" % ex)

    def _watch(self, loop: Callable[[], None]) -> None:
        """Start a background thread that stop() waits for: the watchers, and one-off jobs a request starts (reading
        journal entries, a backup, the land's shape, satellite pictures, the farm's day)."""
        t = threading.Thread(target=loop, daemon=True)
        self.watchers = [w for w in self.watchers if w.is_alive()] + [t]
        t.start()

    def stop(self, timeout: float = 10.0) -> None:
        """End the background watchers (station, birds, mail, backups and the rest), each after what it is doing now,
        so nothing opens the farm file once the farm is closed. Windows can't move or delete a file that is open."""
        self.stopping.set()
        for t in self.watchers:
            if t is not threading.current_thread():
                t.join(timeout)

    def close(self) -> None:
        """Fold the write-ahead log back into the farm file, so it can be copied or opened in QGIS on its own."""
        self.stop()
        try:
            con = sqlite3.connect(self.farm_path, timeout=60)
            try:
                con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                con.close()
        except sqlite3.Error:
            pass

    def farm_name(self) -> str:
        con = self._con()
        try:
            r = con.execute("SELECT value FROM farm_meta WHERE key='farm_name'").fetchone()
            return r[0] if r else "Farm"
        finally:
            con.close()

    def plants(self) -> List[Dict[str, Any]]:
        con = self._con()
        try:
            out = []
            for r in con.execute(
                "SELECT p.uid, p.label, p.number, p.nickname, COALESCE(sp.common_name, sp.scientific_name) AS common_name, "
                "s.geom FROM plantings p "
                "JOIN spots s ON s.uid = p.spot_uid LEFT JOIN species sp ON sp.uid = p.species_uid "
                "WHERE p.status = 'alive' AND p.deleted_at IS NULL AND COALESCE(sp.sensitive,0) = 0 "
                "ORDER BY p.label, p.number"):
                g = blob_to_geojson(r["geom"])
                lon, lat = (g["coordinates"][0], g["coordinates"][1]) if g and g["type"] == "Point" else (None, None)
                # The phone shows and sends back "Silver Oak #14": the name alone would not say which oak.
                out.append({"uid": r["uid"], "label": _plants.name_of(r["label"], r["number"]),
                            "number": r["number"], "nickname": r["nickname"],
                            "species": r["common_name"], "lat": lat, "lon": lon})
            areas = [{"uid": r["uid"], "label": r["name"], "nickname": None, "species": None,
                      "lat": None, "lon": None}
                     for r in con.execute("SELECT uid, name FROM areas WHERE name IS NOT NULL AND deleted_at IS NULL "
                                          "ORDER BY name")]
            return out + areas
        finally:
            con.close()

    def _file_parts(self) -> str:
        parts = []
        for f in (self.farm_path, self.farm_path + "-wal"):
            try:
                st = os.stat(f)
                parts.append("%d:%d" % (st.st_size, st.st_mtime_ns))
            except OSError:
                parts.append("-")
        return "|".join(parts)

    def stamp(self) -> str:
        """Changes whenever the farm does: the farm file's and its write-ahead log's size and last write, and the
        day (some answers count from today). A copy or a phone asks it often, and downloads only when it changed.
        A device's "last seen" note (written once a minute a device) is not a change: the file as it was after one
        is taken for the file as it was before it (quiet_write)."""
        k = self._file_parts()
        k = self._quiet.get(k, k)
        return hashlib.sha1((time.strftime("%Y-%m-%d") + "|" + k).encode()).hexdigest()[:20]

    def quiet_write(self, write: Callable[[], Any]) -> Any:
        """Run a write that changes nothing a copy shows (a device sighting) without moving the stamp."""
        before = self._file_parts()
        out = write()
        after = self._file_parts()
        if out and after != before:
            with self._quiet_mu:
                self._quiet[after] = self._quiet.get(before, before)
                while len(self._quiet) > 200:
                    self._quiet.pop(next(iter(self._quiet)))
        return out

    def farm_data(self) -> Dict[str, Any]:
        con = sqlite3.connect(_places.sqlite_uri(self.farm_path), uri=True, timeout=30)
        try:
            data = build_all(con)
        finally:
            con.close()
        data["farm"] = self.farm_name()
        return data

    def name_ideas(self, planting_uid: str, n: int = 4, shuffle: int = 0,
                   theme: Optional[str] = None) -> List[Dict[str, str]]:
        con = self._con()
        try:
            r = con.execute(
                "SELECT p.uid, p.support_uid, sup.nickname AS support_nickname, sp.sensitive FROM plantings p "
                "LEFT JOIN plantings sup ON sup.uid = p.support_uid "
                "LEFT JOIN species sp ON sp.uid = p.species_uid WHERE p.uid=? AND p.deleted_at IS NULL",
                (planting_uid,)).fetchone()
            if not r or r["sensitive"]:
                raise SyncError("unknown plant")
            used = [x[0] for x in con.execute("SELECT nickname FROM plantings WHERE nickname IS NOT NULL")]
            return _names.suggest("%s:%d" % (planting_uid, shuffle), used, r["support_nickname"],
                                  is_climber=bool(r["support_uid"]), n=n, theme=theme)
        finally:
            con.close()

    # ------------------------------------------------------------ journal
    def journal(self, q: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        q = q or {}
        day = re.compile(r"^\d{4}-\d{2}-\d{2}$")
        for k in ("from", "to"):
            if q.get(k) and not day.match(q[k]):
                raise SyncError("bad day")
        if q.get("month") and not re.match(r"^\d{4}-\d{2}$", q["month"]):
            raise SyncError("bad month")
        con = self._con()
        try:
            state = _journal.ai_state(con)
            notice = _journal.ai_notice(con, state)
            if notice:
                self.read_waiting()                  # a model turned up: read what waited
            out = {"entries": _journal.entries(con, q.get("from", ""), q.get("to", ""), q.get("q", "")[:200],
                                               q.get("starred") == "1", q.get("kind", ""),
                                               int(q.get("limit") or 40) if str(q.get("limit") or "40").isdigit() else 40,
                                               q.get("before", "")[:40]),
                   "model": _journal.get_model(con),
                   "local_model": _journal.get_local_model(con), "local_models": _journal.local_models(),
                   "models": [{"id": k, "title": v} for k, v in _journal.MODELS.items()],
                   "waiting": len(_journal.waiting(con)), "reader": self.reader_state, "ai": _journal.ai_reads(con),
                   "ai_state": state, "ai_notice": notice,
                   "auto": _daybook.settings(con), "stats": _journal.stats(con),
                   "on_this_day": _journal.on_this_day(con)}
            if q.get("month"):
                y, m = (int(x) for x in q["month"].split("-"))
                first = _dt.date(y, m, 1)
                last = (_dt.date(y + (m == 12), m % 12 + 1, 1) - _dt.timedelta(days=1))
                out["calendar"] = _journal.calendar(con, first.isoformat(), last.isoformat())
            return out
        finally:
            con.close()

    def journal_change(self, uid: str, body: Dict[str, Any]) -> Dict[str, Any]:
        if not UID_RE.match(uid):
            raise SyncError("bad entry uid")
        with self.lock:
            con = self._con()
            try:
                _journal.check_rev(con, uid, str(body.get("base") or "") or None)
                out = _journal.update_entry(con, uid, body.get("text") if "text" in body else None,
                                            body.get("at") or None, body.get("starred") if "starred" in body else None)
            except _journal.Stale:
                raise
            except ValueError as ex:
                raise SyncError(str(ex))
            finally:
                con.close()
        self.read_waiting()
        return out

    def journal_read_one(self, uid: str) -> Dict[str, Any]:
        with self.lock:
            con = self._con()
            try:
                out = _journal.read_again(con, uid)
            except ValueError as ex:
                raise SyncError(str(ex))
            finally:
                con.close()
        self.read_waiting()
        return out

    def watch_daybook(self) -> None:
        """Write the farm's own day in the journal: a minute and a half after starting (so a day the computer was closed
        or offline is filled once the feeds have come back), then every half hour."""
        def loop() -> None:
            import time
            if self.stopping.wait(90):   # the farm is closing
                return
            while not self.stopping.is_set():
                try:
                    r = self.write(_daybook.fill)
                    if r.get("made") or r.get("changed") or r.get("put_away"):
                        print("farm's day: %s" % r)
                except Exception as ex:  # try again next time
                    print("farm's day: %s" % ex)
                if self.stopping.wait(1800):   # the farm is closing
                    return
        self._watch(loop)

    def journal_save(self, body: Dict[str, Any], device: str) -> Dict[str, Any]:
        uid = body.get("uid")
        if uid is not None and not UID_RE.match(str(uid)):
            raise SyncError("bad entry uid")
        with self.lock:
            con = self._con()
            try:
                uid = _journal.save_entry(con, str(body.get("text") or ""), body.get("at"), device, uid=uid,
                                          photos=bool(body.get("photos")), starred=bool(body.get("starred")))
                out = _journal.entry(con, uid)
            except ValueError as ex:
                raise SyncError(str(ex))
            finally:
                con.close()
        self.read_waiting()
        return out

    reader_state: Dict[str, Any] = {"busy": False, "last_problem": None}

    def read_waiting(self) -> int:
        """Read waiting entries in the background, one at a time."""
        if not hasattr(self, "_read_lock"):
            self._read_lock = threading.Lock()
        con = self._con()
        try:
            n = len(_journal.waiting(con))
            not_set_up = n and _journal.ai_state(con) == "not_set_up"
        finally:
            con.close()
        if not_set_up:                       # nothing to read with yet: entries wait, quietly, with no error
            self.reader_state = {"busy": False, "last_problem": None}
            return n
        if n == 0 or self._read_lock.locked():
            return n

        def run() -> None:
            with self._read_lock:
                self.reader_state = {"busy": True, "last_problem": None}
                con = self._con()
                try:
                    for uid in _journal.waiting(con):
                        if self.stopping.is_set():   # the farm is closing: the rest are read next time
                            break
                        try:
                            _journal.read_entry(con, uid)
                        except _journal.ReaderUnavailable as ex:
                            self.reader_state = {"busy": True, "last_problem": str(ex)}
                            break  # offline or not signed in: the rest wait too
                        except Exception as ex:  # keep the words; mark this one and go on
                            con.execute("UPDATE journal SET status='failed', error=? WHERE uid=?", (str(ex)[:300], uid))
                            con.commit()
                finally:
                    con.close()
                    self.reader_state = dict(self.reader_state, busy=False)

        self._watch(run)
        return n

    def journal_answer(self, body: Dict[str, Any], device: str) -> Dict[str, Any]:
        item = str(body.get("item") or "")
        if not UID_RE.match(item):
            raise SyncError("bad item")
        with self.lock:
            con = self._con()
            try:
                plants = body.get("plants")
                if plants is not None and not (isinstance(plants, list) and all(UID_RE.match(str(p)) for p in plants)):
                    raise SyncError("bad plant list")
                return _journal.answer(con, item, str(body.get("option") or ""), device, plants)
            except ValueError as ex:
                raise SyncError(str(ex))
            finally:
                con.close()

    def ai_settings(self, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Settings › AI: the farm's switch, the key's state (never the key) and the models chosen."""
        con = self._con()
        try:
            if body is not None and "on" in body:
                _ai.set_on(con, bool(body["on"]))
            return {"on": _ai.on(con), "key": _ai.key_state(), "model": _journal.get_model(con),
                    "local_model": _journal.get_local_model(con), "journal_ai": _journal.ai_reads(con),
                    "local_models": _journal.local_models(), "claude_model": _journal.claude_model(con),
                    "models": [{"id": k, "title": v} for k, v in _journal.MODELS.items()]}
        finally:
            con.close()

    def journal_model(self, body: Dict[str, Any]) -> Dict[str, Any]:
        con = self._con()
        try:
            if "model" in body:
                _journal.set_model(con, str(body.get("model") or ""))
            if "ai" in body:
                _journal.set_ai_reads(con, bool(body["ai"]))
            if "local_model" in body:
                _journal.set_local_model(con, str(body.get("local_model") or ""))
            return {"model": _journal.get_model(con), "local_model": _journal.get_local_model(con),
                    "ai": _journal.ai_reads(con)}
        except ValueError as ex:
            raise SyncError(str(ex))
        finally:
            con.close()

    # ------------------------------------------------------------ sources
    def sources(self, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with self.lock:
            con = self._con()
            try:
                return _sight.save_settings(con, body) if body is not None else _sight.settings(con)
            except ValueError as ex:
                raise SyncError(str(ex))
            finally:
                con.close()

    def source_sync(self, which: str) -> Dict[str, Any]:
        fn = {"inaturalist": _sight.inat_sync, "hearthewild": _sight.htw_sync, "station": _station.pull,
              "birdnet-go": lambda c: _birds.sync(c, "go"), "birdnet-pi": lambda c: _birds.sync(c, "pi")}.get(which)
        if not fn:
            raise SyncError("unknown source")
        con = _LockWhileWriting(self._con(), self.lock)
        try:
            return fn(con)
        except ValueError as ex:
            raise SyncError(str(ex))
        except OSError as ex:
            raise SyncError("couldn't reach %s: %s" % (which, getattr(ex, "reason", ex)))
        finally:
            con.close()

    def watch_inat(self) -> None:
        """Fetch new iNaturalist sightings by themselves: a quick check every 30 minutes (only what changed), a full
        one with the project's totals once a day."""
        def loop() -> None:
            import time
            if self.stopping.wait(20):   # the farm is closing
                return
            while not self.stopping.is_set():
                con = self._con()
                try:
                    what = _sight.inat_due(con)
                finally:
                    con.close()
                if what:
                    try:
                        con = _LockWhileWriting(self._con(), self.lock)
                        try:
                            r = _sight.inat_sync(con, quick=what == "quick")
                        finally:
                            con.close()
                        if r.get("added") or what == "full":
                            print("inaturalist %s: %s" % (what, r))
                    except Exception as ex:  # offline: try again next time
                        print("inaturalist: %s" % ex)
                if self.stopping.wait(1800):   # the farm is closing
                    return
        self._watch(loop)

    def watch_station(self) -> None:
        """Every few minutes, copy new readings from the farm's weather station (if one is set up)."""
        def loop() -> None:
            import time
            while not self.stopping.is_set():
                con = self._con()
                try:
                    ready = bool(json.loads(_station._meta(con, "station") or "{}").get("host"))
                finally:
                    con.close()
                if ready:
                    try:
                        r = self.source_sync("station")
                        if r.get("added"):
                            print("station: %d new readings" % r["added"])
                    except SyncError as ex:
                        print("station: %s" % ex)
                if self.stopping.wait(_station.POLL_S):   # the farm is closing
                    return
        self._watch(loop)

    def watch_models(self) -> None:
        """Once a day: look for newer versions of the computer models, and fetch them if the farm chose that."""
        def loop() -> None:
            if self.stopping.wait(120):      # let the farm open first
                return
            while not self.stopping.is_set():
                try:
                    _offline_ai.daily(self._con)
                except Exception as ex:  # never stops the engine; tried again tomorrow
                    print("offline AI updates: %s" % ex)
                if self.stopping.wait(6 * 3600):
                    return
        self._watch(loop)

    def watch_controls(self) -> None:
        """Every 15 seconds: switch off the valves, motors and lights whose time is up, and start the watering
        schedules that are due (controls.tick)."""
        def loop() -> None:
            while not self.stopping.wait(15):
                try:
                    con = self._con()
                    try:
                        b = _controls.broker(con)
                        if b:     # straight to an MQTT broker: keep connected, keep the linked sensors' readings
                            _mqtt.HUB.keep(*b, start=self._watch, stopping=self.stopping)
                            with self.lock:
                                _mqtt.save_readings(con, _controls._meta(con, "control_links", {}))
                        elif _mqtt.HUB.key:
                            _mqtt.HUB.stop()
                        if con.execute("SELECT 1 FROM farm_meta WHERE (key='control_timers' AND value!='{}') "
                                       "OR (key='control_schedules' AND value!='[]')").fetchone():
                            with self.lock:
                                _controls.tick(con)
                    finally:
                        con.close()
                except Exception as ex:  # never stops the engine; tried again in 15 seconds
                    print("switches: %s" % ex)
        self._watch(loop)

    def watch_birds(self) -> None:
        """Keep the birds up to date by themselves: the farm's recorders every 10 minutes, Hear The Wild every hour."""
        def loop() -> None:
            import time
            n = 0
            while not self.stopping.is_set():
                con = self._con()
                try:
                    which = _birds.ready(con)
                finally:
                    con.close()
                for w in which:
                    if w == "htw" and n % 6:
                        continue
                    try:
                        con = _LockWhileWriting(self._con(), self.lock)
                        try:
                            r = _birds.sync(con, w)
                        finally:
                            con.close()
                        print("birds %s: %s" % (w, r))
                    except Exception as ex:  # keep trying next time; the problem is shown in the app
                        print("birds %s: %s" % (w, ex))
                n += 1
                if self.stopping.wait(600):   # the farm is closing
                    return
        self._watch(loop)

    def watch_backup(self) -> None:
        """Make the automatic backup when it is due (checked every 20 minutes); outside the farm's lock, since
        SQLite's backup copy is consistent on its own."""
        def loop() -> None:
            import time
            while not self.stopping.is_set():
                try:
                    if self.read(lambda c: _backup.due(c, self.farm_path)):
                        out = _backup.run(self.farm_path)
                        print("backup: %s (%.1f MB)" % (out["file"], out["bytes"] / 1e6))
                except Exception as ex:  # kept in the status for Settings; keep trying
                    print("backup: %s" % ex)
                if self.stopping.wait(1200):   # the farm is closing
                    return
        self._watch(loop)

    def backup_now(self) -> Dict[str, Any]:
        def go() -> None:
            try:
                _backup.run(self.farm_path)
            except Exception as ex:  # noqa: BLE001 - the status says what went wrong
                print("backup: %s" % ex)
        self._watch(go)
        return {"started": True}

    def watch_mail(self) -> None:
        """Send the farmer's email alerts that are due, every 15 minutes (only when they are turned on)."""
        def loop() -> None:
            import time
            while not self.stopping.is_set():
                try:
                    with self.lock:
                        con = self._con()
                        try:
                            try:
                                new = _inspection.watch(con)
                                if new:
                                    print("inspection: %s" % ", ".join("%s (%s)" % (a["title"], a["level"]) for a in new))
                            except Exception as ex:  # noqa: BLE001 - never stop the mail watcher
                                print("inspection: %s" % ex)
                            sent = _mail.run(con)
                            look = _guidelines.due(con)
                        finally:
                            con.close()
                    if look:   # the weekly look at the organic standards (slow; outside the lock; the farm file is
                        # open only to read the last look and to save this one, not during the downloads)
                        print("guidelines: %s" % _guidelines.check(self._con, self.media_dir,
                                                                   stop=self.stopping.is_set)["found"])
                    if sent:
                        print("mail sent: %s" % ", ".join(sent))
                except Exception as ex:  # shown in Settings next time; keep trying
                    print("mail: %s" % ex)
                if self.stopping.wait(900):   # the farm is closing
                    return
        self._watch(loop)

    def write(self, fn, *a) -> Any:
        with self.lock:
            con = self._con()
            try:
                return fn(con, *a)
            finally:
                con.close()

    def plan_draft(self, body: Dict[str, Any]) -> Dict[str, Any]:
        """Slow (a minute or two): the model is asked without holding the lock; the answer is stored after."""
        goals = [str(g) for g in (body.get("goals") or [])][:10]
        use = str(body.get("use") or "auto")
        if use not in ("auto", "claude", "local"):
            raise SyncError("use is auto, claude or local")
        con = self._con()
        try:
            return _planner.draft(con, goals, str(body.get("note") or ""), use=use)
        except _journal.ReaderUnavailable as ex:
            raise SyncError(str(ex))
        except ValueError as ex:
            raise SyncError(str(ex))
        finally:
            con.close()

    def plan_talk(self, plan_uid: str, body: Dict[str, Any]) -> Dict[str, Any]:
        """One turn of talking a plan over: the planner is asked without the lock; the answer is kept under it."""
        use = str(body.get("use") or "auto")
        if use not in ("auto", "claude", "local"):
            raise SyncError("use is auto, claude or local")
        text = str(body.get("text") or "")
        try:
            system, user, where = self.read(_planner.refine_question, plan_uid, text)
            con = self._con()
            try:
                ask = _planner._choose(con, use)
                out, by = ask(system, user, _planner.REFINE_SCHEMA)
            finally:
                con.close()
            return self.write(_planner.refine_store, plan_uid, text, out, by, where)
        except (_journal.ReaderUnavailable, ValueError) as ex:
            raise SyncError(str(ex))

    def story_write(self, body: Dict[str, Any]) -> Dict[str, Any]:
        """Slow, like a plan: the writer is asked without holding the lock."""
        use = str(body.get("use") or "auto")
        if use not in ("auto", "claude", "local", "plain"):
            raise SyncError("use is auto, claude, local or plain")
        con = self._con()
        try:
            return _story.write(con, use)
        except (_journal.ReaderUnavailable, ValueError) as ex:
            raise SyncError(str(ex))
        finally:
            con.close()

    # ------------------------------------------------------------ water
    def land(self) -> Optional["_terrain.Land"]:
        """The land's shape, worked out once in the background (the first time it fetches the elevation tiles)."""
        st = getattr(self, "_land_state", None)
        if st and st.get("land"):
            return st["land"]
        if st and st.get("busy"):
            return None
        self._land_state = {"busy": True, "problem": None}
        def run() -> None:
            try:
                bbox, _ = self.read(_water.footprint)
                if not bbox:
                    raise ValueError("map the farm's plots first, so the land around them can be looked up")
                g = _terrain.load_grid((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2, os.path.join(self.media_dir, "water"))
                self._land_state = {"busy": False, "problem": None, "land": _terrain.Land(g)}
            except Exception as ex:  # noqa: BLE001 - offline, or no plots mapped
                self._land_state = {"busy": False, "problem": str(ex)}
        self._watch(run)
        return None

    def land_state(self) -> Dict[str, Any]:
        st = getattr(self, "_land_state", None) or {}
        return {"ready": bool(st.get("land")), "busy": bool(st.get("busy")), "problem": st.get("problem")}

    def water(self) -> Dict[str, Any]:
        out = self.write(_water.summary)
        L = self.land()
        out["terrain"] = self.land_state()
        if L:
            bbox, inside = self.read(_water.footprint)
            onto = L.drains_onto(inside, bbox) if bbox else None
            ro_mm, rain_mm = self.read(_water.runoff_year_mm, 79)
            if onto:
                onto["runoff_m3"] = round(onto["ha"] * 10 * ro_mm)
            out["terrain"].update({"onto": onto, "runoff_mm": round(ro_mm), "rain_mm": round(rain_mm)})
            for w in out["works"]:
                if w["kind"] in ("pond", "check_dam", "bund", "pit") and w["geometry"]:
                    lon, lat = _centre(w["geometry"])
                    try:
                        c = L.catchment(lon, lat)
                    except ValueError:
                        continue
                    w["catchment_ha"] = c["ha"]
                    w["inflow_m3"] = round(c["ha"] * 10 * ro_mm)
                    w["elev_m"] = c["elev_m"]
                    if w["capacity_l"]:
                        w["fills"] = round(c["ha"] * 10 * ro_mm * 1000 / w["capacity_l"], 1)
        return out

    def terrain(self, every: float) -> Dict[str, Any]:
        L = self.land()
        if not L:
            return {"terrain": self.land_state()}
        bbox, _ = self.read(_water.footprint)
        return {"terrain": self.land_state(), "bbox": bbox, "contours": L.contours(bbox, every), "streams": L.streams(bbox),
                "attribution": _terrain.ATTRIBUTION}

    # ------------------------------------------------------------ satellite
    def _sat_dir(self) -> str:
        return os.path.join(self.media_dir, "satellite")

    def satellite_state(self) -> Dict[str, Any]:
        st = getattr(self, "_sat_state", None) or {}
        return {"busy": bool(st.get("busy")), "step": st.get("step"), "problem": st.get("problem"), "last": st.get("last")}

    def satellite_update(self) -> Dict[str, Any]:
        """Fetch any pictures not yet kept, in the background (the first time takes a while: about 50 scenes)."""
        st = getattr(self, "_sat_state", None) or {}
        if st.get("busy"):
            return self.satellite_state()
        self._sat_state = {"busy": True, "step": "Starting", "problem": None}
        def run() -> None:
            def step(t: str) -> None:
                self._sat_state["step"] = t
            try:
                rings = self.read(_sat.outline)
                r = _sat.update(rings, self._sat_dir(), progress=step)
                self._sat_state = {"busy": False, "step": None, "problem": None, "last": r}
                print("satellite: %s" % r)
            except Exception as ex:  # noqa: BLE001 - offline, or nothing mapped; shown in the app
                self._sat_state = {"busy": False, "step": None, "problem": str(ex)}
                print("satellite: %s" % ex)
        self._watch(run)
        return self.satellite_state()

    def satellite(self) -> Dict[str, Any]:
        out = _sat.summary(self._sat_dir())
        out["state"] = self.satellite_state()
        return out

    def watch_satellite(self) -> None:
        """Once the pictures have been started, look for new ones every week, so a picture a month is kept for good."""
        def loop() -> None:
            import time
            if self.stopping.wait(300):   # the farm is closing
                return
            while not self.stopping.is_set():
                if os.path.exists(os.path.join(self._sat_dir(), "index.json")):
                    self.satellite_update()
                if self.stopping.wait(7 * 86400):   # the farm is closing
                    return
        self._watch(loop)

    def read(self, fn, *a) -> Any:
        con = self._con()
        try:
            return fn(con, *a)
        finally:
            con.close()

    def _version(self) -> Tuple[Any, ...]:
        """Changes whenever the farm file does (a save, a sync, an import), and each new day."""
        out: List[Any] = [_dt.date.today().isoformat()]
        for p in (self.farm_path, self.farm_path + "-wal"):
            try:
                st = os.stat(p)
                out += [st.st_mtime_ns, st.st_size]
            except OSError:
                out += [None, None]
        return tuple(out)

    def kept(self, fn, *a) -> Any:
        """read(), but the answer is kept until the farm file changes (or the day does). For the heavy pages that
        only read: the nature score, the web of life, a period's figures. Opening Home again is then instant, and on a
        server reached over the internet the browser's few connections are not held up by sums already done."""
        key = (fn.__module__, fn.__name__, a)
        ver = self._version()
        with self._kept_lock:
            hit = self._kept.get(key)
            if hit and hit[0] == ver:
                return hit[1]
        val = self.read(fn, *a)
        if self._version() == ver:       # nothing was saved while it was being worked out
            with self._kept_lock:
                self._kept[key] = (ver, val)
                while len(self._kept) > 64:
                    self._kept.pop(next(iter(self._kept)))
        return val

    # ------------------------------------------------------------ merge
    def _subject(self, con: sqlite3.Connection, label: Optional[str]) -> Tuple[str, Optional[str]]:
        if not label:
            return "farm", None
        lab = label.strip().lower()
        # "Silver Oak #14" (or "silver oak 14", as older phones send it) is that oak; "Silver Oak" alone, the newest.
        r = con.execute("SELECT uid FROM plantings WHERE deleted_at IS NULL AND (lower(label)=? "
                        "OR lower(label || ' #' || number)=? OR lower(label || ' ' || number)=?) "
                        "ORDER BY lower(label)<>? DESC, status='alive' DESC, fid DESC LIMIT 1",
                        (lab, lab, lab, lab)).fetchone()
        if r:
            return "planting", r[0]
        r = con.execute("SELECT uid FROM areas WHERE lower(name)=? AND deleted_at IS NULL LIMIT 1", (lab,)).fetchone()
        if r:
            return "area", r[0]
        r = con.execute("SELECT uid FROM spots WHERE lower(name)=? AND deleted_at IS NULL LIMIT 1", (lab,)).fetchone()
        if r:
            return "spot", r[0]
        return "farm", None

    def merge_events(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        device = str(payload.get("device_uid") or "phone")[:64]
        events = payload.get("events")
        if not isinstance(events, list):
            raise SyncError("events must be a list")
        accepted: List[str] = []
        need_media: List[str] = []
        now = _now()
        with self.lock:
            con = self._con()
            try:
                for e in events:
                    uid = str(e.get("uid", ""))
                    if not UID_RE.match(uid):
                        raise SyncError("bad event uid")
                    kind = str(e.get("kind", "note"))
                    if kind not in KINDS:
                        kind = "note"
                    at = str(e.get("at") or now)[:40]
                    label = (e.get("subject_label") or None)
                    label = str(label)[:200] if label else None
                    notes = e.get("notes")
                    notes = str(notes)[:10000] if notes else None
                    lat, lon = e.get("lat"), e.get("lon")
                    geom = None
                    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and -90 <= lat <= 90 and -180 <= lon <= 180:
                        geom = _point(lon, lat)
                    exists = con.execute("SELECT 1 FROM events WHERE uid=?", (uid,)).fetchone()
                    if not exists:
                        stype, suid = self._subject(con, label)
                        given = str(e.get("subject_uid") or "")
                        if UID_RE.match(given) and con.execute(
                                "SELECT 1 FROM plantings WHERE uid=? AND deleted_at IS NULL", (given,)).fetchone():
                            stype, suid = "planting", given
                        attrs = {"subject_label": label} if label else {}
                        nickname = _names.clean(e.get("name")) if kind == "named" else None
                        if kind == "named" and not (nickname and stype == "planting"):
                            raise SyncError("a name needs a plant and some text")
                        if nickname:
                            attrs["name"] = nickname
                        if kind == "measured":
                            # a plant's height, in metres; every one is kept, so its growth can be drawn over time
                            try:
                                attrs["height_m"] = _plants.height(e.get("height_m"))
                            except ValueError as ex:
                                raise SyncError(str(ex))
                            if e.get("health") in _plants.HEALTH:  # how it looked then (QGIS kept the same field)
                                attrs["health_status"] = e["health"]
                        if isinstance(e.get("accuracy_m"), (int, float)):
                            attrs["gps_accuracy_m"] = round(float(e["accuracy_m"]), 1)
                        con.execute(
                            "INSERT INTO events (uid, created_at, updated_at, device_uid, at, kind, subject_type, "
                            "subject_uid, notes, origin, attrs, geom) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (uid, now, now, device, at, kind, stype, suid, notes, "manual",
                             json.dumps(attrs, ensure_ascii=False), geom))
                        if kind == "died" and stype == "planting":
                            con.execute(
                                "UPDATE plantings SET status='dead', ended_on=?, end_reason=COALESCE(?, end_reason), "
                                "updated_at=?, device_uid=? WHERE uid=? AND status='alive'",
                                (at[:10], notes, now, device, suid))
                        if nickname:
                            con.execute("UPDATE plantings SET nickname=?, updated_at=?, device_uid=? WHERE uid=?",
                                        (nickname, now, device, suid))
                    for m in e.get("media") or []:
                        muid = str(m.get("uid", ""))
                        ext = str(m.get("ext", "")).lower().lstrip(".")
                        if not UID_RE.match(muid) or ext not in MEDIA_EXT:
                            raise SyncError("bad media entry")
                        path = "%s/%s.%s" % (os.path.basename(self.media_dir), muid, ext)
                        row = con.execute("SELECT sha256 FROM media WHERE uid=?", (muid,)).fetchone()
                        if not row:
                            con.execute(
                                "INSERT INTO media (uid, created_at, updated_at, device_uid, event_uid, kind, path, taken_at) "
                                "VALUES (?,?,?,?,?,?,?,?)",
                                (muid, now, now, device, uid, MEDIA_EXT[ext], path, at))
                        if not row or not row["sha256"]:
                            need_media.append("%s.%s" % (muid, ext))
                    accepted.append(uid)
                con.commit()
            finally:
                con.close()
        return {"accepted": accepted, "need_media": need_media}

    def put_media(self, name: str, data: bytes) -> Dict[str, Any]:
        m = re.match(r"^([A-Za-z0-9-]{8,64})\.([a-z0-9]{2,5})$", name)
        if not m or m.group(2) not in MEDIA_EXT:
            raise SyncError("bad media name")
        muid = m.group(1)
        with self.lock:
            con = self._con()
            try:
                row = con.execute("SELECT path FROM media WHERE uid=?", (muid,)).fetchone()
                if not row:
                    raise SyncError("unknown media; send its event first")
                os.makedirs(self.media_dir, exist_ok=True)
                dest = os.path.join(self.media_dir, name)
                tmp = dest + ".part"
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, dest)
                sha = hashlib.sha256(data).hexdigest()
                con.execute("UPDATE media SET sha256=?, updated_at=? WHERE uid=?", (sha, _now(), muid))
                con.commit()
                return {"stored": name, "sha256": sha}
            finally:
                con.close()


MAX_WRONG_CODES = 20
BIG_BODY = 16 * 1024 * 1024


def make_server(farm_path: str, code: str, host: str = "0.0.0.0", port: int = 8787,
                remote: bool = False, copy: bool = False) -> ThreadingHTTPServer:
    """remote=True: the farm is served from a server (a cloud VM, a box in a cupboard) behind a private network and
    a proxy, never from the farmer's own computer. Every request may then look like it comes from 127.0.0.1, so
    nothing counts as "this computer": the vault is refused, and the list of changes and undo answer only a computer
    (the farm's computer code), never a phone.
    The jobs that need the farm's own network or a computer's power (the weather station over SSH, satellite
    pictures, the computer's backups, email with the password sealed on the computer) don't run; they catch up when the
    farm is back on the farmer's computer.

    copy=True: an engine on a computer's copy of a farm whose home is a server (homecopy.py, docs/SELF-HOSTING.md).
    No background jobs run on it: they run where the farm lives."""
    sync = FarmSync(farm_path)
    ccode = "" if copy else _hc.computer_code(farm_path)
    fails: "collections.deque[float]" = collections.deque()   # when wrong codes came, for the lock-out (_authed)
    fails_mu = threading.Lock()
    big = threading.BoundedSemaphore(1)                         # one big upload in memory at a time (_body)   # the farm-moving routes take only this (homecopy.py)
    sync.server_copy = _hc.ServerCopy(farm_path)   # the pieces other computers copy the farm from
    if not copy:
        sync.read_waiting()  # entries written while the reader was away
    if not remote and not copy:
        sync.watch_station()
        _hc.watch_old_server(sync)   # after a takeover: the old server steps down once it answers
    if not copy:
        sync.watch_birds()
        sync.watch_daybook()
    if not remote and not copy:
        sync.watch_mail()
        sync.watch_backup()
    if not copy:
        sync.watch_inat()
        sync.watch_models()
        sync.watch_controls()
    if not remote and not copy:
        sync.watch_satellite()

    class Handler(BaseHTTPRequestHandler):
        server_version = "FarmStoriesSync/0.1"
        # a connection that sends nothing for a minute is closed: idle ones held open (by anyone on the network,
        # with or without the code) can't use up the engine's connections. A slow upload still goes, while it moves.
        timeout = 60

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet, but keep a short trail
            print("%s %s" % (self.address_string(), fmt % args))

        def _cors(self) -> None:
            origin = self.headers.get("Origin", "")
            if origin in DESKTOP_ORIGINS:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Expose-Headers", "X-Change, X-Change-Label, ETag")

        def _send(self, status: int, body: Dict[str, Any]) -> None:
            rid = getattr(self, "outbox_id", None)
            if rid:   # a computer's outbox: the same request sent again gets this answer
                self.outbox_id = None
                try:
                    _hc.remember(sync.farm_path, rid, status, body)
                except sqlite3.Error:
                    pass
            if status < 400 and getattr(self, "role", None) == "worker" and self.path.split("?")[0] == "/work/places":
                body = _roles.strip_places(body)
            data = json.dumps(body, ensure_ascii=False).encode()
            done = None
            try:
                done = sync.finish_change() if status < 400 else None
            except sqlite3.Error:
                done = None  # the save itself went through; only its undo entry is missing
            self.send_response(status)
            self._cors()
            if done:
                self.send_header("X-Change", str(done["id"]))
                self.send_header("X-Change-Label", quote(done["label"]))
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _here(self) -> bool:
            """The vault answers only this computer, never a phone or another machine on the network. A remote
            server has no "this computer": behind its proxy every request would look local."""
            return not remote and self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

        def _vault_dir(self) -> Optional[str]:
            return sync.vault_dir if self._here() else None

        def _farm_computer(self) -> bool:
            """This computer, or (on a server) one of the farm's computers, by its computer code. Never a phone."""
            return self._here() or (remote and self.is_computer)

        def _role(self) -> str:
            """This request's role (roles.py): the farm's own computers are the owner's; a device by its id."""
            r = getattr(self, "role", None)
            if r is None:
                phone = str(self.headers.get("X-Device-Kind") or "") == "phone"
                if self.is_computer or (self._here() and not phone):
                    r = "owner"
                else:
                    r = _roles.role_of(sync.farm_path, str(self.headers.get("X-Device") or ""))
                self.role = r
            return r

        def _gate(self, method: str) -> bool:
            """False (answered 403) when this device's role may not do this: a worker's phone is never sent money."""
            if self._role() != "worker":
                return True
            url = urlsplit(self.path)
            ok = _roles.worker_may(method, url.path)
            if ok and method == "GET" and url.path == "/series/data":
                try:
                    ok = not sync.read(_roles.money_series, _series.parse_q(url.query))
                except ValueError:
                    ok = True   # a malformed question is answered (refused) by the series route itself
            if not ok:
                self._send(403, {"error": _roles.REFUSED, "role": "worker"})
            return ok

        def _send_kept(self, make: Callable[[], Dict[str, Any]]) -> None:
            """A big answer that a phone keeps: nothing travels when it is the same as the one the phone has (304 for its
            ETag), and it travels gzipped when the asker takes that."""
            # the tag is the answer's own fingerprint: exact, whatever changed the farm (a phone, the server's jobs)
            data = json.dumps(make(), ensure_ascii=False).encode()
            tag = '"%s"' % hashlib.sha1(data).hexdigest()[:24]
            if self.headers.get("If-None-Match") == tag:
                self.send_response(304)
                self._cors()
                self.send_header("ETag", tag)
                self.end_headers()
                return
            zipped = "gzip" in (self.headers.get("Accept-Encoding") or "") and len(data) > 1024
            if zipped:
                data = gzip.compress(data, 6)
            self.send_response(200)
            self._cors()
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if zipped:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_bytes(self, data: bytes, ctype: str) -> None:
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _send_file(self, path: str, ctype: str) -> None:
            size = os.path.getsize(path)
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "private, max-age=86400")
            self.end_headers()
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(1 << 20)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._cors()
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Farm-Code, X-Device, X-Device-Name, X-Device-Kind, X-App-Version, X-Waiting, X-Base-Rev, If-None-Match")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _station_ok(self) -> bool:
            """The station's uploader: its own key, which can send weather readings and nothing else. Wrong keys count
            with wrong pairing codes for the minute's lock-out."""
            now = time.time()
            with fails_mu:
                while fails and fails[0] < now - 60:
                    fails.popleft()
                locked = len(fails) >= MAX_WRONG_CODES
            if locked:
                self._send(429, {"error": "Too many wrong keys just now. Try again in a minute."})
                return False
            if copy:
                self._send(409, {"error": "This is a computer's copy of a farm that lives on a server: send the "
                                          "station's readings to the server."})
                return False
            auth = self.headers.get("Authorization", "")
            key = auth[7:].strip() if auth.startswith("Bearer ") else ""
            if key and sync.read(lambda con: _station.upload_key_ok(con, key)):
                return True
            if key:
                with fails_mu:
                    fails.append(now)
                time.sleep(0.5)
            self._send(401, {"error": "The farm doesn't know this station key. Make a new one on the farm's computer: "
                                      "Weather › Station and forecast › Let the station send its readings."})
            return False

        def _authed(self) -> bool:
            # Wrong codes: each waits half a second, and after 20 in a minute every code is refused for that minute,
            # the right one too (else guessing would go on, just slower). Counted for the whole farm, not per address:
            # behind a server's proxy every request has the same address.
            now = time.time()
            with fails_mu:
                while fails and fails[0] < now - 60:
                    fails.popleft()
                locked = len(fails) >= MAX_WRONG_CODES
            if locked:
                self._send(429, {"error": "Too many wrong pairing codes just now. Wait a minute and try again."})
                return False
            given = self.headers.get("X-Farm-Code", "").encode()
            self.is_computer = bool(ccode) and hmac.compare_digest(given, ccode.encode())
            if self.is_computer or hmac.compare_digest(given, code.encode()):
                try:  # the "Where is my farm" list: which phones and computers have synced, and where
                    h = self.headers
                    sync.quiet_write(lambda: _devices.seen(
                        sync.farm_path, str(h.get("X-Device") or ""), "server" if remote else "computer",
                        unquote(str(h.get("X-Device-Name") or "")) or None, h.get("X-Device-Kind"), h.get("X-App-Version"),
                        h.get("X-Waiting"), synced=self.path.split("?")[0] == "/sync/plants"))
                except Exception:  # noqa: BLE001 - never stops a request
                    pass
                return True
            if given:
                with fails_mu:
                    fails.append(now)
                time.sleep(0.5)
            self._send(401, {"error": "pairing code needed"})
            return False

        def _body(self, limit: int) -> Optional[bytes]:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > limit:
                self._send(413 if n > limit else 400, {"error": "body missing or too large"})
                return None
            if n > BIG_BODY and not getattr(self, "_big", False):
                # a big photo or video is held in memory while it is saved: one at a time, so a few at once can't
                # take more memory than a small server has (let go when the request is answered)
                big.acquire()
                self._big = True
            return self.rfile.read(n)

        def parse_request(self) -> bool:
            ok = super().parse_request()
            # a computer's copy and the server make the same ids for the same queued change (ids.py)
            _ids.set_seed(self.headers.get("X-Id-Seed") if ok else None)
            return ok

        def handle_one_request(self) -> None:
            try:
                super().handle_one_request()
            finally:
                _ids.set_seed(None)
                if getattr(self, "_big", False):
                    self._big = False
                    big.release()

        def do_GET(self) -> None:
            if self.path == "/sync/hello":
                return self._send(200, {"app": "Farm Stories", "farm": sync.farm_name(), "engine": _version, "same_ids": 1})
            if _whatsapp.handle_open_get(sync, self):   # Meta's webhook check: its verify token, not a pairing code
                return
            if self.path == "/station/upload/state":
                if self._station_ok():
                    self._send(200, sync.read(_station.upload_state))
                return
            if not self._authed() or not self._gate("GET"):
                return
            url = urlsplit(self.path)
            if not copy and _hc.handle_get(sync, self, remote):   # the farm's home, and copies of it
                return
            if _controls.handle_get(sync, self, url.path):   # valves, motors and lights through Home Assistant
                return
            if _series.handle_get(sync, self, url) or _boards.handle_get(sync, self, url.path):   # dashboards, reports
                return
            if _talk.handle_get(sync, self, url.path) or _whatsapp.handle_get(sync, self, url.path):   # the farm assistant
                return
            if url.path == "/sync/computer-code":   # for Settings on this computer's own screen only
                if not self._here() or copy:
                    return self._send(403, {"error": "only on the farm's own computer"})
                return self._send(200, {"computer_code": ccode})
            if url.path == "/sync/status":  # where the farm is, its last backup, and the devices that have synced
                con = sqlite3.connect(sync.farm_path, timeout=30)
                try:
                    st = _devices.status(con, sync.farm_path, remote or copy)
                    st["roles"] = _roles.get(con)          # who may see what (roles.py)
                    st["my_role"] = self._role()
                    return self._send(200, st)
                finally:
                    con.close()
            if url.path == "/sync/role":   # a phone asks what it may see
                return self._send(200, {"role": self._role()})
            if url.path == "/changes":  # Recent changes, for undo (this computer, or a computer using the server)
                if not self._here() and not (remote and self.is_computer):
                    return self._send(403, {"error": "only on the farm's own computer"})
                n = (parse_qs(url.query).get("limit") or ["60"])[0]
                return self._send(200, sync.changes(int(n) if n.isdigit() else 60))
            if url.path == "/sync/stamp":
                return self._send(200, {"stamp": sync.stamp()})
            if url.path == "/sync/plants":
                return self._send_kept(lambda: {"plants": sync.plants()})
            if url.path == "/sync/names":
                q = parse_qs(url.query)
                try:
                    shuffle = int((q.get("shuffle") or ["0"])[0]) % 1000
                    theme = (q.get("theme") or [""])[0] or None
                    if theme and theme not in {t["id"] for t in _names.themes()}:
                        raise SyncError("unknown theme")
                    ideas = sync.name_ideas((q.get("planting") or [""])[0], shuffle=shuffle, theme=theme)
                except (SyncError, ValueError) as ex:
                    return self._send(400, {"error": str(ex)})
                return self._send(200, {"ideas": ideas, "themes": _names.themes()})
            if url.path == "/journal":
                try:
                    return self._send(200, sync.journal({k: v[0] for k, v in parse_qs(url.query).items()}))
                except (SyncError, ValueError) as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/journal/([0-9a-zA-Z-]{8,64})/versions", url.path)
            if m:
                try:
                    return self._send(200, {"versions": sync.read(_journal.versions, m.group(1))})
                except KeyError:
                    return self._send(404, {"error": "no such entry"})
            if url.path == "/sources":
                return self._send(200, sync.sources())
            if url.path == "/farm/inaturalist/feed":
                n = (parse_qs(url.query).get("limit") or ["30"])[0]
                return self._send(200, sync.read(_sight.inat_feed, int(n) if n.isdigit() else 30))
            if url.path == "/farm/inaturalist":
                return self._send(200, sync.read(_sight.inat_stats))
            if url.path == "/farm/kind/htw":
                bid = (parse_qs(url.query).get("bid") or [""])[0][:12]
                try:
                    return self._send(200, sync.read(_sight.htw_card, bid))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
                except PermissionError as ex:
                    return self._send(403, {"error": str(ex)})
                except urllib.error.HTTPError as ex:
                    if ex.code in (404, 422):
                        return self._send(404, {"error": "Hear The Wild has no page for this bird on your farm"})
                    return self._send(502, {"error": "Hear The Wild didn't answer; try again when online"})
                except Exception:  # noqa: BLE001 - offline, or Hear The Wild is down
                    return self._send(502, {"error": "Hear The Wild didn't answer; try again when online"})
            if url.path == "/docs":
                q = parse_qs(url.query)
                return self._send(200, sync.read(_docs.listing, (q.get("kind") or [""])[0], (q.get("cert") or [""])[0],
                                                 self._vault_dir()))
            if url.path == "/vault":
                return self._send(200, sync.read(_vault.status, sync.vault_dir))
            if url.path == "/tasks":
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                return self._send(200, sync.write(_tasks.listing, q.get("from"), q.get("to"), q.get("list", ""), q.get("done") == "1"))
            if url.path == "/tasks/suggested":
                return self._send(200, {"suggestions": sync.read(_tasks.suggestions)})
            if url.path == "/tasks/parse":
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                return self._send(200, _tasks.parse(q.get("text", "")))
            if url.path == "/certs/plan":
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                try:
                    return self._send(200, sync.write(_certplan.plan, q.get("cert", ""), q.get("key", "")))
                except KeyError:
                    return self._send(404, {"error": "no such certification step"})
            if url.path == "/solar":
                return self._send(200, sync.write(_solar.summary))
            if url.path == "/solar/day":
                try:
                    d = (parse_qs(url.query).get("d") or [""])[0]
                    return self._send(200, sync.write(_solar.day, d))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if url.path == "/farm/satellite":
                return self._send(200, sync.satellite())
            m = re.fullmatch(r"/farm/satellite/img/((?:picture|greenness)-\d{4}-\d{2}-\d{2}\.png)", url.path)
            if m:
                f = os.path.join(sync._sat_dir(), m.group(1))
                if not os.path.exists(f):
                    return self._send(404, {"error": "no such picture"})
                return self._send_file(f, "image/png")
            if url.path == "/water":
                return self._send(200, sync.water())
            if url.path in ("/water/terrain", "/water/level", "/water/catchment"):
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                if url.path == "/water/terrain":
                    try:
                        every = min(20.0, max(1.0, float(q.get("every") or 2)))
                    except ValueError:
                        every = 2.0
                    r = sync.terrain(every)
                    return self._send(200 if r.get("contours") else 202, r)
                L = sync.land()
                if not L:
                    return self._send(202, {"terrain": sync.land_state()})
                try:
                    lon, lat = float(q["lon"]), float(q["lat"])
                    if url.path == "/water/level":
                        return self._send(200, L.level_line(lon, lat, min(300.0, max(4.0, float(q.get("length") or 30)))))
                    c = L.catchment(lon, lat)
                    ro_mm, _ = sync.read(_water.runoff_year_mm, 79)
                    c["inflow_m3"] = round(c["ha"] * 10 * ro_mm)
                    c["slope_pct"] = L.slope_pct(lon, lat)
                    return self._send(200, c)
                except (KeyError, ValueError) as ex:
                    return self._send(400, {"error": str(ex) if not isinstance(ex, KeyError) else "give lon and lat"})
            if url.path == "/water/contours":
                return self._send(200, sync.read(_water.contour_files, sync.media_dir))
            m = re.match(r"^/water/contours/([0-9a-f-]{36})$", url.path)
            if m:
                path = os.path.join(_water.contour_dir(sync.media_dir), "contours-%s.geojson" % m.group(1))
                if not os.path.exists(path):
                    return self._send(404, {"error": "not drawn yet"})
                with open(path, encoding="utf-8") as f:
                    return self._send(200, json.load(f))
            if url.path == "/docs/to-check":
                return self._send(200, {"papers": sync.read(_docread.to_check, self._vault_dir())})
            if url.path == "/soil":
                return self._send(200, {"tests": sync.read(_docread.soil)})
            if url.path == "/ai":   # Settings › AI (the key only as where it comes from and its last 4 characters)
                if not self._farm_computer():
                    return self._send(403, {"error": "AI settings are kept on the farm's computer."})
                return self._send(200, dict(sync.ai_settings(), on_server=remote))
            if url.path == "/journal/offline-ai":   # Ollama, models, this computer's memory and disk (docs/JOURNAL.md)
                if not self._farm_computer():
                    return self._send(403, {"error": "Set up offline AI on the farm's computer."})
                return self._send(200, dict(sync.read(_offline_ai.check), on_server=remote))
            if url.path == "/import/farmos":   # how a farmOS import is going (never the password), for the farm's computers
                if not self._farm_computer():
                    return self._send(403, {"error": "Only the farm's computers can see the farmOS import."})
                return self._send(200, dict(_farmos_job.status(sync), on_server=remote))
            if url.path == "/land":
                return self._send(200, sync.read(_docread.parcels, self._vault_dir()))
            m = re.match(r"^/docs/([0-9a-f-]{36})/file$", url.path)
            if m:
                try:
                    d = sync.read(_docs.one, m.group(1), self._vault_dir())
                    if d["vault"]:
                        if not self._here():
                            return self._send(403, {"error": "vault papers open only on the farm's own computer"})
                        return self._send_bytes(_docs.vault_bytes(sync.vault_dir, d), _docs.content_type(d))
                    path = _docs.path_of(sync.media_dir, d)
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except PermissionError as ex:
                    return self._send(403, {"error": str(ex)})
                if not os.path.isfile(path):
                    return self._send(404, {"error": "the file is missing from the media folder"})
                return self._send_file(path, _docs.content_type(d))
            if url.path == "/farm/kind":
                name = (parse_qs(url.query).get("name") or [""])[0][:200]
                k = sync.read(_sight.kind, name)
                return self._send(200, k) if k else self._send(404, {"error": "nothing recorded for %s" % name})
            if url.path == "/farm/helpers":
                q = parse_qs(url.query)
                lo, hi = (q.get("from") or [""])[0], (q.get("to") or [""])[0]
                if not all(re.match(r"^(\d{4}-\d{2}-\d{2})?$", x) for x in (lo, hi)):
                    return self._send(400, {"error": "dates look like 2026-12-01"})
                return self._send(200, sync.read(_farmer.cards, None, 30, lo or None, hi or None))
            if url.path == "/farm/weather":
                return self._send(200, sync.read(_weather.farm_weather))
            if url.path in ("/inspection", "/inspection/diary"):
                q = parse_qs(url.query)
                y = int((q.get("year") or [0])[0] or 0) or None
                if url.path == "/inspection":
                    return self._send(200, dict(sync.read(_inspection.year_status, y), alerts=sync.read(_inspection.alerts)))
                return self._send(200, sync.read(_inspection.diary, y or _dt.date.today().year))
            if url.path == "/certs/guidelines":
                return self._send(200, sync.read(_guidelines.status))
            if url.path == "/plants/kinds":  # kinds to pick from as a name is typed: the farm's, then the plant list's
                return self._send(200, {"kinds": sync.read(_plantdb.kinds), "layers": _plantdb.LAYERS,
                                        "forms": _plantdb.FORMS, "native": _plantdb.NATIVE,
                                        "jobs": _plants.FUNCTIONS})
            if url.path == "/plants/near":  # living plants near a point: trees for a climber, a mother plant
                q = parse_qs(url.query)
                try:
                    lon, lat = float(q.get("lon", [""])[0]), float(q.get("lat", [""])[0])
                except ValueError:
                    return self._send(400, {"error": "lon and lat, please"})
                every = q.get("all", [""])[0] == "1"
                return self._send(200, {"plants": sync.read(lambda c: _plants.nearby(c, lon, lat, 25 if every else 15,
                                                                                    12, climbers=every))})
            if url.path == "/plants/survival":  # survival and trends over the years, for the Survival report
                q = parse_qs(url.query)
                k, a = (q.get("kind") or [""])[0] or None, (q.get("area") or [""])[0] or None
                return self._send(200, sync.read(lambda c: _survival.report(c, k, a)))
            if url.path == "/plants/register":  # every plant, one row each, for the plants report
                yr = (parse_qs(url.query).get("year") or [""])[0]
                return self._send(200, sync.read(lambda c: _plants.register(c, int(yr) if yr.isdigit() else None)))
            if url.path == "/map/kinds":
                return self._send(200, _shp.kinds())
            if url.path == "/map/groves":  # groves suggested from the plants or the lie of the land; nothing is saved
                q = parse_qs(url.query)
                by = "land" if (q.get("by") or [""])[0] == "land" else "plants"
                rep = [u for u in (q.get("replace") or [""])[0].split(",") if re.fullmatch(r"[0-9a-zA-Z_-]{6,64}", u)]
                return self._send(200, sync.read(lambda c: _groves.suggest(c, sync.media_dir, by, rep)))
            if url.path == "/map/areas":
                return self._send(200, sync.read(_medit.area_tree))
            if url.path == "/map/timeline":
                return self._send(200, sync.read(_medit.timeline))
            m = re.fullmatch(r"/map/shape/(areas|spots|lines)/([0-9a-zA-Z_-]{6,64})", url.path)
            if m:
                try:
                    return self._send(200, sync.read(_medit.shape_info, m.group(1), m.group(2)))
                except KeyError:
                    return self._send(404, {"error": "not found"})
            m = re.fullmatch(r"/map/fields/([0-9a-zA-Z_-]{1,40})", url.path)
            if m:
                return self._send(200, {"fields": sync.read(_medit.fields, m.group(1))})
            if url.path == "/farm/location":
                return self._send(200, sync.read(_location.get))
            m = re.match(r"^/(book|work)/([a-z_]+)$", url.path)
            if m:
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                f, t = q.get("from", ""), q.get("to", "9999")
                try:
                    if m.group(1) == "book":
                        return self._send(200, sync.read(_book.listing, m.group(2), f, t))
                    fn = {"assets": lambda c: _fw.assets(c, None, self._vault_dir()), "harvests": lambda c: _fw.harvests(c, f, t),
                          "stock": lambda c: _fw.stock(c), "nursery": lambda c: _fw.nursery(c),
                          "labour": lambda c: _fw.labour(c, f, t), "wages": lambda c: _fw.wages(c), "irrigation": lambda c: _fw.irrigation(c, f, t),
                          "pipes": lambda c: _fw.pipes(c), "places": lambda c: _fw.places(c), "animals": lambda c: _animals.animals(c),
                          "compost": lambda c: _animals.compost(c), "soil": lambda c: _soil.tests(c), "water_tests": lambda c: _soil.water_tests(c), "waterflow": lambda c: _animals.water_flow(c), "budget": lambda c: _fw.budget(c, q.get("uid")),
                          "profit": lambda c: _fw.profit(c, f, t, q.get("spread") != "0"),
                          "sustainability": lambda c: _fw.sustainability(c, int(q["year"]) if q.get("year", "").isdigit() else None)}.get(m.group(2))
                    if not fn:
                        return self._send(404, {"error": "not found"})
                    return self._send(200, sync.read(fn))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if url.path == "/mail":
                return self._send(200, sync.read(_mail.settings))
            if url.path == "/backup":
                return self._send(200, sync.read(_backup.settings, sync.farm_path))
            if url.path == "/mail/preview":
                return self._send(200, {"alerts": sync.read(_mail.alerts)})
            if url.path == "/assistant":
                return self._send(200, {"messages": sync.read(_assistant.history)})
            if url.path == "/seasons":
                return self._send(200, sync.write(_seasons.insight))
            if url.path == "/weather/history":
                return self._send(200, sync.read(_history.overview))
            if url.path == "/station":
                return self._send(200, sync.read(_station.settings))
            if url.path == "/station/live":
                return self._send(200, sync.read(_station.live))
            if url.path == "/birds":
                return self._send(200, sync.read(_birds.settings))
            if url.path == "/certs":
                return self._send(200, sync.read(_certs.overview))
            if url.path in ("/expenses", "/expenses.csv"):
                q = parse_qs(url.query)
                lo, hi = (q.get("from") or [""])[0], (q.get("to") or [""])[0] or "9999"
                if not all(re.match(r"^(\d{4}(-\d{2}(-\d{2})?)?)?$", x) for x in (lo, hi if hi != "9999" else "")):
                    return self._send(400, {"error": "dates look like 2026-12-01"})
                if url.path == "/expenses":
                    sync.write(_currency.ensure)          # rates still missing (none needed in the base currency)
                    return self._send(200, sync.read(_exp.lines, lo, hi))
                data = sync.read(_exp.csv_text, lo, hi).encode("utf-8-sig")
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="farm-money.csv"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if url.path == "/money":
                sync.write(_currency.ensure)
                return self._send(200, sync.read(_currency.info))
            if url.path == "/farm/numbers":
                return self._send(200, sync.read(_farm_numbers))
            if url.path == "/farm/costs":
                return self._send(200, sync.read(_exp.farm_costs))
            if url.path == "/weather/board":
                return self._send(200, sync.read(_forecast.board))
            if url.path == "/forecast":
                return self._send(200, sync.read(_forecast.settings))
            if url.path == "/story":
                return self._send(200, sync.read(_story.get))
            if url.path == "/plan":
                return self._send(200, sync.read(_planner.plans))
            if url.path.startswith("/claude/"):   # the Claude Desktop connector (connector.py): never a phone
                if not self._farm_computer():
                    return self._send(403, {"error": "The Claude Desktop connector works on the farm's computer."})
                part = url.path[len("/claude/"):]
                if part == "setup":
                    return self._send(200, {"config": _connector.desktop_config()})
                if part not in _connector.PARTS:
                    return self._send(404, {"error": "not found"})
                kw = {}
                if part == "journal":
                    try:
                        kw["days"] = int((parse_qs(url.query).get("days") or ["60"])[0])
                    except ValueError:
                        return self._send(400, {"error": "days is a number"})
                try:
                    return self._send(200, sync.read(lambda con: _connector.read(con, part, **kw)))
                except _journal.ReaderUnavailable as ex:
                    return self._send(403, {"error": str(ex), "ai_off": True})
            if url.path == "/places/search":  # find a village or town by name, for the map (sends only the words)
                try:
                    return self._send(200, {"places": _placesearch.search((parse_qs(url.query).get("q") or [""])[0])})
                except _placesearch.PlaceSearchError as ex:
                    return self._send(400, {"error": str(ex)})
            if url.path == "/soil/advice":  # what to grow, area by area, and where each number came from
                if sync.read(lambda c: _cropfit.climate(c)["source"]) is None:
                    try:
                        sync.read(_weather.farm_weather)   # NASA's normal, kept for the weather pages too
                    except Exception:
                        pass
                return self._send(200, sync.read(_cropfit.advice))
            if url.path == "/harvest/insights":  # what shaped each crop's harvest
                return self._send(200, sync.read(_harvestwhy.insights))
            if url.path == "/farm/nature":
                return self._send(200, sync.kept(_nature.overview))
            if url.path == "/farm/web":
                return self._send(200, sync.kept(_web.web))
            if url.path == "/farm/score":
                return self._send(200, sync.kept(_web.score))
            if url.path == "/farm/biodiversity":
                q = parse_qs(url.query)
                lo, hi = (q.get("from") or [""])[0], (q.get("to") or [""])[0]
                if not all(re.match(r"^(\d{4}-\d{2}-\d{2})?$", x) for x in (lo, hi)):
                    return self._send(400, {"error": "dates look like 2026-12-01"})
                return self._send(200, sync.read(_bio.history, lo or None, hi or None))
            if url.path in ("/farm/sightings", "/farm/period"):
                q = parse_qs(url.query)
                lo, hi = (q.get("from") or [""])[0], (q.get("to") or ["9999"])[0]
                if not all(re.match(r"^(\d{4}(-\d{2}(-\d{2})?)?)?$", x) for x in (lo, hi)):
                    return self._send(400, {"error": "dates look like 2026-12-01"})
                if url.path == "/farm/sightings":
                    return self._send(200, sync.read(_sight.sightings, lo, hi))
                return self._send(200, sync.kept(_sight.period, lo, hi))
            if url.path == "/farm/all.json":
                return self._send_kept(sync.farm_data)
            if url.path.startswith("/farm/media/"):
                name = url.path[len("/farm/media/"):]
                m = MEDIA_NAME_RE.match(name)
                path = os.path.join(sync.media_dir, name) if m else ""
                if not m or m.group(1) not in CONTENT_TYPES or not os.path.isfile(path):
                    return self._send(404, {"error": "not found"})
                w = (parse_qs(url.query).get("w") or [""])[0]
                if w.isdigit():                  # the phone asks for a smaller copy to show in a plant's story
                    from . import smallphoto
                    sm = smallphoto.small(sync.media_dir, name, int(w))
                    if sm:
                        return self._send_file(sm, "image/jpeg")
                return self._send_file(path, CONTENT_TYPES[m.group(1)])
            if _landroutes and _landroutes.handle_get(sync, self, url):
                return
            self._send(404, {"error": "not found"})

        def _json(self) -> Optional[Dict[str, Any]]:
            raw = self._body(MAX_JSON)
            if raw is None:
                return None
            try:
                body = json.loads(raw)
            except ValueError:
                self._send(400, {"error": "not JSON"})
                return None
            if not isinstance(body, dict):
                self._send(400, {"error": "expected an object"})
                return None
            return body

        def do_POST(self) -> None:
            if _whatsapp.handle_open_post(sync, self):   # a WhatsApp message: Meta's signature, not a pairing code
                return
            if self.path == "/station/upload":
                if not self._station_ok():
                    return
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_station.upload, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if not self._authed() or not self._gate("POST"):
                return
            if not copy and (_hc.handle_home_post(sync, self) or _hc.handle_write(sync, self, remote)):
                return
            if _controls.handle_post(sync, self, self.path, copy):
                return
            if _boards.handle_post(sync, self, self.path.split("?")[0]):   # layouts, reports, the write-up
                return
            if _talk.handle_post(sync, self, self.path, copy) or _whatsapp.handle_post(sync, self, self.path.split("?")[0], copy):
                return
            if self.path == "/station/upload-key":   # a key that can add weather readings: computers only
                if copy:
                    return self._send(409, {"error": "Your server can't be reached just now: make the key when it can."})
                if not (self._here() or (remote and self.is_computer)):
                    return self._send(403, {"error": "Make the station's key on the farm's computer."})
                return self._send(200, sync.write(_station.make_upload_key))
            device = str(self.headers.get("X-Device", "desktop"))[:64]
            m = re.fullmatch(r"/sync/devices/([0-9A-Za-z_.:-]{4,64})/name", self.path)
            if m:  # the farmer names a phone ("Asha's phone")
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_devices.rename, m.group(1), str(body.get("name") or "")))
                except KeyError:
                    return self._send(404, {"error": "no such device"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/sync/devices/([0-9A-Za-z_.:-]{4,64})/role", self.path)
            if m or self.path == "/sync/roles/new":  # the owner says who may see what (roles.py)
                if self._role() != "owner":
                    return self._send(403, {"error": "Only the farm's owner can say who may see what."})
                body = self._json()
                if body is None:
                    return
                try:
                    if m:
                        return self._send(200, sync.write(_roles.set_role, m.group(1), str(body.get("role") or "")))
                    return self._send(200, sync.write(_roles.set_new, str(body.get("role") or "")))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/sync/devices/([0-9A-Za-z_.:-]{4,64})/forget", self.path)
            if m:  # a lost or replaced phone off the list (it comes back if it syncs again)
                try:
                    return self._send(200, sync.write(_devices.forget, m.group(1)))
                except KeyError:
                    return self._send(404, {"error": "no such device"})
            device = str(self.headers.get("X-Device", "desktop"))[:64]
            m = re.fullmatch(r"/changes(?:/(\d{1,12}|k/[0-9a-f]{32}))?/(undo|redo)", self.path)
            if m:  # undo or redo one change (or the latest): this computer, or a computer using the server
                if not self._here() and not (remote and self.is_computer):
                    return self._send(403, {"error": "only on the farm's own computer"})
                try:
                    aid: Optional[int] = None
                    if m.group(1) and m.group(1).startswith("k/"):
                        # by its key: a computer's copy undid it there first, and its numbers differ from the farm's
                        r = sync.read(lambda con: con.execute("SELECT id FROM change_actions WHERE key=?",
                                                              (m.group(1)[2:],)).fetchone())
                        if not r:
                            raise KeyError(m.group(1))
                        aid = int(r[0])
                    elif m.group(1):
                        aid = int(m.group(1))
                    return self._send(200, sync.undo_change(aid, m.group(2), device))
                except _changes.Conflict as ex:
                    return self._send(409, {"error": str(ex)})
                except KeyError:
                    return self._send(404, {"error": "not found"})
            if _landroutes and _landroutes.handle_post(sync, self):
                return
            if self.path == "/plants/kinds/merge":  # two kinds that are one plant become one: {keep, drop, name?}
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_plants.merge_kinds, str(body.get("keep") or ""),
                                                      str(body.get("drop") or ""), body.get("name") or None, device))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/solar/import":
                if not self._here():   # a folder on this computer, named by this computer only
                    return self._send(403, {"error": "solar logs are imported on the farm's own computer"})
                body = self._json()
                if body is None:
                    return
                try:
                    # a folder of inverter logs and/or Solar Assistant backups, or one backup .zip; the slow
                    # decoding runs between short writes, so saves elsewhere don't wait for it
                    return self._send(200, _solar.run_import(sync.write, str(body.get("folder") or "")))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/water/harvest":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.read(_harvest.for_farm, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/farm/satellite/update":
                return self._send(202, sync.satellite_update())
            if self.path == "/map/export":
                # The map's table (CSV) or the shapes shown (GeoJSON), saved beside the farm file (<farm>.exports/).
                body = self._json()
                if body is None:
                    return
                ext = body.get("ext") if body.get("ext") in ("csv", "geojson") else None
                name = re.sub(r"[^0-9A-Za-z_-]+", "-", str(body.get("name") or "farm-map")).strip("-")[:60] or "farm-map"
                text = body.get("text")
                if not ext or not isinstance(text, str) or len(text) > 20_000_000:
                    return self._send(400, {"error": "nothing to save"})
                folder = os.path.splitext(sync.farm_path)[0] + ".exports"
                os.makedirs(folder, exist_ok=True)
                path = os.path.join(folder, "%s.%s" % (name, ext))
                with open(path, "w", encoding="utf-8-sig" if ext == "csv" else "utf-8", newline="") as f:
                    f.write(text)
                return self._send(200, {"saved": path})
            if self.path == "/map/kgis":
                # Karnataka only: a survey number's outline from K-GIS. Sends the farm's place (or the middle of the
                # map, when given) and the survey number to K-GIS: the app asks only on a button that says so.
                body = self._json()
                if body is None:
                    return
                try:
                    if body.get("lat") is not None and body.get("lon") is not None:
                        lat, lon = float(body["lat"]), float(body["lon"])
                    else:
                        here = sync.read(_location.get)
                        if here.get("lat") is None:
                            return self._send(400, {"error": "the farm's place isn't known yet: set it in Settings › "
                                                             "Location, or move the map to the farm and use the middle of the map"})
                        lat, lon = float(here["lat"]), float(here["lon"])
                    return self._send(200, _kgis.find_parcel(lat, lon, str(body.get("survey") or "")))
                except _kgis.KgisError as ex:
                    return self._send(502 if ex.reach else 400, {"error": str(ex)})
                except (TypeError, ValueError):
                    return self._send(400, {"error": "that place isn't a latitude and longitude"})
            m = re.fullmatch(r"/map/outlines\?name=([^&]{1,160})", self.path)
            if m:
                # the outlines in a KML, KMZ, GeoJSON or DXF file (the file is the body): only read, nothing is kept until
                # the farmer saves one on the map (/map/shapes)
                raw = self._body(_boundary.MAX_FILE)
                if raw is None:
                    return
                try:
                    near = None
                    if unquote(m.group(1)).lower().endswith(".dxf"):     # a drawing in a map grid needs the farm's place
                        here = sync.read(_location.get)
                        if here.get("lat") is not None:
                            near = (float(here["lat"]), float(here["lon"]))
                    return self._send(200, _boundary.read_outlines(raw, unquote(m.group(1)), near))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/map/(split|merge)|/map/shapes/(areas|spots|lines)/([0-9a-zA-Z_-]{6,64})/revert", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    if m.group(1) == "split":
                        return self._send(200, sync.write(_medit.split_area, str(body.get("uid") or ""), body.get("line"), device))
                    if m.group(1) == "merge":
                        return self._send(200, sync.write(_medit.merge_areas, body.get("uids") or [], body.get("geometry"), device))
                    return self._send(200, sync.write(_medit.revert, m.group(2), m.group(3), str(body.get("version") or ""), device))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except (ValueError, TypeError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/map/shapes", "/map/plant", "/sync/shapes"):
                body = self._json()
                if body is None:
                    return
                try:
                    if self.path == "/sync/shapes":
                        return self._send(200, sync.write(_shp.take_batch, body, str(body.get("device_uid") or device)[:64]))
                    fn = _shp.save_shape if self.path == "/map/shapes" else _shp.plant_here
                    return self._send(200, sync.write(fn, body, device))
                except (ValueError, KeyError, TypeError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/work/pipes":         # a new pipeline, zone or valve, with a placeholder on the map to draw
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_fw.add_pipe, body, device))
                except (ValueError, KeyError) as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/book/([a-z_]+)$|^/work/nursery/([0-9a-f-]{32,36})/plant$", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    if m.group(1):
                        return self._send(200, sync.write(_book.add, m.group(1), body, device))
                    return self._send(200, sync.write(_fw.plant_out, m.group(2), body, device))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/vault/setup", "/vault/open", "/vault/lock", "/vault/recover", "/vault/password"):
                if not self._here():
                    return self._send(403, {"error": "the vault opens only on the farm's own computer"})
                body = self._json() if self.path != "/vault/lock" else {}
                if body is None:
                    return
                act = {"/vault/setup": lambda c, p: _vault.set_up(c, p, body.get("password") or ""),
                       "/vault/open": lambda c, p: _vault.open_vault(c, p, body.get("password") or ""),
                       "/vault/lock": lambda c, p: _vault.lock(c, p),
                       "/vault/recover": lambda c, p: _vault.recover(c, p, body.get("recovery_key") or "", body.get("password") or ""),
                       "/vault/password": lambda c, p: _vault.change_password(c, p, body.get("old") or "", body.get("password") or "")}[self.path]
                try:
                    return self._send(200, sync.write(act, sync.vault_dir))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
                except PermissionError as ex:
                    return self._send(403, {"error": str(ex)})
            if self.path in ("/certs/plan/adopt", "/certs/plan/ideas", "/certs/plan/forget"):
                body = self._json()
                if body is None:
                    return
                cert, key = str(body.get("cert") or ""), str(body.get("key") or "")
                try:
                    if self.path == "/certs/plan/adopt":
                        return self._send(200, sync.write(_certplan.adopt, cert, key, [str(o) for o in body.get("options") or []]))
                    if self.path == "/certs/plan/forget":
                        return self._send(200, sync.write(_certplan.forget_idea, cert, key, str(body.get("option") or "")))
                    use = str(body.get("use") or "auto")
                    if use not in ("auto", "claude", "local"):
                        return self._send(400, {"error": "use is auto, claude or local"})
                    con = sync._con()          # slow: the model is asked without holding the lock
                    try:
                        return self._send(200, _certplan.ideas(con, cert, key, use))
                    finally:
                        con.close()
                except KeyError:
                    return self._send(404, {"error": "no such certification step"})
                except _journal.ReaderUnavailable as ex:
                    return self._send(503, {"error": str(ex)})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/water/(works|contours/([0-9a-f-]{36})|works/([0-9a-zA-Z_-]{6,64})/reading)$", self.path)
            if m:
                body = self._json() if m.group(1) != "contours/" + str(m.group(2)) else {}
                if body is None:
                    return
                try:
                    if m.group(1) == "works":
                        return self._send(200, sync.write(_water.save_work, body))
                    if m.group(2):
                        return self._send(200, sync.write(_water.import_contours, m.group(2), sync.media_dir))
                    return self._send(200, sync.write(_water.add_reading, m.group(3), body))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except PermissionError as ex:
                    return self._send(403, {"error": str(ex)})
                except (ValueError, ET_ParseError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/inspection/mark", "/inspection/sign", "/inspection/seen"):
                body = self._json()
                if body is None:
                    return
                try:
                    if self.path == "/inspection/seen":
                        return self._send(200, {"alerts": sync.write(_inspection.seen, int(body.get("i", -1)))})
                    r = sync.write(_inspection.mark if self.path == "/inspection/mark" else _inspection.sign, body)
                    return self._send(200, dict(r, alerts=sync.read(_inspection.alerts)))
                except KeyError as ex:
                    return self._send(404, {"error": str(ex)})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/certs/guidelines/check", "/certs/guidelines/seen"):
                body = self._json()
                if body is None:
                    return
                try:
                    if self.path.endswith("/seen"):
                        return self._send(200, sync.write(_guidelines.mark_seen, int(body.get("i", -1))))
                    con = sync._con()
                    try:
                        _guidelines.check(con, sync.media_dir)
                        return self._send(200, _guidelines.status(con))
                    finally:
                        con.close()
                except KeyError as ex:
                    return self._send(404, {"error": str(ex)})
            if self.path in ("/backup/run", "/backup/check", "/backup/restore"):
                body = self._json() if self.path != "/backup/run" else {}
                if body is None:
                    return
                if self.path == "/backup/run":
                    return self._send(200, sync.backup_now())
                folder = sync.read(_backup.settings, sync.farm_path).get("folder") or ""
                name = str(body.get("file") or "")
                if not _backup.NAME_RE.match(name) or not os.path.isfile(os.path.join(folder, name)):
                    return self._send(404, {"error": "no such backup in the backup folder"})
                try:
                    path, pw = os.path.join(folder, name), (body.get("password") or None)
                    if self.path == "/backup/check":
                        return self._send(200, _backup.check(path, pw, sync.farm_path))
                    return self._send(200, _backup.restore(path, os.path.dirname(os.path.abspath(sync.farm_path)), pw, sync.farm_path))
                except (_backup.BackupError, OSError, ValueError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/mail/test":
                try:
                    return self._send(200, sync.write(_mail.test))
                except (ValueError, OSError, smtplib_errors) as ex:
                    return self._send(400, {"error": "couldn't send: %s" % ex})
            if self.path in ("/assistant", "/assistant/apply", "/assistant/forget"):
                body = self._json()
                if body is None:
                    return
                try:
                    if self.path == "/assistant/forget":
                        return self._send(200, sync.write(_assistant.forget))
                    if self.path == "/assistant/apply":
                        return self._send(200, sync.write(_assistant.apply, int(body.get("msg", -1)), int(body.get("idx", -1)),
                                                          bool(body.get("accept", True))))
                    use = str(body.get("use") or "auto")
                    if use not in ("auto", "claude", "local"):
                        return self._send(400, {"error": "use is auto, claude or local"})
                    con = sync._con()          # slow: the model is asked without holding the lock
                    try:
                        return self._send(200, _assistant.chat(con, str(body.get("text") or ""), use))
                    finally:
                        con.close()
                except KeyError as ex:
                    return self._send(404, {"error": str(ex)})
                except _journal.ReaderUnavailable as ex:
                    return self._send(503, {"error": str(ex)})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/tasks", "/tasks/lists", "/tasks/suggested/take", "/tasks/suggested/dismiss") or \
                    re.match(r"^/tasks/[0-9a-f-]{36}/(done|undo)$", self.path):
                body = self._json()
                if body is None:
                    return
                try:
                    if self.path == "/tasks":
                        return self._send(200, sync.write(_tasks.add, body))
                    if self.path == "/tasks/lists":
                        return self._send(200, {"lists": sync.write(_tasks.save_list, body)})
                    if self.path == "/tasks/suggested/take":
                        return self._send(200, sync.write(_tasks.take_suggestion, str(body.get("key") or "")))
                    if self.path == "/tasks/suggested/dismiss":
                        return self._send(200, sync.write(_tasks.dismiss, str(body.get("key") or "")))
                    uid = self.path.split("/")[2]
                    return self._send(200, sync.write(_tasks.done, uid, self.path.endswith("/undo")))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/docs/([0-9a-f-]{36})/(read|accept|throw)$", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                uid, act = m.group(1), m.group(2)
                try:
                    if act == "read":   # slow: the reader is asked without holding the lock, like the story
                        use = str(body.get("use") or "auto")
                        if use not in ("auto", "claude", "local"):
                            return self._send(400, {"error": "use is auto, claude or local"})
                        con = sync._con()
                        try:
                            return self._send(200, _docread.read(con, uid, sync.media_dir, self._vault_dir(), use))
                        finally:
                            con.close()
                    if act == "accept":
                        return self._send(200, sync.write(_docread.accept, uid, body.get("data"), self._vault_dir()))
                    return self._send(200, sync.write(_docread.throw_away, uid, self._vault_dir()))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except PermissionError as ex:
                    return self._send(403, {"error": str(ex)})
                except _journal.ReaderUnavailable as ex:
                    return self._send(503, {"error": str(ex)})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path.startswith("/sources/") and self.path.endswith("/sync"):
                try:
                    return self._send(200, sync.source_sync(self.path.split("/")[2]))
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/expenses":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_exp.add, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path.startswith("/expenses/export"):
                q = parse_qs(urlsplit(self.path).query)
                lo, hi = (q.get("from") or [""])[0], (q.get("to") or [""])[0]
                if not all(re.match(r"^(\d{4}-\d{2}-\d{2})?$", x) for x in (lo, hi)):
                    return self._send(400, {"error": "dates look like 2026-12-01"})
                text = sync.read(_exp.csv_text, lo, hi or "9999")
                folder = os.path.splitext(sync.farm_path)[0] + ".exports"
                os.makedirs(folder, exist_ok=True)
                name = "farm-money-%s%s.csv" % (lo[:4] or "all", ("-to-" + hi) if hi and hi[:4] != lo[:4] else "")
                with open(os.path.join(folder, name), "w", encoding="utf-8-sig", newline="") as f:
                    f.write(text)
                return self._send(200, {"saved": os.path.join(folder, name)})
            if self.path in ("/story/pick", "/story/forget"):
                body = self._json()
                if body is None:
                    return
                try:
                    fn = _story.pick if self.path == "/story/pick" else _story.forget
                    return self._send(200, sync.write(fn, str(body.get("at") or "")))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/story/write":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.story_write(body))
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/plan/([0-9a-f]{32})/talk(/undo)?", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    if m.group(2):
                        return self._send(200, sync.write(_planner.refine_undo, m.group(1)))
                    return self._send(200, sync.plan_talk(m.group(1), body))
                except (SyncError, ValueError) as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/plan/([0-9a-f]{32})/(copy|planner)", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    if m.group(2) == "copy":
                        return self._send(200, sync.write(_planner.copy, m.group(1), str(body.get("name") or "")))
                    items = body.get("items")
                    if items is not None and not (isinstance(items, list) and all(isinstance(i, str) and UID_RE.match(i) for i in items)):
                        raise SyncError("items is a list of plan lines")
                    return self._send(200, sync.write(_planner.to_planner, m.group(1), items))
                except (SyncError, ValueError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/journal/offline-ai/pull":   # {model, confirm: true[, update: true]}: only when the farmer asks
                if not self._farm_computer():
                    return self._send(403, {"error": "Set up offline AI on the farm's computer."})
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(202, _offline_ai.PULL.start(str(body.get("model") or ""), body.get("confirm") is True,
                                                                  update=body.get("update") is True))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/journal/offline-ai/delete", "/journal/offline-ai/updates"):   # only when the farmer asks
                if not self._farm_computer():
                    return self._send(403, {"error": "Set up offline AI on the farm's computer."})
                body = self._json()
                if body is None:
                    return
                try:
                    if self.path.endswith("/delete"):
                        return self._send(200, sync.write(_offline_ai.delete, str(body.get("model") or ""), body.get("confirm") is True))
                    if "auto" in body:
                        sync.write(_offline_ai.set_auto_updates, bool(body["auto"]))
                    if body.get("check") is True:
                        _offline_ai.UPDATES.check(force=True)
                    return self._send(200, dict(sync.read(_offline_ai.check), on_server=remote))
                except (SyncError, ValueError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/import/farmos":   # {url, username, password}: read farmOS once, in the background
                if not self._farm_computer():   # (a computer's copy never gets here: it passes this on to the server)
                    return self._send(403, {"error": "Bring in from farmOS on the farm's computer."})
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(202, dict(_farmos_job.start(sync, str(body.get("url") or ""),
                                                                  str(body.get("username") or ""),
                                                                  str(body.get("password") or "")), on_server=remote))
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/soil/estimate":  # fetch SoilGrids' estimate for the farm (outside the lock: slow)
                p = sync.read(_sg.place)
                if not p:
                    return self._send(400, {"error": _sg.NO_PLACE})
                try:
                    e = _sg.estimate(p)
                except _sg.TooSlow:               # the estimate's own 4-minute limit
                    return self._send(504, {"error": _sg.SLOW})
                except Exception:                 # no internet, the map down, an answer that isn't a GeoTIFF
                    return self._send(502, {"error": _sg.UNREACHABLE})
                try:
                    sync.write(_sg.save, p, e)
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
                return self._send(200, sync.read(_cropfit.advice))
            if self.path == "/ai/key/test":
                if not self._farm_computer():
                    return self._send(403, {"error": "AI settings are kept on the farm's computer."})
                if self._json() is None:
                    return
                return self._send(200, _ai.test_key())
            if self.path == "/claude/plan":   # Claude Desktop proposes a plan: drafts only (connector.py)
                if not self._farm_computer():
                    return self._send(403, {"error": "The Claude Desktop connector works on the farm's computer."})
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(
                        _connector.propose, body.get("plan"), body.get("goals") or [], str(body.get("note") or ""),
                        str(body.get("name") or "")))
                except _journal.ReaderUnavailable as ex:
                    return self._send(403, {"error": str(ex), "ai_off": True})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/plan/draft":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.plan_draft(body))
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/journal/read":
                return self._send(200, {"waiting": sync.read_waiting()})
            if self.path == "/journal/fill":
                return self._send(200, sync.write(_daybook.fill))
            m = re.fullmatch(r"/journal/([0-9a-zA-Z-]{8,64})/read", self.path)
            if m:
                try:
                    return self._send(200, sync.journal_read_one(m.group(1)))
                except KeyError:
                    return self._send(404, {"error": "no such entry, or it was read already"})
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/journal", "/journal/answer"):
                body = self._json()
                if body is None:
                    return
                try:
                    fn = sync.journal_save if self.path == "/journal" else sync.journal_answer
                    return self._send(200, fn(body, device))
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path != "/sync/events":
                return self._send(404, {"error": "not found"})
            raw = self._body(MAX_JSON)
            if raw is None:
                return
            try:
                self._send(200, sync.merge_events(json.loads(raw)))
            except (SyncError, ValueError) as ex:
                self._send(400, {"error": str(ex)})

        def do_PUT(self) -> None:
            if not self._authed() or not self._gate("PUT"):
                return
            if not copy and _hc.handle_write(sync, self, remote):
                return
            if self.path == "/journal/auto":
                body = self._json()
                if body is None:
                    return
                try:
                    out = sync.write(_daybook.set_settings, body)
                    # the days themselves are written on another thread: not part of this change (nor of its undo)
                    sync._watch(lambda: sync.write(_daybook.fill))
                    return self._send(200, out)
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/journal/([0-9a-zA-Z-]{8,64})/media\?name=([^&]{1,160})(?:&caption=([^&]{0,300}))?(?:&taken=([0-9T:+-]{10,25}))?$", self.path)
            if m:
                raw = self._body(200 * 1024 * 1024)
                if raw is None:
                    return
                try:
                    return self._send(200, sync.write(_journal.add_media, sync.media_dir, m.group(1), unquote(m.group(2)),
                                                      raw, unquote(m.group(3)) if m.group(3) else None, m.group(4)))
                except KeyError:
                    return self._send(404, {"error": "no such entry"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/journal/([0-9a-zA-Z-]{8,64})", self.path)
            if m and m.group(1) not in ("model", "auto"):
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.journal_change(m.group(1), body))
                except KeyError:
                    return self._send(404, {"error": "no such entry"})
                except _journal.Stale as ex:  # changed elsewhere since this device saw it: nothing overwritten
                    return self._send(409, {"error": str(ex)})
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/plants/([0-9a-zA-Z_-]{8,64})", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_plants.edit, m.group(1), body, self.headers.get("X-Device", "")[:64]))
                except KeyError:
                    return self._send(404, {"error": "no such plant"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/map/fields/([0-9a-zA-Z_-]{1,40})", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, {"fields": sync.write(_medit.set_fields, m.group(1), body.get("fields") or [],
                                                                 str(body.get("geometry") or "area"))})
                except (ValueError, TypeError) as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/book/([a-z_]+)/([0-9a-zA-Z_-]{8,64})$|^/work/pipes/([0-9a-zA-Z_-]{8,64})$", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    if m.group(1):
                        return self._send(200, sync.write(_book.update, m.group(1), m.group(2), body))
                    return self._send(200, sync.write(_fw.set_pipe, m.group(3), body))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/water/(settings|works/([0-9a-zA-Z_-]{6,64}))$", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    if m.group(2):
                        return self._send(200, sync.write(_water.save_work, dict(body, uid=m.group(2))))
                    return self._send(200, sync.write(_water.save_settings, body))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/sources":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.sources(body))
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path.startswith("/docs/upload?"):
                q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
                if not q.get("name"):
                    return self._send(400, {"error": "name the file: ?name=paper.pdf"})
                raw = self._body(_docs.MAX_BYTES)
                if raw is None:
                    return
                meta = {k: q.get(k) for k in ("kind", "title", "day", "cert_uid", "folder", "expires_on", "notes", "source")}
                meta["tags"] = [t for t in (q.get("tags") or "").split(",") if t]
                try:
                    return self._send(200, sync.write(_docs.add, sync.media_dir, meta, q["name"][:160], raw, self._vault_dir()))
                except PermissionError as ex:
                    return self._send(403, {"error": str(ex)})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/tasks/([0-9a-f-]{36})$", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_tasks.change, m.group(1), body))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/docs/([0-9a-f-]{36})$", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_docs.change, m.group(1), body, self._vault_dir(), sync.media_dir))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except PermissionError as ex:
                    return self._send(403, {"error": str(ex)})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/book/([a-z_]+)/([0-9a-zA-Z_-]{8,64})/media\?name=([^&]{1,160})(?:&caption=([^&]{0,300}))?(?:&taken=([0-9T:-]{10,19}))?$", self.path)
            if m:
                raw = self._body(200 * 1024 * 1024)
                if raw is None:
                    return
                try:
                    return self._send(200, sync.write(_book.add_media, sync.media_dir, m.group(1), m.group(2), unquote(m.group(3)),
                                                      raw, unquote(m.group(4)) if m.group(4) else None, m.group(5)))
                except KeyError:
                    return self._send(404, {"error": "no such record"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/expenses/([0-9a-f-]{36})/receipt\?name=([^&]{1,160})$", self.path)
            if m:
                raw = self._body(50 * 1024 * 1024)
                if raw is None:
                    return
                try:
                    return self._send(200, sync.write(_exp.add_receipt, sync.media_dir, m.group(1), unquote(m.group(2)), raw))
                except KeyError:
                    return self._send(404, {"error": "no such line"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/expenses/([0-9a-f-]{36})$", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_exp.update, m.group(1), body))
                except KeyError:
                    return self._send(404, {"error": "no such line"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/money":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_currency.save_settings, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/farm/numbers":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_set_farm_numbers, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/forecast":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_forecast.save_settings, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/birds":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_birds.save_settings, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/certs/item", "/certs/cert"):
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_certs.mark if self.path == "/certs/item" else _certs.set_cert, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/backup":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_backup.save, sync.farm_path, body))
                except (_backup.BackupError, OSError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/mail":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_mail.save_settings, body))
                except (ValueError, TypeError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/farm/location":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_location.save, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/weather/online":
                body = self._json()
                if body is None:
                    return
                return self._send(200, sync.write(_history.set_use_online, bool(body.get("online"))))
            if self.path == "/station":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_station.save_settings, body))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/plan/([0-9a-f]{32})", self.path)
            if m:
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.write(_planner.rename, m.group(1), str(body.get("name") or "")))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path.startswith("/plan/item/") or self.path == "/designer":
                body = self._json()
                if body is None:
                    return
                try:
                    if self.path == "/designer":
                        return self._send(200, sync.write(_planner.set_designer, body))
                    uid = self.path[len("/plan/item/"):]
                    if not UID_RE.match(uid):
                        raise SyncError("bad plan line")
                    return self._send(200, sync.write(_planner.decide, uid, str(body.get("status"))))
                except (SyncError, ValueError) as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path in ("/ai", "/ai/key"):
                if not self._farm_computer():
                    return self._send(403, {"error": "AI settings are kept on the farm's computer."})
                body = self._json()
                if body is None:
                    return
                try:
                    if self.path == "/ai/key":
                        _ai.set_key(str(body.get("key") or ""))
                        return self._send(200, dict(sync.ai_settings(), on_server=remote))
                    return self._send(200, dict(sync.ai_settings(body), on_server=remote))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            if self.path == "/journal/model":
                body = self._json()
                if body is None:
                    return
                try:
                    return self._send(200, sync.journal_model(body))
                except SyncError as ex:
                    return self._send(400, {"error": str(ex)})
            if not self.path.startswith("/sync/media/"):
                return self._send(404, {"error": "not found"})
            raw = self._body(MAX_MEDIA)
            if raw is None:
                return
            try:
                self._send(200, sync.put_media(self.path[len("/sync/media/"):], raw))
            except SyncError as ex:
                self._send(400, {"error": str(ex)})

        def do_DELETE(self) -> None:
            if not self._authed() or not self._gate("DELETE"):
                return
            if self.path == "/ai/key":
                if not self._farm_computer():
                    return self._send(403, {"error": "AI settings are kept on the farm's computer."})
                _ai.forget_key()
                return self._send(200, dict(sync.ai_settings(), on_server=remote))
            m = re.fullmatch(r"/plants/([0-9a-zA-Z_-]{8,64})/moments/([0-9a-zA-Z_-]{8,64})", self.path)
            if m:
                try:
                    return self._send(200, sync.write(_plants.remove_moment, m.group(1), m.group(2), self.headers.get("X-Device", "")[:64]))
                except KeyError:
                    return self._send(404, {"error": "no such moment"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.fullmatch(r"/plants/([0-9a-zA-Z_-]{8,64})", self.path)
            if m:  # a plant added by mistake (an undo brings it back)
                try:
                    return self._send(200, sync.write(_plants.delete, m.group(1), self.headers.get("X-Device", "")[:64]))
                except KeyError:
                    return self._send(404, {"error": "no such plant"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/map/shapes/(areas|spots|lines)/([0-9a-zA-Z_-]{6,64})$", self.path)
            if m:
                try:
                    return self._send(200, sync.write(_shp.remove_shape, m.group(1), m.group(2)))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/book/media/([0-9a-zA-Z_-]{8,64})$", self.path)
            if m:
                try:
                    return self._send(200, sync.write(_book.remove_media, m.group(1)))
                except KeyError:
                    return self._send(404, {"error": "not found"})
            m = re.match(r"^/work/pipes/([0-9a-zA-Z_-]{8,64})$", self.path)
            if m:
                try:
                    return self._send(200, sync.write(_fw.remove_pipe, m.group(1)))
                except KeyError:
                    return self._send(404, {"error": "not found"})
            m = re.match(r"^/book/([a-z_]+)/([0-9a-zA-Z_-]{8,64})$", self.path)
            if m:
                try:
                    return self._send(200, sync.write(_book.remove, m.group(1), m.group(2)))
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/water/(works|contours)/([0-9a-zA-Z_-]{6,64})$", self.path)
            if m:
                try:
                    if m.group(1) == "works":
                        return self._send(200, sync.write(_water.remove_work, m.group(2)))
                    return self._send(200, sync.write(_water.drop_contours, m.group(2), sync.media_dir))
                except KeyError:
                    return self._send(404, {"error": "not found"})
                except ValueError as ex:
                    return self._send(400, {"error": str(ex)})
            m = re.match(r"^/tasks/([0-9a-f-]{36})$", self.path)
            if m:
                try:
                    return self._send(200, sync.write(_tasks.remove, m.group(1)))
                except KeyError:
                    return self._send(404, {"error": "not found"})
            m = re.fullmatch(r"/plan/([0-9a-f]{32})", self.path)
            if m:
                try:
                    return self._send(200, sync.write(_planner.remove, m.group(1)))
                except ValueError:
                    return self._send(404, {"error": "no such plan"})
            m = re.match(r"^/journal/([0-9a-zA-Z-]{8,64})$", self.path)
            if m:
                base = str(self.headers.get("X-Base-Rev") or "")[:32] or None
                try:
                    return self._send(200, sync.write(_journal.delete_entry, m.group(1), base))
                except KeyError:
                    return self._send(404, {"error": "no such entry"})
                except _journal.Stale as ex:  # changed elsewhere since this device saw it: kept
                    return self._send(409, {"error": str(ex)})
            m = re.match(r"^/docs/([0-9a-f-]{36})$", self.path)
            if m:
                try:
                    return self._send(200, sync.write(_docs.remove, m.group(1)))
                except KeyError:
                    return self._send(404, {"error": "not found"})
            m = re.match(r"^/expenses/(receipt/)?([0-9a-f-]{36})$", self.path)
            if not m:
                return self._send(404, {"error": "not found"})
            try:
                fn = _exp.remove_receipt if m.group(1) else _exp.remove
                return self._send(200, sync.write(fn, m.group(2)))
            except KeyError:
                return self._send(404, {"error": "not found"})

    def recorded(method: Callable[[Any], None]) -> Callable[[Any], None]:
        """A saving request records what it changes, so it can be undone (Recent changes)."""
        def run(self: Any) -> None:
            path = self.path.split("?", 1)[0]
            given = str(self.headers.get("X-Farm-Code", "")).encode()
            if not copy and (hmac.compare_digest(given, code.encode()) or (ccode and hmac.compare_digest(given, ccode.encode()))):
                if _hc.write_refused(sync, self, remote):   # the farm's home is elsewhere just now
                    return
                rid = str(self.headers.get("X-Outbox-Id") or "")[:80]
                if rid:   # sent from a computer's outbox: answered once, whatever happens to the answer
                    try:
                        was = _hc.answered(sync.farm_path, rid)
                    except sqlite3.Error:
                        was = None
                    if was:
                        return self._send(was[0], was[1])
                    self.outbox_id = rid
            if path.startswith("/changes") or path == "/journal/fill":   # the farm's own days are not a person's change
                return method(self)
            _changes.start(str(self.headers.get("X-Device", "desktop"))[:64], "%s %s" % (self.command, path))
            try:
                method(self)
                try:
                    sync.finish_change()  # answers sent another way (files, bytes) still get their action
                except sqlite3.Error:
                    pass
            finally:
                _changes.stop()
        return run

    for name in ("do_POST", "do_PUT", "do_DELETE"):
        setattr(Handler, name, recorded(getattr(Handler, name)))

    class FarmServer(ThreadingHTTPServer):
        def server_close(self) -> None:   # the watchers end with the server (tests, and serve's own stop)
            super().server_close()
            sync.stop()

        def handle_error(self, request: Any, client_address: Any) -> None:
            # A phone or browser that gave up before the answer arrived (a timeout, a closed tab, a phone that lost
            # signal): nothing went wrong on the farm, so one line instead of a traceback in the server's log.
            ex = sys.exc_info()[1]
            if isinstance(ex, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                print("%s left before the answer was sent" % client_address[0])
                return
            super().handle_error(request, client_address)

    srv = FarmServer((host, port), Handler)
    srv.farm_sync = sync  # type: ignore[attr-defined]  - closed with the server
    return srv


def new_code() -> str:
    """Short pairing code, easy to type on a phone: 3 groups of 4 digits."""
    n = secrets.randbelow(10 ** 12)
    s = "%012d" % n
    return "%s-%s-%s" % (s[:4], s[4:8], s[8:])
