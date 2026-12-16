// Numbers said as words, in English, Kannada, Tamil and Hindi: "six hundred", "ಎರಡು ಸಾವಿರದ ಐನೂರು", "இரண்டாயிரத்து ஐந்நூறு",
// "साढ़े तीन सौ". Kannada and Tamil join number words and change their endings before the next one (ಇನ್ನೂರು → ಇನ್ನೂರ ಐವತ್ತು),
// so joined words are taken apart. A number that isn't understood in full is marked `bad`, never read in part.
// Tested in mobile/tests/parse.test.ts.
import { plainDigits } from '../lib/number.ts'

/** One spelling for what is written in two: हज़ार/हजार, पाँच/पांच, ಎಂಭತ್ತು/ಎಂಬತ್ತು. */
export const norm = (s: string) => s.toLowerCase().normalize('NFC').replace(/[​-‍़]/g, '').replace(/ँ/g, 'ं').replace(/ಂಭ/g, 'ಂಬ')

// What a number word does: a value (`ten`: another 1–9 may follow, "twenty five"), a scale, or Hindi's quarter words
// (साढ़े +½, सवा +¼, पौने −¼ to the number after them).
type Part = { v: number; ten?: boolean } | { x: number } | { q: number }
const NUM = new Map<string, Part[]>()
const put = (words: string, ...p: Part[]) => { for (const w of words.split(' ')) NUM.set(norm(w), p) }

// ---- English
'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'
  .split(' ').forEach((w, v) => put(w, { v }))
'twenty thirty forty fifty sixty seventy eighty ninety'.split(' ').forEach((w, i) => put(w, { v: 20 + 10 * i, ten: true }))
put('hundred', { x: 100 }); put('thousand', { x: 1000 }); put('lakh lakhs lac lacs', { x: 1e5 }); put('crore crores', { x: 1e7 })

// ---- Hindi: every number to 99 has its own word
const HINDI = `एक|दो|तीन|चार|पांच|छह छः छे|सात|आठ|नौ|दस|ग्यारह|बारह|तेरह|चौदह|पंद्रह पन्द्रह|सोलह|सत्रह सतरह|अठारह अट्ठारह|उन्नीस|बीस
|इक्कीस|बाईस बाइस|तेईस तेइस|चौबीस|पच्चीस पचीस|छब्बीस|सत्ताईस सत्ताइस|अट्ठाईस अठाईस अट्ठाइस अठाइस|उनतीस उन्तीस|तीस
|इकतीस इकत्तीस|बत्तीस|तैंतीस तेंतीस तैतीस|चौंतीस चौतीस|पैंतीस पैतीस|छत्तीस|सैंतीस सैतीस|अड़तीस|उनतालीस उन्तालीस|चालीस
|इकतालीस|बयालीस बियालीस|तैंतालीस तैतालीस|चौवालीस चवालीस चौंवालीस|पैंतालीस पैतालीस|छियालीस|सैंतालीस सैतालीस|अड़तालीस|उनचास उन्चास|पचास
|इक्यावन|बावन|तिरपन तिरेपन|चौवन चव्वन|पचपन|छप्पन|सत्तावन|अट्ठावन अठावन|उनसठ|साठ
|इकसठ|बासठ|तिरसठ तिरेसठ|चौंसठ चौसठ|पैंसठ पैसठ|छियासठ|सड़सठ सरसठ|अड़सठ|उनहत्तर|सत्तर
|इकहत्तर|बहत्तर|तिहत्तर|चौहत्तर|पचहत्तर पिचहत्तर|छिहत्तर|सतहत्तर|अठहत्तर|उनासी उन्यासी|अस्सी
|इक्यासी|बयासी|तिरासी|चौरासी|पचासी|छियासी|सत्तासी|अट्ठासी अठासी|नवासी|नब्बे
|इक्यानवे इक्यानबे|बानवे बानबे|तिरानवे तिरानबे|चौरानवे चौरानबे|पचानवे पंचानवे पचानबे पंचानबे|छियानवे छियानबे|सत्तानवे सत्तानबे|अट्ठानवे अठानवे अट्ठानबे|निन्यानवे निन्यानबे`
HINDI.replace(/\n/g, '').split('|').forEach((ws, i) => put(ws, { v: i + 1 }))
put('सौ', { x: 100 }); put('हजार', { x: 1000 }); put('लाख', { x: 1e5 }); put('करोड़', { x: 1e7 })
put('डेढ़', { v: 1.5 }); put('ढाई अढ़ाई', { v: 2.5 })
put('साढ़े', { q: 0.5 }); put('सवा', { q: 0.25 }); put('पौने पौन', { q: -0.25 })

