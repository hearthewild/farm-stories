// What the phone keeps from one look to the next (17 Dec): a page asks again after every sync and save, and is given the
// same answer only while nothing changed.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { Farm, phoneDb as d, sync } from './phone.ts'
import { nodeDb } from './nodedb.ts'
import { createFarm } from '../src/farm/store.ts'
import { add, addExpense, update } from '../src/farm/records.ts'
import { moneyLines, moneyTotals, workTotals } from '../src/farm/totals.ts'

const story = await import('../src/lib/story.ts'), phone = await import('../src/farm/phone.ts')
const plant = (name: string, number: number, more = {}) => ({ common_name: name, label: name, number, nickname: null, status: 'alive', spot_uid: null, events: [], ...more })
const farm = { m1: plant('Mango', 1), m2: plant('Mango', 2, { status: 'dead' }), m10: plant('Mango', 10), p1: plant('Black Pepper', 1, { area: 'Mango grove' }) }

test('the plants: the same answer until a sync, a save, or the owner’s word changes them', () => {
  d.cacheFarmMap({ plantings: farm })
  const a = story.plantings(), all = story.everyPlant()
  d.cacheFarmMap({ plantings: farm, farm: 'Sunbird Hollow' })          // the same farm came again
  assert.equal(story.plantings(), a); assert.equal(story.everyPlant(), all)

  d.savePlantEdit('m1', 'Mango', { nickname: 'Old one' })
  assert.equal(story.plantings().m1.nickname, 'Old one')
  assert.equal(a.m1.nickname, null)                                    // what a page still holds is not changed under it
  assert.equal(d.farmMap<typeof farm>('plantings')!.m1.nickname, null)
  d.saveEntry({ uid: 'e1', at: '2026-12-17T06:00:00Z', kind: 'died', subject_label: 'Mango #10', subject_uid: 'm10', notes: null, lat: null, lon: null, accuracy_m: null, media: [] })
  assert.deepEqual([story.plantings().m10.waits, story.plantings().m10.events.length], ['send', 1])
  d.forgetEntry('e1')
  assert.equal(story.plantings().m10.events.length, 0)
  d.savePlant({ planting_uid: 'n1', spot_uid: 's1', species: 'Teak', variety: null, count: 1, planted_on: '2026-12-17', lat: 12, lon: 76, accuracy_m: 3, notes: null })
  assert.equal(story.everyPlant().n1.waits, 'send')

  d.cacheFarmMap({ plantings: { ...farm, p1: plant('Black Pepper', 1, { status: 'dead' }) } })      // changed on the computer
  assert.equal(story.plantings().p1.status, 'dead')
  assert.equal(story.plantings().m1.nickname, 'Old one')
})
test('the search: the living first, by name, with how many in all', () => {
  const all = { ...farm, n1: plant('Mango', 3, { isNew: true }) } as never
  assert.deepEqual(story.findPlants('mango', 30, all).map(([u]) => u), ['p1', 'm1', 'm10', 'n1', 'm2'])
  assert.deepEqual(story.lookFor('mango', 2, all, true), { best: [['p1', farm.p1], ['m1', farm.m1]], n: 4 })
  assert.deepEqual(story.findPlants('mango 10', 30, all).map(([u]) => u), ['m10'])
  assert.equal(story.lookFor('  ', 6, all).n, 0)
})
test('the diary from the computer: written here only where it differs', () => {
  const e = (uid: string, more = {}) => ({ uid, at: '2026-12-10T07:00:00+05:30', day: '2026-12-10', text: uid, kind: 'written', starred: false, rev: '1', media: [], ...more })
  const stamps = () => d.diaryEntries('2026-12').map((x) => `${x.uid} ${x.text} ${x.stamp}`).sort()
  d.cacheDiary([e('a'), e('b'), e('c')], '2026-12-01')
  const was = stamps()
  d.cacheDiary([e('a'), e('b'), e('c')], '2026-12-01')
  assert.deepEqual(stamps(), was)
  d.writeDiary({ uid: 'c', at: '2026-12-10T07:00:00+05:30', text: 'mine', starred: false, photos: [] })
  d.cacheDiary([e('a', { text: 'new words', rev: '2' }), e('c')], '2026-12-01')      // a changed, b deleted there, c changed here
  assert.deepEqual(d.diaryEntries('2026-12').map((x) => [x.uid, x.text, x.pending]).sort(), [['a', 'new words', null], ['c', 'mine', 'change']])
})
test('a sync with nothing new draws no page again, and one that sends does', async () => {
  const drawn = () => (globalThis as { drawn?: number }).drawn ?? 0
  d.setSetting('laptop_address', 'http://farm:8787'); d.setSetting('pairing_code', 'CODE')
  const f = new Farm('Sunbird Hollow', 'a1')
  phone.startFarm('Sunbird Hollow'); d.setSetting('farm_with', 'Sunbird Hollow')
  await sync(f); await sync(f)
  const n = drawn(), v = phone.farmVersion()
  await sync(f)
  assert.equal(drawn(), n); assert.equal(phone.farmVersion(), v)
  addExpense(phone.farmDb(), { day: '2026-12-17', kind: 'expense', amount: 5, category: 'Other' })
  assert.notEqual(phone.farmVersion(), v)
  await sync(f)
  assert.equal(drawn(), n + 1)
})
test('sums in another currency, half days by the hour, and only the first lines', () => {
  const db = nodeDb()
  createFarm(db, { name: 'F', device: 'x', timezone: 'Asia/Kolkata' })
  addExpense(db, { day: '2026-12-01', kind: 'expense', amount: 100, category: 'Other' })
  addExpense(db, { day: '2026-12-02', kind: 'sale', amount: 10, currency: 'USD', category: 'Coffee', attrs: { rate: 80, rate_to: 'INR' } })
  const who = add(db, 'workers', { name: 'Ravi', day_wage: 400 })
  const w = add(db, 'work_days', { day: '2026-12-03', worker_uid: who.uid, hours: 4, wage: 200, task: 'pruning', paid: false })
  const t = moneyTotals(db)
  assert.deepEqual([t.spent, t.sold, t.net, t.lines], [300, 800, 500, 3])
  assert.deepEqual(workTotals(db).by_person, [{ name: 'Ravi', days: 0.5, cost: 200, unpaid: 200 }])
  assert.deepEqual(moneyLines(db, '', '9999', 2).map((l) => [l.day, l.made, l.task]), [['2026-12-03', 'work', 'pruning'], ['2026-12-02', null, null]])
  update(db, 'work_days', w.uid, { day: '2026-11-30', wage: 250 })           // to another day: its bill goes with it, not a second one
  assert.deepEqual(moneyLines(db, '', '9999').map((l) => [l.day, l.amount]), [['2026-12-02', 10], ['2026-12-01', 100], ['2026-11-30', 250]])
})
