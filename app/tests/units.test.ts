import { test } from 'node:test'
import assert from 'node:assert/strict'
import { IMPERIAL, inUnits, METRIC } from '../src/lib/units.ts'

test("the farm's own sentences follow the units chosen", () => {
  const day = '**Weather** 14.7 mm of rain, 15.2 to 25.9 °C.'
  assert.equal(inUnits(day, METRIC), day)
  assert.equal(inUnits(day, IMPERIAL), '**Weather** 0.6 in of rain, 59 to 79 °F.')
  assert.equal(inUnits('Up to 34°C, 5–-2 °C at night, 1,250 mm a year', IMPERIAL), 'Up to 93 °F, 41–28 °F at night, 49 in a year')
})
