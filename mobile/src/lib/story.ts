// A plant's story as the computer keeps it (plantings.json from /farm/all.json, kept at sync), and the words for each
// moment (shared with the desktop's plant panel: shared/storyWords.ts).
import { farmMap, freshMoments, getSetting, localPlants, plantEdits, plantMoments } from '../db'
import { waitingPlants, type Held, type WaitingPlant } from './waiting'

export { KIND_LABEL, describe, kindIcon, kindLabel } from '../../../shared/storyWords'

export type StoryEvent = { uid?: string; at: string; kind: string; notes: string | null; origin: string; attrs: Record<string, unknown>; media: string[] }
export type Planting = {
  label: string | null; number?: number | null; nickname: string | null; status: string; planted_on: string | null; ended_on: string | null
  end_reason: string | null; source: string | null; variety?: string | null; notes: string | null; spot_uid: string | null
  support_uid: string | null; mother_uid: string | null; common_name: string | null; scientific_name: string | null
  canopy_layer: string | null; native_status?: string | null; growth_form?: string | null; count?: number | null
  functions?: string[]; to_check?: boolean; support: string | null; mother: string | null; area: string | null; events: StoryEvent[]
  /** made or changed on this phone: still to send, on its way, waiting for the owner's OK, or not taken */
  waits?: 'send' | 'sent' | 'owner' | 'refused'
  /** the farm doesn't have this plant yet (lib/waiting.ts); `refused` says why it was not taken */
  isNew?: boolean; refused?: string | null
  /** put somewhere else on this phone, and not on the farm's map yet: [lon, lat] */
  moved?: [number, number]
}

/** The farm's plants as the last sync brought them, with this phone's own changes on top: those still to send, and those
 * that wait for the owner's OK. */
export function plantings(): Record<string, Planting> {
  const all = farmMap<Record<string, Planting>>('plantings') ?? {}
  for (const e of waitingEdits()) if (all[e.planting]) all[e.planting] = changed(all[e.planting], e.set, e.waits)
  // what this phone logged about a plant and the farm hasn't shown yet: it is in the plant's story at once
  const mine = new Set(freshMoments(getSetting('approvals_at')).map((m) => m.planting))
  for (const uid of mine) {
    const p = all[uid]
    if (!p) continue
    const have = new Set(p.events?.map((e) => e.uid))
    const more = plantMoments(uid).filter((m) => !have.has(m.uid))
    if (more.length) all[uid] = { ...p, events: [...(p.events ?? []), ...more].sort((a, b) => a.at.localeCompare(b.at)), ...(p.status === 'alive' && !p.waits && more.some((m) => m.kind === 'died') ? { waits: 'send' as const } : {}) }
  }
  return all
}

/** This phone's new plants that the farm doesn't have yet. */
export function newPlants(farm: Record<string, Planting>): Record<string, WaitingPlant> {
  const all = waitingPlants({ local: localPlants(), held: held(), asked: getSetting('approvals_at'), farm, moments: plantMoments })
  for (const e of waitingEdits()) { const at = all[e.planting] && placeOf(e.set); if (at) all[e.planting] = { ...all[e.planting], at } }
  return all
}

/** Every plant this phone can show: the farm's, and its own new ones that wait. */
export function everyPlant(): Record<string, Planting> {
  const farm = plantings()
  return { ...newPlants(farm), ...farm }
}

/** Where something this phone sent stands with the owner: waiting, sent back (and why), or null when that isn't known. */
export function ownersWord(): (uid: string) => { state: 'waiting' | 'sent_back'; reason?: string } | null {
  let m: { waiting?: { uid: string }[]; sent_back?: { uid: string; reason?: string }[] } = {}
  try { m = JSON.parse(getSetting('approvals_mine') || '{}') } catch { /* nothing kept */ }
  return (uid) => {
    if (m.waiting?.some((x) => x.uid === uid)) return { state: 'waiting' }
    const b = m.sent_back?.find((x) => x.uid === uid)
    return b ? { state: 'sent_back', reason: b.reason } : null
  }
}

/** What waits for the owner's OK, newest first, as the last sync told it. */
function held(): Held[] {
  try { return (JSON.parse(getSetting('approvals_mine') || '{}') as { waiting?: Held[] }).waiting ?? [] } catch { return [] }
}

type Edit = { planting: string; set: Record<string, unknown>; waits: 'send' | 'sent' | 'owner' }
function waitingEdits(): Edit[] {
  const asked = getSetting('approvals_at')
  return [...held().filter((h) => h.what === 'plant_edit' && h.body?.planting && h.body.set).reverse()
    .map((h): Edit => ({ planting: h.body!.planting, set: h.body!.set, waits: 'owner' })),
    ...(asked ? plantEdits(asked).map((e): Edit => ({ ...e, waits: 'sent' })) : []),
    ...plantEdits().map((e): Edit => ({ ...e, waits: 'send' }))]
}

const placeOf = (set: Record<string, unknown>): [number, number] | undefined => {
  const m = set.move as { lon?: number; lat?: number } | undefined
  return typeof m?.lon === 'number' && typeof m.lat === 'number' ? [m.lon, m.lat] : undefined
}

function changed(p: Planting, set: Record<string, unknown>, waits: Edit['waits']): Planting {
  const { kind, health, move: _, ...rest } = set
  const n: Planting = { ...p, ...(rest as Partial<Planting>), waits, moved: placeOf(set) ?? p.moved }
  // a new kind's number, type and layer come from the computer
  if (kind && kind !== p.common_name) Object.assign(n, { common_name: kind, label: kind, number: null, scientific_name: null, canopy_layer: null, native_status: null, growth_form: null })
  if (set.status === 'alive') { n.ended_on = null; n.end_reason = null }
  if (health) n.events = [...(p.events ?? []), { at: new Date().toISOString(), kind: 'observation', notes: health === 'Stressed' ? 'Looks stressed' : 'Looks healthy', origin: 'manual', media: [], attrs: { health_status: health } }]
  return n
}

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
export function findPlants(q: string, limit = 30, all = everyPlant()): [string, Planting][] {
  const s = q.trim().toLowerCase()
  if (!s) return []
  const words = s.replace('#', ' ').split(/\s+/).filter(Boolean)
  const out: [string, Planting][] = []
  for (const [uid, p] of Object.entries(all)) {
    const hay = [p.nickname, p.common_name, p.label, p.scientific_name, p.area, p.number != null ? `#${p.number} ${p.number}` : ''].filter(Boolean).join(' ').toLowerCase()
    if (words.every((w) => (/^\d+$/.test(w) ? p.number === Number(w) || hay.includes(w) : hay.includes(w)))) out.push([uid, p])
  }
  return out.sort((a, b) => (a[1].status === 'alive' ? 0 : 1) - (b[1].status === 'alive' ? 0 : 1) || plantName(a[1]).localeCompare(plantName(b[1]))).slice(0, limit)
}
