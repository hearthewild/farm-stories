// A plant's story as the computer keeps it (plantings.json from /farm/all.json, kept at sync), and the words for each
// moment (shared with the desktop's plant panel: shared/storyWords.ts).
import { farmMap } from '../db'

export { KIND_LABEL, describe, kindIcon, kindLabel } from '../../../shared/storyWords'

export type StoryEvent = { uid?: string; at: string; kind: string; notes: string | null; origin: string; attrs: Record<string, unknown>; media: string[] }
export type Planting = {
  label: string | null; number?: number | null; nickname: string | null; status: string; planted_on: string | null; ended_on: string | null
  end_reason: string | null; source: string | null; variety?: string | null; notes: string | null; spot_uid: string | null
  support_uid: string | null; mother_uid: string | null; common_name: string | null; scientific_name: string | null
  canopy_layer: string | null; native_status?: string | null; growth_form?: string | null; count?: number | null
  functions?: string[]; to_check?: boolean; support: string | null; mother: string | null; area: string | null; events: StoryEvent[]
}

export const plantings = (): Record<string, Planting> => farmMap<Record<string, Planting>>('plantings') ?? {}

/** The plant's name as the farm says it: its nickname, else "Kind #n". */
export function plantName(p: Planting): string {
  const kind = p.common_name || p.label || 'Plant'
  return p.nickname || (p.number != null ? `${kind} #${p.number}` : kind)
}

/** Its last word on health ("Healthy", "Stressed"), from the newest moment that said so. */
export function latestHealth(p: Planting): string | null {
  for (let i = p.events.length - 1; i >= 0; i--) { const h = p.events[i].attrs?.health_status; if (h) return String(h) }
  return null
}

export function niceDate(d: string): string {
  const t = new Date(d.length === 10 ? d + 'T12:00:00' : d)
  return isNaN(t.getTime()) ? d : t.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** "3 years", "8 months", "12 days" since it was planted (or until it ended). */
export function age(p: Planting): string | null {
  if (!p.planted_on) return null
  const a = new Date(p.planted_on + 'T12:00:00').getTime(), b = p.ended_on ? new Date(p.ended_on + 'T12:00:00').getTime() : Date.now()
  const days = Math.max(0, Math.round((b - a) / 86400000))
  if (days >= 730) return `${Math.floor(days / 365)} years`
  if (days >= 60) return `${Math.floor(days / 30.4)} months`
  return `${days} day${days === 1 ? '' : 's'}`
}

/** Search the kept stories by nickname, kind, number ("14", "#14", "oak 14") or Latin name. */
export function findPlants(q: string, limit = 30): [string, Planting][] {
  const s = q.trim().toLowerCase()
  if (!s) return []
  const words = s.replace('#', ' ').split(/\s+/).filter(Boolean)
  const out: [string, Planting][] = []
  for (const [uid, p] of Object.entries(plantings())) {
    const hay = [p.nickname, p.common_name, p.label, p.scientific_name, p.area, p.number != null ? `#${p.number} ${p.number}` : ''].filter(Boolean).join(' ').toLowerCase()
    if (words.every((w) => (/^\d+$/.test(w) ? p.number === Number(w) || hay.includes(w) : hay.includes(w)))) out.push([uid, p])
  }
  return out.sort((a, b) => (a[1].status === 'alive' ? 0 : 1) - (b[1].status === 'alive' ? 0 : 1) || plantName(a[1]).localeCompare(plantName(b[1]))).slice(0, limit)
}
