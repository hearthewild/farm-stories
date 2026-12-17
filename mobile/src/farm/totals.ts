// The sums the phone works out for itself in Simple mode: money, wages and harvests between two days. The same
// numbers as the computer's Money, Labour and Harvests pages (engine/farmstories/phonefarm.simple_totals), checked by
// mobile/tests/farm.test.ts against the engine's answers for the same records.
import { baseCurrency, type FarmDb } from './store.ts'
import { round, workerNames } from './records.ts'

type Line = { day: string; kind: 'expense' | 'sale'; amount: number; currency: string; category: string | null; attrs: string }
export type Tally = { name: string; days: number; cost: number; unpaid: number }
export type SimpleTotals = {
  money: { spent: number; sold: number; net: number; lines: number; by_category: { category: string; amount: number }[];
    by_month: { month: string; expense: number; sale: number }[] }
  work: { days: number; pay: number; unpaid: number; people: number; by_person: Tally[]; by_month: Tally[] }
  harvest: { kg: number; lots: number; by_crop: { crop: string; kg: number }[] }
}

/** A line in the farm's base currency: its own amount, or by the rate typed with it (0 until it has one). */
function inBase(l: Line, base: string): number {
  if (l.currency === base) return l.amount
  let a: { rate?: number; rate_to?: string } = {}
  try { a = JSON.parse(l.attrs || '{}') } catch { /* none */ }
  return a.rate && a.rate_to === base ? l.amount * a.rate : 0
}

/** A line of the books as the Money page lists it. `amount` is in its own `currency`; `base` is that in the farm's, null
 *  until it has a rate. `made`: the register that keeps it, where it is changed. `task`: what a work day's line was for
 *  ('' when not said), unless someone wrote their own words over it. */
export type MoneyLine = { uid: string; day: string; kind: 'expense' | 'sale'; amount: number; currency: string; base: number | null;
  category: string | null; what: string | null; supplier: string | null; made: 'work' | 'assets' | 'animals' | null; task: string | null }
/** Newest first; `most`: only so many of them (a page draws the first ones, and more as it is scrolled). */
export function moneyLines(db: FarmDb, first: string, last: string, most = -1): MoneyLine[] {
  const base = baseCurrency(db)
  return db.all<Line & { uid: string; what: string | null; supplier: string | null; work_task: string | null }>(
    `SELECT uid, day, kind, amount, currency, category, what, supplier, attrs, CASE WHEN json_valid(attrs) THEN
       (SELECT w.task FROM work_days w WHERE w.deleted_at IS NULL AND w.uid = json_extract(e.attrs, '$.work_uid')) END AS work_task
     FROM expenses e WHERE deleted_at IS NULL AND day >= ? AND day <= ? ORDER BY day DESC, created_at DESC, fid DESC LIMIT ?`, [first, last, most]).map(({ attrs, work_task, ...l }) => {
    let a: Record<string, unknown> = {}
    try { a = JSON.parse(attrs || '{}') ?? {} } catch { /* none */ }
    // a repair hangs on a machine too, but is a bill of its own (expenses.made_by)
    const made = a.work_uid ? 'work' : a.asset_uid && ['Machinery and buildings', 'Land'].includes(l.category ?? '') ? 'assets'
      : a.animal_event_uid || a.group_uid_bought ? 'animals' : null
    const task = made === 'work' ? work_task ?? '' : null
    return { ...l, base: l.currency === base || (a.rate && a.rate_to === base) ? round(inBase({ ...l, attrs }, base), 2) : null, made,
      task: task != null && l.what === `${l.supplier || 'Work'}: ${task || 'farm work'}` ? task : null }
  })
}

/** Stable sort, biggest first (Python's sorted(key=-x) keeps ties in the order they came). */
const biggest = <T,>(xs: T[], by: (x: T) => number) => xs.map((x, i) => [x, i] as const)
  .sort((a, b) => by(b[0]) - by(a[0]) || a[1] - b[1]).map(([x]) => x)

// Added up by SQLite, which answers for years of records in a blink; a phone's JavaScript takes seconds to be given them.
// A group comes where its newest line does, as it did when the lines were counted one by one, newest first.
const part = (xs: { v: number }[]) => xs.reduce((a, x) => a + x.v, 0)

