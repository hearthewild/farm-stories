// The phone's own offline store. Same uids and columns as the farm file's
// events/media tables, so the computer can merge them during sync.
import * as SQLite from 'expo-sqlite'
import * as Crypto from 'expo-crypto'
import { dayOfStamp, dayString, lastDays } from './lib/day.ts'

export type LogEntry = {
  uid: string
  at: string
  kind: string
  subject_label: string | null
  /** the plant it is about, when picked from the list (else the computer matches the words) */
  subject_uid?: string | null
  notes: string | null
  lat: number | null
  lon: number | null
  accuracy_m: number | null
  /** for kind 'measured': the plant's height in metres */
  height_m?: number | null
  media: { uid: string; kind: 'photo' | 'video'; path: string }[]
  synced: boolean
  synced_at?: string | null
  refused?: string | null
}

const db = SQLite.openDatabaseSync('farmstories-phone.db')

db.execSync(`
  PRAGMA journal_mode = WAL;
  CREATE TABLE IF NOT EXISTS device (key TEXT PRIMARY KEY, value TEXT);
  CREATE TABLE IF NOT EXISTS events (
    uid TEXT PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL,
    subject_label TEXT, subject_uid TEXT, notes TEXT,
    lat REAL, lon REAL, accuracy_m REAL,
    created_at TEXT NOT NULL, device_uid TEXT NOT NULL, synced_at TEXT);
  CREATE TABLE IF NOT EXISTS media (
    uid TEXT PRIMARY KEY, event_uid TEXT NOT NULL, kind TEXT NOT NULL,
    path TEXT NOT NULL, created_at TEXT NOT NULL, synced_at TEXT);
`)

if (!db.getAllSync<{ name: string }>('PRAGMA table_info(events)').some((c) => c.name === 'height_m'))
  db.execSync('ALTER TABLE events ADD COLUMN height_m REAL')
// refused: the farm said no to this one, and why. It is not sent again, so it never holds back the rest (16 Dec).
for (const t of ['events', 'media'])
  if (!db.getAllSync<{ name: string }>(`PRAGMA table_info(${t})`).some((c) => c.name === 'refused')) db.execSync(`ALTER TABLE ${t} ADD COLUMN refused TEXT`)
// a season's log is thousands of rows, asked for newest first, by plant, by what still waits, and with the photos of each
db.execSync(`
  CREATE INDEX IF NOT EXISTS ix_log_at ON events(at);
  CREATE INDEX IF NOT EXISTS ix_log_plant ON events(subject_uid, at);
  CREATE INDEX IF NOT EXISTS ix_log_sent ON events(synced_at);
  CREATE INDEX IF NOT EXISTS ix_log_media ON media(event_uid);
`)

// the count of what waits, and the lists, are drawn again when something is kept here (not only when a page opens:
// a plant saved offline left Today saying "0, all sent", 16 Dec)
const keepers = new Set<() => void>()
export function onKept(f: () => void): () => void { keepers.add(f); return () => { keepers.delete(f) } }
const kept = () => setTimeout(() => keepers.forEach((f) => f()), 0)

export const uid = () => Crypto.randomUUID().replace(/-/g, '')

export function deviceUid(): string {
  const row = db.getFirstSync<{ value: string }>('SELECT value FROM device WHERE key = ?', 'uid')
  if (row) return row.value
  const id = 'phone-' + uid().slice(0, 12)
  db.runSync('INSERT INTO device (key, value) VALUES (?, ?)', 'uid', id)
  return id
}

