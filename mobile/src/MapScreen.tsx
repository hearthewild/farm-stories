// The phone's farm map: where you are, the farm's areas, lines and plants (kept from the last sync, so it works
// offline), and the tools for the field:
//   Plant here  - a new plant at your feet (GPS averaged for a few seconds)
//   Add a point - a tank, borewell, hive, gate…
//   Walk        - record a fence, path or an area's edge by walking it
//   Tap points  - draw a line or an area by tapping the map
// Everything is saved on the phone at once and goes to the computer with the next sync.
// Tap a plant to read its story; search finds one by name or number and shows it.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Keyboard, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import * as Location from 'expo-location'
import { router, useLocalSearchParams } from 'expo-router'
import { findPlants, plantName } from './lib/story'
import { searchPlaces, type Place } from './lib/places'
import { Camera, GeoJSONSource, Layer, Map, NativeUserLocation, type CameraRef } from '@maplibre/maplibre-react-native'
import { farmMap, localPlants, localShapes, saveShape, savePlant, uid, type Geo } from './db'
import { LAYER_COLOURS, TITLE, usePalette, type Palette } from './theme'
import { useKeyboardHeight, useKeyboardScroll } from './ui/keyboard'
import { useRefresh } from './lib/live'
import { recent, useFix } from './lib/fix'

const STYLE = 'https://tiles.openfreemap.org/styles/liberty'
type FC = { type: 'FeatureCollection'; features: { type: 'Feature'; geometry: Geo; properties: Record<string, unknown> }[] }
type Fix = { lon: number; lat: number; acc: number }
type Tool = null | 'walk' | 'tap'

const KINDS = {
  areas: [['plot', 'Plot'], ['grove', 'Grove'], ['bed', 'Bed'], ['land', 'Farm boundary'], ['water', 'Pond or water'], ['building', 'Building'], ['compost', 'Compost place'], ['nursery', 'Nursery'], ['wild', 'Left wild']],
  lines: [['fence', 'Fence'], ['path', 'Path'], ['irrigation_line', 'Pipe'], ['swale', 'Swale or trench'], ['hedge', 'Hedge'], ['stream', 'Stream']],
  spots: [['tank', 'Tank'], ['borewell', 'Borewell or well'], ['valve', 'Valve'], ['hive', 'Bee hive'], ['gate', 'Gate'], ['marker', 'Marker or stone'], ['sensor', 'Sensor'], ['nest', 'Nest'], ['other', 'Something else']],
} as const

const empty: FC = { type: 'FeatureCollection', features: [] }
const dayOf = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const today = () => dayOf(new Date())   // the phone's own day, not UTC's (before 5:30 in India that is still yesterday)
const shiftDay = (day: string, n: number) => { const d = new Date(`${day}T12:00:00`); d.setDate(d.getDate() + n); return dayOf(d) }
const sayDay = (day: string) => new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })

/** Map pixels for so many metres at a latitude, at every zoom (MapLibre's 512-pixel tiles). */
const metresToPx = (m: number, lat: number) => {
  const at0 = m / (78271.517 * Math.cos((lat * Math.PI) / 180))
  return ['interpolate', ['exponential', 2], ['zoom'], 0, at0, 24, at0 * 2 ** 24]
}

function metres(a: [number, number], b: [number, number]): number {
  const kx = 111320 * Math.cos((a[1] * Math.PI) / 180)
  return Math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * 110540)
}

function sizeOf(pts: [number, number][], area: boolean): string {
  if (pts.length < 2) return ''
  if (!area) {
    let m = 0
    for (let i = 1; i < pts.length; i++) m += metres(pts[i - 1], pts[i])
    return `${Math.round(m)} m`
  }
  if (pts.length < 3) return ''
  const lat0 = pts.reduce((s, p) => s + p[1], 0) / pts.length
  const kx = 111320 * Math.cos((lat0 * Math.PI) / 180), ky = 110540
  let a = 0
  pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length]; a += p[0] * kx * q[1] * ky - q[0] * kx * p[1] * ky })
  const m2 = Math.abs(a) / 2
  return m2 > 4000 ? `${(m2 / 4046.86).toFixed(2)} acres (${Math.round(m2)} m²)` : `${Math.round(m2)} m²`
}

