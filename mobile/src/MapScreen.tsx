// The phone's farm map: where you are, the farm's areas, lines and plants (kept from the last sync, so it works
// offline), and the tools for the field:
//   Plant here  - a new plant at your feet (GPS averaged for a few seconds)
//   Add a point - a tank, borewell, hive, gate…
//   Walk        - record a fence, path or an area's edge by walking it
//   Tap points  - draw a line or an area by tapping the map
// Everything is saved on the phone at once and goes to the computer with the next sync.
// Lite uses this same map (prop `lite`): it reads and saves the phone's own farm file (simple/data.ts) instead of
// Advanced's copy of the computer's map, and a plant opens in Lite's own sheet. One map for both (beta feedback).
// Tap a plant to read its story; search finds one by name or number and shows it.
import { DoneBar } from './ui/DoneBar'
import { Btn, Chip, Field, metres, noFixWhy, quickFix, steadyFix, type Fix } from './ui/formBits'
import { PlantForm, keptDraft, newDraft, type PlantDraft } from './screens/PlantHere'
import { keepAwake } from './ui/keepAwake'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Keyboard, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import * as Location from 'expo-location'
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router'
import { everyPlant, findPlants, newPlants, plantName, plantings } from './lib/story'
import { searchPlaces, type Place } from './lib/places'
import { Camera, GeoJSONSource, Layer, Map, NativeUserLocation, type CameraRef } from '@maplibre/maplibre-react-native'
import { farmMap, getSetting, localPlants, localShapes, movePlant, saveShape, setSetting, uid, type Geo } from './db'
import { LAYER_COLOURS, TITLE, usePalette, type Palette } from './theme'
import { useKeyboardHeight, useKeyboardScroll } from './ui/keyboard'
import { useBack } from './ui/useBack'
import { useRefresh, useSyncStatus } from './lib/live'
import { recent, useFix } from './lib/fix'
import { FORMS, OTHER_POINT, POINTS, formOf } from './ui/mapKinds'
import { useLength } from './ui/useLength'
import { scaleBar, type Lengths } from './lib/feet'
import { useT, type Key } from './i18n/index.ts'
import { farmVersion } from './farm/phone'
import { useFarmTick } from './simple/bits'
import { farmCurrency } from './simple/currency'
import { addShape as liteShape, farmMapData, farmPlace } from './simple/data'

const STYLE = 'https://tiles.openfreemap.org/styles/liberty'
type FC = { type: 'FeatureCollection'; features: { type: 'Feature'; geometry: Geo; properties: Record<string, unknown> }[] }
type Tool = null | 'walk' | 'tap' | 'pick' | 'move'   // pick: tap the spot for a new plant; move: tap where a plant really stands

// What the map can show, kind by kind (the desktop's kinds and order): every kind the farm can have is listed, with how
// many it has, so one emptied stays in the list
const SHOW: { tbl: 'areas' | 'lines' | 'spots'; title: string; kinds: [string, string][] }[] = [
  { tbl: 'areas', title: 'Areas', kinds: [['land', "The farm's boundary"], ['plot', 'Plots'], ['grove', 'Groves and blocks'], ['bed', 'Beds'], ['nursery', 'Nursery'], ['water', 'Water'], ['building', 'Buildings'], ['road', 'Roads and yards'], ['compost', 'Compost'], ['wild', 'Left wild'], ['irrigation_zone', 'Irrigation zones']] },
  { tbl: 'lines', title: 'Lines', kinds: [['fence', 'Fences'], ['path', 'Paths'], ['irrigation_line', 'Pipes'], ['swale', 'Swales and trenches'], ['hedge', 'Hedges'], ['stream', 'Streams']] },
  { tbl: 'spots', title: 'Points', kinds: [['tank', 'Tanks'], ['borewell', 'Borewells and wells'], ['valve', 'Valves'], ['sensor', 'Sensors'], ['hive', 'Bee hives'], ['gate', 'Gates'], ['equipment', 'Equipment'], ['marker', 'Markers'], ['nest', 'Nests']] },
]
const PLANTS = 'plants', GONE = 'gone'
/** The key a feature is hidden under: "areas:grove"; the plants are "plants", dead and gone ones "gone". One that waits
 * (a worker's change to dead, say) is a plant until the farm has taken it. */
const kindKey = (tbl: string, pr: Record<string, unknown>) => {
  const layer = String(pr?.layer ?? '')
  return tbl === 'spots' && (layer === 'plant_spot' || layer === '') ? (pr?.form === 'dead' && !pr.waits ? GONE : PLANTS) : `${tbl}:${layer}`
}
const WAITS = '#e8590c'   // the ring of a plant that waits: for the next sync, or for the owner's OK
/** What is hidden, as kept on the phone. Dead plants start hidden (16 Dec), also on a phone that chose before that. */
const keptHide = () => {
  const n = new Set((getSetting('map_hide_kinds') ?? '').split(',').filter(Boolean))
  return getSetting('map_gone_asked') ? n : n.add(GONE)
}

const KINDS = {
  areas: [['plot', 'Plot'], ['grove', 'Grove'], ['bed', 'Bed'], ['land', 'Farm boundary'], ['water', 'Pond or water'], ['building', 'Building'], ['compost', 'Compost place'], ['nursery', 'Nursery'], ['wild', 'Left wild']],
  lines: [['fence', 'Fence'], ['path', 'Path'], ['irrigation_line', 'Pipe'], ['swale', 'Swale or trench'], ['hedge', 'Hedge'], ['stream', 'Stream']],
  spots: [['tank', 'Tank'], ['borewell', 'Borewell or well'], ['valve', 'Valve'], ['hive', 'Bee hive'], ['gate', 'Gate'], ['marker', 'Marker or stone'], ['sensor', 'Sensor'], ['nest', 'Nest'], ['other', 'Something else']],
} as const

const empty: FC = { type: 'FeatureCollection', features: [] }

/** Map pixels for so many metres at a latitude, at every zoom (MapLibre's 512-pixel tiles). */
const metresToPx = (m: number, lat: number) => {
  const at0 = m / (78271.517 * Math.cos((lat * Math.PI) / 180))
  return ['interpolate', ['exponential', 2], ['zoom'], 0, at0, 24, at0 * 2 ** 24]
}

function sizeOf(pts: [number, number][], area: boolean, u: Lengths, acres = 'acres'): string {
  if (pts.length < 2) return ''
  if (!area) {
    let m = 0
    for (let i = 1; i < pts.length; i++) m += metres(pts[i - 1], pts[i])
    return u.acc(m)
  }
  if (pts.length < 3) return ''
  const lat0 = pts.reduce((s, p) => s + p[1], 0) / pts.length
  const kx = 111320 * Math.cos((lat0 * Math.PI) / 180), ky = 110540
  let a = 0
  pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length]; a += p[0] * kx * q[1] * ky - q[0] * kx * p[1] * ky })
  const m2 = Math.abs(a) / 2
  return m2 > 4000 ? `${(m2 / 4046.86).toFixed(2)} ${acres} (${u.land(m2)})` : u.land(m2)
}

