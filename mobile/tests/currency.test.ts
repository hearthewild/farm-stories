import { test } from 'node:test'
import assert from 'node:assert/strict'
import { currencyFor, grouped, signOf } from '../src/lib/currency.ts'
import { readNumber } from '../src/lib/number.ts'

test('a new farm starts in its own country’s money', () => {
  assert.equal(currencyFor('en-US', 'Asia/Kolkata'), 'INR')      // an Indian phone set to American English
  assert.equal(currencyFor('en-US', 'America/Chicago'), 'USD')
  assert.equal(currencyFor('de-DE', 'Europe/Berlin'), 'EUR')
  assert.equal(currencyFor('en-KE', 'Africa/Nairobi'), 'KES')
  assert.equal(currencyFor('sw', 'Africa/Nairobi'), 'INR')       // not known: asked on the first page
})
test('amounts are grouped the way the currency is written', () => {
  assert.equal(signOf('INR') + grouped(125000, 'INR'), '₹1,25,000')
  assert.equal(signOf('USD') + grouped(1250000.5, 'USD'), '$1,250,000.50')
  assert.equal(signOf('KES') + grouped(900, 'KES'), 'KES 900')
})
test('amounts typed abroad are read', () => {
  assert.equal(readNumber('$1,250.50'), 1250.5)
  assert.equal(readNumber('€ 1.250,50'), 1250.5)
  assert.equal(readNumber('KES 900'), 900)
  assert.equal(readNumber('£12'), 12)
  assert.equal(readNumber('12 kg 5'), null)
})
