// Water: what the farm stores, what its roofs can catch, what the land keeps, how long the water lasts in the dry
// season, and the plan for swales, trenches, check dams, ponds and pits drawn on the land's real shape.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import { baseStyle, lookOf, useDrone, useDroneTick, useSatellite, type Basemap } from './basemaps'
import { BasemapPicker } from './map/Basemaps'
import { droneChanged, fetchElevation, getContours, type ContourSet } from './map/drone'
import { contourLabels, contourPaint } from './map/contourLabels'
import { withFarm } from './farmLayers'
import {
  addWaterReading, catchmentAt, drawContours, dropContours, dropWork, getContourFiles, getContourGeo, getTerrain, getWater,
  levelLine, saveWaterSettings, saveWork, type Settings,
} from './farm'
import { ask } from './lib/ask'
import RainHarvest from './RainHarvest'
import { followScale, fmt, getUnits, useUnits } from './lib/units'
import type { FarmData } from './types'
import type { Catchment, WaterKind, WaterState, WaterSummary, WaterTerrain, WaterWork } from './waterTypes'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const STATE_COLOUR: Record<WaterState, string> = { idea: '#9aa59c', planned: '#5b9bd5', digging: '#d99a3a', built: '#2e7fc2' }
const STATE_LABEL: Record<WaterState, string> = { idea: 'Idea', planned: 'Planned', digging: 'Being dug', built: 'Built' }
// What can be drawn, and how.
const TOOLS: { kind: WaterKind; label: string; draw: 'point' | 'line' | 'area'; icon: string; tip: string }[] = [
  { kind: 'swale', label: 'Swale', draw: 'line', icon: '〰', tip: 'A ditch on contour with a mound below it: it holds run-off and lets it soak in. Click "Follow the contour" and one spot.' },
  { kind: 'trench', label: 'Contour trench', draw: 'line', icon: '⌇', tip: 'Short, deep trenches on contour, often staggered down a slope.' },
  { kind: 'check_dam', label: 'Check dam', draw: 'line', icon: '⫴', tip: 'A low wall of stone or earth across a stream or gully, to slow the water and catch silt. Draw it across the flow line.' },
  { kind: 'pond', label: 'Pond', draw: 'area', icon: '◍', tip: 'Draw its edge. Best where a flow line gathers water.' },
  { kind: 'pit', label: 'Percolation pit', draw: 'point', icon: '◉', tip: 'A pit filled with stones that lets water into the ground, often beside a borewell or drain.' },
  { kind: 'tank', label: 'Tank or sump', draw: 'point', icon: '▣', tip: 'Add its capacity in litres.' },
  { kind: 'borewell', label: 'Borewell', draw: 'point', icon: '⊙', tip: 'Add its yield (litres an hour) to count it in the dry season.' },
  { kind: 'well', label: 'Open well', draw: 'area', icon: '◎', tip: 'Draw its rim, then add the depth of water.' },
  { kind: 'bund', label: 'Bund', draw: 'area', icon: '▭', tip: 'An earth bank holding water behind it.' },
  { kind: 'stream', label: 'Stream or drain', draw: 'line', icon: '≈', tip: 'Where water runs in the rains.' },
]
// Sizes asked for each kind.
const SIZES: Partial<Record<WaterKind, [string, string][]>> = {
  pond: [['depth_m', 'Depth (m)']],
  well: [['diameter_m', 'Diameter (m)'], ['water_depth_m', 'Depth of water (m)'], ['depth_m', 'Depth (m)']],
  bund: [['depth_m', 'Depth of water behind it (m)']],
  tank: [['capacity_liters', 'Capacity (litres)'], ['water_depth_m', 'Height when full (m)']],
  borewell: [['yield_lph', 'Yield (litres an hour)'], ['pump_hours', 'Pump hours a day'], ['depth_m', 'Depth (m)']],
  pit: [['length_m', 'Length (m)'], ['width_m', 'Width (m)'], ['depth_m', 'Depth (m)'], ['count', 'How many']],
  swale: [['width_m', 'Width (m)'], ['depth_m', 'Depth (m)']],
  trench: [['width_m', 'Width (m)'], ['depth_m', 'Depth (m)']],
  check_dam: [['height_m', 'Height (m)'], ['bed_slope_pct', 'Stream bed slope (%)']],
}
/** Two estimates as a range, low to high ("1,200–1,450 L"), or one figure when they agree. */
const span = (a: number, b?: number | null) => {
  if (b == null || Math.round(a) === Math.round(b)) return litres(a)
  const lo = litres(Math.min(a, b)), hi = litres(Math.max(a, b))
  const [n1, ...u1] = lo.split(' '), u2 = hi.split(' ').slice(1)
  return u1.join(' ') === u2.join(' ') ? `${n1}–${hi}` : `${lo}–${hi}`
}
const litres = (l: number | null | undefined) => l == null ? '–' : getUnits().volume === 'gal' ? fmt(getUnits()).vol(l) : l >= 1e6 ? `${(l / 1e6).toFixed(1)} million L` : l >= 1e4 ? `${Math.round(l / 1000).toLocaleString()} kL` : `${Math.round(l).toLocaleString()} L`
const m3 = (v: number | null | undefined) => v == null ? '–' : fmt(getUnits()).m3(v)
const dayOf = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

type Draft = { kind: WaterKind; pts: [number, number][]; level?: boolean; line?: [number, number][]; elev?: number }

function geomOf(d: Draft): GeoJSON.Geometry | null {
  const t = TOOLS.find((x) => x.kind === d.kind)!
  if (d.line) return { type: 'LineString', coordinates: d.line }
  if (t.draw === 'point') return d.pts[0] ? { type: 'Point', coordinates: d.pts[0] } : null
  if (t.draw === 'line') return d.pts.length > 1 ? { type: 'LineString', coordinates: d.pts } : null
  return d.pts.length > 2 ? { type: 'Polygon', coordinates: [[...d.pts, d.pts[0]]] } : null
}

const fc = (features: GeoJSON.Feature[]): GeoJSON.FeatureCollection => ({ type: 'FeatureCollection', features })

/** The map: the background, the farm, the land's contours and flow lines, the farm's own surveyed contours, the
 *  water works by state, and whatever is being drawn. */
