// A computer's farm for the tests of sharing: what engine/farmstories/phonefarm.py does with a phone's rows, over Node's
// SQLite. `old` is the engine up to 0.9.10, which a new phone must still share with.
import { changedSince, take, SIMPLE_TABLES, PLANT_TABLES, type Batch } from '../src/farm/both.ts'
import { createFarm, type FarmDb } from '../src/farm/store.ts'
import { nodeDb } from './nodedb.ts'

const iso = (ms: number) => new Date(ms).toISOString().slice(0, 19) + 'Z'
export class Hub {
  db: FarmDb
  old: boolean
  restored: string
  constructor(old = false, db: FarmDb = nodeDb(), restored = '') {
    this.db = db; this.old = old; this.restored = restored
    if (!db.get("SELECT 1 AS x FROM sqlite_master WHERE name = 'farm_meta'")) createFarm(db, { name: 'Test', device: 'pc', timezone: 'UTC' })
    db.exec('CREATE TABLE IF NOT EXISTS came (t TEXT, u TEXT, at TEXT, PRIMARY KEY (t, u)); CREATE TABLE IF NOT EXISTS ahead (t TEXT, u TEXT, stamp TEXT)')
  }
  async push(b: Batch): Promise<void> {
    const size = JSON.stringify(b).length
    if (this.old && size > 5 * 1024 * 1024) throw new Error('body too large')
    const now = iso(Date.now()), soon = iso(Date.now() + 5000)
    for (const [t, d] of Object.entries(b.tables)) {
      const u = d.cols.indexOf('uid'), at = d.cols.indexOf('updated_at')
      for (const row of d.rows) {
        const have = this.db.get<{ updated_at: string }>(`SELECT updated_at FROM "${t}" WHERE uid = ?`, [row[u]])?.updated_at
        const r = [...row], stamp = String(row[at])
        if (!this.old) {
          if (have && ((stamp > soon && b.again) || this.db.get('SELECT 1 AS x FROM ahead WHERE t = ? AND u = ? AND stamp = ?', [t, row[u], stamp]))) continue
          if (stamp > soon && stamp !== have) {
            this.db.run('INSERT INTO ahead VALUES (?,?,?)', [t, row[u], stamp])
            const next = have ? iso(Date.parse(have) + 1000) : now
            r[at] = next > now ? next : now
          }
        }
        const n = take(this.db, { since: '', stamp: '', tables: { [t]: { cols: d.cols, rows: [r] } } })
        if (n.added + n.changed) this.db.run('INSERT OR REPLACE INTO came VALUES (?,?,?)', [t, row[u], now])
      }
    }
  }
  async pull(since: string): Promise<Batch & { plants: number }> {
    const now = iso(Date.now())
    if (!this.old && since > iso(Date.now() + 5000)) since = ''
    const all = changedSince(this.db, ''), out: Batch = { since, stamp: since, tables: {} }
    const most = this.db.get<{ m: string | null }>('SELECT MAX(at) AS m FROM came')?.m ?? ''
    if (since && most > out.stamp) out.stamp = most
    for (const t of [...SIMPLE_TABLES, ...PLANT_TABLES]) {
      const d = all.tables[t]
      if (!d) continue
      const u = d.cols.indexOf('uid'), at = d.cols.indexOf('updated_at')
      const rows = d.rows.filter((r) => String(r[at]) >= since || !!this.db.get('SELECT 1 AS x FROM came WHERE t = ? AND u = ? AND at >= ?', [t, r[u], since]))
      if (!rows.length) continue
      out.tables[t] = { cols: d.cols, rows }
      for (const r of rows) if (String(r[at]) > out.stamp) out.stamp = String(r[at])
    }
    if (!this.old && out.stamp > now) out.stamp = now
    return JSON.parse(JSON.stringify({ ...out, plants: 2, ...(this.old ? {} : { restored: this.restored }) }))
  }
}
