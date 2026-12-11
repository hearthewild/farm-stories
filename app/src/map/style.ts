// How the farm is drawn on the main map: areas and lines by kind, each plant as a crown of about its real size
// (coloured by the chosen "Colour by"), climbers tied to their tree, and in 3D, buildings and trees standing up.
// Colours are Hear The Wild's pigments; the crowns' colours are worked out in FarmMap (property "c").
import type * as maplibregl from 'maplibre-gl'
import type { Basemap } from '../basemaps'

type Style = maplibregl.StyleSpecification
type Expr = maplibregl.ExpressionSpecification

export const OCHRE = '#f2a93b'
export const LAYER_COLOURS: [string, string][] = [
  ['Canopy', '#1f6f4a'], ['Sub-canopy', '#5f8a14'], ['Understory', '#b9700b'], ['Climber', '#c4552b'], ['Ground cover', '#2f8f8a'],
]
export const NO_LAYER = '#7d8f80'

/** Area kinds: fill colour and the outline. */
export const AREA_KINDS: Record<string, { fill: string; line: string; label: string }> = {
  land: { fill: '#000000', line: '#3c4a33', label: "The farm's boundary" },
  plot: { fill: '#e3e8d2', line: '#6f7f63', label: 'Plots' },
  grove: { fill: '#cfe0bf', line: '#5e7b4c', label: 'Groves and blocks' },
  bed: { fill: '#ead9b8', line: '#9a7a45', label: 'Beds' },
  nursery: { fill: '#d9ead2', line: '#5f8a54', label: 'Nursery' },
  water: { fill: '#a9cbd9', line: '#2f6f8f', label: 'Water' },
  building: { fill: '#dcc2ac', line: '#8a6a50', label: 'Buildings' },
  road: { fill: '#d9cdb8', line: '#9a8b70', label: 'Roads and yards' },
  compost: { fill: '#cdb89a', line: '#7a5f3a', label: 'Compost' },
  wild: { fill: '#d4dcc4', line: '#7c8a68', label: 'Left wild' },
  irrigation_zone: { fill: '#2878b5', line: '#2878b5', label: 'Irrigation zones' },
}
export const AREA_OTHER = { fill: '#e0e3cf', line: '#6f7f63', label: 'Other areas' }

export const LINE_KINDS: Record<string, { colour: string; label: string }> = {
  fence: { colour: '#7a5230', label: 'Fences' },
  path: { colour: '#b08a5a', label: 'Paths' },
  irrigation_line: { colour: '#2878b5', label: 'Pipes' },
  swale: { colour: '#2a8f8a', label: 'Swales and trenches' },
  hedge: { colour: '#3f7a2f', label: 'Hedges' },
  stream: { colour: '#3a7fc2', label: 'Streams' },
}
export const LINE_OTHER = { colour: '#6b6b6b', label: 'Other lines' }

export const POINT_KINDS: Record<string, { colour: string; label: string }> = {
  tank: { colour: '#2f6f8f', label: 'Tanks' },
  borewell: { colour: '#3b4a9a', label: 'Borewells and wells' },
  valve: { colour: '#2a8f8a', label: 'Valves' },
  sensor: { colour: '#7a4a9a', label: 'Sensors' },
  hive: { colour: '#d08a10', label: 'Bee hives' },
  gate: { colour: '#7a5230', label: 'Gates' },
  equipment: { colour: '#6b6b6b', label: 'Equipment' },
  marker: { colour: '#8a8a7a', label: 'Markers' },
  nest: { colour: '#c4552b', label: 'Nests' },
}
export const POINT_OTHER = { colour: '#6b6b6b', label: 'Other points' }

const match = (prop: string, table: Record<string, string>, other: string): Expr =>
  ['match', ['get', prop], ...Object.entries(table).flat(), other] as unknown as Expr

