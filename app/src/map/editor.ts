// Drawing and reshaping on the farm map with Terra Draw (MIT) and its MapLibre adapter (MIT). One shape is edited at a
// time: it is copied into Terra Draw, changed there, and saved through the engine when the owner presses Done. New
// corners snap to the corners and edges of the farm's other shapes, so neighbouring plots share a boundary.
import * as maplibregl from 'maplibre-gl'
import { TerraDraw, TerraDrawLineStringMode, TerraDrawPointMode, TerraDrawPolygonMode, TerraDrawSelectMode, type GeoJSONStoreFeatures } from 'terra-draw'
import { TerraDrawMapLibreGLAdapter } from 'terra-draw-maplibre-gl-adapter'
import type { Geom } from '../farm'

export type DrawKind = 'polygon' | 'linestring' | 'point'
type Pos = number[]
type Snap = () => Pos[][]                       // the rings and lines to snap to, in lon/lat

const OCHRE = '#f2a93b'
const INK = '#3c4a33'
const SNAP_PX = 12

/** The nearest corner (or point on an edge) of the farm's shapes within SNAP_PX pixels of the pointer. Each corner's
 *  place on screen is worked out once and kept until the map moves or the farm changes: working out every corner of
 *  the farm at every mouse move (with the ground's height when 3D is on) made dragging a pipe or valve slow. */
function snapper(map: maplibregl.Map, shapes: Snap) {
  type Px = { x: number; y: number }
  let key: unknown = null, view = 0, seen = -1
  let kept: { line: Pos[]; px: Px[]; box: [number, number, number, number] }[] = []
  map.on('move', () => { view++ })
  const shown = () => {
    const now = shapes()
    if (now === key && view === seen) return kept
    key = now; seen = view
    kept = now.map((line) => {
      const px = line.map((c) => map.project([c[0], c[1]]))
      const xs = px.map((q) => q.x), ys = px.map((q) => q.y)
      return { line, px, box: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] }
    })
    return kept
  }
  return (e: { lng: number; lat: number }) => {
    const p = map.project([e.lng, e.lat])
    let best: Pos | undefined
    let bestD = SNAP_PX
    let corner = false
    for (const { line, px, box } of shown()) {
      if (p.x < box[0] - SNAP_PX || p.x > box[2] + SNAP_PX || p.y < box[1] - SNAP_PX || p.y > box[3] + SNAP_PX) continue
      for (let i = 0; i < px.length; i++) {
        const d = Math.hypot(px[i].x - p.x, px[i].y - p.y)
        if (d < bestD || (d < SNAP_PX * 0.8 && !corner)) { bestD = d; best = line[i]; corner = true }
      }
      if (corner) continue
      for (let i = 0; i < px.length - 1; i++) {
        const a = px[i], b = px[i + 1]
        const dx = b.x - a.x, dy = b.y - a.y
        const L = dx * dx + dy * dy || 1e-9
        const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / L))
        const q = { x: a.x + t * dx, y: a.y + t * dy }
        const d = Math.hypot(q.x - p.x, q.y - p.y)
        if (d < bestD) {
          bestD = d
          const ll = map.unproject([q.x, q.y])
          best = [ll.lng, ll.lat]
        }
      }
    }
    return best
  }
}

export class Editor {
  private draw: TerraDraw | null = null
  private editing: string | null = null
  private map: maplibregl.Map
  private shapes: Snap
  constructor(map: maplibregl.Map, shapes: Snap) { this.map = map; this.shapes = shapes }

