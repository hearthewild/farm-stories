import { test } from 'node:test'
import assert from 'node:assert/strict'
import { pairingCode, plainDigits, readMoney, readNumber } from '../src/lib/number.ts'

test('numbers as people type them', () => {
  for (const [t, n] of [['1,250', 1250], ['1,20,000', 120000], ['1,250.50', 1250.5], ['12,34,567', 1234567], ['2,5', 2.5], ['2.5', 2.5], ['40', 40],
    ['₹ 500', 500], ['Rs. 1,500', 1500], ['.5', 0.5], ['೧೨೦', 120], ['१,२५०', 1250], ['௨௫', 25], ['1250.', 1250]] as [string, number][])
    assert.equal(readNumber(t), n, t)
})
test('what can’t be read in full is nothing, not a part of it', () => {
  for (const t of ['', 'abc', '12 bags', '1.2.3', '5-6', '1,2,3']) assert.equal(readNumber(t), null, t)
})
test('digits of the three scripts', () => assert.equal(plainDigits('೦೯ ௦௯ ०९'), '09 09 09'))
test('a comma after 0 is a decimal, several dot groups are thousands', () => {
  for (const [t, n] of [['0,125', 0.125], ['0,500', 0.5], ['0,5', 0.5], ['1.250.000', 1250000], ['12.500.000', 12500000], ['1.250', 1.25], ['1.250,50', 1250.5], ['1,25,000', 125000], ['0.125', 0.125]] as [string, number][])
    assert.equal(readNumber(t), n, t)
})
test('in a box for money 1.250 is 1250', () => {
  for (const [t, n] of [['1.250', 1250], ['12.500', 12500], ['₹ 1.250', 1250], ['1.25', 1.25], ['1.250,50', 1250.5], ['1,250', 1250], ['0.125', 0.125], ['1250.500', 1250.5], ['600', 600]] as [string, number][])
    assert.equal(readMoney(t), n, t)
  assert.equal(readMoney('lots'), null)
})
test('a pairing code typed any way', () => {
  for (const t of ['1234-5678-9012', '123456789012', ' 1234 5678 9012 ', '1234–5678–9012', '೧೨೩೪೫೬೭೮೯೦೧೨']) assert.equal(pairingCode(t), '1234-5678-9012', t)
  assert.equal(pairingCode(' 1234-5678 '), '1234-5678')
})
