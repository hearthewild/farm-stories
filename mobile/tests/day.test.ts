// The phone's own days, where UTC is still yesterday, and what old weather may still say. Run: node --test tests/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { aroundToday, dayOfStamp, lastDays } from '../src/lib/day.ts'
import { rain30, readingAge, STILL_NOW } from '../src/lib/weatherNow.ts'

const inZone = (tz: string, fn: () => void) => { const was = process.env.TZ; process.env.TZ = tz; try { fn() } finally { if (was === undefined) delete process.env.TZ; else process.env.TZ = was } }

test('early morning in India is today, not UTC’s yesterday', () => inZone('Asia/Kolkata', () => {
  const now = new Date('2026-11-30T20:30:00Z')            // 1 December, 2:00 in the morning
  assert.deepEqual(aroundToday(now), { day: '2026-12-01', month: '2026-12', week: '2026-12-08' })
  assert.equal(dayOfStamp('2026-11-30T20:30:00.000Z'), '2026-12-01')
  assert.equal(dayOfStamp('2026-11-30'), '2026-11-30')
  assert.deepEqual(lastDays(3, now), ['2026-11-29', '2026-11-30', '2026-12-01'])
}))
test('an evening in America is still today', () => inZone('America/Los_Angeles', () => {
  const now = new Date('2026-12-01T03:00:00Z')            // 30 November, 7 in the evening
  assert.equal(aroundToday(now).month, '2026-11')
  assert.equal(dayOfStamp('2026-12-01T03:00:00Z'), '2026-11-30')
  assert.deepEqual(lastDays(2, new Date('2026-11-02T04:00:00Z')), ['2026-10-31', '2026-11-01'])     // the day the clocks change
}))
test('the weather is "now" only for two hours', () => {
  const at = '2026-12-01T06:00:00Z', later = (min: number) => Date.parse(at) + min * 60000
  assert.equal(readingAge(5, at, later(60)), 65)
  assert.ok(readingAge(100, at, later(30)) > STILL_NOW)
  assert.ok(readingAge(undefined, at, later(119)) < STILL_NOW)
  assert.equal(readingAge(5, at, later(-30)), 5)           // the phone's clock was put back
})
test('30 days’ rain is this year’s, the first in the computer’s list', () => {
  assert.deepEqual(rain30([{ rain_mm: 12 }, { rain_mm: 80 }], 60), { mm: 12, usual: 60 })
  assert.equal(rain30([], 60), undefined)
})
