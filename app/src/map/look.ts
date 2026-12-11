// What the farm map shows: the filters, "Colour by", the plants on a chosen day (for Watch it grow), and the sources
// the map draws, all worked out here from the farm data so the map only has to draw them.
import type { FarmData, Feature } from '../types'
import type { Geom, TimeSpan } from '../farm'
import { circle, inside, measure, middle as labelPoint } from './geo'
import { LAYER_COLOURS, NO_LAYER, type FarmSources } from './style'
import { areaThing, iconFor, STUMP, thingFor, type PlantIcon } from './plantIcons'

export type P = Record<string, unknown>
export type ColourBy = 'layer' | 'kind' | 'age' | 'quiet' | 'attention'
export const COLOUR_BY: [ColourBy, string][] = [
  ['layer', 'Layer'], ['kind', 'Kind'], ['age', 'Age'], ['quiet', 'Last news'], ['attention', 'Needs a look'],
]

export type Filters = {
  areas: Record<string, boolean>; lines: Record<string, boolean>; points: Record<string, boolean>
  plants: boolean; alive: boolean; planned: boolean; dead: boolean; gone: boolean
  layers: Record<string, boolean>; kinds: string[]
  yearFrom: number | null; yearTo: number | null
  named: boolean; attention: boolean; toCheck: boolean; insideArea: string | null
  labelAreas: boolean; labelSizes: boolean; labelPlants: boolean
}
export const NO_FILTERS: Filters = {
  areas: {}, lines: {}, points: {}, plants: true, alive: true, planned: true, dead: true, gone: false, layers: {}, kinds: [],
  yearFrom: null, yearTo: null, named: false, attention: false, toCheck: false, insideArea: null,
  labelAreas: true, labelSizes: true, labelPlants: true,
}

export const shown = (m: Record<string, boolean>, k: string) => m[k] !== false
const str = (v: unknown) => (v == null ? '' : String(v))
const num = (v: unknown) => (typeof v === 'number' ? v : v == null || v === '' ? null : Number(v))

export const KIND_PALETTE = ['#1f6f4a', '#c4552b', '#2f6f8f', '#d08a10', '#7a4a9a', '#5f8a14', '#b9700b', '#2a8f8a', '#9a3f6a', '#3b4a9a', '#8a6a3c']
export const OTHER_KIND = '#9aa39a'

/** The plants' kinds, most first. */
export function kindsOf(data: FarmData): [string, number][] {
  const c: Record<string, number> = {}
  for (const f of data['spots.geojson'].features) {
    const p = f.properties as P
    if (p.last_planting_uid && p.status !== 'gone' && p.status !== 'dead') c[str(p.species) || 'Unknown'] = (c[str(p.species) || 'Unknown'] ?? 0) + 1
  }
  return Object.entries(c).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
}

/** plants only farmOS knew of, to be looked for on the ground */
const TO_CHECK = '#7a63c9'

export function legend(by: ColourBy, kinds: [string, number][]): [string, string][] {
  if (by === 'layer') return [...LAYER_COLOURS, ['Layer not set', NO_LAYER]]
  if (by === 'kind') return [...kinds.slice(0, KIND_PALETTE.length).map(([k], i) => [k, KIND_PALETTE[i]] as [string, string]), ['Other kinds', OTHER_KIND]]
  if (by === 'age') return [['Under a year', '#d7e8a0'], ['1 to 3 years', '#9cc46a'], ['3 to 6 years', '#5f9a3c'], ['6 to 10 years', '#2f6f3a'], ['Over 10 years', '#1d4a2a'], ['Date not known', '#a8a8a0']]
  if (by === 'quiet') return [['News this month', '#2f8f4f'], ['1 to 3 months', '#8fb84a'], ['3 to 6 months', '#e0b03a'], ['6 to 12 months', '#d9822b'], ['Over a year', '#c4552b'], ['Never', '#a8a8a0']]
  return [['Looks fine', '#5f8a54'], ['From farmOS: still there?', TO_CHECK], ['Last check: not healthy', '#c4552b'], ['Pest or disease lately', '#d9822b'], ['No news for over a year', '#e0b03a']]
}

const years = (from: unknown, on: string) => {
  const d = str(from)
  if (!d) return null
  return (new Date(on + 'T00:00:00').getTime() - new Date(d.slice(0, 10) + 'T00:00:00').getTime()) / (365.25 * 864e5)
}