// ---- Kannada. The form before another number ends in -a: ನೂರ, ಇಪ್ಪತ್ತ, ಸಾವಿರದ
const KN_ONES = 'ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು ಹತ್ತು'.split(' ')
KN_ONES.forEach((w, i) => {
  put(w, { v: i + 1 })
  for (const half of ['ೂವರೆ', 'ುವರೆ']) put(w.slice(0, -1) + half, { v: i + 1.5 })       // ಎರಡೂವರೆ: two and a half
})
'ಹನ್ನೊಂದು ಹನ್ನೆರಡು ಹದಿಮೂರು ಹದಿನಾಲ್ಕು ಹದಿನೈದು ಹದಿನಾರು ಹದಿನೇಳು ಹದಿನೆಂಟು ಹತ್ತೊಂಬತ್ತು'.split(' ').forEach((w, i) => put(w, { v: 11 + i }))
'ಇಪ್ಪತ್ತ|ಮೂವತ್ತ|ನಲವತ್ತ ನಲ್ವತ್ತ|ಐವತ್ತ|ಅರವತ್ತ ಅರುವತ್ತ|ಎಪ್ಪತ್ತ|ಎಂಬತ್ತ|ತೊಂಬತ್ತ'.split('|').forEach((ws, i) => {
  for (const w of ws.split(' ')) put(`${w}ು ${w} ${w.slice(0, -1)}`, { v: 20 + 10 * i, ten: true })
})
put('ನೂರು ನೂರ ನೂರಾ', { x: 100 }); put('ಸಾವಿರ ಸಾವಿರದ', { x: 1000 }); put('ಲಕ್ಷ ಲಕ್ಷದ', { x: 1e5 }); put('ಕೋಟಿ', { x: 1e7 })
'ಇನ್ನೂರ|ಮುನ್ನೂರ|ನಾನೂರ ನಾಲ್ನೂರ|ಐನೂರ ಐದ್ನೂರ|ಆರ್ನೂರ|ಏಳ್ನೂರ|ಎಂಟ್ನೂರ|ಒಂಬೈನೂರ'.split('|').forEach((ws, i) => {
  for (const w of ws.split(' ')) put(`${w}ು ${w} ${w}ಾ`, { v: i + 2 }, { x: 100 })
})

// ---- Tamil. The form before another number: நூற்று, இருபத்தி, ஆயிரத்து
'ஒன்று ஒண்ணு|இரண்டு ரெண்டு|மூன்று மூணு|நான்கு நாலு|ஐந்து அஞ்சு|ஆறு|ஏழு|எட்டு|ஒன்பது ஒம்பது|பத்து'.split('|').forEach((ws, i) => {
  put(ws, { v: i + 1 })
  for (const w of ws.split(' ')) put(w.slice(0, -1) + 'ரை', { v: i + 1.5 })                // இரண்டரை: two and a half
})
'பதினொன்று பதினோன்று|பன்னிரண்டு பன்னிரெண்டு பனிரெண்டு|பதிமூன்று பதிமூணு|பதினான்கு பதினாலு|பதினைந்து பதினஞ்சு|பதினாறு|பதினேழு|பதினெட்டு|பத்தொன்பது பத்தொம்பது'
  .split('|').forEach((ws, i) => put(ws, { v: 11 + i }))
'இருபது|முப்பது|நாற்பது|ஐம்பது அம்பது|அறுபது|எழுபது|எண்பது எம்பது'.split('|').forEach((ws, i) => {
  for (const w of ws.split(' ')) { const s = w.slice(0, -1) + '்த'; put(`${w} ${s}ு ${s}ி`, { v: 20 + 10 * i, ten: true }) }
})
put('தொண்ணூறு தொண்ணூற்று தொண்ணூற்றி', { v: 90, ten: true })
put('நூறு நூற்று நூற்றி', { x: 100 }); put('ஆயிரம் ஆயிரத்து ஆயிரத்தி', { x: 1000 }); put('லட்சம் லட்சத்து இலட்சம் இலட்சத்து', { x: 1e5 }); put('கோடி', { x: 1e7 })
'இருநூ|முந்நூ முன்னூ முன்நூ|நானூ நாநூ|ஐந்நூ ஐநூ ஐந்நு அஞ்ஞூ|அறுநூ|எழுநூ|எண்ணூ எண்நூ'.split('|').forEach((ws, i) => {
  for (const w of ws.split(' ')) put(`${w}று ${w}ற்று ${w}ற்றி`, { v: i + 2 }, { x: 100 })
})
put('தொள்ளாயிரம் தொள்ளாயிரத்து தொள்ளாயிரத்தி', { v: 9 }, { x: 100 })
for (const [w, v] of [['ஓராயிர', 1], ['ஈராயிர', 2], ['மூவாயிர', 3], ['ஐயாயிர', 5], ['ஒன்பதினாயிர', 9], ['பதினாயிர', 10]] as [string, number][])
  put(`${w}ம் ${w}த்து ${w}த்தி`, { v }, { x: 1000 })

