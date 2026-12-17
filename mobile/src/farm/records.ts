// Writing the farm's records on the phone, with the same rules as the computer (engine/farmstories/book.py and
// expenses.py): people and their day wages, work days and their pay, harvests, and money. A work day with a pay is
// also a Labour bill in the books, as on the computer, so labour is counted once. Removing marks a record deleted.
// mobile/tests/farm.test.ts checks these give the engine's own answers (mobile/tests/fixtures/simple-*.json).
import { baseCurrency, meta, newId, now, type FarmDb, type Val } from './store.ts'

type Body = Record<string, unknown>
type Row = Record<string, unknown> & { uid: string; attrs: Record<string, unknown> }
type Typ = 'text' | 'day' | 'num' | 'int' | 'bool'
type Field = [Typ, boolean, readonly string[] | null]

export const FATES = ['sold', 'kept', 'processed', 'given', 'lost', ''] as const
export const WORK_TASKS = ['weeding', 'planting', 'harvest', 'pruning', 'spraying', 'watering', 'mulching', 'manure',
  'building', 'fencing', 'nursery', 'repairs', 'other'] as const

const KINDS: Record<string, { order: string; fields: Record<string, Field> }> = {
  workers: { order: 'active DESC, lower(name)', fields: {
    name: ['text', true, null], role: ['text', false, null], day_wage: ['num', false, null],
    active: ['bool', false, null], notes: ['text', false, null] } },
  work_days: { order: 'day DESC, fid DESC', fields: {
    day: ['day', true, null], worker_uid: ['text', false, null], person: ['text', false, null], days: ['num', false, null],
    hours: ['num', false, null], task: ['text', false, null], area_uid: ['text', false, null], crop: ['text', false, null],
    wage: ['num', false, null], paid: ['bool', false, null], notes: ['text', false, null] } },
  harvest_lots: { order: 'day DESC, fid DESC', fields: {
    code: ['text', false, null], day: ['day', true, null], crop: ['text', true, null], species_uid: ['text', false, null],
    area_uid: ['text', false, null], planting_uid: ['text', false, null], weight_kg: ['num', false, null],
    count: ['int', false, null], grade: ['text', false, null], moisture_pct: ['num', false, null],
    fate: ['text', false, FATES], dry_kg: ['num', false, null], dried_on: ['day', false, null], notes: ['text', false, null] } },
}
export type Kind = keyof typeof KINDS & string

const say = (k: string) => k.replace(/_/g, ' ')
const has = (o: object, k: string) => Object.prototype.hasOwnProperty.call(o, k)
const isDay = (s: string) => /^\d{4}-\d{2}-\d{2}$/.test(s) && !isNaN(Date.parse(s + 'T00:00:00Z')) &&
  new Date(s + 'T00:00:00Z').toISOString().slice(0, 10) === s

/** Python's round(x, n): to the nearest, an exact half to the even digit. */
export function round(x: number, n = 0): number {
  const f = 10 ** n
  const y = x * f
  const r = Math.round(y)
  if (Math.abs(y - Math.trunc(y)) === 0.5 && r % 2 !== 0) return (r - 1) / f
  return Number((r / f).toFixed(n))
}

function day(v: unknown, name: string): string | null {
  if (v == null || v === '') return null
  const s = String(v).slice(0, 10)
  if (!isDay(s)) throw new Error(`${say(name)} should be a date like 2026-12-09`)
  return s
}

