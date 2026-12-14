// Lite's map (beta feedback: "she wants the map in Lite too"): the farm file's plants, plots, lines and points on the
// map, each plant with its name, a filter for what shows (kept on the phone), a key, and the blue dot for where you
// are. Looking only: plants are added with + Plant, and the farm's computer draws the rest. Tap a plant to open it.
import { useMemo, useRef, useState } from 'react'
import { Alert, Pressable, ScrollView, Text, View } from 'react-native'
import { Camera, GeoJSONSource, Layer, Map, type CameraRef } from '@maplibre/maplibre-react-native'
import { getSetting, setSetting } from '../db'
import { LAYER_COLOURS } from '../theme'
import { noFixWhy, quickFix } from '../ui/formBits'
import { useFix } from '../lib/fix'
import { FORMS, OTHER_POINT, POINTS } from '../ui/mapKinds'
import { useT, type Key } from '../i18n/index.ts'
import { useFarmTick, useLook } from './bits'
import { farmMapData, farmPlace } from './data'

const STYLE = 'https://tiles.openfreemap.org/styles/liberty'
const PLANTS = 'plants'
const kindKey = (tbl: string, layer: string) => (tbl === 'spots' && layer === 'plant_spot' ? PLANTS : `${tbl}:${layer}`)

export function LiteMap({ openPlant }: { openPlant: (planting: string) => void }) {
  const { c } = useLook()
  const t = useT()
  const tick = useFarmTick()
  const cam = useRef<CameraRef>(null)
  const data = useMemo(() => farmMapData(), [tick])   // eslint-disable-line react-hooks/exhaustive-deps
  const [hide, setHideRaw] = useState<Set<string>>(() => new Set((getSetting('lite_map_hide') ?? '').split(',').filter(Boolean)))
  const [names, setNamesRaw] = useState(getSetting('lite_map_names') !== 'off')
  const [pick, setPick] = useState(false)
  const [gpsOn, setGpsOn] = useState(0)
  const me = useFix(gpsOn)
  const [finding, setFinding] = useState(false)
  const setHide = (n: Set<string>) => { setHideRaw(n); setSetting('lite_map_hide', [...n].join(',')) }
  const setNames = (v: boolean) => { setNamesRaw(v); setSetting('lite_map_names', v ? 'on' : 'off') }
  const toggle = (k: string) => { const n = new Set(hide); if (n.has(k)) n.delete(k); else n.add(k); setHide(n) }
  const kindName = (tbl: string, layer: string) => {
    if (tbl === 'spots' && layer === 'plant_spot') return t('map_plants')
    const k = `kind_${layer}` as Key
    const w = t(k)
    return w === k ? layer.replace(/_/g, ' ') : w
  }

  // the kinds this farm has, with how many, for the filter
  const counts = useMemo(() => {
    const n: Record<string, number> = {}
    for (const tbl of ['areas', 'lines', 'spots'] as const) for (const f of data[tbl]) { const k = kindKey(tbl, String(f.properties.layer)); n[k] = (n[k] ?? 0) + 1 }
    return n
  }, [data])
  const shown = useMemo(() => {
    const keep = (tbl: string) => ({ type: 'FeatureCollection', features: data[tbl as 'areas'].filter((f) => !hide.has(kindKey(tbl, String(f.properties.layer)))) })
    return { areas: keep('areas'), lines: keep('lines'), spots: keep('spots') }
  }, [data, hide])
  const key = useMemo(() => {
    const n: Record<string, number> = {}
    for (const f of shown.spots.features) { const p = f.properties; const k = p.form ? `f:${p.form}` : `p:${p.layer}`; n[k] = (n[k] ?? 0) + 1 }
    const known = new Set(POINTS.map(([k]) => `p:${k}`))
    return [...FORMS.map(([k, , col]) => [`f:${k}`, k === 'dead' ? t('map_gone') : t(`form_${k}` as Key), col]),
      ...POINTS.map(([k, , col]) => [`p:${k}`, kindName('spots', k), col]),
      ...Object.keys(n).filter((k) => k.startsWith('p:') && !known.has(k)).map((k) => [k, kindName('spots', k.slice(2)), OTHER_POINT])]
      .filter(([k]) => n[k]) as [string, string, string][]
  }, [shown])   // eslint-disable-line react-hooks/exhaustive-deps

  const bounds = useMemo(() => {
    const cs: number[][] = []
    const walk = (x: unknown): void => { if (Array.isArray(x) && typeof x[0] === 'number') cs.push(x as number[]); else if (Array.isArray(x)) x.forEach(walk) }
    const land = data.areas.filter((f) => f.properties.layer === 'land')
    for (const f of land.length ? land : [...data.areas, ...data.spots]) walk(f.geometry.coordinates)
    if (!cs.length) return null
    const xs = cs.map((p) => p[0]), ys = cs.map((p) => p[1])
    const mx = (Math.min(...xs) + Math.max(...xs)) / 2, my = (Math.min(...ys) + Math.max(...ys)) / 2
    const hx = Math.max((Math.max(...xs) - Math.min(...xs)) / 2, 0.0004), hy = Math.max((Math.max(...ys) - Math.min(...ys)) / 2, 0.0004)
    return [mx - hx, my - hy, mx + hx, my + hy] as [number, number, number, number]
  }, [data])
  const place = farmPlace()

  const showMe = async () => {
    setFinding(true)
    try {
      const p = await quickFix(300)
      setGpsOn((n) => n + 1)
      if (!p) { const [a, b] = await noFixWhy(); return Alert.alert(a, b) }
      cam.current?.flyTo({ center: [p.lon, p.lat], zoom: 18.5, duration: 900 })
    } finally { setFinding(false) }
  }
  const colour = ['match', ['get', 'layer'], ...Object.entries(LAYER_COLOURS).flat(), c.brand] as any
  const empty = !data.areas.length && !data.lines.length && !data.spots.length
  const groups: [string, 'areas' | 'lines' | 'spots'][] = [[t('map_areas'), 'areas'], [t('map_lines'), 'lines'], [t('map_points'), 'spots']]
  const round = { backgroundColor: c.card, borderRadius: 999, elevation: 3, shadowColor: '#000', shadowOpacity: 0.18, shadowRadius: 5 }

  return (
    <View style={{ flex: 1 }}>
      <Map style={{ flex: 1 }} mapStyle={STYLE} compass scaleBar attribution logo={false}
        compassPosition={{ top: 14, right: 14 }} scaleBarPosition={{ top: 20, left: 16 }} attributionPosition={{ bottom: 8, left: 12 }}>
        <Camera ref={cam} initialViewState={bounds ? { bounds, padding: { top: 60, bottom: 90, left: 30, right: 30 } }
          : place ? { center: [place.lon, place.lat], zoom: 16 } : { center: [76.5, 12.5], zoom: 6 }} />
        <GeoJSONSource id="lite-areas" data={shown.areas as any}>
          <Layer id="lite-areas-fill" type="fill" paint={{ 'fill-color': colour, 'fill-opacity': ['match', ['get', 'layer'], 'land', 0.08, 'irrigation_zone', 0.06, 0.28] }} />
          <Layer id="lite-areas-edge" type="line" paint={{ 'line-color': colour, 'line-width': ['case', ['==', ['get', 'layer'], 'land'], 3, 1.5] }} />
          {names && <Layer id="lite-areas-name" type="symbol" minzoom={15} filter={['!=', ['get', 'layer'], 'irrigation_zone']}
            layout={{ 'text-field': ['get', 'name'], 'text-size': 13, 'text-font': ['Noto Sans Regular'] }}
            paint={{ 'text-color': '#14281c', 'text-halo-color': '#fbf7ee', 'text-halo-width': 1.5 }} />}
        </GeoJSONSource>
        <GeoJSONSource id="lite-lines" data={shown.lines as any}>
          <Layer id="lite-lines-line" type="line" paint={{ 'line-color': colour, 'line-width': 2.5 }} />
        </GeoJSONSource>
        <GeoJSONSource id="lite-spots" data={shown.spots as any} hitbox={{ top: 14, bottom: 14, left: 14, right: 14 }}
          onPress={(e) => { const f = e.nativeEvent.features.find((x) => x.properties?.planting); if (f) openPlant(String(f.properties!.planting)) }}>
          <Layer id="lite-spots-dot" type="circle" paint={{
            'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 3, 19, 8],
            'circle-color': ['case', ['has', 'form'], ['match', ['get', 'form'], ...FORMS.flatMap(([k, , col]) => [k, col]), '#52796f'],
              ['match', ['get', 'layer'], ...POINTS.flatMap(([k, , col]) => [k, col]), OTHER_POINT]] as any,
            'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1.2 }} />
          {/* each plant's name (and how many) beside its dot, once zoomed in enough to read them */}
          {names && <Layer id="lite-spots-name" type="symbol" minzoom={17}
            layout={{ 'text-field': ['get', 'label'], 'text-size': 12, 'text-font': ['Noto Sans Regular'], 'text-offset': [0, 1.1], 'text-anchor': 'top', 'text-optional': true }}
            paint={{ 'text-color': '#14281c', 'text-halo-color': '#fbf7ee', 'text-halo-width': 1.5 }} />}
        </GeoJSONSource>
        {me && (
          <GeoJSONSource id="lite-me" data={{ type: 'Feature', geometry: { type: 'Point', coordinates: [me.lon, me.lat] }, properties: {} } as any}>
            <Layer id="lite-me-dot" type="circle" paint={{ 'circle-radius': 8, 'circle-color': '#4285f4', 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 3 }} />
          </GeoJSONSource>
        )}
      </Map>

      {empty && (
        <View style={{ position: 'absolute', top: 60, left: 16, right: 16, backgroundColor: c.card, borderRadius: 14, padding: 14, elevation: 3 }}>
          <Text style={{ color: c.ink, fontSize: 15 }}>{t('map_empty')}</Text>
        </View>
      )}

      <Pressable onPress={() => setPick((v) => !v)} accessibilityRole="button" accessibilityLabel={t('map_show')}
        style={({ pressed }) => [round, { position: 'absolute', right: 14, bottom: 82, width: 50, height: 50, alignItems: 'center', justifyContent: 'center', opacity: pressed ? 0.6 : 1 },
          hide.size > 0 && { borderWidth: 2, borderColor: c.brand }]}>
        <Text style={{ fontSize: 22, color: c.ink }}>☰</Text>
      </Pressable>
      <Pressable onPress={showMe} disabled={finding} accessibilityRole="button" accessibilityLabel={t('map_me')}
        style={({ pressed }) => [round, { position: 'absolute', right: 14, bottom: 22, width: 50, height: 50, alignItems: 'center', justifyContent: 'center', opacity: pressed || finding ? 0.6 : 1 }]}>
        <Text style={{ fontSize: 24, color: c.brand }}>{finding ? '…' : '◎'}</Text>
      </Pressable>

      {pick && (
        <View style={[round, { position: 'absolute', right: 74, bottom: 22, borderRadius: 16, padding: 12, width: 260, maxHeight: 440 }]}>
          <Text style={{ color: c.ink, fontSize: 16, fontWeight: '700', paddingBottom: 6 }}>{t('map_show')}</Text>
          <ScrollView style={{ flexGrow: 0 }}>
            <Tick c={c} on={names} label={t('map_names')} onPress={() => setNames(!names)} />
            {(counts[PLANTS] ?? 0) > 0 && <Tick c={c} on={!hide.has(PLANTS)} label={t('map_plants')} n={counts[PLANTS]} onPress={() => toggle(PLANTS)} />}
            {groups.map(([title, tbl]) => {
              const ks = Object.keys(counts).filter((k) => k.startsWith(tbl + ':'))
                .sort((x, y) => kindName(tbl, x.slice(tbl.length + 1)).localeCompare(kindName(tbl, y.slice(tbl.length + 1))))
              if (!ks.length) return null
              return (
                <View key={tbl} style={{ paddingTop: 6 }}>
                  <Text style={{ color: c.muted, fontSize: 13, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6 }}>{title}</Text>
                  {ks.map((k) => <Tick key={k} c={c} on={!hide.has(k)} label={kindName(tbl, k.slice(tbl.length + 1))} n={counts[k]} onPress={() => toggle(k)} />)}
                </View>
              )
            })}
          </ScrollView>
          <View style={{ flexDirection: 'row', gap: 16, paddingTop: 8 }}>
            <Pressable onPress={() => setHide(new Set(Object.keys(counts).filter((k) => k !== PLANTS)))} accessibilityRole="button"><Text style={{ color: c.brand, fontSize: 14 }}>{t('map_only_plants')}</Text></Pressable>
            <Pressable onPress={() => setHide(new Set())} accessibilityRole="button"><Text style={{ color: c.brand, fontSize: 14 }}>{t('map_show_all')}</Text></Pressable>
            <Pressable onPress={() => setPick(false)} accessibilityRole="button"><Text style={{ color: c.muted, fontSize: 14 }}>{t('done_go')}</Text></Pressable>
          </View>
        </View>
      )}

      {key.length > 0 && !pick && (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ position: 'absolute', left: 12, right: 76, bottom: 26, maxHeight: 34 }}
          contentContainerStyle={{ gap: 6, alignItems: 'center' }}>
          {key.map(([k, label, col]) => (
            <View key={k} style={[round, { flexDirection: 'row', alignItems: 'center', gap: 5, paddingHorizontal: 9, paddingVertical: 5 }]}>
              <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: col, borderWidth: 1, borderColor: '#ffffff' }} />
              <Text style={{ color: c.ink, fontSize: 12 }}>{label}</Text>
            </View>))}
        </ScrollView>
      )}
    </View>
  )
}

function Tick({ c, on, label, n, onPress }: { c: ReturnType<typeof useLook>['c']; on: boolean; label: string; n?: number; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="checkbox" accessibilityState={{ checked: on }}
      style={{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 7 }}>
      <Text style={{ fontSize: 18, color: on ? c.brand : c.faint, width: 22 }}>{on ? '☑' : '☐'}</Text>
      <Text style={{ flex: 1, color: c.ink, fontSize: 15 }}>{label}</Text>
      {n != null && <Text style={{ color: c.muted, fontSize: 13 }}>{n}</Text>}
    </Pressable>
  )
}
