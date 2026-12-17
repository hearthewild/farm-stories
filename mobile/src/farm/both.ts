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
/** `again`: rows sent before, to add where missing. `restored`: which restored backup the computer's farm is (older ones don't say). */
export type Batch = { since: string; stamp: string; tables: Record<string, { cols: string[]; rows: Val[][] }>; again?: boolean; restored?: string }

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

// ---- what was changed on this phone and has not reached the computer yet. Each such row is marked as it is written:
// finding them by time lost entries for good when the phone's clock and the computer's were minutes apart. At a sync a
// row goes with its time put right to the computer's clock, and never older than the version it was changed from.
// kind: 1 changed here; 0 perhaps not sent yet; -1 sent before; 2 too big for any computer (not tried again until it changes). base: the stamp of the version it was changed from.
const SKEW = 5                       // seconds: less than this between two clocks is nothing
const PIECE = 1_000_000              // letters in one batch: at most 3 MB in any script, the computer takes 5
const ROWS = 400
const iso = (ms: number) => new Date(ms).toISOString().slice(0, 19) + 'Z'
const later = (stamp: string, seconds: number) => { const t = Date.parse(stamp); return isNaN(t) ? stamp : iso(t + seconds * 1000) }
const most = (a: string, b: string) => (a > b ? a : b)
type Mark = { n: number; kind: number; base: string }

/** Mark every change from now on. Called each time the farm file is opened: the triggers are this connection's own. */
export function watch(db: FarmDb): void {
  db.exec('CREATE TABLE IF NOT EXISTS phone_marks (tbl TEXT NOT NULL, row TEXT NOT NULL, n INTEGER NOT NULL, kind INTEGER NOT NULL, base TEXT NOT NULL, PRIMARY KEY (tbl, row))')
  for (const t of TABLES) {
    if (!colsOf(db, t).length) continue
    const when = ONLY[t] ? ` WHEN NEW.${ONLY[t]}` : ''
    const mark = (base: string) => `INSERT INTO phone_marks (tbl, row, n, kind, base) VALUES ('${t}', NEW.uid, 1, 1, ${base})
      ON CONFLICT (tbl, row) DO UPDATE SET n = n + 1, base = CASE WHEN kind = 1 THEN base ELSE excluded.base END, kind = 1;`
    db.exec(`CREATE TEMP TRIGGER IF NOT EXISTS mark_new_${t} AFTER INSERT ON main."${t}"${when} BEGIN ${mark("''")} END;
      CREATE TEMP TRIGGER IF NOT EXISTS mark_change_${t} AFTER UPDATE ON main."${t}"${when} BEGIN ${mark("COALESCE(OLD.updated_at, '')")} END;`)
  }
}

/** How many entries made here have not reached the computer. A plant is its kind, its point and itself: one entry, not three. */
export function unsentRows(db: FarmDb): number {
  if (!db.get("SELECT 1 AS x FROM sqlite_master WHERE name = 'phone_marks'")) return 0
  const n = (where: string) => db.get<{ n: number }>(`SELECT COUNT(*) AS n FROM phone_marks WHERE kind = 1${where}`)?.n ?? 0
  return n(" AND tbl NOT IN ('species', 'spots')") || n('')
}

/** Mark every row to go once more. Rows older than `sent` went before; '' says nothing is known to have gone. */
export function markAll(db: FarmDb, sent = ''): void {
  db.tx(() => {
    for (const t of TABLES) if (colsOf(db, t).length)
      db.run(`INSERT OR IGNORE INTO phone_marks (tbl, row, n, kind, base) SELECT '${t}', uid, 1, CASE WHEN updated_at >= ? THEN 0 ELSE -1 END, '' FROM "${t}"${ONLY[t] ? ` WHERE ${ONLY[t]}` : ''}`, [sent])
  })
}

/** A row's stamp by the computer's clock. `ahead`: how far this phone's clock is ahead of it, in ms. */
function stampOf(m: Mark, stamp: string, ahead: number): string {
  const t = Date.parse(stamp)
  if (m.kind !== 1 || isNaN(t)) return stamp
  const next = m.base ? later(m.base, 1) : ''
  const now = iso(Date.now() - ahead), right = most(iso(t - ahead), next)
  return right > most(now, next) ? most(now, next) : right
}