export type LiteMap = { openPlant: (planting: string) => void; addPlant: () => void }
export function MapScreen({ onSaved, lite }: { onSaved: () => void; lite?: LiteMap }) {
  const c = usePalette()
  const t = useT()
  const u = useLength()
  const farmTick = useFarmTick()   // Lite: any save in its farm file
  /** A kind's name in the farm's language ("Fences"), else the English one given. */
  const kn = (layer: string, en: string) => { const k = `kind_${layer}`; const v = t(k as Key); return v === k ? en : v }
  const kbH = useKeyboardHeight()   // the sheet's form sits above the keyboard (see ui/keyboard.ts)
  const s = useMemo(() => styles(c), [c])
  const cam = useRef<CameraRef>(null)
  const [panelH, setPanelH] = useState(180)   // the action panel's height: the map's own buttons sit just above it
  // the map's own scale bar goes by the phone's country, not by the choice in Settings, so one is drawn here from the zoom
  const [view, setView] = useState<{ zoom: number; lat: number } | null>(null)
  const look = (e: { nativeEvent: { zoom: number; center: number[] } }) => setView({ zoom: e.nativeEvent.zoom, lat: e.nativeEvent.center[1] })
  const bar = view ? scaleBar(u.unit, view.zoom, view.lat, 90) : null
  const [finding, setFinding] = useState(false)
  /** Fly the map to where the phone is (the blue GPS dot). */
  const showMe = async () => {
    setFinding(true)
    try {
      const m = me
      if (m && recent(m, 10000) && m.acc <= 50) return cam.current?.flyTo({ center: [m.lon, m.lat], zoom: 19, duration: 900 })
      // a position from the last 20 seconds, else wait for the satellites (a phone without a SIM can take a minute or two)
      const p = await quickFix(20, { onWait: (n) => setBusy(t('map_waiting', { s: n })) })
      setBusy('')
      setGpsOn((n) => n + 1)
      if (!p) { const [t, why] = await noFixWhy(); return Alert.alert(t, why) }
      cam.current?.flyTo({ center: [p.lon, p.lat], zoom: 19, duration: 900 })
    } catch { const [t, why] = await noFixWhy(); Alert.alert(t, why) } finally { setFinding(false); setBusy('') }
  }
  // read the phone's farm map again on coming into view and after any sync (the quiet one at home too); saving bumps it
  const [saves, setTick] = useState(0)
  const tick = useRefresh() + saves + farmTick
  const st = useSyncStatus()

  // Where the phone is. On Android the map's own location engine updates slowly and jumps, so the dot is drawn here
  // from the phone's fused GPS, once a second while the map is open; iOS keeps the map's own dot, which is smooth.
  const [gpsOn, setGpsOn] = useState(0)    // bumped when permission is given, to start watching
  const me = useFix(gpsOn)
  const meFC = me ? { type: 'Feature', geometry: { type: 'Point', coordinates: [me.lon, me.lat] }, properties: {} } : null   // the React Compiler memoizes it

  // A short note at the top after saving ("Lychee saved here…"), and a ring on what was saved.
  const [note, setNote] = useState('')
  const [justAt, setJustAt] = useState<[number, number] | null>(null)
  useEffect(() => { if (!note) return; const t = setTimeout(() => { setNote(''); setJustAt(null) }, 6000); return () => clearTimeout(t) }, [note])
  const [tool, setTool] = useState<Tool>(null)
  const [pts, setPts] = useState<[number, number][]>([])
  const [worst, setWorst] = useState(0)
  const [nowAcc, setNowAcc] = useState<number | null>(null)   // how good the GPS is now, while walking
  const [paused, setPaused] = useState(false)
  const [busy, setBusy] = useState('')
  // a plant form left half done (Android closed the app for the camera) comes back as it was
  const [form, setForm] = useState<null | { kind: 'plant' | 'point' | 'finish'; fix?: Fix; draft?: PlantDraft }>(() => {
    const k = lite ? null : keptDraft()
    return k ? { kind: 'plant', draft: k } : null
  })
  // it opens over whichever tab the app started on: go to the map with it, where "saved" is said and the plant is shown
  const [cameBack] = useState(!!form)
  useEffect(() => { if (!cameBack) return; const w = setTimeout(() => router.navigate('/map'), 50); return () => clearTimeout(w) }, [cameBack])
  // Picking a new plant's spot on the map: the form waits here (with all that was typed) until the spot is tapped.
  const [pickDraft, setPickDraft] = useState<PlantDraft | null>(null)
  const [pickAt, setPickAt] = useState<[number, number] | null>(null)
  const leaveRef = useRef<(() => void) | null>(null)
  const walkSub = useRef<Location.LocationSubscription | null>(null)
  const pausedRef = useRef(false)
  const [q, setQ] = useState('')
  const [found, setFound] = useState<string | null>(null)    // the plant shown by search or "On the map"
  // places by name (OpenStreetMap), only when asked: the plant list above stays instant and offline
  const [places, setPlaces] = useState<Place[] | null>(null)
  const [placeBusy, setPlaceBusy] = useState(false)
  const [placeErr, setPlaceErr] = useState('')
  const [placeAt, setPlaceAt] = useState<[number, number] | null>(null)
  const findPlaces = async () => {
    if (q.trim().length < 2 || placeBusy) return
    Keyboard.dismiss(); setPlaceBusy(true); setPlaceErr(''); setPlaces(null)
    try {
      const got = await searchPlaces(q)
      if (got.length === 1) goPlace(got[0]); else setPlaces(got)
    } catch (e) {
      setPlaceErr((e as Error).message)
    } finally {
      setPlaceBusy(false)
    }
  }
  const goPlace = (p: Place) => {
    setPlaces(null); setQ(''); setPlaceAt([p.lon, p.lat])
    const b = p.bbox
    if (b && b[2] - b[0] < 3 && b[3] - b[1] < 3 && (b[2] - b[0] > 0.0005 || b[3] - b[1] > 0.0005))
      cam.current?.fitBounds(b, { padding: { top: 90, bottom: panelH + 40, left: 30, right: 30 }, duration: 900 })
    else cam.current?.flyTo({ center: [p.lon, p.lat], zoom: 15, duration: 900 })
  }
  const typing = (t: string) => { setQ(t); setPlaces(null); setPlaceErr('') }
  const { show, move, plant, at } = useLocalSearchParams<{ show?: string; move?: string; plant?: string; at?: string }>()   // at: each tap its own, so the same plant can be shown again
  useEffect(() => { pausedRef.current = paused }, [paused])   // read by the GPS callback, not while drawing

  // The farm map from the last sync, plus what was made on this phone and isn't on the computer yet. Made again only when
  // one of these changed, not after every sync and save: on a big farm it takes seconds.
  const isLite = !!lite
  const from = useMemo(() => {
    if (isLite) return { farm: farmVersion(), pl: null, areas: null, lines: null, spots: null }
    const pl = plantings()
    return { farm: JSON.stringify([localShapes(), localPlants(), newPlants(pl)]), pl, areas: farmMap<FC>('areas'), lines: farmMap<FC>('lines'), spots: farmMap<FC>('spots') }
  }, [tick, isLite])   // eslint-disable-line react-hooks/exhaustive-deps
  const data = useMemo(() => {
    if (!from.pl) {   // Lite: the phone's own farm file is the whole map; a plant point carries its planting
      const m = farmMapData()
      const fc = (f: typeof m.areas): FC => ({ type: 'FeatureCollection', features: f.map((x) => ({ ...x, geometry: x.geometry as Geo,
        properties: x.properties.planting ? { ...x.properties, planting_uid: x.properties.planting } : x.properties })) })
      return { areas: fc(m.areas), lines: fc(m.lines), spots: fc(m.spots) }
    }
    const local = localShapes()
    const plants = localPlants()
    const flat = (c: any): any => (typeof c[0] === 'number' ? [c[0], c[1]] : c.map(flat))  // drop heights: 2D is all the map needs
    const add = (fc: FC | null, tbl: string): FC => {
      const f = (fc?.features ?? []).filter((x) => x.geometry && x.geometry.type === ({ areas: 'Polygon', lines: 'LineString', spots: 'Point' } as Record<string, string>)[tbl])
        .map((x) => ({ ...x, geometry: { ...x.geometry, coordinates: flat(x.geometry.coordinates) } }))
      for (const x of local) if (x.tbl === tbl && !x.synced) f.push({ type: 'Feature', geometry: x.geometry, properties: { uid: x.uid, layer: x.layer, name: x.name, mine: 1 } })
      // a plant the farm has, put on the map here and not sent yet
      if (tbl === 'spots') for (const p of plants) if (!p.synced && p.extra?.place) f.push({ type: 'Feature', geometry: { type: 'Point', coordinates: [p.lon, p.lat] }, properties: { uid: p.spot_uid, planting_uid: p.planting_uid, layer: 'plant_spot', status: 'alive', species: p.species, waits: 1 } })
      return { type: 'FeatureCollection', features: f }
    }
    // each plant's form; where a climber grows on a tree, the spot shows the tree
    const pl = from.pl, form: Record<string, string> = {}
    for (const p of Object.values(pl)) if (p.spot_uid) { const f = formOf(p.growth_form); if (!form[p.spot_uid] || form[p.spot_uid] === 'climber' || form[p.spot_uid] === 'plant') form[p.spot_uid] = f }
    const spots = add(from.spots, 'spots')
    spots.features = spots.features.map((x) => {
      const pr = x.properties ?? {}
      if (pr.layer !== 'plant_spot' && pr.layer) return x
      const p = pl[String(pr.planting_uid ?? pr.last_planting_uid ?? '')]
      const status = p?.waits ? p.status : pr.status
      const look = status && status !== 'alive' && status !== 'planned' ? 'dead' : form[String(pr.uid)] ?? 'plant'
      return { ...x, geometry: p?.moved ? { type: 'Point', coordinates: p.moved } as Geo : x.geometry, properties: { ...pr, form: look, ...(p?.waits ? { waits: 1, label: plantName(p) } : {}) } }
    })
    // New plants of this phone that the farm doesn't have yet, sent or not: a worker's stay here while they wait
    for (const [u, p] of Object.entries(newPlants(pl)))
      spots.features.push({ type: 'Feature', geometry: { type: 'Point', coordinates: p.at }, properties: { uid: p.spot_uid, planting_uid: u, layer: 'plant_spot', status: 'alive',
        label: plantName(p), species: p.common_name, form: formOf(p.growth_form), waits: 1, isNew: 1 } })
    return { areas: add(from.areas, 'areas'), lines: add(from.lines, 'lines'), spots }
  }, [from.farm, from.pl, from.areas, from.lines, from.spots])   // eslint-disable-line react-hooks/exhaustive-deps

  // what the search box finds: Advanced searches the farm's plants; Lite the plants on its map, by name
  const hits = useMemo((): { uid: string; name: string; meta: string }[] => {
    if (!q.trim()) return []
    if (!isLite) return findPlants(q, 6).map(([u, p]) => ({ uid: u, name: plantName(p),
      meta: [p.nickname ? p.common_name : null, p.area, p.status !== 'alive' ? p.status : null].filter(Boolean).join(' · ') }))
    const w = q.trim().toLowerCase()
    return data.spots.features.filter((f) => f.properties.planting_uid && String(f.properties.label ?? '').toLowerCase().includes(w)).slice(0, 6)
      .map((f) => ({ uid: String(f.properties.planting_uid), name: String(f.properties.label), meta: '' }))
  }, [q, data, isLite])
  // What the map shows: some like only the plants, or only the pipes; kept on the phone
  const [hide, setHideRaw] = useState<Set<string>>(keptHide)
  const [showPick, setShowPick] = useState(false)
  const setHide = (n: Set<string>) => { setHideRaw(n); setSetting('map_hide_kinds', [...n].join(',')); setSetting('map_gone_asked', '1') }
  const showAll = () => setHide(new Set(hide.has(GONE) ? [GONE] : []))   // dead ones have their own tick
  const toggle = (k: string) => { const n = new Set(hide); if (n.has(k)) n.delete(k); else n.add(k); setHide(n) }
  // how many of each kind the farm has, and the kinds it has that the list doesn't name
  const counts = useMemo(() => {
    const n: Record<string, number> = {}
    for (const tbl of ['areas', 'lines', 'spots'] as const) for (const f of data[tbl].features) {
      const k = kindKey(tbl, f.properties); n[k] = (n[k] ?? 0) + 1
    }
    return n
  }, [data])
  const groups = useMemo(() => SHOW.map((g) => {
    const known = new Set(g.kinds.map(([k]) => k))
    const other = Object.keys(counts).filter((k) => k.startsWith(g.tbl + ':') && !known.has(k.slice(g.tbl.length + 1)))
      .map((k): [string, string] => [k.slice(g.tbl.length + 1), k.slice(g.tbl.length + 1).replace(/_/g, ' ')])
    return { ...g, kinds: [...g.kinds, ...other] }
  }), [counts])
  const allKeys = useMemo(() => [PLANTS, GONE, ...groups.flatMap((g) => g.kinds.map(([k]) => `${g.tbl}:${k}`))], [groups])
  const shownData = useMemo(() => {
    const keep = (fc: FC, tbl: string): FC => ({ ...fc, features: fc.features.filter((f) => !hide.has(kindKey(tbl, f.properties)) || (!!found && (f.properties.planting_uid === found || f.properties.last_planting_uid === found))) })
    return { areas: keep(data.areas, 'areas'), lines: keep(data.lines, 'lines'), spots: keep(data.spots, 'spots') }
  }, [data, hide, found])
  // Tapping kinds in the key shows only those kinds of dot (the trees and the climbers, say); tapping one again takes
  // it off; none picked shows them all (beta feedback: one at a time was too few)
  const [only, setOnlyRaw] = useState<Set<string>>(() => new Set())
  const pickKind = (k: string) => setOnlyRaw((o) => { const n = new Set(o); if (n.has(k)) n.delete(k); else n.add(k); return n })
  // a plant that waits is under its own form and under "Waiting"
  const dotKeys = (pr: Record<string, unknown>) => [pr.form ? `f:${pr.form}` : `p:${pr.layer}`, ...(pr.waits ? ['w'] : [])]
  const spotsShown: FC = useMemo(() => (only.size ? { ...shownData.spots, features: shownData.spots.features.filter((f) => dotKeys(f.properties ?? {}).some((k) => only.has(k))) } : shownData.spots), [shownData, only])

  // As text, made once: the map's library writes out whatever object it is given each time the screen draws, and here
  // that is every second (the GPS dot), every key typed and every move of the map.
  const areasText = useMemo(() => JSON.stringify(shownData.areas), [shownData])
  const linesText = useMemo(() => JSON.stringify(shownData.lines), [shownData])
  const spotsText = useMemo(() => JSON.stringify(spotsShown), [spotsShown])

  // the key at the foot of the map: only the kinds of dot this farm has, as they are shown now
  const key = useMemo(() => {
    const n: Record<string, number> = {}
    for (const f of shownData.spots.features) for (const k of dotKeys(f.properties ?? {})) n[k] = (n[k] ?? 0) + 1
    const known = new Set(POINTS.map(([k]) => `p:${k}`))
    return [['w', t('map_waits'), '#ffffff'], ...FORMS.map(([k, l, col]) => [`f:${k}`, k === 'dead' ? t('map_gone') : k === 'plant' ? l : t(`form_${k}` as Key), col]), ...POINTS.map(([k, l, col]) => [`p:${k}`, kn(k, l), col]),
      ...Object.keys(n).filter((k) => k.startsWith('p:') && !known.has(k)).map((k) => [k, k.slice(2).replace(/_/g, ' '), OTHER_POINT])]
      .filter(([k]) => n[k]) as [string, string, string][]
  }, [shownData, t])

  const bounds = useMemo(() => {
    const cs: number[][] = []
    const land = data.areas.features.filter((f) => f.properties.layer === 'land')
    for (const f of land.length ? land : data.areas.features) cs.push(...(f.geometry.coordinates[0] ?? []))
    if (!cs.length) for (const f of data.spots.features) cs.push(f.geometry.coordinates)
    if (!cs.length) return null
    const xs = cs.map((p) => p[0]), ys = cs.map((p) => p[1])
    // at least ~60 m across: one plant (or a few close together) would otherwise zoom the map in to its limit
    const mx = (Math.min(...xs) + Math.max(...xs)) / 2, my = (Math.min(...ys) + Math.max(...ys)) / 2
    const hx = Math.max((Math.max(...xs) - Math.min(...xs)) / 2, 0.0003), hy = Math.max((Math.max(...ys) - Math.min(...ys)) / 2, 0.0003)
    return [mx - hx, my - hy, mx + hx, my + hy] as [number, number, number, number]
  }, [data])

  // The first sync brings the farm while the map shows all of Karnataka: fly to it once it is there.
  const hadFarm = useRef(bounds !== null)
  useEffect(() => {
    if (bounds && !hadFarm.current) cam.current?.fitBounds(bounds, { padding: { top: 90, bottom: panelH + 40, left: 30, right: 30 }, duration: 900 })
    hadFarm.current = bounds !== null
  }, [bounds])   // eslint-disable-line react-hooks/exhaustive-deps

  const spotOf = (planting: string): [number, number] | null => {
    const f = data.spots.features.find((x) => x.properties.planting_uid === planting || x.properties.last_planting_uid === planting)
    return f ? (f.geometry.coordinates as unknown as [number, number]) : null
  }
  const fly = (planting: string) => {
    const at = spotOf(planting)
    if (at) cam.current?.flyTo({ center: at, zoom: 19.5, duration: 900 })
    else Alert.alert(t('map_no_spot'))
  }
  const goTo = (planting: string) => { Keyboard.dismiss(); setQ(''); setFound(planting); fly(planting) }   // the keyboard hid the map and the plant
  const [shown, setShown] = useState<string | undefined>()
  const [story, setStory] = useState<string | null>(null)   // "On the map": Back returns to that plant's page
  // "Move it on the map" from a plant's page: where it really stands is tapped, or is where the phone is
  const [moving, setMoving] = useState<{ uid: string; name: string; acc: number | null; how: 'gps' | 'tapped' } | null>(null)
  const endMove = () => { setMoving(null); setPickAt(null); setTool(null) }
  if (at !== shown) {
    setShown(at)
    if (plant && !tool && !form && !lite) setForm({ kind: 'plant', draft: keptDraft() ?? newDraft() })   // "Plant here" on Today
    if (show) { setFound(show); setStory(show) }      // "On the map" from a plant's story
    const p = move && !tool ? everyPlant()[move] : undefined
    if (move && p) { setFound(move); setMoving({ uid: move, name: plantName(p), acc: null, how: 'tapped' }); setPickAt(null); setTool('move') }
  }
  useEffect(() => { const u = show ?? move; if (u) fly(u) }, [show, move, at])   // eslint-disable-line react-hooks/exhaustive-deps
  // The ring and "Read its story" follow the plant last tapped, and a tap on open ground takes them away (15 Dec: a
  // plant shown by "On the map" stayed ringed whatever was tapped next).
  const dotAt = useRef(0)
  const letGo = () => { if (!tool && Date.now() - dotAt.current > 400) setFound(null) }   // the map hears a tap on a dot too
  useFocusEffect(useCallback(() => () => setStory(null), []))
  const openPlant = (e: { nativeEvent: { features: GeoJSON.Feature[] } }) => {
    if (tool) return
    dotAt.current = Date.now()
    if (lite) { const f = e.nativeEvent.features.find((x) => x.properties?.planting_uid); setFound(f ? String(f.properties!.planting_uid) : null); if (f) lite.openPlant(String(f.properties!.planting_uid)); return }
    // a point saved on this phone and not on the computer yet: no story to open, so say what it is
    const mine = e.nativeEvent.features.find((x) => x.properties?.mine)
    if (mine) {
      setFound(null)
      const pr = mine.properties ?? {}
      return Alert.alert(String(pr.name || t('map_it')), t('map_mine'))
    }
    const f = e.nativeEvent.features.find((x) => x.properties?.planting_uid || x.properties?.last_planting_uid)
    const u = f?.properties?.planting_uid || f?.properties?.last_planting_uid
    setFound(u ? String(u) : null)
    if (u) router.push({ pathname: '/plant/[uid]', params: { uid: String(u) } })
  }
  const foundFC: FC = useMemo(() => {
    const at = justAt ?? (found ? spotOf(found) : null)
    return at ? { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: at } as Geo, properties: {} }] } : empty
  }, [found, data, justAt])   // eslint-disable-line react-hooks/exhaustive-deps

  const place = useMemo(() => (lite ? farmPlace() : null), [lite, tick])   // Lite with nothing drawn yet: start at the farm's place
  const colour = (prop: string) => ['match', ['get', prop], ...Object.entries(LAYER_COLOURS).flat(), c.brand] as any

  // --- walking: a point every 2 m or more, when the GPS is good enough
  const startWalk = async () => {
    const perm = await Location.requestForegroundPermissionsAsync()
    if (!perm.granted) return Alert.alert(t('map_walk_perm'))
    setPts([]); setWorst(0); setPaused(false); setNowAcc(null); setTool('walk')
    walkSub.current = await Location.watchPositionAsync({ accuracy: Location.Accuracy.BestForNavigation, mayShowUserSettingsDialog: false, timeInterval: 1000, distanceInterval: 0 }, (p) => {
      if (pausedRef.current) return
      const acc = p.coords.accuracy ?? 99
      setNowAcc(Math.round(acc))
      if (acc > 20) return  // too rough to keep
      const pt: [number, number] = [p.coords.longitude, p.coords.latitude]
      if (Platform.OS === 'android') cam.current?.flyTo({ center: pt, duration: 600 })   // the map's own follow uses its slow engine
      setWorst((w) => Math.max(w, Math.round(acc)))
      setPts((x) => (x.length && metres(x[x.length - 1], pt) < 2 ? x : [...x, pt]))
    })
  }
  const stopWalk = () => { walkSub.current?.remove(); walkSub.current = null }
  useEffect(() => stopWalk, [])
  const drop = () => { stopWalk(); setTool(null); setPts([]); setForm(null); setNowAcc(null) }
  // a walk round the farm or a drawn line is work: leaving it asks first
  const cancel = () => {
    if (pts.length < 3) return drop()
    Alert.alert(t('leave_form_q'), undefined, [{ text: t('keep_going'), style: 'cancel' }, { text: t('leave'), style: 'destructive', onPress: drop }])
  }
  useEffect(() => (tool === 'walk' ? keepAwake() : undefined), [tool])   // a phone that sleeps in the pocket stops recording

  const drawing: FC = useMemo(() => {
    if (pts.length < 1) return empty
    const f: FC['features'] = pts.map((p) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: p }, properties: {} }))
    if (pts.length > 1) f.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: pts }, properties: {} })
    return { type: 'FeatureCollection', features: f }
  }, [pts])

  const plantHere = () => (lite ? lite.addPlant() : setForm({ kind: 'plant', draft: keptDraft() ?? newDraft() }))
  const pickSpot = (d: PlantDraft) => { setPickDraft(d); setPickAt(d.at ? [d.at.lon, d.at.lat] : null); setForm(null); setTool('pick') }
  const backToForm = (at: [number, number] | null) => {
    if (!pickDraft) return
    setForm({ kind: 'plant', draft: at ? { ...pickDraft, where: 'map', at: { lon: at[0], lat: at[1], acc: null } } : pickDraft })
    setTool(null); setPickDraft(null); setPickAt(null)
  }
  // where each living plant stands, for the trees a new climber can go up
  const where = useMemo(() => {
    const w: Record<string, [number, number]> = {}
    for (const f of data.spots.features) { const u = f.properties.planting_uid; if (typeof u === 'string' && !f.properties.isNew) w[u] = f.geometry.coordinates as [number, number] }
    return w
  }, [data])
  const moveHere = async () => {
    setBusy(t('map_finding_you'))
    const f = await steadyFix(5, { onWait: (n) => setBusy(t('map_waiting', { s: n })), onBetter: (m) => setBusy(t('gps_better', { m: u.acc(m) })) })
    setBusy('')
    if (!f) { const [t, why] = await noFixWhy(); return Alert.alert(t, why) }
    setPickAt([f.lon, f.lat]); setMoving((m) => m && { ...m, acc: f.acc, how: 'gps' })
    cam.current?.flyTo({ center: [f.lon, f.lat], zoom: 19.5, duration: 700 })
  }
  const saveMove = () => {
    if (!moving || !pickAt) return
    const was = spotOf(moving.uid)
    if (!was || metres(was, pickAt) >= 0.5) movePlant(moving.uid, moving.name, { lon: pickAt[0], lat: pickAt[1], accuracy_m: moving.acc, how: moving.how })
    endMove(); saved(moving.name, pickAt)
  }
  const pointHere = async () => {
    setBusy(t('map_finding_you'))
    const f = await steadyFix(4, { onWait: (n) => setBusy(t('map_waiting', { s: n })), onBetter: (m) => setBusy(t('gps_better', { m: u.acc(m) })) })
    setBusy('')
    if (!f) { const [t, why] = await noFixWhy(); return Alert.alert(t, why) }
    setForm({ kind: 'point', fix: f })
  }

  useBack(tool === 'move' ? endMove : tool === 'pick' ? () => backToForm(null) : tool ? cancel : story && story === found && !tool ? () => { setStory(null); router.push({ pathname: '/plant/[uid]', params: { uid: story } }) } : undefined, !!tool)
  const saved = (what?: string, at?: [number, number]) => {
    setForm(null); setTool(null); setPts([]); stopWalk(); setFound(null); setTick((n) => n + 1); onSaved()
    setNote(t(lite ? 'map_saved' : 'map_saved_sync', { what: what || t('map_it') }))
    if (at) { setJustAt(at); cam.current?.flyTo({ center: at, duration: 700 }) }
  }

  return (
    <View style={{ flex: 1 }}>
      <Map style={{ flex: 1 }} mapStyle={STYLE} compass scaleBar={false} attribution logo={false}
        compassPosition={{ top: 72, right: 14 }} attributionPosition={{ bottom: panelH + 20, left: 12 }}
        onRegionIsChanging={u.unit === 'ft' ? look : undefined} onRegionDidChange={look}
        onPress={(e) => {
          letGo()
          if (tool === 'tap') setPts((x) => [...x, e.nativeEvent.lngLat as [number, number]])
          if (tool === 'pick' || tool === 'move') setPickAt(e.nativeEvent.lngLat as [number, number])
          if (tool === 'move') setMoving((m) => m && { ...m, acc: null, how: 'tapped' })
        }}>
        <Camera ref={cam} initialViewState={bounds ? { bounds, padding: { top: 60, bottom: 220, left: 30, right: 30 } } : place ? { center: [place.lon, place.lat], zoom: 17 } : farmCurrency() === 'INR' ? { center: [76.5, 12.5], zoom: 6 } : { center: [10, 20], zoom: 1 }}
          trackUserLocation={tool === 'walk' && Platform.OS === 'ios' ? 'course' : undefined} />
        <GeoJSONSource id="areas" data={areasText}>
          <Layer id="areas-fill" type="fill" paint={{ 'fill-color': colour('layer'), 'fill-opacity': ['match', ['get', 'layer'], 'land', 0.08, 'irrigation_zone', 0.06, 0.28] }} />
          {/* irrigation zones as on the desktop: a faint wash and a thin dashed edge, no name, so they don't look like plots */}
          <Layer id="areas-edge" type="line" filter={['!=', ['get', 'layer'], 'irrigation_zone']} paint={{ 'line-color': colour('layer'), 'line-width': ['case', ['==', ['get', 'layer'], 'land'], 3, 1.5] }} />
          <Layer id="zones-edge" type="line" filter={['==', ['get', 'layer'], 'irrigation_zone']} paint={{ 'line-color': '#2878b5', 'line-width': 1.2, 'line-dasharray': [1, 1.5] }} />
          <Layer id="areas-name" type="symbol" minzoom={16} filter={['!=', ['get', 'layer'], 'irrigation_zone']} layout={{ 'text-field': ['coalesce', ['get', 'name'], ''], 'text-size': 12, 'text-font': ['Noto Sans Regular'] }} paint={{ 'text-color': '#14281c', 'text-halo-color': '#fbf7ee', 'text-halo-width': 1.5 }} />
        </GeoJSONSource>
        <GeoJSONSource id="lines" data={linesText}>
          <Layer id="lines-line" type="line" paint={{ 'line-color': colour('layer'), 'line-width': 2.5 }} />
        </GeoJSONSource>
        <GeoJSONSource id="spots" data={spotsText} onPress={tool === 'pick' || tool === 'move' ? undefined : openPlant} hitbox={{ top: 14, bottom: 14, left: 14, right: 14 }}>
          {/* a plant that waits has an orange ring; a new one is white inside, as the farm doesn't have it yet */}
          <Layer id="spots-dot" type="circle" layout={{ 'circle-sort-key': ['coalesce', ['get', 'waits'], 0] }} paint={{
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, ['case', ['has', 'waits'], 4, 2.5], 19, ['case', ['has', 'waits'], 8, 7]],
            'circle-color': ['case', ['has', 'isNew'], '#ffffff', ['has', 'form'], ['match', ['get', 'form'], ...FORMS.flatMap(([k, , col]) => [k, col]), '#52796f'],
              ['match', ['get', 'layer'], ...POINTS.flatMap(([k, , col]) => [k, col]), OTHER_POINT]] as any,
            'circle-stroke-color': ['case', ['has', 'waits'], WAITS, ['==', ['get', 'mine'], 1], '#f4a261', '#ffffff'], 'circle-stroke-width': ['case', ['has', 'waits'], 3.5, ['==', ['get', 'mine'], 1], 2.5, 1] }} />
          {/* names close up: a plant "Teak #3", a point its own name (beta feedback) */}
          <Layer id="spots-name" type="symbol" minzoom={17} layout={{ 'text-field': ['coalesce', ['get', 'label'], ['get', 'name'], ''], 'text-size': 12, 'text-font': ['Noto Sans Regular'],
            'text-offset': [0, 1.1], 'text-anchor': 'top', 'text-optional': true }} paint={{ 'text-color': '#14281c', 'text-halo-color': '#fbf7ee', 'text-halo-width': 1.5 }} />
        </GeoJSONSource>
        <GeoJSONSource id="found" data={foundFC as any}>
          <Layer id="found-ring" type="circle" paint={{ 'circle-radius': 16, 'circle-color': 'rgba(244,162,97,0.18)', 'circle-stroke-color': '#f4a261', 'circle-stroke-width': 3 }} />
        </GeoJSONSource>
        <GeoJSONSource id="drawing" data={drawing as any}>
          <Layer id="drawing-line" type="line" paint={{ 'line-color': '#f4a261', 'line-width': 3, 'line-dasharray': [2, 1] }} />
          <Layer id="drawing-pts" type="circle" filter={['==', ['geometry-type'], 'Point']} paint={{ 'circle-radius': 4, 'circle-color': '#f4a261', 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5 }} />
        </GeoJSONSource>
        {(tool === 'pick' || tool === 'move') && pickAt && (
          <GeoJSONSource id="pick" data={{ type: 'Feature', geometry: { type: 'Point', coordinates: pickAt }, properties: {} } as any}>
            <Layer id="pick-ring" type="circle" paint={{ 'circle-radius': 14, 'circle-color': 'rgba(45,106,79,0.2)', 'circle-stroke-color': '#2d6a4f', 'circle-stroke-width': 2 }} />
            <Layer id="pick-dot" type="circle" paint={{ 'circle-radius': 6, 'circle-color': '#2d6a4f', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 }} />
          </GeoJSONSource>
        )}
        {placeAt && (
          <GeoJSONSource id="place" data={{ type: 'Feature', geometry: { type: 'Point', coordinates: placeAt }, properties: {} } as any}>
            <Layer id="place-pin" type="circle" paint={{ 'circle-radius': 9, 'circle-color': '#c0392b', 'circle-stroke-color': '#fff', 'circle-stroke-width': 3 }} />
          </GeoJSONSource>
        )}
        {Platform.OS === 'ios' && <NativeUserLocation mode="heading" />}
        {Platform.OS === 'android' && meFC && me && (
          <GeoJSONSource id="me" data={meFC as any}>
            <Layer id="me-acc" type="circle" paint={{ 'circle-radius': metresToPx(me.acc, me.lat) as any, 'circle-color': 'rgba(66,133,244,0.14)', 'circle-stroke-color': 'rgba(66,133,244,0.35)', 'circle-stroke-width': 1, 'circle-pitch-alignment': 'map' }} />
            <Layer id="me-dot" type="circle" paint={{ 'circle-radius': 8, 'circle-color': '#4285f4', 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 3 }} />
          </GeoJSONSource>
        )}
      </Map>

      {bar && (
        <View pointerEvents="none" style={{ position: 'absolute', top: 76, left: 16 }}>
          <Text style={s.barText}>{bar.label}</Text>
          <View style={{ width: bar.px, height: 5, borderWidth: 1.5, borderTopWidth: 0, borderColor: '#14281c' }} />
        </View>
      )}
      <View style={s.top} pointerEvents="box-none">
      {!tool && (
        <View style={s.search}>
          <TextInput value={q} onChangeText={typing} placeholder={t(bounds ? 'map_find' : 'map_find_town')} placeholderTextColor={c.faint}
            style={s.searchInput} clearButtonMode="while-editing" returnKeyType="search" accessibilityLabel={t('map_find')}
            onSubmitEditing={() => (hits.length ? goTo(hits[0].uid) : findPlaces())} />
          {hits.map((h) => (
            <Pressable key={h.uid} onPress={() => goTo(h.uid)} style={({ pressed }) => [s.hit, pressed && { backgroundColor: c.wash }]}>
              <Text style={s.hitName} numberOfLines={1}>{h.name}</Text>
              {h.meta !== '' && <Text style={s.hitMeta} numberOfLines={1}>{h.meta}</Text>}
            </Pressable>
          ))}
          {bounds && q.trim() !== '' && hits.length === 0 && !places && <Text style={[s.hitMeta, { padding: 10 }]}>{t('map_no_plant')}</Text>}
          {q.trim().length >= 2 && !places && (
            <Pressable onPress={findPlaces} disabled={placeBusy} accessibilityRole="button" style={({ pressed }) => [s.hit, pressed && { backgroundColor: c.wash }]}>
              <Text style={[s.hitName, { color: c.brand }]} numberOfLines={1}>{placeBusy ? t('map_finding') : t('map_search_places', { q: q.trim() })}</Text>
              <Text style={s.hitMeta} numberOfLines={1}>{t('map_places_hint')}</Text>
            </Pressable>
          )}
          {places?.map((p, i) => (
            <Pressable key={i} onPress={() => goPlace(p)} style={({ pressed }) => [s.hit, pressed && { backgroundColor: c.wash }]}>
              <Text style={s.hitName} numberOfLines={1}>{p.name.split(',')[0]}</Text>
              <Text style={s.hitMeta} numberOfLines={1}>{p.name.split(',').slice(1).join(',').trim()}</Text>
            </Pressable>
          ))}
          {places && !places.length && <Text style={[s.hitMeta, { padding: 10 }]}>{t('map_no_place')}</Text>}
          {placeErr !== '' && <Text style={[s.hitMeta, { padding: 10 }]}>{placeErr}</Text>}
          {places && <Text style={[s.hitMeta, { paddingHorizontal: 10, paddingBottom: 6, fontSize: 11 }]}>{t('map_places_sent')}</Text>}
        </View>
      )}
      {note !== '' && (
        <Pressable onPress={() => setNote('')} style={s.note} accessibilityRole="alert" accessibilityLiveRegion="polite">
          <Text style={s.noteText}>{note}</Text>
        </Pressable>
      )}
      {found && !tool && (
        <Pressable style={s.foundBtn} onPress={() => (lite ? lite.openPlant(found) : router.push({ pathname: '/plant/[uid]', params: { uid: found } }))} accessibilityRole="button">
          <Text style={s.foundText}>{t('map_read_story')}</Text>
        </Pressable>
      )}
      {!bounds && !tool && !q && <View style={s.banner}><Text style={s.bannerText}>{t(lite || (farmMap('areas') && !st.syncing) ? 'map_draw_first' : st.syncing ? 'map_getting' : 'map_sync_first')}</Text></View>}
      </View>

      {bounds && (
        <Pressable onPress={() => cam.current?.fitBounds(bounds, { padding: { top: 90, bottom: panelH + 40, left: 30, right: 30 }, duration: 900 })}
          accessibilityRole="button" accessibilityLabel={t('map_whole')}
          style={({ pressed }) => [s.meBtn, { bottom: panelH + 82, opacity: pressed ? 0.6 : 1 }]}>
          <Text style={s.farmIcon}>⌂</Text>
        </Pressable>
      )}
      <Pressable onPress={() => setShowPick((v) => !v)} accessibilityRole="button" accessibilityLabel={t('map_choose')}
        style={({ pressed }) => [s.meBtn, { bottom: panelH + (bounds ? 142 : 82), opacity: pressed ? 0.6 : 1 }, [...hide].some((k) => k !== GONE) && { borderWidth: 2, borderColor: c.brand }]}>
        <Text style={s.farmIcon}>☰</Text>
      </Pressable>
      {showPick && (
        <View style={[s.search, { position: 'absolute', right: 70, bottom: panelH + 22, padding: 10, width: 250, maxHeight: 460 }]}>
          {/* Done at the top right, where it is seen (beta feedback: at the foot it was missed) */}
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingBottom: 4 }}>
            <Text style={[s.hitName, { fontSize: 15 }]}>{t('map_show')}</Text>
            <Pressable onPress={() => setShowPick(false)} hitSlop={10} accessibilityRole="button"
              style={({ pressed }) => ({ backgroundColor: c.brand, borderRadius: 999, paddingHorizontal: 14, paddingVertical: 6, opacity: pressed ? 0.7 : 1 })}>
              <Text style={{ color: c.onBrand, fontSize: 14, fontWeight: '700' }}>{t('map_done')}</Text></Pressable>
          </View>
          <ScrollView keyboardShouldPersistTaps="handled" style={{ flexGrow: 0 }} contentContainerStyle={{ paddingBottom: 4 }}>
            <ShowTick c={c} on={!hide.has(PLANTS)} label={t('map_plants')} n={counts[PLANTS] ?? 0} onPress={() => toggle(PLANTS)} />
            <ShowTick c={c} on={!hide.has(GONE)} label={t('map_dead')} n={counts[GONE] ?? 0} onPress={() => toggle(GONE)} />
            {groups.map((g) => {
              const keys = g.kinds.map(([k]) => `${g.tbl}:${k}`)
              return (
                <View key={g.tbl} style={{ paddingTop: 6 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Text style={{ color: c.muted, fontSize: 13, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6 }}>{t(`map_${g.tbl === 'spots' ? 'points' : g.tbl}` as Key)}</Text>
                    <View style={{ flexDirection: 'row', gap: 12 }}>
                      <Pressable hitSlop={6} onPress={() => { const n = new Set(hide); keys.forEach((k) => n.delete(k)); setHide(n) }}><Text style={{ color: c.brand, fontSize: 13 }}>{t('map_all')}</Text></Pressable>
                      <Pressable hitSlop={6} onPress={() => { const n = new Set(hide); keys.forEach((k) => n.add(k)); setHide(n) }}><Text style={{ color: c.brand, fontSize: 13 }}>{t('map_none')}</Text></Pressable>
                    </View>
                  </View>
                  {g.kinds.map(([k, label]) => {
                    const key = `${g.tbl}:${k}`
                    return <ShowTick key={key} c={c} on={!hide.has(key)} label={kn(k, label)} n={counts[key] ?? 0} onPress={() => toggle(key)} />
                  })}
                </View>)
            })}
          </ScrollView>
          <View style={{ flexDirection: 'row', gap: 14, paddingTop: 8 }}>
            <Pressable onPress={() => setHide(new Set(allKeys.filter((k) => k !== PLANTS)))} accessibilityRole="button">
              <Text style={{ color: c.brand, fontSize: 14 }}>{t('map_only_plants')}</Text></Pressable>
            <Pressable onPress={showAll} accessibilityRole="button">
              <Text style={{ color: c.brand, fontSize: 14 }}>{t('map_show_all')}</Text></Pressable>
          </View>
        </View>
      )}
      {key.length > 0 && !tool && !showPick && (
        <ScrollView keyboardShouldPersistTaps="handled" horizontal showsHorizontalScrollIndicator={false} accessibilityLabel="Key to the map's dots"
          style={{ position: 'absolute', left: 48, right: 72, bottom: panelH + 18, maxHeight: 34 }}
          contentContainerStyle={{ gap: 6, paddingRight: 6, alignItems: 'center' }}>
          {key.map(([k, label, col]) => (
            <Pressable key={k} onPress={() => pickKind(k)} accessibilityRole="checkbox" accessibilityState={{ checked: only.has(k) }} accessibilityLabel={label}
              style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', gap: 5, backgroundColor: only.has(k) ? c.brand : c.card, borderRadius: 999, paddingHorizontal: 11, paddingVertical: 7,
                elevation: 2, shadowColor: '#000', shadowOpacity: 0.12, shadowRadius: 4, opacity: pressed ? 0.7 : only.size && !only.has(k) ? 0.55 : 1 }]}>
              <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: col, borderWidth: k === 'w' ? 2.5 : 1, borderColor: k === 'w' ? WAITS : '#ffffff' }} />
              <Text style={{ color: only.has(k) ? c.onBrand : c.ink, fontSize: 12, fontWeight: only.has(k) ? '700' : '400' }}>{only.has(k) ? '✓ ' : ''}{label}</Text>
            </Pressable>))}
          {only.size > 0 && (
            <Pressable onPress={() => setOnlyRaw(new Set())} accessibilityRole="button"
              style={({ pressed }) => ({ backgroundColor: c.card, borderRadius: 999, paddingHorizontal: 11, paddingVertical: 7, elevation: 2, opacity: pressed ? 0.7 : 1 })}>
              <Text style={{ color: c.brand, fontSize: 12, fontWeight: '700' }}>✕ {t('map_show_all')}</Text>
            </Pressable>)}
        </ScrollView>
      )}
      <Pressable onPress={showMe} disabled={finding} accessibilityRole="button" accessibilityLabel={t('map_me')}
        style={({ pressed }) => [s.meBtn, { bottom: panelH + 22, opacity: pressed || finding ? 0.6 : 1 }]}>
        <Text style={s.meIcon}>{finding ? '…' : '◎'}</Text>
      </Pressable>

      <View style={s.panel} onLayout={(e) => setPanelH(Math.round(e.nativeEvent.layout.height))}>
        {busy ? <Text style={s.busy}>{busy}</Text> : tool === 'pick' ? (
          <>
            <Text style={s.panelTitle}>{t('map_pick_title')}</Text>
            <Text style={s.panelSub}>{t(pickAt ? 'map_pick_again' : 'map_pick_hint')}</Text>
            <View style={s.row}>
              <Btn c={c} ghost label={t('map_back')} onPress={() => backToForm(null)} />
              <Btn c={c} label={t('map_use_spot')} disabled={!pickAt} onPress={() => backToForm(pickAt)} />
            </View>
          </>
        ) : tool === 'move' && moving ? (
          <>
            <Text style={s.panelTitle}>{t('map_move_title', { what: moving.name })}</Text>
            <Text style={s.panelSub}>{pickAt && moving.acc != null ? t('map_move_gps', { m: u.acc(moving.acc) }) : t(pickAt ? 'map_pick_again' : 'map_move_hint')}</Text>
            <View style={s.row}><Btn c={c} ghost label={`📡 ${t('map_move_here')}`} onPress={moveHere} /></View>
            <View style={s.row}>
              <Btn c={c} ghost label={t('cancel')} onPress={endMove} />
              <Btn c={c} label={t('map_move_save')} disabled={!pickAt} onPress={saveMove} />
            </View>
          </>
        ) : tool ? (
          <>
            <Text style={s.panelTitle}>{tool === 'walk' ? t(paused ? 'map_paused' : 'map_walking') : t('map_tapping')}</Text>
            <Text style={s.panelSub}>{t('map_n_points', { n: pts.length })}{pts.length > 1 ? t('map_long', { len: sizeOf(pts, false, u) }) : ''}{pts.length > 2 ? t('map_as_area', { a: sizeOf(pts, true, u, t('map_acres')) }) : ''}{tool === 'walk' && worst ? ` · GPS ±${u.acc(worst)}` : ''}</Text>
            {tool === 'walk' && !paused && <Text style={s.panelSub}>{nowAcc != null && nowAcc > 20 ? t('map_walk_wait', { m: u.acc(nowAcc) }) : !pts.length ? t('map_finding_you') : t('map_walk_screen')}</Text>}
            <View style={s.row}>
              {tool === 'walk' && <Btn c={c} ghost label={t(paused ? 'map_go_on' : 'map_pause')} onPress={() => setPaused(!paused)} />}
              <Btn c={c} ghost label={t('map_undo')} disabled={!pts.length} onPress={() => setPts((x) => x.slice(0, -1))} />
              <Btn c={c} ghost label={t('cancel')} onPress={cancel} />
              <Btn c={c} label={t('map_finish')} disabled={pts.length < 2} onPress={() => { setPaused(true); setForm({ kind: 'finish' }) }} />
            </View>
          </>
        ) : (
          <View style={s.grid}>
            <Action c={c} main icon="🌱" label={t('map_plant_here')} onPress={plantHere} />
            <Action c={c} icon="📍" label={t('map_point')} onPress={pointHere} />
            <Action c={c} icon="🚶" label={t('map_walk')} onPress={startWalk} />
            <Action c={c} icon="👆" label={t('map_tap')} onPress={() => { setPts([]); setTool('tap') }} />
          </View>
        )}
      </View>

      <Modal visible={!!form} transparent animationType="slide" onRequestClose={() => (form?.kind === 'plant' && leaveRef.current ? leaveRef.current() : setForm(null))}>
        <View style={[s.scrim, { paddingBottom: kbH }]}>
          <View style={s.sheet}>
            <DoneBar />
            {form?.kind === 'plant' && form.draft && <PlantForm c={c} draft={form.draft} where={where} leaveRef={leaveRef} onCancel={() => setForm(null)} onSave={saved} onPick={pickSpot} />}
            {form?.kind === 'point' && form.fix && <ShapeForm c={c} lite={!!lite} tbl="spots" geometry={{ type: 'Point', coordinates: [form.fix.lon, form.fix.lat] }} acc={form.fix.acc} how="gps" onCancel={() => setForm(null)} onSave={saved} />}
            {form?.kind === 'finish' && <ShapeForm c={c} lite={!!lite} tbl={pts.length > 2 ? 'areas' : 'lines'} canSwitch={pts.length > 2} pts={pts} acc={worst || null} how={tool === 'walk' ? 'walked' : 'tapped'} onCancel={() => setForm(null)} onSave={saved} />}
          </View>
        </View>
      </Modal>
    </View>
  )
}

