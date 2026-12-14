// The farm file on the phone: the same GeoPackage (SQLite) file the computer keeps, so a computer opens a phone's farm
// like any other farm, and moving the farm's home is copying one file. These modules only use the small `FarmDb` shape
// below, so the phone (expo-sqlite) and the tests (node:sqlite) run the same code. docs/studies/SIMPLE-PHONE.md
import { FARM_SQL } from './schema.gen.ts'

export type Val = string | number | null
export interface FarmDb {
  run(sql: string, args?: Val[]): void
  all<T = Record<string, Val>>(sql: string, args?: Val[]): T[]
  get<T = Record<string, Val>>(sql: string, args?: Val[]): T | undefined
  exec(sql: string): void
  /** Everything inside happens, or none of it does. */
  tx<T>(fn: () => T): T
}

/** The engine's time stamps: 2026-12-14T03:38:20Z (UTC, whole seconds). */
export const now = (): string => new Date().toISOString().slice(0, 19) + 'Z'

/** A new id in the engine's form: 32 hex letters (book.py), or with dashes for a bill (expenses.py). */
let fill = (b: Uint8Array): void => { globalThis.crypto.getRandomValues(b as Uint8Array<ArrayBuffer>) }
/** Where random bytes come from (the app gives expo-crypto's; Node has its own). */
export const setRandom = (f: (b: Uint8Array) => void): void => { fill = f }
export function newId(dashes = false): string {
  const b = new Uint8Array(16)
  fill(b)
  b[6] = (b[6] & 0x0f) | 0x40
  b[8] = (b[8] & 0x3f) | 0x80
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
  return dashes ? `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}` : h
}

/** Make an empty farm in `db` (a new, empty file): the engine's own SQL, then this farm's name, day and time zone. */
export function createFarm(db: FarmDb, x: { name: string; device: string; timezone: string }): void {
  const name = x.name.split(/\s+/).filter(Boolean).join(' ').slice(0, 80)
  if (!name) throw new Error('a farm needs a name')
  db.exec(FARM_SQL)
  db.tx(() => {
    for (const [k, v] of [['farm_name', name], ['created_at', now()], ['created_by_device', x.device], ['timezone', x.timezone]])
      db.run('INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)', [k, v])
  })
}

export const meta = (db: FarmDb, key: string): string | null =>
  db.get<{ value: string }>('SELECT value FROM farm_meta WHERE key = ?', [key])?.value ?? null

/** The schema version this app writes; a newer farm file needs a newer app. */
export const SCHEMA_VERSION = Number(/'schema_version','(\d+)'/.exec(FARM_SQL)?.[1] ?? 0)

export function canWrite(db: FarmDb): { ok: true } | { ok: false; why: string } {
  const v = Number(meta(db, 'schema_version') ?? 0)
  if (v > SCHEMA_VERSION) return { ok: false, why: 'This farm was saved by a newer Farm Stories. Update the app to keep writing in it.' }
  return { ok: true }
}

/** The farm's money: its base currency (farm_meta money.base, else INR). */
export function baseCurrency(db: FarmDb): string {
  try { return (JSON.parse(meta(db, 'money') ?? '{}').base as string) || 'INR' } catch { return 'INR' }
}