/** The farm's date today, in its own time zone (counts.today). */
export function farmToday(db: FarmDb, at: Date = new Date()): string {
  const tz = meta(db, 'timezone') || undefined
  try {
    if (tz && !/^[+-]\d\d:\d\d$/.test(tz)) return new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit' }).format(at)
  } catch { /* an unknown zone: the phone's own day below */ }
  if (tz && /^[+-]\d\d:\d\d$/.test(tz)) {
    const m = (tz[0] === '-' ? -1 : 1) * (Number(tz.slice(1, 3)) * 60 + Number(tz.slice(4)))
    return new Date(at.getTime() + m * 60000).toISOString().slice(0, 10)
  }
  const d = at
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/** The fields of `body` this kind keeps, checked and typed (book.clean). */
function clean(kind: Kind, body: Body, old?: Row): Record<string, Val> {
  const out: Record<string, Val> = {}
  for (const [k, [typ, req, choices]] of Object.entries(KINDS[kind].fields)) {
    if (!has(body, k)) {
      if (!old && req) throw new Error(`${say(k)} is needed`)
      continue
    }
    let v: unknown = body[k]
    if (typ === 'day') v = day(v, k)
    else if (typ === 'num' || typ === 'int') {
      if (v == null || v === '') v = null
      else {
        const f = Number(v)
        if (typeof v === 'boolean' || isNaN(f)) throw new Error(`${say(k)} should be a number`)
        v = typ === 'num' ? f : round(f)
      }
    } else if (typ === 'bool') v = [true, 1, '1', 'true', 'yes'].includes(v as never) ? 1 : 0
    else v = v == null ? null : String(v).trim() || null
    if (req && (v == null || v === '')) throw new Error(`${say(k)} is needed`)
    if (choices && v != null && v !== '' && !choices.includes(v as string))
      throw new Error(`${say(k)} can be: ${choices.filter(Boolean).join(', ')}`)
    out[k] = v as Val
  }
  if (body.attrs && typeof body.attrs === 'object' && !Array.isArray(body.attrs))
    out.attrs = JSON.stringify({ ...(old?.attrs ?? {}), ...(body.attrs as object) })
  return out
}

const parse = (s: unknown): Record<string, unknown> => {
  if (typeof s !== 'string' || !s.startsWith('{')) return {}
  try { return JSON.parse(s) } catch { return {} }
}

export function rows(db: FarmDb, kind: Kind, where = '', args: Val[] = [], most = -1): Row[] {
  return db.all<Record<string, Val>>(`SELECT * FROM ${kind} WHERE deleted_at IS NULL ${where ? 'AND ' + where : ''} ORDER BY ${KINDS[kind].order} LIMIT ?`, [...args, most])
    .map((r) => {
      const d: Record<string, unknown> = { ...r, attrs: parse(r.attrs) }
      for (const k of ['fid', 'created_at', 'device_uid', 'deleted_at']) delete d[k]
      return d as Row
    })
}
/** Every worker's name, also of one whose card was taken away since: what they did still says who did it. */
export const workerNames = (db: FarmDb) => new Map(db.all<{ uid: string; name: string }>('SELECT uid, name FROM workers').map((w) => [w.uid, w.name]))
export const one = (db: FarmDb, kind: Kind, uid: string | null | undefined): Row | undefined =>
  uid ? rows(db, kind, 'uid = ?', [uid])[0] : undefined

// ------------------------------------------------------------------ wages
type Rate = { from: string | null; wage: number }
const ratesOf = (w: Row | undefined): Rate[] =>
  (((w?.attrs ?? {}) as { rates?: unknown }).rates as Rate[] | undefined ?? []).filter((r) => r && typeof r === 'object' && r.wage != null)

/** The day wage agreed for `day`: the latest kept rate begun on or before it, else the day wage (book.wage_on). None
 *  once the day wage is taken away. */
export function wageOn(w: Row | undefined, d: string | null | undefined): number | null {
  if (w?.day_wage == null) return null
  const rates = ratesOf(w)
  if (d && rates.length) {
    const before = rates.filter((r) => (r.from ?? '') <= d)
    const pick = (xs: Rate[], better: (a: string, b: string) => boolean) => xs.reduce((a, b) => (better(b.from ?? '', a.from ?? '') ? b : a))
    if (before.length) return Number(pick(before, (a, b) => a > b).wage)
    return Number(pick(rates, (a, b) => a < b).wage)
  }
  return Number(w.day_wage)
}

const daysOf = (d: Record<string, unknown>) => Number(d.days || (d.hours ? Number(d.hours) / 8 : 1))

function beforeWorker(db: FarmDb, d: Record<string, Val>, old?: Row): void {
  const a: Record<string, unknown> = typeof d.attrs === 'string' && d.attrs.startsWith('{') ? JSON.parse(d.attrs) : { ...(old?.attrs ?? {}) }
  const since = String(a.rate_from ?? '').slice(0, 10)
  delete a.rate_from
  if (has(d, 'attrs')) d.attrs = JSON.stringify(a)
  const nw = d.day_wage, was = old?.day_wage
  if (!has(d, 'day_wage') || nw == null || (was != null && Number(was) === Number(nw))) return
  let rates = ratesOf({ attrs: a } as Row)
  if (old && was != null && !rates.length) rates.push({ from: null, wage: Number(was) })
  const when = isDay(since) ? since : old ? farmToday(db) : null
  rates = [...rates.filter((r) => r.from !== when), { from: when, wage: Number(nw) }]
  a.rates = rates.sort((x, y) => ((x.from ?? '') < (y.from ?? '') ? -1 : (x.from ?? '') > (y.from ?? '') ? 1 : 0))
  d.attrs = JSON.stringify(a)
}

export function workAreas(w: Record<string, unknown>): string[] {
  const a = typeof w.attrs === 'string' ? parse(w.attrs) : (w.attrs ?? {}) as Record<string, unknown>
  const xs = ((a.areas as unknown[]) ?? []).filter((u): u is string => typeof u === 'string' && !!u)
  return xs.length ? [...new Set(xs)] : w.area_uid ? [String(w.area_uid)] : []
}

function beforeWork(db: FarmDb, d: Record<string, Val>, old?: Row): void {
  const at = typeof d.attrs === 'string' && d.attrs.startsWith('{') ? JSON.parse(d.attrs) : {}
  if (has(at, 'areas')) {
    const xs = workAreas({ attrs: at })
    const known = new Set(xs.length ? db.all<{ uid: string }>(`SELECT uid FROM areas WHERE deleted_at IS NULL AND uid IN (${xs.map(() => '?').join(',')})`, xs).map((r) => r.uid) : [])
    if (xs.some((x) => !known.has(x))) throw new Error("a block it was spent on isn't on the farm map")
    at.areas = xs
    d.attrs = JSON.stringify(at)
    d.area_uid = xs[0] ?? null
  }
  const m: Record<string, unknown> = { ...(old ?? {}), ...d }
  if (!m.worker_uid && !m.person) throw new Error('say who worked')
  if (old && m.worker_uid && old.wage != null && m.wage != null && Number(m.wage) === Number(old.wage) &&
      ['days', 'hours', 'worker_uid', 'day'].some((k) => has(d, k) && d[k] !== (old[k] ?? null))) {
    const ow = old.worker_uid ? one(db, 'workers', String(old.worker_uid)) : undefined
    const orate = ow ? wageOn(ow, old.day as string) : null
    if (orate != null && Math.abs(Number(old.wage) - orate * daysOf(old)) < 0.01) m.wage = d.wage = null
  }
  // a day saved without pay stays so when something else about it changes, such as ticking Paid
  const moved = !old || ['wage', 'days', 'hours', 'worker_uid', 'day'].some((k) => has(d, k) && d[k] !== (old[k] ?? null))
  if (moved && m.worker_uid && (m.wage == null || m.wage === '')) {
    const rate = wageOn(one(db, 'workers', String(m.worker_uid)), m.day as string)
    if (rate != null) d.wage = round(rate * daysOf(m), 2)
  }
  if (!old && m.days == null && m.hours == null) d.days = 1.0
}

function beforeLot(db: FarmDb, d: Record<string, Val>, old?: Row): void {
  const fresh = has(d, 'weight_kg') ? d.weight_kg : old?.weight_kg
  const dry = has(d, 'dry_kg') ? d.dry_kg : old?.dry_kg
  if (dry != null) {
    if (Number(dry) <= 0) throw new Error('the dry weight must be more than 0 kg')
    if (fresh != null && Number(dry) > Number(fresh)) throw new Error("the dry weight can't be more than the weight when it was picked")
    if (!d.dried_on && !old?.dried_on) d.dried_on = farmToday(db)
  }
  const picked = (d.day || old?.day) as string | undefined, dried = (d.dried_on || old?.dried_on) as string | undefined
  if (dry != null && picked && dried && dried < picked) throw new Error("it can't be dried before it was picked")
  if (!old && !d.code) {
    const y = String(d.day ?? '').slice(0, 4)
    const n = db.get<{ n: number }>('SELECT count(*) AS n FROM harvest_lots WHERE substr(day,1,4) = ?', [y])?.n ?? 0
    d.code = `H${y}-${String(n + 1).padStart(3, '0')}`
  }
}

const TASK_TO_BILL: Record<string, string> = { spraying: 'spray', weeding: 'weeding', planting: 'planting', harvest: 'harvest' }

/** A work day with a pay is a Labour bill too (book._after_work). */
function afterWork(db: FarmDb, w: Row): void {
  if (!w.wage) { mirror(db, w.uid, null); return }
  const who = (w.worker_uid ? (w.person || workerNames(db).get(String(w.worker_uid))) : w.person) as string | null | undefined
  const paid = w.paid ?? 1
  mirror(db, w.uid, {
    day: w.day, kind: 'expense', amount: w.wage, currency: baseCurrency(db), category: 'Labour', supplier: who ?? null,
    what: `${who || 'Work'}: ${(w.task as string) || 'farm work'}`, quantity: w.days ?? null, unit: w.days ? 'days' : null,
    organic: '', notes: 'From the work register.' + (paid ? '' : ' Not paid yet.'),
    task: TASK_TO_BILL[(w.task as string) ?? ''] ?? 'other',
    attrs: { area_uid: w.area_uid ?? null, areas: workAreas(w), crop: w.crop ?? null, unpaid: !paid },
  })
}

function mirror(db: FarmDb, uid: string, line: Body | null): void {
  // the id is looked for in the text first: reading every bill's JSON made paying a month's wages take seconds. And first
  // among the bills of the work's own day, where it is unless the day was just changed.
  const find = (day: string, args: Val[]) => db.get<{ uid: string }>(
    `SELECT uid FROM expenses WHERE deleted_at IS NULL${day} AND CASE WHEN instr(attrs, ?) THEN json_extract(attrs, '$.work_uid') = ? END`, [...args, uid, uid])
  const r = (line ? find(' AND day = ?', [line.day as Val]) : undefined) ?? find('', [])
  if (!line) { if (r) removeExpense(db, r.uid); return }
  const l = { ...line, attrs: { ...(line.attrs as object), work_uid: uid } }
  if (r) updateExpense(db, r.uid, l)
  else addExpense(db, l)
}

const BEFORE: Partial<Record<Kind, (db: FarmDb, d: Record<string, Val>, old?: Row) => void>> =
  { workers: beforeWorker, work_days: beforeWork, harvest_lots: beforeLot }
const AFTER: Partial<Record<Kind, (db: FarmDb, r: Row) => void>> = { work_days: afterWork }

// ------------------------------------------------------------------ the verbs
export function add(db: FarmDb, kind: Kind, body: Body, device = ''): Row {
  const uid = String(body.uid || newId())
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(uid)) throw new Error("a record's id is letters, numbers, - and _")
  if (!KINDS[kind]) throw new Error(`no such record kind: ${kind}`)
  return db.tx(() => {
    if (db.get(`SELECT 1 AS x FROM ${kind} WHERE uid = ?`, [uid])) return one(db, kind, uid) as Row
    const d = clean(kind, body)
    BEFORE[kind]?.(db, d)
    if (!has(d, 'attrs')) d.attrs = '{}'
    const t = now()
    const cols = ['uid', 'created_at', 'updated_at', 'device_uid', ...Object.keys(d)]
    db.run(`INSERT INTO ${kind} (${cols.join(',')}) VALUES (${cols.map(() => '?').join(',')})`, [uid, t, t, device || null, ...Object.values(d)])
    const r = one(db, kind, uid) as Row
    AFTER[kind]?.(db, r)
    return one(db, kind, uid) as Row
  })
}