function WaterMap({ data, settings, w, terr, cset, own, show, draft, setDraft, sel, setSel, catchment, onLevel, onCatch }: {
  data: FarmData | null; settings: Settings; w: WaterSummary | null; terr: WaterTerrain | null; cset: ContourSet | null; own: GeoJSON.FeatureCollection[]
  show: Record<string, boolean>; draft: Draft | null; setDraft: (d: Draft | null) => void; sel: string | null; setSel: (u: string | null) => void
  catchment: Catchment | null; onLevel: (lon: number, lat: number) => void; onCatch: (lon: number, lat: number) => void
}) {
  const el = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const [bm, setBm] = useState<Basemap>(() => (localStorage.getItem('farmstories.basemap') as Basemap) || 'plain')
  const { picture, wait } = useSatellite(settings)
  const { flights, flight, picture: dronePic, choose, wait: droneWait } = useDrone(settings)
  const fine = !!cset?.source      // contours from a drone survey or GLO-30; else the terrain tiles' own, as before
  const draftRef = useRef(draft)
  draftRef.current = draft
  const handlers = useRef({ setDraft, setSel, onLevel, onCatch })
  handlers.current = { setDraft, setSel, onLevel, onCatch }
  const works = useMemo(() => fc((w?.works ?? []).filter((x) => x.geometry && x.kind !== 'roof').map((x) => ({
    type: 'Feature', geometry: x.geometry!, properties: { uid: x.uid, kind: x.kind, state: x.state, name: x.name, colour: STATE_COLOUR[x.state] },
  }))), [w])
  const sources = useMemo(() => ({
    'w-contours': (fine ? cset!.lines : terr?.contours) ?? fc([]),
    'w-streams': terr?.streams ?? fc([]),
    'w-onto': fc(w?.terrain.onto?.outline ? [{ type: 'Feature', geometry: w.terrain.onto.outline, properties: {} }] : []),
    'w-own': fc(own.flatMap((g) => g.features)),
    'w-works': works,
    'w-catch': fc(catchment?.outline ? [{ type: 'Feature', geometry: catchment.outline, properties: {} }] : []),
    'w-draft': fc(draft ? [
      ...(geomOf(draft) ? [{ type: 'Feature' as const, geometry: geomOf(draft)!, properties: {} }] : []),
      ...draft.pts.map((p) => ({ type: 'Feature' as const, geometry: { type: 'Point' as const, coordinates: p }, properties: {} })),
    ] : []),
  }), [terr, cset, fine, w, own, works, catchment, draft])
  const srcRef = useRef(sources)
  srcRef.current = sources

  const ready = !!data       // made once: a sync while something is being drawn keeps the map where it is
  useEffect(() => {
    if (!el.current || !ready) return
    const m = new maplibregl.Map({ container: el.current, style: { version: 8, sources: {}, layers: [] }, attributionControl: { compact: true } })
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    const scale = new maplibregl.ScaleControl({ unit: 'metric' })
    m.addControl(scale, 'bottom-left'); m.once('remove', followScale(scale))
    m.on('click', (e) => {
      const d = draftRef.current
      const ll: [number, number] = [e.lngLat.lng, e.lngLat.lat]
      if (d) {
        if (d.level) { handlers.current.onLevel(ll[0], ll[1]); return }
        const t = TOOLS.find((x) => x.kind === d.kind)!
        handlers.current.setDraft({ ...d, pts: t.draw === 'point' ? [ll] : [...d.pts, ll] })
        return
      }
      const f = m.queryRenderedFeatures(e.point, { layers: ['w-works-line', 'w-works-fill', 'w-works-pt'].filter((l) => m.getLayer(l)) })[0]
      if (f?.properties?.uid) { handlers.current.setSel(String(f.properties.uid)); return }
      if (e.originalEvent.altKey || e.originalEvent.shiftKey) handlers.current.onCatch(ll[0], ll[1])
    })
    m.on('dblclick', (e) => { if (draftRef.current) e.preventDefault() })
    setMap(m)
    return () => { m.remove(); setMap(null) }
  }, [ready]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!map || !data) return
    localStorage.setItem('farmstories.basemap', bm)
    const sat = lookOf(bm) === 'satellite'
    map.setStyle(baseStyle(bm, picture, dronePic), {
      transformStyle: (_p, next) => {
        const st = withFarm(next as maplibregl.StyleSpecification, data, lookOf(bm))
        const s = srcRef.current
        const add = Object.fromEntries(Object.entries(s).map(([k, v]) => [k, { type: 'geojson', data: v,
          ...(k === 'w-contours' && fine && cset?.attribution ? { attribution: cset.attribution } : {}) }]))
        const ink = sat ? '#f4efe2' : '#8a6a3c'
        return {
          ...st,
          sources: { ...st.sources, ...add },
          layers: [...st.layers,
            { id: 'w-onto', type: 'line', source: 'w-onto', paint: { 'line-color': '#4a90c8', 'line-width': 2, 'line-dasharray': [3, 2], 'line-opacity': 0.8 } },
            { id: 'w-contours', type: 'line', source: 'w-contours', paint: fine ? contourPaint(sat, cset?.source === 'glo30') : { 'line-color': ink, 'line-opacity': ['case', ['get', 'major'], 0.75, 0.4], 'line-width': ['case', ['get', 'major'], 1.4, 0.7] } },
            { id: 'w-contour-lbl', type: 'symbol', source: 'w-contours', filter: ['get', 'major'], layout: { 'symbol-placement': 'line', 'text-field': ['concat', ['to-string', ['get', 'elev_m']], ' m'], 'text-size': 12, 'text-font': ['Noto Sans Regular'] },
              paint: { 'text-color': ink, 'text-halo-color': sat ? '#000' : '#fff', 'text-halo-width': 1 } },
            { id: 'w-own', type: 'line', source: 'w-own', paint: { 'line-color': sat ? '#ffd27a' : '#b0642a', 'line-width': 0.9, 'line-opacity': 0.7 } },
            { id: 'w-streams', type: 'line', source: 'w-streams', layout: { 'line-cap': 'round', 'line-join': 'round' },
              paint: { 'line-color': '#3a8fd9', 'line-opacity': 0.85, 'line-width': ['interpolate', ['linear'], ['get', 'drains_ha'], 1, 1, 10, 2.5, 100, 5] } },
            { id: 'w-catch', type: 'fill', source: 'w-catch', paint: { 'fill-color': '#3a8fd9', 'fill-opacity': 0.18, 'fill-outline-color': '#1f6fb0' } },
            { id: 'w-works-fill', type: 'fill', source: 'w-works', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': ['get', 'colour'], 'fill-opacity': 0.45 } },
            { id: 'w-works-line', type: 'line', source: 'w-works', filter: ['!=', ['geometry-type'], 'Point'], layout: { 'line-cap': 'round' },
              paint: { 'line-color': ['get', 'colour'], 'line-width': ['match', ['get', 'kind'], 'check_dam', 6, 'swale', 4, 3], 'line-dasharray': ['match', ['get', 'state'], 'built', ['literal', [1, 0]], ['literal', [2, 1.2]]] } },
            { id: 'w-works-pt', type: 'circle', source: 'w-works', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 6, 'circle-color': ['get', 'colour'], 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5 } },
            { id: 'w-works-sel', type: 'line', source: 'w-works', filter: ['==', ['get', 'uid'], ''], paint: { 'line-color': '#ffcc33', 'line-width': 3 } },
            { id: 'w-draft-line', type: 'line', source: 'w-draft', paint: { 'line-color': '#ffcc33', 'line-width': 3, 'line-dasharray': [1.5, 1] } },
            { id: 'w-draft-pt', type: 'circle', source: 'w-draft', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 4, 'circle-color': '#ffcc33', 'circle-stroke-color': '#000', 'circle-stroke-width': 1 } },
          ],
        } as maplibregl.StyleSpecification
      },
    })
  }, [map, bm, picture, dronePic, data, fine, cset?.source, cset?.attribution]) // eslint-disable-line react-hooks/exhaustive-deps

  // New data: swap it into the sources without rebuilding the style.
  useEffect(() => {
    if (!map) return
    const go = () => { for (const [k, v] of Object.entries(sources)) (map.getSource(k) as maplibregl.GeoJSONSource | undefined)?.setData(v) }
    if (map.isStyleLoaded() && map.getSource('w-works')) go()
    else map.once('idle', go)
  }, [map, sources])

  // Fit the farm once the land's shape arrives.
  const fitted = useRef(false)
  useEffect(() => {
    if (!map || fitted.current || !terr?.bbox) return
    const [a, b, c, d] = terr.bbox
    map.fitBounds([[a, b], [c, d]], { padding: 60, maxZoom: 18, duration: 0 })
    fitted.current = true
  }, [map, terr])

  useEffect(() => {
    if (!map) return
    const vis = (id: string, on: boolean) => map.getLayer(id) && map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none')
    const go = () => {
      vis('w-contours', show.contours); vis('w-contour-lbl', show.contours && !fine); vis('w-streams', show.flow)
      vis('w-onto', show.onto); vis('w-own', show.own)
      if (map.getLayer('w-works-sel')) map.setFilter('w-works-sel', ['==', ['get', 'uid'], sel ?? ''])
      map.getCanvas().style.cursor = draft ? 'crosshair' : ''
    }
    if (map.isStyleLoaded()) go()
    else map.once('idle', go)
  }, [map, show, sel, draft, sources, fine])

  // Height labels along the drone or GLO-30 contours (HTML, so they show on every background, offline too).
  useEffect(() => {
    if (!map || !show.contours || !fine || !cset?.labels) return
    return contourLabels(map, cset.labels, lookOf(bm) === 'satellite')
  }, [map, show.contours, fine, cset, bm])

  return (
    <div className="plan-mapbox water-mapbox">
      <div ref={el} className="planmap-gl" />
      <BasemapPicker value={bm} onChange={setBm} picture={picture} wait={wait} droneWait={droneWait} drone={dronePic} flights={flights} flight={flight} onFlight={choose} />
      {!data && <p className="hint plan-nomap">The farm map is still loading.</p>}
    </div>
  )
}

