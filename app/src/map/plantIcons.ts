// Little pictures of the plants for the flat map: a tree, a palm, a shrub, a climber on its stake, bamboo, a herb and
// ground cover, each in the colour "Colour by…" gives it, with a white edge so it reads on the satellite picture.
// They are drawn when the map first asks for one ("tree:#1f6f4a"), so any colour works. A plant that died is a grey
// stump ("stump:#8f8f8f"). The farm's things get pictures too ("thing:tank"): tanks, valves, wells, sensors, hives,
// gates, pumps, and, in the middle of their areas, houses, sheds, solar panels, ponds and compost heaps.
import type * as maplibregl from 'maplibre-gl'

export type PlantIcon = 'tree' | 'palm' | 'shrub' | 'climber' | 'bamboo' | 'herb' | 'ground' | 'stump'
export const STUMP = '#8f8f8f'

/** Which picture a plant gets, from its type (growth form) and layer. */
export function iconFor(form: unknown, layer: unknown): PlantIcon {
  const f = String(form ?? '').toLowerCase(), l = String(layer ?? '').toLowerCase()
  if (f.startsWith('climber') || l === 'climber') return 'climber'
  if (f === 'palm') return 'palm'
  if (f.startsWith('bamboo')) return 'bamboo'
  if (f === 'ground cover' || l === 'ground cover') return 'ground'
  if (f === 'herb') return 'herb'
  if (f === 'shrub' || (!f && l === 'understory')) return 'shrub'
  return 'tree'
}

const PX = 64 // drawn at twice the size it shows, for sharp edges
const TRUNK = '#6b4a2e'

function shade(hex: string, by: number): string {
  const n = parseInt(hex.replace('#', '').padEnd(6, '0').slice(0, 6), 16)
  const ch = (s: number) => {
    const v = (n >> s) & 255
    return Math.round(by >= 0 ? v + (255 - v) * by : v * (1 + by))
  }
  return `rgb(${ch(16)},${ch(8)},${ch(0)})`
}

type Draw = (g: CanvasRenderingContext2D, fill: (c: string) => void, line: (c: string, w: number) => void) => void
const blob = (g: CanvasRenderingContext2D, cs: [number, number, number][]) => { for (const [x, y, r] of cs) { g.moveTo(x + r, y); g.arc(x, y, r, 0, Math.PI * 2) } }
const leaf = (g: CanvasRenderingContext2D, x: number, y: number, rx: number, ry: number, rot: number) => {
  g.moveTo(x + Math.cos(rot) * rx, y + Math.sin(rot) * rx); g.ellipse(x, y, rx, ry, rot, 0, Math.PI * 2)
}

