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
  // as people copy and type it round the world; each of these once gave a place in the sea or the wrong half of the globe
  assert.deepEqual(parseSpot('12°58\'12.0"N 77°35\'24.0"E'), { lat: 12.97, lon: 77.59 })
  assert.deepEqual(parseSpot('33.93 S, 18.86 E'), { lat: -33.93, lon: 18.86 })
  assert.deepEqual(parseSpot('45.5N 122.6W'), { lat: 45.5, lon: -122.6 })
  for (const s of ['-33,93; 18,86', '-33,93, 18,86', '-33,93 18,86', '−33.93, 18.86']) assert.deepEqual(parseSpot(s), { lat: -33.93, lon: 18.86 }, s)
  assert.deepEqual(parseSpot('https://www.google.com/maps/@12.97,77.59,17z'), { lat: 12.97, lon: 77.59 })
  assert.deepEqual(parseSpot('12, 77'), { lat: 12, lon: 77 })
  for (const s of ['12.97', '12 58 12 77 35 24', '0, 0', '12,97', '12.97, 190']) assert.equal(parseSpot(s), null, s)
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

// What the old reader made of these is in the report of 16 Dec: ಇನ್ನೂರ ಐವತ್ತು gave 50, दो सौ पच्चीस gave 200.
const TABLE: Record<string, [string, number][]> = {
  Kannada: [['ನೂರು', 100], ['ನೂರ ಐವತ್ತು', 150], ['ನೂರಾ ಇಪ್ಪತ್ತು', 120], ['ನೂರೈವತ್ತು', 150], ['ನೂರರವತ್ತು', 160], ['ಇನ್ನೂರ ಐವತ್ತು', 250], ['ಇನ್ನೂರೈವತ್ತು', 250], ['ಮುನ್ನೂರ ಐವತ್ತು', 350],
    ['ನಾನೂರ ಎಪ್ಪತ್ತೈದು', 475], ['ಐನೂರು', 500], ['ಐದುನೂರು', 500], ['ಐದು ನೂರು', 500], ['ಆರುನೂರ ಐವತ್ತು', 650], ['ಏಳುನೂರು', 700], ['ಏಳ್ನೂರು', 700], ['ಎಂಟುನೂರ ಹತ್ತು', 810], ['ಒಂಬೈನೂರು', 900],
    ['ಸಾವಿರ', 1000], ['ಸಾವಿರದ ಐನೂರು', 1500], ['ಸಾವಿರದಿನ್ನೂರು', 1200], ['ಎರಡು ಸಾವಿರದ ಐನೂರು', 2500], ['ಎರಡು ಸಾವಿರದ ಐನೂರ ಐವತ್ತು', 2550], ['ಎರಡೂವರೆ ಸಾವಿರ', 2500], ['ಒಂದೂವರೆ', 1.5], ['ಮೂರೂವರೆ', 3.5],
    ['ಹತ್ತು ಸಾವಿರ', 10000], ['ಹದಿನೈದು ಸಾವಿರ', 15000], ['ಇಪ್ಪತ್ತೈದು', 25], ['ಮೂವತ್ತೆರಡು', 32], ['ನಲವತ್ತಮೂರು', 43], ['ಎಪ್ಪತ್ತೊಂಬತ್ತು', 79], ['ಎಂಭತ್ತು', 80], ['ಒಂದು ಲಕ್ಷದ ಇಪ್ಪತ್ತು ಸಾವಿರ', 120000],
    ['ಐನೂರಕ್ಕೆ', 500], ['೨ ಸಾವಿರದ ೫೦೦', 2500], ['೬೦೦', 600]],
  Tamil: [['நூறு', 100], ['நூற்று ஐம்பது', 150], ['நூற்றைம்பது', 150], ['நூற்றறுபது', 160], ['இருநூற்று ஐம்பது', 250], ['முந்நூற்று ஐம்பது', 350], ['முன்னூறு', 300], ['நானூற்று இருபத்தி ஐந்து', 425], ['ஐநூறு', 500], ['ஐந்நூறு', 500],
    ['அறுநூற்றி ஐம்பது', 650], ['எழுநூறு', 700], ['எண்ணூறு', 800], ['எட்டு நூறு', 800], ['தொள்ளாயிரம்', 900], ['தொள்ளாயிரத்து ஐம்பது', 950], ['ஆயிரம்', 1000], ['ஆயிரத்து ஐநூறு', 1500], ['ஆயிரத்தைநூறு', 1500],
    ['இரண்டாயிரம்', 2000], ['இரண்டாயிரத்து ஐந்நூறு', 2500], ['மூவாயிரம்', 3000], ['நாலாயிரம்', 4000], ['ஐயாயிரம்', 5000], ['ஆறாயிரத்து இருநூறு', 6200], ['ஒன்பதாயிரம்', 9000], ['பத்தாயிரம்', 10000], ['பதினைந்தாயிரம்', 15000],
    ['இருபத்தைந்து', 25], ['இருபத்தி ஐந்து', 25], ['முப்பத்திரண்டு', 32], ['நாற்பத்திமூன்று', 43], ['தொண்ணூற்று ஒன்பது', 99], ['இரண்டரை', 2.5], ['ஒன்றரை லட்சம்', 150000], ['ஒன்றரை ஆயிரம்', 1500], ['ஆயிரத்துக்கு', 1000], ['௨௫', 25]],
  Hindi: [['सौ', 100], ['डेढ़ सौ', 150], ['ढाई सौ', 250], ['सवा सौ', 125], ['सवा दो सौ', 225], ['साढ़े तीन सौ', 350], ['पौने दो सौ', 175], ['दो सौ पच्चीस', 225], ['पच्चीस सौ', 2500], ['पैंतीस', 35], ['उनतालीस', 39], ['निन्यानवे', 99],
    ['ढाई हजार', 2500], ['ढाई हज़ार', 2500], ['डेढ़ लाख', 150000], ['साढ़े सात हज़ार', 7500], ['दो हज़ार पाँच सौ पचास', 2550], ['ग्यारह सौ', 1100], ['एक लाख बीस हजार', 120000], ['डेढ़', 1.5], ['२ हज़ार ५००', 2500], ['दोसौ', 200]],
  English: [['two hundred and fifty', 250], ['twenty-five', 25], ['thousand', 1000], ['fifteen hundred', 1500], ['two and a half', 2.5], ['two and a half thousand', 2500], ['one thousand two hundred fifty', 1250], ['1.5 lakh', 150000], ['Rs.500', 500], ['500rs', 500]],
}
for (const [lang, rows] of Object.entries(TABLE))
  test(`numbers said in ${lang}`, () => {
    for (const [s, n] of rows) {
      assert.deepEqual(numbers(s).map((x) => x.n), [n], s)
      assert.deepEqual(numbers(s.normalize('NFD')).map((x) => x.n), [n], `${s}, letters and marks apart`)
      assert.equal(parseSpoken(`x ${s}`).amount, n, s)
    }
  })