// ---- joined words: ಇಪ್ಪತ್ತೈದು = ಇಪ್ಪತ್ತು + ಐದು, இரண்டாயிரம் = இரண்டு + ஆயிரம் (the second word's first vowel becomes a sign)
const VOWEL: Record<string, string> = { 'ಾ': 'ಆ', 'ಿ': 'ಇ', 'ೀ': 'ಈ', 'ು': 'ಉ', 'ೆ': 'ಎ', 'ೇ': 'ಏ', 'ೈ': 'ಐ', 'ೊ': 'ಒ', 'ೋ': 'ಓ',
  'ா': 'ஆ', 'ி': 'இ', 'ீ': 'ஈ', 'ு': 'உ', 'ெ': 'எ', 'ே': 'ஏ', 'ை': 'ஐ', 'ொ': 'ஒ', 'ோ': 'ஓ' }
const NATIVE = /^[ऀ-෿]/
function wordParts(w: string): Part[] | null {
  const known = NUM.get(w)
  if (known || !NATIVE.test(w) || /(ನೂರಾರು|ಸಾವಿರಾರು)$/.test(w)) return known ?? null      // "hundreds of" is no number
  for (const [end, u] of [['ಕ್ಕೆ', 'ು'], ['ிற்கு', 'ு'], ['க்கு', 'ு']])                  // "for 500": ಐನೂರಕ್ಕೆ, ஐநூற்றுக்கு
    if (w.endsWith(end) && w.length > end.length) { const s = w.slice(0, -end.length); return wordParts(s) ?? NUM.get(s + u) ?? null }
  for (let k = w.length - 1; k >= 2; k--) {
    const a = w.slice(0, k), b = w.slice(k)
    const stem = NUM.get(a) ?? NUM.get(a + 'ು') ?? NUM.get(a + 'ு')
    if (!stem) continue
    const tries = VOWEL[b[0]] ? [VOWEL[b[0]] + b.slice(1)] : b[0] === 'ய' && VOWEL[b[1]] ? [VOWEL[b[1]] + b.slice(2)] : [...(NUM.has(a) ? [b] : []), 'ಅ' + b, 'அ' + b]
    for (const t of tries) { const rest = wordParts(t); if (rest) return [...stem, ...rest] }
  }
  return null
}
// A word that must be a number, but is not one we know: then the number around it is not understood. (ನ್ನೂರು also ends
// the names of places, so it counts only in the words above.)
const NUMBERISH = new RegExp(['^(ಇಪ್ಪತ್|ಮೂವತ್|ನಲ್?ವತ್|ಐವತ್|ಅರು?ವತ್|ಎಪ್ಪತ್|ಎಂಬತ್|ತೊಂಬತ್|ಹದಿನ|ಹನ್ನ[ೊೆ]|ಸಾವಿರ|ಇನ್ನೂರ|ಮುನ್ನೂರ)', '([^್]|[^ನ]್)ನೂರು?$', 'ಸಾವಿರದ?$',
  '^(இருபத|முப்பத|நாற்பத|ஐம்பத|அறுபத|எழுபத|எண்பத|தொண்ணூ|பதின|நூற்ற|ஆயிர)', '(நூறு|நூற்று|னூறு|னூற்று|[ாஆ]யிரம்|[ாஆ]யிரத்து|லட்சம்)$', '.(सौ|हजार|लाख)$'].join('|'))

