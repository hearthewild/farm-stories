// The farm drawn on the map, in Hear The Wild's pigment colours. Paint
// changes with the background so plants stay easy to see on satellite.
import type * as maplibregl from 'maplibre-gl'
import type { Basemap } from './basemaps'
import type { FarmData } from './types'

export const LAYER_COLOURS: [string, string][] = [
  ['Canopy', '#1f6f4a'],
  ['Sub-canopy', '#5f8a14'],
  ['Understory', '#b9700b'],
  ['Climber', '#c4552b'],
]
export const OCHRE = '#f2a93b'

type Style = maplibregl.StyleSpecification

export function withFarm(base: Style, data: FarmData, b: Basemap): Style {
  const sat = b === 'satellite'
  const map = b === 'map'
  const colour = ['match', ['get', 'canopy_layer'], ...LAYER_COLOURS.flat(), '#77867b'] as unknown as maplibregl.ExpressionSpecification
  const sources: Style['sources'] = {
    areas: { type: 'geojson', data: data['areas.geojson'] },
    lines: { type: 'geojson', data: data['lines.geojson'] },
    spots: { type: 'geojson', data: data['spots.geojson'] },
  }
  const layers: maplibregl.LayerSpecification[] = [
    {
      id: 'areas-fill', type: 'fill', source: 'areas',
      paint: {
        'fill-color': ['match', ['get', 'layer'],
          'plot', '#e3e8d2', 'grove', '#d5e3c6', 'water', '#a9cbd9', 'road', '#d9cdb8', 'building', '#dcc2ac', '#e0e3cf'],
        'fill-opacity': sat ? ['match', ['get', 'layer'], 'water', 0.25, 0.06] : map ? 0.55 : 0.9,
      },
    },
    {
      id: 'areas-line', type: 'line', source: 'areas',
      paint: { 'line-color': sat ? '#fbf7ee' : '#6f7f63', 'line-width': sat ? 1.6 : 1.2, 'line-opacity': sat ? 0.85 : 1 },
    },
    { id: 'lines', type: 'line', source: 'lines', paint: { 'line-color': '#2878b5', 'line-width': 2, 'line-dasharray': [2, 1.5] } },
    {
      id: 'spots-halo', type: 'circle', source: 'spots', filter: ['!=', ['get', 'nickname'], null],
      paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 6, 20, 15],
        'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': OCHRE, 'circle-stroke-width': 1.5,
      },
    },
    {
      id: 'spots', type: 'circle', source: 'spots',
      paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 3.5, 20, 10],
        'circle-color': colour,
        'circle-stroke-color': sat ? '#ffffff' : '#fbf7ee',
        'circle-stroke-width': sat ? 1.6 : 1.2,
      },
    },
    {
      id: 'spots-candidate', type: 'circle', source: 'spots', filter: ['in', ['get', 'planting_uid'], ['literal', []]],
      paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 7, 20, 16],
        'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': sat ? '#ffffff' : '#1f6f4a', 'circle-stroke-width': 2,
        'circle-stroke-opacity': 0.9,
      },
    },
    {
      id: 'spots-selected', type: 'circle', source: 'spots', filter: ['==', ['get', 'planting_uid'], ''],
      paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 10, 20, 20],
        'circle-color': 'rgba(242,169,59,0.18)', 'circle-stroke-color': OCHRE, 'circle-stroke-width': 3,
      },
    },
  ]
  return { ...base, sources: { ...base.sources, ...sources }, layers: [...base.layers, ...layers] }
}
