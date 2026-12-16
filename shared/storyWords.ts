// The words for a plant's story, shared by the desktop's plant panel and the phone's plant sheet, so both say the same
// thing. Plain TypeScript with no imports: each app brings its own screens.

/** One moment in a plant's story, as /farm/all.json gives it (only what the words need). */
export type Moment = { kind: string; attrs?: Record<string, unknown> | null }

export const KIND_LABEL: Record<string, string> = {
  changed: 'Changed', planted: 'Planted', measured: 'Measured', photo: 'Photo', observation: 'Noticed', soil_test: 'Soil test',
  died: 'Died', replanted: 'Replanted', harvest: 'Harvest', mulched: 'Mulched', pruned: 'Pruned',
  watered: 'Watered', input_applied: 'Fed', pest: 'Pest seen', disease: 'Disease seen', note: 'Note', named: 'Named',
}
export const kindLabel = (k: string) => KIND_LABEL[k] ?? k.replace(/_/g, ' ').replace(/^./, (x) => x.toUpperCase())

const KIND_ICON: Record<string, string> = {
  planted: '🌱', measured: '📏', photo: '📷', observation: '👀', died: '🥀', replanted: '🌱', harvest: '🧺', mulched: '🍂',
  pruned: '✂️', watered: '💧', input_applied: '🪣', pest: '🐛', disease: '🦠', note: '📝', named: '🏷️', changed: '✏️', soil_test: '🧪',
}
export const kindIcon = (k: string) => KIND_ICON[k] ?? '•'

/** A plant's jobs on the farm, in words. */
export const JOBS: Record<string, string> = {
  nitrogen_fixer: 'Feeds the soil (nitrogen)', support_tree: 'Holds up climbers', windbreak: 'Breaks the wind', shade: 'Gives shade',
  fodder: 'Fodder', mulch: 'Mulch (chop and drop)', timber: 'Timber', firewood: 'Firewood', fruit: 'Fruit', medicinal: 'Medicine',
  bird_food: 'Food for birds', pollinators: 'Feeds bees and butterflies', hedge: 'Hedge',
}

const FIELD: Record<string, string> = {
  kind: 'kind', label: 'label', variety: 'variety', planted_on: 'planted', status: 'status', ended_on: 'ended',
  end_reason: 'why it ended', source: 'came from', notes: 'notes', nickname: 'name', number: 'number', count: 'how many',
  support: 'climbs on', mother: 'cutting from', shade_tree: 'shade tree', functions: 'jobs', layer: 'layer (whole kind)',
  form: 'type (whole kind)', native: 'native (whole kind)',
}

/** "12 Mar 2024" from "2024-03-12" (or a full time); the text as it was if it isn't a date. */
export function niceDay(d: string): string {
  const t = new Date(d.length === 10 ? d + 'T12:00:00' : d)
  return isNaN(t.getTime()) ? d : t.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** "planted: 1 Jan 2020 → 1 Jul 2021 · came from: … → …" for a "changed" moment. */
export function describeChanges(e: Moment): string {
  const ch = (e.attrs?.changes ?? {}) as Record<string, [unknown, unknown]>
  const show = (k: string, v: unknown) => v == null || v === '' || (Array.isArray(v) && !v.length) ? 'nothing'
    : /_on$/.test(k) ? niceDay(String(v)) : Array.isArray(v) ? v.map((x) => JOBS[String(x)] ?? String(x).replace(/_/g, ' ')).join(', ')
    : typeof v === 'boolean' ? (v ? 'yes' : 'no') : String(v)
  return Object.entries(ch).filter(([k]) => k !== 'label').map(([k, pair]) =>
    k === 'notes' ? 'notes' : k === 'place' ? String(pair?.[1]) : `${FIELD[k] ?? k}: ${show(k, pair?.[0])} → ${show(k, pair?.[1])}`).join(' · ')
}

/** The short line after a moment's label: "2.1 m tall, healthy", "from the nursery", "4 kg · lot 12 · sold". */
export function describe(e: Moment): string {
  const a = e.attrs ?? {}
  if (e.kind === 'measured') {
    const bits: string[] = []
    if (a.height_m != null) bits.push(`${a.height_m} m tall`)
    if (a.health_status) bits.push(String(a.health_status).toLowerCase())
    return bits.join(', ')
  }
  if (e.kind === 'planted' && a.source) return `from ${a.source}`
  if (e.kind === 'named' && a.name) return `“${a.name}”`
  if (e.kind === 'changed') return describeChanges(e)
  if (e.kind === 'photo' && a.caption) return String(a.caption)
  if (e.kind === 'harvest' && a.lot) {
    // a harvest lot that names this plant (Harvests page): how much, the lot, where it went
    const much = a.weight_kg != null ? `${a.weight_kg} kg` : a.count != null ? `${a.count} picked` : ''
    const shared = Number(a.shared_with) > 0 ? ` shared with ${a.shared_with} other plant${Number(a.shared_with) === 1 ? '' : 's'}` : ''
    return [much + shared, `lot ${a.lot}`, a.grade ? String(a.grade) : '', a.fate ? String(a.fate) : ''].filter(Boolean).join(' · ')
  }
  return ''
}