/** Each picture as paths: the outline pass draws them all in white and wider, then each part in its colour. */
const SHAPES: Record<PlantIcon, (c: string) => [string, Draw][]> = {
  tree: (c) => [
    [TRUNK, (g, fill) => { g.beginPath(); g.moveTo(29, 36); g.lineTo(35, 36); g.lineTo(36.5, 55); g.lineTo(27.5, 55); g.closePath(); fill(TRUNK) }],
    [c, (g, fill) => { g.beginPath(); blob(g, [[32, 21, 14], [20, 29, 10.5], [44, 29, 10.5], [32, 33, 11]]); fill(c) }],
    [shade(c, 0.35), (g, fill) => { g.beginPath(); blob(g, [[27, 17, 6], [36, 14.5, 4]]); fill(shade(c, 0.35)) }],
  ],
  palm: (c) => [
    [TRUNK, (_g, _f, line) => { const g = _g; g.beginPath(); g.moveTo(31, 56); g.quadraticCurveTo(28, 38, 33, 20); line(TRUNK, 4.5) }],
    [c, (g, _f, line) => {
      g.beginPath()
      for (const [ex, ey, cx, cy] of [[8, 26, 18, 12], [56, 26, 46, 12], [14, 40, 16, 22], [52, 40, 50, 22], [33, 4, 26, 8]]) { g.moveTo(33, 20); g.quadraticCurveTo(cx, cy, ex, ey) }
      g.lineCap = 'round'; line(c, 5.5)
    }],
  ],
  shrub: (c) => [
    [c, (g, fill) => { g.beginPath(); blob(g, [[20, 40, 11], [32, 33, 13], [44, 40, 11], [32, 44, 10]]); g.rect(12, 44, 40, 8); fill(c) }],
    [shade(c, 0.35), (g, fill) => { g.beginPath(); blob(g, [[28, 28, 5], [38, 31, 3.5]]); fill(shade(c, 0.35)) }],
  ],
  climber: (c) => [
    [TRUNK, (g, _f, line) => { g.beginPath(); g.moveTo(32, 7); g.lineTo(32, 57); line(TRUNK, 3.5) }],
    [c, (g, _f, line) => { g.beginPath(); g.moveTo(32, 55); for (let y = 55; y >= 9; y -= 2) g.lineTo(32 + Math.sin(y / 4.2) * 6, y); line(c, 3) }],
    [c, (g, fill) => {
      g.beginPath()
      for (const [x, y, rot] of [[22, 46, -0.5], [42, 37, 0.5], [22, 28, -0.5], [42, 19, 0.5], [31, 9, 0]]) leaf(g, x, y, 8, 5, rot as number)
      fill(c)
    }],
  ],
  bamboo: (c) => [
    [c, (g, _f, line) => { g.beginPath(); for (const [x, top] of [[22, 12], [32, 6], [42, 14]]) { g.moveTo(x, 56); g.lineTo(x, top) } g.lineCap = 'round'; line(c, 5) }],
    [shade(c, -0.35), (g, _f, line) => { g.beginPath(); for (const [x, ys] of [[22, [24, 36, 48]], [32, [18, 30, 42]], [42, [26, 38, 50]]] as [number, number[]][]) for (const y of ys) { g.moveTo(x - 3, y); g.lineTo(x + 3, y) } line(shade(c, -0.35), 1.6) }],
    [shade(c, 0.2), (g, fill) => { g.beginPath(); leaf(g, 14, 14, 7, 2.6, -0.6); leaf(g, 50, 16, 7, 2.6, 0.6); leaf(g, 38, 6, 6, 2.4, 0.3); fill(shade(c, 0.2)) }],
  ],
  herb: (c) => [
    [c, (g, _f, line) => { g.beginPath(); g.moveTo(32, 56); g.lineTo(32, 18); line(c, 3) }],
    [c, (g, fill) => { g.beginPath(); leaf(g, 21, 38, 11, 5.5, -0.5); leaf(g, 43, 32, 11, 5.5, 0.5); leaf(g, 32, 14, 6, 9, 0); fill(c) }],
  ],
  ground: (c) => [
    [c, (g, fill) => {
      g.beginPath()
      for (const [x, y, rot] of [[14, 46, -0.3], [24, 40, -0.15], [34, 44, 0.1], [44, 39, 0.2], [50, 47, 0.4], [28, 51, 0], [42, 52, 0.1]]) leaf(g, x, y, 8, 4.5, rot as number)
      fill(c)
    }],
    [shade(c, 0.3), (g, fill) => { g.beginPath(); leaf(g, 24, 39, 3, 1.6, -0.15); leaf(g, 44, 38, 3, 1.6, 0.2); fill(shade(c, 0.3)) }],
  ],
  stump: (c) => [
    // roots, the cut trunk, and its rings on top
    [shade(c, -0.3), (g, fill) => { g.beginPath(); g.moveTo(14, 55); g.quadraticCurveTo(20, 48, 24, 44); g.lineTo(26, 54); g.closePath(); g.moveTo(50, 55); g.quadraticCurveTo(44, 48, 40, 44); g.lineTo(38, 54); g.closePath(); fill(shade(c, -0.3)) }],
    [c, (g, fill) => { g.beginPath(); g.moveTo(21, 28); g.lineTo(43, 28); g.lineTo(45, 54); g.lineTo(19, 54); g.closePath(); fill(c) }],
    [shade(c, -0.25), (g, _f, line) => { g.beginPath(); g.moveTo(27, 34); g.lineTo(26.5, 50); g.moveTo(37, 33); g.lineTo(38, 49); line(shade(c, -0.25), 1.4) }],
    [shade(c, 0.45), (g, fill) => { g.beginPath(); g.ellipse(32, 28, 11, 4.6, 0, 0, Math.PI * 2); fill(shade(c, 0.45)) }],
    [shade(c, -0.1), (g, _f, line) => { g.beginPath(); g.ellipse(32, 28, 6.5, 2.6, 0, 0, Math.PI * 2); g.moveTo(34.5, 28); g.ellipse(32, 28, 2.5, 1, 0, 0, Math.PI * 2); line(shade(c, -0.1), 1.1) }],
  ],
}

