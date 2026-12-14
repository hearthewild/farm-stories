// The phone's own writes and sums give the engine's answers for the same records (engine/tests/test_phonefarm.py).
// Run: node --test tests/   (from mobile/)
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createFarm, canWrite, meta } from '../src/farm/store.ts'
import { add, addExpense, remove, update, type Kind } from '../src/farm/records.ts'
import { simpleTotals } from '../src/farm/totals.ts'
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
