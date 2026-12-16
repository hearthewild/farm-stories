// Workers' entries that wait for the owner's OK (engine approvals.py), as the owner's phone shows them: what was
// entered, what was decided lately, and where a plant stands. No phone parts here, so tests/approvals.test.ts checks it
// as it is; lib/ownersOk.ts asks the farm, screens/ApprovalsScreen.tsx draws it.
export type HeldEntry = {
  uid: string; what: string; line: string; by: string | null; at: string; state: 'waiting' | 'approved' | 'sent_back'
  reason: string | null; decided_at: string | null; body: Record<string, unknown>; media: { name: string }[]
}
export type Approvals = { on: boolean; waiting: HeldEntry[]; decided: HeldEntry[] }
export type LL = [number, number]
export type Verdict = 'approved' | 'declined' | 'sent_back'

const DAY = 86400000
/** Decided in the last three days, newest first: an entry must not just vanish. */
export const lately = (a: Approvals, now = Date.now()): HeldEntry[] => (a.decided ?? []).filter((e) => e.decided_at && now - Date.parse(e.decided_at) < 3 * DAY)
  .sort((x, y) => (y.decided_at ?? '').localeCompare(x.decided_at ?? '')).slice(0, 8)
export const verdict = (e: HeldEntry): Verdict => (e.state === 'approved' ? 'approved' : e.reason?.startsWith('Declined') ? 'declined' : 'sent_back')

/** Is it still what the owner is looking at? A worker can change an entry while it waits. */
export const sameEntry = (a: HeldEntry, b: HeldEntry): boolean => a.line === b.line && JSON.stringify(a.body) === JSON.stringify(b.body)

/** What became of an entry after a decision got no clear answer: the farm's own list says. `done`: as asked (the answer
 *  was lost on the way); `waits`: nothing happened; else what it was decided as meanwhile, or gone. */
export function outcome(a: Approvals, uid: string, wanted: Verdict): 'done' | 'waits' | 'gone' | Verdict {
  if (a.waiting.some((e) => e.uid === uid)) return 'waits'
  const d = a.decided.find((e) => e.uid === uid)
  return !d ? 'gone' : verdict(d) === wanted ? 'done' : verdict(d)
}

const isNum = (x: unknown): x is number => typeof x === 'number' && isFinite(x)
const pointOf = (b?: Record<string, unknown>): LL | null => (b && isNum(b.lon) && isNum(b.lat) ? [b.lon, b.lat] : null)
/** Where the entry puts the plant, and where it was before (a move). `now`: where the farm's map has it. */
export function placeOf(e: HeldEntry, now: LL | null): { at: LL | null; was: LL | null; acc: number | null; how: string | null } {
  const from = e.what === 'plant' ? e.body : e.what === 'plant_edit' ? (e.body.set as { move?: Record<string, unknown> } | undefined)?.move : undefined
  const at = pointOf(from)
  if (!at) return { at: e.what === 'plant_edit' ? now : null, was: null, acc: null, how: null }
  return { at, was: e.what === 'plant_edit' ? now : null, acc: isNum(from!.accuracy_m) ? from!.accuracy_m : null, how: (from!.how as string) ?? null }
}

/** The fields worth showing, in the order entered; the rest are ids and how it was sent. */
const SKIP = new Set(['uid', 'planting_uid', 'spot_uid', 'lat', 'lon', 'accuracy_m', 'how', 'moments', 'place', 'planting', 'name', 'set', 'changes', 'currency', 'edit_uid', 'move', 'kind_uid'])
export type Field = { key: string; value: unknown; was?: unknown }
export function fields(e: HeldEntry): Field[] {
  const some = (v: unknown) => v !== null && v !== undefined && v !== '' && !(Array.isArray(v) && !v.length)
  if (e.what === 'plant_edit')
    return Object.entries((e.body.changes ?? {}) as Record<string, [unknown, unknown]>).map(([key, [was, now]]) => ({ key, value: now, ...(some(was) ? { was } : {}) }))
  const body = e.what === 'draft' && e.body.fields && typeof e.body.fields === 'object' ? (e.body.fields as Record<string, unknown>) : e.body
  return Object.entries(body).filter(([k, v]) => !SKIP.has(k) && some(v)).map(([key, value]) => ({ key: key === 'kind' && e.what === 'expenses' ? 'money_kind' : key, value }))
}

type Shape = { properties: { uid?: string; name?: string; layer?: string } | null; geometry: { type: string; coordinates: unknown } | null }
const rings = (f: Shape): number[][][][] => !f.geometry ? [] : f.geometry.type === 'Polygon' ? [f.geometry.coordinates as number[][][]]
  : f.geometry.type === 'MultiPolygon' ? (f.geometry.coordinates as number[][][][]) : []

/** The smallest named area a point stands in. */
export function areaAt([x, y]: LL, areas: Shape[]): string | null {
  let best: { name: string; size: number } | null = null
  for (const f of areas) for (const poly of f.properties?.name ? rings(f) : []) {
    const r = poly[0]
    let inside = false, size = 0
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      const [xi, yi] = r[i], [xj, yj] = r[j]
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
      size += (xj - x) * (yi - y) - (xi - x) * (yj - y)   // from the point itself, so small areas keep their size
    }
    if (inside && (!best || Math.abs(size) < best.size)) best = { name: f.properties!.name!, size: Math.abs(size) }
  }
  return best?.name ?? null
}

export type Sketch = { w: number; h: number; across: number; at: LL; was: LL | null; areas: { d: string; layer: string }[]; plants: LL[]; near: { name: string; metres: number }[] }
/** A small map drawn from what the phone already has, north up: the areas, the plants around and the place itself. */
export function sketch(at: LL, was: LL | null, areas: Shape[], plants: { name: string; at: LL }[], w = 320, h = 220): Sketch {
  const kx = 111320 * Math.cos((at[1] * Math.PI) / 180), ky = 110540
  const m = (p: LL): LL => [(p[0] - at[0]) * kx, (p[1] - at[1]) * ky]
  const old = was ? m(was) : null
  const mid: LL = old ? [old[0] / 2, old[1] / 2] : [0, 0]
  // enough to show both places with room around them; never closer than about 60 m across
  const across = Math.max(60, old ? Math.max(Math.abs(old[0]), (Math.abs(old[1]) * w) / h) * 1.6 : 0)
  const k = w / across
  const px = (p: LL): LL => [Math.round((w / 2 + (p[0] - mid[0]) * k) * 10) / 10, Math.round((h / 2 - (p[1] - mid[1]) * k) * 10) / 10]
  const dist = (p: LL) => Math.hypot(...m(p))
  return {
    w, h, across, at: px([0, 0]), was: old && px(old),
    areas: areas.flatMap((f) => rings(f).map((poly) => ({ layer: f.properties?.layer ?? '', d: poly.map((r) => 'M' + r.map((p) => px(m(p as LL)).join(' ')).join('L') + 'Z').join('') }))),
    plants: plants.map((p) => px(m(p.at))).filter(([x, y]) => x > -5 && y > -5 && x < w + 5 && y < h + 5),
    near: plants.map((p) => ({ name: p.name, metres: dist(p.at) })).filter((p) => p.metres <= 50).sort((a, b) => a.metres - b.metres).slice(0, 3),
  }
}