// ------------------------------------------------------------------ the farm's things
export type Thing = 'tank' | 'well' | 'valve' | 'sensor' | 'hive' | 'gate' | 'equipment' | 'pump' | 'nest' | 'pile' | 'pin'
  | 'house' | 'shed' | 'solar' | 'pond' | 'compost'
const rect = (g: CanvasRenderingContext2D, x: number, y: number, w: number, h: number) => g.rect(x, y, w, h)
const poly = (g: CanvasRenderingContext2D, pts: number[]) => { g.moveTo(pts[0], pts[1]); for (let i = 2; i < pts.length; i += 2) g.lineTo(pts[i], pts[i + 1]); g.closePath() }
const PIPE = '#7d8f99'
const THINGS: Record<Thing, [string, Draw][]> = {
  house: [
    ['#ead8bd', (g, fill) => { g.beginPath(); rect(g, 16, 32, 32, 23); fill('#ead8bd') }],
    ['#b5523b', (g, fill) => { g.beginPath(); poly(g, [9, 35, 32, 13, 55, 35]); fill('#b5523b') }],
    ['#7a4a2e', (g, fill) => { g.beginPath(); rect(g, 22, 41, 8, 14); fill('#7a4a2e') }],
    ['#8fc3e0', (g, fill) => { g.beginPath(); rect(g, 35, 39, 8, 7); fill('#8fc3e0') }],
  ],
  shed: [
    ['#c9b18f', (g, fill) => { g.beginPath(); rect(g, 13, 34, 38, 21); fill('#c9b18f') }],
    ['#6f8a8f', (g, fill) => { g.beginPath(); poly(g, [8, 37, 54, 25, 56, 31, 10, 42]); fill('#6f8a8f') }],
    ['#8a6a50', (g, fill) => { g.beginPath(); rect(g, 25, 42, 15, 13); fill('#8a6a50') }],
  ],
  solar: [
    ['#555b66', (g, _f, line) => { g.beginPath(); g.moveTo(33, 42); g.lineTo(33, 56); g.moveTo(24, 56); g.lineTo(42, 56); line('#555b66', 3) }],
    ['#2f4f8f', (g, fill) => { g.beginPath(); poly(g, [10, 22, 48, 14, 55, 38, 17, 46]); fill('#2f4f8f') }],
    ['#a9c6ff', (g, _f, line) => {
      g.beginPath()
      for (const t of [1 / 3, 2 / 3]) { g.moveTo(10 + 38 * t, 22 - 8 * t); g.lineTo(17 + 38 * t, 46 - 8 * t) }
      g.moveTo(13.5, 34); g.lineTo(51.5, 26)
      line('#a9c6ff', 1.3)
    }],
  ],
  pond: [
    ['#5aa6c8', (g, fill) => { g.beginPath(); g.ellipse(32, 41, 23, 13, 0, 0, Math.PI * 2); fill('#5aa6c8') }],
    ['#d6eef7', (g, _f, line) => { g.beginPath(); g.ellipse(27, 39, 9, 3, 0, Math.PI, Math.PI * 2); g.moveTo(46, 45); g.ellipse(38, 45, 8, 2.6, 0, 0, Math.PI); line('#d6eef7', 1.6) }],
    ['#3f8f4a', (g, fill) => { g.beginPath(); g.moveTo(44, 36); g.arc(44, 36, 5, 0.4, Math.PI * 2 - 0.2); g.closePath(); fill('#3f8f4a') }],
  ],
  compost: [
    ['#6b4f2e', (g, fill) => { g.beginPath(); g.moveTo(8, 54); g.bezierCurveTo(14, 28, 50, 28, 56, 54); g.closePath(); fill('#6b4f2e') }],
    ['#9a7a4f', (g, fill) => { g.beginPath(); blob(g, [[22, 46, 2], [32, 40, 2.2], [42, 47, 1.8], [30, 50, 1.6]]); fill('#9a7a4f') }],
    ['#5f8a14', (g, fill) => { g.beginPath(); leaf(g, 26, 34, 5, 2.2, -0.5); leaf(g, 38, 33, 5, 2.2, 0.6); fill('#5f8a14') }],
  ],
  tank: [
    ['#2f6f8f', (g, fill) => { g.beginPath(); g.moveTo(17, 17); g.lineTo(17, 51); g.ellipse(32, 51, 15, 5, 0, Math.PI, 0, true); g.lineTo(47, 17); g.closePath(); fill('#2f6f8f') }],
    ['#4f93b5', (g, fill) => { g.beginPath(); g.ellipse(32, 17, 15, 5, 0, 0, Math.PI * 2); fill('#4f93b5') }],
    ['#23566f', (g, _f, line) => { g.beginPath(); g.ellipse(32, 30, 15, 5, 0, 0, Math.PI); g.moveTo(47, 41); g.ellipse(32, 41, 15, 5, 0, 0, Math.PI); line('#23566f', 1.6) }],
    ['#cfe3ec', (g, fill) => { g.beginPath(); g.ellipse(32, 15.5, 5, 1.8, 0, 0, Math.PI * 2); fill('#cfe3ec') }],
    [PIPE, (g, _f, line) => { g.beginPath(); g.moveTo(46, 48); g.lineTo(55, 48); g.lineTo(55, 53); line(PIPE, 3) }],
  ],
  well: [
    ['#6b4a2e', (g, _f, line) => { g.beginPath(); g.moveTo(17, 40); g.lineTo(17, 16); g.moveTo(47, 40); g.lineTo(47, 16); g.moveTo(13, 17); g.lineTo(51, 17); line('#6b4a2e', 3.2) }],
    ['#8a7a66', (g, fill) => { g.beginPath(); g.ellipse(32, 44, 18, 8, 0, 0, Math.PI * 2); g.rect(14, 44, 36, 9); g.ellipse(32, 53, 18, 6, 0, 0, Math.PI); fill('#8a7a66') }],
    ['#3b6f9a', (g, fill) => { g.beginPath(); g.ellipse(32, 44, 13, 5, 0, 0, Math.PI * 2); fill('#3b6f9a') }],
    ['#444', (g, _f, line) => { g.beginPath(); g.moveTo(32, 17); g.lineTo(32, 30); line('#444', 1.2) }],
    ['#b9700b', (g, fill) => { g.beginPath(); poly(g, [28, 30, 36, 30, 35, 36, 29, 36]); fill('#b9700b') }],
  ],
  valve: [
    [PIPE, (g, fill) => { g.beginPath(); rect(g, 6, 42, 52, 8); fill(PIPE) }],
    ['#2a8f8a', (g, fill) => { g.beginPath(); poly(g, [22, 34, 42, 34, 44, 56, 20, 56]); fill('#2a8f8a') }],
    ['#555', (g, _f, line) => { g.beginPath(); g.moveTo(32, 34); g.lineTo(32, 20); line('#555', 3) }],
    ['#c4552b', (g, _f, line) => { g.beginPath(); g.ellipse(32, 17, 12, 5, 0, 0, Math.PI * 2); g.moveTo(20, 17); g.lineTo(44, 17); g.moveTo(32, 12); g.lineTo(32, 22); line('#c4552b', 3) }],
  ],
  sensor: [
    ['#555b66', (g, _f, line) => { g.beginPath(); g.moveTo(32, 16); g.lineTo(32, 56); g.moveTo(22, 16); g.lineTo(42, 16); line('#555b66', 2.6) }],
    ['#7a4a9a', (g, fill) => { g.beginPath(); blob(g, [[20, 14, 4.2], [44, 14, 4.2], [32, 9, 4.2]]); rect(g, 24, 30, 16, 12); fill('#7a4a9a') }],
    ['#e9e0f0', (g, fill) => { g.beginPath(); rect(g, 27, 33, 10, 2); rect(g, 27, 37, 10, 2); fill('#e9e0f0') }],
  ],
  hive: [
    ['#7a5230', (g, fill) => { g.beginPath(); poly(g, [13, 22, 51, 22, 48, 28, 16, 28]); fill('#7a5230') }],
    ['#e0a030', (g, fill) => { g.beginPath(); rect(g, 17, 28, 30, 12); fill('#e0a030') }],
    ['#d08a10', (g, fill) => { g.beginPath(); rect(g, 17, 41, 30, 14); fill('#d08a10') }],
    ['#4a3420', (g, fill) => { g.beginPath(); rect(g, 26, 50, 12, 2.5); fill('#4a3420') }],
  ],
  gate: [
    ['#7a5230', (g, fill) => { g.beginPath(); rect(g, 10, 20, 6, 36); rect(g, 48, 20, 6, 36); fill('#7a5230') }],
    ['#a07a50', (g, _f, line) => { g.beginPath(); for (const y of [28, 38, 48]) { g.moveTo(16, y); g.lineTo(48, y) } g.moveTo(16, 48); g.lineTo(48, 28); line('#a07a50', 3.2) }],
  ],
  equipment: [
    ['#6b6b6b', (g, fill) => {
      g.beginPath()
      for (let i = 0; i < 8; i++) { const a = (i * Math.PI) / 4; g.moveTo(32 + Math.cos(a - 0.22) * 13, 36 + Math.sin(a - 0.22) * 13); g.lineTo(32 + Math.cos(a - 0.17) * 19, 36 + Math.sin(a - 0.17) * 19); g.lineTo(32 + Math.cos(a + 0.17) * 19, 36 + Math.sin(a + 0.17) * 19); g.lineTo(32 + Math.cos(a + 0.22) * 13, 36 + Math.sin(a + 0.22) * 13) }
      g.moveTo(46, 36); g.arc(32, 36, 14, 0, Math.PI * 2)
      fill('#6b6b6b')
    }],
    ['#d9d9d9', (g, fill) => { g.beginPath(); g.arc(32, 36, 5.5, 0, Math.PI * 2); fill('#d9d9d9') }],
  ],
  pump: [
    [PIPE, (g, _f, line) => { g.beginPath(); g.moveTo(24, 30); g.lineTo(24, 12); g.lineTo(36, 12); g.moveTo(6, 44); g.lineTo(14, 44); line(PIPE, 4) }],
    ['#3b4a9a', (g, fill) => { g.beginPath(); g.arc(24, 42, 11, 0, Math.PI * 2); fill('#3b4a9a') }],
    ['#5a6aa0', (g, fill) => { g.beginPath(); rect(g, 33, 33, 20, 18); fill('#5a6aa0') }],
    ['#2a3570', (g, _f, line) => { g.beginPath(); for (const x of [38, 43, 48]) { g.moveTo(x, 36); g.lineTo(x, 48) } line('#2a3570', 1.4) }],
  ],
  nest: [
    ['#8a6a3c', (g, fill) => { g.beginPath(); g.moveTo(10, 38); g.bezierCurveTo(12, 58, 52, 58, 54, 38); g.closePath(); fill('#8a6a3c') }],
    ['#bfe0ea', (g, fill) => { g.beginPath(); g.ellipse(24, 36, 6, 7.5, -0.2, 0, Math.PI * 2); g.moveTo(46, 35); g.ellipse(40, 35, 6, 7.5, 0.2, 0, Math.PI * 2); g.moveTo(38, 31); g.ellipse(32, 31, 5.5, 7, 0, 0, Math.PI * 2); fill('#bfe0ea') }],
  ],
  pile: [
    ['#c9a86a', (g, fill) => { g.beginPath(); g.moveTo(8, 54); g.quadraticCurveTo(32, 12, 56, 54); g.closePath(); fill('#c9a86a') }],
    ['#a8864a', (g, fill) => { g.beginPath(); blob(g, [[26, 44, 1.8], [36, 38, 1.6], [40, 48, 1.8], [30, 51, 1.5]]); fill('#a8864a') }],
  ],
  pin: [
    ['#6b6b6b', (g, fill) => { g.beginPath(); g.moveTo(32, 56); g.bezierCurveTo(14, 36, 14, 10, 32, 10); g.bezierCurveTo(50, 10, 50, 36, 32, 56); fill('#6b6b6b') }],
    ['#ffffff', (g, fill) => { g.beginPath(); g.arc(32, 26, 6, 0, Math.PI * 2); fill('#ffffff') }],
  ],
}

