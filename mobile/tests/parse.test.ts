// The free voice: what a farmer says, turned into a form's fields (src/simple/parse.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { numbers, parseSpoken } from '../src/simple/parse.ts'

const ctx = { people: [{ uid: 'w1', name: 'Ravi Kumar' }, { uid: 'w2', name: 'Lakshmi' }, { uid: 'w3', name: 'ರವಿ' }], crops: ['Coffee', 'Pepper', 'ಕಾಫಿ'] }

test('numbers in words and digits', () => {
  const n = (s: string) => numbers(s).map((x) => x.n)
  assert.deepEqual(n('six hundred'), [600])
  assert.deepEqual(n('two thousand five hundred'), [2500])
  assert.deepEqual(n('one lakh twenty thousand'), [120000])
  assert.deepEqual(n('₹1,250 for seed'), [1250])
  assert.deepEqual(n('दो हज़ार पांच सौ'), [2500])
  assert.deepEqual(n('ಆರುನೂರು'), [600])
  assert.deepEqual(n('ಎರಡು ಸಾವಿರ'), [2000])
  assert.deepEqual(n('அறுநூறு'), [600])
  assert.deepEqual(n('மூன்று ஆயிரம்'), [3000])
  assert.deepEqual(n('12.5 kg'), [12.5])
})

test('a work day', () => {
  const h = parseSpoken('Ravi six hundred weeding', ctx)
  assert.equal(h.person, 'w1'); assert.equal(h.amount, 600); assert.equal(h.task, 'weeding')
  assert.equal(parseSpoken('Lakshmi half day, not paid', ctx).half, true)
  assert.equal(parseSpoken('Lakshmi half day, not paid', ctx).unpaid, true)
  const k = parseSpoken('ರವಿ 600 ಕಳೆ', ctx)
  assert.equal(k.person, 'w3'); assert.equal(k.amount, 600); assert.equal(k.task, 'weeding')
})

test('money and harvests', () => {
  const e = parseSpoken('diesel 850 rupees', ctx)
  assert.equal(e.category, 'Fuel and power'); assert.equal(e.amount, 850); assert.equal(e.sale, undefined)
  const s = parseSpoken('sold 120 kg coffee for 18000', ctx)
  assert.equal(s.sale, true); assert.equal(s.kg, 120); assert.equal(s.amount, 18000); assert.equal(s.crop, 'Coffee')
  const h = parseSpoken('बीज दो हज़ार', ctx)
  assert.equal(h.category, 'Seeds and plants'); assert.equal(h.amount, 2000)
  const t = parseSpoken('ಕಾಫಿ 50 ಕೆಜಿ ಮಾರಾಟ 7500', ctx)
  assert.equal(t.crop, 'ಕಾಫಿ'); assert.equal(t.kg, 50); assert.equal(t.amount, 7500); assert.equal(t.sale, true)
})

test('a typed GPS point is read, and nonsense is not', async () => {
  const { parseSpot } = await import('../src/simple/spot.ts')
  assert.deepEqual(parseSpot('12.9716, 77.5946'), { lat: 12.9716, lon: 77.5946 })
  assert.deepEqual(parseSpot('12.9716° N 77.5946° E'), { lat: 12.9716, lon: 77.5946 })
  assert.equal(parseSpot('hello'), null)
  assert.equal(parseSpot('95, 77'), null)
})

test('numbers said half in digits, and days that are not money', () => {
  const n = (s: string) => numbers(s).map((x) => x.n)
  assert.deepEqual(n('2 thousand 500'), [2500])
  assert.deepEqual(n('1 lakh 20 thousand'), [120000])
  assert.deepEqual(n('120 18000'), [120, 18000])
  assert.deepEqual(n('2 हज़ार 500'), [2500])
  const a = parseSpoken('Ravi 2 days weeding', ctx)
  assert.equal(a.days, 2); assert.equal(a.amount, undefined); assert.equal(a.task, 'weeding')
  const b = parseSpoken('Ravi six hundred two days', ctx)
  assert.equal(b.amount, 600); assert.equal(b.days, 2)
  const d = parseSpoken('ರವಿ 3 ದಿನ 1800', ctx)
  assert.equal(d.days, 3); assert.equal(d.amount, 1800)
  assert.equal(parseSpoken('sold 40 kg tomatoes for 120 dollars').amount, 120)
})
