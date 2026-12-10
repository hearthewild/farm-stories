// The farm's tree rings, drawn as a real log cross-section: one ring per year
// since the first planting, the centre is the first year. A ring is thicker in
// years when more went in. Built only from planting dates in the farm file.
//
// The look: rings wobble and grow a little more on one side (like a real trunk),
// darker heartwood inside and pale sapwood outside, fine grain inside each ring,
// faint rays from the pith, two or three drying cracks, and a thick fissured bark.
// The wobble comes from a seeded random, so the same farm always gets the same log.
// The biodiversity log (BioRings) uses the same drawing with living green colours.
import { whatWentIn, type Year } from './years'

const N = 200                      // points around each ring
const TAU = Math.PI * 2

/** A small seeded random (mulberry32): the same seed always draws the same log. */
export function rng(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** A smooth closed wobble around the circle, roughly in [-1, 1]. */
function wobble(rand: () => number, from: number, to: number) {
  const parts: [number, number, number][] = []
  let sum = 0
  for (let k = from; k <= to; k++) {
    const a = (0.4 + rand() * 0.6) / k
    parts.push([k, a, rand() * TAU])
    sum += a
  }
  return (t: number) => parts.reduce((n, [k, a, p]) => n + a * Math.sin(k * t + p), 0) / sum
}

export const mix = (a: string, b: string, f: number) => {
  const h = (s: string, i: number) => parseInt(s.slice(1 + i * 2, 3 + i * 2), 16)
  return '#' + [0, 1, 2].map(i => Math.round(h(a, i) + (h(b, i) - h(a, i)) * f).toString(16).padStart(2, '0')).join('')
}

type Pt = [number, number]
const path = (pts: Pt[]) => 'M' + pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join('L') + 'Z'

export type Palette = {
  heart: string; sap: string; pith: string; line: string; grain: string; ray: string
  cambium: string; barkIn: string; barkOut: string; fissure: string; crack: string; text: string; pick: string; blend?: 'multiply' | 'normal'
  rich: string  // a busy year's ring leans towards this colour
}
export const WOOD: Palette = {
  heart: '#c99a63', sap: '#f1dcb4', rich: '#a8662f', pith: '#b88a55', line: '#9a6a3c', grain: '#9c6e42', ray: '#8a5f38',
  cambium: '#8a6440', barkIn: '#5e3d24', barkOut: '#3a2414', fissure: '#24150a', crack: '#2b1a0d', text: '#3d2614', pick: '#f2a93b',
}

export type Band = { key: string | number; weight: number; title: string; faint?: boolean }

/** The drawing shared by both logs: bands from the centre out, each as wide as its weight allows. */
export function Log({ bands, selected, onSelect, size, seed, palette, centre, centreSub, cracks: wantCracks = true, label, bark = 0.5 }: {
  bands: Band[]; selected: string | number | null; onSelect?: (k: string | number) => void; size: number; seed: number
  palette: Palette; centre: string; centreSub: string; cracks?: boolean; label: string
  /** 0..1: how thick the bark is (what the farm holds today); 0 is a thin young bark, 1 an old thick one. */
  bark?: number
}) {
  const P = palette
  const C = 300
  const rand = rng(seed)
  const shape = wobble(rand, 1, 5)          // the trunk's overall shape, shared by every ring
  const lean = 0.075                        // how far that shape pushes the rings
  // Bark first: its thickness says something, and the wood gets whatever room it leaves.
  const barkW = 12 + 44 * Math.max(0, Math.min(1, bark))
  const core = 54
  const room = 266 - barkW - core
  const rest = bands.slice(1)
  // Every ring shows, even a quiet one; busy ones get the rest of the room.
  const min = 4
  const total = rest.reduce((n, b) => n + b.weight, 0) || 1
  const spare = Math.max(0, room - min * rest.length)
  const widths = rest.map(b => min + (spare * b.weight) / total)
  // Boundary radii: the core's edge, then the outer edge of each ring.
  const R = [core]
  for (const w of widths) R.push(R[R.length - 1] + w)
  // Each boundary has its own small wobble, never more than 0.3 of the thinner ring beside it.
  const own = R.map(() => wobble(rand, 3, 9))
  const amp = R.map((_, i) => Math.min(5, 0.3 * Math.min(widths[i - 1] ?? core, widths[i] ?? widths[i - 1] ?? core)))
  const at = (i: number, t: number) => R[i] * (1 + lean * shape(t)) + amp[i] * own[i](t)
  const edges: Pt[][] = R.map((_, i) => Array.from({ length: N }, (_, j) => {
    const t = (j / N) * TAU
    const r = at(i, t)
    return [C + r * Math.cos(t), C + r * Math.sin(t)]
  }))
  // A line part-way through a ring (fine grain): between two boundaries.
  const between = (i: number, f: number): Pt[] => edges[i].map(([x0, y0], j) => {
    const [x1, y1] = edges[i + 1][j]
    return [x0 + (x1 - x0) * f, y0 + (y1 - y0) * f]
  })
  const outer = R.length - 1

  // Bark: plates and deep fissures, as thick as barkW.
  const plates = wobble(rand, 14, 30)
  const barkOut: Pt[] = edges[outer].map((_, j) => {
    const t = (j / N) * TAU
    const r = at(outer, t) + barkW * (0.62 + 0.38 * Math.abs(plates(t)) + 0.06 * Math.sin(t * 53 + 1))
    return [C + r * Math.cos(t), C + r * Math.sin(t)]
  })
  const fissures = Array.from({ length: 64 }, (_, k) => {
    const j = Math.round(((k + rand() * 0.6) / 64) * N) % N
    const [xo, yo] = barkOut[j]
    const [xi, yi] = edges[outer][j]
    const d = 0.5 + rand() * 0.4
    return { x1: xo, y1: yo, x2: xo + (xi - xo) * d, y2: yo + (yi - yo) * d, w: 1.2 + rand() * 2.2 }
  })

  // Drying cracks: tapered wedges from the bark towards the pith, spread around the log.
  const base = rand() * TAU
  const nCracks = 2 + Math.floor(rand() * 2)
  const cracks = !wantCracks || outer < 3 ? [] : Array.from({ length: nCracks }, (_, k) => {
    let t = base + (k / nCracks) * TAU + (rand() - 0.5) * 0.9
    const depth = 0.3 + rand() * 0.3
    const r0 = at(outer, t)
    const steps = 9
    const left: Pt[] = []
    const right: Pt[] = []
    for (let s = 0; s <= steps; s++) {
      const f = s / steps
      const r = r0 * (1 - depth * f)
      const half = (3.2 * (1 - f)) / r
      t += (rand() - 0.5) * 0.03
      left.push([C + r * Math.cos(t - half), C + r * Math.sin(t - half)])
      right.push([C + r * Math.cos(t + half), C + r * Math.sin(t + half)])
    }
    return path([...left, ...right.reverse()])
  })

  // Faint rays from near the pith out to the bark.
  const rays = Array.from({ length: 28 }, () => {
    const j = Math.floor(rand() * N)
    const [x, y] = edges[outer][j]
    const f0 = 0.15 + rand() * 0.5, f1 = Math.min(0.97, f0 + 0.15 + rand() * 0.4)
    return { x1: C + (x - C) * f0, y1: C + (y - C) * f0, x2: C + (x - C) * f1, y2: C + (y - C) * f1 }
  })

  // Colour says the same as width: the busier the year, the richer its ring.
  const maxW = Math.max(1, ...rest.map(b => b.weight))
  const fillOf = (i: number) => mix(mix(P.heart, P.sap, Math.pow(i / Math.max(1, outer), 0.8)), P.rich, 0.55 * Math.sqrt((rest[i - 1]?.weight ?? 0) / maxW))
  const sel = selected == null ? -1 : bands.findIndex(b => b.key === selected)
  const band = (i: number) => i === 0 ? path(edges[0]) : path(edges[i]) + path([...edges[i - 1]].reverse())
  const pointer = onSelect ? 'pointer' : undefined

  return (
    <svg viewBox="0 0 600 600" width={size} height={size} role="group" aria-label={label} className="trunk">
      <defs>
        <radialGradient id={`bark-${seed}`} cx="50%" cy="50%" r="50%">
          <stop offset="80%" stopColor={P.barkIn} />
          <stop offset="100%" stopColor={P.barkOut} />
        </radialGradient>
        <filter id={`fibre-${seed}`}>
          <feTurbulence type="fractalNoise" baseFrequency="0.9 0.35" numOctaves="2" seed={seed % 97} />
          <feColorMatrix values="0 0 0 0 0.35  0 0 0 0 0.22  0 0 0 0 0.1  0 0 0 1.4 -0.45" />
        </filter>
        <clipPath id={`wood-${seed}`}><path d={path(edges[outer])} /></clipPath>
        <filter id="trunk-shadow" x="-10%" y="-10%" width="120%" height="120%">
          <feDropShadow dx="0" dy="6" stdDeviation="8" floodColor="#1a1008" floodOpacity=".3" />
        </filter>
      </defs>
      <path d={path(barkOut)} fill={`url(#bark-${seed})`} filter="url(#trunk-shadow)" />
      <path d={path(barkOut.map(([x, y]) => [C + (x - C) * 0.985, C + (y - C) * 0.985] as Pt))} fill="none" stroke="#8a6646" strokeWidth={2} opacity=".35" />
      {fissures.map((f, k) => <line key={k} {...f} stroke={P.fissure} strokeWidth={f.w} strokeLinecap="round" opacity=".75" />)}
      {/* The cambium: where bark meets wood. */}
      <path d={path(edges[outer])} fill={P.cambium} />
      {/* Wood, outside in: each ring's outer edge filled, the next one inside covers its middle. */}
      {edges.map((_, k) => {
        const i = outer - k
        if (i === 0) return <path key={i} d={path(edges[0])} fill={P.pith} />
        const inset = edges[i].map(([x, y]) => [C + (x - C) * 0.992, C + (y - C) * 0.992] as Pt)
        return <path key={i} d={path(inset)} fill={fillOf(i)} opacity={rest[i - 1]?.faint ? 0.55 : 1} />
      })}
      {/* Fine grain inside each wide ring, and the dark late-wood line at its edge. */}
      {widths.map((w, k) => {
        const n = Math.floor(w / 7)
        return Array.from({ length: n }, (_, g) => (g + 0.5) / (n + 0.6)).map(f => (
          <path key={`${k}-${f}`} d={path(between(k, f))} fill="none" stroke={P.grain} strokeWidth={0.45} opacity={0.18 + 0.12 * ((k + Math.round(f * 10)) % 3) / 2} pointerEvents="none" />
        ))
      })}
      {/* Late wood: the darker band at the outer edge of each ring. */}
      {widths.map((w, k) => (
        <path key={`late-${k}`} d={path(between(k, 0.86))} fill="none" stroke={P.grain} strokeWidth={Math.max(1, w * 0.22)} opacity=".28" pointerEvents="none" />
      ))}
      <rect x="0" y="0" width="600" height="600" filter={`url(#fibre-${seed})`} clipPath={`url(#wood-${seed})`} opacity=".22" pointerEvents="none" />
      {rays.map((r, k) => <line key={k} {...r} stroke={P.ray} strokeWidth={0.8} opacity=".1" pointerEvents="none" />)}
      {edges.map((e, i) => (
        <path key={i} d={path(e)} fill="none" stroke={P.line} strokeWidth={i === outer ? 2 : 1.3} opacity=".9" pointerEvents="none"
          strokeDasharray={rest[i - 1]?.faint ? '4 4' : undefined} />
      ))}
      {cracks.map((d, k) => <path key={k} d={d} fill={P.crack} opacity=".85" pointerEvents="none" />)}
      {/* The chosen ring, highlighted. */}
      {sel >= 0 && <path d={band(sel)} fill={P.pick} fillRule="evenodd" opacity={P.blend === 'normal' ? 0.5 : 0.62} style={{ mixBlendMode: P.blend ?? 'multiply' }} pointerEvents="none" />}
      {/* Click targets: one invisible band per ring. */}
      {bands.map((b, i) => (
        <path key={b.key} d={band(i)} fillRule="evenodd" fill="transparent" className="ring-hit" style={{ cursor: pointer }}
          onClick={() => onSelect?.(b.key)}>
          <title>{b.title}</title>
        </path>
      ))}
      <text x={C} y={C - 4} textAnchor="middle" fontFamily="Caveat, cursive" fontSize="36" fill={P.text} pointerEvents="none">{centre}</text>
      <text x={C} y={C + 20} textAnchor="middle" fontFamily="DM Sans, sans-serif" fontSize="13" fill={P.text} pointerEvents="none">{centreSub}</text>
    </svg>
  )
}

export function Rings({ years, selected, onSelect, size = 420, seed, living }: {
  years: Year[]; selected: number | null; onSelect?: (y: number) => void; size?: number; seed?: number
  /** Living plants today: the bark thickens with them (full at 1,000). */
  living?: number
}) {
  if (years.length === 0) return null
  const bands: Band[] = years.map(y => ({
    key: y.year, weight: y.n,
    title: `${y.year}: ${y.planted.length ? whatWentIn(y.planted) : 'nothing new planted'}`,
  }))
  return <Log bands={bands} selected={selected} onSelect={k => onSelect?.(Number(k))} size={size}
    seed={seed ?? years[0].year * 7919 + 11} palette={WOOD} centre={String(years[0].year)} centreSub="the first year"
    label="The farm's tree rings, one ring per year" bark={Math.sqrt((living ?? 0) / 1000)} />
}

// The biodiversity log: the same cross-section in living greens, one ring per year, as thick as the number of wild
// kinds recorded on the farm that year (heard, seen or written down). Matches the tree rings so the two read together.
export const LEAF: Palette = {
  heart: '#2f6b47', sap: '#bfe0a0', rich: '#7fbf3f', pith: '#245a3a', line: '#1f4d33', grain: '#1f4d33', ray: '#1f4d33',
  cambium: '#5d8a4a', barkIn: '#3d5a2e', barkOut: '#22361a', fissure: '#121f0d', crack: '#14240f', text: '#f4f8ec', pick: '#e9f59a', blend: 'normal',
}

export function BioRings({ years, selected, onSelect, size = 420, seed, total }: {
  years: { year: number; kinds: number; new: number; heard: number; seen: number; noted: number }[]
  selected: number | null; onSelect?: (y: number) => void; size?: number; seed?: number
  /** Wild kinds found on the farm so far: the bark thickens with them (full at 600). */
  total?: number
}) {
  if (years.length === 0) return null
  const bands: Band[] = years.map(y => ({
    key: y.year, weight: y.kinds,
    title: `${y.year}: ${y.kinds} wild kinds (${[y.heard && `${y.heard} heard`, y.seen && `${y.seen} seen`, y.noted && `${y.noted} written down`].filter(Boolean).join(', ') || 'none recorded'}), ${y.new} new to the farm`,
  }))
  return <Log bands={bands} selected={selected} onSelect={k => onSelect?.(Number(k))} size={size}
    seed={seed ?? years[0].year * 104729 + 3} palette={LEAF} centre={String(years[0].year)} centreSub="first record"
    cracks={false} label="The farm's biodiversity rings, one ring per year" bark={Math.sqrt((total ?? 0) / 600)} />
}
