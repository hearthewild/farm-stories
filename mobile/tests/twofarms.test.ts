// Two farms: a farm made in Lite, then a computer that keeps another (beta feedback, 14 Dec). The sync asks before
// anything moves, unless the phone's farm is only a name. Run: node --test tests/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createFarm } from '../src/farm/store.ts'
import { addExpense, removeExpense } from '../src/farm/records.ts'
import { addPlant, addShape, kindFor } from '../src/farm/plants.ts'
import { farmSize, isBare, joinOf } from '../src/farm/both.ts'
import { nodeDb } from './nodedb.ts'

test('when a sync asks about two farms', () => {
  const x = { hasFarm: true, bare: false, computer: 'Sunbird Hollow', joined: null as string | null, apart: null as string | null }
  assert.equal(joinOf({ ...x, hasFarm: false }), 'start')                  // no farm yet: the computer's
  assert.equal(joinOf(x), 'ask')                                           // a farm of its own, never shared: ask
  assert.equal(joinOf({ ...x, bare: true }), 'join')                       // only a name: nothing to ask about
  assert.equal(joinOf({ ...x, joined: 'Sunbird Hollow' }), 'share')          // the same farm: carry on
  assert.equal(joinOf({ ...x, joined: 'Another farm' }), 'ask')            // shared with another computer's farm
  assert.equal(joinOf({ ...x, apart: 'Sunbird Hollow' }), 'apart')           // kept apart from this one
  assert.equal(joinOf({ ...x, apart: 'Another farm' }), 'ask')             // ...not from a third
})

test('what the phone’s farm holds', () => {
  const db = nodeDb()
  createFarm(db, { name: 'Hilltop', device: 'phone-test', timezone: 'Asia/Kolkata' })
  assert.ok(isBare(farmSize(db)))
  const e = addExpense(db, { day: '2026-12-14', amount: 600, what: 'Weeding' })
  addPlant(db, { kind: kindFor(db, 'Mango', 'tree', 'phone-test'), count: 1, day: '2026-12-14', at: [77.0005, 12.0005] }, 'phone-test')
  addShape(db, { tbl: 'areas', layer: 'boundary', geometry: { type: 'Polygon', coordinates: [[[77, 12], [77.001, 12], [77.001, 12.001], [77, 12]]] } }, 'phone-test')
  const n = farmSize(db)
  assert.equal(n.money, 1)
  assert.equal(n.plants, 1)
  assert.equal(n.map, 1)                       // the boundary; a plant's own spot is a plant, not the map
  assert.ok(!isBare(n))
  removeExpense(db, e)
  assert.equal(farmSize(db).money, 0)          // removed lines don't count
})