/** Which picture a point gets, from its kind and (for a few common things) its name. */
export function thingFor(layer: string, name: string): Thing {
  const n = name.toLowerCase()
  if (layer === 'valve' || layer === 'tank' || layer === 'hive' || layer === 'gate' || layer === 'nest') return layer as Thing
  if (/pump|motor/.test(n)) return 'pump'
  if (/solar|panel/.test(n)) return 'solar'
  if (/weather|rain gauge|station/.test(n)) return 'sensor'
  const by: Record<string, Thing> = { tank: 'tank', borewell: 'well', well: 'well', valve: 'valve', sensor: 'sensor', hive: 'hive', gate: 'gate', equipment: 'equipment', nest: 'nest', material: 'pile', marker: 'pin' }
  if (/\bwell\b|borewell/.test(n)) return 'well'
  return by[layer] ?? 'pin'
}
/** The picture in the middle of an area, for buildings, water and compost; none for the rest. */
export function areaThing(layer: string, name: string): Thing | null {
  const n = name.toLowerCase()
  if (layer === 'building') return /shed|store|garage|room|pump/.test(n) ? 'shed' : /solar/.test(n) ? 'solar' : 'house'
  if (layer === 'water') return /\bwell\b|borewell/.test(n) ? 'well' : 'pond'
  if (layer === 'compost') return 'compost'
  return null
}