function colourOf(p: P, by: ColourBy, kindIndex: Map<string, number>, on: string): string {
  if (by === 'layer') return LAYER_COLOURS.find(([k]) => k === p.canopy_layer)?.[1] ?? NO_LAYER
  if (by === 'kind') { const i = kindIndex.get(str(p.species) || 'Unknown'); return i != null && i < KIND_PALETTE.length ? KIND_PALETTE[i] : OTHER_KIND }
  if (by === 'age') {
    const y = years(p.planted_on, on)
    return y == null ? '#a8a8a0' : y < 1 ? '#d7e8a0' : y < 3 ? '#9cc46a' : y < 6 ? '#5f9a3c' : y < 10 ? '#2f6f3a' : '#1d4a2a'
  }
  if (by === 'quiet') {
    const d = num(p.days_quiet)
    return d == null ? '#a8a8a0' : d < 30 ? '#2f8f4f' : d < 90 ? '#8fb84a' : d < 180 ? '#e0b03a' : d < 365 ? '#d9822b' : '#c4552b'
  }
  const a = str(p.attention)
  return !a ? '#5f8a54' : a.startsWith('From farmOS') ? TO_CHECK : a.startsWith('Last check') ? '#c4552b' : a.startsWith('Pest') ? '#d9822b' : '#e0b03a'
}

/** A colour lighter (by > 0) or darker (by < 0), as hex for the map. */
function shadeHex(hex: string, by: number): string {
  if (!by || !/^#[0-9a-f]{6}$/i.test(hex)) return hex
  const n = parseInt(hex.slice(1), 16)
  const ch = (sh: number) => { const v = (n >> sh) & 255; return Math.round(by > 0 ? v + (255 - v) * by : v * (1 + by)) }
  return '#' + [16, 8, 0].map((sh) => ch(sh).toString(16).padStart(2, '0')).join('')
}

/** A ring round a point, in metres: a circle, or a star (palm fronds) when `spikes` is given. */
function ringAt(c: number[], radius: number, n = 18, spikes = 0, offset: [number, number] = [0, 0]): number[][] {
  const kx = 111320 * Math.cos((c[1] * Math.PI) / 180), ky = 110540
  const out: number[][] = []
  const steps = spikes ? spikes * 2 : n
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * 2 * Math.PI + (spikes ? 0.3 : 0)
    const r = Math.max(0.08, spikes && i % 2 ? radius * 0.22 : radius)
    out.push([c[0] + (offset[0] + r * Math.cos(t)) / kx, c[1] + (offset[1] + r * Math.sin(t)) / ky])
  }
  return out
}

type Tier = { ring: number[][]; base: number; top: number; light: number }
/** A plant standing up in 3D, by its picture: a trunk (top, width) and its crown as stacked tiers, shaded darker
 *  below and lighter on top, so a broadleaf tree reads as a rounded crown, a palm as fronds, bamboo as culms. */
function standing(icon: PlantIcon, c: number[], w: number, h: number): { trunk: { top: number; w: number } | null; tiers: Tier[] } {
  const r = Math.max(0.2, w / 2)
  // profile: [fraction up the crown, radius as a fraction of the crown's] from bottom to top
  const stack = (from: number, to: number, profile: number[], light0 = -0.25, light1 = 0.3): Tier[] => profile.map((f, i) => ({
    ring: ringAt(c, r * f), base: from + ((to - from) * i) / profile.length, top: from + ((to - from) * (i + 1)) / profile.length,
    light: light0 + ((light1 - light0) * i) / Math.max(1, profile.length - 1),
  }))
  switch (icon) {
    case 'palm': {
      const top = Math.max(1, h)
      return { trunk: { top: top * 0.9, w: Math.max(0.25, r * 0.12) }, tiers: [
        { ring: ringAt(c, r, 0, 7), base: top * 0.86, top: top * 0.92, light: -0.1 },
        { ring: ringAt(c, r * 0.6, 0, 5), base: top * 0.92, top: top, light: 0.25 },
      ] }
    }
    case 'bamboo': {
      const top = Math.max(1, h), d = Math.max(0.5, r * 0.5)
      const culms: [number, number, number][] = [[0, 0, 1], [d, 0.3, 0.85], [-d * 0.8, d * 0.5, 0.92], [-0.2, -d, 0.8], [d * 0.6, -d * 0.7, 0.75]]
      return { trunk: null, tiers: culms.flatMap(([x, y, f]) => [
        { ring: ringAt(c, Math.max(0.12, r * 0.1), 8, 0, [x, y]), base: 0, top: top * f * 0.75, light: -0.15 },
        { ring: ringAt(c, Math.max(0.3, r * 0.35), 8, 0, [x, y]), base: top * f * 0.75, top: top * f, light: 0.25 },
      ]) }
    }
    case 'shrub':
      return { trunk: null, tiers: stack(0, Math.max(0.4, h), [0.8, 1, 0.92, 0.7, 0.4], -0.2, 0.3) }
    case 'herb': case 'ground':
      return { trunk: null, tiers: stack(0, Math.max(0.15, Math.min(h, icon === 'ground' ? 0.3 : 0.8)), [1, 0.7], -0.1, 0.25) }
    case 'climber': {
      const top = Math.max(0.6, h), rr = Math.min(r, 0.6)
      // leafy bumps up a thin vine
      return { trunk: null, tiers: Array.from({ length: 5 }, (_, i) => ({
        ring: ringAt(c, rr * (i % 2 ? 0.7 : 1), 10), base: (top * i) / 5, top: (top * (i + 1)) / 5, light: -0.2 + i * 0.12,
      })) }
    }
    default: {
      const top = Math.max(0.8, h), base = Math.max(0.3, top * 0.35)
      return { trunk: { top: base + (top - base) * 0.2, w: Math.max(0.18, r * 0.16) },
        tiers: stack(base, top, [0.62, 0.9, 1, 0.97, 0.85, 0.62, 0.3], -0.3, 0.3) }
    }
  }
}

