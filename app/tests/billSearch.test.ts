import assert from 'node:assert/strict'
import { test } from 'node:test'
import { findBills } from '../src/lib/billSearch.ts'

const bills = [
  { day: '2024-05-14', amount: 3650, kind: 'expense', supplier: 'Green Leaf Nursery (Hill Road)', what: 'Saplings', category: 'Seeds and plants', invoice_no: 'GL/204', notes: 'two jackfruit' },
  { day: '2026-05-29', amount: 24630.5, kind: 'expense', supplier: 'Green Leaf Nursery (Hill Road)', what: 'Pepper vines', category: 'Seeds and plants' },
  { day: '2026-06-01', amount: 900, kind: 'expense', supplier: null, what: 'Vermicompost', category: 'Manure and compost', receipts: [{ caption: 'worms.pdf' }] },
]
const found = (q: string) => findBills(bills, q).map((b) => b.amount)

test('a shop is found in every year', () => assert.deepEqual(found('green nursery'), [3650, 24630.5]))
test('every word has to be there', () => assert.deepEqual(found('nursery pepper'), [24630.5]))
test('a bill number, a note, an amount, a month, a file name', () => {
  assert.deepEqual(found('gl/204'), [3650]); assert.deepEqual(found('Jackfruit'), [3650])
  assert.deepEqual(found('₹3,650'), [3650]); assert.deepEqual(found('june 2026'), [900]); assert.deepEqual(found('worms'), [900])
})
test('nothing typed finds nothing', () => assert.deepEqual(found('  '), []))

test('a bill changed or given a photo is found by its new words, and no longer by the old', () => {
  const was = { day: '2026-02-28', amount: 100, kind: 'expense', what: 'Neem cake', receipts: [] }
  assert.equal(findBills([was], 'neem february').length, 1)
  const now = { ...was, day: '2026-03-01', what: 'Bone meal', receipts: [{ caption: 'shop-bill.jpg' }] }     // the farm sends the line again
  assert.equal(findBills([now], 'bone march shop-bill').length, 1)
  assert.equal(findBills([now], 'neem').length, 0)
  assert.equal(findBills([now], 'february').length, 0)
})
