// Height labels along contour lines, for the farm map and the Water map. They are HTML, turned along their line:
// the maps carry no font files (so they work with no internet), and MapLibre can only draw text with them.
import * as maplibregl from 'maplibre-gl'
import type { ContourSet } from './drone'

export type ContourLabel = { text: string; angle: number }

/** Puts the labels on the map; returns a function that takes them off. Hidden when zoomed out past `minZoom`. */
export function contourLabels(map: maplibregl.Map, labels: GeoJSON.FeatureCollection | null | undefined, onPhoto: boolean, minZoom = 15.5): () => void {
  const marks: maplibregl.Marker[] = []
  for (const f of labels?.features ?? []) {
    if (f.geometry.type !== 'Point') continue
    const p = f.properties as ContourLabel
    const el = document.createElement('div')
    el.className = `ml-contour${onPhoto ? ' on-photo' : ''}`
    el.textContent = p.text
    marks.push(new maplibregl.Marker({ element: el, rotation: p.angle, rotationAlignment: 'map', pitchAlignment: 'map' })
      .setLngLat(f.geometry.coordinates as [number, number]).addTo(map))
  }
  const zoomed = () => {
    const hide = map.getZoom() < minZoom
    for (const m of marks) m.getElement().style.visibility = hide ? 'hidden' : ''
  }
  zoomed()
  map.on('zoom', zoomed)
  return () => { map.off('zoom', zoomed); marks.forEach((m) => m.remove()) }
}

/** The contour lines' look: pale over photos, brown on paper; dashed when they are only a rough guide. */
export function contourPaint(onPhoto: boolean, rough: boolean): maplibregl.LineLayerSpecification['paint'] {
  return {
    'line-color': onPhoto ? '#f4efe2' : '#8a6a3c',
    'line-opacity': ['case', ['get', 'major'], 0.9, 0.55],
    'line-width': ['case', ['get', 'major'], 1.5, 0.8],
    ...(rough ? { 'line-dasharray': [4, 2] } : {}),
  }
}

/** A one-line description of where the lines come from, for a tick box or a key. */
export function contourSummary(c: ContourSet | null): string {
  if (!c?.source) return ''
  if (c.source === 'drone') return `every ${c.every_m} m, from your drone survey of ${c.date}`
  return `every ${c.every_m} m, rough (Copernicus GLO-30)`
}
