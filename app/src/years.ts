// Plantings grouped by year: the data behind the farm's tree rings.
// The one rule for "planted in a year" (the engine's counts.planted_by_year): the plant rows by their planting day,
// living or not, never planned ones; a row that stands for several plants counts each (its `count`).
import type { Planting } from './types'

export type Year = { year: number; planted: Planting[]; uids: string[]; /** plants put in: sum of counts */ n: number }

/** One kind per scientific name (the engine's counts.plant_kinds): a kind entered twice under two common names counts once. */
export const kindKey = (p: Planting): string =>
  (p.scientific_name?.trim() || p.common_name || p.label || 'plant').toLowerCase()

/** How many plants a row stands for. */
export const plantsIn = (p: Planting): number => Math.max(1, Number(p.count) || 1)

export function yearsOf(plantings: Record<string, Planting>): Year[] {
  const by = new Map<number, Year>()
  for (const [uid, p] of Object.entries(plantings)) {
    const y = p.planted_on ? Number(p.planted_on.slice(0, 4)) : NaN
    if (!Number.isFinite(y) || y < 1900 || p.status === 'planned') continue
    if (!by.has(y)) by.set(y, { year: y, planted: [], uids: [], n: 0 })
    by.get(y)!.planted.push(p)
    by.get(y)!.uids.push(uid)
    by.get(y)!.n += plantsIn(p)
  }
  if (by.size === 0) return []
  const first = Math.min(...by.keys())
  const last = Math.max(new Date().getFullYear(), ...by.keys())
  const out: Year[] = []
  for (let y = first; y <= last; y++) out.push(by.get(y) ?? { year: y, planted: [], uids: [], n: 0 })
  return out
}

/** "37 black pepper, 3 jackfruit and 1 apple" */
export function whatWentIn(planted: Planting[]): string {
  const c = new Map<string, number>()
  for (const p of planted) {
    const k = (p.common_name ?? 'unnamed plant').toLowerCase()
    c.set(k, (c.get(k) ?? 0) + plantsIn(p))
  }
  const parts = [...c.entries()].sort((a, b) => b[1] - a[1]).map(([k, n]) => `${n} ${k}`)
  if (parts.length <= 1) return parts[0] ?? ''
  return parts.slice(0, -1).join(', ') + ' and ' + parts[parts.length - 1]
}