type Sent = { t: string; uid: string; n: number; was: string; stamp: string }
/** The next rows to send, at most about PIECE letters; null when all have gone. `skip` gets a row too big for any computer. */
export function nextBatch(db: FarmDb, ahead: number, skip: Set<string>, piece = PIECE): { batch: Batch; rows: Sent[] } | null {
  for (const kind of [1, 0, -1]) {
    const batch: Batch = { since: '', stamp: '', tables: {}, ...(kind < 0 ? { again: true } : {}) }
    const rows: Sent[] = []
    let size = 0
    for (const t of TABLES) {
      const cols = colsOf(db, t)
      if (!cols.length || size >= piece) continue
      const sel = cols.map((c) => (c === 'geom' ? `hex(x."geom") AS "geom"` : `x."${c}"`)).join(',')
      const from = db.all<Record<string, Val>>(`SELECT m.n AS _n, m.base AS _base, ${sel} FROM phone_marks m JOIN "${t}" x ON x.uid = m.row
        WHERE m.tbl = ? AND m.kind = ? ORDER BY x.fid LIMIT ${ROWS + skip.size}`, [t, kind])
      for (const r of from) {
        const uid = String(r.uid), was = String(r.updated_at ?? ''), stamp = stampOf({ n: Number(r._n), kind, base: String(r._base) }, was, ahead)
        if (skip.has(`${t}/${uid}`)) continue
        const row = cols.map((c) => (c === 'geom' ? (hexToGeo(r.geom as string) as unknown as Val) : c === 'updated_at' ? stamp : r[c] ?? null))
        const long = JSON.stringify(row).length
        if (long > 1_500_000) { skip.add(`${t}/${uid}`); continue }   // it stays marked; the rest goes on
        if (size && size + long > piece) { size = piece; break }
        const to = (batch.tables[t] ??= { cols, rows: [] })
        to.rows.push(row)
        rows.push({ t, uid, n: Number(r._n), was, stamp })
        size += long
      }
    }
    if (rows.length) return { batch, rows }
  }
  return null
}

/** The computer has these rows: their marks go and they keep the stamp they went with. One changed here meanwhile stays to send. */
export function sentRows(db: FarmDb, rows: Sent[]): void {
  db.tx(() => {
    for (const r of rows) {
      const m = db.get<Mark>('SELECT n, kind, base FROM phone_marks WHERE tbl = ? AND row = ?', [r.t, r.uid])
      if (m?.n === r.n) {
        if (r.stamp !== r.was) db.run(`UPDATE "${r.t}" SET updated_at = ? WHERE uid = ?`, [r.stamp, r.uid])
        db.run('DELETE FROM phone_marks WHERE tbl = ? AND row = ?', [r.t, r.uid])
      } else if (m) db.run('UPDATE phone_marks SET base = ? WHERE tbl = ? AND row = ?', [most(m.base, r.stamp), r.t, r.uid])
    }
  })
}

/** One sync of the phone's farm with the computer's. What is kept between syncs: farm_marks (changes are marked; 'half': the first sending is not through),
 *  farm_pushed ('' sends everything once), farm_pulled, farm_plants, farm_copy (which restored backup the computer has). */
export async function exchange(db: FarmDb, kept: { get(k: string): string | null; set(k: string, v: string): void },
  net: { pull(since: string): Promise<Batch & { plants?: number }>; push(b: Batch): Promise<unknown> }, ahead: number, first: (Batch & { plants?: number }) | null = null): Promise<void> {
  if (Math.abs(ahead) < SKEW * 1000) ahead = 0
  const clock = () => iso(Date.now() - ahead)
  watch(db)
  for (let restored = false; ; restored = true) {
    // Until a computer has said it shares plants and its map (plants: 2), each sync sends and takes everything: a computer
    // updated later then gets this phone's plants, and this phone gets the plants the computer already had.
    // Both sides keep what they have and take only newer changes, so sending all again changes nothing else.
    const whole = kept.get('farm_plants') !== '2', sent = kept.get('farm_pushed') ?? '', marks = kept.get('farm_marks')
    // Also at the first sync since changes are marked (no farm_marks): what the clocks had lost comes right.
    if (!sent || !marks || (whole && marks === '1')) {
      markAll(db, whole ? '' : sent)
      kept.set('farm_pulled', '')
      kept.set('farm_pushed', clock())
      kept.set('farm_marks', 'half')   // until this sync is through; cut short, only what is still marked goes next time
    }
    const skip = new Set<string>()
    for (let b = nextBatch(db, ahead, skip); b; b = nextBatch(db, ahead, skip)) {   // cut short, the next sync goes on from here
      await net.push(b.batch)
      sentRows(db, b.rows)
    }
    for (const k of skip) { const [t, uid] = k.split('/'); db.run('UPDATE phone_marks SET kind = 2 WHERE tbl = ? AND row = ?', [t, uid]) }
    kept.set('farm_pushed', clock())
    const asked = later(clock(), -2)
    const theirs: Batch & { plants?: number } = first ?? await net.pull(kept.get('farm_pulled') ?? '')
    first = null
    // The computer's farm came back from a backup: it lacks what this phone sent since, so everything goes once more,
    // before its older rows are taken.
    const copy = theirs.restored === undefined ? '' : theirs.restored || '-', had = kept.get('farm_copy')
    if (copy && had && copy !== had && !restored) {
      kept.set('farm_pushed', '')
      kept.set('farm_copy', copy)
      continue
    }
    if (copy) kept.set('farm_copy', copy)
    take(db, theirs, ahead)
    kept.set('farm_pulled', theirs.stamp > asked ? asked : theirs.stamp)   // never past now: an older computer may say so
    if (theirs.plants) kept.set('farm_plants', String(theirs.plants))
    kept.set('farm_marks', '1')
    return
  }
}

