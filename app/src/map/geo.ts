// Small geometry helpers for the farm map, worked on a flat local plane like the engine's shapes.measure (right at
// farm size). Joining areas uses polyclip-ts (MIT).
import { union } from 'polyclip-ts'
import type { Geom } from '../farm'

type Pos = number[]

const metres = (lat: number): [number, number] => [111320 * Math.cos((lat * Math.PI) / 180), 110540]

/** Area (m²) and perimeter (m) of a ring, or length (m) of a line. */
export function measure(g: Geom | null | undefined): { area_m2?: number; perimeter_m?: number; length_m?: number } {
  if (!g) return {}
  if (g.type === 'Polygon') {
    const ring = g.coordinates[0] ?? []
    if (ring.length < 3) return { area_m2: 0, perimeter_m: 0 }
    const [kx, ky] = metres(ring.reduce((t, c) => t + c[1], 0) / ring.length)
    let a = 0, p = 0
    for (let i = 0; i < ring.length - 1; i++) {
      const [x1, y1] = ring[i], [x2, y2] = ring[i + 1]
      a += x1 * kx * (y2 * ky) - x2 * kx * (y1 * ky)
      p += Math.hypot((x2 - x1) * kx, (y2 - y1) * ky)
    }
    return { area_m2: Math.abs(a) / 2, perimeter_m: p }
  }
  if (g.type === 'LineString') return { length_m: lineLength(g.coordinates) }
  return {}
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

/** Joins areas into one. Null if they don't touch (the join would be more than one piece). */
export function join(gs: Geom[]): Geom | null {
  const polys = gs.filter((g): g is Extract<Geom, { type: 'Polygon' }> => g.type === 'Polygon').map((g) => g.coordinates as [number, number][][])
  if (polys.length < 2) return null
  const out = union(polys[0], ...polys.slice(1))
  if (out.length !== 1) return null
  return { type: 'Polygon', coordinates: [out[0][0]] }
}

/** The middle of a shape, for a label. */
export function middle(g: Geom): [number, number] {
  const pts = g.type === 'Polygon' ? g.coordinates[0].slice(0, -1) : g.type === 'LineString' ? g.coordinates : [g.coordinates]
  if (g.type === 'LineString') return pts[Math.floor(pts.length / 2)] as [number, number]
  const n = pts.length || 1
  return [pts.reduce((t, p) => t + p[0], 0) / n, pts.reduce((t, p) => t + p[1], 0) / n]
}

export function bounds(gs: (Geom | null | undefined)[]): [[number, number], [number, number]] | null {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  const add = (p: Pos) => { x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]); x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]) }
  for (const g of gs) {
    if (!g) continue
    if (g.type === 'Point') add(g.coordinates)
    else if (g.type === 'LineString') g.coordinates.forEach(add)
    else g.coordinates[0].forEach(add)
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

/** A spreadsheet from rows: the first row is the heading. Excel opens it in its own columns. */
export function csv(rows: (string | number | null | undefined)[][]): string {
  return rows.map((r) => r.map((v) => {
    let s = v == null ? '' : String(v)
    // words a spreadsheet would run as a formula (=, +, -, @ first) are kept as words; numbers stay numbers
    if (typeof v === 'string' && /^[=+\-@\t\r]/.test(s) && !/^[-+]?\d[\d.,]*$/.test(s)) s = `'${s}`
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }).join(',')).join('\r\n')
}
