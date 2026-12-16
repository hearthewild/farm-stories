import { test } from 'node:test'
import assert from 'node:assert/strict'
import { since } from '../src/lib/day.ts'

test('time gone by; a moment that seems ahead (the clock was put back) was long ago, so whatever waits for it goes on', () => {
  const now = Date.now()
  assert.ok(Math.abs(since(now - 5000) - 5000) < 1000)
  assert.equal(since(now + 3600_000), Infinity)      // the clock went back an hour
  assert.equal(since(NaN), Infinity)
})