export function saveEntry(e: Omit<LogEntry, 'synced'>): void {
  const now = new Date().toISOString()
  const dev = deviceUid()
  db.withTransactionSync(() => {
    db.runSync(
      `INSERT INTO events (uid, at, kind, subject_label, subject_uid, notes, lat, lon, accuracy_m, height_m, created_at, device_uid)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      e.uid, e.at, e.kind, e.subject_label, e.subject_uid ?? null, e.notes, e.lat, e.lon, e.accuracy_m, e.height_m ?? null, now, dev,
    )
    for (const m of e.media)
      db.runSync('INSERT INTO media (uid, event_uid, kind, path, created_at) VALUES (?, ?, ?, ?, ?)',
        m.uid, e.uid, m.kind, m.path, now)
  })
  kept()
}

type LogRow = {
  uid: string; at: string; kind: string; subject_label: string | null; subject_uid: string | null; notes: string | null
  lat: number | null; lon: number | null; accuracy_m: number | null; height_m: number | null; synced_at: string | null; refused: string | null
}
const withMedia = (rows: LogRow[]): LogEntry[] =>
  rows.map((r) => ({
    ...r,
    synced: !!r.synced_at, synced_at: r.synced_at,
    media: db.getAllSync<{ uid: string; kind: 'photo' | 'video'; path: string }>(
      'SELECT uid, kind, path FROM media WHERE event_uid = ?', r.uid),
  }))
export const recentEntries = (limit = 50): LogEntry[] => withMedia(db.getAllSync<LogRow>('SELECT * FROM events ORDER BY at DESC LIMIT ?', limit))

/** What this phone logged about one plant, oldest first, its photos as the files kept here. */
export function plantMoments(planting: string): { uid: string; at: string; kind: string; notes: string | null; origin: string; attrs: Record<string, unknown>; media: string[] }[] {
  return db.getAllSync<{ uid: string; at: string; kind: string; notes: string | null; height_m: number | null }>(
    'SELECT uid, at, kind, notes, height_m FROM events WHERE subject_uid = ? ORDER BY at', planting)
    .map((r) => ({ uid: r.uid, at: r.at, kind: r.kind, notes: r.notes, origin: 'manual', attrs: r.height_m != null ? { height_m: r.height_m } : {},
      media: db.getAllSync<{ path: string }>('SELECT path FROM media WHERE event_uid = ?', r.uid).map((m) => m.path) }))
}

/** What this phone logged about plants that the farm may not show yet: still to send, or sent after `asked`. */
export function freshMoments(asked: string | null): { planting: string; uid: string; at: string; kind: string }[] {
  return db.getAllSync<{ planting: string; uid: string; at: string; kind: string }>(
    `SELECT subject_uid AS planting, uid, at, kind FROM events WHERE subject_uid IS NOT NULL AND refused IS NULL AND (synced_at IS NULL OR synced_at > ?) ORDER BY +at`, asked ?? '')
}

/** The place of a record saved a moment ago, found after it was saved. Until then it waits here, not sent without it. */
const placing = new Set<string>()
export const waitForPlace = (id: string) => placing.add(id)
export function setEntryPlace(id: string, at: { lat: number; lon: number; acc: number | null } | null): void {
  if (at) db.runSync('UPDATE events SET lat = ?, lon = ?, accuracy_m = ? WHERE uid = ? AND synced_at IS NULL', at.lat, at.lon, at.acc, id)
  placing.delete(id)
}
/** Take out a record that hasn't gone to the farm yet (or that it said no to). Returns its photos' files. */
export function forgetEntry(id: string): string[] {
  const files = db.getAllSync<{ path: string }>('SELECT path FROM media WHERE event_uid = ?', id).map((m) => m.path)
  const r = db.runSync('DELETE FROM events WHERE uid = ? AND synced_at IS NULL', id)
  if (!r.changes) return []
  db.runSync('DELETE FROM media WHERE event_uid = ?', id)
  return files
}

// ---------------------------------------------------------------- sync support

db.execSync(`
  CREATE TABLE IF NOT EXISTS plants (
    uid TEXT PRIMARY KEY, label TEXT NOT NULL, species TEXT, lat REAL, lon REAL);
  CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
`)

export function getSetting(key: string): string | null {
  return db.getFirstSync<{ value: string }>('SELECT value FROM settings WHERE key = ?', key)?.value ?? null
}

export function setSetting(key: string, value: string): void {
  db.runSync('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', key, value)
}

export type Plant = { uid: string; label: string; species: string | null; lat: number | null; lon: number | null }

export function cachePlants(list: Plant[]): void {
  db.withTransactionSync(() => {
    db.runSync('DELETE FROM plants')
    for (const p of list)
      if (p.label) db.runSync('INSERT OR REPLACE INTO plants VALUES (?, ?, ?, ?, ?)', p.uid, p.label, p.species, p.lat, p.lon)
  })
}

export function plantCount(): number {
  return db.getFirstSync<{ n: number }>('SELECT count(*) AS n FROM plants')?.n ?? 0
}

export function searchPlants(q: string, limit = 6): Plant[] {
  const t = q.trim()
  if (!t) return []
  return db.getAllSync<Plant>(
    "SELECT * FROM plants WHERE label LIKE ? ORDER BY (label LIKE ?) DESC, length(label), label LIMIT ?",
    `%${t}%`, `${t}%`, limit)
}

/** Plants closest to a GPS position, with distance in metres. */
export function nearestPlants(lat: number, lon: number, limit = 3): (Plant & { metres: number })[] {
  const rows = db.getAllSync<Plant>('SELECT * FROM plants WHERE lat IS NOT NULL AND lon IS NOT NULL')
  const k = Math.cos((lat * Math.PI) / 180) * 111320
  return rows
    .map((p) => ({ ...p, metres: Math.hypot((p.lon! - lon) * k, (p.lat! - lat) * 110540) }))
    .sort((a, b) => a.metres - b.metres)
    .slice(0, limit)
}

export const unsyncedEntries = (): LogEntry[] =>
  withMedia(db.getAllSync<LogRow>('SELECT * FROM events WHERE synced_at IS NULL AND refused IS NULL ORDER BY at DESC').filter((r) => !placing.has(r.uid)))

export function unsyncedMedia(): { uid: string; path: string }[] {
  return db.getAllSync<{ uid: string; path: string }>('SELECT m.uid, m.path FROM media m JOIN events e ON e.uid = m.event_uid WHERE m.synced_at IS NULL AND m.refused IS NULL AND e.synced_at IS NOT NULL')
}

export function markEventsSynced(uids: string[]): void {
  const now = new Date().toISOString()
  db.withTransactionSync(() => {
    for (const u of uids) db.runSync('UPDATE events SET synced_at = ? WHERE uid = ?', now, u)
  })
}

export function markMediaSynced(uid: string): void {
  db.runSync('UPDATE media SET synced_at = ? WHERE uid = ?', new Date().toISOString(), uid)
}

export const eventRefused = (id: string, why: string) => {
  db.runSync('UPDATE events SET refused = ? WHERE uid = ?', why.slice(0, 300), id)
  db.runSync('UPDATE media SET refused = ? WHERE event_uid = ? AND synced_at IS NULL', why.slice(0, 300), id)
}
export const mediaRefused = (id: string, why: string) => db.runSync('UPDATE media SET refused = ? WHERE uid = ?', why.slice(0, 300), id)

export function pendingCount(): { events: number; media: number } {
  return {
    events: db.getFirstSync<{ n: number }>('SELECT count(*) AS n FROM events WHERE synced_at IS NULL AND refused IS NULL')?.n ?? 0,
    media: db.getFirstSync<{ n: number }>('SELECT count(*) AS n FROM media WHERE synced_at IS NULL AND refused IS NULL')?.n ?? 0,
  }
}

// ---------------------------------------------------------------- the map
// Shapes and plants made on this phone wait here until sync; the farm's own map (areas, lines, spots) is kept from
// the last sync so it shows offline in the field.
db.execSync(`
  CREATE TABLE IF NOT EXISTS shapes (
    uid TEXT PRIMARY KEY, tbl TEXT NOT NULL, layer TEXT NOT NULL, name TEXT, notes TEXT, geometry TEXT NOT NULL,
    how TEXT, accuracy_m REAL, at TEXT NOT NULL, synced_at TEXT, refused TEXT);
  CREATE TABLE IF NOT EXISTS new_plants (
    planting_uid TEXT PRIMARY KEY, spot_uid TEXT NOT NULL, species TEXT NOT NULL, variety TEXT, count INTEGER,
    planted_on TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, accuracy_m REAL, notes TEXT,
    at TEXT NOT NULL, synced_at TEXT, refused TEXT);
  CREATE TABLE IF NOT EXISTS farm_map (key TEXT PRIMARY KEY, value TEXT NOT NULL);
`)

export type Geo = { type: 'Point' | 'LineString' | 'Polygon'; coordinates: any }
export type Shape = { uid: string; tbl: 'areas' | 'lines' | 'spots'; layer: string; name: string | null; notes: string | null; geometry: Geo; how: string | null; accuracy_m: number | null; at: string; synced: boolean; refused: string | null }
/** What else the desktop's form asks, kept as JSON (column `extra`) and sent as it is: the computer reads each. */
export type PlantExtra = { place?: boolean; how?: 'gps' | 'tapped'; source?: string; mother_uid?: string; support_uid?: string; support?: 'none'; height_m?: number; health?: 'Healthy' | 'Stressed'; nickname?: string }
export type NewPlant = { planting_uid: string; spot_uid: string; species: string; variety: string | null; count: number; planted_on: string; lat: number; lon: number; accuracy_m: number | null; notes: string | null; extra?: PlantExtra; at: string; synced: boolean; synced_at: string | null; refused: string | null }

export function saveShape(x: Omit<Shape, 'synced' | 'refused' | 'at'>): void {
  db.runSync('INSERT OR REPLACE INTO shapes (uid, tbl, layer, name, notes, geometry, how, accuracy_m, at) VALUES (?,?,?,?,?,?,?,?,?)',
    x.uid, x.tbl, x.layer, x.name, x.notes, JSON.stringify(x.geometry), x.how, x.accuracy_m, new Date().toISOString())
  kept()
}

if (!db.getAllSync<{ name: string }>('PRAGMA table_info(new_plants)').some((c) => c.name === 'extra'))
  db.execSync('ALTER TABLE new_plants ADD COLUMN extra TEXT')

export function savePlant(x: Omit<NewPlant, 'synced' | 'synced_at' | 'refused' | 'at'>): void {
  db.runSync('INSERT INTO new_plants (planting_uid, spot_uid, species, variety, count, planted_on, lat, lon, accuracy_m, notes, extra, at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
    x.planting_uid, x.spot_uid, x.species, x.variety, x.count, x.planted_on, x.lat, x.lon, x.accuracy_m, x.notes, x.extra ? JSON.stringify(x.extra) : null, new Date().toISOString())
  kept()
}

type ShapeRow = Omit<Shape, 'geometry' | 'synced'> & { geometry: string; synced_at: string | null }
type PlantRow = Omit<NewPlant, 'synced' | 'extra'> & { extra: string | null; synced_at: string | null }

export function localShapes(onlyUnsynced = false): Shape[] {
  return db.getAllSync<ShapeRow>(`SELECT * FROM shapes ${onlyUnsynced ? 'WHERE synced_at IS NULL AND refused IS NULL' : ''} ORDER BY at DESC`)
    .map((r) => ({ ...r, geometry: JSON.parse(r.geometry), synced: !!r.synced_at }))
}

export function localPlants(onlyUnsynced = false): NewPlant[] {
  return db.getAllSync<PlantRow>(`SELECT * FROM new_plants ${onlyUnsynced ? 'WHERE synced_at IS NULL AND refused IS NULL' : ''} ORDER BY at DESC`)
    .map((r) => ({ ...r, extra: r.extra ? (JSON.parse(r.extra) as PlantExtra) : undefined, synced: !!r.synced_at }))
}

export function removeLocalShape(uid: string): void {
  db.runSync('DELETE FROM shapes WHERE uid=? AND synced_at IS NULL', uid)
  db.runSync('DELETE FROM new_plants WHERE planting_uid=? AND synced_at IS NULL', uid)
  kept()
}

/** `sent`: the plants as they were sent. One moved here while it was on its way is sent again as a move. */
export function markMapSynced(accepted: string[], refused: Record<string, string>, sent: NewPlant[] = []): void {
  const moved = sent.filter((p) => accepted.includes(p.planting_uid)).map((p) => [p, localPlants(true).find((x) => x.planting_uid === p.planting_uid)] as const)
    .filter(([p, n]) => n && (n.lat !== p.lat || n.lon !== p.lon))
  const now = new Date().toISOString()
  db.withTransactionSync(() => {
    for (const u of accepted) {
      db.runSync('UPDATE shapes SET synced_at=? WHERE uid=?', now, u)
      db.runSync('UPDATE new_plants SET synced_at=? WHERE planting_uid=?', now, u)
    }
    for (const [u, why] of Object.entries(refused)) {
      db.runSync('UPDATE shapes SET refused=? WHERE uid=?', why, u)
      db.runSync('UPDATE new_plants SET refused=? WHERE planting_uid=?', why, u)
    }
  })
  for (const [, n] of moved) movePlant(n!.planting_uid, n!.species, { lon: n!.lon, lat: n!.lat, accuracy_m: n!.accuracy_m, how: n!.extra?.how ?? 'tapped' })
}

// Each part as it was last read: the plants' stories of a big farm are megabytes to parse, and every screen asks for them.
// Only cacheFarmMap writes this table, and it forgets what it writes, so a part read here is always the one kept. Every
// screen is given the same objects: they are read, never changed.
const parsed = new Map<string, unknown>()

export function cacheFarmMap(parts: Record<string, unknown>): void {
  db.withTransactionSync(() => {
    for (const [k, v] of Object.entries(parts)) {
      if (v === undefined) continue      // a part the computer did not send: keep what the phone had
      const value = JSON.stringify(v)
      if (db.getFirstSync('SELECT 1 AS x FROM farm_map WHERE key = ? AND value = ?', k, value)) continue   // as it was
      parsed.delete(k)
      db.runSync('INSERT OR REPLACE INTO farm_map VALUES (?, ?)', k, value)
    }
  })
}

export function farmMap<T = unknown>(key: string): T | null {
  if (!parsed.has(key)) {
    const r = db.getFirstSync<{ value: string }>('SELECT value FROM farm_map WHERE key=?', key)
    if (!r) return null
    parsed.set(key, JSON.parse(r.value))
  }
  return parsed.get(key) as T
}

export function mapPending(): number {
  return (db.getFirstSync<{ n: number }>('SELECT (SELECT count(*) FROM shapes WHERE synced_at IS NULL AND refused IS NULL) + (SELECT count(*) FROM new_plants WHERE synced_at IS NULL AND refused IS NULL) AS n')?.n) ?? 0
}

// ---------------------------------------------------------------- the journal
// Written and changed here offline; sent to the computer at the next sync, where the farm file keeps every entry (and
// the earlier words of a changed one). The computer's recent entries, the farm's own days included, are kept here from
// the last sync so the diary can be read in the field.
db.execSync(`
  CREATE TABLE IF NOT EXISTS journal (
    uid TEXT PRIMARY KEY, at TEXT NOT NULL, day TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', kind TEXT,
    starred INTEGER NOT NULL DEFAULT 0, remote TEXT, pending TEXT, updated_at TEXT NOT NULL);
  CREATE INDEX IF NOT EXISTS ix_journal_day ON journal(day);
  CREATE TABLE IF NOT EXISTS journal_media (
    uid TEXT PRIMARY KEY, entry_uid TEXT NOT NULL, kind TEXT NOT NULL, path TEXT NOT NULL, taken TEXT,
    created_at TEXT NOT NULL, synced_at TEXT);
  CREATE INDEX IF NOT EXISTS ix_journal_media ON journal_media(entry_uid);
`)
// base: the computer's version of an entry (its rev) when this phone last saw it. A change or delete sends it back, so
// the computer can refuse one that would overwrite a newer change made elsewhere (laptop, server, another phone).
if (!db.getAllSync<{ name: string }>('PRAGMA table_info(journal)').some((c) => c.name === 'base'))
  db.execSync('ALTER TABLE journal ADD COLUMN base TEXT')
// refused: why the computer didn't take an entry. It stays here, is tried again at each sync, and holds nothing else back.
if (!db.getAllSync<{ name: string }>('PRAGMA table_info(journal)').some((c) => c.name === 'refused'))
  db.execSync('ALTER TABLE journal ADD COLUMN refused TEXT')
/** As `base` of an entry: this computer's farm doesn't have it (it came from another, or a newer copy), and it stays here. */
const ELSEWHERE = 'elsewhere'

export type RemoteMedia = { uid: string; name: string; kind: 'photo' | 'video'; caption?: string | null }
/** What the computer said about an entry at the last sync. */
export type Remote = { media: RemoteMedia[]; status?: string; reader?: string | null; partial?: boolean; edited?: boolean; questions?: number }
export type DiaryEntry = {
  uid: string; at: string; day: string; text: string; kind: 'written' | 'farm'; starred: boolean
  /** waiting to go to the computer: a new entry, a change, or a delete */
  pending: null | 'new' | 'change' | 'delete'
  remote: Remote | null
  /** the computer's version when this phone last saw it (null: never seen there, or an older computer) */
  base: string | null
  photos: { uid: string; kind: 'photo' | 'video'; path: string }[]
  /** when it was last written here: a change made while a sync is sending it is not lost */
  stamp: string
}
type DiaryRow = { uid: string; at: string; day: string; text: string; kind: string | null; starred: number; remote: string | null; pending: string | null; base: string | null; updated_at: string }

const pad = (n: number) => String(n).padStart(2, '0')
export { dayString, dayOfStamp }
/** A time as the farm file keeps a person's entry: the phone's own clock, with its offset ("…T07:30:00+05:30"). */
export function localStamp(d: Date): string {
  const off = -d.getTimezoneOffset()
  return `${dayString(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}${off >= 0 ? '+' : '-'}${pad(Math.floor(Math.abs(off) / 60))}:${pad(Math.abs(off) % 60)}`
}
function toEntry(r: DiaryRow): DiaryEntry {
  return {
    uid: r.uid, at: r.at, day: r.day, text: r.text, kind: r.kind === 'farm' ? 'farm' : 'written', starred: !!r.starred,
    pending: (r.pending as DiaryEntry['pending']) ?? null, remote: r.remote ? (JSON.parse(r.remote) as Remote) : null, base: r.base === ELSEWHERE ? null : r.base ?? null,
    photos: db.getAllSync<{ uid: string; kind: 'photo' | 'video'; path: string }>(
      'SELECT uid, kind, path FROM journal_media WHERE entry_uid = ? ORDER BY created_at', r.uid),
    stamp: r.updated_at,
  }
}

/** The entries of one month ("2026-12"), or of one day, newest first. Deleted ones waiting to go are left out. */
export function diaryEntries(month: string, day?: string | null): DiaryEntry[] {
  return db.getAllSync<DiaryRow>(
    `SELECT * FROM journal WHERE ${day ? 'day = ?' : 'day LIKE ?'} AND COALESCE(pending, '') != 'delete' ORDER BY day DESC, at DESC`,
    day ?? `${month}-%`).map(toEntry)
}

export function diaryEntry(uid: string): DiaryEntry | null {
  const r = db.getFirstSync<DiaryRow>('SELECT * FROM journal WHERE uid = ?', uid)
  return r ? toEntry(r) : null
}

/** For the month's calendar: which days have something written, the farm's own day, photos. */
export function diaryDays(month: string): Record<string, { written: number; farm: boolean; photos: boolean }> {
  const out: Record<string, { written: number; farm: boolean; photos: boolean }> = {}
  for (const e of diaryEntries(month)) {
    const d = (out[e.day] ??= { written: 0, farm: false, photos: false })
    if (e.kind === 'farm') d.farm = true
    else d.written++
    if (e.photos.length || e.remote?.media.length) d.photos = true
  }
  return out
}

/** Days in a row with something written, up to today (or yesterday, if today has nothing yet). */
export function diaryStreak(): number {
  const days = new Set(db.getAllSync<{ day: string }>(
    "SELECT DISTINCT day FROM journal WHERE kind IS NULL AND COALESCE(pending, '') != 'delete'").map((r) => r.day))
  const d = new Date()
  if (!days.has(dayString(d))) d.setDate(d.getDate() - 1)
  let n = 0
  while (days.has(dayString(d))) { n++; d.setDate(d.getDate() - 1) }
  return n
}

/** Write a new entry or change one: kept here at once, sent at the next sync. */
export function writeDiary(x: { uid?: string; at: string; text: string; starred: boolean; photos: { uid: string; kind: 'photo' | 'video'; path: string; taken?: string | null }[]; dropPhotos?: string[] }): string {
  const now = new Date().toISOString()
  // one deleted on the computer while it was open here: these words are a new entry, not one the computer would refuse
  const old = x.uid ? db.getFirstSync<{ pending: string | null }>('SELECT pending FROM journal WHERE uid = ?', x.uid) : null
  const id = old ? x.uid! : uid()
  db.withTransactionSync(() => {
    if (old) {
      db.runSync('UPDATE journal SET at = ?, day = ?, text = ?, starred = ?, pending = ?, updated_at = ?, refused = NULL WHERE uid = ?',
        x.at, dayOfStamp(x.at), x.text, x.starred ? 1 : 0, old.pending === 'new' ? 'new' : 'change', now, id)
    } else {
      db.runSync('INSERT INTO journal (uid, at, day, text, kind, starred, pending, updated_at) VALUES (?, ?, ?, ?, NULL, ?, ?, ?)',
        id, x.at, dayOfStamp(x.at), x.text, x.starred ? 1 : 0, 'new', now)
    }
    for (const m of x.photos)
      db.runSync('INSERT OR IGNORE INTO journal_media (uid, entry_uid, kind, path, taken, created_at) VALUES (?, ?, ?, ?, ?, ?)',
        m.uid, id, m.kind, m.path, m.taken ?? null, now)
    for (const m of x.dropPhotos ?? []) db.runSync('DELETE FROM journal_media WHERE uid = ? AND synced_at IS NULL', m)
  })
  kept()
  return id
}

export function starDiary(id: string, on: boolean): void {
  db.runSync("UPDATE journal SET starred = ?, pending = CASE WHEN pending = 'new' THEN 'new' ELSE 'change' END, updated_at = ?, refused = NULL WHERE uid = ?",
    on ? 1 : 0, new Date().toISOString(), id)
  kept()
}

/** Delete: an entry never sent just goes; one the computer has is deleted there at the next sync. */
export function dropDiary(id: string): string[] {
  const r = db.getFirstSync<{ pending: string | null }>('SELECT pending FROM journal WHERE uid = ?', id)
  if (!r) return []
  const files = db.getAllSync<{ path: string }>('SELECT path FROM journal_media WHERE entry_uid = ? AND synced_at IS NULL', id).map((m) => m.path)
  if (r.pending === 'new') {
    db.runSync('DELETE FROM journal_media WHERE entry_uid = ?', id)
    db.runSync('DELETE FROM journal WHERE uid = ?', id)
    return files
  }
  db.runSync("UPDATE journal SET pending = 'delete', updated_at = ?, refused = NULL WHERE uid = ?", new Date().toISOString(), id)
  kept()
  return []
}

/** An entry changed here but deleted on the computer meanwhile: it becomes a new entry (with its photos), so the words
 * written here are kept. Returns its new uid. */
export function rehomeDiary(old: string): string {
  const id = uid()
  db.withTransactionSync(() => {
    db.runSync("UPDATE journal SET uid = ?, pending = 'new', remote = NULL, base = NULL WHERE uid = ?", id, old)
    db.runSync('UPDATE journal_media SET entry_uid = ? WHERE entry_uid = ?', id, old)
  })
  return id
}

function inOne<T>(f: () => T): T { let r: T; db.withTransactionSync(() => { r = f() }); return r! }

/** The computer said no to this entry, and why. Changed here, it is asked again as a new one. */
export const diaryRefused = (id: string, why: string) => { db.runSync('UPDATE journal SET refused = ? WHERE uid = ?', why.slice(0, 300), id) }

/** This computer's farm is another one, or an older copy of this one. With `send`, the diary here goes to it once (an
 *  entry it has already, with the same words, stays one); else it only stays here. Nothing of it is taken for deleted. */
export function keepDiary(send: boolean): Resent[] {
  return inOne(() => {
    db.runSync('UPDATE journal SET remote = NULL, base = ? WHERE kind IS NULL AND pending IS NULL', ELSEWHERE)
    db.runSync("DELETE FROM journal WHERE kind = 'farm'")      // the farm's own days: this farm brings its own
    if (!send) return []
    const photos = db.getAllSync<Resent>("SELECT 'diary' AS of, uid, path FROM journal_media WHERE synced_at IS NOT NULL")
    db.runSync('UPDATE journal_media SET synced_at = NULL')
    db.runSync("UPDATE journal SET pending = 'new', base = NULL WHERE base = ? AND (text <> '' OR uid IN (SELECT entry_uid FROM journal_media))", ELSEWHERE)
    return photos
  })
}
/** A photo that goes to the farm once more: one no longer on the phone went before, so it is not "lost". */
export type Resent = { of: 'diary' | 'log' | 'record'; uid: string; path: string }

/** The farm came back from a backup made at `made` (null: not known): what went to it after that goes once more. It
 *  knows each by its uid, so what it still has is not doubled; a plant's change has none there, and only goes when it
 *  is surely newer than the backup, so it never undoes a later one. */
export function sendAgain(made: string | null): Resent[] {
  const ms = made ? Date.parse(made) : 0
  const from = (min: number) => (ms ? new Date(ms - min * 60000).toISOString() : '')
  return inOne(() => {
    const photos = [...db.getAllSync<Resent>("SELECT 'log' AS of, uid, path FROM media WHERE synced_at > ? AND refused IS NULL", from(1440)),
      ...db.getAllSync<Resent>("SELECT 'record' AS of, uid, photo AS path FROM records WHERE synced_at > ? AND photo_sent = 1 AND photo IS NOT NULL AND refused IS NULL", from(1440))]
    for (const x of ['events', 'media', 'shapes', 'new_plants']) db.runSync(`UPDATE ${x} SET synced_at = NULL WHERE synced_at > ? AND refused IS NULL`, from(1440))
    db.runSync("UPDATE records SET synced_at = NULL, photo_sent = 0 WHERE synced_at > ? AND refused IS NULL AND kind <> 'plant_edit'", from(1440))
    if (ms) db.runSync("UPDATE records SET synced_at = NULL WHERE synced_at > ? AND refused IS NULL AND kind = 'plant_edit'", from(0))
    return photos
  })
}

export function unsentDiary(): DiaryEntry[] {
  return db.getAllSync<DiaryRow>('SELECT * FROM journal WHERE pending IS NOT NULL ORDER BY at').map(toEntry)
}

/** `stamp` is the entry's updated_at when it was sent: changed here while it was on its way, it stays to send (as a
 * change, since the computer has it now). */
export function diarySent(id: string, gone = false, stamp?: string): void {
  if (gone) {
    db.runSync('DELETE FROM journal_media WHERE entry_uid = ?', id)
    db.runSync('DELETE FROM journal WHERE uid = ?', id)
  } else if (stamp) {
    db.runSync("UPDATE journal SET refused = NULL, pending = CASE WHEN updated_at = ? THEN NULL WHEN pending = 'new' THEN 'change' ELSE pending END WHERE uid = ?", stamp, id)
  } else db.runSync('UPDATE journal SET pending = NULL, refused = NULL WHERE uid = ?', id)
}

/** Photos to send: only those of entries the computer already has. */
export function unsentDiaryPhotos(): { uid: string; entry_uid: string; path: string; taken: string | null }[] {
  return db.getAllSync<{ uid: string; entry_uid: string; path: string; taken: string | null }>(
    "SELECT m.uid, m.entry_uid, m.path, m.taken FROM journal_media m JOIN journal j ON j.uid = m.entry_uid " +
    "WHERE m.synced_at IS NULL AND COALESCE(j.pending, '') NOT IN ('new', 'delete') AND COALESCE(j.base, '') <> 'elsewhere'")
}

export function diaryPhotoSent(id: string): void {
  db.runSync('UPDATE journal_media SET synced_at = ? WHERE uid = ?', new Date().toISOString(), id)
}

/** What waits to go. Not what the computer refused, nor a diary held back until the owner says which farm it belongs to. */
export function diaryPending(): number {
  if (getSetting('diary_held') === '1') return 0
  return (db.getFirstSync<{ n: number }>("SELECT (SELECT count(*) FROM journal WHERE pending IS NOT NULL AND refused IS NULL) + " +
    "(SELECT count(*) FROM journal_media m JOIN journal j ON j.uid = m.entry_uid WHERE m.synced_at IS NULL AND j.refused IS NULL AND COALESCE(j.base, '') <> 'elsewhere') AS n")?.n) ?? 0
}

type Pulled = { uid: string; at: string; day: string; text: string; kind: string; starred: boolean; rev?: string; status?: string; reader?: string | null
  partial?: boolean; edited?: boolean; media?: RemoteMedia[]; items?: { status: string }[] }

/** The computer's entries from `first` on: kept here, except where this phone has a change still to send. An entry no
 * longer on the computer (deleted there) goes from here too. Photos sent from here are shown from the computer after, so
 * their copies here can go: the files to delete are returned. */
export function cacheDiary(list: Pulled[], first: string): string[] {
  const now = new Date().toISOString()
  const files: string[] = []
  db.withTransactionSync(() => {
    const seen = new Set<string>()
    // what is here is read at once, and only what differs is written: hundreds of entries come at each sync, nearly all as they were
    const here = new Map(db.getAllSync<DiaryRow & { refused: string | null }>('SELECT * FROM journal WHERE day >= ? OR pending IS NOT NULL', first).map((r) => [r.uid, r]))
    const sent = new Set(db.getAllSync<{ uid: string }>('SELECT DISTINCT entry_uid AS uid FROM journal_media WHERE synced_at IS NOT NULL').map((r) => r.uid))
    for (const e of list) {
      seen.add(e.uid)
      const mine = here.get(e.uid)
      if (mine?.pending) continue
      const remote: Remote = { media: e.media ?? [], status: e.status, reader: e.reader ?? null, partial: !!e.partial, edited: !!e.edited,
        questions: (e.items ?? []).filter((i) => i.status === 'question').length }
      const r = { at: e.at, day: e.day, text: e.text ?? '', kind: e.kind === 'farm' ? 'farm' : null, starred: e.starred ? 1 : 0, remote: JSON.stringify(remote), base: e.rev ?? null, refused: null }
      if (!mine || (Object.keys(r) as (keyof typeof r)[]).some((k) => mine[k] !== r[k]))
        db.runSync('INSERT OR REPLACE INTO journal (uid, at, day, text, kind, starred, remote, pending, updated_at, base) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)',
          e.uid, r.at, r.day, r.text, r.kind, r.starred, r.remote, now, r.base)
      if (!sent.has(e.uid)) continue
      // a photo sent from this phone is now on the computer (and in remote.media): stop showing the local copy twice
      files.push(...db.getAllSync<{ path: string }>('SELECT path FROM journal_media WHERE entry_uid = ? AND synced_at IS NOT NULL', e.uid).map((m) => m.path))
      db.runSync('DELETE FROM journal_media WHERE entry_uid = ? AND synced_at IS NOT NULL', e.uid)
    }
    for (const r of here.values())
      if (r.day >= first && !r.pending && r.base !== ELSEWHERE && !seen.has(r.uid)) {
        files.push(...db.getAllSync<{ path: string }>('SELECT path FROM journal_media WHERE entry_uid = ?', r.uid).map((m) => m.path))
        db.runSync('DELETE FROM journal_media WHERE entry_uid = ?', r.uid)
        db.runSync('DELETE FROM journal WHERE uid = ?', r.uid)
      }
  })
  return files
}

/** The kinds of plant on this phone's copy of the farm, most first. */
export function kindCounts(limit = 5): { kind: string; n: number }[] {
  return db.getAllSync<{ kind: string; n: number }>(
    "SELECT species AS kind, COUNT(*) AS n FROM plants WHERE species IS NOT NULL AND species <> '' GROUP BY species ORDER BY n DESC LIMIT ?", limit)
}

/** What was logged on this phone in the last days, a count a day (oldest first). */
export function logDays(days = 7): number[] {
  const want = lastDays(days, new Date())
  // the times are UTC: two days more than asked are read, then counted by this phone's day
  const at = db.getAllSync<{ at: string }>('SELECT at FROM events WHERE at >= ?', lastDays(days + 2, new Date())[0]).map((r) => dayOfStamp(r.at))
  return want.map((d) => at.filter((x) => x === d).length)
}

// ---- harvests, work days and expenses made on the phone: kept here, sent to the computer's registers at sync.
// Each has the phone's own uid, so sending one again (a sync cut short) never makes a second on the computer.
db.execSync(`
  CREATE TABLE IF NOT EXISTS records (
    uid TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL, photo TEXT, at TEXT NOT NULL,
    synced_at TEXT, photo_sent INTEGER NOT NULL DEFAULT 0, refused TEXT);
  CREATE TABLE IF NOT EXISTS done_tasks (uid TEXT PRIMARY KEY, at TEXT NOT NULL, synced_at TEXT);
`)

export type RecordKind = 'harvest_lots' | 'work_days' | 'expenses' | 'plant_edit'
export type PhoneRecord = { uid: string; kind: RecordKind; body: Record<string, unknown>; photo: string | null; at: string; synced: boolean; photoSent: boolean; refused: string | null; synced_at?: string | null }

export function saveRecord(kind: RecordKind, body: Record<string, unknown>, photo: string | null): string {
  const id = kind === 'expenses' ? Crypto.randomUUID() : uid()     // the computer's receipt route wants an expense's id in that form
  db.runSync('INSERT INTO records (uid, kind, body, photo, at) VALUES (?, ?, ?, ?, ?)', id, kind, JSON.stringify({ ...body, uid: id }), photo, new Date().toISOString())
  kept()
  return id
}

const toRecord = (r: { uid: string; kind: RecordKind; body: string; photo: string | null; at: string; synced_at: string | null; photo_sent: number; refused: string | null }): PhoneRecord =>
  ({ uid: r.uid, kind: r.kind, body: JSON.parse(r.body), photo: r.photo, at: r.at, synced: !!r.synced_at, photoSent: !!r.photo_sent, refused: r.refused, synced_at: r.synced_at })

export function recentRecords(limit = 30): PhoneRecord[] {
  return db.getAllSync<Parameters<typeof toRecord>[0]>('SELECT * FROM records ORDER BY at DESC LIMIT ?', limit).map(toRecord)
}
/** Changes to plants made here and not on the computer yet, oldest first; with `sentAfter`, those sent since then. */
export function plantEdits(sentAfter?: string): { uid: string; planting: string; set: Record<string, unknown> }[] {
  return db.getAllSync<{ uid: string; body: string }>(`SELECT uid, body FROM records WHERE kind = 'plant_edit' AND ${sentAfter ? 'synced_at > ?' : 'synced_at IS NULL'} AND refused IS NULL ORDER BY at`, ...(sentAfter ? [sentAfter] : []))
    .map((r) => { const b = JSON.parse(r.body) as { planting: string; set: Record<string, unknown> }; return { uid: r.uid, planting: b.planting, set: b.set } })
}
/** Keep a change to a plant. One still to send for the same plant is joined, the later word standing. */
export function savePlantEdit(planting: string, name: string, set: Record<string, unknown>): void {
  let all = set
  for (const e of plantEdits().filter((x) => x.planting === planting).reverse()) {
    const old = { ...e.set }
    if (all.status === 'alive') { delete old.ended_on; delete old.end_reason }
    all = { ...old, ...all }
    forgetRecord(e.uid)
  }
  saveRecord('plant_edit', { planting, name, set: all }, null)
}
/** Put a plant where it really stands. One still to send here just gets the right place; else it is a change like any other. */
export function movePlant(planting: string, name: string, at: { lon: number; lat: number; accuracy_m: number | null; how: 'gps' | 'tapped' }): void {
  const mine = localPlants(true).find((x) => x.planting_uid === planting)
  if (mine) db.runSync('UPDATE new_plants SET lat=?, lon=?, accuracy_m=?, extra=? WHERE planting_uid=? AND synced_at IS NULL',
    at.lat, at.lon, at.accuracy_m, JSON.stringify({ ...mine.extra, how: at.how }), planting)
  else savePlantEdit(planting, name, { move: at })
  kept()
}
/** A change to this plant the computer said no to, and why. */
export function refusedEdit(planting: string): { uid: string; why: string } | null {
  const r = db.getAllSync<{ uid: string; body: string; refused: string }>("SELECT uid, body, refused FROM records WHERE kind = 'plant_edit' AND refused IS NOT NULL ORDER BY at DESC")
    .find((x) => (JSON.parse(x.body) as { planting: string }).planting === planting)
  return r ? { uid: r.uid, why: r.refused } : null
}
/** Records still to send, and sent ones whose photo isn't on the computer yet. */
export function unsentRecords(): PhoneRecord[] {
  return db.getAllSync<Parameters<typeof toRecord>[0]>(
    'SELECT * FROM records WHERE refused IS NULL AND (synced_at IS NULL OR (photo IS NOT NULL AND photo_sent = 0)) ORDER BY at').map(toRecord)
}
export const recordSent = (id: string) => db.runSync('UPDATE records SET synced_at = ? WHERE uid = ?', new Date().toISOString(), id)
export const recordPhotoSent = (id: string) => db.runSync('UPDATE records SET photo_sent = 1 WHERE uid = ?', id)
export const recordRefused = (id: string, why: string) => db.runSync('UPDATE records SET refused = ? WHERE uid = ?', why.slice(0, 300), id)
export const forgetRecord = (id: string) => db.runSync('DELETE FROM records WHERE uid = ? AND synced_at IS NULL', id)
export const recordsPending = () => db.getFirstSync<{ n: number }>('SELECT count(*) AS n FROM records WHERE refused IS NULL AND (synced_at IS NULL OR (photo IS NOT NULL AND photo_sent = 0))')?.n ?? 0

/** A task ticked done on the phone, told to the computer at the next sync. */
export const tickTask = (id: string) => { db.runSync('INSERT OR IGNORE INTO done_tasks (uid, at) VALUES (?, ?)', id, new Date().toISOString()); kept() }
export const tickedTasks = (): string[] => db.getAllSync<{ uid: string }>('SELECT uid FROM done_tasks').map((r) => r.uid)
export const unsentTicks = (): { uid: string; at: string }[] => db.getAllSync<{ uid: string; at: string }>('SELECT uid, at FROM done_tasks WHERE synced_at IS NULL')
export const tickSent = (id: string) => db.runSync('UPDATE done_tasks SET synced_at = ? WHERE uid = ?', new Date().toISOString(), id)
export const untickTask = (id: string) => { db.runSync('DELETE FROM done_tasks WHERE uid = ? AND synced_at IS NULL', id); kept() }
/** Ticks the farm was told before `asked`: its own list says now what is done, so a task opened again shows again. */
export const forgetTicks = (asked: string) => db.runSync('DELETE FROM done_tasks WHERE synced_at IS NOT NULL AND synced_at < ?', asked)

// ---- the diary in a backup (src/simple/backup.ts): entries and their photos, photos by their path under Documents
export type DiaryDump = { journal: Record<string, unknown>[]; media: Record<string, unknown>[] }
export function diaryDump(docRoot: string): DiaryDump {
  const rel = (p: string) => { const i = p.indexOf(docRoot); return i >= 0 ? p.slice(i + docRoot.length) : p.replace(/^.*\/(journal\/[^/]+)$/, '$1') }
  return {
    journal: db.getAllSync<Record<string, unknown>>('SELECT * FROM journal'),
    media: db.getAllSync<{ path: string } & Record<string, unknown>>('SELECT * FROM journal_media').map((m) => ({ ...m, path: rel(m.path) })),
  }
}
/** Entries from a backup that this phone lacks (by uid); photo paths made this phone's. Nothing here is changed. */
export function takeDiary(d: DiaryDump, docRoot: string): number {
  let n = 0
  const put = (table: string, r: Record<string, unknown>) => {
    const mine = new Set(db.getAllSync<{ name: string }>(`PRAGMA table_info(${table})`).map((c) => c.name))
    const cols = Object.keys(r).filter((k) => mine.has(k))
    const res = db.runSync(`INSERT OR IGNORE INTO ${table} (${cols.join(',')}) VALUES (${cols.map(() => '?').join(',')})`,
      cols.map((k) => r[k] as SQLite.SQLiteBindValue))
    n += res.changes
  }
  db.withTransactionSync(() => {
    for (const r of d.journal) put('journal', r)
    for (const m of d.media) put('journal_media', { ...m, path: docRoot + String(m.path) })
  })
  return n
}
