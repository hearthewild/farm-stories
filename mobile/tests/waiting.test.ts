// The phone's own new plants, kept on its map until the farm has them (src/lib/waiting.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { waitingPlants, type Held } from '../src/lib/waiting.ts'

const row = (x: object = {}) => ({ planting_uid: 'p1', spot_uid: 's1', species: 'Mango', variety: null, count: 1, planted_on: '2026-12-16', lat: 12, lon: 76,
  accuracy_m: 3, notes: null, at: '2026-12-16T06:00:00Z', synced: false, synced_at: null, refused: null, ...x })
const mango = { common_name: 'Mango', growth_form: 'Tree', events: [] }
const run = (local: object[], held: Held[] = [], asked: string | null = null, farm: object = {}) =>
  waitingPlants({ local: local as never, held, asked, farm: farm as never, moments: () => [] })
const held: Held[] = [{ uid: 'p1', what: 'plant', at: '2026-12-16T06:01:00Z', body: { planting_uid: 'p1', spot_uid: 's1', species: 'Mango', lat: 12, lon: 76 } }]

test('a new plant stays from saving to the OK', () => {
  assert.equal(run([row()]).p1.waits, 'send')
  const sent = row({ synced: true, synced_at: '2026-12-16T06:01:00Z' })
  assert.equal(run([sent], [], '2026-12-16T05:00:00Z').p1.waits, 'sent')           // sent, and not asked since
  assert.equal(run([sent], held, '2026-12-16T06:02:00Z').p1.waits, 'owner')
  assert.deepEqual(run([sent], held, '2026-12-16T06:02:00Z', { p1: mango }), {})   // the farm has it now
  assert.deepEqual(run([sent], [], '2026-12-16T06:02:00Z'), {})                    // sent back, or an old one
})
test('a refused one says so, and one only put on the map is not new', () => {
  assert.equal(run([row({ refused: 'no' })]).p1.waits, 'refused')
  assert.deepEqual(run([row({ extra: { place: true } })]), {})
})
test('it takes the form the farm knows for its kind', () => assert.equal(run([row()], [], null, { p9: mango }).p1.growth_form, 'Tree'))