/** Crown width and height on a day: grown with its age to full size at 8 years (as the engine does), or as measured. */
function crownOn(p: P, on: string, today: string): [number, number] {
  const fw = num(p.crown_full_m) ?? 3, fh = num(p.height_full_m) ?? 3
  if (on >= today && num(p.crown_m)) return [num(p.crown_m)!, num(p.height_m) ?? fh]
  if (p.status === 'planned') return [fw * 0.15, fh * 0.15]
  const y = years(p.planted_on, on)
  const f = y == null ? 0.6 : Math.max(0.15, Math.min(1, 0.15 + (0.85 * y) / 8))
  return [fw * f, fh * f]
}

export type Built = { sources: FarmSources; plantsShown: number; plantsAll: number; visible: Feature[]; areas: Feature[]; lines: Feature[]; points: Feature[] }

/** Everything the map draws, for these filters, this colouring and this day (null: today). */
export function build(data: FarmData, f: Filters, by: ColourBy, on: string | null, spans: TimeSpan[] | null): Built {
  const today = new Date().toISOString().slice(0, 10)
  const day = on ?? today
  const kinds = kindsOf(data)
  const kindIndex = new Map(kinds.map(([k], i) => [k, i]))
  const areaFeats: Feature[] = on && spans
    ? spans.filter((s) => s.table === 'areas' && (!s.from || s.from <= day) && (!s.to || s.to > day))
      .map((s) => ({ type: 'Feature', geometry: s.geometry as Feature['geometry'], properties: { uid: s.uid, layer: s.layer, name: s.name, planned: s.planned ? 1 : 0, ...measure(s.geometry) } as Feature['properties'] }))
    : data['areas.geojson'].features
  const lineFeats: Feature[] = on && spans
    ? spans.filter((s) => s.table === 'lines' && (!s.from || s.from <= day) && (!s.to || s.to > day))
      .map((s) => ({ type: 'Feature', geometry: s.geometry as Feature['geometry'], properties: { uid: s.uid, layer: s.layer, name: s.name, planned: s.planned ? 1 : 0, ...measure(s.geometry) } as Feature['properties'] }))
    : data['lines.geojson'].features
  const areas = areaFeats.filter((x) => x.geometry.type === 'Polygon' && shown(f.areas, str((x.properties as P).layer)))
  const lines = lineFeats.filter((x) => shown(f.lines, str((x.properties as P).layer)))
  const within = f.insideArea ? areaFeats.find((a) => (a.properties as P).uid === f.insideArea) : null
  const ring = within && within.geometry.type === 'Polygon' ? (within.geometry.coordinates[0] as number[][]) : null
  const all = data['spots.geojson'].features
  const points = all.filter((x) => !(x.properties as P).last_planting_uid && shown(f.points, str((x.properties as P).layer)))
  const plantFeats = all.filter((x) => (x.properties as P).last_planting_uid)
  const visible: Feature[] = []
  for (const x of plantFeats) {
    const p = x.properties as P
    if (!f.plants) break
    if (on) {
      if (!p.from || str(p.from) > day) continue
      if (p.until && str(p.until) <= day) continue
    } else {
      const st = str(p.status)
      if ((st === 'alive' && !f.alive) || (st === 'planned' && !f.planned) || (st === 'dead' && f.dead === false) || (st === 'gone' && !f.gone)) continue
    }
    if (!shown(f.layers, str(p.canopy_layer))) continue
    if (f.kinds.length && !f.kinds.includes(str(p.species) || 'Unknown')) continue
    const y = num(p.planted_year)
    if (f.yearFrom != null && (y == null || y < f.yearFrom)) continue
    if (f.yearTo != null && (y == null || y > f.yearTo)) continue
    if (f.named && !p.nickname) continue
    if (f.attention && !p.attention) continue
    if (f.toCheck && !p.to_check) continue
    if (ring && !inside((x.geometry as GeoJSON.Point).coordinates, ring)) continue
    visible.push(x)
  }
  const crowns: GeoJSON.Feature[] = [], trunks: GeoJSON.Feature[] = [], spots: GeoJSON.Feature[] = [], tiers: GeoJSON.Feature[] = []
  const at: Record<string, number[]> = {}
  for (const x of visible) {
    const p = x.properties as P
    const c = (x.geometry as GeoJSON.Point).coordinates
    at[str(p.uid)] = c
    const colour = colourOf(p, by, kindIndex, day)
    const status = on ? 'alive' : str(p.status)
    const [w, h] = crownOn(p, day, today)
    const climber = p.canopy_layer === 'Climber' || str(p.form).toLowerCase().startsWith('climber')
    const base = climber ? 0 : Math.max(0.3, h * 0.35)
    const icon = iconFor(p.form, p.canopy_layer)
    if (status === 'dead') {
      // died: a grey stump where it stood, until it is taken out; in 3D a short cut trunk
      spots.push({ type: 'Feature', geometry: x.geometry as GeoJSON.Geometry, properties: { ...p, c: STUMP, status, base: 0, top: 0.6, w: 0.5, icon: `stump:${STUMP}` } })
      if (!climber) trunks.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: [circle(c, Math.max(0.12, w * 0.05), 8)] }, properties: { base: 0.6 } })
      continue
    }
    const props = { ...p, c: colour, status, base, top: Math.max(base + 0.3, h), w, icon: `${icon}:${colour}` }
    spots.push({ type: 'Feature', geometry: x.geometry as GeoJSON.Geometry, properties: props })
    crowns.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: [circle(c, climber ? Math.min(w, 1.2) : w)] }, properties: props })
    const tree = standing(icon, c, w, h)
    for (const t of tree.tiers) tiers.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: [t.ring] }, properties: { ...props, c: shadeHex(colour, t.light), base: t.base, top: t.top } })
    if (tree.trunk) trunks.push({ type: 'Feature', geometry: { type: 'Polygon', coordinates: [circle(c, tree.trunk.w, 8)] }, properties: { base: tree.trunk.top } })
  }
  const climb: GeoJSON.Feature[] = []
  for (const x of visible) {
    const p = x.properties as P
    const s = p.support_spot ? at[str(p.support_spot)] : null
    if (s) climb.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: [(x.geometry as GeoJSON.Point).coordinates, s] }, properties: {} })
  }
  const fc = (fs: GeoJSON.Feature[]): GeoJSON.FeatureCollection => ({ type: 'FeatureCollection', features: fs })
  const pointOut = points.map((x) => ({ ...x, properties: { ...x.properties, icon: `thing:${thingFor(str((x.properties as P).layer), str((x.properties as P).name))}` } })) as unknown as GeoJSON.Feature[]
  const marks: GeoJSON.Feature[] = []
  for (const a of areas) {
    const q = a.properties as P
    const t = areaThing(str(q.layer), str(q.name))
    if (!t || a.geometry.type !== 'Polygon') continue
    marks.push({ type: 'Feature', geometry: { type: 'Point', coordinates: labelPoint(a.geometry as unknown as Geom) }, properties: { uid: q.uid, icon: `thing:${t}`, planned: q.planned ? 1 : 0 } })
  }
  // Areas: the planned flag as 0/1 so the style's 'case' reads it the same whether it came from the engine or a span.
  const areaOut = areas.map((a) => ({ ...a, properties: { ...a.properties, planned: (a.properties as P).planned ? 1 : 0 } })) as unknown as GeoJSON.Feature[]
  const lineOut = lines.map((a) => ({ ...a, properties: { ...a.properties, planned: (a.properties as P).planned ? 1 : 0 } })) as unknown as GeoJSON.Feature[]
  return {
    sources: { areas: fc(areaOut), lines: fc(lineOut), spots: fc(spots), points: fc(pointOut), marks: fc(marks), crowns: fc(crowns), trunks: fc(trunks), tiers: fc(tiers), climb: fc(climb), draft: fc([]), look: fc([]) },
    // living plants, each spot counting the plants that stand there (a row of several counts each, as on Home)
    plantsShown: livingAt(visible), plantsAll: livingAt(plantFeats), visible, areas, lines, points,
  }
}

/** Living plants at these spots: the engine gives each spot the plants that stand there (`count`). */
function livingAt(fs: Feature[]): number {
  return fs.reduce((n, x) => {
    const q = x.properties as P
    return str(q.status) === 'alive' ? n + Math.max(1, Number(q.count) || 1) : n
  }, 0)
}

/** The kinds of area, line and point on the farm, with how many of each. */
export function countBy(fs: Feature[]): [string, number][] {
  const c: Record<string, number> = {}
  for (const f of fs) { const k = str((f.properties as P).layer); c[k] = (c[k] ?? 0) + 1 }
  return Object.entries(c).sort((a, b) => b[1] - a[1])
}

export const geomOf = (f: Feature) => f.geometry as unknown as Geom