  private ensure(): TerraDraw {
    if (this.draw) return this.draw
    const snap = snapper(this.map, this.shapes)
    const toCustom = (ev: { lng: number; lat: number }) => snap(ev)
    const styles = {
      fillColor: OCHRE as `#${string}`, fillOpacity: 0.2, outlineColor: OCHRE as `#${string}`, outlineWidth: 3,
      closingPointColor: INK as `#${string}`, closingPointWidth: 6, closingPointOutlineColor: '#ffffff' as `#${string}`, closingPointOutlineWidth: 2,
    }
    const draw = new TerraDraw({
      adapter: new TerraDrawMapLibreGLAdapter({ map: this.map, prefixId: 'td' }),
      modes: [
        new TerraDrawPolygonMode({ snapping: { toCustom, toCoordinate: true }, styles }),
        new TerraDrawLineStringMode({ snapping: { toCustom, toCoordinate: true }, styles: { lineStringColor: OCHRE as `#${string}`, lineStringWidth: 3 } }),
        new TerraDrawPointMode({ styles: { pointColor: OCHRE as `#${string}`, pointWidth: 7, pointOutlineColor: '#ffffff' as `#${string}`, pointOutlineWidth: 2 } }),
        new TerraDrawSelectMode({
          keyEvents: { deselect: null, delete: null, rotate: null, scale: null },
          flags: {
            polygon: { feature: { draggable: true, coordinates: { draggable: true, midpoints: true, deletable: true, snappable: { toCustom } } } },
            linestring: { feature: { draggable: true, coordinates: { draggable: true, midpoints: true, deletable: true, snappable: { toCustom } } } },
            point: { feature: { draggable: true } },
          },
          styles: {
            selectedPolygonColor: OCHRE as `#${string}`, selectedPolygonFillOpacity: 0.18, selectedPolygonOutlineColor: OCHRE as `#${string}`, selectedPolygonOutlineWidth: 3,
            selectedLineStringColor: OCHRE as `#${string}`, selectedLineStringWidth: 4,
            selectionPointColor: '#ffffff' as `#${string}`, selectionPointOutlineColor: INK as `#${string}`, selectionPointWidth: 6, selectionPointOutlineWidth: 2,
            midPointColor: OCHRE as `#${string}`, midPointOutlineColor: '#ffffff' as `#${string}`, midPointWidth: 4, midPointOutlineWidth: 1,
          },
        }),
      ],
    })
    draw.start()
    this.draw = draw
    return draw
  }

  get active() { return !!this.draw }

  /** Starts drawing a new shape; `done` gets its geometry once it is finished (double-click or the first corner). */
  drawNew(kind: DrawKind, done: (g: Geom) => void, change?: (g: Geom | null) => void) {
    this.stop()                                   // a fresh instance each time, so no old listeners linger
    const d = this.ensure()
    d.setMode(kind)
    d.on('change', () => {
      const f = d.getSnapshot().find((x) => x.properties?.mode === kind)
      change?.(f ? clean(f) : null)
    })
    d.on('finish', (id) => {
      const f = d.getSnapshotFeature(id)
      if (f) done(clean(f))
    })
  }

  /** Puts one shape into edit: its corners can be dragged, added (from the midpoints) and removed (right-click). */
  edit(g: Geom, change?: (g: Geom) => void) {
    this.stop()
    const d = this.ensure()
    d.setMode('select')
    const mode = g.type === 'Polygon' ? 'polygon' : g.type === 'LineString' ? 'linestring' : 'point'
    const [res] = d.addFeatures([{ type: 'Feature', geometry: g, properties: { mode } } as GeoJSONStoreFeatures])
    if (!res?.valid) throw new Error(res?.reason || 'That shape cannot be edited here')
    this.editing = String(res.id)
    d.selectFeature(res.id!)
    d.on('change', (ids) => {
      if (this.editing && ids.map(String).includes(this.editing)) {
        const f = d.getSnapshotFeature(this.editing)
        if (f) change?.(clean(f))
      }
    })
  }

  /** The shape as edited so far. */
  current(): Geom | null {
    if (!this.draw || !this.editing) return null
    const f = this.draw.getSnapshotFeature(this.editing)
    return f ? clean(f) : null
  }

  stop() {
    if (!this.draw) return
    try { this.draw.stop() } catch { /* the map may already be gone */ }
    this.draw = null
    this.editing = null
  }
}

function clean(f: GeoJSONStoreFeatures): Geom {
  const g = f.geometry as Geom
  if (g.type === 'Point') return { type: 'Point', coordinates: [g.coordinates[0], g.coordinates[1]] }
  if (g.type === 'LineString') return { type: 'LineString', coordinates: g.coordinates.map((c) => [c[0], c[1]]) }
  return { type: 'Polygon', coordinates: [g.coordinates[0].map((c) => [c[0], c[1]])] }
}