/** A few seconds of GPS, keeping the best fixes: steadier than one reading under trees. */
async function steadyFix(seconds = 5): Promise<Fix | null> {
  const perm = await Location.requestForegroundPermissionsAsync()
  if (!perm.granted) return null
  const fixes: Fix[] = []
  const sub = await Location.watchPositionAsync({ accuracy: Location.Accuracy.BestForNavigation, mayShowUserSettingsDialog: false, timeInterval: 500, distanceInterval: 0 },
    (p) => fixes.push({ lon: p.coords.longitude, lat: p.coords.latitude, acc: p.coords.accuracy ?? 99 }))
  await new Promise((r) => setTimeout(r, seconds * 1000))
  sub.remove()
  if (!fixes.length) return null
  const best = [...fixes].sort((a, b) => a.acc - b.acc).slice(0, Math.max(1, Math.ceil(fixes.length / 2)))
  return { lon: best.reduce((s, f) => s + f.lon, 0) / best.length, lat: best.reduce((s, f) => s + f.lat, 0) / best.length, acc: Math.round(best[best.length - 1].acc) }
}

export function MapScreen({ onSaved }: { onSaved: () => void }) {
  const c = usePalette()
  const kbH = useKeyboardHeight()   // the sheet's form sits above the keyboard (see ui/keyboard.ts)
  const s = useMemo(() => styles(c), [c])
  const cam = useRef<CameraRef>(null)
  const [panelH, setPanelH] = useState(180)   // the action panel's height: the map's own buttons sit just above it
  const [finding, setFinding] = useState(false)
  /** Fly the map to where the phone is (the blue GPS dot). */
  const showMe = async () => {
    setFinding(true)
    try {
      const perm = await Location.requestForegroundPermissionsAsync()
      if (perm.status !== 'granted') return Alert.alert('Location is off for Farm Stories', 'Turn it on in Settings › Farm Stories › Location to see where you are on the map.')
      setGpsOn((n) => n + 1)
      const m = me
      if (m && recent(m, 10000)) return cam.current?.flyTo({ center: [m.lon, m.lat], zoom: 19, duration: 900 })
      const p = (await Location.getLastKnownPositionAsync({ maxAge: 15000 })) ?? (await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High, mayShowUserSettingsDialog: false }))
      cam.current?.flyTo({ center: [p.coords.longitude, p.coords.latitude], zoom: 19, duration: 900 })
    } catch { Alert.alert('No GPS fix yet. Try again in the open.') } finally { setFinding(false) }
  }
  // read the phone's farm map again on coming into view and after any sync (the quiet one at home too); saving bumps it
  const [saves, setTick] = useState(0)
  const tick = useRefresh() + saves

  // Where the phone is. On Android the map's own location engine updates slowly and jumps, so the dot is drawn here
  // from the phone's fused GPS, once a second while the map is open; iOS keeps the map's own dot, which is smooth.
  const [gpsOn, setGpsOn] = useState(0)    // bumped when permission is given, to start watching
  const me = useFix(gpsOn)
  const meFC = useMemo(() => (me ? { type: 'Feature', geometry: { type: 'Point', coordinates: [me.lon, me.lat] }, properties: {} } : null), [me])

  // A short note at the top after saving ("Lychee saved here…"), and a ring on what was saved.
  const [note, setNote] = useState('')
  const [justAt, setJustAt] = useState<[number, number] | null>(null)
  useEffect(() => { if (!note) return; const t = setTimeout(() => { setNote(''); setJustAt(null) }, 6000); return () => clearTimeout(t) }, [note])
  const [tool, setTool] = useState<Tool>(null)
  const [pts, setPts] = useState<[number, number][]>([])
  const [worst, setWorst] = useState(0)
  const [paused, setPaused] = useState(false)
  const [busy, setBusy] = useState('')
  const [form, setForm] = useState<null | { kind: 'plant' | 'point' | 'finish'; fix?: Fix }>(null)
  const walkSub = useRef<Location.LocationSubscription | null>(null)
  const pausedRef = useRef(false)
  const [q, setQ] = useState('')
  const [found, setFound] = useState<string | null>(null)    // the plant shown by search or "On the map"
  const hits = useMemo(() => (q.trim().length > 0 ? findPlants(q, 6) : []), [q])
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
  const { show } = useLocalSearchParams<{ show?: string }>()
  useEffect(() => { pausedRef.current = paused }, [paused])   // read by the GPS callback, not while drawing

  // The farm map from the last sync, plus what was made on this phone and isn't on the computer yet.
  const data = useMemo(() => {
    const local = localShapes()
    const plants = localPlants()
    const flat = (c: any): any => (typeof c[0] === 'number' ? [c[0], c[1]] : c.map(flat))  // drop heights: 2D is all the map needs
    const add = (fc: FC | null, tbl: string): FC => {
      const f = (fc?.features ?? []).filter((x) => x.geometry && x.geometry.type === ({ areas: 'Polygon', lines: 'LineString', spots: 'Point' } as Record<string, string>)[tbl])
        .map((x) => ({ ...x, geometry: { ...x.geometry, coordinates: flat(x.geometry.coordinates) } }))
      for (const x of local) if (x.tbl === tbl && !x.synced) f.push({ type: 'Feature', geometry: x.geometry, properties: { uid: x.uid, layer: x.layer, name: x.name, mine: 1 } })
      if (tbl === 'spots') for (const p of plants) if (!p.synced) f.push({ type: 'Feature', geometry: { type: 'Point', coordinates: [p.lon, p.lat] }, properties: { uid: p.spot_uid, layer: 'plant_spot', status: 'alive', species: p.species, planted_on: p.planted_on, mine: 1 } })
      return { type: 'FeatureCollection', features: f }
    }
    return { areas: add(farmMap<FC>('areas'), 'areas'), lines: add(farmMap<FC>('lines'), 'lines'), spots: add(farmMap<FC>('spots'), 'spots') }
  }, [tick])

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
    else Alert.alert('This plant has no place on the map yet.')
  }
  const goTo = (planting: string) => { Keyboard.dismiss(); setQ(''); setFound(planting); fly(planting) }   // the keyboard hid the map and the plant
  const [shown, setShown] = useState<string | undefined>()
  if (show !== shown) { setShown(show); if (show) setFound(show) }      // "On the map" from a plant's story
  useEffect(() => { if (show) { fly(show); router.setParams({ show: undefined }) } }, [show])   // eslint-disable-line react-hooks/exhaustive-deps
  const openPlant = (e: { nativeEvent: { features: GeoJSON.Feature[] } }) => {
    if (tool) return
    // saved on this phone and not on the computer yet: no story to open, so say what it is
    const mine = e.nativeEvent.features.find((x) => x.properties?.mine)
    if (mine) {
      const pr = mine.properties ?? {}
      return Alert.alert(pr.layer === 'plant_spot' ? String(pr.species ?? 'A plant') : String(pr.name || 'Saved on this phone'),
        `${pr.planted_on ? `Planted ${sayDay(String(pr.planted_on))}. ` : ''}Saved on this phone. It goes to your computer at the next sync, and then its story opens here.`)
    }
    const f = e.nativeEvent.features.find((x) => x.properties?.planting_uid || x.properties?.last_planting_uid)
    const u = f?.properties?.planting_uid || f?.properties?.last_planting_uid
    if (u) router.push({ pathname: '/plant/[uid]', params: { uid: String(u) } })
  }
  const foundFC: FC = useMemo(() => {
    const at = justAt ?? (found ? spotOf(found) : null)
    return at ? { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: at } as Geo, properties: {} }] } : empty
  }, [found, data, justAt])   // eslint-disable-line react-hooks/exhaustive-deps

  const colour = (prop: string) => ['match', ['get', prop], ...Object.entries(LAYER_COLOURS).flat(), c.brand] as any

  // --- walking: a point every 2 m or more, when the GPS is good enough
  const startWalk = async () => {
    const perm = await Location.requestForegroundPermissionsAsync()
    if (!perm.granted) return Alert.alert('Farm Stories needs your location to record what you walk.')
    setPts([]); setWorst(0); setPaused(false); setTool('walk')
    walkSub.current = await Location.watchPositionAsync({ accuracy: Location.Accuracy.BestForNavigation, mayShowUserSettingsDialog: false, timeInterval: 1000, distanceInterval: 2 }, (p) => {
      if (pausedRef.current) return
      const acc = p.coords.accuracy ?? 99
      if (acc > 20) return  // too rough to keep
      const pt: [number, number] = [p.coords.longitude, p.coords.latitude]
      if (Platform.OS === 'android') cam.current?.flyTo({ center: pt, duration: 600 })   // the map's own follow uses its slow engine
      setWorst((w) => Math.max(w, Math.round(acc)))
      setPts((x) => (x.length && metres(x[x.length - 1], pt) < 2 ? x : [...x, pt]))
    })
  }
  const stopWalk = () => { walkSub.current?.remove(); walkSub.current = null }
  useEffect(() => stopWalk, [])
  const cancel = () => { stopWalk(); setTool(null); setPts([]); setForm(null) }

  const drawing: FC = useMemo(() => {
    if (pts.length < 1) return empty
    const f: FC['features'] = pts.map((p) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: p }, properties: {} }))
    if (pts.length > 1) f.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: pts }, properties: {} })
    return { type: 'FeatureCollection', features: f }
  }, [pts])

  const plantHere = async () => { setBusy('Finding where you stand… keep still'); const f = await steadyFix(); setBusy(''); if (!f) return Alert.alert('No GPS fix yet. Try again in the open.'); setForm({ kind: 'plant', fix: f }) }
  const pointHere = async () => { setBusy('Finding where you stand… keep still'); const f = await steadyFix(4); setBusy(''); if (!f) return Alert.alert('No GPS fix yet. Try again in the open.'); setForm({ kind: 'point', fix: f }) }

  const saved = (what?: string, at?: [number, number]) => {
    setForm(null); setTool(null); setPts([]); stopWalk(); setTick((n) => n + 1); onSaved()
    setNote(`✓ ${what ? `${what} saved` : 'Saved'} on this phone. It goes to your computer at the next sync.`)
    if (at) { setJustAt(at); cam.current?.flyTo({ center: at, duration: 700 }) }
  }

  return (
    <View style={{ flex: 1 }}>
      <Map style={{ flex: 1 }} mapStyle={STYLE} compass scaleBar attribution logo={false}
        compassPosition={{ top: 72, right: 14 }} scaleBarPosition={{ top: 78, left: 16 }} attributionPosition={{ bottom: panelH + 20, left: 12 }}
        onPress={(e) => { if (tool === 'tap') setPts((x) => [...x, e.nativeEvent.lngLat as [number, number]]) }}>
        <Camera ref={cam} initialViewState={bounds ? { bounds, padding: { top: 60, bottom: 220, left: 30, right: 30 } } : { center: [76.5, 12.5], zoom: 6 }}
          trackUserLocation={tool === 'walk' && Platform.OS === 'ios' ? 'course' : undefined} />
        <GeoJSONSource id="areas" data={data.areas as any}>
          <Layer id="areas-fill" type="fill" paint={{ 'fill-color': colour('layer'), 'fill-opacity': ['case', ['==', ['get', 'layer'], 'land'], 0.08, 0.28] }} />
          <Layer id="areas-edge" type="line" paint={{ 'line-color': colour('layer'), 'line-width': ['case', ['==', ['get', 'layer'], 'land'], 3, 1.5] }} />
          <Layer id="areas-name" type="symbol" minzoom={16} layout={{ 'text-field': ['coalesce', ['get', 'name'], ''], 'text-size': 12, 'text-font': ['Noto Sans Regular'] }} paint={{ 'text-color': '#14281c', 'text-halo-color': '#fbf7ee', 'text-halo-width': 1.5 }} />
        </GeoJSONSource>
        <GeoJSONSource id="lines" data={data.lines as any}>
          <Layer id="lines-line" type="line" paint={{ 'line-color': colour('layer'), 'line-width': 2.5 }} />
        </GeoJSONSource>
        <GeoJSONSource id="spots" data={data.spots as any} onPress={openPlant} hitbox={{ top: 14, bottom: 14, left: 14, right: 14 }}>
          <Layer id="spots-dot" type="circle" paint={{
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 2.5, 19, 7],
            'circle-color': ['case', ['==', ['get', 'layer'], 'plant_spot'], ['case', ['==', ['get', 'status'], 'alive'], '#2d6a4f', '#bcb8b1'], '#4895ef'],
            'circle-stroke-color': ['case', ['==', ['get', 'mine'], 1], '#f4a261', '#ffffff'], 'circle-stroke-width': ['case', ['==', ['get', 'mine'], 1], 2.5, 1] }} />
        </GeoJSONSource>
        <GeoJSONSource id="found" data={foundFC as any}>
          <Layer id="found-ring" type="circle" paint={{ 'circle-radius': 16, 'circle-color': 'rgba(244,162,97,0.18)', 'circle-stroke-color': '#f4a261', 'circle-stroke-width': 3 }} />
        </GeoJSONSource>
        <GeoJSONSource id="drawing" data={drawing as any}>
          <Layer id="drawing-line" type="line" paint={{ 'line-color': '#f4a261', 'line-width': 3, 'line-dasharray': [2, 1] }} />
          <Layer id="drawing-pts" type="circle" filter={['==', ['geometry-type'], 'Point']} paint={{ 'circle-radius': 4, 'circle-color': '#f4a261', 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5 }} />
        </GeoJSONSource>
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

      <View style={s.top} pointerEvents="box-none">
      {!tool && (
        <View style={s.search}>
          <TextInput value={q} onChangeText={typing} placeholder={bounds ? 'Find a plant or a place' : 'Find a village or town'} placeholderTextColor={c.faint}
            style={s.searchInput} clearButtonMode="while-editing" returnKeyType="search" accessibilityLabel="Find a plant or a place"
            onSubmitEditing={() => (hits.length ? goTo(hits[0][0]) : findPlaces())} />
          {hits.map(([u, p]) => (
            <Pressable key={u} onPress={() => goTo(u)} style={({ pressed }) => [s.hit, pressed && { backgroundColor: c.wash }]}>
              <Text style={s.hitName} numberOfLines={1}>{plantName(p)}</Text>
              <Text style={s.hitMeta} numberOfLines={1}>{[p.nickname ? p.common_name : null, p.area, p.status !== 'alive' ? p.status : null].filter(Boolean).join(' · ')}</Text>
            </Pressable>
          ))}
          {bounds && q.trim() !== '' && hits.length === 0 && !places && <Text style={[s.hitMeta, { padding: 10 }]}>No plant by that name. Sync to bring the newest ones.</Text>}
          {q.trim().length >= 2 && !places && (
            <Pressable onPress={findPlaces} disabled={placeBusy} accessibilityRole="button" style={({ pressed }) => [s.hit, pressed && { backgroundColor: c.wash }]}>
              <Text style={[s.hitName, { color: c.brand }]} numberOfLines={1}>{placeBusy ? 'Finding places…' : `⌕ Search places for “${q.trim()}”`}</Text>
              <Text style={s.hitMeta} numberOfLines={1}>Villages and towns on OpenStreetMap. Needs the internet.</Text>
            </Pressable>
          )}
          {places?.map((p, i) => (
            <Pressable key={i} onPress={() => goPlace(p)} style={({ pressed }) => [s.hit, pressed && { backgroundColor: c.wash }]}>
              <Text style={s.hitName} numberOfLines={1}>{p.name.split(',')[0]}</Text>
              <Text style={s.hitMeta} numberOfLines={1}>{p.name.split(',').slice(1).join(',').trim()}</Text>
            </Pressable>
          ))}
          {places && !places.length && <Text style={[s.hitMeta, { padding: 10 }]}>No place by that name. Try the nearest town with its district.</Text>}
          {placeErr !== '' && <Text style={[s.hitMeta, { padding: 10 }]}>{placeErr}</Text>}
          {places && <Text style={[s.hitMeta, { paddingHorizontal: 10, paddingBottom: 6, fontSize: 11 }]}>Only the words you typed were sent. © OpenStreetMap contributors</Text>}
        </View>
      )}
      {note !== '' && (
        <Pressable onPress={() => setNote('')} style={s.note} accessibilityRole="alert" accessibilityLiveRegion="polite">
          <Text style={s.noteText}>{note}</Text>
        </Pressable>
      )}
      {found && !tool && (
        <Pressable style={s.foundBtn} onPress={() => router.push({ pathname: '/plant/[uid]', params: { uid: found } })} accessibilityRole="button">
          <Text style={s.foundText}>Read its story ›</Text>
        </Pressable>
      )}
      {!bounds && !tool && !q && <View style={s.banner}><Text style={s.bannerText}>Sync once with the computer to see your farm here. You can already place plants and walk shapes.</Text></View>}
      </View>

      {bounds && (
        <Pressable onPress={() => cam.current?.fitBounds(bounds, { padding: { top: 90, bottom: panelH + 40, left: 30, right: 30 }, duration: 900 })}
          accessibilityRole="button" accessibilityLabel="Show the whole farm"
          style={({ pressed }) => [s.meBtn, { bottom: panelH + 82, opacity: pressed ? 0.6 : 1 }]}>
          <Text style={s.farmIcon}>⌂</Text>
        </Pressable>
      )}
      <Pressable onPress={showMe} disabled={finding} accessibilityRole="button" accessibilityLabel="Show where I am"
        style={({ pressed }) => [s.meBtn, { bottom: panelH + 22, opacity: pressed || finding ? 0.6 : 1 }]}>
        <Text style={s.meIcon}>{finding ? '…' : '◎'}</Text>
      </Pressable>

      <View style={s.panel} onLayout={(e) => setPanelH(Math.round(e.nativeEvent.layout.height))}>
        {busy ? <Text style={s.busy}>{busy}</Text> : tool ? (
          <>
            <Text style={s.panelTitle}>{tool === 'walk' ? (paused ? 'Paused' : 'Walking: recording your path') : 'Tap the map to add points'}</Text>
            <Text style={s.panelSub}>{pts.length} points{pts.length > 1 ? ` · ${sizeOf(pts, false)} long` : ''}{pts.length > 2 ? ` · as an area ${sizeOf(pts, true)}` : ''}{tool === 'walk' && worst ? ` · GPS ±${worst} m` : ''}</Text>
            <View style={s.row}>
              {tool === 'walk' && <Btn c={c} ghost label={paused ? 'Go on' : 'Pause'} onPress={() => setPaused(!paused)} />}
              <Btn c={c} ghost label="Undo" disabled={!pts.length} onPress={() => setPts((x) => x.slice(0, -1))} />
              <Btn c={c} ghost label="Cancel" onPress={cancel} />
              <Btn c={c} label="Finish" disabled={pts.length < 2} onPress={() => { stopWalk(); setForm({ kind: 'finish' }) }} />
            </View>
          </>
        ) : (
          <View style={s.grid}>
            <Action c={c} main icon="🌱" label="Plant here" onPress={plantHere} />
            <Action c={c} icon="📍" label="Point" onPress={pointHere} />
            <Action c={c} icon="🚶" label="Walk" onPress={startWalk} />
            <Action c={c} icon="👆" label="Tap points" onPress={() => { setPts([]); setTool('tap') }} />
          </View>
        )}
      </View>

      <Modal visible={!!form} transparent animationType="slide" onRequestClose={() => setForm(null)}>
        <View style={[s.scrim, { paddingBottom: kbH }]}>
          <View style={s.sheet}>
            {form?.kind === 'plant' && form.fix && <PlantForm c={c} fix={form.fix} onCancel={() => setForm(null)} onSave={saved} />}
            {form?.kind === 'point' && form.fix && <ShapeForm c={c} tbl="spots" geometry={{ type: 'Point', coordinates: [form.fix.lon, form.fix.lat] }} acc={form.fix.acc} how="gps" onCancel={() => setForm(null)} onSave={saved} />}
            {form?.kind === 'finish' && <ShapeForm c={c} tbl={pts.length > 2 ? 'areas' : 'lines'} canSwitch={pts.length > 2} pts={pts} acc={worst || null} how={tool === 'walk' ? 'walked' : 'tapped'} onCancel={() => setForm(null)} onSave={saved} />}
          </View>
        </View>
      </Modal>
    </View>
  )
}