function draw(parts: [string, Draw][], wide = false): ImageData {
  const cv = document.createElement('canvas')
  cv.width = cv.height = PX
  const g = cv.getContext('2d')!
  // its shadow on the ground
  g.fillStyle = 'rgba(0,0,0,.22)'
  g.beginPath(); g.ellipse(32, 57, wide ? 20 : 14, 3.4, 0, 0, Math.PI * 2); g.fill()
  // a white edge round every part, then the parts
  for (const outline of [true, false]) {
    for (const [, paint] of parts) {
      g.save()
      paint(g,
        (c) => { if (outline) { g.lineWidth = 5; g.lineJoin = 'round'; g.strokeStyle = '#ffffff'; g.stroke(); g.fillStyle = '#ffffff' } else g.fillStyle = c; g.fill() },
        (c, w) => { g.lineJoin = 'round'; g.strokeStyle = outline ? '#ffffff' : c; g.lineWidth = outline ? w + 4 : w; g.stroke() })
      g.restore()
    }
  }
  return g.getImageData(0, 0, PX, PX)
}

const KINDS = new Set(Object.keys(SHAPES))
/** Draw a plant's or a thing's picture the first time the map asks for it. Returns a function that stops listening. */
export function plantIcons(map: maplibregl.Map): () => void {
  const missing = (e: { id: string }) => {
    const [kind, colour] = e.id.split(':')
    if (map.hasImage(e.id)) return
    if (kind === 'thing') {
      const parts = THINGS[colour as Thing]
      if (parts) map.addImage(e.id, draw(parts, ['pond', 'compost', 'house', 'shed', 'pile', 'valve'].includes(colour)), { pixelRatio: 2 })
      return
    }
    if (!KINDS.has(kind) || !/^#[0-9a-f]{3,8}$/i.test(colour ?? '')) return
    map.addImage(e.id, draw(SHAPES[kind as PlantIcon](colour), kind === 'ground'), { pixelRatio: 2 })
  }
  map.on('styleimagemissing', missing)
  return () => { map.off('styleimagemissing', missing) }
}
