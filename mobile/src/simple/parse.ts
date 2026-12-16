// What was said, turned into a form's fields, on the phone and free: no AI, only the farm's own names and a few words
// in each language. "Ravi six hundred weeding" → Ravi, ₹600, weeding. The farmer always checks before saving.
// Numbers said as words are read in spoken.ts. What isn't sure is left for the farmer to type, never half filled.
// Tested in mobile/tests/parse.test.ts.
import { DAYS, KG, norm, said, tokens, type Said, type Tok } from './spoken.ts'

export type Heard = {
  amount?: number; kg?: number; days?: number; person?: string; task?: string; category?: string; sale?: boolean
  crop?: string; half?: boolean; unpaid?: boolean; text: string
}
type Ctx = { people?: { uid: string; name: string }[]; crops?: string[] }

const HALF = ['half', 'आधा', 'आधे', 'ಅರ್ಧ', 'அரை']

/** Numbers in the order they were said: digits, or words like "six hundred", "ಆರುನೂರು", "दो हज़ार पांच सौ". One that
 *  wasn't understood in full is left out. */
export const numbers = (text: string): Said[] => said(tokens(text)).filter((x) => !x.bad)

// A day of the month and a year are never the money: "15 December 2026 diesel 500".
const MONTHS = ('january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec ' +
  'जनवरी फरवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर सितम्बर अक्टूबर अक्तूबर नवंबर नवम्बर दिसंबर दिसम्बर ' +
  'ಜನವರಿ ಫೆಬ್ರವರಿ ಮಾರ್ಚ್ ಏಪ್ರಿಲ್ ಮೇ ಜೂನ್ ಜುಲೈ ಆಗಸ್ಟ್ ಸೆಪ್ಟೆಂಬರ್ ಅಕ್ಟೋಬರ್ ನವೆಂಬರ್ ಡಿಸೆಂಬರ್ ' +
  'ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்').split(' ').map(norm)
const YEAR = ['year', 'साल', 'सन', 'ವರ್ಷ', 'ஆண்டு', 'வருடம்']
function isDate(x: Said, ts: Tok[]): boolean {
  const month = (i: number) => MONTHS.includes(ts[i]?.w)
  const dayNo = (i: number) => { const n = ts[i]?.n; return n != null && n >= 1 && n <= 31 }
  if (x.n >= 1900 && x.n <= 2100 && Number.isInteger(x.n))
    return month(x.at - 1) || (dayNo(x.at - 1) && month(x.at - 2)) || YEAR.includes(ts[x.at - 1]?.w) || YEAR.includes(x.next ?? '')
  return dayNo(x.at) && x.to === x.at + 1 && (month(x.at - 1) || month(x.to))
}

// "600 per kg", "₹600 each", "ಕೆಜಿಗೆ 600": a price for one, not the whole sum.
const EACH = ['per', 'each', 'apiece', 'प्रति', 'भाव', 'रेट', 'ಪ್ರತಿ', 'ತಲಾ', 'ಕೆಜಿಗೆ', 'ಕಿಲೋಗೆ', 'ದಿನಕ್ಕೆ', 'கிலோவுக்கு', 'கிலோவிற்கு', 'நாளைக்கு', 'நாளுக்கு', 'வீதம்', 'ஒவ்வொரு'].map(norm)
const A_DAY = ['ದಿನಕ್ಕೆ', 'நாளைக்கு', 'நாளுக்கு'].map(norm)
function priceOfOne(ts: Tok[]): false | 'day' | 'other' {
  for (let i = 0; i < ts.length; i++) {
    const w = ts[i].w, next = ts[i + 1]?.w ?? ''
    if (A_DAY.includes(w)) return 'day'
    if (EACH.includes(w) || (w === 'a' && ts[i - 1]?.n != null && [...KG, ...DAYS].includes(next))) return DAYS.includes(next) ? 'day' : 'other'
  }
  return false
}