export function update(db: FarmDb, kind: Kind, uid: string, body: Body): Row {
  return db.tx(() => {
    const old = one(db, kind, uid)
    if (!old) throw new Error('that record is no longer on the farm')
    const d = clean(kind, body, old)
    BEFORE[kind]?.(db, d, old)
    const ks = Object.keys(d)
    if (ks.length) db.run(`UPDATE ${kind} SET ${ks.map((k) => `${k}=?`).join(',')}, updated_at=? WHERE uid=?`, [...Object.values(d), now(), uid])
    const r = one(db, kind, uid) as Row
    AFTER[kind]?.(db, r)
    return one(db, kind, uid) as Row
  })
}

export function remove(db: FarmDb, kind: Kind, uid: string): void {
  db.tx(() => {
    const t = now()
    db.run(`UPDATE ${kind} SET deleted_at=?, updated_at=? WHERE uid=? AND deleted_at IS NULL`, [t, t, uid])
    if (kind === 'work_days') mirror(db, uid, null)
  })
}

// ------------------------------------------------------------------ money (expenses.py)
export const EXPENSE_CATEGORIES = ['Seeds and plants', 'Manure and compost', 'Organic sprays', 'Fertiliser', 'Pest control',
  'Tools and equipment', 'Labour', 'Water and irrigation', 'Animal feed', 'Fuel and power', 'Certification fees', 'Transport',
  'Repairs and servicing', 'Machinery and buildings', 'Land', 'Taxes', 'Other']
