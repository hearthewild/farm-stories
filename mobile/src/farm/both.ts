// The phone and a computer, both ways (engine/farmstories/phonefarm.py changed_since / take): each side sends the
// Simple rows changed since it last looked; the newer change of a row wins on both; removals travel as deleted_at.
import type { FarmDb, Val } from './store.ts'
import { geoToHex, hexToGeo } from './geom.ts'

export const SIMPLE_TABLES = ['workers', 'work_days', 'harvest_lots', 'expenses'] as const
// Lite's plants (docs/studies/LITE-PLANTS.md). The phone sends only plant points and plant notes of the shared tables;
// it takes the computer's lines and other points too (valves, tanks), only to show on Lite's map.
export const PLANT_TABLES = ['species', 'areas', 'spots', 'plantings', 'events', 'lines'] as const
// Lite draws the farm's map too (walked or tapped areas, lines and points), so all of them go; of the events, plant notes
const ONLY: Record<string, string> = { events: "subject_type = 'planting'" }
const TABLES: readonly string[] = [...SIMPLE_TABLES, ...PLANT_TABLES]
export type Batch = { since: string; stamp: string; tables: Record<string, { cols: string[]; rows: Val[][] }> }

const colsOf = (db: FarmDb, t: string) => db.all<{ name: string }>(`PRAGMA table_info("${t}")`).map((r) => r.name).filter((c) => c !== 'fid')

export function changedSince(db: FarmDb, since = ''): Batch {
  const out: Batch = { since, stamp: since, tables: {} }
  for (const t of TABLES) {
    const cols = colsOf(db, t)
    if (!cols.length) continue
    // geometry leaves SQLite as hex and travels as GeoJSON
    const sel = cols.map((c) => (c === 'geom' ? `hex("geom") AS "geom"` : `"${c}"`)).join(',')
    const rows = db.all<Record<string, Val>>(`SELECT ${sel} FROM "${t}" WHERE updated_at >= ?${ONLY[t] ? ` AND ${ONLY[t]}` : ''} ORDER BY updated_at`, [since])
    if (!rows.length) continue
    out.tables[t] = { cols, rows: rows.map((r) => cols.map((c) => (c === 'geom' ? (hexToGeo(r.geom as string) as unknown as Val) : r[c] ?? null))) }
    for (const r of rows) if (String(r.updated_at) > out.stamp) out.stamp = String(r.updated_at)
  }
  return out
}

export function take(db: FarmDb, got: Batch): { added: number; changed: number; kept: number } {
  const n = { added: 0, changed: 0, kept: 0 }
  db.tx(() => {
    for (const [t, data] of Object.entries(got.tables ?? {})) {
      if (!TABLES.includes(t)) continue
      const mine = new Set(colsOf(db, t))
      const cols = data.cols.filter((c) => mine.has(c))
      if (!cols.includes('uid') || !cols.includes('updated_at')) continue
      const idx = cols.map((c) => data.cols.indexOf(c))
      for (const row of data.rows) {
        const vals = idx.map((i) => row[i] ?? null)
        const rec = Object.fromEntries(cols.map((c, i) => [c, vals[i]]))
        if (typeof rec.uid !== 'string' || !/^[A-Za-z0-9_-]{1,64}$/.test(rec.uid)) continue
        if (t === 'events' && rec.subject_type !== 'planting') continue
        const g = cols.indexOf('geom')
        if (g >= 0) {
          const geo = vals[g] as unknown
          let h: string | null = null
          try { h = geo && typeof geo === 'object' ? geoToHex(geo as { type: string; coordinates: unknown }) : null } catch { h = null }
          vals[g] = h; rec.geom = h
        }
        const ph = (c: string) => (c === 'geom' ? 'unhex(?)' : '?')
        const have = db.get<{ updated_at: string | null }>(`SELECT updated_at FROM "${t}" WHERE uid = ?`, [rec.uid])
        if (!have) {
          db.run(`INSERT INTO "${t}" (${cols.map((c) => `"${c}"`).join(',')}) VALUES (${cols.map(ph).join(',')})`, vals)
          n.added++
        } else if (String(rec.updated_at ?? '') > String(have.updated_at ?? '')) {
          const sets = cols.filter((c) => c !== 'uid')
          db.run(`UPDATE "${t}" SET ${sets.map((c) => `"${c}"=${ph(c)}`).join(',')} WHERE uid = ?`, [...sets.map((c) => rec[c]), rec.uid])
          n.changed++
        } else n.kept++
      }
    }
  })
  return n
}

// ---- two farms: a phone that made its own farm in Lite, then paired with a computer that keeps another
// (beta feedback, 14 Dec). Nothing moves between them until the phone's owner chooses: use the computer's farm (the
// phone's own is kept aside as a copy), add the phone's to it, or keep them apart.

/** How much the phone's farm holds, to say what a choice would move. Removed rows don't count. */
export function farmSize(db: FarmDb): { money: number; work: number; harvests: number; plants: number; map: number } {
  const n = (t: string, where = '') => {
    const cols = colsOf(db, t)
    if (!cols.length) return 0
    const alive = cols.includes('deleted_at') ? 'deleted_at IS NULL' : '1'
    return db.get<{ n: number }>(`SELECT COUNT(*) AS n FROM "${t}" WHERE ${alive}${where ? ` AND ${where}` : ''}`)?.n ?? 0
  }
  return {
    money: n('expenses'), work: n('work_days'), harvests: n('harvest_lots'), plants: n('plantings'),
    map: n('areas') + n('lines') + n('spots', "layer IS NOT 'plant_spot'"),
  }
}
export const isBare = (s: ReturnType<typeof farmSize>) => !s.money && !s.work && !s.harvests && !s.plants && !s.map

export type Join = 'start' | 'share' | 'join' | 'ask' | 'apart'
/** What a sync does with the phone's farm and this computer's.
 *  start: no farm on the phone yet, so it starts as the computer's.  share: they are the same farm.
 *  join: the phone's farm is bare (a name, nothing in it): it becomes the computer's without asking.
 *  ask: two farms, and nothing chosen.  apart: the owner chose to keep them apart from this computer's farm. */
export function joinOf(x: { hasFarm: boolean; bare: boolean; computer: string; joined: string | null; apart: string | null }): Join {
  if (!x.hasFarm) return 'start'
  if (x.joined === x.computer) return 'share'
  if (x.apart === x.computer) return 'apart'
  return x.bare ? 'join' : 'ask'
}