export type FarmSources = {
  areas: GeoJSON.FeatureCollection; lines: GeoJSON.FeatureCollection; spots: GeoJSON.FeatureCollection
  points: GeoJSON.FeatureCollection; crowns: GeoJSON.FeatureCollection; trunks: GeoJSON.FeatureCollection
  /** a picture in the middle of each building, pond and compost heap */
  marks: GeoJSON.FeatureCollection
  /** the 3D trees: each crown as a few stacked, shaded tiers (a rounded crown, palm fronds, bamboo culms…) */
  tiers: GeoJSON.FeatureCollection
  climb: GeoJSON.FeatureCollection; draft: GeoJSON.FeatureCollection
  /** rings round the plants just looked for (a kind from the filter panel) */
  look: GeoJSON.FeatureCollection
}

export const SOURCE_NAMES = ['areas', 'lines', 'spots', 'points', 'marks', 'crowns', 'trunks', 'tiers', 'climb', 'draft', 'look'] as const

export function withFarmMap(base: Style, src: FarmSources, b: Basemap, threeD: boolean): Style {
  const sat = b === 'satellite'
  const fills = Object.fromEntries(Object.entries(AREA_KINDS).map(([k, v]) => [k, v.fill]))
  const outlines = Object.fromEntries(Object.entries(AREA_KINDS).map(([k, v]) => [k, sat ? '#fbf7ee' : v.line]))
  const sources: Style['sources'] = Object.fromEntries(SOURCE_NAMES.map((n) => [n, { type: 'geojson', data: src[n] }]))
  const vis = (on: boolean) => ({ visibility: on ? 'visible' : 'none' }) as const
  const layers: maplibregl.LayerSpecification[] = [
    {
      id: 'areas-fill', type: 'fill', source: 'areas', filter: ['all', ['!=', ['get', 'layer'], 'land'], ['!=', ['get', 'layer'], 'irrigation_zone']],
      paint: {
        'fill-color': match('layer', fills, AREA_OTHER.fill),
        'fill-opacity': ['*', ['case', ['==', ['get', 'planned'], 1], 0.45, 1], sat ? ['match', ['get', 'layer'], 'water', 0.3, 0.08] : b === 'map' ? 0.55 : 0.85] as unknown as Expr,
      },
    },
    { id: 'zones-fill', type: 'fill', source: 'areas', filter: ['==', ['get', 'layer'], 'irrigation_zone'], paint: { 'fill-color': '#2878b5', 'fill-opacity': 0.06 } },
    {
      id: 'areas-line', type: 'line', source: 'areas', filter: ['all', ['!=', ['get', 'planned'], 1], ['!=', ['get', 'layer'], 'irrigation_zone']],
      paint: {
        'line-color': match('layer', outlines, sat ? '#fbf7ee' : AREA_OTHER.line),
        'line-width': ['match', ['get', 'layer'], 'land', 3, 'plot', 2, 1.3] as unknown as Expr,
        'line-opacity': sat ? 0.9 : 1,
      },
    },
    {
      id: 'areas-planned', type: 'line', source: 'areas', filter: ['==', ['get', 'planned'], 1],
      paint: { 'line-color': sat ? '#ffffff' : '#c4552b', 'line-width': 2, 'line-dasharray': [2, 1.5] },
    },
    {
      id: 'zones-line', type: 'line', source: 'areas', filter: ['==', ['get', 'layer'], 'irrigation_zone'],
      paint: { 'line-color': sat ? '#9fd0ff' : '#2878b5', 'line-width': 1.2, 'line-dasharray': [1, 1.5] },
    },
    {
      id: 'lines', type: 'line', source: 'lines', layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: {
        'line-color': match('layer', Object.fromEntries(Object.entries(LINE_KINDS).map(([k, v]) => [k, v.colour])), LINE_OTHER.colour),
        'line-width': ['match', ['get', 'layer'], 'fence', 2.5, 'stream', 3, 'hedge', 4, 2] as unknown as Expr,
        'line-dasharray': [3, 1.5],
      },
    },
    { id: 'climb', type: 'line', source: 'climb', paint: { 'line-color': '#c4552b', 'line-width': 1.2, 'line-opacity': 0.8, 'line-dasharray': [1, 1] } },
    {
      id: 'crowns-fill', type: 'fill', source: 'crowns', layout: vis(!threeD),
      paint: { 'fill-color': ['get', 'c'], 'fill-opacity': ['case', ['==', ['get', 'status'], 'planned'], 0.25, ['==', ['get', 'status'], 'gone'], 0.15, sat ? 0.6 : 0.5] as unknown as Expr },
    },
    {
      id: 'crowns-rim', type: 'line', source: 'crowns', layout: vis(!threeD),
      paint: {
        'line-color': ['case', ['to-boolean', ['get', 'nickname']], OCHRE, sat ? '#ffffff' : ['get', 'c']] as unknown as Expr,
        'line-width': ['case', ['to-boolean', ['get', 'nickname']], 2, 1] as unknown as Expr,
        'line-opacity': 0.9,
      },
    },
    {
      id: 'buildings-3d', type: 'fill-extrusion', source: 'areas', layout: vis(threeD), filter: ['==', ['get', 'layer'], 'building'],
      paint: { 'fill-extrusion-color': '#cfb49a', 'fill-extrusion-height': ['coalesce', ['get', 'height_m'], 4] as unknown as Expr, 'fill-extrusion-opacity': 0.9 },
    },
    {
      // the trees' shadows on the ground, a little to the side of each crown
      id: 'shadows-3d', type: 'fill', source: 'crowns', layout: vis(threeD), filter: ['!=', ['get', 'status'], 'gone'],
      paint: { 'fill-color': '#0b1a10', 'fill-opacity': 0.22, 'fill-translate': [7, 5], 'fill-translate-anchor': 'map' },
    },
    {
      id: 'trunks-3d', type: 'fill-extrusion', source: 'trunks', layout: vis(threeD),
      paint: { 'fill-extrusion-color': '#6b4a2e', 'fill-extrusion-height': ['get', 'base'], 'fill-extrusion-opacity': 1 },
    },
    {
      id: 'crowns-3d', type: 'fill-extrusion', source: 'tiers', layout: vis(threeD),
      paint: {
        'fill-extrusion-color': ['get', 'c'], 'fill-extrusion-base': ['get', 'base'], 'fill-extrusion-height': ['get', 'top'],
        'fill-extrusion-opacity': 0.96, 'fill-extrusion-vertical-gradient': true,
      },
    },
    {
      // each plant as a little picture of what it is (tree, palm, shrub, climber…), drawn by plantIcons.ts
      id: 'plants', type: 'symbol', source: 'spots',
      layout: {
        visibility: threeD ? 'none' : 'visible',
        'icon-image': ['get', 'icon'],
        'icon-size': ['interpolate', ['linear'], ['zoom'], 14, 0.3, 17, 0.45, 19, 0.7, 21, 1, 23, 1.3] as unknown as Expr,
        'icon-allow-overlap': true, 'icon-ignore-placement': true, 'icon-padding': 0,
        'symbol-sort-key': ['get', 'top'] as unknown as Expr,
      },
      paint: { 'icon-opacity': ['match', ['get', 'status'], 'gone', 0.4, 'planned', 0.55, 1] as unknown as Expr },
    },
    {
      // a house, shed, solar panels, pond or compost heap in the middle of its area (pictures from plantIcons.ts)
      id: 'area-marks', type: 'symbol', source: 'marks',
      layout: {
        visibility: threeD ? 'none' : 'visible', 'icon-image': ['get', 'icon'],
        'icon-size': ['interpolate', ['linear'], ['zoom'], 14, 0.35, 17, 0.55, 19, 0.8, 21, 1.1] as unknown as Expr,
        'icon-allow-overlap': true, 'icon-ignore-placement': true, 'icon-anchor': 'bottom',
      },
      // just above the area's name, which sits on the same middle point
      paint: { 'icon-opacity': ['case', ['==', ['get', 'planned'], 1], 0.5, 0.95] as unknown as Expr, 'icon-translate': [0, -15] },
    },
    {
      // tanks, valves, wells, sensors, hives… each as a little picture; ones still to be built faded
      id: 'points', type: 'symbol', source: 'points',
      layout: {
        'icon-image': ['get', 'icon'],
        'icon-size': ['interpolate', ['linear'], ['zoom'], 14, 0.3, 17, 0.45, 19, 0.65, 21, 0.9, 23, 1.2] as unknown as Expr,
        'icon-allow-overlap': true, 'icon-ignore-placement': true, 'icon-anchor': 'bottom', 'icon-offset': [0, 6],
      },
      paint: { 'icon-opacity': ['case', ['to-boolean', ['get', 'planned']], 0.55, 1] as unknown as Expr },
    },
    {
      id: 'spots-candidate', type: 'circle', source: 'spots', filter: ['in', ['get', 'planting_uid'], ['literal', []]],
      paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 7, 20, 16],
        'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': sat ? '#ffffff' : '#1f6f4a', 'circle-stroke-width': 2, 'circle-stroke-opacity': 0.9,
      },
    },
    {
      id: 'spots-selected', type: 'circle', source: 'spots', filter: ['==', ['get', 'planting_uid'], ''],
      paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 10, 20, 20],
        'circle-color': 'rgba(242,169,59,0.18)', 'circle-stroke-color': OCHRE, 'circle-stroke-width': 3,
      },
    },
    {
      id: 'shape-selected-line', type: 'line', source: 'areas', filter: ['==', ['get', 'uid'], ''],
      paint: { 'line-color': OCHRE, 'line-width': 4, 'line-opacity': 0.95 },
    },
    {
      id: 'line-selected', type: 'line', source: 'lines', filter: ['==', ['get', 'uid'], ''],
      paint: { 'line-color': OCHRE, 'line-width': 6, 'line-opacity': 0.8 },
    },
    {
      id: 'point-selected', type: 'circle', source: 'points', filter: ['==', ['get', 'uid'], ''],
      paint: { 'circle-radius': 12, 'circle-color': 'rgba(242,169,59,0.2)', 'circle-stroke-color': OCHRE, 'circle-stroke-width': 3 },
    },
    // A plant being dragged, a picked set to join, and the measuring line.
    { id: 'draft-fill', type: 'fill', source: 'draft', filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': OCHRE, 'fill-opacity': 0.18 } },
    { id: 'draft-line', type: 'line', source: 'draft', paint: { 'line-color': OCHRE, 'line-width': 3 } },
    { id: 'draft-point', type: 'circle', source: 'draft', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-radius': 7, 'circle-color': OCHRE, 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 2 } },
    { id: 'look-halo', type: 'circle', source: 'look', paint: { 'circle-radius': 22, 'circle-color': 'rgba(255,200,60,0.18)', 'circle-stroke-color': '#ffc83c', 'circle-stroke-width': 3 } },
    { id: 'look-name', type: 'symbol', source: 'look', layout: { 'text-field': ['get', 'name'], 'text-size': 12, 'text-offset': [0, 2.4], 'text-allow-overlap': true }, paint: { 'text-color': '#14281c', 'text-halo-color': '#ffe9a8', 'text-halo-width': 2 } },
  ]
  return { ...base, sources: { ...base.sources, ...sources }, layers: [...base.layers, ...layers] }
}

/** What can be clicked on the map, top first. */
export const CLICKABLE = ['points', 'plants', 'crowns-fill', 'crowns-3d', 'lines', 'areas-fill', 'zones-fill', 'areas-line', 'buildings-3d']