/** Does this phone's row say something else than the one that came? */
function differs(db: FarmDb, t: string, cols: string[], rec: Record<string, Val>): boolean {
  const same = cols.filter((c) => c !== 'uid').map((c) => (c === 'geom' ? `COALESCE(hex("geom"), '') IS upper(COALESCE(?, ''))` : `"${c}" IS ?`)).join(' AND ')
  return !db.get(`SELECT 1 AS x FROM "${t}" WHERE uid = ? AND ${same}`, [rec.uid, ...cols.filter((c) => c !== 'uid').map((c) => rec[c])])
}

export function take(db: FarmDb, got: Batch, ahead = 0): { added: number; changed: number; kept: number } {
  const n = { added: 0, changed: 0, kept: 0 }
  const marked = !!db.get("SELECT 1 AS x FROM sqlite_master WHERE name = 'phone_marks'")
  const soon = iso(Date.now() - ahead + SKEW * 1000)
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
        const mine = marked ? db.get<Mark>('SELECT n, kind, base FROM phone_marks WHERE tbl = ? AND row = ?', [t, rec.uid]) : undefined
        const at = String(have?.updated_at ?? ''), now = mine ? stampOf(mine, at, ahead) : at
        // nothing changed here, and a stamp from a clock that was ahead: the computer's is the one that counts
        const wrong = marked && !mine && at > soon && at !== rec.updated_at
        // changed twice on the computer in one second, with a sync between: the same stamp, other words
        const twice = marked && !mine && !!have && at === String(rec.updated_at ?? '') && differs(db, t, cols, rec)
        if (!have) {
          db.run(`INSERT INTO "${t}" (${cols.map((c) => `"${c}"`).join(',')}) VALUES (${cols.map(ph).join(',')})`, vals)
          n.added++
        } else if (wrong || twice || String(rec.updated_at ?? '') > now) {
          const sets = cols.filter((c) => c !== 'uid')
          db.run(`UPDATE "${t}" SET ${sets.map((c) => `"${c}"=${ph(c)}`).join(',')} WHERE uid = ?`, [...sets.map((c) => rec[c]), rec.uid])
          n.changed++
        } else { n.kept++; continue }
        if (marked) db.run('DELETE FROM phone_marks WHERE tbl = ? AND row = ?', [t, rec.uid])   // it came from there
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

/** What the computer says about its farm (/sync/hello); an older one says only the name. */
export type Hello = { farm: string; farm_id?: string; restored?: { id: string; made?: string | null } }
/** Is it the farm this phone knew? `kept` is what it last heard: the farm's own id (a farm has the same name on a new
 *  computer, but not the same id) and which restored backup it was ('-': none). 'back': the same farm, from an older copy. */
export function whichFarm(hello: Hello, kept: { id: string | null; back: string | null; name: string | null }): 'same' | 'back' | 'other' {
  if (kept.id && hello.farm_id) {
    if (kept.id !== hello.farm_id) return 'other'
    return kept.back && kept.back !== (hello.restored?.id ?? '-') ? 'back' : 'same'
  }
  return kept.name && kept.name !== hello.farm ? 'other' : 'same'
}

/** The diary, when the computer's farm may not be the one it last went to. 'send': all of it goes to this farm once more
 *  (the same farm on a new computer, or the owner said in Lite that the two are one). 'stay': another farm, so the pages
 *  that went elsewhere stay on the phone and go nowhere. */
export function diaryGoes(hello: Hello, last: { id?: string; name: string } | null, join: Join): 'same' | 'send' | 'stay' {
  if (!last) return 'same'
  const ids = last.id && hello.farm_id
  if (ids ? last.id === hello.farm_id : last.name === hello.farm) return 'same'
  return last.name === hello.farm || join === 'share' ? 'send' : 'stay'
}

export type Join = 'start' | 'share' | 'join' | 'ask' | 'apart'
/** What a sync does with the phone's farm and this computer's.
 *  start: no farm on the phone yet, so it starts as the computer's.  share: they are the same farm.
 *  join: the phone's farm is bare (a name, nothing in it): it becomes the computer's without asking.
 *  ask: two farms, and nothing chosen.  apart: the owner chose to keep them apart from this computer's farm. */
export function joinOf(x: { hasFarm: boolean; bare: boolean; computer: string; joined: string | null; apart: string | null; id?: string; joinedId?: string | null }): Join {
  if (!x.hasFarm) return 'start'
  // the same name on both is not enough: another computer may keep another farm under it
  if (x.joined === x.computer && !(x.id && x.joinedId && x.id !== x.joinedId)) return 'share'
  if (x.apart === x.computer) return 'apart'
  return x.bare ? 'join' : 'ask'
}
