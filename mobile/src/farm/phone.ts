// The farm file on this phone (expo-sqlite), and the app's mode. Simple is the farm on the phone: money, work and
// wages, harvests, the diary and backups. Advanced is everything else (the map, plants, water, sensors), which needs
// a computer: a phone on its own is Simple only. docs/studies/SIMPLE-PHONE.md
import * as SQLite from 'expo-sqlite'
import * as Crypto from 'expo-crypto'
import { Directory, File, Paths } from 'expo-file-system'
import { deviceUid, getSetting, setSetting } from '../db'
import { createFarm, setRandom, type FarmDb, type Val } from './store.ts'
import { unsentRows, watch } from './both.ts'

setRandom((b) => { b.set(Crypto.getRandomBytes(b.length)) })

export const FARM_FILE = 'farm.gpkg'
export const farmDir = () => new Directory(Paths.document, 'SQLite')
export const farmFile = () => new File(farmDir(), FARM_FILE)

let open: (FarmDb & { raw: SQLite.SQLiteDatabase }) | null = null
let opens = 0

function wrap(db: SQLite.SQLiteDatabase): FarmDb & { raw: SQLite.SQLiteDatabase } {
  let depth = 0
  return {
    raw: db,
    run: (sql, args = []) => { db.runSync(sql, args as SQLite.SQLiteBindValue[]) },
    all: <T,>(sql: string, args: Val[] = []) => db.getAllSync<T>(sql, args as SQLite.SQLiteBindValue[]),
    get: <T,>(sql: string, args: Val[] = []) => db.getFirstSync<T>(sql, args as SQLite.SQLiteBindValue[]) ?? undefined,
    exec: (sql) => db.execSync(sql),
    tx: (fn) => {
      const sp = `sp${depth++}`
      db.execSync(`SAVEPOINT ${sp}`)
      try { const r = fn(); db.execSync(`RELEASE ${sp}`); return r } catch (e) { db.execSync(`ROLLBACK TO ${sp}; RELEASE ${sp}`); throw e } finally { depth-- }
    },
  }
}

/** Is there a farm on this phone? */
export function hasFarm(): boolean {
  if (!farmFile().exists) return false
  // Opening the file creates it empty, so an empty file is "no farm yet", never an error.
  const db = farmDb()
  if (!db.get("SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = 'farm_meta'")) return false
  return !!db.get("SELECT value FROM farm_meta WHERE key = 'farm_name'")
}

export function farmDb(): FarmDb & { raw: SQLite.SQLiteDatabase } {
  if (!open) {
    const db = SQLite.openDatabaseSync(FARM_FILE)
    db.execSync('PRAGMA journal_mode = WAL; PRAGMA foreign_keys = OFF;')
    open = wrap(db)
    opens++
    // what is changed here is marked to send (farm/both.ts); a file with no farm yet gets it with the farm
    if (open.get("SELECT 1 AS x FROM sqlite_master WHERE name = 'farm_meta'")) watch(open)
  }
  return open
}

/** Goes up with every row written to the farm file, whoever writes it (a save, a sync), and when another file takes its
 *  place (a backup opened): the same answer means nothing read from it since has changed. */
export function farmVersion(): string {
  const n = farmDb().get<{ n: number }>('SELECT total_changes() AS n')!.n
  return `${opens}:${n}`
}

/** Close the farm file (before a restore replaces it). */
export function closeFarm(): void {
  if (open) { try { open.raw.closeSync() } catch { /* already */ } open = null }
}

export function startFarm(name: string): void {
  const db = farmDb()
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata'
  createFarm(db, { name, device: deviceUid(), timezone: tz })
  watch(db)
  setSetting('farm_home', 'phone')
}

/** Entries made on Lite's screens that the paired computer doesn't have yet; none when they don't share a farm. */
export const farmPending = (): number => (getSetting('farm_shared') === 'yes' && hasFarm() ? unsentRows(farmDb()) : 0)

// ---- the mode
export type Mode = 'simple' | 'advanced'
export const paired = (): boolean => !!getSetting('laptop_address') && !!getSetting('pairing_code')
/** A phone that synced with a computer before Simple mode came keeps the app it knew. */
export function mode(): Mode {
  const m = getSetting('mode')
  if (m === 'advanced' && paired()) return 'advanced'
  if (m === 'simple') return 'simple'
  // Decided once and kept: a sync that later starts a phone farm must not flip a paired phone into Simple.
  const d: Mode = paired() && !hasFarm() ? 'advanced' : 'simple'
  setSetting('mode', d)
  return d
}
export function setMode(m: Mode): { ok: true } | { ok: false; why: string } {
  if (m === 'advanced' && !paired()) return { ok: false, why: 'Advanced needs a computer. Pair a computer first, then switch.' }
  setSetting('mode', m)
  listeners.forEach((f) => f())
  return { ok: true }
}
const listeners = new Set<() => void>()
export const onMode = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f) } }
