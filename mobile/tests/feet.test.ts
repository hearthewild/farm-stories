// Metres and feet on the phone (src/lib/feet.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { LENGTHS, scaleBar } from '../src/lib/feet.ts'
const { m, ft } = LENGTHS

test('shown', () => {
  assert.equal(m.len(2.1), '2.1 m'); assert.equal(m.len(12.4), '12 m')
  assert.equal(ft.len(2.1), '6.9 ft'); assert.equal(ft.len(12), '39 ft'); assert.equal(ft.acc(3), '10 ft')
})
test('typed feet are kept in metres and read back the same', () => {
  for (const x of ['0.5', '2', '6', '6,5', '40', '99']) assert.equal(ft.box(ft.metres(x)), x.replace(',', '.'))
  assert.equal(m.metres('0.6'), 0.6); assert.ok(isNaN(m.metres('x'))); assert.ok(isNaN(ft.metres('')))
})
test("the farm's own words", () => {
  assert.equal(ft.said('2.1 m tall, healthy'), '6.9 ft tall, healthy')
  assert.equal(ft.said('Change Mango #1: place moved 12 m north'), 'Change Mango #1: place moved 39 ft north')
  assert.equal(ft.said('Planted 3 m apart'), 'Planted 3 m apart')   // a person's note is left as written
})
test('the scale bar is a round length that fits', () => {
  for (const u of ['m', 'ft'] as const) for (let z = 5; z <= 22; z++) {
    const b = scaleBar(u, z, 13, 90)
    assert.ok(b.px <= 90 && b.px > 30, `${u} ${z} ${b.label} ${b.px}`)
  }
})