function Btn({ c, label, onPress, ghost, big, disabled }: { c: Palette; label: string; onPress: () => void; ghost?: boolean; big?: boolean; disabled?: boolean }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button"
      style={({ pressed }) => [{
        flexGrow: 1, flexBasis: big ? '46%' : undefined, paddingVertical: big ? 16 : 11, paddingHorizontal: 14, borderRadius: 14, alignItems: 'center',
        backgroundColor: ghost ? 'transparent' : c.brand, borderWidth: ghost ? 1 : 0, borderColor: c.rule,
        opacity: disabled ? 0.4 : 1, transform: [{ scale: pressed ? 0.96 : 1 }],
      }, pressed && !ghost && { opacity: 0.85 }, pressed && ghost && { backgroundColor: c.wash }]}>
      <Text style={{ color: ghost ? c.ink : c.onBrand, fontSize: big ? 16 : 15, fontWeight: '600' }}>{label}</Text>
    </Pressable>
  )
}

/** One of the map's four actions: small, side by side, so the map keeps the screen. */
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

function Field({ c, label, ...p }: { c: Palette; label: string } & React.ComponentProps<typeof TextInput>) {
  return (
    <View style={{ gap: 4 }}>
      <Text style={{ color: c.muted, fontSize: 13 }}>{label}</Text>
      <TextInput placeholderTextColor={c.faint} {...p} style={[{ borderWidth: 1, borderColor: c.rule, borderRadius: 10, padding: 12, fontSize: 16, color: c.ink, backgroundColor: c.paper }, p.style]} />
    </View>
  )
}

