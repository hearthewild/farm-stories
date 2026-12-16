// The plants planted on this phone that the farm's own list doesn't have yet: still to send, on their way, waiting for
// the owner's OK, or not taken. They stay on the phone's map and have a page (16 Dec: a worker's new plant went from
// their map once it was sent, until the owner's OK). Only types are imported, so tests/waiting.test.ts checks it as it is.
import type { NewPlant } from '../db'
import type { Planting, StoryEvent } from './story'

/** An entry the farm holds for the owner's OK, as /approvals/mine tells it (kept at the last sync). */
export type Held = { uid: string; what?: string; at: string; body?: Record<string, any> }
export type WaitingPlant = Planting & { at: [number, number] }

export function waitingPlants(x: {
  local: NewPlant[]; held: Held[]
  /** when the farm was last asked what waits: a plant sent after that is on its way, and not in `held` yet */
  asked: string | null
  farm: Record<string, Planting>
  /** what this phone logged about a plant, with its photos */
  moments: (planting: string) => StoryEvent[]
}): Record<string, WaitingPlant> {
  const out: Record<string, WaitingPlant> = {}
  const add = (uid: string, b: Record<string, any>, spot: string | null, waits: Planting['waits'], refused: string | null, given: StoryEvent[]) => {
    if (!uid || x.farm[uid] || out[uid] || typeof b.lat !== 'number' || typeof b.lon !== 'number') return
    const same = Object.values(x.farm).find((p) => p.common_name && p.common_name.toLowerCase() === String(b.species).trim().toLowerCase())
    const mine = x.moments(uid)
    const look: StoryEvent[] = b.health || b.height_m ? [{ at: b.planted_on, kind: b.height_m ? 'measured' : 'observation', notes: null, origin: 'manual', media: [],
      attrs: { ...(b.health ? { health_status: b.health } : {}), ...(b.height_m ? { height_m: b.height_m } : {}) } }] : []
    out[uid] = {
      label: String(b.species), number: null, nickname: b.nickname ?? null, status: 'alive', planted_on: b.planted_on ?? null, ended_on: null, end_reason: null,
      source: b.source ?? null, variety: b.variety ?? null, notes: b.notes ?? null, spot_uid: spot, support_uid: null, mother_uid: null,
      common_name: String(b.species), scientific_name: same?.scientific_name ?? null, canopy_layer: same?.canopy_layer ?? null, native_status: same?.native_status ?? null,
      growth_form: same?.growth_form ?? null, count: b.count ?? 1, support: null, mother: null, area: null,
      events: [...look, ...(mine.length ? mine : given)], waits, isNew: true, refused, at: [b.lon, b.lat],
    }
  }
  for (const p of x.local) {
    if (p.extra?.place) continue          // a plant the farm has, only put on the map
    const waits = p.refused ? 'refused' : !p.synced_at ? 'send' : x.asked && p.synced_at > x.asked ? 'sent' : null
    if (waits) add(p.planting_uid, { ...p.extra, ...p }, p.spot_uid, waits, p.refused, [])
  }
  for (const h of x.held) if (h.what === 'plant' && h.body) {
    add(String(h.body.planting_uid ?? h.uid), h.body, h.body.spot_uid ?? null, 'owner', null,
      (h.body.moments ?? []).map((m: any): StoryEvent => ({ uid: m.uid, at: String(m.at), kind: String(m.kind ?? 'observation'), notes: m.notes ?? null, origin: 'manual', attrs: {}, media: [] })))
  }
  return out
}
