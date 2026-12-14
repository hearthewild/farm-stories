// The phone and a computer, both ways (engine/farmstories/phonefarm.py changed_since / take): each side sends the
// Simple rows changed since it last looked; the newer change of a row wins on both; removals travel as deleted_at.
import type { FarmDb, Val } from './store.ts'

export const SIMPLE_TABLES = ['workers', 'work_days', 'harvest_lots', 'expenses'] as const
export type Batch = { since: string; stamp: string; tables: Record<string, { cols: string[]; rows: Val[][] }> }

const colsOf = (db: FarmDb, t: string) => db.all<{ name: string }>(`PRAGMA table_info("${t}")`).map((r) => r.name).filter((c) => c !== 'fid')

export function changedSince(db: FarmDb, since = ''): Batch {
  const out: Batch = { since, stamp: since, tables: {} }
  for (const t of SIMPLE_TABLES) {
    const cols = colsOf(db, t)
    const rows = db.all<Record<string, Val>>(`SELECT ${cols.map((c) => `"${c}"`).join(',')} FROM "${t}" WHERE updated_at >= ? ORDER BY updated_at`, [since])
    if (!rows.length) continue
    out.tables[t] = { cols, rows: rows.map((r) => cols.map((c) => r[c] ?? null)) }
    for (const r of rows) if (String(r.updated_at) > out.stamp) out.stamp = String(r.updated_at)
  }
  return out
}

export function take(db: FarmDb, got: Batch): { added: number; changed: number; kept: number } {
  const n = { added: 0, changed: 0, kept: 0 }
  db.tx(() => {
    for (const [t, data] of Object.entries(got.tables ?? {})) {
      if (!(SIMPLE_TABLES as readonly string[]).includes(t)) continue
      const mine = new Set(colsOf(db, t))
      const cols = data.cols.filter((c) => mine.has(c))
      if (!cols.includes('uid') || !cols.includes('updated_at')) continue
      const idx = cols.map((c) => data.cols.indexOf(c))
      for (const row of data.rows) {
        const vals = idx.map((i) => row[i] ?? null)
        const rec = Object.fromEntries(cols.map((c, i) => [c, vals[i]]))
        if (typeof rec.uid !== 'string' || !/^[A-Za-z0-9_-]{1,64}$/.test(rec.uid)) continue
        const have = db.get<{ updated_at: string | null }>(`SELECT updated_at FROM "${t}" WHERE uid = ?`, [rec.uid])
        if (!have) {
          db.run(`INSERT INTO "${t}" (${cols.map((c) => `"${c}"`).join(',')}) VALUES (${cols.map(() => '?').join(',')})`, vals)
          n.added++
        } else if (String(rec.updated_at ?? '') > String(have.updated_at ?? '')) {
          const sets = cols.filter((c) => c !== 'uid')
          db.run(`UPDATE "${t}" SET ${sets.map((c) => `"${c}"=?`).join(',')} WHERE uid = ?`, [...sets.map((c) => rec[c]), rec.uid])
          n.changed++
        } else n.kept++
      }
    }
  })
  return n
}
