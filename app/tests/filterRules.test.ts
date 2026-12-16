// What the farm map hides and shows. Run: cd app && npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { filtersToKeep, keptFilters, kindShown, NO_FILTERS } from '../src/map/filterRules.ts'

test('dead plants are hidden unless asked for, also where an older version had them on', () => {
  assert.equal(keptFilters(null).dead, false)
  assert.equal(keptFilters('{"dead":true,"kinds":["Mango"]}').dead, false)
  assert.deepEqual(keptFilters('{"dead":true,"kinds":["Mango"]}').kinds, ['Mango'])
  assert.equal(keptFilters(filtersToKeep({ ...NO_FILTERS, dead: true })).dead, true)   // asked for: kept
  assert.equal(keptFilters('not json').dead, false)
})

test('a kind the farm gets after some were unticked still shows', () => {
  const f = { kinds: ['Mango'], known: ['Mango', 'Teak'] }
  assert.equal(kindShown(f, 'Mango'), true)
  assert.equal(kindShown(f, 'Teak'), false)
  assert.equal(kindShown(f, 'Texas Sage'), true)
  assert.equal(kindShown({ kinds: ['Mango'] }, 'Teak'), false)
  assert.equal(kindShown({ kinds: [] }, 'Teak'), true)
})