function Action({ c, icon, label, onPress, main }: { c: Palette; icon: string; label: string; onPress: () => void; main?: boolean }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={label}
      style={({ pressed }) => [{ flex: 1, alignItems: 'center', gap: 2, paddingVertical: 8, borderRadius: 12, backgroundColor: main ? c.brand : 'transparent',
        transform: [{ scale: pressed ? 0.95 : 1 }] }, pressed && !main && { backgroundColor: c.wash }]}>
      <Text style={{ fontSize: 18 }}>{icon}</Text>
      <Text numberOfLines={1} style={{ color: main ? c.onBrand : c.ink, fontSize: 12.5, fontWeight: '600' }}>{label}</Text>
    </Pressable>
  )
}

function ShapeForm({ c, lite, tbl: start, canSwitch, pts, geometry, acc, how, onSave, onCancel }: {
  c: Palette; lite: boolean; tbl: 'areas' | 'lines' | 'spots'; canSwitch?: boolean; pts?: [number, number][]; geometry?: Geo; acc: number | null; how: string; onSave: (what: string, at?: [number, number]) => void; onCancel: () => void
}) {
  const kb = useKeyboardScroll()
  const t = useT()
  const u = useLength()
  const kn = (layer: string, en: string) => { const k = `kind_${layer}`; const v = t(k as Key); return v === k ? en : v }
  const [tbl, setTbl] = useState(start)
  const [layer, setLayer] = useState<string>(KINDS[start][0][0])
  const [name, setName] = useState('')
  const [notes, setNotes] = useState('')
  const save = () => {
    const g: Geo = geometry ?? (tbl === 'areas' ? { type: 'Polygon', coordinates: [[...pts!, pts![0]]] } : { type: 'LineString', coordinates: pts })
    const x = { tbl, layer, name: name.trim() || null, notes: notes.trim() || null, geometry: g, how, accuracy_m: acc }
    if (lite) liteShape(x)   // Lite: into the phone's own farm file, which a paired computer takes at sync
    else saveShape({ uid: uid(), ...x })
    const en = (KINDS[tbl] as readonly (readonly [string, string])[]).find(([v]) => v === layer)?.[1]
    const kind = en ? kn(layer, en) : t('map_it')
    onSave(name.trim() || kind, g.type === 'Point' ? (g.coordinates as [number, number]) : undefined)
  }
  return (
    <View style={{ flexShrink: 1 }}>
    <ScrollView {...kb.scroll} style={{ flexShrink: 1 }} contentContainerStyle={{ gap: 12, paddingBottom: 12 }} keyboardShouldPersistTaps="handled">
      <Text style={{ fontFamily: TITLE, fontSize: 24, color: c.ink }}>{t(tbl === 'spots' ? 'map_what_here' : tbl === 'areas' ? 'map_save_area' : 'map_save_line')}</Text>
      {pts && <Text style={{ color: c.muted }}>{sizeOf(pts, tbl === 'areas', u, t('map_acres'))}{acc ? ` · GPS ±${u.acc(acc)}` : ''}</Text>}
      {canSwitch && (
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {(['areas', 'lines'] as const).map((w) => <Chip key={w} c={c} on={tbl === w} label={t(w === 'areas' ? 'map_area_closed' : 'map_line_open')} onPress={() => { setTbl(w); setLayer(KINDS[w][0][0]) }} />)}
        </View>)}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {KINDS[tbl].map(([v, l]) => <Chip key={v} c={c} on={layer === v} label={kn(v, l)} onPress={() => setLayer(v)} />)}
      </View>
      <Field c={c} label={t('map_name_opt')} value={name} onChangeText={setName} placeholder={t(tbl === 'areas' ? 'map_ph_area' : tbl === 'lines' ? 'map_ph_line' : 'map_ph_spot')} onFocus={kb.focus} />
      <Field c={c} label={t('map_note')} value={notes} onChangeText={setNotes} multiline onFocus={kb.focus} />
    </ScrollView>
      <View style={{ flexDirection: 'row', gap: 10 }}><Btn c={c} ghost label={t('map_back')} onPress={onCancel} /><Btn c={c} label={t('save')} onPress={save} /></View>
    </View>
  )
}

