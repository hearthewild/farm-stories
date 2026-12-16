import { test } from 'node:test'
import assert from 'node:assert/strict'
import { plainDigits, readNumber } from '../src/lib/number.ts'

test('numbers as people type them', () => {
  for (const [t, n] of [['1,250', 1250], ['1,20,000', 120000], ['1,250.50', 1250.5], ['12,34,567', 1234567], ['2,5', 2.5], ['2.5', 2.5], ['40', 40],
    ['₹ 500', 500], ['Rs. 1,500', 1500], ['.5', 0.5], ['೧೨೦', 120], ['१,२५०', 1250], ['௨௫', 25], ['1250.', 1250]] as [string, number][])
    assert.equal(readNumber(t), n, t)
})
test('what can’t be read in full is nothing, not a part of it', () => {
  for (const t of ['', 'abc', '12 bags', '1.2.3', '5-6', '1,2,3']) assert.equal(readNumber(t), null, t)
})
test('digits of the three scripts', () => assert.equal(plainDigits('೦೯ ௦௯ ०९'), '09 09 09'))