export const SALE_CATEGORIES = ['Coffee', 'Pepper', 'Fruit', 'Vegetables', 'Honey', 'Spices', 'Other produce']
const FIELDS = ['day', 'kind', 'amount', 'currency', 'category', 'supplier', 'what', 'quantity', 'unit', 'invoice_no', 'organic', 'notes']
const ORGANIC = ['certified', 'allowed', 'not_allowed', 'unsure', '']
const TASKS = ['spray', 'rat control', 'weeding', 'planting', 'harvest', 'pollination', 'other', '']

function cleanExpense(body: Body, old?: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { ...(old ?? {}) }
  for (const k of FIELDS) if (has(body, k)) out[k] = body[k]
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(out.day ?? ''))) throw new Error('the day looks like 2026-12-09')
  if (!['expense', 'sale'].includes(String(out.kind ?? 'expense'))) throw new Error('kind is expense or sale')
  out.kind = out.kind || 'expense'
  const amt = Number(out.amount)
  if (out.amount == null || out.amount === '' || isNaN(amt)) throw new Error('the amount is a number')
  out.amount = round(amt, 2)
  if ((out.amount as number) < 0 || (out.amount as number) > 1e10) throw new Error('the amount is a positive number')
  if (out.quantity != null && out.quantity !== '') {
    const q = Number(out.quantity)
    if (isNaN(q)) throw new Error('the quantity is a number')
    out.quantity = q
  } else out.quantity = null
  if (!ORGANIC.includes(String(out.organic ?? ''))) throw new Error('organic is certified, allowed, not_allowed or unsure')
  const cur = String(out.currency || 'INR').trim().toUpperCase()
  if (!/^[A-Z]{3}$/.test(cur)) throw new Error('a currency is three letters, like INR or USD')
  out.currency = cur
  const tk = String((has(body, 'task') ? body.task : old?.task) || '')
  if (!TASKS.includes(tk)) throw new Error(`the task is one of: ${TASKS.filter(Boolean).join(', ')}`)
  out.task = tk || null
  for (const k of ['category', 'supplier', 'what', 'unit', 'invoice_no', 'notes']) {
    const v = out[k]
    out[k] = v == null || v === '' ? null : String(v).trim().slice(0, 500)
  }
  if (!out.what && !out.category) throw new Error('say what it was for')
  return out
}

