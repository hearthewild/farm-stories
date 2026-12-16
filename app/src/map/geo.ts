// Small geometry helpers for the farm map, worked on a flat local plane like the engine's shapes.measure (right at
// farm size). Joining areas uses polyclip-ts (MIT).
import { union } from 'polyclip-ts'
import type { Geom } from '../farm'

type Pos = number[]

const metres = (lat: number): [number, number] => [111320 * Math.cos((lat * Math.PI) / 180), 110540]

/** An area in several pieces, as QGIS can draw one. The farm's Geom doesn't name it, but the map has to show it. */
export type Pieces = { type: 'MultiPolygon'; coordinates: number[][][][] }
type Shape = Geom | Pieces

/** Each piece of an area as its rings (the outer edge, then any holes); none for anything else. */
export function pieces(g: Shape | GeoJSON.Geometry | null | undefined): number[][][][] {
  return g?.type === 'Polygon' ? [g.coordinates as number[][][]] : g?.type === 'MultiPolygon' ? (g.coordinates as number[][][][]) : []
}

/** Why the map's tools can't redraw or split this area, or null: they work on one outer edge, and a hole or a second
 *  piece would be lost. */
export function cantRedraw(g: Shape | GeoJSON.Geometry | null | undefined): string | null {
  const ps = pieces(g)
  if (ps.length > 1) return `This area is in ${ps.length} separate pieces, so its outline can’t be changed or split here: use QGIS.`
  if (ps[0]?.length > 1) return 'This area has a hole in it, so its outline can’t be changed or split here: use QGIS.'
  return null
}

/** Area (m²) and perimeter (m) of an area (its holes left out, all its pieces added up), or length (m) of a line. */
export function measure(g: Shape | null | undefined): { area_m2?: number; perimeter_m?: number; length_m?: number } {
  if (!g) return {}
  if (g.type === 'Polygon' || g.type === 'MultiPolygon') {
    let area = 0, around = 0
    for (const piece of pieces(g)) piece.forEach((ring, n) => {
      const r = ringSize(ring)
      area += n ? -r.a : r.a
      if (!n) around += r.p
    })
    return { area_m2: Math.max(0, area), perimeter_m: around }
  }
  if (g.type === 'LineString') return { length_m: lineLength(g.coordinates) }
  return {}
}

function ringSize(ring: Pos[]): { a: number; p: number } {
  if (ring.length < 3) return { a: 0, p: 0 }
  const [kx, ky] = metres(ring.reduce((t, c) => t + c[1], 0) / ring.length)
  let a = 0, p = 0
  for (let i = 0; i < ring.length - 1; i++) {
    const [x1, y1] = ring[i], [x2, y2] = ring[i + 1]
    a += x1 * kx * (y2 * ky) - x2 * kx * (y1 * ky)
    p += Math.hypot((x2 - x1) * kx, (y2 - y1) * ky)
  }
  return { a: Math.abs(a) / 2, p }
}

export function lineLength(cs: Pos[]): number {
  if (cs.length < 2) return 0
  const [kx, ky] = metres(cs.reduce((t, c) => t + c[1], 0) / cs.length)
  let l = 0
  for (let i = 0; i < cs.length - 1; i++) l += Math.hypot((cs[i + 1][0] - cs[i][0]) * kx, (cs[i + 1][1] - cs[i][1]) * ky)
  return l
}

/** A circle of `diameter` metres around a point, as a ring of `n` corners. */
export function circle(c: Pos, diameter: number, n = 20): number[][] {
  const [kx, ky] = metres(c[1])
  const r = Math.max(diameter, 0.2) / 2
  const ring: number[][] = []
  for (let i = 0; i <= n; i++) {
    const t = (i / n) * 2 * Math.PI
    ring.push([c[0] + (r * Math.cos(t)) / kx, c[1] + (r * Math.sin(t)) / ky])
  }
  return ring
}

/** Joins areas into one, keeping their holes. Null if they don't touch (the join would be more than one piece). */
export function join(gs: Geom[]): Geom | null {
  const polys = gs.filter((g): g is Extract<Geom, { type: 'Polygon' }> => g.type === 'Polygon').map((g) => g.coordinates as [number, number][][])
  if (polys.length < 2) return null
  const out = union(polys[0], ...polys.slice(1))
  if (out.length !== 1) return null
  return { type: 'Polygon', coordinates: out[0] }
}

/** The middle of a shape, for a label (of an area in pieces, its biggest one). */
export function middle(s: Shape): [number, number] {
  const size = (c: number[][][]) => ringSize(c[0] ?? []).a
  const g: Geom = s.type === 'MultiPolygon'
    ? { type: 'Polygon', coordinates: s.coordinates.reduce((a, b) => (size(b) > size(a) ? b : a), s.coordinates[0] ?? [[]]) } : s
  const pts = g.type === 'Polygon' ? g.coordinates[0].slice(0, -1) : g.type === 'LineString' ? g.coordinates : [g.coordinates]
  if (g.type === 'LineString') return pts[Math.floor(pts.length / 2)] as [number, number]
  const n = pts.length || 1
  return [pts.reduce((t, p) => t + p[0], 0) / n, pts.reduce((t, p) => t + p[1], 0) / n]
}

export function bounds(gs: (Shape | null | undefined)[]): [[number, number], [number, number]] | null {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  const add = (p: Pos) => { x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]); x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]) }
  for (const g of gs) {
    if (!g) continue
    if (g.type === 'Point') add(g.coordinates)
    else if (g.type === 'LineString') g.coordinates.forEach(add)
    else for (const p of pieces(g)) p[0].forEach(add)
  }
  return isFinite(x0) ? [[x0, y0], [x1, y1]] : null
}

/** Ray casting: is the point inside the ring? */
export function inside(p: Pos, ring: Pos[]): boolean {
  let c = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j]
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < ((xj - xi) * (p[1] - yi)) / (yj - yi || 1e-30) + xi) c = !c
  }
  return c
}

/** Is the point inside the area: in one of its pieces, and not in a hole? */
export const insideArea = (p: Pos, g: Shape | GeoJSON.Geometry): boolean =>
  pieces(g).some(([outer, ...holes]) => inside(p, outer) && !holes.some((h) => inside(p, h)))

/** A spreadsheet from rows: the first row is the heading. Excel opens it in its own columns. */
export function csv(rows: (string | number | null | undefined)[][]): string {
  return rows.map((r) => r.map((v) => {
    let s = v == null ? '' : String(v)
    // words a spreadsheet would run as a formula (=, +, -, @ first) are kept as words; numbers stay numbers
    if (typeof v === 'string' && /^[=+\-@\t\r]/.test(s) && !/^[-+]?\d[\d.,]*$/.test(s)) s = `'${s}`
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }).join(',')).join('\r\n')
}
