import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { getFarmCosts, getFarmNumbers, getMoneySettings, setFarmNumbers, setMoneySettings, type Settings } from '../farm'
import type { FarmCosts, MoneySettings } from '../types'

/** The farmer's own numbers for Nature's invoice (ported from Hear The Wild's lib/farm.ts), kept in the farm file so
 *  they travel with it. The starting values are placeholders to be replaced with the farm's real ones. */
export interface FarmNumbers {
  acres: number; sprays: number; chem: number; labour: number; skip: number; rat: number; crop: number
  harvest: number; wage: number; handDays: number; seedlings: number; sapling: number; upkeep: number; survey: number
}
export const FARM_DEFAULTS: FarmNumbers = { acres: 2, sprays: 6, chem: 1500, labour: 600, skip: 2, rat: 300, crop: 6, harvest: 80000, wage: 500, handDays: 10, seedlings: 40, sapling: 200, upkeep: 50, survey: 50000 }

// What the farmer typed (facts, and starter money values), and what the bills of the last 12 months say. A money
// number worked out from bills wins over a typed one; the rest stay as typed or as the starter values.
let typed: FarmNumbers = FARM_DEFAULTS
let costs: FarmCosts | null = null
let current: FarmNumbers = FARM_DEFAULTS
let loadedFor = ''
let saveTimer = 0
const listeners = new Set<() => void>()
const subscribe = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f) } }
/** The crop in the pollination list that a harvest's crop name is ("Pepper" is "Black pepper"), if any. */
export function cropIndex(name: string | undefined): number | null {
  const n = (name ?? '').trim().toLowerCase()
  if (!n) return null
  const i = POLL_CROPS.findIndex(([c]) => c.toLowerCase().split(/[ ,]+/).some((w) => w.length > 3 && (n.includes(w) || w.includes(n))))
  return i >= 0 ? i : null
}

const merge = () => {
  const books = Object.fromEntries(Object.entries(costs?.costs ?? {}).filter(([, c]) => c.from === 'books').map(([k, c]) => [k, c.value]))
  // what the records give (the land, young trees come up by themselves, the main crop) wins over a typed guess; bills win for money
  const r = costs?.records
  const rec: Partial<FarmNumbers> = {}
  if (r?.acres) rec.acres = r.acres.value
  if (r?.seedlings) rec.seedlings = r.seedlings.value
  const ci = cropIndex(r?.crop_name?.value)
  if (ci != null) rec.crop = ci
  current = { ...typed, ...rec, ...books }
  listeners.forEach((l) => l())
}

/** Read the bills again (after a bill is added, changed or deleted). */
export function reloadFarmCosts(settings: Settings) {
  return getFarmCosts(settings).then((c) => { costs = c; merge() }).catch(() => {})
}

export function useFarmNumbers(settings: Settings): [FarmNumbers, (patch: Partial<FarmNumbers>) => void] {
  const s = useSyncExternalStore(subscribe, () => current)
  useEffect(() => {
    const key = `${settings.address}|${settings.code}`
    if (loadedFor === key) return
    loadedFor = key
    getFarmNumbers(settings).then((n) => { typed = { ...FARM_DEFAULTS, ...n }; merge() }).catch(() => {})
    reloadFarmCosts(settings)
  }, [settings])
  const set = useCallback((patch: Partial<FarmNumbers>) => {
    const next = { ...typed, ...patch }
    next.skip = Math.min(next.skip, next.sprays)
    typed = next
    merge()
    window.clearTimeout(saveTimer)
    saveTimer = window.setTimeout(() => { setFarmNumbers(settings, next).then(() => reloadFarmCosts(settings)).catch(() => {}) }, 600)
  }, [settings])
  return [s, set]
}

/** Where each money number came from: the bills (and how many), typed, or the starter value. */
export function useFarmCosts(settings: Settings): FarmCosts | null {
  useFarmNumbers(settings)
  return useSyncExternalStore(subscribe, () => costs)
}

/** Money on screen. Amounts are kept in the farm's base currency and shown in the display currency at today's rate
 *  (the European Central Bank's, fetched by the farm). Until a rate is known, the base currency is shown. */
