// The phone's own writes and sums give the engine's answers for the same records (engine/tests/test_phonefarm.py).
// Run: node --test tests/   (from mobile/)
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createFarm, canWrite, meta } from '../src/farm/store.ts'
import { add, addExpense, one, remove, update, wageOn, type Kind } from '../src/farm/records.ts'
import { moneyLines, simpleTotals } from '../src/farm/totals.ts'
import { nodeDb } from './nodedb.ts'

const fix = (n: string) => JSON.parse(readFileSync(new URL(`./fixtures/${n}`, import.meta.url), 'utf8'))

test('a new farm on the phone is a farm file', () => {
  const db = nodeDb()
  createFarm(db, { name: '  Hill   farm ', device: 'phone-test', timezone: 'Asia/Kolkata' })
  assert.equal(meta(db, 'farm_name'), 'Hill farm')
  assert.equal(db.get<{ application_id: number }>('PRAGMA application_id')?.application_id, 0x47504b47)
  assert.deepEqual(canWrite(db), { ok: true })
  db.run("UPDATE farm_meta SET value='999' WHERE key='schema_version'")
  assert.equal(canWrite(db).ok, false)
})

test('the shared cases give the engine’s answers', () => {
  const cases = fix('simple-cases.json'), want = fix('simple-expected.json')
  const db = nodeDb()
  createFarm(db, { name: 'Test', device: 'phone-test', timezone: 'Asia/Kolkata' })
  for (const o of cases.ops) {
    if (o.op === 'expense') addExpense(db, o.body)
    else if (o.update) update(db, o.op as Kind, o.update, o.body)
    else if (o.remove) remove(db, o.op as Kind, o.remove)
    else add(db, o.op as Kind, o.body, 'phone-test')
  }
  for (const [k, [a, b]] of Object.entries(cases.periods as Record<string, [string, string]>))
    assert.deepEqual(simpleTotals(db, a, b), want[k], k)
})

test('a failed write leaves nothing behind', () => {
  const db = nodeDb()
  createFarm(db, { name: 'Test', device: 'p', timezone: 'Asia/Kolkata' })
  assert.throws(() => add(db, 'work_days', { day: '2026-11-02' }), /say who worked/)
  assert.throws(() => addExpense(db, { day: '2026-11-02', amount: 'lots', what: 'x' }), /amount is a number/)
  assert.equal(db.get<{ n: number }>('SELECT count(*) AS n FROM work_days')?.n, 0)
})

test('records travel both ways, the newer change wins', async () => {
  const { changedSince, take } = await import('../src/farm/both.ts')
  const cases = fix('simple-cases.json')
  const phone = nodeDb(), pc = nodeDb()
  for (const db of [phone, pc]) createFarm(db, { name: 'T', device: 'p', timezone: 'Asia/Kolkata' })
  for (const o of cases.ops) {
    if (o.op === 'expense') addExpense(phone, o.body)
    else if (o.update) update(phone, o.op as Kind, o.update, o.body)
    else if (o.remove) remove(phone, o.op as Kind, o.remove)
    else add(phone, o.op as Kind, o.body)
  }
  const sent = changedSince(phone)
  take(pc, sent)
  assert.deepEqual(simpleTotals(pc), simpleTotals(phone))
  assert.equal(take(pc, sent).added, 0)
  pc.run("UPDATE work_days SET paid = 1, updated_at = '2099-01-01T00:00:00Z' WHERE uid = 'wd-05'")
  take(phone, changedSince(pc, sent.stamp))
  assert.equal(simpleTotals(phone).work.unpaid, 950)
})

const farm = () => { const db = nodeDb(); createFarm(db, { name: 'T', device: 'p', timezone: 'Asia/Kolkata' }); return db }

test('a day saved without pay stays so until its pay, days, person or day changes', () => {
  const db = farm()
  const w = add(db, 'workers', { name: 'A' }).uid
  const d = add(db, 'work_days', { day: '2026-11-02', worker_uid: w, days: 3, paid: false }).uid
  update(db, 'workers', w, { day_wage: 600 })
  const wage = (b: Record<string, unknown>) => update(db, 'work_days', d, b).wage
  assert.equal(wage({ paid: true }), null)
  assert.equal(wage({ notes: 'x', days: 3, worker_uid: w, day: '2026-11-02', wage: null }), null)   // the same again is no change
  assert.equal(simpleTotals(db).money.spent, 0)
  assert.equal(wage({ days: 2 }), 1200)
  assert.equal(wage({ days: 1 }), 600)                  // worked-out pay follows the days, as before
  assert.equal(wage({ wage: 500 }), 500)
  assert.equal(wage({ wage: null }), 600)               // emptied: the usual pay
})

test('the wage agreed on the day, and none once the day wage is taken away', () => {
  const db = farm()
  const w = add(db, 'workers', { name: 'A', day_wage: 500 }).uid
  update(db, 'workers', w, { day_wage: 600, attrs: { rate_from: '2026-11-10' } })
  const on = (day: string) => wageOn(one(db, 'workers', w), day)
  assert.equal(on('2026-11-09'), 500); assert.equal(on('2026-11-10'), 600)
  update(db, 'workers', w, { day_wage: null })
  assert.equal(on('2026-11-09'), null); assert.equal(on('2026-11-10'), null)
  assert.equal(add(db, 'work_days', { day: '2026-11-12', worker_uid: w }).wage, null)
  update(db, 'workers', w, { day_wage: 700, attrs: { rate_from: '2026-11-20' } })
  assert.equal(on('2026-11-09'), 500); assert.equal(on('2026-11-20'), 700)
})

test('the books’ lines: their own currency, who keeps them, and a work day’s task', () => {
  const db = farm()
  const line = (what: string, more: Record<string, unknown>) => addExpense(db, { day: '2026-11-02', amount: 100, what, ...more })
  line('seed', {})
  line('pump', { currency: 'USD', category: 'Machinery and buildings', attrs: { asset_uid: 'a1' } })
  const u = line('drip', { currency: 'USD' })
  db.run("UPDATE expenses SET attrs = json_set(attrs, '$.rate', 83.5, '$.rate_to', 'INR') WHERE uid = ?", [u])
  line('pump oil', { category: 'Repairs and servicing', attrs: { asset_uid: 'a1' } })
  line('goat', { attrs: { group_uid_bought: 'g1' } }); line('vet', { attrs: { animal_event_uid: 'e1' } })
  add(db, 'work_days', { day: '2026-11-02', person: 'A', task: 'weeding', wage: 300 })
  add(db, 'work_days', { day: '2026-11-02', person: 'B', wage: 200 })
  const by = new Map(moneyLines(db, '2026-11-01', '2026-11-30').map((l) => [l.what, l]))
  const got = (w: string) => { const l = by.get(w)!; return [l.amount, l.currency, l.base, l.made, l.task] }
  assert.deepEqual(got('seed'), [100, 'INR', 100, null, null])
  assert.deepEqual(got('pump'), [100, 'USD', null, 'assets', null])
  assert.deepEqual(got('drip'), [100, 'USD', 8350, null, null])
  assert.deepEqual(got('pump oil'), [100, 'INR', 100, null, null])
  assert.equal(got('goat')[3], 'animals'); assert.equal(got('vet')[3], 'animals')
  assert.deepEqual(got('A: weeding'), [300, 'INR', 300, 'work', 'weeding'])
  assert.deepEqual(got('B: farm work'), [200, 'INR', 200, 'work', ''])
})
