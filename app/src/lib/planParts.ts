// A plan's readable parts. Plans drafted from 12 Dec 2026 come with them (overview, notes, years, months, avoid);
// older ones have one long summary, split here on the headings Claude wrote into it ("YEAR BY YEAR.",
// "MONTH BY MONTH.", "Jan: …", "Worries: …"), so they read the same way.
import type { Plan } from '../types'

export type Parts = {
  overview: string
  notes: { title: string; text: string }[]
  years: { when: string; steps: string[] }[]
  months: { month: number; steps: string[] }[]
  avoid: { plant: string; why: string }[]
}

export const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const ABBR = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']

/** "Plant vetiver; sow pigeon pea." → ["Plant vetiver", "Sow pigeon pea"] */
export function steps(text: string): string[] {
  return text.split(/;\s+|\.\s+(?=[A-Z])/).map((t) => t.trim().replace(/\.$/, '')).filter(Boolean)
    .map((t) => t[0].toUpperCase() + t.slice(1))
}

function notesOf(text: string): { overview: string; notes: Parts['notes'] } {
  // "Label: text" where the label is 1-4 words starting with a capital, after a sentence ends
  const rx = /(?:^|(?<=[.!?])\s+)([A-Z][A-Za-z'’ -]{1,30}?):\s/g
  const cuts: { at: number; end: number; title: string }[] = []
  for (const m of text.matchAll(rx)) {
    if (m[1].trim().split(/\s+/).length <= 4) cuts.push({ at: m.index!, end: m.index! + m[0].length, title: m[1].trim() })
  }
  if (!cuts.length) return { overview: text.trim(), notes: [] }
  const cap = (t: string) => t ? t[0].toUpperCase() + t.slice(1) : t
  const notes = cuts.map((c, i) => ({ title: c.title, text: cap(text.slice(c.end, cuts[i + 1]?.at ?? text.length).trim()) }))
  let overview = text.slice(0, cuts[0].at).trim()
  if (!overview && /^what i see$/i.test(notes[0].title)) overview = notes.shift()!.text
  return { overview, notes }
}

function yearsOf(text: string): Parts['years'] {
  const rx = /(Years?\s+\d+(?:\s*[-–]\s*\d+)?(?:\s*\([^)]*\))?)\s*:\s*/g
  const ms = [...text.matchAll(rx)]
  return ms.map((m, i) => ({
    when: m[1].replace(/\s+/g, ' '),
    steps: steps(text.slice(m.index! + m[0].length, ms[i + 1]?.index ?? text.length)),
  })).filter((y) => y.steps.length)
}

function monthsOf(text: string): Parts['months'] {
  const rx = /\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:\s*[-–]\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*)?\s*:\s*/g
  const ms = [...text.matchAll(rx)]
  const by = new Map<number, string[]>()
  ms.forEach((m, i) => {
    const a = ABBR.indexOf(m[1].toLowerCase()), b = m[2] ? ABBR.indexOf(m[2].toLowerCase()) : a
    const st = steps(text.slice(m.index! + m[0].length, ms[i + 1]?.index ?? text.length))
    for (let k = a; ; k = (k + 1) % 12) { by.set(k + 1, [...(by.get(k + 1) ?? []), ...st]); if (k === b) break }
  })
  return [...by.entries()].sort((x, y) => x[0] - y[0]).map(([month, s]) => ({ month, steps: s }))
}

export function partsOf(plan: Plan): Parts {
  if (plan.notes?.length || plan.years?.length || plan.months?.length) {
    return { overview: plan.summary ?? '', notes: plan.notes ?? [], years: plan.years ?? [], months: plan.months ?? [], avoid: plan.avoid ?? [] }
  }
  let text = (plan.summary ?? '').trim()
  const avoid: Parts['avoid'] = []
  const nv = text.match(/\s*Never plant ([^.]+?)(?:;\s*([^.]+))?\.\s*$/)
  if (nv) {
    text = text.slice(0, nv.index).trim()
    const why = (nv[2] ?? '').replace(/^they are\s+/i, '').trim()
    for (const p of nv[1].split(/,\s*|\s+or\s+|\s+and\s+/).map((x) => x.trim()).filter(Boolean)) avoid.push({ plant: p, why })
  }
  const yi = text.search(/YEAR BY YEAR\.?/i), mi = text.search(/MONTH BY MONTH\.?/i)
  const head = text.slice(0, [yi, mi].filter((x) => x >= 0).sort((a, b) => a - b)[0] ?? text.length)
  const yText = yi >= 0 ? text.slice(yi, mi > yi ? mi : text.length).replace(/^YEAR BY YEAR\.?\s*/i, '') : ''
  const mText = mi >= 0 ? text.slice(mi, yi > mi ? yi : text.length).replace(/^MONTH BY MONTH\.?\s*/i, '') : ''
  const { overview, notes } = notesOf(head)
  return { overview, notes, years: yearsOf(yText), months: monthsOf(mText), avoid }
}
