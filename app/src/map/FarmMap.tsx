// The farm map: look, filter, draw, reshape, split, join, measure, plant, move, undo; crowns, colours, 3D and a time
// slider. Like a small GIS for one farm. Every shape is saved through the engine, which keeps each earlier version.
import { KEY } from '../lib/paths'
import { memo, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import * as maplibregl from 'maplibre-gl'
import { baseStyle, lookOf, useAgain, useDrone, useDroneTick, useSatellite, type Basemap } from '../basemaps'
import { localDay } from '../lib/day'
import { followScale, fmt, land, LAND_UNITS, setUnits, useUnits } from '../lib/units'
import { undoChange, type ChangeNote, mapKinds, mapTimeline, mergeAreas, findSurveyKgis, readOutlines, saveShape, splitArea, type FileOutline,
  type Geom, type Kinds, type MapTable, type Settings, type ShapeRef, type TimeSpan } from '../farm'
import type { FarmData, Feature } from '../types'
import { BasemapPicker } from './Basemaps'
import { Editor, type DrawKind } from './editor'
import { bounds, cantRedraw, join, measure, middle, pieces } from './geo'
import { build, COLOUR_BY, filtersToKeep, keptFilters, kindsOf, legend, type ColourBy, type Filters, type P } from './look'
import { MapFilters, type SavedView } from './Filters'
import { ShapePanel } from './ShapePanel'
import { AreaDrawer } from './AreaDrawer'
import { GroveSuggest } from './GroveSuggest'
import { CLICKABLE, SOURCE_NAMES, withFarmMap } from './style'
import { plantIcons } from './plantIcons'
import { ThreeDHint } from './ThreeDHint'
import { PlaceSearch } from './PlaceSearch'
import { NewPlant } from '../plant/NewPlant'
import { getContours, type ContourSet } from './drone'
import Placer, { type Placeable } from './Placer'
import { openSketch } from './sketch'
import { contourLabels, contourPaint, contourSummary } from './contourLabels'

type Tool = 'look' | 'area' | 'line' | 'point' | 'plant' | 'move' | 'measure' | 'measure-area' | 'reshape' | 'split' | 'join' | 'drawfor'
type UndoOp = { table: MapTable; uid: string; kind: 'changed' | 'created' | 'removed' }
/** One step of the map's Undo: the farm's own numbers for what was saved, so undo and redo put back exactly what that
 *  save changed (the shape, and what is filed under it), however often they are pressed. */
type Step = { label: string; changes: number[] }
/** The saves that draw or change a shape: the map names these steps itself, once the whole of it is saved. */
const SHAPE_SAVE = /^\/map\/(shapes|split|merge)\b/
/** Plants' labels show from this zoom in (about 30 m across a laptop screen), and at most this many at once. */
const PLANT_LABEL_ZOOM = 18
const PLANT_LABELS_MAX = 400

export type Pick = { item: string; summary: string; kind: string; count: number; area: string | null; candidates: string[]; chosen: string[] }

const TOOL_HINT: Partial<Record<Tool, string>> = {
  area: 'Click each corner; click the first corner again (or double-click) to finish. Corners snap to nearby shapes.',
  line: 'Click along the line; double-click to finish.',
  point: 'Click where it is.',
  plant: 'Click where the plant is.',
  move: 'Drag a plant or a point to where it really is.',
  measure: 'Click along what you want to measure; double-click to finish. Nothing is saved.',
  'measure-area': 'Click around the area; click the first corner to finish. Nothing is saved.',
  reshape: 'Drag a corner to move it; drag a small middle dot to add a corner; right-click a corner to remove it; drag inside to move it all.',
  split: 'Draw a line from outside the area, right across it, to outside again; double-click to finish.',
  join: 'Click the areas to join to it (they must touch), then press Join.',
  drawfor: 'Click each corner of it; click the first corner again to finish.',
}
const today = () => localDay()

export type PlantAct = 'add' | 'height' | 'edit' | 'name' | 'harvest'

/** The list as it was while it holds the very same things: what hangs on it is then left alone. */
function useSame<T>(now: T[]): T[] {
  const [kept, setKept] = useState(now)
  if (kept === now || (kept.length === now.length && kept.every((x, i) => x === now[i]))) return kept
  setKept(now)
  return now
}

/** Behind another page the map stands still; what changed meanwhile is drawn once, when it is opened again. */
export const FarmMap = memo(TheMap, (was, now) => !was.visible && !now.visible)

function TheMap({ data, settings, live, visible, selected, onPlant, shape, onShape, pick, onPickTap, pickBar, onChanged, onMap, storyPanel, onPlantAct, recent }: {
  data: FarmData; settings: Settings; live: boolean; visible: boolean
  selected: string | null; onPlant: (uid: string | null) => void
  shape: ShapeRef | null; onShape: (r: ShapeRef | null) => void
  pick: Pick | null; onPickTap: (uid: string) => void; pickBar: ReactNode
  onChanged: () => void; onMap?: (m: maplibregl.Map | null) => void; storyPanel: ReactNode
  /** right-click a plant: do something with it straight away */ onPlantAct?: (uid: string, act: PlantAct) => void
  /** plants opened lately, newest first */ recent?: string[]
}) {
  const u = useUnits()
  const f = fmt(u)
  const el = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const editor = useRef<Editor | null>(null)
  const fitted = useRef(false)
  const [basemap, setBasemap] = useState<Basemap>(() => (localStorage.getItem('farmstories.basemap') as Basemap) || 'plain')
  const [filters, setFiltersRaw] = useState<Filters>(() => keptFilters(localStorage.getItem('farmstories.mapfilters')))
  const setFilters = (x: Filters) => { setFiltersRaw(x); localStorage.setItem('farmstories.mapfilters', filtersToKeep(x)) }
  const [colourBy, setColourByRaw] = useState<ColourBy>(() => (localStorage.getItem('farmstories.colourby') as ColourBy) || 'layer')
  const setColourBy = (c: ColourBy) => { setColourByRaw(c); localStorage.setItem('farmstories.colourby', c) }
  const [views, setViews] = useState<SavedView[]>(() => { try { return JSON.parse(localStorage.getItem('farmstories.mapviews') || '[]') } catch { return [] } })
  const [panel, setPanel] = useState(() => localStorage.getItem('farmstories.mappanel') !== 'closed')
  // the right-click menu: a plant or a shape, where the mouse was
  const [menu, setMenu] = useState<{ x: number; y: number; uid: string; shape?: { table: 'spots' | 'lines' | 'areas'; uid: string; name: string } } | null>(null)
  const [drawer, setDrawer] = useState(false)
  const [keyOpen, setKeyOpen] = useState(() => localStorage.getItem('farmstories.mapkey') !== 'folded')
  const [threeD, setThreeD] = useState(false)
  // View only: look around, open stories, measure; nothing on the map can be drawn, moved, reshaped or undone.
  const [viewOnly, setViewOnlyRaw] = useState(() => localStorage.getItem('farmstories.mapview') === 'only')
  // Crowns: each plant drawn as a circle of about its canopy's size. Some like them off, to see the ground and the icons.
  const [crowns, setCrownsRaw] = useState(() => localStorage.getItem('farmstories.crowns') !== 'off')
  const setCrowns = (on: boolean) => { setCrownsRaw(on); localStorage.setItem('farmstories.crowns', on ? 'on' : 'off') }
  const [timeOn, setTimeOn] = useState(false)
  const [timeAt, setTimeAt] = useState(today())
  const [playing, setPlaying] = useState(false)
  const [spans, setSpans] = useState<TimeSpan[] | null>(null)
  const [tool, setTool] = useState<Tool>('look')
  const [toolFor, setToolFor] = useState<{ uid: string; layer: string; name: string | null } | null>(null)
  const [draftSize, setDraftSize] = useState<string>('')
  const [newShape, setNewShape] = useState<{ table: MapTable; geometry: Geom } | null>(null)
  const [newPlant, setNewPlant] = useState<{ lon: number; lat: number } | null>(null)
  // outlines read from a KML, KMZ or GeoJSON file: a list to pick from, then the one picked, saved like a drawn area
  const [fileOutlines, setFileOutlines] = useState<{ outlines: FileOutline[]; notes: string[] } | null>(null)
  const [fromFile, setFromFile] = useState<{ layer: string; name: string; note: string; how: 'imported' | 'kgis' } | null>(null)
  // Karnataka's survey-number lookup: the form while open (nothing is sent until its button is pressed)
  const [kgis, setKgis] = useState<{ survey: string; mapMiddle: boolean; busy: boolean } | null>(null)
  const [groveIdeas, setGroveIdeas] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  // a sketch (PDF page, photo) to trace over, or a surveyor's drawing in their own grid: being put in its place
  const [place, setPlace] = useState<Placeable | null>(null)
  const [placing, setPlacing] = useState(false)
  const sketchFile = useRef<File | null>(null)
  const sketchInput = useRef<HTMLInputElement>(null)
  const [joinSet, setJoinSet] = useState<string[]>([])
  const [kinds, setKinds] = useState<Kinds | null>(null)
  const [rev, setRev] = useState(0)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [undo, setUndo] = useState<Step[]>([])
  const [redo, setRedo] = useState<Step[]>([])
  // the kinds, pictures and contours may have been added to on another page: read again at each visit, as is an open
  // panel, drawer or time slider (a save of this window's own on another page brings no new data)
  const [visits, setVisits] = useState(0)
  const onShow = useRef(visible)
  useEffect(() => { if (visible && !onShow.current) { setVisits((n) => n + 1); setRev((n) => n + 1) } onShow.current = visible }, [visible])
  const asked = useMemo(() => ({ ...settings }), [settings, visits])   // eslint-disable-line react-hooks/exhaustive-deps
  const { pics, picture, wait } = useSatellite(asked, timeOn ? timeAt : null)
  const { flights, flight, picture: dronePic, choose: chooseFlight, wait: droneWait } = useDrone(asked, timeOn ? timeAt : null)
  const droneTick = useDroneTick()
  const [contours, setContours] = useState<ContourSet | null>(null)
  const [noContours, setNoContours] = useState(false)
  const contoursRef = useRef<ContourSet | null>(null)
  contoursRef.current = contours
  const [showContours, setShowContoursRaw] = useState(() => localStorage.getItem('farmstories.contours') !== 'off')
  const setShowContours = (on: boolean) => { setShowContoursRaw(on); localStorage.setItem('farmstories.contours', on ? 'on' : 'off') }
  const onPhoto = lookOf(basemap) === 'satellite'

  useEffect(() => { mapKinds(asked).then(setKinds).catch(() => {}) }, [asked])
  const contoursAgain = useAgain(noContours)
  useEffect(() => { setContours(null); setNoContours(false) }, [settings.address, settings.code])      // eslint-disable-line react-hooks/set-state-in-effect -- another farm
  // Contour lines: from the newest drone survey with a surface model, else Copernicus GLO-30 (see engine contours.py).
  useEffect(() => {
    if (!live) return
    let on = true
    getContours(asked).then((c) => { if (on) { setContours(c); setNoContours(false) } }).catch(() => on && setNoContours(true))
    return () => { on = false }
  }, [asked, live, droneTick, contoursAgain])
  useEffect(() => { if (timeOn) mapTimeline(settings).then((t) => setSpans(t.spans)).catch(() => setSpans([])) }, [timeOn, settings, rev])

  const day = today()      // the map is kept past midnight: what shows by the day is worked out again at the next visit
  const filtered = useMemo(() => build(data, filters, colourBy, timeOn ? timeAt : null, timeOn ? spans : null, null, threeD), [data, filters, colourBy, timeOn, timeAt, spans, threeD, day])   // eslint-disable-line react-hooks/exhaustive-deps
  // only a plant the filters hide changes what is drawn when it is opened: any other click leaves the map as it is
  const extra = useMemo(() => selected && !timeOn && !filtered.visible.some((x) => (x.properties as P).last_planting_uid === selected) ? selected : null, [filtered, selected, timeOn])
  const built = useMemo(() => extra ? build(data, filters, colourBy, null, null, extra, threeD) : filtered, [extra, filtered])   // eslint-disable-line react-hooks/exhaustive-deps
  const areas = useSame(built.areas), plantsDrawn = useSame(built.visible)     // labels are made again only when these change
  const builtRef = useRef(built)
  builtRef.current = built
  const given = useRef<unknown>(null)      // the sources the map has already: a new background brings them with it
  const firstDay = useMemo(() => {
    const ds = data['spots.geojson'].features.map((x) => (x.properties as P).from as string).filter(Boolean).sort()
    return ds[0] ?? today()
  }, [data])

  // Show the whole farm, clear of the panel on the left. Only once the map has a size: it is made while hidden.
  const fitFarm = (map: maplibregl.Map | null) => {
    if (!map || (el.current?.clientWidth ?? 0) < 100) return
    const b = bounds([...builtRef.current.areas, ...builtRef.current.visible].map((x) => x.geometry as unknown as Geom))
    if (!b) return
    map.fitBounds(b, { padding: { top: 70, bottom: 110, left: panel ? 390 : 100, right: 70 }, duration: 0, maxZoom: 19 })
    fitted.current = true
  }

  // ---- the map, made once
  useEffect(() => {
    if (!el.current) return
    const m = new maplibregl.Map({ container: el.current, style: { version: 8, sources: {}, layers: [] }, attributionControl: { compact: true }, maxPitch: 70 })
    m.addControl(new maplibregl.NavigationControl({ showCompass: true, visualizePitch: true }), 'top-right')
    const scale = new maplibregl.ScaleControl({ unit: 'metric' })
    m.addControl(scale, 'bottom-right'); m.once('remove', followScale(scale))
    m.doubleClickZoom.disable()
    plantIcons(m)
    fitFarm(m)      // at once: whoever opened the map to show something moves it there in a moment
    setMap(m)
    onMap?.(m)
    return () => { editor.current?.stop(); m.remove(); setMap(null); onMap?.(null); fitted.current = false }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // ---- background and farm layers: restyled only when the background (or the picture for the day) changes
  useEffect(() => {
    if (!map) return
    localStorage.setItem('farmstories.basemap', basemap)
    const wasEditing = editor.current?.active
    editor.current?.stop()
    map.setStyle(baseStyle(basemap, picture, dronePic), {
      transformStyle: (_p, next) => {
        const base = next as maplibregl.StyleSpecification
        given.current = builtRef.current.sources
        const st = withFarmMap(base, builtRef.current.sources, lookOf(basemap), threeD)
        // Contours lie on the background, under every farm layer.
        const c = contoursRef.current
        const look = lookOf(basemap) === 'satellite'
        return {
          ...st,
          sources: { ...st.sources, contours: { type: 'geojson', data: c?.lines ?? { type: 'FeatureCollection', features: [] }, ...(c?.attribution ? { attribution: c.attribution } : {}) } },
          layers: [...st.layers.slice(0, base.layers.length),
            { id: 'contours', type: 'line', source: 'contours', layout: { 'line-join': 'round', visibility: showContours ? 'visible' : 'none' }, paint: contourPaint(look, c?.source === 'glo30') },
            ...st.layers.slice(base.layers.length)],
        }
      },
    })
    if (wasEditing) setTool('look')
  }, [map, basemap, picture?.url, dronePic?.url, contours?.attribution, contours?.source]) // eslint-disable-line react-hooks/exhaustive-deps

  // ---- contours: new lines (another spacing, a new survey), shown or hidden, and their height labels
  useEffect(() => {
    if (!map) return
    const go = () => {
      ;(map.getSource('contours') as maplibregl.GeoJSONSource | undefined)?.setData(contours?.lines ?? { type: 'FeatureCollection', features: [] })
      if (map.getLayer('contours')) map.setLayoutProperty('contours', 'visibility', showContours ? 'visible' : 'none')
    }
    if (map.isStyleLoaded() && map.getSource('contours')) go()
    else map.once('idle', go)
  }, [map, contours, showContours])
  useEffect(() => {
    if (!map || !showContours || !contours?.labels) return
    return contourLabels(map, contours.labels, onPhoto)
  }, [map, contours, showContours, onPhoto])

  // ---- new data, filters, colours or day: swap the sources
  useEffect(() => {
    if (!map) return
    const push = () => {
      if (given.current !== built.sources) for (const n of SOURCE_NAMES) {
        if (n === 'draft' || n === 'look') continue
        (map.getSource(n) as maplibregl.GeoJSONSource | undefined)?.setData(built.sources[n])
      }
      given.current = built.sources
      if (!fitted.current) fitFarm(map)
    }
    if (map.isStyleLoaded() && map.getSource('spots')) push()
    else map.once('idle', push)
  }, [map, built])

  // ---- 3D: tilt, and swap flat crowns for standing trees
  useEffect(() => {
    if (!map) return
    const apply = () => {
      if (!map.getLayer('crowns-3d')) return
      for (const id of ['crowns-3d', 'trunks-3d', 'buildings-3d', 'shadows-3d']) map.setLayoutProperty(id, 'visibility', threeD ? 'visible' : 'none')
      map.setLayoutProperty('plants', 'visibility', threeD ? 'none' : 'visible')
      for (const id of ['crowns-fill', 'crowns-rim']) map.setLayoutProperty(id, 'visibility', threeD || !crowns ? 'none' : 'visible')
    }
    apply()
    map.on('styledata', apply)
    return () => { map.off('styledata', apply) }
  }, [map, threeD, crowns])
  useEffect(() => {
    map?.easeTo({ pitch: threeD ? 58 : 0, bearing: threeD ? -18 : 0, duration: 900 })
  }, [map, threeD])

  // ---- what is selected, and the trees to pick from
  useEffect(() => {
    if (!map) return
    const apply = () => {
      if (!map.getLayer('spots-selected')) return
      map.setFilter('spots-selected', pick ? ['in', ['get', 'planting_uid'], ['literal', pick.chosen]] : ['==', ['get', 'last_planting_uid'], selected ?? ''])
      map.setFilter('spots-candidate', ['in', ['get', 'planting_uid'], ['literal', pick?.candidates ?? []]])
      const sel = shape?.uid ?? ''
      const joined = tool === 'join' ? joinSet : []
      map.setFilter('shape-selected-line', ['in', ['get', 'uid'], ['literal', shape?.table === 'areas' ? [sel, ...joined] : joined]])
      map.setFilter('line-selected', ['==', ['get', 'uid'], shape?.table === 'lines' ? sel : ''])
      map.setFilter('point-selected', ['==', ['get', 'uid'], shape?.table === 'spots' ? sel : ''])
    }
    apply()
    map.on('styledata', apply)
    return () => { map.off('styledata', apply) }
  }, [map, selected, pick, shape, tool, joinSet])

  // Fly to a plant chosen elsewhere (search, a story link).
  useEffect(() => {
    if (!map || !selected || pick) return
    const x = data['spots.geojson'].features.find((s) => (s.properties as P).last_planting_uid === selected)
    if (x) map.easeTo({ center: (x.geometry as GeoJSON.Point).coordinates as [number, number], zoom: Math.max(map.getZoom(), 18.5), duration: 500 })
  }, [map, selected]) // eslint-disable-line react-hooks/exhaustive-deps

  // The map stays loaded while other pages show: give it its size back, and go to the plant chosen meanwhile.
  useEffect(() => {
    if (!visible || !map) return
    const t = setTimeout(() => {
      map.resize()
      if (!fitted.current) fitFarm(map)
      const x = selected && !pick ? data['spots.geojson'].features.find((s) => (s.properties as P).last_planting_uid === selected) : null
      if (x) map.jumpTo({ center: (x.geometry as GeoJSON.Point).coordinates as [number, number], zoom: Math.max(map.getZoom(), 18.5) })
    }, 30)
    return () => clearTimeout(t)
  }, [visible, map]) // eslint-disable-line react-hooks/exhaustive-deps
  const side = !!(selected || shape)
  useEffect(() => { if (map) setTimeout(() => map.resize(), 30) }, [map, panel, side])

  // ---- labels: names and sizes of areas, and plants' names up close (HTML, so they work with no internet)
  useEffect(() => {
    if (!map || !visible) return      // behind another page a label has no size to measure
    const marks: maplibregl.Marker[] = []
    // label, its size on screen, where it sits, its area's box, and its area (bigger areas' names win a clash)
    const fits: { div: HTMLElement; w: number; h: number; at: [number, number]; b: [[number, number], [number, number]]; m2: number }[] = []
    const chosenLayer = shape?.table === 'areas' ? String((areas.find((a) => (a.properties as P).uid === shape.uid)?.properties as P | undefined)?.layer ?? '') : ''
    if (filters.labelAreas || filters.labelSizes) {
      for (const a of areas) {
        const p = a.properties as P
        // irrigation zones lie over the plots: their names only when one of them is chosen
        if (p.layer === 'irrigation_zone' && chosenLayer !== 'irrigation_zone') continue
        const name = filters.labelAreas && p.name ? String(p.name) : ''
        const size = filters.labelSizes && p.area_m2 ? land(Number(p.area_m2), u.area) : ''
        if (!name && !size) continue
        const div = document.createElement('div')
        div.className = `ml-area ml-${String(p.layer)}`
        div.innerHTML = `${name ? `<b></b>` : ''}${size ? `<span></span>` : ''}`
        if (name) div.querySelector('b')!.textContent = name
        if (size) div.querySelector('span')!.textContent = size
        const at = middle(a.geometry as unknown as Geom)
        marks.push(new maplibregl.Marker({ element: div }).setLngLat(at).addTo(map))
        const b = bounds([a.geometry as unknown as Geom])
        // the chosen shape's name wins a clash, then bigger areas'
        if (b) fits.push({ div, w: div.offsetWidth || 60, h: div.offsetHeight || 30, at, b, m2: shape?.uid === p.uid ? Infinity : Number(p.area_m2) || 0 })
      }
    }
    let frame = 0
    const zoomed = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        el.current?.classList.toggle('close', map.getZoom() >= 18.5)
        // A name shows when its area is big enough on screen to hold it and it doesn't cover a bigger area's name.
        const kept: { x0: number; y0: number; x1: number; y1: number }[] = []
        for (const f of [...fits].sort((x, y) => y.m2 - x.m2)) {
          const p0 = map.project(f.b[0]), p1 = map.project(f.b[1]), c = map.project(f.at)
          const r = { x0: c.x - f.w / 2 - 4, y0: c.y - f.h / 2 - 2, x1: c.x + f.w / 2 + 4, y1: c.y + f.h / 2 + 2 }
          const ok = Math.abs(p1.x - p0.x) >= f.w * 0.8 && Math.abs(p1.y - p0.y) >= 24 &&
            !kept.some((k) => r.x0 < k.x1 && r.x1 > k.x0 && r.y0 < k.y1 && r.y1 > k.y0)
          f.div.style.visibility = ok ? '' : 'hidden'
          if (ok) kept.push(r)
        }
      })
    }
    zoomed()
    map.on('zoom', zoomed)
    map.on('pitch', zoomed)
    map.on('rotate', zoomed)
    return () => { cancelAnimationFrame(frame); marks.forEach((m) => m.remove()); map.off('zoom', zoomed); map.off('pitch', zoomed); map.off('rotate', zoomed) }
  }, [map, visible, areas, filters.labelAreas, filters.labelSizes, u.area, shape])

  // ---- plants' labels: every plant on screen, by its name or its kind and number ("Mango #3", "Pepper ×5"), as on
  // the phone. Only the plants in view get a label (a farm can have thousands), close enough in to read them; a
  // label that would cover another is left out, named plants first. In 3D they sit at each plant's foot.
  useEffect(() => {
    if (!map || !filters.labelPlants) return
    const plants = plantsDrawn.filter((x) => (x.properties as P).status !== 'gone' && x.geometry.type === 'Point')
    const where = new Map(plants.map((x) => [String((x.properties as P).uid), (x.geometry as GeoJSON.Point).coordinates]))
    const marks = new Map<string, { m: maplibregl.Marker; div: HTMLElement; named: boolean }>()
    const textOf = (p: P) => {
      if (p.nickname) return String(p.nickname)
      const n = Number(p.count) || 1
      return `${String(p.species || p.label || 'Plant')}${n > 1 ? ` \u00d7${n}` : p.number ? ` #${p.number}` : ''}`
    }
    let frame = 0
    const place = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const want = new Set<string>()
        if (map.getZoom() >= PLANT_LABEL_ZOOM) {
          const c = map.getContainer(), w = c.clientWidth, h = c.clientHeight
          const on: { uid: string; x: P; at: [number, number]; s: { x: number; y: number } }[] = []
          for (const f of plants) {
            const at = (f.geometry as GeoJSON.Point).coordinates as [number, number]
            const s = map.project(at)
            if (s.x < -40 || s.y < -20 || s.x > w + 40 || s.y > h + 20) continue
            on.push({ uid: String((f.properties as P).uid), x: f.properties as P, at, s })
            if (on.length >= PLANT_LABELS_MAX) break
          }
          // In 3D a label is drawn over everything, so a plant behind another tree would put its name on that tree:
          // a plant gets one only when no other tree's crown stands between you and its foot (a climber's own
          // support doesn't count). The map's query gives every crown over that point, near and far; on a tilted map
          // the tree nearer you has its foot lower on the screen.
          const tilted = map.getPitch() > 10 && !!map.getLayer('crowns-3d')
          const seen = (o: { uid: string; x: P; at: [number, number]; s: { x: number; y: number } }) => {
            if (!tilted) return true
            for (const hit of map.queryRenderedFeatures([o.s.x, o.s.y - 2], { layers: ['crowns-3d'] })) {
              const h = hit.properties as P
              if (String(h.uid ?? '') === o.uid || (!!o.x.support_uid && String(h.planting_uid ?? '') === String(o.x.support_uid))) continue
              const at = where.get(String(h.uid ?? ''))
              // a tree at or behind the camera is reported as covering everything (the query's limit): left out
              const y = at ? map.project(at as [number, number]).y : -1
              if (y > o.s.y + 2 && y < map.getContainer().clientHeight * 1.8) return false
            }
            return true
          }
          // named plants' labels win a clash, then the ones nearer the bottom (nearer you in 3D)
          on.sort((a, b) => Number(!!b.x.nickname) - Number(!!a.x.nickname) || b.s.y - a.s.y)
          const kept: { x0: number; y0: number; x1: number; y1: number }[] = []
          const toPlace = on.filter(seen)
          // every label is on the page before the first is measured: one at a time, each measure laid the page out again
          for (const o of toPlace) {
            let k = marks.get(o.uid)
            if (!k) {
              const div = document.createElement('div')
              div.className = o.x.nickname ? 'ml-plant' : 'ml-plant ml-kind'
              div.textContent = textOf(o.x)
              k = { m: new maplibregl.Marker({ element: div, offset: [0, -14] }).setLngLat(o.at).addTo(map), div, named: !!o.x.nickname }
              marks.set(o.uid, k)
            }
          }
          const size = new Map(toPlace.map((o) => { const d = marks.get(o.uid)!.div; return [o.uid, [d.offsetWidth || 60, d.offsetHeight || 18]] }))
          for (const o of toPlace) {
            const k = marks.get(o.uid)!, [bw, bh] = size.get(o.uid)!
            const r = { x0: o.s.x - bw / 2 - 3, y0: o.s.y - 14 - bh, x1: o.s.x + bw / 2 + 3, y1: o.s.y - 12 }
            const ok = !kept.some((q) => r.x0 < q.x1 && r.x1 > q.x0 && r.y0 < q.y1 && r.y1 > q.y0)
            k.div.style.visibility = ok ? '' : 'hidden'
            if (ok) kept.push(r)
            want.add(o.uid)
          }
        }
        for (const [uid, k] of marks) if (!want.has(uid)) { k.m.remove(); marks.delete(uid) }
      })
    }
    place()
    map.on('moveend', place)
    map.on('zoom', place)
    map.on('pitch', place)
    map.on('rotate', place)
    return () => {
      cancelAnimationFrame(frame); marks.forEach((k) => k.m.remove())
      map.off('moveend', place); map.off('zoom', place); map.off('pitch', place); map.off('rotate', place)
    }
  }, [map, plantsDrawn, filters.labelPlants])

  // ---- watch it grow
  useEffect(() => {
    if (!playing || !visible) return
    const t = setInterval(() => {
      setTimeAt((d) => {
        const n = new Date(d + 'T00:00:00'); n.setDate(n.getDate() + 30)
        const s = localDay(n)
        if (s >= today()) { setPlaying(false); return today() }
        return s
      })
    }, 140)
    return () => clearInterval(t)
  }, [playing, visible])

  // ---- after any change
  const shapeSaves = useRef<number[]>([])     // shape saves since the last step, by their number
  const changed = useCallback((label: string, ops?: UndoOp[]) => {
    const changes = ops?.length ? shapeSaves.current.splice(0) : []
    // a save that changed nothing has no number, and gives Undo no step
    if (changes.length) { setUndo((s) => [...s.slice(-49), { label, changes }]); setRedo([]) }
    setMsg(label); setErr('')
    setRev((r) => r + 1)
    onChanged()
  }, [onChanged])
  useEffect(() => { if (!msg) return; const t = setTimeout(() => setMsg(''), 3500); return () => clearTimeout(t) }, [msg])

  const undoing = useRef(false)
  const doUndo = async (back: boolean) => {
    const stack = back ? undo : redo
    const step = stack[stack.length - 1]
    if (!step || undoing.current) return     // one at a time: a second press would take the same step again
    undoing.current = true
    try {
      for (const id of back ? [...step.changes].reverse() : step.changes) await undoChange(settings, id, back ? 'undo' : 'redo')
      if (back) { setUndo((s) => s.filter((x) => x !== step)); setRedo((s) => [...s, step]) }
      else { setRedo((s) => s.filter((x) => x !== step)); setUndo((s) => [...s, step]) }
      setMsg(`${back ? 'Undone' : 'Done again'}: ${step.label.toLowerCase()}`)
    } catch (e) {
      setErr((e as Error).message)
      ;(back ? setUndo : setRedo)((s) => s.filter((x) => x !== step))     // undone elsewhere, or changed since: don't stick on it
    } finally { undoing.current = false }
    setRev((x) => x + 1); onChanged()
  }
  // plants added, named or changed while the map is open join its own Undo, in order
  useEffect(() => {
    if (!visible) return
    const on = (e: Event) => {
      const n = (e as CustomEvent<ChangeNote>).detail
      if (SHAPE_SAVE.test(n.path)) { shapeSaves.current.push(n.id); return }
      if (n.path.startsWith('/changes/') || (n.path.startsWith('/map/') && !/^\/map\/plant\b/.test(n.path))) return
      setUndo((s) => [...s.slice(-49), { label: n.label, changes: [n.id] }]); setRedo([])
    }
    window.addEventListener('farmstories-change', on)
    return () => window.removeEventListener('farmstories-change', on)
  }, [visible])
  useEffect(() => { setRev((r) => r + 1) }, [data])   // a sync or an undo elsewhere: the open panel reads its shape again

  // ---- tools
  const stopTool = () => {
    editor.current?.stop()
    setGroveIdeas(false)
    setTool('look'); setToolFor(null); setDraftSize(''); setNewShape(null); setNewPlant(null); setJoinSet([]); setFileOutlines(null); setFromFile(null); setKgis(null)
    setPlace((p) => (p?.kind === 'image' && !placing ? p : null))
    ;(map?.getSource('draft') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [] })
  }
  // Opened to show or pick something chosen on another page: a tool or an earlier day left on would hide it or take the taps
  const leftWith = useRef({ selected, shape, pick })
  useEffect(() => {
    const was = leftWith.current
    if (!visible) { leftWith.current = { selected, shape, pick }; return }
    if ((selected && selected !== was.selected) || (shape && shape !== was.shape) || (pick && pick !== was.pick)) { stopTool(); setTimeOn(false); setPlaying(false) }
  }, [visible])   // eslint-disable-line react-hooks/exhaustive-deps
  // the corners and edges to snap to: the same list until the farm changes, so the snapper can keep their places
  const snapKept = useRef<{ of: unknown; out: number[][][] }>({ of: null, out: [] })
  const snapTo = () => {
    const b = builtRef.current
    if (snapKept.current.of === b) return snapKept.current.out
    const out: number[][][] = []
    for (const a of b.areas) for (const p of pieces(a.geometry)) out.push(p[0])
    for (const l of b.lines) if (l.geometry.type === 'LineString') out.push(l.geometry.coordinates as number[][])
    snapKept.current = { of: b, out }
    return out
  }
  const ed = () => { if (!editor.current && map) editor.current = new Editor(map, snapTo); return editor.current! }
  const sizeText = (g: Geom | null) => {
    const m = measure(g)
    return m.area_m2 != null ? `${land(m.area_m2, u.area)} · ${f.len(m.perimeter_m ?? 0)} around` : m.length_m != null ? f.len(m.length_m) : ''
  }
  const start = (t: Tool) => {
    stopTool()
    if (!map || (viewOnly && !t.startsWith('measure'))) return
    setTool(t); setErr('')
    const kind: DrawKind | null = t === 'area' || t === 'measure-area' || t === 'drawfor' ? 'polygon' : t === 'line' || t === 'measure' || t === 'split' ? 'linestring' : t === 'point' ? 'point' : null
    if (!kind) return
    ed().drawNew(kind, (g) => {
      if (t === 'measure' || t === 'measure-area') { setDraftSize(sizeText(g)); return }
      if (t === 'split') { finishSplit(g); return }
      setNewShape({ table: kind === 'polygon' ? 'areas' : kind === 'linestring' ? 'lines' : 'spots', geometry: g })
      setDraftSize(sizeText(g))
    }, (g) => setDraftSize(sizeText(g)))
  }
  const splitFor = useRef<string | null>(null)
  const reshapeFor = useRef<ShapeRef | null>(null)     // the shape whose outline is being changed: another can be opened meanwhile
  const finishSplit = async (line: Geom) => {
    const uid = splitFor.current
    if (!uid) return
    try {
      const r = await splitArea(settings, uid, line)
      stopTool()
      changed(`Split in two: ${land(r.kept_m2, u.area)} and ${land(r.new_m2, u.area)}`, [{ table: 'areas', uid, kind: 'changed' }, { table: 'areas', uid: r.new, kind: 'created' }])
      onShape({ table: 'areas', uid })
    } catch (e) { start('split'); setErr((e as Error).message) }     // start clears the last message: say why after it
  }
  // the file's own names are shown on this screen to find one's parcel; a survey number is never saved as a name
  const outlineName = (o: FileOutline, i: number) => o.name || `Outline ${i + 1}`
  const [outlineFind, setOutlineFind] = useState('')
  const pickOutline = (o: FileOutline, only: boolean, kg?: string) => {
    setFileOutlines(null)
    ;(map?.getSource('draft') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry: o.geometry, properties: {} }] })
    const b = bounds([o.geometry])
    if (b && map) map.fitBounds(b, { padding: 140, maxZoom: 19, duration: 500 })
    setNewShape({ table: 'areas', geometry: o.geometry })
    setDraftSize(sizeText(o.geometry))
    const note = [kg ?? (o.survey_like ? 'The file calls it something like a survey number, so that isn’t used as its name: survey numbers stay in Farm papers.' : ''),
      o.huge ? 'This is far bigger than a farm: is it a village or taluk outline? Pick your own parcel instead.' : ''].filter(Boolean).join(' ')
    setFromFile({ layer: only && !o.huge ? 'land' : 'plot', name: o.name && !o.survey_like ? o.name : '', note, how: kg ? 'kgis' : 'imported' })
  }
  const askKgis = async () => {
    if (!kgis) return
    setKgis({ ...kgis, busy: true }); setErr('')
    try {
      const c = map?.getCenter()
      const r = await findSurveyKgis(settings, { survey: kgis.survey, ...(kgis.mapMiddle && c ? { lat: c.lat, lon: c.lng } : {}) })
      const v = r.village
      const where = `Survey number ${r.survey}, ${v.village ?? 'a'} village${v.taluk ? ` (${v.taluk} taluk, ${v.district ?? ''})` : ''}. `
      stopTool()
      pickOutline(r.outlines[0], true, where + r.notes.map((n) => n.charAt(0).toUpperCase() + n.slice(1) + '.').join(' ') + ' The survey number isn’t kept as its name.')
    } catch (e) { setErr((e as Error).message); setKgis((k) => k && { ...k, busy: false }) }
  }
  const openFile = async (file: File) => {
    // a PDF or a photo of the land is a sketch to trace over, not a map file
    if (/\.(pdf|jpe?g|png|webp)$/i.test(file.name) || /^(application\/pdf|image\/)/.test(file.type)) return showSketch(file)
    stopTool()
    try {
      const r = await readOutlines(settings, file)
      if (r.local) {
        if (lookOf(basemap) !== 'satellite') setBasemap('satellite')
        setPlace({ kind: 'drawing', shapes: r.local.shapes, lines: r.local.lines, unit: r.local.unit, size: r.local.size_m, notes: r.notes })
        return
      }
      if (r.outlines.length === 1 && !r.notes.length) pickOutline(r.outlines[0], true)
      else { setOutlineFind(''); setFileOutlines(r) }
    } catch (e) { setErr((e as Error).message) }
  }
  // a placed drawing's shapes: checked and measured by the engine like a file's, then picked the same way
  const placedShapes = async (fc: GeoJSON.FeatureCollection) => {
    try {
      const r = await readOutlines(settings, new File([JSON.stringify(fc)], 'placed.geojson', { type: 'application/geo+json' }))
      setPlace(null)
      if (r.outlines) { setOutlineFind(''); setFileOutlines({ outlines: r.outlines, notes: r.notes }) }
    } catch (e) { setErr((e as Error).message) }
  }
  const showSketch = async (file: File, page = 1) => {
    if (page === 1) stopTool()
    setErr('')
    try {
      const old = place?.kind === 'image' ? place.url : null
      const sk = await openSketch(file, page)
      sketchFile.current = file
      if (lookOf(basemap) !== 'satellite') setBasemap('satellite')
      setPlace({ kind: 'image', ...sk })
      if (old) setTimeout(() => URL.revokeObjectURL(old), 2000)
    } catch (e) { setErr((e as Error).message) }
  }
  const closePlace = () => {
    if (place?.kind === 'image') { const u = place.url; setTimeout(() => URL.revokeObjectURL(u), 2000) }
    setPlace(null)
  }
  const featureOf = (r: ShapeRef): Feature | undefined => {
    const src = r.table === 'areas' ? data['areas.geojson'] : r.table === 'lines' ? data['lines.geojson'] : data['spots.geojson']
    return src.features.find((x) => (x.properties as P).uid === r.uid)
  }
  const actions = {
    reshape: (r: ShapeRef) => {
      const x = featureOf(r)
      if (!x || !map) return
      const whole = cantRedraw(x.geometry)
      if (whole) { setErr(whole); return }
      stopTool(); setTool('reshape'); setErr('')
      ;(document.activeElement as HTMLElement | null)?.blur?.()       // off the button that began it, so Enter saves the outline
      reshapeFor.current = r
      try {
        ed().edit(x.geometry as unknown as Geom, (g) => setDraftSize(sizeText(g)))
        setDraftSize(sizeText(x.geometry as unknown as Geom))
        const b = bounds([x.geometry as unknown as Geom])
        if (b && x.geometry.type !== 'Point') map.fitBounds(b, { padding: 120, maxZoom: 20, duration: 400 })
      } catch (e) { setErr((e as Error).message); setTool('look') }
    },
    split: (uid: string) => {
      const whole = cantRedraw(featureOf({ table: 'areas', uid })?.geometry)
      if (whole) { setErr(whole); return }
      splitFor.current = uid; start('split')
    },
    join: (uid: string) => { stopTool(); setTool('join'); setJoinSet([uid]) },
    drawFor: (uid: string, layer: string, name: string | null) => { start('drawfor'); setToolFor({ uid, layer, name }) },
    showKind: (kind: string, insideArea: string) => setFilters({ ...filters, plants: true, kinds: [kind], known: undefined, insideArea }),
    openPlant: (uid: string) => { onShape(null); onPlant(uid) },
  }
  const locked = () => setMsg('View only. Click the lock at the top of the tools to change the map.')
  const lockedActions = { ...actions, reshape: locked, split: locked, join: locked, drawFor: locked }
  const setViewOnly = (on: boolean) => {
    if (on) stopTool()
    setViewOnlyRaw(on); localStorage.setItem('farmstories.mapview', on ? 'only' : 'edit')
    setMsg(on ? 'View only: look around freely; nothing can be moved or drawn.' : 'Editing: the map can be changed again.')
  }
  // A moved or reshaped shape goes to its new place at once. Saving reloads the whole farm (every plant's story, over
  // the network when the farm lives on a server), and until then the map would show it back where it was.
  const placeNow = (table: 'spots' | 'lines' | 'areas', uid: string, g: Geom) => {
    if (!map) return
    const src = builtRef.current.sources as unknown as Record<string, GeoJSON.FeatureCollection>
    const mine = (f: GeoJSON.Feature) => f.properties?.uid === uid
    const old = (table === 'spots' ? [...src.spots.features, ...src.points.features] : src[table].features).find(mine)?.geometry
    // a spot's crown, tiers and icon move with it by the same step; a line or area simply takes its new outline
    const step = table === 'spots' && old?.type === 'Point' && g.type === 'Point'
      ? [Number(g.coordinates[0]) - old.coordinates[0], Number(g.coordinates[1]) - old.coordinates[1]] : null
    const shift = (c: unknown): unknown => typeof (c as number[])[0] === 'number' ? [(c as number[])[0] + step![0], (c as number[])[1] + step![1], ...(c as number[]).slice(2)] : (c as unknown[]).map(shift)
    const names = table === 'spots' ? ['spots', 'points', 'crowns', 'tiers', 'marks'] : [table, ...(table === 'areas' ? ['marks'] : [])]
    for (const n of names) {
      const fc = src[n]
      if (!fc?.features.some(mine)) continue
      const features = fc.features.map((f) => {
        if (!mine(f)) return f
        if (n === 'marks') return table === 'areas' ? { ...f, geometry: { type: 'Point', coordinates: middle(g) } as GeoJSON.Geometry } : f
        if (step) return { ...f, geometry: { ...f.geometry, coordinates: shift((f.geometry as GeoJSON.Point).coordinates) } as GeoJSON.Geometry }
        return { ...f, geometry: g as unknown as GeoJSON.Geometry }
      })
      ;(map.getSource(n) as maplibregl.GeoJSONSource | undefined)?.setData({ ...fc, features })
    }
  }
  // a save that failed: put the map back as the farm last had it
  // ⌖ in the filter panel (and ticking a kind): zoom to that kind's plants and ring them for a while, so they can be
  // found on a busy map
  const lookTimer = useRef(0)
  const locateKind = (kind: string) => {
    if (!map) return
    const hits = data['spots.geojson'].features.filter((x) => {
      const p = x.properties as Record<string, unknown>
      return p.last_planting_uid && String(p.species ?? '') === kind && p.status !== 'gone' && p.status !== 'dead' && x.geometry.type === 'Point'
    })
    if (!hits.length) return
    const look = { type: 'FeatureCollection' as const, features: hits.map((x) => {
      const p = x.properties as Record<string, unknown>
      return { type: 'Feature' as const, geometry: x.geometry, properties: { name: String(p.nickname || p.name || `${kind}${p.number ? ` #${p.number}` : ''}`) } }
    }) }
    ;(map.getSource('look') as maplibregl.GeoJSONSource | undefined)?.setData(look)
    const b = bounds(hits.map((x) => x.geometry) as Parameters<typeof bounds>[0])
    if (b) map.fitBounds(b, { padding: { top: 120, bottom: 140, left: panel ? 420 : 120, right: 120 }, maxZoom: 20, duration: 700 })
    window.clearTimeout(lookTimer.current)
    lookTimer.current = window.setTimeout(() => (map.getSource('look') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [] }), 12000)
  }
  const placeBack = () => { for (const n of SOURCE_NAMES) if (n !== 'draft' && n !== 'look') (map?.getSource(n) as maplibregl.GeoJSONSource | undefined)?.setData(builtRef.current.sources[n]) }
  const saveReshape = async () => {
    const g = editor.current?.current(), r = reshapeFor.current
    if (!g || !r) return
    try {
      placeNow(r.table, r.uid, g)
      await saveShape(settings, { table: r.table, uid: r.uid, geometry: g, how: 'drawn' })
      stopTool()
      changed(r.table === 'spots' ? 'Moved' : 'Outline saved', [{ table: r.table, uid: r.uid, kind: 'changed' }])
    } catch (e) { placeBack(); setErr((e as Error).message) }
  }
  const finishJoin = async () => {
    const gs = joinSet.map((uid) => featureOf({ table: 'areas', uid })?.geometry as unknown as Geom).filter(Boolean)
    if (gs.some((x) => pieces(x).length > 1)) { setErr('One of these areas is in several separate pieces, so it can’t be joined here: use QGIS.'); return }
    const g = join(gs)
    if (!g) { setErr("These areas don't touch, so they can't become one. Reshape them so they share an edge (corners snap), then join."); return }
    try {
      const r = await mergeAreas(settings, joinSet, g)
      stopTool()
      changed(`Joined into one area of ${land(r.m2, u.area)}`, [{ table: 'areas', uid: r.kept, kind: 'changed' }, ...r.removed.map((uid) => ({ table: 'areas' as MapTable, uid, kind: 'removed' as const }))])
      onShape({ table: 'areas', uid: r.kept })
    } catch (e) { setErr((e as Error).message) }
  }

  // ---- clicks, and dragging a plant or point
  const stateRef = useRef({ tool, pick, joinSet, shape, live, placing })
  stateRef.current = { tool, pick, joinSet, shape, live, placing }
  useEffect(() => {
    if (!map) return
    const hits = (pt: maplibregl.PointLike) => map.queryRenderedFeatures(pt, { layers: CLICKABLE.filter((l) => map.getLayer(l)) })
    const click = (e: maplibregl.MapMouseEvent) => {
      const st = stateRef.current
      if (st.placing) return                  // the clicks are the Placer's
      if (st.tool === 'plant') {
        setNewPlant({ lon: e.lngLat.lng, lat: e.lngLat.lat })
        ;(map.getSource('draft') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [e.lngLat.lng, e.lngLat.lat] }, properties: {} }] })
        return
      }
      if (st.tool !== 'look' && st.tool !== 'join') return
      const hs = hits(e.point)
      if (st.pick) {
        const h = hs.find((x) => x.properties?.planting_uid)
        if (h) onPickTap(String(h.properties!.planting_uid))
        return
      }
      if (st.tool === 'join') {
        const a = hs.filter((x) => x.layer.id === 'areas-fill' || x.layer.id === 'areas-line').sort((x, y) => Number(x.properties?.area_m2 ?? 0) - Number(y.properties?.area_m2 ?? 0))[0]
        if (a) { const uid = String(a.properties!.uid); setJoinSet((s) => s.includes(uid) ? (s[0] === uid ? s : s.filter((x) => x !== uid)) : [...s, uid]) }
        return
      }
      const plant = hs.find((x) => x.properties?.last_planting_uid)
      if (plant) { onShape(null); onPlant(String(plant.properties!.last_planting_uid)); return }
      const point = hs.find((x) => x.layer.id === 'points')
      if (point) { onPlant(null); onShape({ table: 'spots', uid: String(point.properties!.uid) }); return }
      const line = hs.find((x) => x.layer.id === 'lines')
      if (line) { onPlant(null); onShape({ table: 'lines', uid: String(line.properties!.uid) }); return }
      const area = hs.filter((x) => ['areas-fill', 'zones-fill', 'areas-line', 'buildings-3d'].includes(x.layer.id))
        .sort((x, y) => Number(x.properties?.area_m2 ?? 0) - Number(y.properties?.area_m2 ?? 0))[0]
      if (area) { onPlant(null); onShape({ table: 'areas', uid: String(area.properties!.uid) }); return }
      onShape(null)
    }
    let drag: { uid: string; table: 'spots'; from: number[] } | null = null
    const down = (e: maplibregl.MapMouseEvent) => {
      if (stateRef.current.tool !== 'move') return
      const h = hits(e.point).find((x) => x.layer.id === 'plants' || x.layer.id === 'points')
      if (!h) return
      e.preventDefault()
      map.dragPan.disable()
      drag = { uid: String(h.properties!.uid), table: 'spots', from: [e.lngLat.lng, e.lngLat.lat] }
      map.getCanvas().style.cursor = 'grabbing'
    }
    const moveAt = (e: maplibregl.MapMouseEvent) => {
      const st = stateRef.current
      if (drag) {
        ;(map.getSource('draft') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [
          { type: 'Feature', geometry: { type: 'Point', coordinates: [e.lngLat.lng, e.lngLat.lat] }, properties: {} }] })
        return
      }
      if (st.placing) return
      if (st.tool === 'look' || st.tool === 'move' || st.tool === 'join') {
        const hs = hits(e.point)
        const on = st.tool === 'move' ? hs.some((x) => x.layer.id === 'plants' || x.layer.id === 'points') : hs.length > 0
        map.getCanvas().style.cursor = on ? (st.tool === 'move' ? 'grab' : 'pointer') : ''
      } else if (st.tool === 'plant') map.getCanvas().style.cursor = 'crosshair'
    }
    const up = async (e: maplibregl.MapMouseEvent) => {
      if (!drag) return
      const d = drag
      drag = null
      map.dragPan.enable()
      map.getCanvas().style.cursor = ''
      ;(map.getSource('draft') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [] })
      const px = map.project(d.from as [number, number])
      if (Math.hypot(px.x - e.point.x, px.y - e.point.y) < 3) return
      const to: Geom = { type: 'Point', coordinates: [e.lngLat.lng, e.lngLat.lat] }
      try {
        placeNow('spots', d.uid, to)
        await saveShape(settings, { table: 'spots', uid: d.uid, geometry: to, how: 'drawn', why: 'moved' })
        changed('Moved', [{ table: 'spots', uid: d.uid, kind: 'changed' }])
      } catch (ex) { placeBack(); setErr((ex as Error).message) }
    }
    // right-click: a small menu of what to do with the plant (or shape) under the mouse
    const ctx = (e: maplibregl.MapMouseEvent) => {
      const st = stateRef.current
      if (st.tool !== 'look' || st.pick || st.placing) return
      e.preventDefault()
      const hs = hits(e.point)
      const plant = hs.find((x) => x.properties?.last_planting_uid)
      if (plant) { setMenu({ x: e.point.x, y: e.point.y, uid: String(plant.properties!.last_planting_uid) }); return }
      const sh = hs.find((x) => x.layer.id === 'points') ?? hs.find((x) => x.layer.id === 'lines') ??
        hs.filter((x) => ['areas-fill', 'zones-fill', 'areas-line', 'buildings-3d'].includes(x.layer.id)).sort((x, y) => Number(x.properties?.area_m2 ?? 0) - Number(y.properties?.area_m2 ?? 0))[0]
      if (sh) {
        const table = sh.layer.id === 'points' ? 'spots' : sh.layer.id === 'lines' ? 'lines' : 'areas'
        setMenu({ x: e.point.x, y: e.point.y, uid: '', shape: { table, uid: String(sh.properties!.uid), name: String(sh.properties?.name ?? sh.properties?.kind ?? sh.properties?.layer ?? 'This shape') } })
        return
      }
      setMenu(null)
    }
    const shut = () => setMenu(null)
    map.on('contextmenu', ctx)
    map.on('movestart', shut)
    map.on('click', click)
    map.on('mousedown', down)
    map.on('mousemove', moveAt)
    map.on('mouseup', up)
    return () => { map.off('click', click); map.off('mousedown', down); map.off('mousemove', moveAt); map.off('mouseup', up); map.off('contextmenu', ctx); map.off('movestart', shut) }
  }, [map, settings, onPlant, onShape, onPickTap, changed]) // eslint-disable-line react-hooks/exhaustive-deps

  // ---- keys: Esc stops a tool, Cmd-Z / Shift-Cmd-Z undo and redo, Enter saves an outline
  useEffect(() => {
    if (!visible) return
    const key = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement)?.closest?.('input, textarea, select')
      if (e.key === 'Escape' && menu) { setMenu(null); return }
      // Esc in a box leaves the box, not the form: what was typed stays (a second Esc closes)
      if (e.key === 'Escape' && typing) { (e.target as HTMLElement).blur(); return }
      const filling = !!document.querySelector('#root form.np, #root form.pt-form')
      if (e.key === 'Escape' && tool !== 'look' && !filling) { stopTool(); return }
      if (typing || (filling && !(e.metaKey || e.ctrlKey))) return
      // Esc closes the plant or shape panel and gives the map back; ← and → step through the plants of its kind
      if (e.key === 'Escape' && (selected || shape)) { onPlant(null); onShape(null); return }
      if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && selected && !e.metaKey && !e.altKey) {
        const pl = data['plantings.json'], me = pl[selected]
        if (!me) return
        const same = Object.entries(pl).filter(([, x]) => x.label === me.label && x.status !== 'dead' && x.status !== 'removed')
          .sort(([, a], [, b]) => (a.number ?? 1e9) - (b.number ?? 1e9)).map(([u]) => u)
        const to = same[same.indexOf(selected) + (e.key === 'ArrowRight' ? 1 : -1)]
        if (to) { e.preventDefault(); onPlant(to) }
        return
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z' && !viewOnly) { e.preventDefault(); doUndo(!e.shiftKey) }
      if (e.key === 'Enter' && tool === 'reshape' && !(e.target as HTMLElement | null)?.closest?.('button, a, summary')) saveReshape()     // on Cancel, Enter is Cancel
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })

  const kindsList = useMemo(() => kindsOf(data), [data])
  const legendRows = legend(colourBy, kindsList)
  const toolBtn = (t: Tool, label: string, title: string, icon: string) => (
    <button className={tool === t ? 'on' : ''} onClick={() => (tool === t ? stopTool() : start(t))} title={title} disabled={!live}>
      <svg viewBox="0 0 24 24" aria-hidden><path d={icon} /></svg><span>{label}</span>
    </button>
  )

  return (
    <>
      <div id="map" className={`farm-map${panel ? ' with-panel' : ''}${tool !== 'look' ? ' tooling' : ''}${side ? '' : ' fm-full'}`}>
        <div ref={el} className="fm-gl" />
        {menu && <PlantMenu data={data} menu={menu} live={live && !viewOnly} close={() => setMenu(null)}
          open={(uid) => { onShape(null); onPlant(uid) }} act={(uid, a) => onPlantAct?.(uid, a)}
          openShape={(r) => { onPlant(null); onShape({ table: r.table, uid: r.uid }) }}
          zoom={(uid) => {
            const f = data['spots.geojson'].features.find((x) => (x.properties as P).last_planting_uid === uid)
            if (f && map) map.easeTo({ center: (f.geometry as GeoJSON.Point).coordinates as [number, number], zoom: Math.max(map.getZoom(), 20), duration: 600 })
          }} />}
        {recent && recent.length > 0 && !selected && !shape && tool === 'look' && (
          <div className="fm-recent" role="navigation" aria-label="Plants opened lately">
            <span>Lately</span>
            {recent.slice(0, 6).filter((u) => data['plantings.json'][u]).map((u) => {
              const p = data['plantings.json'][u]
              return <button key={u} onClick={() => { onShape(null); onPlant(u) }}>{p.nickname ?? `${p.label ?? 'A plant'}${p.number != null ? ` #${p.number}` : ''}`}</button>
            })}
          </div>
        )}
        {panel ? <MapFilters data={data} f={filters} set={setFilters} shownPlants={built.plantsShown} allPlants={built.plantsAll} views={views}
          onLocate={locateKind} onPlant={(uid) => onPlant(uid)}
          saveView={(name) => { const v = [...views.filter((x) => x.name !== name), { name, filters, colourBy }]; setViews(v); localStorage.setItem('farmstories.mapviews', JSON.stringify(v)) }}
          useView={(v) => { setFilters(v.filters); setColourBy(v.colourBy) }}
          dropView={(name) => { const v = views.filter((x) => x.name !== name); setViews(v); localStorage.setItem('farmstories.mapviews', JSON.stringify(v)) }}
          onClose={() => { setPanel(false); localStorage.setItem('farmstories.mappanel', 'closed') }}
          extra={<section>
            <h4>Lie of the land</h4>
            <label className={`mf-row${showContours && contours?.source ? '' : ' off'}`}>
              <input type="checkbox" checked={showContours} disabled={!contours?.source} onChange={() => setShowContours(!showContours)} />
              <i style={{ background: '#8a6a3c', height: 2, borderRadius: 0 }} />
              <span>Contour lines</span>
            </label>
            <p className="hint mf-hint mf-contour-note">{contours?.source ? contourSummary(contours)
              : live && !contours ? (noContours ? 'The contour lines could not be read just now.' : 'Looking for contour lines…')
              : 'None yet. Get rough ones (free) on the Water page, or import a drone survey on Land over time for 1 m lines.'}</p>
          </section>} />
          : <button className="mf-open" onClick={() => { setPanel(true); localStorage.setItem('farmstories.mappanel', 'open') }} title="Choose what the map shows">☰ Show</button>}

        <div className="fm-tools" role="toolbar" aria-label="Map tools">
          <button className={viewOnly ? 'on' : ''} onClick={() => setViewOnly(!viewOnly)} aria-pressed={viewOnly}
            title={viewOnly ? 'View only: nothing can be moved or drawn. Click to edit the map again.' : 'Look around without moving anything by mistake'}>
            <svg viewBox="0 0 24 24" aria-hidden>{viewOnly ? <path d="M6 11h12v10H6zM8.5 11V7.5a3.5 3.5 0 017 0V11" /> : <path d="M6 11h12v10H6zM8.5 11V7.5a3.5 3.5 0 016.8-1.2" />}</svg>
            <span>{viewOnly ? 'View only' : 'Editing'}</span></button>
          <span className="fm-sep" />
          {!viewOnly && <>
          {toolBtn('area', 'Area', 'Draw an area: a plot, section, bed, field…', 'M4 7l7-4 9 5-2 11-12 2z')}
          {toolBtn('line', 'Line', 'Draw a line: a fence, path, pipe, swale…', 'M4 19L10 9l4 5 6-10')}
          {toolBtn('point', 'Point', 'Mark a point: a tank, valve, hive, gate…', 'M12 21s-6-6.5-6-11a6 6 0 1112 0c0 4.5-6 11-6 11zM12 12a2 2 0 100-4 2 2 0 000 4z')}
          <button onClick={() => fileInput.current?.click()} disabled={!live}
            title="Bring in an outline from a file: KML or KMZ (Google Earth, Bhuvan, Karnataka's village maps), GeoJSON (QGIS) or a surveyor's CAD drawing (DXF). Read on this farm's own computer; only the outline you save is kept.">
            <svg viewBox="0 0 24 24" aria-hidden><path d="M6 3h8l4 4v14H6zM14 3v4h4M12 10v7M9 14l3 3 3-3" /></svg><span>File</span></button>
          <button className={place?.kind === 'image' ? 'on' : ''} onClick={() => sketchInput.current?.click()}
            title="Trace over a sketch of the land: a PDF (FMB, village map, a surveyor's plan) or a photo of a paper sketch. You put it in its place by two points; it's shown on this computer only and isn't kept.">
            <svg viewBox="0 0 24 24" aria-hidden><path d="M4 4h16v16H4zM4 15l5-5 4 4 3-3 4 4M8 20l4-6" /></svg><span>Sketch</span></button>
          <input ref={sketchInput} type="file" hidden accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void showSketch(f) }} />
          <button className={kgis ? 'on' : ''} onClick={() => { if (kgis) stopTool(); else { stopTool(); setKgis({ survey: '', mapMiddle: false, busy: false }) } }} disabled={!live}
            title="Karnataka only: find a survey number's outline on K-GIS (Government of Karnataka). Nothing is sent until you press its button.">
            <svg viewBox="0 0 24 24" aria-hidden><path d="M4 5h16v14H4zM8 9h3M8 13h8M15 9h1" /></svg><span>Survey no.</span></button>
          <button className={groveIdeas ? 'on' : ''} onClick={() => { const on = !groveIdeas; stopTool(); setGroveIdeas(on) }} disabled={!live}
            title="Suggest groves from the plants standing together, or blocks from the lie of the land. Nothing is saved until you add them.">
            <svg viewBox="0 0 24 24" aria-hidden><path d="M7 14a4 4 0 118 0M12 18v3M5 21h14M17 6l1-2 1 2 2 1-2 1-1 2-1-2-2-1z" /></svg><span>Groves</span></button>
          <input ref={fileInput} type="file" hidden accept=".kml,.kmz,.geojson,.json,.dxf,.dwg,application/vnd.google-earth.kml+xml,application/vnd.google-earth.kmz,application/geo+json"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void openFile(f) }} />
          {toolBtn('plant', 'Plant', 'Add a plant where you click', 'M12 21V11M12 11c0-4 3-7 7-7 0 4-3 7-7 7zM12 14c0-3-2.5-5-6-5 0 3 2.5 5 6 5z')}
          {toolBtn('move', 'Move', 'Drag a plant or a point to where it really is', 'M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3')}
          <span className="fm-sep" />
          </>}
          {toolBtn('measure', 'Measure', 'Measure a distance (nothing is saved)', 'M3 17L17 3l4 4L7 21zM7 13l2 2M10 10l2 2M13 7l2 2')}
          {toolBtn('measure-area', 'Size', 'Measure an area (nothing is saved)', 'M4 4h16v16H4zM4 9h16M9 4v16')}
          <span className="fm-sep" />
          {!viewOnly && <><button onClick={() => doUndo(true)} disabled={!undo.length} title={undo.length ? `Undo: ${undo[undo.length - 1].label} (${KEY.mod}Z)` : 'Nothing to undo'}><svg viewBox="0 0 24 24" aria-hidden><path d="M9 14L4 9l5-5M4 9h11a5 5 0 010 10h-3" /></svg><span>Undo</span></button>
          <button onClick={() => doUndo(false)} disabled={!redo.length} title={redo.length ? `Redo: ${redo[redo.length - 1].label} (${KEY.shiftMod}Z)` : 'Nothing to redo'}><svg viewBox="0 0 24 24" aria-hidden><path d="M15 14l5-5-5-5M20 9H9a5 5 0 000 10h3" /></svg><span>Redo</span></button>
          <span className="fm-sep" /></>}
          <button className={filters.labelPlants ? 'on' : ''} onClick={() => setFilters({ ...filters, labelPlants: !filters.labelPlants })} aria-pressed={filters.labelPlants}
            title={filters.labelPlants ? 'Hide the plants\' names' : 'Show each plant\'s name or kind when you zoom in'}>
            <svg viewBox="0 0 24 24" aria-hidden><path d="M3 12l8.6-8.6a2 2 0 011.4-.6H19a2 2 0 012 2v6a2 2 0 01-.6 1.4L12 21z" /><circle cx="16" cy="8" r="1.5" /></svg><span>Names</span></button>
          <button className={crowns ? 'on' : ''} onClick={() => setCrowns(!crowns)} disabled={threeD} aria-pressed={crowns}
            title={crowns ? 'Hide the circles: each plant\'s crown, drawn at about its real size' : 'Show each plant\'s crown, at about its real size'}>
            <svg viewBox="0 0 24 24" aria-hidden><circle cx="12" cy="11" r="7" /><path d="M12 18v3" /></svg><span>Crowns</span></button>
          <button className={threeD ? 'on' : ''} onClick={() => setThreeD(!threeD)} title="Tilt the map: trees and buildings stand up"><svg viewBox="0 0 24 24" aria-hidden><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM12 12l8-4.5M12 12v9M12 12L4 7.5" /></svg><span>3D</span></button>
          <button className={timeOn ? 'on' : ''} onClick={() => { setTimeOn(!timeOn); setPlaying(false); if (!timeOn) setTimeAt(firstDay) }} title="Watch the farm grow, from the first planting to today"><svg viewBox="0 0 24 24" aria-hidden><path d="M12 7v5l3 3M12 21a9 9 0 110-18 9 9 0 010 18z" /></svg><span>Grow</span></button>
        </div>

        {tool !== 'look' && !newShape && !newPlant && (
          <div className="fm-toolbar-hint" role="status">
            <p>{toolFor ? <>Drawing <b>{toolFor.name || toolFor.layer}</b>. </> : null}{TOOL_HINT[tool]}</p>
            {draftSize && <p className="fm-size">{draftSize}</p>}
            <div className="sp-row">
              {tool === 'reshape' && <button className="solid" onClick={saveReshape}>Save the outline</button>}
              {tool === 'join' && <button className="solid" disabled={joinSet.length < 2} onClick={finishJoin}>{joinSet.length < 2 ? "Join" : `Join ${joinSet.length} areas`}</button>}
              <button className="ghost" onClick={stopTool}>{tool.startsWith('measure') ? 'Done' : 'Cancel'}</button>
            </div>
          </div>
        )}
        {msg && <div className="fm-msg" role="status">{msg}</div>}
        {err && <div className="fm-err" role="alert">{err}<button className="mf-drop" onClick={() => setErr('')}>×</button></div>}

        {kgis && (
          <form className="fm-form" onSubmit={(e) => { e.preventDefault(); void askKgis() }}>
            <h3>Find by survey number</h3>
            <p className="hint"><b>Karnataka only</b>, from K-GIS (Government of Karnataka). Other states: bring in a file with <b>File</b>, or draw the boundary.</p>
            <label>Survey number<input value={kgis.survey} onChange={(e) => setKgis({ ...kgis, survey: e.target.value })} placeholder="e.g. 123 or 123/4A" maxLength={40} autoFocus /></label>
            <label className="sp-check"><input type="checkbox" checked={kgis.mapMiddle} onChange={(e) => setKgis({ ...kgis, mapMiddle: e.target.checked })} /> Use the middle of the map, not the farm’s place</label>
            <p className="hint">The button sends {kgis.mapMiddle ? 'the middle of the map' : 'the farm’s place'} (to find the village) and this survey number to K-GIS, over the internet. The outline found is for your records, not for legal use; the survey number isn’t kept with it.</p>
            <div className="sp-row"><button className="solid" disabled={!/\d/.test(kgis.survey) || kgis.busy} aria-busy={kgis.busy}>{kgis.busy ? 'Asking K-GIS…' : 'Send to K-GIS and find it'}</button><button type="button" className="ghost" onClick={stopTool}>Cancel</button></div>
          </form>
        )}
        {place && map && (
          <Placer key={place.kind === 'image' ? 'sketch' : 'drawing'} map={map} item={place} onPlacing={setPlacing} onClose={closePlace} onShapes={placedShapes}
            onPage={(n) => sketchFile.current && void showSketch(sketchFile.current, n)} />
        )}
        {groveIdeas && (
          <GroveSuggest settings={settings} map={map} onCancel={stopTool}
            onDone={(label, ops) => { setGroveIdeas(false); changed(label, ops) }} />
        )}
        {fileOutlines && (
          <div className="fm-form">
            <h3>Which outline?</h3>
            <p className="hint">{fileOutlines.outlines.length === 1 ? 'One outline' : `${fileOutlines.outlines.length} outlines`} in the file, largest first.{fileOutlines.notes.length ? ` (${fileOutlines.notes.join('; ')}.)` : ''}</p>
            {fileOutlines.outlines.length > 8 && <label>Find yours<input value={outlineFind} onChange={(e) => setOutlineFind(e.target.value)} placeholder="a name or number from the file" autoFocus /></label>}
            <div className="fm-outlines">
              {fileOutlines.outlines.map((o, i) => [o, i] as const).filter(([o, i]) => !outlineFind.trim() || outlineName(o, i).toLowerCase().includes(outlineFind.trim().toLowerCase())).slice(0, 100).map(([o, i]) => (
                <button key={i} className="ghost" onClick={() => pickOutline(o, fileOutlines.outlines.length === 1)}
                  onMouseEnter={() => (map?.getSource('draft') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry: o.geometry, properties: {} }] })}>
                  <b>{outlineName(o, i)}</b> <span className="hint">{land(o.area_m2, u.area)}{o.huge ? ' · far bigger than a farm' : ''}</span>
                </button>
              ))}
            </div>
            <div className="sp-row"><button type="button" className="ghost" onClick={stopTool}>Cancel</button></div>
          </div>
        )}
        {newShape && (
          <NewShapeForm key={fromFile ? 'file' : 'drawn'} table={newShape.table} kinds={kinds} forShape={toolFor} size={draftSize} fromFile={fromFile}
            onCancel={stopTool}
            onSave={async (b, uid) => {
              try {
                const s = await saveShape(settings, { table: newShape.table, geometry: newShape.geometry, how: fromFile ? fromFile.how : 'drawn', uid: toolFor?.uid ?? uid, ...b })
                const forUid = toolFor?.uid
                stopTool()
                changed(forUid ? 'Outline drawn' : fromFile ? (fromFile.how === 'kgis' ? 'Outline brought in from K-GIS' : 'Outline brought in from the file') : 'Added to the map', [{ table: newShape.table, uid: s.uid, kind: forUid ? 'changed' : 'created' }])
                onPlant(null); onShape({ table: newShape.table, uid: s.uid })
              } catch (e) { setErr((e as Error).message) }
            }} />
        )}
        {newPlant && (
          <NewPlant settings={settings} at={newPlant} plantings={data['plantings.json']}
            onCancel={() => setNewPlant(null)}
            onMove={(p) => {
              setNewPlant(p)
              ;(map?.getSource('draft') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [p.lon, p.lat] }, properties: {} }] })
              map?.easeTo({ center: [p.lon, p.lat], duration: 600 })
            }}
            onSaved={(r) => {
              setNewPlant(null)
              changed(`${r.name} added`)
              onShape(null); onPlant(r.planting_uid)
            }} />
        )}

        {threeD && <ThreeDHint map={map} />}

        <div className="fm-corner">
          <PlaceSearch map={map} settings={settings} />
          <BasemapPicker value={basemap} onChange={setBasemap} picture={picture} wait={wait} droneWait={droneWait} drone={dronePic} flights={flights} flight={flight} onFlight={chooseFlight} />
          <div className="fm-units" title="How land sizes are shown">
            <select value={u.area} onChange={(e) => setUnits({ ...u, area: e.target.value as typeof u.area })} aria-label="Land sizes in">
              {LAND_UNITS.map((x) => <option key={x.key} value={x.key}>{x.short}</option>)}
            </select>
          </div>
        </div>

        {pickBar}

        <div className={`fm-legend${keyOpen ? '' : ' folded'}`}>
          <div className="fm-legend-top">
            <label className="fm-colourby">Colour by
              <select value={colourBy} onChange={(e) => setColourBy(e.target.value as ColourBy)}>
                {COLOUR_BY.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
            <button className="mf-x" onClick={() => { setKeyOpen(!keyOpen); localStorage.setItem('farmstories.mapkey', keyOpen ? 'folded' : 'open') }}
              aria-label={keyOpen ? 'Fold the key away' : 'Show the key'} title={keyOpen ? 'Fold the key away' : 'Show the key'}>{keyOpen ? '▾' : '▸'}</button>
          </div>
          {keyOpen && <div className="fm-keys">
            {legendRows.map(([k, c]) => <span key={k} className="key"><i style={{ background: c }} />{k}</span>)}
            <span className="key"><i className="ring" />Has a name</span>
          </div>}
        </div>

        {timeOn && (
          <div className="fm-time">
            <button className="solid" onClick={() => { if (timeAt >= today()) setTimeAt(firstDay); setPlaying(!playing) }}>{playing ? 'Pause' : 'Play'}</button>
            <input type="range" min={0} max={Math.max(1, Math.round((Date.parse(today()) - Date.parse(firstDay)) / 864e5))}
              value={Math.round((Date.parse(timeAt) - Date.parse(firstDay)) / 864e5)}
              onChange={(e) => { setPlaying(false); setTimeAt(new Date(Date.parse(firstDay) + Number(e.target.value) * 864e5).toISOString().slice(0, 10)) }} aria-label="Day" />
            <b>{new Date(timeAt + 'T00:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}</b>
            <span className="hint">{built.plantsShown} plants{basemap === 'satellite' && picture ? ` · satellite ${picture.date}` : basemap === 'satellite' && pics?.list.length ? '' : ''}{basemap === 'drone' && flight ? ` · drone photo ${flight.date}` : ''}</span>
          </div>
        )}

        <AreaDrawer settings={settings} rev={rev} open={drawer} setOpen={setDrawer} shown={built}
          onPick={(r) => {
            onPlant(null); onShape(r)
            const x = featureOf(r)
            const b = x && bounds([x.geometry as unknown as Geom])
            if (b && map) map.fitBounds(b, { padding: 140, maxZoom: 19.5, duration: 500 })
          }}
          onPlant={(uid) => { onShape(null); onPlant(uid) }}
          onDraw={(uid, layer, name) => { onPlant(null); onShape({ table: 'areas', uid }); actions.drawFor(uid, layer, name) }} />
      </div>
      {shape ? <ShapePanel settings={settings} sel={shape} kinds={kinds} rev={rev} onChanged={changed} onClose={() => { onShape(null); stopTool() }} act={viewOnly ? lockedActions : actions} /> : side ? storyPanel : null}
    </>
  )
}

function NewShapeForm({ table, kinds, forShape, size, fromFile, onSave, onCancel }: {
  table: MapTable; kinds: Kinds | null; forShape: { uid: string; layer: string; name: string | null } | null; size: string
  fromFile?: { layer: string; name: string; note: string; how: 'imported' | 'kgis' } | null
  onSave: (b: { layer: string; name: string | null; planned: boolean }, uid: string) => Promise<void>; onCancel: () => void
}) {
  const list = kinds?.[table] ?? []
  const [layer, setLayer] = useState(forShape?.layer ?? fromFile?.layer ?? (table === 'areas' ? 'plot' : list[0]?.value ?? ''))
  const [own, setOwn] = useState('')
  const [name, setName] = useState(forShape?.name ?? fromFile?.name ?? '')
  const [planned, setPlanned] = useState(false)
  // one save at a time, always under the same id: a double click (or a try again) can't make the shape twice
  const [uid] = useState(() => crypto.randomUUID().replace(/-/g, ''))
  const [busy, setBusy] = useState(false)
  const going = useRef(false)
  const save = async (b: { layer: string; name: string | null; planned: boolean }) => {
    if (going.current) return
    going.current = true; setBusy(true)
    try { await onSave(b, uid) } finally { going.current = false; setBusy(false) }
  }
  if (forShape) {
    return (
      <div className="fm-form">
        <h3>Save the outline of {forShape.name || 'this area'}?</h3>
        {size && <p className="fm-size">{size}</p>}
        <div className="sp-row"><button className="solid" disabled={busy} onClick={() => void save({ layer: forShape.layer, name: forShape.name, planned: false })}>Save</button><button className="ghost" onClick={onCancel}>Cancel</button></div>
      </div>
    )
  }
  return (
    <form className="fm-form" onSubmit={(e) => { e.preventDefault(); void save({ layer: (layer === '_own' ? own : layer).trim().toLowerCase().replace(/\s+/g, '_'), name: name.trim() || null, planned }) }}>
      <h3>{fromFile ? `From ${fromFile.how === 'kgis' ? 'K-GIS' : 'the file'}: what is it?` : 'What is it?'}</h3>
      {size && <p className="fm-size">{size}</p>}
      {fromFile?.note && <p className="hint">{fromFile.note}</p>}
      <label>Kind
        <select value={layer} onChange={(e) => setLayer(e.target.value)} autoFocus>
          {table === 'areas' && <option value="section">Section</option>}
          {table === 'areas' && <option value="field">Field</option>}
          {list.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
          {table === 'areas' && <option value="irrigation_zone">Irrigation zone</option>}
          <option value="_own">Something else…</option>
        </select>
      </label>
      {layer === '_own' && <label>Call it<input value={own} onChange={(e) => setOwn(e.target.value)} placeholder="e.g. orchard, pasture, windbreak" maxLength={40} /></label>}
      <label>Name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="optional" maxLength={120} /></label>
      <label className="sp-check"><input type="checkbox" checked={planned} onChange={(e) => setPlanned(e.target.checked)} /> Planned, not there yet</label>
      <div className="sp-row"><button className="solid" disabled={layer === '_own' && !own.trim()}>Save</button><button type="button" className="ghost" onClick={onCancel}>Cancel</button></div>
    </form>
  )
}


/** What to do with a plant (or a shape) right away, from a right-click on the map. */
function PlantMenu({ data, menu, live, close, open, act, openShape, zoom }: {
  data: FarmData; menu: { x: number; y: number; uid: string; shape?: { table: 'spots' | 'lines' | 'areas'; uid: string; name: string } }; live: boolean
  close: () => void; open: (uid: string) => void; act: (uid: string, a: PlantAct) => void
  openShape: (r: { table: 'spots' | 'lines' | 'areas'; uid: string }) => void; zoom: (uid: string) => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const off = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) close() }
    window.addEventListener('mousedown', off, true)
    ref.current?.querySelector('button')?.focus()
    return () => window.removeEventListener('mousedown', off, true)
  }, [close])
  const p = menu.uid ? data['plantings.json'][menu.uid] : null
  const run = (f: () => void) => () => { close(); f() }
  // keep it inside the map
  const style = { left: Math.max(8, Math.min(menu.x, (ref.current?.parentElement?.clientWidth ?? 9999) - 230)), top: Math.max(8, Math.min(menu.y, (ref.current?.parentElement?.clientHeight ?? 9999) - 300)) }
  const keys = (e: React.KeyboardEvent) => {
    const bs = [...(ref.current?.querySelectorAll('button') ?? [])] as HTMLButtonElement[]
    const i = bs.indexOf(document.activeElement as HTMLButtonElement)
    if (e.key === 'ArrowDown') { e.preventDefault(); bs[(i + 1) % bs.length]?.focus() }
    if (e.key === 'ArrowUp') { e.preventDefault(); bs[(i - 1 + bs.length) % bs.length]?.focus() }
    if (e.key === 'Escape') close()
  }
  if (!p && menu.shape) return (
    <div ref={ref} className="fm-menu" style={style} role="menu" onKeyDown={keys} onContextMenu={(e) => e.preventDefault()}>
      <p className="fm-menu-head"><b>{menu.shape.name}</b></p>
      <button role="menuitem" onClick={run(() => openShape(menu.shape!))}><span aria-hidden>📋</span>Open its details</button>
    </div>
  )
  if (!p) return null
  const name = p.nickname ?? `${p.label ?? 'A plant'}${p.number != null ? ` #${p.number}` : ''}`
  const alive = p.status === 'alive'
  return (
    <div ref={ref} className="fm-menu" style={style} role="menu" onKeyDown={keys} onContextMenu={(e) => e.preventDefault()}>
      <p className="fm-menu-head"><b>{name}</b>{p.nickname && <small>{p.label}{p.number != null ? ` #${p.number}` : ''}</small>}</p>
      <button role="menuitem" onClick={run(() => open(menu.uid))}><span aria-hidden>📖</span>Open its story</button>
      {live && <>
        <button role="menuitem" onClick={run(() => act(menu.uid, 'add'))}><span aria-hidden>✍️</span>Add to its story</button>
        {alive && <button role="menuitem" onClick={run(() => act(menu.uid, 'height'))}><span aria-hidden>📏</span>Add a height</button>}
        {alive && <button role="menuitem" onClick={run(() => act(menu.uid, 'harvest'))}><span aria-hidden>🧺</span>Record a harvest</button>}
        {alive && <button role="menuitem" onClick={run(() => act(menu.uid, 'name'))}><span aria-hidden>🏷️</span>{p.nickname ? 'Rename it' : 'Give it a name'}</button>}
        <button role="menuitem" onClick={run(() => act(menu.uid, 'edit'))}><span aria-hidden>✏️</span>Change details</button>
      </>}
      <button role="menuitem" onClick={run(() => zoom(menu.uid))}><span aria-hidden>🔍</span>Zoom in to it</button>
    </div>
  )
}