function PlantForm({ c, fix, onSave, onCancel }: { c: Palette; fix: Fix; onSave: (what: string, at: [number, number]) => void; onCancel: () => void }) {
  const kb = useKeyboardScroll()   // the sheet sits above the keyboard; this keeps the box being typed in inside it
  const [what, setWhat] = useState('')
  const [variety, setVariety] = useState('')
  const [count, setCount] = useState('1')
  const [day, setDay] = useState(today())
  const [notes, setNotes] = useState('')
  const save = () => {
    if (!what.trim()) return Alert.alert('What did you plant?')
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return Alert.alert('Write the day as 2026-06-20.')
    savePlant({ planting_uid: uid(), spot_uid: uid(), species: what.trim(), variety: variety.trim() || null, count: Math.max(1, parseInt(count, 10) || 1),
      planted_on: day, lat: fix.lat, lon: fix.lon, accuracy_m: fix.acc, notes: notes.trim() || null })
    onSave(what.trim(), [fix.lon, fix.lat])
  }
  return (
    <ScrollView {...kb.scroll} contentContainerStyle={{ gap: 12 }} keyboardShouldPersistTaps="handled">
      <Text style={{ fontFamily: TITLE, fontSize: 24, color: c.ink }}>Plant here</Text>
      <Text style={{ color: c.muted }}>Your spot is fixed to ±{fix.acc} m.</Text>
      <Field c={c} label="What is it?" value={what} onChangeText={setWhat} placeholder="Black pepper, coffee, silver oak…" autoFocus onFocus={kb.focus} returnKeyType="next" />
      <Field c={c} label="Variety (if you know)" value={variety} onChangeText={setVariety} placeholder="Panniyur 1" onFocus={kb.focus} />
      <Field c={c} label="How many" value={count} onChangeText={setCount} keyboardType="number-pad" onFocus={kb.focus} style={{ width: 110 }} />
      <View style={{ gap: 4 }}>
        <Text style={{ color: c.muted, fontSize: 13 }}>Planted on</Text>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <Pressable onPress={() => setDay(shiftDay(day, -1))} accessibilityRole="button" accessibilityLabel="A day earlier" style={({ pressed }) => [stepper(c), pressed && { backgroundColor: c.wash }]}>
            <Text style={{ color: c.ink, fontSize: 20 }}>‹</Text>
          </Pressable>
          <Text style={{ flex: 1, textAlign: 'center', color: c.ink, fontSize: 16 }}>{day === today() ? `Today, ${sayDay(day)}` : sayDay(day)}</Text>
          <Pressable onPress={() => setDay(shiftDay(day, 1))} disabled={day >= today()} accessibilityRole="button" accessibilityLabel="A day later" style={({ pressed }) => [stepper(c), day >= today() && { opacity: 0.35 }, pressed && { backgroundColor: c.wash }]}>
            <Text style={{ color: c.ink, fontSize: 20 }}>›</Text>
          </Pressable>
        </View>
        {day !== today() && <Pressable onPress={() => setDay(today())} accessibilityRole="button"><Text style={{ color: c.brand, fontSize: 14, paddingVertical: 4 }}>Back to today</Text></Pressable>}
      </View>
      <Field c={c} label="Note" value={notes} onChangeText={setNotes} multiline placeholder="From the nursery, with compost…" onFocus={kb.focus} />
      <View style={{ flexDirection: 'row', gap: 10 }}><Btn c={c} ghost label="Cancel" onPress={onCancel} /><Btn c={c} label="Save the plant" onPress={save} /></View>
    </ScrollView>
  )
}