export function moneyTotals(db: FarmDb, first = '', last = '9999'): SimpleTotals['money'] {
  const base = baseCurrency(db)
  type Sum = { kind: 'expense' | 'sale'; category: string; month: string; v: number; n: number; newest: string }
  const span = 'deleted_at IS NULL AND day >= ? AND day <= ?'
  const sums = db.all<Sum>(`SELECT kind, COALESCE(NULLIF(category, ''), 'Other') AS category, substr(day, 1, 7) AS month, SUM(amount) AS v, COUNT(*) AS n,
    MAX(day || ' ' || created_at || printf(' %012d', fid)) AS newest FROM expenses WHERE ${span} AND currency = ? GROUP BY 1, 2, 3`, [first, last, base])
  // paid in another currency: each by its own rate
  for (const l of db.all<Line & { made: string }>(`SELECT day, kind, amount, currency, category, attrs, created_at || printf(' %012d', fid) AS made FROM expenses WHERE ${span} AND currency <> ?`, [first, last, base]))
    sums.push({ kind: l.kind, category: l.category || 'Other', month: l.day.slice(0, 7), v: inBase(l, base), n: 1, newest: `${l.day} ${l.made}` })
  sums.sort((a, b) => (a.newest < b.newest ? 1 : a.newest > b.newest ? -1 : 0))
  const out = sums.filter((x) => x.kind === 'expense'), spent = part(out), sold = part(sums.filter((x) => x.kind !== 'expense'))
  const byCat = new Map<string, number>(), byMonth = new Map<string, { expense: number; sale: number }>()
  for (const x of out) byCat.set(x.category, (byCat.get(x.category) ?? 0) + x.v)
  for (const x of sums) {
    const m = byMonth.get(x.month) ?? { expense: 0, sale: 0 }
    m[x.kind] += x.v
    byMonth.set(x.month, m)
  }
  return {
    spent: round(spent, 2), sold: round(sold, 2), net: round(sold - spent, 2), lines: sums.reduce((a, x) => a + x.n, 0),
    by_category: biggest([...byCat.entries()], ([, v]) => v).map(([category, v]) => ({ category, amount: round(v, 2) })),
    by_month: [...byMonth.entries()].sort(([a], [b]) => (a < b ? -1 : 1))
      .map(([month, v]) => ({ month, expense: round(v.expense, 2), sale: round(v.sale, 2) })),
  }
}

export function workTotals(db: FarmDb, first = '', last = '9999'): SimpleTotals['work'] {
  type Sum = { worker_uid: string | null; person: string | null; month: string; days: number; cost: number; unpaid: number }
  const sums = db.all<Sum>(`SELECT worker_uid, person, substr(day, 1, 7) AS month, SUM(COALESCE(NULLIF(days, 0), hours / 8.0, 0)) AS days, SUM(COALESCE(wage, 0)) AS cost,
    SUM(CASE WHEN paid = 0 THEN COALESCE(wage, 0) ELSE 0 END) AS unpaid FROM work_days WHERE deleted_at IS NULL AND day BETWEEN ? AND ?
    GROUP BY 1, 2, 3 ORDER BY MAX(day || printf(' %012d', fid)) DESC`, [first, last])
  const names = workerNames(db)
  const who = (d: Sum) => names.get(String(d.worker_uid ?? '')) || d.person || null
  const tally = (key: (d: Sum) => string | null): Tally[] => {
    const t = new Map<string, { days: number; cost: number; unpaid: number }>()
    for (const d of sums) {
      const k = key(d) || 'Not said', x = t.get(k) ?? { days: 0, cost: 0, unpaid: 0 }
      x.days += d.days; x.cost += d.cost; x.unpaid += d.unpaid
      t.set(k, x)
    }
    return biggest([...t.entries()], ([, v]) => v.cost)
      .map(([name, v]) => ({ name, days: round(v.days, 2), cost: round(v.cost, 2), unpaid: round(v.unpaid, 2) }))
  }
  const sum = (f: (x: Sum) => number) => round(sums.reduce((a, x) => a + f(x), 0), 2)
  return { days: sum((d) => d.days), pay: sum((d) => d.cost), unpaid: sum((d) => d.unpaid), people: new Set(sums.map(who)).size,
    by_person: tally(who), by_month: tally((d) => d.month) }
}

export function harvestTotals(db: FarmDb, first = '', last = '9999'): SimpleTotals['harvest'] {
  const crops = db.all<{ crop: string; v: number; n: number }>(`SELECT crop, SUM(COALESCE(weight_kg, 0)) AS v, COUNT(*) AS n FROM harvest_lots
    WHERE deleted_at IS NULL AND day BETWEEN ? AND ? GROUP BY crop ORDER BY MAX(day || printf(' %012d', fid)) DESC`, [first, last])
  return { kg: round(part(crops), 2), lots: crops.reduce((a, x) => a + x.n, 0), by_crop: biggest(crops, (x) => x.v).map((x) => ({ crop: String(x.crop), kg: round(x.v, 2) })) }
}

export const simpleTotals = (db: FarmDb, first = '', last = '9999'): SimpleTotals =>
  ({ money: moneyTotals(db, first, last), work: workTotals(db, first, last), harvest: harvestTotals(db, first, last) })