// ---- the words of what was said
export const DAYS = ['day', 'days', 'दिन', 'दिनों', 'ದಿನ', 'ದಿನಗಳು', 'நாள்', 'நாட்கள்', 'நாள்கள்']
export const KG = ['kg', 'kgs', 'kilo', 'kilos', 'kilogram', 'kilograms', 'किलो', 'किग्रा', 'ಕೆಜಿ', 'ಕೆ.ಜಿ', 'ಕಿಲೋ', 'ಕಿಲೊ', 'கிலோ']
const CASH = /^(rs|rupees?|dollars?|euros?|shillings?|ksh|रुपये|रुपए|रुपया|रूपये|रु|ರೂಪಾಯಿ|ರೂಪಾಯಿಗಳು|ರೂಪಾಯಿಗೆ|ರೂ|ரூபாய்|ரூபாய்க்கு|ரூபா|ரூ)$/
export type Tok = { w: string; n?: number }
export function tokens(text: string): Tok[] {
  const out: Tok[] = []
  const plain = plainDigits(norm(text)).replace(/[₹$€£]|\brs\b\.?/g, ' ').replace(/(\d)\s*\/\s*(?=[^\d\s])/g, '$1 per ')
    .replace(/([a-z])-(?=[a-z])/g, '$1 ')                                                    // twenty-five
    .replace(/(\d)(?!(?:st|nd|rd|th)\b)(?=[^\d\s.,:/-])/g, '$1 ').replace(/([^\d\s.,:/-])(?=\d)/g, '$1 ')  // 20kg, rs500
  for (const raw of plain.split(/[\s,]+(?=\D)|\s+/)) {
    const w = raw.replace(/[,.!?;:'"()]+$/g, '').replace(/^[,.!?;:'"()]+(?!\d)/g, '')
    if (!w || CASH.test(w)) continue
    const d = w.replace(/,/g, '')
    if (/^(\d+(\.\d+)?|\.\d+)$/.test(d)) out.push({ w, n: parseFloat(d) })
    else out.push({ w })
  }
  return out
}

export type Said = { n: number; at: number; to: number; next?: string; bad?: boolean }

/** One number from word `i`: how far it goes, and `bad` when its words don't make one number. */
function readAt(ts: Tok[], i: number): Said | null {
  let total = 0, hund = null as number | null, part = null as number | null, quarter = null as number | null
  let room = Infinity, big = Infinity          // the next part must be smaller than this; so must the next scale
  let bad = false, j = i
  const step = (p: Part): boolean => {         // false: it doesn't belong to this number
    if ('q' in p) { if (quarter != null || part != null || room < 1) return false; quarter = p.q; return true }
    if ('v' in p) {
      if (p.v >= room) return false
      part = (part ?? 0) + p.v + (quarter ?? 0)
      quarter = null
      room = p.ten ? 10 : 0
      return true
    }
    if (quarter != null) { if (quarter === 0.5) bad = true; part = 1 + quarter; quarter = null }   // सवा सौ is 125
    if (p.x === 100) {
      if (hund != null || (part ?? 1) >= 100) bad = true
      hund = (part ?? 1) * 100; part = null; room = 100
    } else {
      if (p.x >= big || (hund ?? 0) >= 1000) bad = true
      total += ((hund ?? 0) + (part ?? 0) || 1) * p.x
      hund = part = null; room = big = p.x
    }
    return true
  }
  while (j < ts.length) {
    const { w, n } = ts[j]
    const ps: Part[] | null = n != null ? [{ v: n }] : wordParts(w)
    if (ps) {
      if (j > i && 'v' in ps[0] && ps.length === 1 && DAYS.includes(ts[j + 1]?.w)) break    // "six hundred two days"
      if (!step(ps[0])) break
      if (!ps.slice(1).every(step)) bad = true
    } else if (w === 'and' && j > i) {
      const k = ts[j + 1]?.w === 'a' ? j + 2 : j + 1
      if (ts[k]?.w === 'half' && part != null) { part += 0.5; room = 0; j = k + 1; continue }                  // two and a half
      const next = ts[j + 1] && (ts[j + 1].n != null ? [{ v: ts[j + 1].n! }] : wordParts(ts[j + 1].w))
      if (!next || !('v' in next[0]) || next[0].v >= room || DAYS.includes(ts[j + 2]?.w)) break               // six hundred and fifty
    } else if (NUMBERISH.test(w)) bad = true
    else break
    j++
  }
  if (j === i) return null
  if (quarter === 0.5) bad = true              // साढ़े with no number after it
  const left = quarter != null ? 1 + quarter : 0                                                      // सवा किलो
  return { n: Math.round((total + (hund ?? 0) + (part ?? 0) + left) * 1000) / 1000, at: i, to: j, next: ts[j]?.w, ...(bad ? { bad } : {}) }
}

/** Numbers in the order they were said, digits or words; `bad` ones were heard but not understood. */
export function said(ts: Tok[]): Said[] {
  const found: Said[] = []
  for (let i = 0; i < ts.length;) {
    const x = readAt(ts, i)
    if (!x) { i++; continue }
    // two numbers in words with nothing between ("two fifty") are one number said in a way we don't know
    const last = found[found.length - 1]
    if (last?.to === i && ts[last.at].n == null && ts[i].n == null && ![...KG, ...DAYS].includes(x.next ?? '')) last.bad = x.bad = true
    found.push(x)
    i = x.to
  }
  return found
}