// ---- words for what it was, in all four languages: the first one heard wins
const TASK_WORDS: Record<string, string[]> = {
  weeding: ['weed', 'weeding', 'निराई', 'ಕಳೆ', 'களை'],
  planting: ['plant', 'planting', 'रोपाई', 'ನಾಟಿ', 'நடவு'],
  harvest: ['harvest', 'picking', 'कटाई', 'तुड़ाई', 'ಕೊಯ್ಲು', 'அறுவடை'],
  pruning: ['prune', 'pruning', 'छंटाई', 'ಸವರು', 'கவாத்து'],
  spraying: ['spray', 'spraying', 'छिड़काव', 'ಸಿಂಪಡಣೆ', 'தெளிப்பு'],
  watering: ['water', 'watering', 'सिंचाई', 'ನೀರು', 'நீர்'],
  manure: ['manure', 'compost', 'खाद', 'ಗೊಬ್ಬರ', 'உரம்'],
  fencing: ['fence', 'fencing', 'बाड़', 'ಬೇಲಿ', 'வேலி'],
  mulching: ['mulch', 'mulching', 'ಹೊದಿಕೆ', 'மூடாக்கு'],
}
const CATEGORY_WORDS: Record<string, string[]> = {
  'Seeds and plants': ['seed', 'seeds', 'saplings', 'बीज', 'ಬೀಜ', 'விதை'],
  'Manure and compost': ['manure', 'compost', 'dung', 'खाद', 'गोबर', 'ಗೊಬ್ಬರ', 'ಸಗಣಿ', 'உரம்', 'சாணம்'],
  'Organic sprays': ['spray', 'neem', 'जीवामृत', 'ಜೀವಾಮೃತ', 'ஜீவாமிர்தம்'],
  Fertiliser: ['fertiliser', 'fertilizer', 'urea', 'dap', 'यूरिया', 'ಯೂರಿಯಾ', 'யூரியா'],
  Labour: ['labour', 'labor', 'wages', 'coolie', 'मजदूरी', 'ಕೂಲಿ', 'கூலி'],
  'Fuel and power': ['diesel', 'petrol', 'fuel', 'electricity', 'current', 'डीजल', 'बिजली', 'ಡೀಸೆಲ್', 'ಕರೆಂಟ್', 'டீசல்', 'மின்சாரம்'],
  Transport: ['transport', 'lorry', 'tractor', 'auto', 'भाड़ा', 'ಸಾಗಣೆ', 'வண்டி'],
  'Repairs and servicing': ['repair', 'service', 'मरम्मत', 'ರಿಪೇರಿ', 'பழுது'],
  'Animal feed': ['feed', 'fodder', 'चारा', 'ಮೇವು', 'தீவனம்'],
  'Tools and equipment': ['tool', 'tools', 'pipe', 'औजार', 'ಉಪಕರಣ', 'கருவி'],
  'Water and irrigation': ['drip', 'irrigation', 'borewell', 'टपक', 'ಹನಿ', 'சொட்டு'],
}
const SOLD = ['sold', 'sale', 'sell', 'बेचा', 'बिक्री', 'ಮಾರಿದೆ', 'ಮಾರಾಟ', 'விற்றேன்', 'விற்பனை']
const GOT = ['got', 'received', 'मिला', 'ಸಿಕ್ಕಿತು', 'கிடைத்தது']       // a sale, unless it was something farms buy: "got diesel 500"
const UNPAID = ['not paid', 'unpaid', 'later', 'बाकी', 'उधार', 'ಬಾಕಿ', 'ಕೊಡಬೇಕು', 'பாக்கி', 'கொடுக்கணும்']

const hasWord = (low: string, word: string) => { const w = norm(word); return /^[a-z ]+$/.test(w) ? new RegExp(`\\b${w}\\b`).test(low) : low.includes(w) }

/** Whoever has the most of their name said; nobody when two fit as well ("Ravi", with two Ravis on the farm). */
function whoIsIt(low: string, people: { uid: string; name: string }[]): string | undefined {
  const words = (s: string) => norm(s).split(/[\s.,;:!?'"()/-]+/).filter((x) => x.length > 1)
  const names = people.map((p) => ({ uid: p.uid, parts: [...new Set(words(p.name))] }))
  const all = [...new Set(names.flatMap((p) => p.parts))]
  // each word said belongs to the longest name it starts with (ರವಿಗೆ is ರವಿ; ರವಿಕುಮಾರ್ is not, when he is on the farm too)
  const heard = new Set(words(low).map((w) => all.filter((x) => w === x || (!/^[a-z]/.test(x) && w.startsWith(x))).sort((a, b) => b.length - a.length)[0]))
  const score = names.map((p) => ({ uid: p.uid, n: p.parts.filter((x) => heard.has(x)).length })).sort((a, b) => b.n - a.n)
  return score[0]?.n && score[0].n !== score[1]?.n ? score[0].uid : undefined
}

export function parseSpoken(text: string, ctx: Ctx = {}): Heard {
  const low = norm(text), ts = tokens(text), heard = said(ts)
  const out: Heard = { text: text.trim() }
  const person = whoIsIt(low, ctx.people ?? [])
  if (person) out.person = person
  // the longest crop heard: "black pepper" is not "pepper" when the farm has both
  const crop = (ctx.crops ?? []).filter((c) => c && hasWord(low, c)).sort((a, b) => b.length - a.length)[0]
  if (crop) out.crop = crop
  for (const [task, ws] of Object.entries(TASK_WORDS)) if (ws.some((w) => hasWord(low, w))) { out.task = task; break }
  for (const [cat, ws] of Object.entries(CATEGORY_WORDS)) if (ws.some((w) => hasWord(low, w))) { out.category = cat; break }
  if (SOLD.some((w) => hasWord(low, w)) || (!out.category && GOT.some((w) => hasWord(low, w)))) out.sale = true
  if (UNPAID.some((w) => hasWord(low, w))) out.unpaid = true
  const other = ts.filter((_, i) => !heard.some((x) => i >= x.at && i < x.to)).map((x) => x.w).join(' ')     // not the half of "two and a half"
  if (HALF.some((w) => hasWord(other, w))) out.half = true
  // a number followed by kg is a weight; the biggest other number is the money
  const ns = heard.filter((x) => !isDate(x, ts) || KG.includes(x.next ?? '') || DAYS.includes(x.next ?? ''))
  const w = ns.find((x) => x.next && KG.includes(x.next))
  if (w && !w.bad) out.kg = w.n
  const d = ns.find((x) => x.next && DAYS.includes(x.next))     // "Ravi 2 days" is how long, not the pay
  if (d && d !== w && !d.bad) out.days = d.n
  const rest = ns.filter((x) => x !== w && x !== d)
  const one = priceOfOne(ts)
  const whole = !one || (one === 'day' && !w && (!d || d.n === 1))            // "600 a day" for one day is the pay
  if (rest.length && whole && !rest.some((x) => x.bad)) out.amount = Math.max(...rest.map((x) => x.n))
  return out
}
