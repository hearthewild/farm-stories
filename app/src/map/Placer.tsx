// Putting a drawing in its place on the map: a sketch (a PDF page or a photo of the land's sketch) to trace over, or a
// surveyor's CAD drawing in their own grid. The farmer clicks a point on the drawing, then where it really is; then a
// second one. The drawing is moved, turned and (for a sketch) sized to fit. Nothing leaves this computer, and nothing
// is kept: the sketch is only shown, and a drawing's shapes are offered like a file's outlines.
import { useEffect, useMemo, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'

export type LocalShape = { name: string | null; ring: number[][]; area_m2: number }
export type Placeable =
  | { kind: 'image'; url: string; w: number; h: number; name: string; pages?: number; page?: number }
  | { kind: 'drawing'; shapes: LocalShape[]; lines: number[][][]; unit: string; size: number[]; notes: string[] }

/** Where the drawing is: drawing point P (x right, y up) → metres east and north of (lon0, lat0): s·Rot(θ)·P + t. */
type Fit = { lon0: number; lat0: number; s: number; th: number; tx: number; ty: number }
type XY = [number, number]

// metres in a degree at the drawing's latitude (WGS 84): right to a few parts in a million across a farm
const perLat = (lat: number) => { const r = lat * Math.PI / 180; return 111_132.954 - 559.822 * Math.cos(2 * r) + 1.175 * Math.cos(4 * r) }
const perLon = (lat: number) => { const r = lat * Math.PI / 180; return 111_412.84 * Math.cos(r) - 93.5 * Math.cos(3 * r) }
const toLL = (f: Fit, m: XY): [number, number] => [f.lon0 + m[0] / perLon(f.lat0), f.lat0 + m[1] / perLat(f.lat0)]
const toM = (f: Fit, ll: { lng: number; lat: number }): XY => [(ll.lng - f.lon0) * perLon(f.lat0), (ll.lat - f.lat0) * perLat(f.lat0)]
const fwd = (f: Fit, p: XY): XY => {
  const c = Math.cos(f.th), s = Math.sin(f.th)
  return [f.s * (c * p[0] - s * p[1]) + f.tx, f.s * (s * p[0] + c * p[1]) + f.ty]
}
const back = (f: Fit, m: XY): XY => {
  const c = Math.cos(-f.th), s = Math.sin(-f.th), x = (m[0] - f.tx) / f.s, y = (m[1] - f.ty) / f.s
  return [c * x - s * y, s * x + c * y]
}
/** The drawing's own points (an image's pixels have y going down). */
const imgP = (x: number, y: number): XY => [x, -y]
/** The middle of the sketch or drawing, in its own points: what turning and sizing by hand go around. */
const middle = (item: Placeable): XY => item.kind === 'image' ? imgP(item.w / 2, item.h / 2) : [item.size[0] / 2, item.size[1] / 2]
/** Change the turn and size while keeping the point P where it is on the map. */
const around = (f: Fit, P: XY, th: number, sc: number): Fit => {
  const C = fwd(f, P), c = Math.cos(th), sn = Math.sin(th)
  return { ...f, th, s: sc, tx: C[0] - sc * (c * P[0] - sn * P[1]), ty: C[1] - sc * (sn * P[0] + c * P[1]) }
}
const deg = (th: number) => { const d = ((th * 180 / Math.PI) % 360 + 540) % 360 - 180; return Math.round(d * 10) / 10 }

const SRC = 'placer-img', LINES = 'placer-lines', MARKS = 'placer-marks'
const empty = { type: 'FeatureCollection' as const, features: [] }

type Step = 'a' | 'a-map' | 'b' | 'b-map' | 'placed'

export default function Placer({ map, item, onPlacing, onClose, onShapes, onPage }: {
  map: maplibregl.Map
  item: Placeable
  onPlacing: (on: boolean) => void
  onClose: () => void
  /** a drawing, placed: its closed shapes in longitude and latitude, to pick from */
  onShapes?: (fc: GeoJSON.FeatureCollection) => void
  /** a PDF with several pages: show another */
  onPage?: (n: number) => void
}) {
  const [fit, setFit] = useState<Fit>(() => start(map, item))
  const [step, setStep] = useState<Step>('a')
  const [a, setA] = useState<XY | null>(null)          // the first point, on the drawing
  const [b, setB] = useState<XY | null>(null)
  const [see, setSee] = useState(0.6)
  const [keepSize, setKeepSize] = useState(item.kind === 'drawing')
  const [drag, setDrag] = useState(false)             // move it by dragging, instead of moving the map
  const fitRef = useRef(fit); fitRef.current = fit
  const st = useRef({ step, a, b, keepSize, drag }); st.current = { step, a, b, keepSize, drag }

  useEffect(() => { onPlacing(step !== 'placed') }, [step]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onPlacing(false), []) // eslint-disable-line react-hooks/exhaustive-deps
  // a new page: same place
  useEffect(() => { if (item.kind === 'image') setFit((f) => ({ ...f })) }, [item])

  // ---- what the map shows: the sketch (under the farm), the drawing's lines, the points picked
  const drawingFC = useMemo(() => (f: Fit) => {
    if (item.kind !== 'drawing') return empty
    const ll = (r: number[][]) => r.map((p) => toLL(f, fwd(f, [p[0], p[1]])))
    return { type: 'FeatureCollection' as const, features: [
      ...item.lines.map((r) => ({ type: 'Feature' as const, properties: { k: 'line' }, geometry: { type: 'LineString' as const, coordinates: ll(r) } })),
      ...item.shapes.map((x) => ({ type: 'Feature' as const, properties: { k: 'shape' }, geometry: { type: 'LineString' as const, coordinates: ll(x.ring) } })),
    ] }
  }, [item])
  useEffect(() => {
    const corners = (f: Fit) => item.kind === 'image'
      ? [imgP(0, 0), imgP(item.w, 0), imgP(item.w, item.h), imgP(0, item.h)].map((p) => toLL(f, fwd(f, p))) as [[number, number], [number, number], [number, number], [number, number]]
      : null
    const marks = () => {
      const f = fitRef.current, s = st.current
      const pts = (s.step === 'placed' ? [] : [s.a, s.b]).filter(Boolean).map((p, i) => ({ type: 'Feature' as const, properties: { n: String(i + 1) }, geometry: { type: 'Point' as const, coordinates: toLL(f, fwd(f, p!)) } }))
      return { type: 'FeatureCollection' as const, features: pts }
    }
    const put = () => {
      try { draw() } catch { /* the background is still being set up: 'styledata' or 'idle' tries again */ }
    }
    const draw = () => {
      const f = fitRef.current
      const c = corners(f)
      if (c) {
        const src = map.getSource(SRC) as maplibregl.ImageSource | undefined
        if (!src) {
          map.addSource(SRC, { type: 'image', url: item.kind === 'image' ? item.url : '', coordinates: c })
          map.addLayer({ id: SRC, type: 'raster', source: SRC, paint: { 'raster-opacity': see, 'raster-fade-duration': 0 } }, map.getLayer('contours') ? 'contours' : undefined)
        } else src.setCoordinates(c)
        if (map.getLayer(SRC)) map.setPaintProperty(SRC, 'raster-opacity', see)
      }
      if (item.kind === 'drawing') {
        const src = map.getSource(LINES) as maplibregl.GeoJSONSource | undefined
        if (!src) {
          map.addSource(LINES, { type: 'geojson', data: drawingFC(f) })
          map.addLayer({ id: LINES, type: 'line', source: LINES, paint: { 'line-color': ['match', ['get', 'k'], 'shape', '#ff6b1a', '#f1f3f5'], 'line-width': ['match', ['get', 'k'], 'shape', 2.5, 1.2], 'line-opacity': see + 0.3 } })
        } else src.setData(drawingFC(f))
      }
      const m = map.getSource(MARKS) as maplibregl.GeoJSONSource | undefined
      if (!m) {
        map.addSource(MARKS, { type: 'geojson', data: marks() })
        map.addLayer({ id: MARKS, type: 'circle', source: MARKS, paint: { 'circle-radius': 7, 'circle-color': '#d9480f', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } })
        map.addLayer({ id: MARKS + '-n', type: 'symbol', source: MARKS, layout: { 'text-field': ['get', 'n'], 'text-size': 11, 'text-font': ['Noto Sans Bold'], 'text-allow-overlap': true }, paint: { 'text-color': '#fff' } })
      } else m.setData(marks())
    }
    put()
    // a new background wipes the map's own layers: put them back once it has loaded
    const readd = () => { if (!map.getSource(MARKS)) put() }
    map.on('styledata', readd)
    map.on('idle', readd)
    return () => { map.off('styledata', readd); map.off('idle', readd) }
  }, [map, item, fit, see, a, b, step, drawingFC])
  // gone when closed
  useEffect(() => () => {
    for (const id of [MARKS + '-n', MARKS, LINES, SRC]) if (map.getLayer(id)) map.removeLayer(id)
    for (const id of [MARKS, LINES, SRC]) if (map.getSource(id)) map.removeSource(id)
  }, [map, item.kind])

  // ---- clicks: a point on the drawing, then where it really is
  useEffect(() => {
    const snap = (e: maplibregl.MapMouseEvent): XY => {
      const f = fitRef.current
      const p = back(f, toM(f, e.lngLat))
      if (item.kind !== 'drawing') return p
      let best: XY = p, bd = 12 * 12            // a corner within 12 pixels of the click
      for (const r of [...item.shapes.map((x) => x.ring), ...item.lines]) for (const q of r) {
        const s = map.project(toLL(f, fwd(f, [q[0], q[1]])))
        const d = (s.x - e.point.x) ** 2 + (s.y - e.point.y) ** 2
        if (d < bd) { bd = d; best = [q[0], q[1]] }
      }
      return best
    }
    const click = (e: maplibregl.MapMouseEvent) => {
      const s = st.current, f = fitRef.current
      if (s.drag) return                          // dragging it, not picking points
      if (s.step === 'a') { setA(snap(e)); setStep('a-map') }
      else if (s.step === 'a-map' && s.a) {
        const now = fwd(f, s.a), want = toM(f, e.lngLat)
        setFit({ ...f, tx: f.tx + want[0] - now[0], ty: f.ty + want[1] - now[1] }); setStep('b')
      } else if (s.step === 'b') {
        const p = snap(e)
        if (s.a && Math.hypot(p[0] - s.a[0], p[1] - s.a[1]) < 1e-9) return
        setB(p); setStep('b-map')
      } else if (s.step === 'b-map' && s.a && s.b) {
        const A = fwd(f, s.a), B = fwd(f, s.b), W = toM(f, e.lngLat)
        const v1: XY = [B[0] - A[0], B[1] - A[1]], v2: XY = [W[0] - A[0], W[1] - A[1]]
        const k = s.keepSize ? 1 : Math.hypot(...v2) / Math.hypot(...v1)
        const ph = Math.atan2(v2[1], v2[0]) - Math.atan2(v1[1], v1[0])
        const c = Math.cos(ph), sn = Math.sin(ph), dx = f.tx - A[0], dy = f.ty - A[1]
        setFit({ ...f, s: f.s * k, th: f.th + ph, tx: k * (c * dx - sn * dy) + A[0], ty: k * (sn * dx + c * dy) + A[1] })
        setStep('placed')
      }
    }
    map.on('click', click)
    map.getCanvas().style.cursor = step === 'placed' ? '' : 'crosshair'
    return () => { map.off('click', click); map.getCanvas().style.cursor = '' }
  }, [map, item, step])

  // ---- by hand: drag it to move it (the map stands still meanwhile)
  useEffect(() => {
    if (!drag) return
    map.dragPan.disable()
    let from: XY | null = null
    const down = (e: maplibregl.MapMouseEvent) => { from = toM(fitRef.current, e.lngLat); e.preventDefault() }
    const move = (e: maplibregl.MapMouseEvent) => {
      if (!from) return
      const f = fitRef.current, now = toM(f, e.lngLat)
      setFit({ ...f, tx: f.tx + now[0] - from[0], ty: f.ty + now[1] - from[1] }); from = now
    }
    const up = () => { from = null }
    map.on('mousedown', down); map.on('mousemove', move); map.on('mouseup', up)
    map.getCanvas().style.cursor = 'move'
    return () => { map.off('mousedown', down); map.off('mousemove', move); map.off('mouseup', up); map.dragPan.enable(); map.getCanvas().style.cursor = '' }
  }, [map, drag])
  const turnTo = (th: number) => setFit((f) => around(f, middle(item), th, f.s))
  const turnBy = (d: number) => turnTo(fit.th + d * Math.PI / 180)
  const sizeBy = (k: number) => setFit((f) => around(f, middle(item), f.th, f.s * k))

  const again = () => { setA(null); setB(null); setStep('a') }
  const send = () => {
    if (item.kind !== 'drawing' || !onShapes) return
    const f = fit
    onShapes({ type: 'FeatureCollection', features: item.shapes.map((x) => ({ type: 'Feature', properties: { name: x.name },
      geometry: { type: 'Polygon', coordinates: [x.ring.map((p) => toLL(f, fwd(f, [p[0], p[1]])))] } })) })
  }
  const what = item.kind === 'image' ? 'the sketch' : 'the drawing'
  const HINT: Record<Step, string> = {
    a: `1 of 4 · Click a point you can find on ${what} and on the map: a corner of the boundary, a well, a bend in the road.`,
    'a-map': '2 of 4 · Now click where that point really is on the map.',
    b: `3 of 4 · Click a second point on ${what}, far from the first.`,
    'b-map': '4 of 4 · And click where it really is.',
    placed: item.kind === 'image' ? 'In place. Draw over it with Area or Line; it stays shown until you remove it.' : 'In place. Check it against the satellite picture.',
  }
  const real = item.kind === 'image' && step === 'placed' ? `About ${Math.round(item.w * fit.s)} × ${Math.round(item.h * fit.s)} m on the ground.` : ''
  const off = item.kind === 'drawing' && !keepSize && step === 'placed' && Math.abs(fit.s - 1) > 0.05
    ? `It had to be made ${fit.s > 1 ? 'bigger' : 'smaller'} by ${Math.round(Math.abs(fit.s - 1) * 100)}%: is its unit (${item.unit}) right, or were the points a little off?` : ''

  return (
    <div className={`fm-form fm-placer${step === 'placed' && item.kind === 'image' ? ' placed' : ''}`} role="dialog" aria-label={item.kind === 'image' ? 'Place a sketch' : 'Place a drawing'}>
      <h3>{item.kind === 'image' ? (step === 'placed' ? 'Sketch' : 'Trace over a sketch') : 'Place the drawing'}</h3>
      {!(step === 'placed' && item.kind === 'image') && <p className="hint" role="status">{HINT[step]}</p>}
      {item.kind === 'drawing' && step === 'a' && <p className="hint">The drawing is in the surveyor’s own grid ({Math.round(item.size[0])} × {Math.round(item.size[1])} m), so the map can’t tell where it goes. Corners snap.{item.notes.map((n) => ` ${n.charAt(0).toUpperCase()}${n.slice(1)}.`).join('')}</p>}
      {real && <p className="hint">{real}</p>}
      {off && <p className="hint">{off}</p>}
      {item.kind === 'image' && (item.pages ?? 1) > 1 && onPage && (
        <label>Page<select value={item.page ?? 1} onChange={(e) => onPage(Number(e.target.value))}>
          {Array.from({ length: Math.min(item.pages ?? 1, 200) }, (_, i) => <option key={i} value={i + 1}>{i + 1} of {item.pages}</option>)}</select></label>
      )}
      <label>See through<input type="range" min={0.15} max={1} step={0.05} value={see} onChange={(e) => setSee(Number(e.target.value))} /></label>
      <div className="sp-hand" role="group" aria-label="Turn, size and move by hand">
        <label>Turn <b>{deg(fit.th)}°</b>
          <input type="range" min={-180} max={180} step={0.5} value={deg(fit.th)} onChange={(e) => turnTo(Number(e.target.value) * Math.PI / 180)} aria-label="Turn it" />
        </label>
        <div className="sp-row">
          <button className="ghost small" onClick={() => turnBy(5)} title="Turn 5° anticlockwise">↺ 5°</button>
          <button className="ghost small" onClick={() => turnBy(1)} title="Turn 1° anticlockwise">↺ 1°</button>
          <button className="ghost small" onClick={() => turnBy(-1)} title="Turn 1° clockwise">1° ↻</button>
          <button className="ghost small" onClick={() => turnBy(-5)} title="Turn 5° clockwise">5° ↻</button>
        </div>
        {!(item.kind === 'drawing' && keepSize) && <div className="sp-row">
          <span className="hint">Size</span>
          <button className="ghost small" onClick={() => sizeBy(1 / 1.1)} title="10% smaller">−10%</button>
          <button className="ghost small" onClick={() => sizeBy(1 / 1.02)} title="2% smaller">−2%</button>
          <button className="ghost small" onClick={() => sizeBy(1.02)} title="2% bigger">+2%</button>
          <button className="ghost small" onClick={() => sizeBy(1.1)} title="10% bigger">+10%</button>
        </div>}
        <label className="sp-check"><input type="checkbox" checked={drag} onChange={(e) => setDrag(e.target.checked)} /> Drag it to move it (the map stays still)</label>
        <p className="hint">Or let the four clicks above do it: two points on {what} and where they really are turn and size it for you.</p>
      </div>
      {item.kind === 'drawing' && step !== 'placed' && (
        <label className="sp-check"><input type="checkbox" checked={keepSize} onChange={(e) => setKeepSize(e.target.checked)} /> Keep its real size (only move and turn it)</label>
      )}
      <div className="sp-row">
        {item.kind === 'drawing' && step === 'placed' && <button className="solid" onClick={send}>Use its shapes</button>}
        {step !== 'a' && <button className="ghost" onClick={again}>{step === 'placed' ? 'Place again' : 'Start again'}</button>}
        <button className="ghost" onClick={onClose}>{item.kind === 'image' ? 'Remove the sketch' : 'Cancel'}</button>
      </div>
      <p className="hint">{step === 'placed' && item.kind === 'image' ? 'Draw over it with Area or Line. ' : ''}Shown on this computer only{item.kind === 'image' ? ': the sketch isn’t kept' : ''}.</p>
    </div>
  )
}

/** First guess: the drawing in the middle of the view; a sketch about half the view wide, a drawing at its real size. */
function start(map: maplibregl.Map, item: Placeable): Fit {
  const c = map.getCenter()
  const f0: Fit = { lon0: c.lng, lat0: c.lat, s: 1, th: 0, tx: 0, ty: 0 }
  if (item.kind === 'image') {
    const b = map.getBounds()
    const wide = toM(f0, { lng: b.getEast(), lat: c.lat })[0] - toM(f0, { lng: b.getWest(), lat: c.lat })[0]
    const s = Math.min(wide * 0.5, 400) / Math.max(1, item.w)       // at most 400 m across: about a farm
    return { ...f0, s, tx: -s * item.w / 2, ty: s * item.h / 2 }
  }
  return { ...f0, tx: -item.size[0] / 2, ty: -item.size[1] / 2 }
}
