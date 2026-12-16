// Lite's plants (docs/studies/LITE-PLANTS.md): what is planted, how many, when and in which plot, with notes and a
// death, written into the farm file's own tables (species, plantings, areas, spots, events) the way the computer
// keeps them, so a computer opens them as its own and the two share them at each sync (farm/both.ts).
import { dayOfStamp } from '../lib/day.ts'
import { newId, now, type FarmDb, type Val } from './store.ts'
import { geoToHex, hexToGeo } from './geom.ts'

export type Form = 'tree' | 'palm' | 'shrub' | 'climber' | 'herb' | 'plant'
/** The engine's growth_form for each of Lite's forms (the computer's list of plant kinds uses these words). */
export const FORM_NAME: Record<Form, string | null> = { tree: 'Tree', palm: 'Palm', shrub: 'Shrub', climber: 'Climber/Vine', herb: 'Herb', plant: null }
export function formOf(g: string | null | undefined): Form {
  const f = (g ?? '').toLowerCase()
  return /palm/.test(f) ? 'palm' : /tree/.test(f) ? 'tree' : /shrub|bush/.test(f) ? 'shrub' : /climb|vine|creeper/.test(f) ? 'climber' : /herb|grass|bamboo/.test(f) ? 'herb' : 'plant'
}

const stamp = (device: string) => { const t = now(); return { uid: newId(), created_at: t, updated_at: t, device_uid: device } }
function insert(db: FarmDb, table: string, row: Record<string, Val>, hexGeom?: string | null): string {
  const cols = Object.keys(row)
  const ph = cols.map(() => '?')
  if (hexGeom) { cols.push('geom'); ph.push('unhex(?)') }
  db.run(`INSERT INTO "${table}" (${cols.map((c) => `"${c}"`).join(',')}) VALUES (${ph.join(',')})`, [...Object.values(row), ...(hexGeom ? [hexGeom] : [])])
  return String(row.uid)
}

// ---- kinds of plant
export type Kind = { uid: string; name: string; form: Form; alive: number; gone: number }
export function kinds(db: FarmDb): Kind[] {
  return db.all<{ uid: string; name: string; growth_form: string | null; alive: number | null; gone: number | null }>(
    `SELECT s.uid, COALESCE(NULLIF(TRIM(s.common_name), ''), s.scientific_name, '') AS name, s.growth_form,
       SUM(CASE WHEN p.status = 'alive' THEN p.count ELSE 0 END) AS alive,
       SUM(CASE WHEN p.status IN ('dead', 'removed', 'finished') THEN p.count ELSE 0 END) AS gone
     FROM species s LEFT JOIN plantings p ON p.species_uid = s.uid AND p.deleted_at IS NULL
     WHERE s.deleted_at IS NULL GROUP BY s.uid ORDER BY alive DESC, name COLLATE NOCASE`)
    .filter((k) => k.name)
    .map((k) => ({ uid: k.uid, name: k.name, form: formOf(k.growth_form), alive: k.alive ?? 0, gone: k.gone ?? 0 }))
}
/** The kind with this name (any case), or a new one. */
export function kindFor(db: FarmDb, name: string, form: Form, device: string): string {
  const n = name.trim().replace(/\s+/g, ' ')
  if (!n) throw new Error('Say what was planted.')
  const have = db.get<{ uid: string }>(`SELECT uid FROM species WHERE deleted_at IS NULL AND (lower(common_name) = lower(?) OR lower(scientific_name) = lower(?))`, [n, n])
  if (have) return have.uid
  return insert(db, 'species', { ...stamp(device), common_name: n, growth_form: FORM_NAME[form], attrs: '{}' })
}

// ---- plots: the named places plants grow in (plots, beds, groves, the nursery, wild patches), no drawing needed
export type Plot = { uid: string; name: string }
export const plots = (db: FarmDb): Plot[] => db.all<Plot>(
  `SELECT uid, name FROM areas WHERE deleted_at IS NULL AND COALESCE(TRIM(name), '') != '' AND layer IN ('plot', 'bed', 'grove', 'nursery', 'wild')
   ORDER BY name COLLATE NOCASE`).map((r) => ({ uid: r.uid, name: r.name }))
export function addPlot(db: FarmDb, name: string, device: string): string {
  const n = name.trim().replace(/\s+/g, ' ')
  if (!n) throw new Error('Give the plot a name.')
  const have = db.get<{ uid: string }>(`SELECT uid FROM areas WHERE deleted_at IS NULL AND lower(name) = lower(?)`, [n])
  return have ? have.uid : insert(db, 'areas', { ...stamp(device), layer: 'plot', name: n, attrs: '{}' })
}