const styles = (c: Palette) => StyleSheet.create({
  meBtn: { position: 'absolute', right: 14, width: 48, height: 48, borderRadius: 24, backgroundColor: c.card, alignItems: 'center', justifyContent: 'center', shadowColor: '#000', shadowOpacity: 0.22, shadowRadius: 10, elevation: 5 },
  barText: { color: '#14281c', fontSize: 11, fontWeight: '600', textShadowColor: '#fbf7ee', textShadowRadius: 3 },
  farmIcon: { fontSize: 26, lineHeight: 30, color: '#2d6a4f', fontWeight: '700' },
  meIcon: { fontSize: 26, lineHeight: 30, color: '#1f7fc4', fontWeight: '700' },
  panel: { position: 'absolute', left: 10, right: 10, bottom: 10, backgroundColor: c.card, borderRadius: 18, padding: 8, gap: 8, shadowColor: '#000', shadowOpacity: 0.25, shadowRadius: 16, elevation: 6 },
  grid: { flexDirection: 'row', gap: 6 },
  note: { backgroundColor: c.brand, borderRadius: 14, paddingVertical: 10, paddingHorizontal: 14, elevation: 5, shadowColor: '#000', shadowOpacity: 0.2, shadowRadius: 8 },
  noteText: { color: c.onBrand, fontSize: 14.5, fontWeight: '600' },
  row: { flexDirection: 'row', gap: 8 },
  panelTitle: { color: c.ink, fontSize: 17, fontWeight: '600' },
  panelSub: { color: c.muted, fontSize: 13 },
  busy: { color: c.ink, fontSize: 16, textAlign: 'center', paddingVertical: 18 },
  top: { position: 'absolute', top: 8, left: 12, right: 12, gap: 8 },
  search: { backgroundColor: c.card, borderRadius: 14, padding: 3, shadowColor: '#000', shadowOpacity: 0.18, shadowRadius: 10, elevation: 4 },
  searchInput: { fontSize: 15, color: c.ink, paddingHorizontal: 10, paddingVertical: 7 },
  hit: { paddingHorizontal: 10, paddingVertical: 9, borderRadius: 10, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.line },
  hitName: { fontSize: 16, color: c.ink, fontWeight: '600' },
  hitMeta: { fontSize: 13, color: c.muted },
  foundBtn: { alignSelf: 'center', backgroundColor: '#f4a261', borderRadius: 999, paddingHorizontal: 16, paddingVertical: 9 },
  foundText: { color: '#3b1d08', fontWeight: '700', fontSize: 15 },
  banner: { backgroundColor: c.card, borderRadius: 14, padding: 12 },
  bannerText: { color: c.ink, fontSize: 14 },
  scrim: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.35)' },
  sheet: { backgroundColor: c.card, borderTopLeftRadius: 24, borderTopRightRadius: 24, padding: 20, paddingBottom: 36, maxHeight: '88%' },
})


/** One kind in "Show on the map": a tick, its name and how many the farm has (none: greyed, still there to tick). */
function ShowTick({ c, on, label, n, onPress }: { c: Palette; on: boolean; label: string; n: number; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="switch" accessibilityState={{ checked: on }} accessibilityLabel={`${label}, ${n}`}
      style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 5 }, pressed && { opacity: 0.6 }]}>
      <View style={{ width: 20, height: 20, borderRadius: 6, borderWidth: 2, borderColor: c.brand, backgroundColor: on ? c.brand : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
        {on && <Text style={{ color: c.onBrand, fontSize: 13, fontWeight: '700' }}>✓</Text>}
      </View>
      <Text style={{ color: n ? c.ink : c.muted, fontSize: 15, flex: 1 }}>{label}</Text>
      <Text style={{ color: c.muted, fontSize: 13, fontVariant: ['tabular-nums'] }}>{n}</Text>
    </Pressable>
  )
}