function ShapeForm({ c, tbl: start, canSwitch, pts, geometry, acc, how, onSave, onCancel }: {
  c: Palette; tbl: 'areas' | 'lines' | 'spots'; canSwitch?: boolean; pts?: [number, number][]; geometry?: Geo; acc: number | null; how: string; onSave: (what: string, at?: [number, number]) => void; onCancel: () => void
}) {
  const kb = useKeyboardScroll()
  const [tbl, setTbl] = useState(start)
  const [layer, setLayer] = useState<string>(KINDS[start][0][0])
  const [name, setName] = useState('')
  const [notes, setNotes] = useState('')
  const save = () => {
    const g: Geo = geometry ?? (tbl === 'areas' ? { type: 'Polygon', coordinates: [[...pts!, pts![0]]] } : { type: 'LineString', coordinates: pts })
    saveShape({ uid: uid(), tbl, layer, name: name.trim() || null, notes: notes.trim() || null, geometry: g, how, accuracy_m: acc })
    const kind = (KINDS[tbl] as readonly (readonly [string, string])[]).find(([v]) => v === layer)?.[1] ?? 'It'
    onSave(name.trim() || kind, g.type === 'Point' ? (g.coordinates as [number, number]) : undefined)
  }
  return (
    <ScrollView {...kb.scroll} contentContainerStyle={{ gap: 12 }} keyboardShouldPersistTaps="handled">
      <Text style={{ fontFamily: TITLE, fontSize: 24, color: c.ink }}>{tbl === 'spots' ? 'What is here?' : tbl === 'areas' ? 'Save the area' : 'Save the line'}</Text>
      {pts && <Text style={{ color: c.muted }}>{sizeOf(pts, tbl === 'areas')}{acc ? ` · GPS ±${acc} m` : ''}</Text>}
      {canSwitch && (
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {(['areas', 'lines'] as const).map((t) => <Chip key={t} c={c} on={tbl === t} label={t === 'areas' ? 'An area (closed)' : 'A line (open)'} onPress={() => { setTbl(t); setLayer(KINDS[t][0][0]) }} />)}
        </View>)}
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {KINDS[tbl].map(([v, l]) => <Chip key={v} c={c} on={layer === v} label={l} onPress={() => setLayer(v)} />)}
      </View>
      <Field c={c} label="Name (optional)" value={name} onChangeText={setName} placeholder={tbl === 'areas' ? 'Upper plot' : tbl === 'lines' ? 'North fence' : 'Sump'} onFocus={kb.focus} />
      <Field c={c} label="Note" value={notes} onChangeText={setNotes} multiline onFocus={kb.focus} />
      <View style={{ flexDirection: 'row', gap: 10 }}><Btn c={c} ghost label="Back" onPress={onCancel} /><Btn c={c} label="Save" onPress={save} /></View>
    </ScrollView>
  )
}

function Chip({ c, on, label, onPress }: { c: Palette; on: boolean; label: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} style={({ pressed }) => ({ paddingHorizontal: 14, paddingVertical: 9, borderRadius: 20, borderWidth: 1, borderColor: on ? c.brand : c.rule, backgroundColor: on ? c.brand : pressed ? c.wash : 'transparent' })}>
      <Text style={{ color: on ? c.onBrand : c.ink, fontSize: 14 }}>{label}</Text>
    </Pressable>
  )
}

const styles = (c: Palette) => StyleSheet.create({
  meBtn: { position: 'absolute', right: 14, width: 48, height: 48, borderRadius: 24, backgroundColor: c.card, alignItems: 'center', justifyContent: 'center', shadowColor: '#000', shadowOpacity: 0.22, shadowRadius: 10, elevation: 5 },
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

const stepper = (c: Palette) => ({ width: 48, height: 44, borderRadius: 10, borderWidth: 1, borderColor: c.rule, alignItems: 'center' as const, justifyContent: 'center' as const })