// ---- plants
export type NewPlant = { kind: string; count: number; day: string; plot?: string | null; at?: [number, number] | null; note?: string | null }
/** A planting: one plant or a group ("200 coffee"), optionally where the farmer stands (lon, lat), and a first note. */
export function addPlant(db: FarmDb, p: NewPlant, device: string): string {
  const count = Math.round(Number(p.count))
  if (!(count >= 1)) throw new Error('How many? At least one.')
  if (!/^\d{4}-\d{2}-\d{2}$/.test(p.day)) throw new Error('Which day?')
  return db.tx(() => {
    const spot = p.at ? insert(db, 'spots', { ...stamp(device), layer: 'plant_spot', area_uid: p.plot ?? null, attrs: '{}' },
      geoToHex({ type: 'Point', coordinates: [p.at[0], p.at[1]] })) : null
    const uid = insert(db, 'plantings', { ...stamp(device), species_uid: p.kind, area_uid: p.plot ?? null, spot_uid: spot, count,
      planted_on: p.day, status: 'alive', attrs: '{}' })
    if (p.note?.trim()) addNote(db, uid, p.note, p.day, device)
    return uid
  })
}

export type Plant = { uid: string; kind: string; name: string; form: Form; count: number; day: string | null; plot: string | null;
  status: string; ended_on: string | null; why: string | null; at: boolean; label: string | null; number: number | null }
const PLANT_SQL = `SELECT p.uid, p.species_uid AS kind, COALESCE(NULLIF(TRIM(s.common_name), ''), s.scientific_name, p.label, '') AS name,
    s.growth_form, p.count, p.planted_on AS day, a.name AS plot, p.status, p.ended_on, p.end_reason AS why, p.spot_uid IS NOT NULL AS at, p.label, p.number
  FROM plantings p LEFT JOIN species s ON s.uid = p.species_uid LEFT JOIN areas a ON a.uid = p.area_uid AND a.deleted_at IS NULL
  WHERE p.deleted_at IS NULL`
const toPlant = (r: Record<string, Val>): Plant => ({ uid: String(r.uid), kind: String(r.kind ?? ''), name: String(r.name ?? ''),
  form: formOf(r.growth_form as string), count: Number(r.count ?? 1), day: (r.day as string) ?? null, plot: (r.plot as string) ?? null,
  status: String(r.status ?? 'alive'), ended_on: (r.ended_on as string) ?? null, why: (r.why as string) ?? null, at: !!r.at,
  label: (r.label as string) ?? null, number: (r.number as number) ?? null })
/** Plants of one kind (or all), newest planting first. */
export const plants = (db: FarmDb, kind?: string): Plant[] =>
  db.all<Record<string, Val>>(`${PLANT_SQL}${kind ? ' AND p.species_uid = ?' : ''} ORDER BY p.status = 'alive' DESC, p.planted_on DESC, p.created_at DESC`, kind ? [kind] : []).map(toPlant)
export const plant = (db: FarmDb, uid: string): Plant | null => {
  const r = db.get<Record<string, Val>>(`${PLANT_SQL} AND p.uid = ?`, [uid])
  return r ? toPlant(r) : null
}

// ---- what happened to a plant
export type Note = { uid: string; day: string; kind: string; text: string }
export function addNote(db: FarmDb, plantUid: string, text: string, day: string, device: string): string {
  const t = text.trim()
  if (!t) throw new Error('Write something first.')
  return insert(db, 'events', { ...stamp(device), at: day, kind: 'note', subject_type: 'planting', subject_uid: plantUid, notes: t, origin: 'manual', attrs: '{}' })
}
export const notes = (db: FarmDb, plantUid: string): Note[] => db.all<{ uid: string; at: string; kind: string; notes: string | null; quantity: number | null; unit: string | null }>(
  `SELECT uid, at, kind, notes, quantity, unit FROM events WHERE deleted_at IS NULL AND subject_type = 'planting' AND subject_uid = ? ORDER BY at DESC, created_at DESC`, [plantUid])
  .map((e) => ({ uid: e.uid, day: dayOfStamp(String(e.at)), kind: e.kind,
    text: [e.quantity != null ? `${e.quantity}${e.unit ? ' ' + e.unit : ''}` : '', e.notes ?? ''].filter(Boolean).join(' · ') }))
