// The sums the phone works out for itself in Simple mode: money, wages and harvests between two days. The same
// numbers as the computer's Money, Labour and Harvests pages (engine/farmstories/phonefarm.simple_totals), checked by
// mobile/tests/farm.test.ts against the engine's answers for the same records.
import { baseCurrency, type FarmDb, type Val } from './store.ts'
import { round, rows } from './records.ts'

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
export function moneyLines(db: FarmDb, first: string, last: string): MoneyLine[] {
  const base = baseCurrency(db)
  const tasks = new Map(db.all<{ uid: string; task: string | null }>('SELECT uid, task FROM work_days WHERE deleted_at IS NULL').map((w) => [w.uid, w.task]))
  return db.all<Line & { uid: string; what: string | null; supplier: string | null }>(
    'SELECT uid, day, kind, amount, currency, category, what, supplier, attrs FROM expenses WHERE deleted_at IS NULL AND day >= ? AND day <= ? ' +
    'ORDER BY day DESC, created_at DESC', [first, last]).map(({ attrs, ...l }) => {
    let a: Record<string, unknown> = {}
    try { a = JSON.parse(attrs || '{}') ?? {} } catch { /* none */ }
    // a repair hangs on a machine too, but is a bill of its own (expenses.made_by)
    const made = a.work_uid ? 'work' : a.asset_uid && ['Machinery and buildings', 'Land'].includes(l.category ?? '') ? 'assets'
      : a.animal_event_uid || a.group_uid_bought ? 'animals' : null
    const task = made === 'work' ? tasks.get(String(a.work_uid)) ?? '' : null
    return { ...l, base: l.currency === base || (a.rate && a.rate_to === base) ? round(inBase({ ...l, attrs }, base), 2) : null, made,
      task: task != null && l.what === `${l.supplier || 'Work'}: ${task || 'farm work'}` ? task : null }
  })
}

/** Stable sort, biggest first (Python's sorted(key=-x) keeps ties in the order they came). */
const biggest = <T,>(xs: T[], by: (x: T) => number) => xs.map((x, i) => [x, i] as const)
  .sort((a, b) => by(b[0]) - by(a[0]) || a[1] - b[1]).map(([x]) => x)

export function simpleTotals(db: FarmDb, first = '', last = '9999'): SimpleTotals {
  const base = baseCurrency(db)
  // ---- money (expenses.lines)
  const lines = db.all<Line>('SELECT day, kind, amount, currency, category, attrs FROM expenses WHERE deleted_at IS NULL ' +
    'AND day >= ? AND day <= ? ORDER BY day DESC, created_at DESC', [first, last])
  let spent = 0, sold = 0
  const byCat = new Map<string, number>(), byMonth = new Map<string, { expense: number; sale: number }>()
  for (const l of lines) {
    const v = inBase(l, base)
    if (l.kind === 'expense') { spent += v; byCat.set(l.category || 'Other', (byCat.get(l.category || 'Other') ?? 0) + v) }
    else sold += v
    const m = byMonth.get(l.day.slice(0, 7)) ?? { expense: 0, sale: 0 }
    m[l.kind] += v
    byMonth.set(l.day.slice(0, 7), m)
  }
  // ---- work (farmwork.labour)
  const days = rows(db, 'work_days', 'day BETWEEN ? AND ?', [first || '', last] as Val[])
  const people = new Map(rows(db, 'workers').map((w) => [w.uid, w]))
  const who = (d: Record<string, unknown>) => (people.get(String(d.worker_uid ?? ''))?.name as string | undefined) || (d.person as string | null) || null
  const n = (d: Record<string, unknown>) => Number(d.days || (Number(d.hours || 0) / 8))
  const tally = (key: (d: Record<string, unknown>) => string | null): Tally[] => {
    const t = new Map<string, { days: number; cost: number; unpaid: number }>()
    for (const d of days) {
      const k = key(d) || 'Not said'
      const x = t.get(k) ?? { days: 0, cost: 0, unpaid: 0 }
      x.days += n(d)
      x.cost += Number(d.wage || 0)
      if (!(d.paid ?? 1)) x.unpaid += Number(d.wage || 0)
      t.set(k, x)
    }
    return biggest([...t.entries()], ([, v]) => v.cost)
      .map(([name, v]) => ({ name, days: round(v.days, 2), cost: round(v.cost, 2), unpaid: round(v.unpaid, 2) }))
  }
  const sum = <T,>(xs: T[], f: (x: T) => number) => xs.reduce((a, x) => a + f(x), 0)
  // ---- harvests (farmwork.harvests)
  const lots = rows(db, 'harvest_lots', 'day BETWEEN ? AND ?', [first || '', last] as Val[])
  const byCrop = new Map<string, number>()
  for (const l of lots) byCrop.set(String(l.crop), (byCrop.get(String(l.crop)) ?? 0) + Number(l.weight_kg || 0))
  return {
    money: {
      spent: round(spent, 2), sold: round(sold, 2), net: round(sold - spent, 2), lines: lines.length,
      by_category: biggest([...byCat.entries()], ([, v]) => v).map(([category, v]) => ({ category, amount: round(v, 2) })),
      by_month: [...byMonth.entries()].sort(([a], [b]) => (a < b ? -1 : 1))
        .map(([month, v]) => ({ month, expense: round(v.expense, 2), sale: round(v.sale, 2) })),
    },
    work: {
      days: round(sum(days, n), 2), pay: round(sum(days, (d) => Number(d.wage || 0)), 2),
      unpaid: round(sum(days.filter((d) => !(d.paid ?? 1)), (d) => Number(d.wage || 0)), 2),
      people: new Set(days.map(who)).size, by_person: tally(who), by_month: tally((d) => String(d.day).slice(0, 7)),
    },
    harvest: {
      kg: round(sum(lots, (l) => Number(l.weight_kg || 0)), 2), lots: lots.length,
      by_crop: biggest([...byCrop.entries()], ([, v]) => v).map(([crop, kg]) => ({ crop, kg: round(kg, 2) })),
    },
  }
}
