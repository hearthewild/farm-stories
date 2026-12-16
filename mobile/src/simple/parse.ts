// What was said, turned into a form's fields, on the phone and free: no AI, only the farm's own names and a few words
// in each language. "Ravi six hundred weeding" → Ravi, ₹600, weeding. The farmer always checks before saving.
// Tested in mobile/tests/parse.test.ts.

export type Heard = {
  amount?: number; kg?: number; days?: number; person?: string; task?: string; category?: string; sale?: boolean
  crop?: string; half?: boolean; unpaid?: boolean; text: string
}
type Ctx = { people?: { uid: string; name: string }[]; crops?: string[] }

// ---- numbers said as words (digits are read as they are)
const UNITS: Record<string, number> = {
  // English
  zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11,
  twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19,
  twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90,
  // Hindi
  एक: 1, दो: 2, तीन: 3, चार: 4, पांच: 5, पाँच: 5, छह: 6, छः: 6, सात: 7, आठ: 8, नौ: 9, दस: 10, बीस: 20, तीस: 30,
  चालीस: 40, पचास: 50, साठ: 60, सत्तर: 70, अस्सी: 80, नब्बे: 90,
  // Kannada
  ಒಂದು: 1, ಎರಡು: 2, ಮೂರು: 3, ನಾಲ್ಕು: 4, ಐದು: 5, ಆರು: 6, ಏಳು: 7, ಎಂಟು: 8, ಒಂಬತ್ತು: 9, ಹತ್ತು: 10, ಇಪ್ಪತ್ತು: 20,
  ಮೂವತ್ತು: 30, ನಲವತ್ತು: 40, ಐವತ್ತು: 50, ಅರವತ್ತು: 60, ಎಪ್ಪತ್ತು: 70, ಎಂಬತ್ತು: 80, ತೊಂಬತ್ತು: 90,
  // Tamil
  ஒன்று: 1, இரண்டு: 2, மூன்று: 3, நான்கு: 4, ஐந்து: 5, ஆறு: 6, ஏழு: 7, எட்டு: 8, ஒன்பது: 9, பத்து: 10,
  இருபது: 20, முப்பது: 30, நாற்பது: 40, ஐம்பது: 50, அறுபது: 60, எழுபது: 70, எண்பது: 80, தொண்ணூறு: 90,
}
const SCALES: Record<string, number> = {
  hundred: 100, thousand: 1000, lakh: 100000, lakhs: 100000, lac: 100000,
  सौ: 100, हज़ार: 1000, हजार: 1000, लाख: 100000,
  ನೂರು: 100, ಸಾವಿರ: 1000, ಲಕ್ಷ: 100000,
  நூறு: 100, ஆயிரம்: 1000, லட்சம்: 100000,
}
// Kannada and Tamil join hundreds into one word: ಆರುನೂರು, அறுநூறு, ஐந்நூறு, ಐನೂರು
const JOINED: Record<string, number> = {
  ಇನ್ನೂರು: 200, ಮುನ್ನೂರು: 300, ನಾನೂರು: 400, ಐನೂರು: 500, ಆರುನೂರು: 600, ಏಳುನೂರು: 700, ಎಂಟುನೂರು: 800, ಒಂಬೈನೂರು: 900,
  இருநூறு: 200, முந்நூறு: 300, நானூறு: 400, ஐந்நூறு: 500, அறுநூறு: 600, எழுநூறு: 700, எண்ணூறு: 800, தொள்ளாயிரம்: 900,
  ஆயிரத்து: 1000, ಸಾವಿರದ: 1000,
}
const HALF = ['half', 'आधा', 'आधे', 'ಅರ್ಧ', 'அரை']

const DAYS = ['day', 'days', 'दिन', 'ದಿನ', 'ದಿನಗಳು', 'நாள்', 'நாட்கள்']

