// What Simple mode's screens read and write: the farm file on the phone (src/farm), with the computer's rules.
import { farmDb } from '../farm/phone'
import { add, addExpense, remove, removeExpense, rows, update } from '../farm/records.ts'
import { simpleTotals } from '../farm/totals.ts'
import { deviceUid, diaryStreak } from '../db'
import { farmChanged } from './bits'

const db = () => farmDb()
const changed = <T,>(x: T): T => { farmChanged(); return x }

export type MoneyLine = { uid: string; day: string; kind: 'expense' | 'sale'; amount: number; category: string | null;
  what: string | null; supplier: string | null; work: boolean }

export function moneyLines(first: string, last: string): MoneyLine[] {
  return db().all<{ uid: string; day: string; kind: 'expense' | 'sale'; amount: number; category: string | null; what: string | null; supplier: string | null; attrs: string }>(
    'SELECT uid, day, kind, amount, category, what, supplier, attrs FROM expenses WHERE deleted_at IS NULL AND day >= ? AND day <= ? ' +
    'ORDER BY day DESC, created_at DESC', [first, last])
    .map((r) => ({ ...r, work: (() => { try { return !!JSON.parse(r.attrs || '{}').work_uid } catch { return false } })() }))
}

export const totals = (first = '', last = '9999') => simpleTotals(db(), first, last)

/** Anything written yet? A farm started a minute ago has nothing to back up. */
export const anythingKept = (): boolean => diaryStreak() > 0 || ['expenses', 'work_days', 'harvest_lots', 'plantings', 'workers']
  .some((t) => !!db().all(`SELECT 1 AS x FROM ${t} LIMIT 1`).length)

export const addMoney = (b: { day: string; sale: boolean; amount: number; category: string; what?: string; who?: string }) =>
  changed(addExpense(db(), { day: b.day, kind: b.sale ? 'sale' : 'expense', amount: b.amount, category: b.category,
    what: b.what || null, supplier: b.who || null }))
export const dropMoney = (uid: string) => changed(removeExpense(db(), uid))

// ---- people and their work
export type Person = { uid: string; name: string; day_wage: number | null; active: number; owed: number; days: number; last: string | null }
export function people(): Person[] {
  const owed = new Map<string, { owed: number; days: number; last: string }>()
  for (const d of db().all<{ worker_uid: string; wage: number | null; paid: number; days: number | null; hours: number | null; day: string }>(
    'SELECT worker_uid, wage, paid, days, hours, day FROM work_days WHERE deleted_at IS NULL AND worker_uid IS NOT NULL')) {
    const x = owed.get(d.worker_uid) ?? { owed: 0, days: 0, last: '' }
    if (!d.paid) x.owed += d.wage ?? 0
    x.days += d.days || (d.hours ? d.hours / 8 : 0)
    if (d.day > x.last) x.last = d.day
    owed.set(d.worker_uid, x)
  }
  return rows(db(), 'workers').map((w) => {
    const o = owed.get(w.uid)
    return { uid: w.uid, name: String(w.name), day_wage: (w.day_wage as number | null) ?? null, active: Number(w.active ?? 1),
      owed: Math.round((o?.owed ?? 0) * 100) / 100, days: o?.days ?? 0, last: o?.last || null }
  })
}
export const addPerson = (name: string, wage: number | null) =>
  changed(add(db(), 'workers', { name, day_wage: wage }, deviceUid()))
export const setWage = (uid: string, wage: number, from: string) =>
  changed(update(db(), 'workers', uid, { day_wage: wage, attrs: { rate_from: from } }))
export const setActive = (uid: string, on: boolean) => changed(update(db(), 'workers', uid, { active: on }))

export type WorkDay = { uid: string; day: string; who: string; task: string | null; days: number; wage: number | null; paid: boolean }
export function workDays(first: string, last: string): WorkDay[] {
  const names = new Map(rows(db(), 'workers').map((w) => [w.uid, String(w.name)]))
  return rows(db(), 'work_days', 'day BETWEEN ? AND ?', [first, last]).map((d) => ({
    uid: d.uid, day: String(d.day), who: names.get(String(d.worker_uid)) ?? String(d.person ?? ''), task: (d.task as string) ?? null,
    days: Number(d.days || (d.hours ? Number(d.hours) / 8 : 0)), wage: (d.wage as number | null) ?? null, paid: !!d.paid,
  }))
}
export const addWork = (b: { day: string; worker?: string; person?: string; days: number; task?: string | null; wage?: number | null; paid: boolean }) =>
  changed(add(db(), 'work_days', { day: b.day, worker_uid: b.worker, person: b.person, days: b.days, task: b.task || null,
    paid: b.paid, ...(b.wage != null ? { wage: b.wage } : {}) }, deviceUid()))
