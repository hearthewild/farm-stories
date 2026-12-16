// The owner's approvals on the phone (src/lib/approvals.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { areaAt, fields, lately, outcome, placeOf, sameEntry, sketch, verdict, type Approvals, type HeldEntry, type LL } from '../src/lib/approvals.ts'

const e = (x: Partial<HeldEntry> = {}): HeldEntry => ({ uid: 'e1', what: 'expenses', line: 'Spent 350', by: 'Ravi’s phone', at: '2026-12-16T06:00:00Z', state: 'waiting',
  reason: null, decided_at: null, body: { uid: 'e1', kind: 'expense', amount: 350, currency: 'INR', supplier: '', day: '2026-12-16' }, media: [], ...x })
const list = (waiting: HeldEntry[], decided: HeldEntry[] = []): Approvals => ({ on: true, waiting, decided })
const square = (name: string, r: number) => ({ properties: { uid: name, name, layer: 'plot' }, geometry: { type: 'Polygon', coordinates: [[[76 - r, 12 - r], [76 + r, 12 - r], [76 + r, 12 + r], [76 - r, 12 + r], [76 - r, 12 - r]]] } })

test('lately: three days, newest first, with what was decided', () => {
  const now = Date.parse('2026-12-16T12:00:00Z')
  const a = list([], [e({ uid: 'old', state: 'approved', decided_at: '2026-12-12T12:00:00Z' }), e({ uid: 'x', state: 'approved', decided_at: '2026-12-15T12:00:00Z' }),
    e({ uid: 'y', state: 'sent_back', reason: 'Declined. Nothing to do again.', decided_at: '2026-12-16T11:00:00Z' })])
  assert.deepEqual(lately(a, now).map((x) => [x.uid, verdict(x)]), [['y', 'declined'], ['x', 'approved']])
})
test('an answer lost on the way is looked up, not repeated blindly', () => {
  const done = e({ state: 'approved', decided_at: '2026-12-16T11:00:00Z' })
  assert.equal(outcome(list([], [done]), 'e1', 'approved'), 'done')
  assert.equal(outcome(list([e()]), 'e1', 'approved'), 'waits')
  assert.equal(outcome(list([], [e({ state: 'sent_back', reason: 'one day, not two' })]), 'e1', 'approved'), 'sent_back')
  assert.equal(outcome(list([]), 'e1', 'approved'), 'gone')
})
test('an entry the worker changed meanwhile is not the same one', () => {
  assert.equal(sameEntry(e(), e({ media: [{ name: 'a.jpg' }] })), true)
  assert.equal(sameEntry(e(), e({ body: { ...e().body, amount: 3500 } })), false)
})
test('fields: what was typed, without ids and empty boxes; a change says what it was', () => {
  assert.deepEqual(fields(e()).map((f) => f.key), ['money_kind', 'amount', 'day'])
  assert.deepEqual(fields(e({ what: 'plant_edit', body: { changes: { variety: ['Karimunda', 'Panniyur 1'], notes: [null, 'x'] } } })),
    [{ key: 'variety', value: 'Panniyur 1', was: 'Karimunda' }, { key: 'notes', value: 'x' }])
})
test('place: a new plant, a move, and a change that moves nothing', () => {
  const now: LL = [76, 12]
  assert.deepEqual(placeOf(e({ what: 'plant', body: { lat: 12.1, lon: 76.1, accuracy_m: 4, how: 'gps' } }), null), { at: [76.1, 12.1], was: null, acc: 4, how: 'gps' })
  assert.deepEqual(placeOf(e({ what: 'plant_edit', body: { set: { move: { lat: 12.1, lon: 76.1 } } } }), now), { at: [76.1, 12.1], was: now, acc: null, how: null })
  assert.deepEqual(placeOf(e({ what: 'plant_edit', body: { set: { variety: 'x' } } }), now).at, now)
  assert.equal(placeOf(e(), now).at, null)
})
test('the smallest area that holds it', () => {
  assert.equal(areaAt([76, 12], [square('Farm', 0.01), square('Kitchen garden', 0.0005)]), 'Kitchen garden')
  assert.equal(areaAt([76.005, 12], [square('Farm', 0.01), square('Kitchen garden', 0.0005)]), 'Farm')
  assert.equal(areaAt([77, 12], [square('Farm', 0.01)]), null)
})
test('the little map: north is up, both places fit, the nearest plants are named', () => {
  const s = sketch([76, 12], [76, 12.001], [square('Farm', 0.01)], [{ name: 'Mango #1', at: [76.0001, 12] }, { name: 'Far', at: [76.01, 12] }])
  assert.ok(s.was![1] < s.at[1], 'the old place, to the north, is higher up')
  for (const p of [s.at, s.was!]) assert.ok(p[0] >= 0 && p[0] <= s.w && p[1] >= 0 && p[1] <= s.h)
  assert.deepEqual(s.near.map((n) => [n.name, Math.round(n.metres)]), [['Mango #1', 11]])
  assert.equal(s.areas.length, 1)
})