function expenseAttrs(d: Record<string, unknown>, old: Record<string, unknown> | null, body: Body): string {
  const a: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(old ?? {})) if (!['rate', 'rate_to', 'task'].includes(k)) a[k] = v
  if (d.task) a.task = d.task
  const more: Record<string, unknown> = { ...((body.attrs as object) ?? {}) }
  for (const k of ['area_uid', 'crop']) if (has(body, k)) more[k] = body[k]
  for (const [k, v] of Object.entries(more)) {
    if (v == null || v === '' || v === false) delete a[k]
    else a[k] = v
  }
  return JSON.stringify(a)
}

export function addExpense(db: FarmDb, body: Body): string {
  const uid = String(body.uid || newId(true))
  if (body.uid && !/^[A-Za-z0-9_-]{8,64}$/.test(uid)) throw new Error("an expense's id is letters, numbers, - and _")
  return db.tx(() => {
    const was = db.get<{ deleted_at: string | null }>('SELECT deleted_at FROM expenses WHERE uid = ?', [uid])
    if (was) {
      if (was.deleted_at) throw new Error('this expense was removed')
      return uid
    }
    const d = cleanExpense({ currency: baseCurrency(db), ...body })
    const t = now()
    db.run('INSERT INTO expenses (uid, created_at, updated_at, day, kind, amount, currency, category, supplier, what, ' +
      'quantity, unit, invoice_no, organic, notes, attrs) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
      [uid, t, t, d.day, d.kind, d.amount, d.currency, d.category, d.supplier, d.what, d.quantity, d.unit, d.invoice_no,
        (d.organic as string) || null, d.notes, expenseAttrs(d, null, body)] as Val[])
    return uid
  })
}

export function updateExpense(db: FarmDb, uid: string, body: Body): void {
  db.tx(() => {
    const r = db.get<Record<string, Val>>('SELECT * FROM expenses WHERE uid = ? AND deleted_at IS NULL', [uid])
    if (!r) throw new Error('that line is no longer in the books')
    const base = baseCurrency(db)
    const old: Record<string, unknown> = {}
    for (const k of FIELDS) old[k] = r[k]
    const a = parse(r.attrs)
    old.rate = a.rate_to === base ? a.rate ?? null : null
    old.task = a.task ?? null
    const d = cleanExpense(body, old)
    db.run('UPDATE expenses SET updated_at=?, day=?, kind=?, amount=?, currency=?, category=?, supplier=?, what=?, ' +
      'quantity=?, unit=?, invoice_no=?, organic=?, notes=?, attrs=? WHERE uid=?',
      [now(), d.day, d.kind, d.amount, d.currency, d.category, d.supplier, d.what, d.quantity, d.unit, d.invoice_no,
        (d.organic as string) || null, d.notes, expenseAttrs(d, a, body), uid] as Val[])
  })
}

export function removeExpense(db: FarmDb, uid: string): void {
  const t = now()
  db.run('UPDATE expenses SET deleted_at=?, updated_at=? WHERE uid=? AND deleted_at IS NULL', [t, t, uid])
}