export const dropWork = (uid: string) => changed(remove(db(), 'work_days', uid))
/** Pay everything owed to one person: their unpaid days become paid. */
export function payAll(worker: string): number {
  const d = db()
  let n = 0
  d.tx(() => {
    for (const w of d.all<{ uid: string }>('SELECT uid FROM work_days WHERE deleted_at IS NULL AND paid = 0 AND worker_uid = ?', [worker])) {
      update(d, 'work_days', w.uid, { paid: true }); n++
    }
  })
  farmChanged()
  return n
}
export const markPaid = (uid: string, paid: boolean) => changed(update(db(), 'work_days', uid, { paid }))

// ---- harvests
export type Lot = { uid: string; day: string; crop: string; kg: number | null; code: string | null; fate: string | null }
export const lots = (first: string, last: string): Lot[] => rows(db(), 'harvest_lots', 'day BETWEEN ? AND ?', [first, last])
  .map((l) => ({ uid: l.uid, day: String(l.day), crop: String(l.crop), kg: (l.weight_kg as number | null) ?? null, code: (l.code as string) ?? null, fate: (l.fate as string) ?? null }))
export function crops(): string[] {
  return db().all<{ crop: string }>('SELECT crop, count(*) AS n FROM harvest_lots WHERE deleted_at IS NULL GROUP BY crop ORDER BY n DESC LIMIT 12').map((r) => r.crop)
}
/** A harvest, and when some was sold, the sale in the books too (category: the crop's, else Other produce). */
export function addHarvest(b: { day: string; crop: string; kg: number; sold?: boolean; soldFor?: number | null; soldKg?: number | null; buyer?: string }) {
  const d = db()
  d.tx(() => {
    add(d, 'harvest_lots', { day: b.day, crop: b.crop, weight_kg: b.kg, ...(b.sold || b.soldFor ? { fate: 'sold' } : {}) }, deviceUid())
    if (b.soldFor) addExpense(d, { day: b.day, kind: 'sale', amount: b.soldFor, category: saleCategory(b.crop),
      what: `${b.crop}, ${b.soldKg ?? b.kg} kg`, supplier: b.buyer || null, attrs: { crop: b.crop } })
  })
  farmChanged()
}
export const dropLot = (uid: string) => changed(remove(db(), 'harvest_lots', uid))
const SALE_KINDS: Record<string, string> = { coffee: 'Coffee', pepper: 'Pepper', honey: 'Honey', 'ಕಾಫಿ': 'Coffee', 'காபி': 'Coffee', 'कॉफी': 'Coffee',
  'ಮೆಣಸು': 'Pepper', 'மிளகு': 'Pepper', 'काली मिर्च': 'Pepper', 'ಜೇನು': 'Honey', 'தேன்': 'Honey', 'शहद': 'Honey' }
export const saleCategory = (crop: string) => SALE_KINDS[crop.trim().toLowerCase()] ?? 'Other produce'

// ---- plants (src/farm/plants.ts): what is planted, by kind, with plots, notes and a death
import * as P from '../farm/plants.ts'
export type { Kind as PlantKind, Plant, Note as PlantNote, Form as PlantForm } from '../farm/plants.ts'
export const plantKinds = () => P.kinds(db())
export const plotList = () => P.plots(db())
export const plantsOf = (kind?: string) => P.plants(db(), kind)
export const onePlant = (uid: string) => P.plant(db(), uid)
export const plantNotes = (uid: string) => P.notes(db(), uid)
export const addPlant = (b: { kind: string; form: P.Form; count: number; day: string; plot: string; at: [number, number] | null; note: string }) => {
  const d = db(), dev = deviceUid()
  return changed(d.tx(() => P.addPlant(d, { kind: P.kindFor(d, b.kind, b.form, dev), count: b.count, day: b.day,
    plot: b.plot.trim() ? P.addPlot(d, b.plot, dev) : null, at: b.at, note: b.note }, dev)))
}
export const addPlantNote = (uid: string, text: string, day: string) => changed(P.addNote(db(), uid, text, day, deviceUid()))
export const plantGone = (uid: string, day: string, why: string, removed: boolean) => changed(P.gone(db(), uid, day, why, removed, deviceUid()))
export const farmMapData = () => P.mapData(db())
export const addShape = (x: P.NewShape) => { const u = P.addShape(db(), x, deviceUid()); changed(u); return u }
export const farmPlace = (): { lat: number; lon: number } | null => {
  try { const v = db().get<{ value: string }>("SELECT value FROM farm_meta WHERE key = 'farm_location'")?.value; return v ? JSON.parse(v) : null } catch { return null }
}
