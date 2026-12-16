import { test } from 'node:test'
import assert from 'node:assert/strict'
import { currencyFor } from '../src/lib/currency.ts'

test('a new farm counts in its own country\'s money', () => {
  for (const [zone, lang, cur] of [['Asia/Kolkata', 'en-US', 'INR'], ['America/Denver', 'en-US', 'USD'], ['Europe/Berlin', 'en-US', 'EUR'],
    ['Africa/Nairobi', 'en-GB', 'KES'], ['Australia/Perth', 'en-GB', 'AUD'], ['+05:30', 'en-IN', 'INR'], ['', 'en', null]] as const)
    assert.equal(currencyFor(zone, lang), cur, `${zone} ${lang}`)
})