let money: MoneySettings = { base: 'INR', display: 'INR', rate: 1, rate_day: null, currencies: [], credit: null }
let moneyFor = ''
const moneyListeners = new Set<() => void>()
const onMoney = (f: () => void) => { moneyListeners.add(f); return () => { moneyListeners.delete(f) } }
const setMoney = (m: MoneySettings) => { money = m; moneyListeners.forEach((l) => l()) }

export function plainMoney(n: number, cur: string) {
  try {
    return new Intl.NumberFormat(cur === 'INR' ? 'en-IN' : undefined, { style: 'currency', currency: cur, maximumFractionDigits: 0 }).format(n)
  } catch { return `${cur} ${Math.round(n).toLocaleString()}` }
}
export const symbol = (cur: string) => {
  try { return new Intl.NumberFormat(undefined, { style: 'currency', currency: cur, currencyDisplay: 'narrowSymbol' }).formatToParts(0).find((p) => p.type === 'currency')?.value ?? cur } catch { return cur }
}
/** A base-currency amount, as shown. */
export const inr = (n: number) => {
  const m = money
  return m.display !== m.base && m.rate ? plainMoney(n * m.rate, m.display) : plainMoney(n, m.base)
}

export function useMoney(settings: Settings) {
  const m = useSyncExternalStore(onMoney, () => money)
  useEffect(() => {
    const key = `${settings.address}|${settings.code}`
    if (!settings.code || moneyFor === key) return
    moneyFor = key
    getMoneySettings(settings).then(setMoney).catch(() => { moneyFor = '' })
  }, [settings])
  const save = useCallback((b: { base?: string; display?: string }) => setMoneySettings(settings, b).then(setMoney), [settings])
  return { ...m, fmt: inr, sym: symbol(m.base), save, shownIn: m.display !== m.base && m.rate ? m.display : m.base }
}
export const spraySaving = (f: FarmNumbers) => f.acres * f.skip * (f.chem + f.labour)
export const treePlanting = (f: FarmNumbers) => f.seedlings * f.sapling
export const sprayBill = (f: FarmNumbers) => f.acres * f.sprays * (f.chem + f.labour)

/** How much of a crop's yield depends on animal pollinators (Klein et al. 2007 dependence classes). */
export const POLL_CLASS = { essential: [.9, 1], great: [.4, .9], modest: [.1, .4], little: [0, .1], none: [0, 0] } as const
export const POLL_CROPS: [string, keyof typeof POLL_CLASS][] = [
  ['Pumpkin and squash', 'essential'], ['Watermelon', 'essential'], ['Cucumber', 'great'], ['Mango', 'great'], ['Cashew', 'great'],
  ['Cardamom', 'great'], ['Coffee', 'modest'], ['Coconut', 'modest'], ['Sunflower', 'modest'], ['Mustard', 'modest'],
  ['Chilli', 'little'], ['Tomato', 'little'], ['Rice, wheat or maize', 'none'], ['Black pepper', 'little'], ['Avocado', 'great'],
]

export type MethodId = 'damage_avoided' | 'replacement_cost' | 'production_function'
export const METHODS: Record<MethodId, { label: string; plain: string }> = {
  damage_avoided: { label: 'Damage avoided', plain: 'The value of the crop that would have been lost without them.' },
  replacement_cost: { label: 'Replacement cost', plain: 'What it would cost to pay people or machines to do the same work.' },
  production_function: { label: 'Production function', plain: 'How much less a farm produces when they are kept away, for example under nets.' },
}

export function useCountUp(target: number, ms = 1400) {
  const reduced = typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  const [v, setV] = useState(0)
  const from = useRef(0)
  useEffect(() => {
    if (reduced) return
    const start = performance.now(), a = from.current
    let raf = 0
    const tick = (t: number) => {
      const p = Math.min(1, (t - start) / ms), e = 1 - Math.pow(1 - p, 3)
      const x = a + (target - a) * e
      from.current = x; setV(x)
      if (p < 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [target, ms, reduced])
  return reduced ? target : v
}