test('a number not understood leaves the box empty, never a part of it', () => {
  for (const s of ['ರವಿ ಸಾವಿರದಪ್ಪ ಐವತ್ತು', 'ರವಿ ಪದ್ನೂರು ಐವತ್ತು', 'ravi two fifty', 'रवि साढ़े सौ', 'ரவி ஆயிரத்தப்ப ஐம்பது', 'two thousand three thousand'])
    assert.equal(parseSpoken(s).amount, undefined, s)
  assert.equal(parseSpoken('ರವಿ ಪದ್ನೂರು ಐವತ್ತು').text, 'ರವಿ ಪದ್ನೂರು ಐವತ್ತು')                      // the words stay on screen
  const h = parseSpoken('coffee two fifty sold 20 kg')                                       // and the weight is still the weight
  assert.equal(h.kg, 20); assert.equal(h.amount, undefined)
  assert.equal(parseSpoken('ಲಕ್ಷ್ಮಿ 600 ಕಳೆ').amount, 600)                                      // a name that begins like ಲಕ್ಷ
  assert.equal(parseSpoken('லட்சுமி 600 களை').amount, 600)
})

test('weights and days in words', () => {
  assert.equal(parseSpoken('पैंतीस किलो').kg, 35)
  assert.equal(parseSpoken('ಇಪ್ಪತ್ತೈದು ಕೆಜಿ').kg, 25)
  assert.equal(parseSpoken('20kg coffee').kg, 20)
  const a = parseSpoken('two and a half kg')
  assert.equal(a.kg, 2.5); assert.equal(a.amount, undefined); assert.equal(a.half, undefined)
  const b = parseSpoken('Ravi one and a half days 900', ctx)
  assert.equal(b.days, 1.5); assert.equal(b.amount, 900); assert.equal(b.half, undefined)
  assert.equal(parseSpoken('डेढ़ दिन').days, 1.5)
})

test('the person whose name was said most, and nobody when two fit', () => {
  const people = [{ uid: 'a', name: 'Ravi Kumar' }, { uid: 'b', name: 'Suresh Kumar' }, { uid: 'c', name: 'Ravi Gowda' }, { uid: 'd', name: 'ರವಿ' }, { uid: 'e', name: 'ರವಿಕುಮಾರ್' }]
  const who = (s: string) => parseSpoken(s, { people }).person
  assert.equal(who('Suresh Kumar 600 weeding'), 'b')
  assert.equal(who('Suresh 600'), 'b')
  assert.equal(who('Ravi Gowda 600'), 'c')
  assert.equal(who('Ravi 600'), undefined)
  assert.equal(who('Kumar 600'), undefined)
  assert.equal(who('ರವಿಕುಮಾರ್ 600'), 'e')
  assert.equal(who('ರವಿಗೆ 600'), 'd')
})

test('the longest crop, a sale or a purchase, dates and prices for one', () => {
  assert.equal(parseSpoken('black pepper 20 kg', { crops: ['Pepper', 'Black pepper'] }).crop, 'Black pepper')
  assert.equal(parseSpoken('pepper 20 kg', { crops: ['Pepper', 'Black pepper'] }).crop, 'Pepper')
  const d = parseSpoken('got diesel 500')
  assert.equal(d.sale, undefined); assert.equal(d.category, 'Fuel and power')
  assert.equal(parseSpoken('got 500 for coffee').sale, true)
  assert.equal(parseSpoken('sold manure 500').sale, true)
  assert.equal(parseSpoken('diesel 500 on 15 December 2026').amount, 500)
  assert.equal(parseSpoken('December 15 2026 diesel 500').amount, 500)
  assert.equal(parseSpoken('15 ಡಿಸೆಂಬರ್ 2026 ಡೀಸೆಲ್ 500').amount, 500)
  assert.equal(parseSpoken('seeds 2026').amount, 2026)                                          // no month: it may be the money
  const p = parseSpoken('coffee 600 per kg 20 kg')
  assert.equal(p.kg, 20); assert.equal(p.amount, undefined)
  const w = parseSpoken('3 days 600 each')
  assert.equal(w.days, 3); assert.equal(w.amount, undefined)
  assert.equal(parseSpoken('600 per day').amount, 600)
  assert.equal(parseSpoken('workers 600').amount, 600)
})