type Tok = { w: string; n?: number }
function tokens(text: string): Tok[] {
  const out: Tok[] = []
  for (const raw of text.toLowerCase().replace(/[₹$€£]|\bdollars?\b|\beuros?\b|\bshillings?\b|\bksh\b|rs\.?|rupees?|रुपये|रुपए|ರೂಪಾಯಿ|ರೂ|ரூபாய்|ரூ/g, ' ').split(/[\s,]+(?=\D)|\s+/)) {
    const w = raw.replace(/[.!?;:'"()]+$/g, '').replace(/^[.!?;:'"()]+/g, '')
    if (!w) continue
    const d = w.replace(/,/g, '')
    if (/^\d+(\.\d+)?$/.test(d)) out.push({ w, n: parseFloat(d) })
    else out.push({ w })
  }
  return out
}

/** Numbers in the order they were said: digits, or words like "six hundred", "ಆರುನೂರು", "दो हज़ार पांच सौ". */
export function numbers(text: string): { n: number; at: number; next?: string }[] {
  const ts = tokens(text)
  const found: { n: number; at: number; next?: string }[] = []
  let i = 0
  while (i < ts.length) {
    const t = ts[i]
    if (t.n != null || UNITS[t.w] != null || JOINED[t.w] != null || (SCALES[t.w] && i + 1 < ts.length)) {
      let total = 0, cur = 0, j = i, any = false, last = 0
      while (j < ts.length) {
        const w = ts[j].w, d = ts[j].n
        if (d != null) {
          // digits join what came before only after a bigger scale word: "2 thousand 500", not "120 18000" nor "600, 2 days"
          if (j > i && !(d < last && !DAYS.includes(ts[j + 1]?.w))) break
          cur += d; any = true; last = 0
        }
        else if (UNITS[w] != null) { if (j > i && DAYS.includes(ts[j + 1]?.w)) break; cur += UNITS[w]; any = true }
        else if (JOINED[w] != null) { cur += JOINED[w]; any = true }
        else if (SCALES[w]) { const s = SCALES[w]; if (s >= 1000) { total += (cur || 1) * s; cur = 0 } else cur = (cur || 1) * s; any = true; last = s }
        else if (w === 'and' || w === 'और') { /* six hundred and fifty */ }
        else break
        j++
      }
      if (any) { found.push({ n: total + cur, at: i, next: ts[j]?.w }); i = j; continue }
    }
    i++
  }
  return found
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
const SOLD = ['sold', 'sale', 'sell', 'got', 'received', 'बेचा', 'बिक्री', 'मिला', 'ಮಾರಿದೆ', 'ಮಾರಾಟ', 'ಸಿಕ್ಕಿತು', 'விற்றேன்', 'விற்பனை', 'கிடைத்தது']
const UNPAID = ['not paid', 'unpaid', 'later', 'बाकी', 'उधार', 'ಬಾಕಿ', 'ಕೊಡಬೇಕು', 'பாக்கி', 'கொடுக்கணும்']
const KG = ['kg', 'kgs', 'kilo', 'kilos', 'kilogram', 'किलो', 'ಕೆಜಿ', 'ಕಿಲೋ', 'கிலோ']

const hasWord = (low: string, w: string) => (/^[a-z ]+$/.test(w) ? new RegExp(`\\b${w}\\b`).test(low) : low.includes(w))

export function parseSpoken(text: string, ctx: Ctx = {}): Heard {
  const low = text.toLowerCase()
  const out: Heard = { text: text.trim() }
  // a person on the farm, by any part of their name
  for (const p of ctx.people ?? []) {
    const parts = p.name.toLowerCase().split(/\s+/).filter((x) => x.length > 1)
    if (parts.some((x) => hasWord(low, x))) { out.person = p.uid; break }
  }
  for (const c of ctx.crops ?? []) if (c && hasWord(low, c.toLowerCase())) { out.crop = c; break }
  for (const [task, ws] of Object.entries(TASK_WORDS)) if (ws.some((w) => hasWord(low, w))) { out.task = task; break }
  for (const [cat, ws] of Object.entries(CATEGORY_WORDS)) if (ws.some((w) => hasWord(low, w))) { out.category = cat; break }
  if (SOLD.some((w) => hasWord(low, w))) out.sale = true
  if (UNPAID.some((w) => hasWord(low, w))) out.unpaid = true
  if (HALF.some((w) => hasWord(low, w))) out.half = true
  // a number followed by kg is a weight; the biggest other number is the money
  const ns = numbers(text)
  const w = ns.find((x) => x.next && KG.includes(x.next))
  if (w) out.kg = w.n
  const d = ns.find((x) => x.next && DAYS.includes(x.next))     // "Ravi 2 days" is how long, not the pay
  if (d && d !== w) out.days = d.n
  const rest = ns.filter((x) => x !== w && x !== d)
  if (rest.length) out.amount = Math.max(...rest.map((x) => x.n))
  return out
}
