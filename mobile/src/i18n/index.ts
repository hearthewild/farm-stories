// The phone's words in the farmer's own language: English, Kannada, Tamil and Hindi (in that order). Simple mode's
// screens say everything through t(); a word missing in a language falls back to English. Numbers keep the digits
// farmers write in notebooks (0–9) with Indian grouping (₹1,25,000).
import { useEffect, useState } from 'react'
import { grouped, signOf } from '../lib/currency.ts'
import { en } from './en.ts'
import { kn } from './kn.ts'
import { ta } from './ta.ts'
import { hi } from './hi.ts'

export type Lang = 'en' | 'kn' | 'ta' | 'hi'
export type Key = keyof typeof en
export const LANGS: { code: Lang; name: string; speech: string }[] = [
  { code: 'en', name: 'English', speech: 'en-IN' },
  { code: 'kn', name: 'ಕನ್ನಡ', speech: 'kn-IN' },
  { code: 'ta', name: 'தமிழ்', speech: 'ta-IN' },
  { code: 'hi', name: 'हिन्दी', speech: 'hi-IN' },
]
const WORDS: Record<Lang, Partial<Record<Key, string>>> = { en, kn, ta, hi }

let lang: Lang = 'en'
const listeners = new Set<() => void>()
let store: { get: (k: string) => string | null; set: (k: string, v: string) => void } | null = null

/** Where the choice is kept (the phone's settings); read once at start. */
export function startLang(s: typeof store): void {
  store = s
  const saved = s?.get('lang') as Lang | null
  if (saved && WORDS[saved]) lang = saved
  else {
    const dev = (Intl.DateTimeFormat().resolvedOptions().locale || 'en').slice(0, 2) as Lang
    lang = WORDS[dev] ? dev : 'en'
  }
}
export const getLang = (): Lang => lang
export const langChosen = (): boolean => !!store?.get('lang')
export function setLang(l: Lang): void {
  lang = l
  store?.set('lang', l)
  listeners.forEach((f) => f())
}

/** The words for `key` in the farmer's language, with {name} filled in. */
export function t(key: Key, vars?: Record<string, string | number>): string {
  let s = WORDS[lang][key] ?? en[key] ?? key
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.split(`{${k}}`).join(String(v))
  return s
}

/** Re-render when the language changes; gives t back. */
export function useT(): typeof t {
  const [, set] = useState(0)
  useEffect(() => { const f = () => set((n) => n + 1); listeners.add(f); return () => { listeners.delete(f) } }, [])
  return t
}

let cur = 'INR'
/** The farm's currency (simple/currency.ts keeps it right). */
export const setMoneyIn = (code: string): void => { cur = code }
export const moneyIn = (): string => cur

/** ₹1,25,000 or ₹1,250.50; $125,000 on a farm that counts in dollars. */
export const money = (x: number, sign = false): string => moneyOf(x, cur, sign)
/** The same for a line paid in another currency: it keeps its own sign. */
export const moneyOf = (x: number, code: string, sign = false): string =>
  `${x < 0 ? '−' : sign && x > 0 ? '+' : ''}${signOf(code)}${grouped(x, code)}`

/** 12.5 kg, 1,200 kg. */
export const kg = (x: number): string => `${x < 0 ? '−' : ''}${grouped(x, cur)} ${t('kg')}`

/** "2026-12" → "December 2026" in the farmer's language. */
export function monthName(m: string): string {
  const d = new Date(`${m}-15T12:00:00`)
  try { return d.toLocaleDateString(LOCALES[lang], { month: 'long', year: 'numeric' }) } catch { return m }
}
/** "2026-12-14" → "Mon, 14 Dec"; with the year when it isn't this one. */
export function dayName(day: string): string {
  const d = new Date(`${day}T12:00:00`)
  try { return d.toLocaleDateString(LOCALES[lang], { weekday: 'short', day: 'numeric', month: 'short', ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) }) } catch { return day }
}
/** A date in the farmer's language, with toLocaleDateString's options. */
export function dateIn(d: Date | string, o: Intl.DateTimeFormatOptions): string {
  const x = typeof d === 'string' ? new Date(d.length === 7 ? `${d}-15T12:00:00` : `${d}T12:00:00`) : d
  try { return x.toLocaleDateString(LOCALES[lang], o) } catch { return x.toDateString() }
}
/** The time of day the way the farmer's language says it ("10:42 AM", "ಬೆಳಿಗ್ಗೆ 10:42"); '' if it isn't a time. */
export function timeIn(at: string | Date): string {
  const x = typeof at === 'string' ? new Date(at) : at
  if (isNaN(x.getTime())) return ''
  try { return x.toLocaleTimeString(LOCALES[lang], { hour: 'numeric', minute: '2-digit' }) } catch { return x.toTimeString().slice(0, 5) }
}
const LOCALES: Record<Lang, string> = { en: 'en-IN', kn: 'kn-IN', ta: 'ta-IN', hi: 'hi-IN' }