/** It died, or was taken out: the planting ends, and its story says when and why. */
export function gone(db: FarmDb, plantUid: string, day: string, why: string, removed: boolean, device: string): void {
  db.tx(() => {
    db.run(`UPDATE plantings SET status = ?, ended_on = ?, end_reason = ?, updated_at = ?, device_uid = ? WHERE uid = ?`,
      [removed ? 'removed' : 'dead', day, why.trim() || null, now(), device, plantUid])
    insert(db, 'events', { ...stamp(device), at: day, kind: removed ? 'note' : 'died', subject_type: 'planting', subject_uid: plantUid,
      notes: removed ? `Taken out${why.trim() ? ': ' + why.trim() : ''}` : why.trim() || null, origin: 'manual', attrs: '{}' })
  })
}

// ---- Lite's map: what the farm file has with a place, as GeoJSON
// ---- shapes drawn on the phone's map (walked or tapped): an area, a line or a point, as the engine keeps them
export type NewShape = { tbl: 'areas' | 'lines' | 'spots'; layer: string; name?: string | null; notes?: string | null;
  geometry: { type: string; coordinates: unknown }; how?: string | null; accuracy_m?: number | null }
export function addShape(db: FarmDb, x: NewShape, device: string): string {
  const want = ({ areas: 'Polygon', lines: 'LineString', spots: 'Point' } as const)[x.tbl]
  if (!want || x.geometry.type !== want) throw new Error(`${x.tbl} needs a ${want}`)
  const attrs: Record<string, unknown> = {}
  if (x.how) attrs.how = x.how                                  // walked | tapped | gps, as engine shapes.py keeps it
  if (x.accuracy_m != null) attrs.accuracy_m = x.accuracy_m
  return insert(db, x.tbl, { ...stamp(device), layer: x.layer, name: x.name?.trim() || null, notes: x.notes?.trim() || null,
    attrs: JSON.stringify(attrs) }, geoToHex(x.geometry))
}

export type MapFeature = { type: 'Feature'; geometry: { type: string; coordinates: unknown }; properties: Record<string, string | number | null> }
export type FarmMapData = { areas: MapFeature[]; lines: MapFeature[]; spots: MapFeature[] }
/** Areas, lines and points with a shape; a plant point carries its plant's name, form, count and planting. */
export function mapData(db: FarmDb): FarmMapData {
  const read = (t: 'areas' | 'lines' | 'spots') => db.all<{ uid: string; layer: string; name: string | null; g: string }>(
    `SELECT uid, layer, name, hex(geom) AS g FROM "${t}" WHERE deleted_at IS NULL AND geom IS NOT NULL`)
  const feat = (r: { uid: string; layer: string; name: string | null; g: string }, extra: Record<string, string | number | null> = {}): MapFeature | null => {
    const geometry = hexToGeo(r.g)
    return geometry ? { type: 'Feature', geometry, properties: { uid: r.uid, layer: r.layer, name: r.name ?? '', ...extra } } : null
  }
  // the newest planting on each plant point: what grows there now (a dead one keeps its spot, shown grey)
  const onSpot = new Map<string, { uid: string; name: string; form: Form; status: string; count: number; number: number | null }>()
  for (const p of db.all<{ uid: string; spot_uid: string; name: string | null; growth_form: string | null; status: string; count: number | null; number: number | null }>(
    `SELECT p.uid, p.spot_uid, COALESCE(NULLIF(TRIM(s.common_name), ''), s.scientific_name, p.label) AS name, s.growth_form, p.status, p.count, p.number
     FROM plantings p LEFT JOIN species s ON s.uid = p.species_uid
     WHERE p.deleted_at IS NULL AND p.spot_uid IS NOT NULL ORDER BY p.status = 'alive', p.planted_on, p.created_at`))
    onSpot.set(p.spot_uid, { uid: p.uid, name: p.name ?? '', form: formOf(p.growth_form), status: p.status, count: p.count ?? 1, number: p.number })
  const spots: MapFeature[] = []
  for (const r of read('spots')) {
    const p = r.layer === 'plant_spot' ? onSpot.get(r.uid) : undefined
    const f = p ? feat(r, { planting: p.uid, form: p.status === 'alive' ? p.form : 'dead',
      label: `${p.name}${p.count > 1 ? ` ×${p.count}` : p.number ? ` #${p.number}` : ''}` }) : feat(r, r.layer === 'plant_spot' ? { form: 'plant', label: '' } : { label: r.name ?? '' })
    if (f) spots.push(f)
  }
  const keep = (x: MapFeature | null): x is MapFeature => !!x
  return { areas: read('areas').map((r) => feat(r)).filter(keep), lines: read('lines').map((r) => feat(r)).filter(keep), spots }
}