/** A number that counts up when it appears. */
function Count({ to, fmt: f }: { to: number; fmt: (v: number) => string }) {
  const [v, setV] = useState(0)
  useEffect(() => {
    let raf = 0; const t0 = performance.now()
    const step = (t: number) => { const k = Math.min(1, (t - t0) / 900); setV(to * (1 - Math.pow(1 - k, 3))); if (k < 1) raf = requestAnimationFrame(step) }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [to])
  return <>{f(v)}</>
}

/** A ring: the share kept, drawn in. */
function Ring({ pct, label }: { pct: number; label: string }) {
  const r = 52, c = 2 * Math.PI * r
  return (
    <svg viewBox="0 0 130 130" className="w-ring" role="img" aria-label={`${pct}% ${label}`}>
      <circle cx="65" cy="65" r={r} className="w-ring-bg" />
      <circle cx="65" cy="65" r={r} className="w-ring-fg" strokeDasharray={c} style={{ ['--off' as string]: `${c * (1 - pct / 100)}` }} transform="rotate(-90 65 65)" />
      <text x="65" y="64" textAnchor="middle" className="w-ring-n">{pct}%</text>
      <text x="65" y="84" textAnchor="middle" className="w-ring-l">{label}</text>
    </svg>
  )
}

/** A tank that fills to its share of the biggest store, with a moving surface. */
function Tank({ label, value, share, icon }: { label: string; value: string; share: number; icon: string }) {
  return (
    <div className="w-tank" title={`${label}: ${value}`}>
      <div className="w-tank-body"><i style={{ height: `${Math.max(8, share * 100)}%` }}><span className="w-wave" /></i><em>{icon}</em></div>
      <b>{value}</b><span>{label}</span>
    </div>
  )
}

function Bars({ values, labels, unit, hi }: { values: number[]; labels: string[]; unit: string; hi?: boolean[] }) {
  const top = Math.max(1, ...values)
  return (
    <div className="w-bars">
      {values.map((v, i) => (
        <div key={i} className={`w-bar ${hi?.[i] ? 'hi' : ''}`} title={`${labels[i]}: ${Math.round(v).toLocaleString()} ${unit}`}>
          <i style={{ height: `${Math.max(2, (v / top) * 100)}%` }} /><span>{labels[i]}</span>
        </div>
      ))}
    </div>
  )
}

function WorkCard({ x, settings, onChanged, onClose }: { x: WaterWork; settings: Settings; onChanged: () => void; onClose: () => void }) {
  const ft = useUnits().length === 'ft'     // sizes are kept in metres; shown and typed as chosen in Settings
  const [err, setErr] = useState('')
  const [lvl, setLvl] = useState('')
  const save = (b: Record<string, unknown>) => saveWork(settings, { uid: x.uid, ...b }).then(onChanged).catch((e: Error) => setErr(e.message))
  const sizes = SIZES[x.kind] ?? []
  const last = x.readings.water_level_m
  return (
    <article className="fcard w-work">
      <header>
        <span className="w-dot" style={{ background: STATE_COLOUR[x.state] }} />
        <input className="w-name" defaultValue={x.name} key={x.uid + x.name} onBlur={(e) => e.target.value !== x.name && save({ name: e.target.value })} aria-label="Name" />
        <button className="link" onClick={onClose}>Close</button>
      </header>
      <p className="meta">{x.label}{x.length_m ? ` · ${x.length_m} m long` : ''}{x.area_m2 ? ` · ${x.area_m2} m²` : ''}{x.elev_m ? ` · ${x.elev_m} m above sea` : ''}</p>
      {x.kind !== 'roof' && (
        <div className="w-states" role="radiogroup" aria-label="Where it stands">
          {(['idea', 'planned', 'digging', 'built'] as WaterState[]).map((s) => (
            <button key={s} role="radio" aria-checked={x.state === s} className={x.state === s ? 'on' : ''} style={x.state === s ? { background: STATE_COLOUR[s] } : undefined} onClick={() => save({ state: s })}>{STATE_LABEL[s]}</button>
          ))}
        </div>
      )}
      {x.state === 'built' && x.kind !== 'roof' && (
        <label className="w-field">Built on <input type="date" defaultValue={x.built_on?.slice(0, 10) ?? ''} onBlur={(e) => save({ built_on: e.target.value })} /></label>
      )}
      <div className="w-sizes">
        {sizes.map(([k, label]) => {
          const inFeet = ft && k.endsWith('_m'), was = x.attrs[k] as number | undefined
          const shown = was == null ? '' : String(inFeet ? Math.round(was * 32.8084) / 10 : was)
          return (
            <label key={k} className="w-field">{inFeet ? label.replace('(m)', '(ft)') : label}
              <input type="number" min="0" step="any" defaultValue={shown} key={x.uid + k + shown}
                onBlur={(e) => shown !== e.target.value && save({ [k]: e.target.value === '' ? null : inFeet ? Math.round((Number(e.target.value) / 3.28084) * 1000) / 1000 : Number(e.target.value) })} />
            </label>)
        })}
      </div>
      {x.capacity_l != null && <p className="w-cap"><b>{litres(x.capacity_l)}</b> when full <span className="hint">({x.how})</span></p>}
      {x.capacity_l == null && x.how && <p className="hint">{x.how}</p>}
      {x.catchment_ha != null && (
        <p className="w-catchline">{x.catchment_ha} ha drains into it: about <b>{m3(x.inflow_m3)}</b> of run-off in a normal year
          {x.fills != null && x.fills > 0 ? `, enough to fill it ${x.fills >= 1 ? `${x.fills} times` : `${Math.round(x.fills * 100)}%`}` : ''}.</p>
      )}
      {['pond', 'well', 'tank', 'bund'].includes(x.kind) && x.state === 'built' && (
        <div className="w-reading">
          <span>Water level today {last ? <span className="hint">(last: {ft ? `${Math.round(last.value * 32.8084) / 10} ft` : `${last.value} m`} on {last.at.slice(0, 10)})</span> : null}</span>
          <input type="number" step="0.01" min="0" placeholder={ft ? 'feet of water' : 'metres of water'} value={lvl} onChange={(e) => setLvl(e.target.value)} />
          <button className="ghost small" disabled={lvl === ''} onClick={() => addWaterReading(settings, x.uid, { metric: 'water_level_m', value: ft ? Math.round((Number(lvl) / 3.28084) * 1000) / 1000 : Number(lvl) }).then(() => { setLvl(''); onChanged() }).catch((e: Error) => setErr(e.message))}>Save</button>
        </div>
      )}
      <textarea className="w-notes" placeholder="Notes: who dug it, what it cost, how it held in the rains…" defaultValue={x.notes ?? ''} key={x.uid + 'n'} onBlur={(e) => e.target.value !== (x.notes ?? '') && save({ notes: e.target.value })} />
      {err && <p className="err">{err}</p>}
      {x.kind !== 'roof' && (
        <button className="ghost small danger" onClick={async () => { if (await ask(`Delete "${x.name}"? It is marked deleted in the farm file, not erased.`)) { await dropWork(settings, x.uid); onClose(); onChanged() } }}>Delete</button>
      )}
    </article>
  )
}

export function WaterPage({ settings, live, data }: { settings: Settings; live: boolean; data: FarmData | null }) {
  const [w, setW] = useState<WaterSummary | null>(null)
  const [terr, setTerr] = useState<WaterTerrain | null>(null)
  const [files, setFiles] = useState<Awaited<ReturnType<typeof getContourFiles>> | null>(null)
  const [drawing, setDrawing] = useState('')
  const [own, setOwn] = useState<GeoJSON.FeatureCollection[]>([])
  const [err, setErr] = useState('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [len, setLen] = useState(40)
  const [sel, setSel] = useState<string | null>(null)
  const [catchment, setCatchment] = useState<Catchment | null>(null)
  const [every, setEvery] = useState(2)
  const [cset, setCset] = useState<ContourSet | null>(null)
  const [cEvery, setCEvery] = useState<number | null>(null)
  const tick = useDroneTick()
  const [show, setShow] = useState<Record<string, boolean>>({ contours: true, flow: true, onto: true, own: true })
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => getWater(settings).then(setW).catch((e: Error) => setErr(e.message)), [settings])
  const loadFiles = useCallback(async () => {
    const f = await getContourFiles(settings)
    setFiles(f)
    setOwn(await Promise.all(f.contours.map((c) => getContourGeo(settings, c.doc_uid).catch(() => fc([])))))
  }, [settings])
  useEffect(() => { if (live) { setErr(''); load(); loadFiles().catch((e: Error) => setErr(e.message)) } }, [live, load, loadFiles])
  // The land's shape is worked out once on the farm computer (the first time it fetches the elevation tiles).
  useEffect(() => {
    if (!live) return
    let stop = false
    const poll = async () => {
      try {
        const t = await getTerrain(settings, every)
        if (stop) return
        setTerr(t)
        if (t.contours) { load(); return }
        if (t.terrain.problem) return
      } catch (e) { if (!stop) setErr((e as Error).message); return }
      setTimeout(poll, 2500)
    }
    poll()
    return () => { stop = true }
  }, [live, settings, every, load])

  const [again, setAgain] = useState(0)
  // Contours from the best elevation the farm has (a drone survey, else Copernicus GLO-30); while GLO-30 is being
  // read, look again every few seconds, then tell the farm map too.
  useEffect(() => {
    if (!live) return
    let stop = false
    let wasBusy = false
    const poll = async () => {
      try {
        const c = await getContours(settings, cEvery)
        if (stop) return
        setCset(c)
        if (c.elevation.busy) { wasBusy = true; setTimeout(poll, 2500); return }
        if (wasBusy) droneChanged()
      } catch (e) { if (!stop) setErr((e as Error).message) }
    }
    poll()
    return () => { stop = true }
  }, [live, settings, cEvery, tick, again])
  const getRough = async () => {
    try { await fetchElevation(settings); setCset((c) => c && { ...c, elevation: { ...c.elevation, busy: true, problem: null } }); setCEvery(null); setTimeout(() => setAgain((n) => n + 1), 1500) } catch (e) { setErr((e as Error).message) }
  }
  const elevBusy = !!cset?.elevation.busy

  const tool = draft ? TOOLS.find((t) => t.kind === draft.kind)! : null
  const finish = async () => {
    if (!draft) return
    const g = geomOf(draft)
    if (!g) return
    setBusy(true)
    try {
      const n = (w?.works.filter((x) => x.kind === draft.kind).length ?? 0) + 1
      const made = await saveWork(settings, { kind: draft.kind, geometry: g, state: 'planned', name: `${tool!.label} ${n}` })
      setDraft(null)
      await load()
      setSel(made.uid)
    } catch (e) { setErr((e as Error).message) }
    setBusy(false)
  }
  const onLevel = async (lon: number, lat: number) => {
    try {
      const l = await levelLine(settings, lon, lat, len)
      if (!l.coordinates) { setErr('The land\'s shape is still being worked out. Try again in a moment.'); return }
      setDraft((d) => d && { ...d, line: l.coordinates, elev: l.elev_m, pts: [[lon, lat]] })
    } catch (e) { setErr((e as Error).message) }
  }
  const onCatch = async (lon: number, lat: number) => {
    try { setCatchment(await catchmentAt(settings, lon, lat)) } catch (e) { setErr((e as Error).message) }
  }
  const setting = (b: Record<string, unknown>) => saveWaterSettings(settings, b).then(load).catch((e: Error) => setErr(e.message))

  const u = fmt(useUnits())
  if (!live) return <div className="page"><p className="hint">Connect to the farm computer to plan water.</p></div>
  const selected = w?.works.find((x) => x.uid === sel) ?? null
  const ws = w?.watering
  const bt = ws?.by_temperature   // the same plan from temperature alone, shown beside it
  const byState = (s: WaterState) => (w?.works ?? []).filter((x) => x.kind !== 'roof' && x.state === s)

  return (
    <div className="page water">
      <section className="w-hero">
        <div className="w-tile blue"><span className="w-ico">💧</span><b>{w ? <Count to={w.storage.built_l} fmt={litres} /> : '–'}</b><span>stored when full</span>
          {w && w.storage.planned_l > 0 && <em>+{litres(w.storage.planned_l)} planned</em>}</div>
        <div className="w-tile sky"><span className="w-ico">🏠</span><b>{w ? <Count to={w.roof.litres_year} fmt={litres} /> : '–'}</b><span>roofs can catch a year</span>
          {w && <em>{u.m2(w.roof.m2)} of roof at {u.rain(w.roof.rain_mm)}</em>}</div>
        <div className="w-tile green"><span className="w-ico">🌱</span><b>{w?.land.kept_pct != null ? <Count to={w.land.kept_pct} fmt={(v) => `${v.toFixed(1)}%`} /> : '–'}</b><span>of the rain stays on the land</span>
          {w && <em>{m3(w.land.kept_m3)} of {m3(w.land.rain_m3)} in the last 12 months</em>}</div>
        <div className={`w-tile ${ws?.lasts_days != null ? 'red' : 'sun'}`}><span className="w-ico">{!ws ? '💧' : ws.lasts_days != null ? '⚠️' : '☀️'}</span>
          <b>{ws ? (ws.lasts_days != null ? `${ws.lasts_days} days` : ws.rains_month ? `Until ${MONTHS[ws.rains_month - 1]}` : '–') : '–'}</b>
          <span>{!ws ? 'how long the stored water lasts' : ws.lasts_days != null ? 'the stored water lasts' : 'the stored water lasts, to the rains'}</span>
          {ws && <em>{litres(ws.need_l_day_now)} a day for {ws.plants_watered} young plants</em>}</div>
        <div className="w-tile leaf"><span className="w-ico">🌳</span><b>{w ? <Count to={w.carbon.total_t_co2} fmt={(v) => `${Math.round(v)} t`} /> : '–'}</b><span>CO₂ held in soil and plants</span>
          {w && <em>+{w.carbon.yearly_t_co2} t a year from the plants</em>}</div>
      </section>
      {err && <p className="err" onClick={() => setErr('')}>{err}</p>}

      <section className="w-planner">
        <div className="w-tools">
          <p className="eyebrow">Add to the plan</p>
          <div className="w-toolgrid">
            {TOOLS.map((t) => (
              <button key={t.kind} className={`w-tool ${draft?.kind === t.kind ? 'on' : ''}`} title={t.tip}
                onClick={() => { setSel(null); setDraft(draft?.kind === t.kind ? null : { kind: t.kind, pts: [] }) }}>
                <i>{t.icon}</i>{t.label}
              </button>
            ))}
          </div>
          {draft && tool && (
            <div className="w-drawing">
              <p>{draft.level ? 'Click one spot: a level line runs through it along the contour.' : tool.draw === 'point' ? 'Click where it goes.' : tool.draw === 'line' ? 'Click along its line, then Save.' : 'Click around its edge, then Save.'}</p>
              <p className="hint">{tool.tip}</p>
              {(draft.kind === 'swale' || draft.kind === 'trench') && (
                <label className="w-level">
                  <input type="checkbox" checked={!!draft.level} disabled={!terr?.contours} onChange={(e) => setDraft({ ...draft, level: e.target.checked, line: undefined, pts: [] })} />
                  Follow the contour, <input type="number" min="4" max="300" value={len} onChange={(e) => setLen(Number(e.target.value) || 40)} /> m long
                </label>
              )}
              {draft.elev != null && <p className="hint">On contour at {draft.elev} m. Rough: the public elevation is a 30 m grid, so peg it on the ground with an A-frame or water level before digging.</p>}
              <div className="w-drawbtns">
                <button className="solid" disabled={busy || !geomOf(draft)} onClick={finish}>Save as planned</button>
                {draft.pts.length > 0 && !draft.level && <button className="ghost" onClick={() => setDraft({ ...draft, pts: draft.pts.slice(0, -1) })}>Undo point</button>}
                <button className="ghost" onClick={() => setDraft(null)}>Cancel</button>
              </div>
            </div>
          )}
          <p className="eyebrow">On the map</p>
          {cset?.source ? (
            <label className="w-toggle"><input type="checkbox" checked={show.contours} onChange={(e) => setShow({ ...show, contours: e.target.checked })} /> Contours every
              <select value={cset.every_m} onChange={(e) => setCEvery(Number(e.target.value))}>{(cset.choices ?? []).map((v) => <option key={v} value={v}>{v} m{v === cset.auto_every_m ? ' (suits this land)' : ''}</option>)}</select></label>
          ) : (
            <label className="w-toggle"><input type="checkbox" checked={show.contours} onChange={(e) => setShow({ ...show, contours: e.target.checked })} /> Contours every
              <select value={every} onChange={(e) => setEvery(Number(e.target.value))}>{[1, 2, 5, 10].map((v) => <option key={v} value={v}>{v} m</option>)}</select></label>
          )}
          {cset?.source && <p className="hint w-contour-about">{cset.about}</p>}
          {cset?.source === 'glo30' && <p className="hint w-contour-about w-credit">Contours {cset.attribution?.replace(/^Contours /, '')}. {cset.no_liability}.</p>}
          {cset && !cset.source && (
            <div className="w-contour-about">
              <p className="hint">These contours come from the old 30 m terrain tiles. For a clearer guide to the slope, read Copernicus GLO-30 once (free, about 300 KB). For 1 m lines, import a drone survey with its surface model on Land over time.</p>
              <button className="ghost small" onClick={getRough} disabled={elevBusy} aria-busy={elevBusy}>{elevBusy ? 'Reading GLO-30…' : 'Get rough contours (GLO-30)'}</button>
              {cset.elevation.problem && <p className="hint">That didn't work: {cset.elevation.problem}</p>}
            </div>
          )}
          <label className="w-toggle"><input type="checkbox" checked={show.flow} onChange={(e) => setShow({ ...show, flow: e.target.checked })} /> <i className="sw flow" /> Where water flows</label>
          <label className="w-toggle"><input type="checkbox" checked={show.onto} onChange={(e) => setShow({ ...show, onto: e.target.checked })} /> <i className="sw onto" /> Land that drains onto the farm</label>
          {own.length > 0 && <label className="w-toggle"><input type="checkbox" checked={show.own} onChange={(e) => setShow({ ...show, own: e.target.checked })} /> <i className="sw own" /> Your surveyed contours</label>}
          <p className="hint">Shift-click anywhere to see what drains into that spot.</p>
          {terr && !terr.contours && <p className="hint">{terr.terrain.problem ? `The land's shape couldn't be fetched: ${terr.terrain.problem}` : 'Working out the land\'s shape from public elevation data… (once; it takes about 20 seconds the first time)'}</p>}
          {catchment && (
            <div className="w-catch">
              <b>{catchment.ha} ha drains to this spot</b>
              <p>About {m3(catchment.inflow_m3)} of run-off in a normal year. Ground {catchment.elev_m} m above sea{catchment.slope_pct != null ? `, slope ${catchment.slope_pct}%` : ''}.{catchment.edge ? ' It reaches past the edge of the elevation data, so it is larger than shown.' : ''}</p>
              <button className="link" onClick={() => setCatchment(null)}>Clear</button>
            </div>
          )}
        </div>
        <WaterMap data={data} settings={settings} w={w} terr={terr} cset={cset} own={own} show={show} draft={draft} setDraft={setDraft} sel={sel} setSel={setSel}
          catchment={catchment} onLevel={onLevel} onCatch={onCatch} />
        <div className="w-side">
          {selected ? <WorkCard x={selected} settings={settings} onChanged={load} onClose={() => setSel(null)} /> : (
            <div className="w-works">
              {(['built', 'digging', 'planned', 'idea'] as WaterState[]).map((s) => byState(s).length > 0 && (
                <div key={s}>
                  <p className="eyebrow" style={{ color: STATE_COLOUR[s] }}>{STATE_LABEL[s]} · {byState(s).length}</p>
                  {byState(s).map((x) => (
                    <button key={x.uid} className="w-row" onClick={() => setSel(x.uid)}>
                      <span>{TOOLS.find((t) => t.kind === x.kind)?.icon ?? '•'} {x.name}</span>
                      <em>{x.capacity_l ? litres(x.capacity_l) : x.label}</em>
                    </button>
                  ))}
                </div>
              ))}
              {w && w.terrain.onto && (
                <p className="w-onto">About <b>{w.terrain.onto.ha} ha</b> of land above the farm drains onto it, giving about <b>{m3(w.terrain.onto.runoff_m3)}</b> of run-off in a normal year. Swales, trenches and check dams across those flow lines slow it down and soak it in.</p>
              )}
            </div>
          )}
        </div>
      </section>

      {w && ws && (
        <section className="w-cards">
          <article className="fcard w-card">
            <h3>Dry season watering</h3>
            <p className="w-big">{span(ws.need_l_day_now, bt?.need_l_day_now)} <span>a day now</span> · {span(ws.need_l_day_peak, bt?.need_l_day_peak)} <span>at the hottest</span></p>
            {bt && <p className="hint">From sunlight, humidity and temperature: <b>{litres(ws.need_l_day_now)}</b> a day now, {litres(ws.need_l_day_peak)} at the hottest.
              From temperature alone, as before: <b>{litres(bt.need_l_day_now)}</b> and {litres(bt.need_l_day_peak)}.</p>}
            <div className="w-season">
              {ws.months.map((x) => <span key={x.month} className={`w-mon ${x.dry ? 'dry' : 'wet'} ${x.month === new Date().getMonth() + 1 ? 'now' : ''} ${x.month === ws.rains_month ? 'rains' : ''}`}
                title={`${MONTHS[x.month - 1]}: ${x.rain_mm != null ? u.rain(x.rain_mm) : '–'} rain, ${litres(x.need_l_day)} a day${bt ? ` (${litres(bt.months[x.month - 1]?.need_l_day)} from temperature alone)` : ''}`}>
                <i>{x.month === ws.rains_month ? '🌧️' : x.dry ? '☀️' : '💧'}</i>{MONTHS[x.month - 1]}</span>)}
            </div>
            <div className={`w-lasts ${ws.lasts_days != null ? 'short' : ''}`}>
              <i style={{ width: ws.lasts_days != null && ws.need_until_rains_l ? `${Math.max(6, Math.min(100, (ws.stored_l / ws.need_until_rains_l) * 100))}%` : '100%' }} />
              <span>{ws.lasts_days != null ? `Water runs out ${dayOf(ws.runs_out_on!)}` : `Enough water to the rains${ws.rains_month ? ` in ${MONTHS[ws.rains_month - 1]}` : ''}`}</span>
            </div>
            <p>Water about <b>every {ws.every_days} days</b>, about <b>{litres(ws.per_watering_l)}</b> each time, for {ws.plants_watered} young plants (of {ws.plants}).
              {bt && (bt.every_days !== ws.every_days || Math.round(bt.per_watering_l) !== Math.round(ws.per_watering_l)) && <> From temperature alone: every {bt.every_days} days, about {litres(bt.per_watering_l)} each time.</>}</p>
            <p>{ws.lasts_days != null
              ? <>The stored water runs out in about <b>{ws.lasts_days} days</b>, around {dayOf(ws.runs_out_on!)}: short by {litres(ws.short_l)} before the rains.</>
              : <>The stored water ({litres(ws.stored_l)}) lasts until the rains{ws.rains_month ? <> in <b>{MONTHS[ws.rains_month - 1]}</b></> : ''}: the plants need about {litres(ws.need_until_rains_l - ws.pond_evap_l)} and the ponds lose about {litres(ws.pond_evap_l)} to the sun.</>}
              {bt && bt.lasts_days !== ws.lasts_days && (bt.lasts_days != null
                ? <> From temperature alone it would run out around {dayOf(bt.runs_out_on!)}, short by {litres(bt.short_l)}.</>
                : <> From temperature alone it would last to the rains.</>)}</p>
            {ws.store_notes.length > 0 && <p className="hint">{ws.store_notes.join(' · ')}</p>}
            <Bars values={ws.months.map((x) => x.need_l_day)} labels={MONTHS} unit="L a day" hi={ws.months.map((x) => x.dry)} />
            <div className="w-sets">
              <label>Soil <select value={w.settings.soil} onChange={(e) => setting({ soil: e.target.value })}>{Object.entries(w.settings.soils).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
              <label>Watering <select value={w.settings.method} onChange={(e) => setting({ method: e.target.value })}>{Object.entries(w.settings.methods).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
              <label>Stop watering after <select value={w.settings.own_roots_after} onChange={(e) => setting({ own_roots_after: Number(e.target.value) })}>{[1, 2, 3, 4, 5, 7, 10].map((v) => <option key={v} value={v}>{v} years</option>)}</select></label>
            </div>
            <details className="w-how"><summary>How it's worked out</summary>{ws.how.map((h, i) => <p key={i}>{h}</p>)}</details>
          </article>

          <article className="fcard w-card">
            <h3>Rain the land keeps</h3>
            <div className="w-keep">
              <Ring pct={Math.round(w.land.kept_pct ?? 0)} label="stays on the land" />
              <div>
                <p className="w-big">{u.rain(w.land.rain_mm)} <span>of rain in the last year</span></p>
                <p className="w-usual">A usual year: <b>{u.rain(w.land.normal_mm)}</b>{w.climate?.online ? <span className="w-src nasa">with NASA's estimate, {w.climate.normal_from.split(':')[0]}</span> : <span className="w-src station">station only</span>}</p>
                {w.climate?.station_only && w.climate.station_only.normal_year_mm !== w.land.normal_mm && (
                  <p className="w-usual">Station alone: <b>{u.rain(w.climate.station_only.normal_year_mm)}</b> <span className="w-src station">{w.climate.station_only.normal_from.split(':')[0]}</span>
                    <span className="w-diff">{w.land.normal_mm > w.climate.station_only.normal_year_mm ? '+' : ''}{Math.round(100 * (w.land.normal_mm - w.climate.station_only.normal_year_mm) / Math.max(1, w.climate.station_only.normal_year_mm))}%</span></p>
                )}
              </div>
            </div>
            <div className="w-compare">
              {[['If the land were bare', w.land.runoff_bare_m3], ['Runs off now', w.land.runoff_cover_m3], ['Caught by the earthworks', w.land.caught_m3], ['Leaves the farm', w.land.leaves_m3]].map(([l, v]) => (
                <div key={l as string}><span>{l}</span><i style={{ width: `${Math.max(1, ((v as number) / Math.max(1, w.land.runoff_bare_m3)) * 100)}%` }} /><b>{m3(v as number)}</b></div>
              ))}
            </div>
            <p><b>{m3(w.land.kept_m3)}</b> soaks in or is stored on {w.land.ha} ha, that's <b>{w.land.kept_pct}%</b> of the rain.{w.land.kept_with_plan_m3 > w.land.kept_m3 ? ` With everything planned built: ${m3(w.land.kept_with_plan_m3)}.` : ''}</p>
            <label className="w-field">The land is mostly <select value={w.settings.cover} onChange={(e) => setting({ cover: e.target.value })}>{Object.entries(w.settings.covers).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <details className="w-how"><summary>How it's worked out</summary><p>{w.land.how}</p><p>Rain: {w.land.rain_from}.</p></details>
          </article>

          <article className="fcard w-card">
            <h3>Rooftop harvest</h3>
            <p className="w-big">{litres(w.roof.litres_year)} <span>a year caught from {u.m2(w.roof.m2)}</span></p>
            {w.roof.wasted_l > 0 && <p className="w-waste">💧 <b>{litres(w.roof.wasted_l)}</b> a year runs off the roofs that aren't caught: {Math.round(100 * w.roof.wasted_l / Math.max(1, w.roof.potential_l))}% of what all {u.m2(w.roof.all_m2)} of roof could give.</p>}
            {w.roof.roofs.map((r) => (
              <div key={r.uid} className={`w-roof ${r.same_as ? 'same' : r.harvest ? 'on' : 'off'}`}>
                <label className="w-roof-top">
                  <input type="checkbox" checked={r.harvest} disabled={!!r.same_as} onChange={(e) => saveWork(settings, { uid: r.uid, harvest: e.target.checked }).then(load)} />
                  <span>{r.name} <em>{u.m2(r.m2)}</em></span>
                  <span className="w-roof-l">{r.same_as ? 'not counted' : `${litres(r.litres_year)} a year · ${r.harvest ? 'caught' : 'goes to waste'}`}</span>
                </label>
                {r.same_as ? <p className="w-roof-note">The same as “{w.roof.roofs.find((x) => x.uid === r.same_as)?.name ?? 'another roof'}”, drawn twice on the map, so it isn't counted again.</p> : (
                  <ul className="w-roof-parts">{r.parts.map((p, i) => (
                    <li key={i}>
                      <span>{p.from === 'map' ? 'Outline on the map' : p.name} · {u.m2(p.m2)}</span>
                      <select value={r.material_set ? p.surface : ''} onChange={(e) => {
                        const v = e.target.value
                        const body = p.from === 'map' ? { uid: r.uid, roof_surface: v || null }
                          : { uid: r.uid, roof_parts: r.parts.map((q, j) => ({ name: q.name, m2: q.m2, surface: j === i ? v : q.surface })) }
                        void saveWork(settings, body as never).then(load)
                      }}>
                        {!r.material_set && <option value="">Material not set (taken as {Math.round(w.roof.surfaces.concrete.coeff * 100)}%)</option>}
                        {Object.entries(w.roof.surfaces).map(([k, v]) => <option key={k} value={k}>{v.label} ({Math.round(v.coeff * 100)}%)</option>)}
                      </select>
                    </li>
                  ))}</ul>
                )}
                {!r.same_as && r.area_from && r.parts[0]?.from === 'measured' && <p className="w-roof-note">Measured from {r.area_from}.{r.map_m2 ? ` The outline on the map is ${u.m2(r.map_m2)}.` : ''}</p>}
              </div>
            ))}
            <Bars values={w.roof.monthly.map((x) => x.roof_l)} labels={MONTHS} unit="L" />
            {w.roof.years.length > 0 && (
              <table className="w-roof-years">
                <thead><tr><th>Year</th><th>Rain</th><th>All roofs could give</th><th>Caught</th><th>Went to waste</th></tr></thead>
                <tbody>{w.roof.years.map((y) => (
                  <tr key={y.year}><td>{y.year}{y.partial ? '*' : ''}</td><td>{u.rain(y.rain_mm)}</td><td>{litres(y.potential_l)}</td><td>{litres(y.caught_l)}</td><td className={y.wasted_l ? 'waste' : ''}>{litres(y.wasted_l)}</td></tr>
                ))}</tbody>
              </table>
            )}
            {w.roof.years.some((y) => y.partial) && <p className="hint">* only part of the year on record.</p>}
            <p className="hint">Each roof's area (as seen from above) × the share its material sheds × the rain that fell, less the first millimetre of each new rain (the first flush). Tick the roofs whose gutters run to a tank or sump. Roofs are buildings on the farm map. Since records began, about <b>{litres(w.roof.wasted_since_l)}</b> ran off the roofs not caught.</p>
          </article>

          <article className="fcard w-card">
            <h3>What the farm stores</h3>
            <div className="w-tanks">
              {Object.entries(w.storage.by_kind).filter(([, v]) => v > 0).map(([k, v]) => (
                <Tank key={k} label={TOOLS.find((t) => t.kind === k)?.label ?? k} value={litres(v)} icon={{ pond: '🪷', well: '🪣', tank: '🛢️', bund: '🧱', pit: '🕳️' }[k] ?? '💧'}
                  share={v / Math.max(1, ...Object.values(w.storage.by_kind))} />
              ))}
            </div>
            <p className="w-line total"><span>Built, when full</span><b>{litres(w.storage.built_l)}</b></p>
            {w.storage.planned_l > 0 && <p className="w-line"><span>Planned</span><b>{litres(w.storage.planned_l)}</b></p>}
            <p className="w-line"><span>Earthworks that hold a storm</span><b>{m3(w.storage.earthworks_built_m3)}</b></p>
            {w.storage.earthworks_planned_m3 > 0 && <p className="w-line"><span>…more when the plan is built</span><b>{m3(w.storage.earthworks_planned_m3)}</b></p>}
            <p className="hint">Add sizes to each work to sharpen these; a level reading on a pond or tank counts what's really in it.</p>
          </article>

          <article className="fcard w-card">
            <h3>Carbon the land holds</h3>
            <p className="w-big">{w.carbon.total_t_co2} t CO₂ <span>≈ {Math.round(w.carbon.total_t_co2 / 4.6)} cars off the road for a year</span></p>
            <div className="w-split">
              <i className="soil" style={{ flex: w.carbon.soil_t_co2 }}>🟫 soil</i>
              <i className="plants" style={{ flex: Math.max(w.carbon.plants_t_co2, w.carbon.total_t_co2 * 0.08) }}>🌿 plants</i>
            </div>
            <p className="w-line"><span>In the top 30 cm of soil</span><b>{w.carbon.soil_t_co2} t</b></p>
            <p className="w-line"><span>In the {w.carbon.plants} plants put in</span><b>{w.carbon.plants_t_co2} t</b></p>
            <p className="w-line"><span>Added each year as they grow</span><b>+{w.carbon.yearly_t_co2} t</b></p>
            <details className="w-how"><summary>How it's worked out</summary>{w.carbon.how.map((h, i) => <p key={i}>{h}</p>)}</details>
          </article>

          <article className="fcard w-card w-contours">
            <h3>⛰️ Your contour maps</h3>
            {files?.contours.map((c) => (
              <div key={c.doc_uid} className="wc-row on">
                <span className="wc-ico">✓</span>
                <div><b>{c.title}</b><small>{c.lines} lines · {c.low}–{c.high} {c.unit}{c.interval ? ` · every ${c.interval} ${c.unit}` : ''}</small></div>
                <button className="wc-btn off" onClick={async () => { if (await ask(`Stop drawing "${c.title}" on the water map? The paper stays in Farm papers.`, 'Stop drawing')) { await dropContours(settings, c.doc_uid); loadFiles() } }}>Hide</button>
              </div>
            ))}
            {files?.files.filter((f) => !files.contours.some((c) => c.doc_uid === f.uid) && f.contours !== false && !f.same_as).map((f) => (
              <div key={f.uid} className="wc-row">
                <span className="wc-ico">{f.same_as ? '⧉' : '+'}</span>
                <div><b>{f.title}</b><small>{f.same_as ? `Same lines as "${f.same_as}"` : f.lines ? `${f.lines} lines · ${f.low}–${f.high} ${f.unit}` : f.name}</small></div>
                <button className="wc-btn" disabled={drawing === f.uid} onClick={() => { setDrawing(f.uid); drawContours(settings, f.uid).then(loadFiles).catch((e: Error) => setErr(e.message)).finally(() => setDrawing('')) }}>
                  {drawing === f.uid ? 'Drawing…' : 'Draw on map'}</button>
              </div>
            ))}
            {files && files.files.some((f) => f.same_as && !files.contours.some((c) => c.doc_uid === f.uid)) && (
              <p className="hint">Copies of maps already drawn: {files.files.filter((f) => f.same_as && !files.contours.some((c) => c.doc_uid === f.uid)).map((f) => f.title).join(', ')}.</p>
            )}
            {files && files.files.some((f) => f.contours === false) && (
              <p className="hint">Not contour maps (no lines with heights): {files.files.filter((f) => f.contours === false).map((f) => f.title).join(', ')}. They stay in Farm papers.</p>
            )}
            {files && !files.files.length && <p className="hint">Upload a contour map (KML or KMZ) in Farm papers, and it can be drawn here.</p>}
            <p className="hint">{w.sources.join(' ')}</p>
          </article>
        </section>
      )}
      {w && <RainHarvest settings={settings} roofs={w.roof.roofs} />}
    </div>
  )
}
