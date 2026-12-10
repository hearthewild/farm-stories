// What one plant adds towards the Smithsonian Bird Friendly checks the Certificates page keeps (certs.py): at least
// 10 woody kinds besides the main shade tree, layers of shade (preferably three), a main canopy at least 12 m tall,
// and a canopy of native kinds. Worked out from the farm's living plants, the same way that page counts them.
import type { Planting } from '../types'

const TALL = new Set(['Emergent', 'Canopy'])
const SHADE_LAYERS = ['Emergent', 'Canopy', 'Sub-canopy', 'Understory', 'Shrub']
const isTree = (x: Planting) => TALL.has(x.canopy_layer ?? '') || x.canopy_layer === 'Sub-canopy' || /tree/i.test(x.growth_form ?? '')
const kindOf = (x: Planting) => (x.common_name ?? x.label ?? '').trim()

type Line = { ok: boolean | null; text: string }

/** The farm's side of the count: tree kinds, the main shade tree, the layers with plants in them. */
export function farmShade(all: Record<string, Planting>) {
  const living = Object.values(all).filter((x) => x.status === 'alive')
  const treeKinds = new Map<string, number>()
  for (const x of living) if (isTree(x)) treeKinds.set(kindOf(x), (treeKinds.get(kindOf(x)) ?? 0) + (x.count ?? 1))
  const tall = [...treeKinds.entries()].filter(([k]) => living.some((x) => kindOf(x) === k && TALL.has(x.canopy_layer ?? '')))
  const main = tall.sort((a, b) => b[1] - a[1])[0] ?? null
  const layers = SHADE_LAYERS.filter((l) => living.some((x) => x.canopy_layer === l))
  return { treeKinds, main: main ? { kind: main[0], n: main[1] } : null, layers }
}

export function birdFriendlyLines(p: Planting, all: Record<string, Planting>, heightM: number | null): { verdict: 'yes' | 'some' | 'no'; lines: Line[] } {
  if (p.status === 'dead' || p.status === 'removed') return { verdict: 'no', lines: [{ ok: false, text: 'It no longer counts: only living plants do.' }] }
  const f = farmShade(all)
  const k = kindOf(p)
  const lines: Line[] = []
  const tree = isTree(p)
  const others = f.treeKinds.size - (f.main ? 1 : 0)
  if (tree) {
    if (f.main && f.main.kind === k) lines.push({ ok: true, text: `${k} is your main shade tree (${f.main.n} of them). The 10 woody kinds are counted besides it.` })
    else lines.push({ ok: others >= 10, text: `One of ${others} tree kinds besides the main shade tree: the standard wants at least 10${others >= 10 ? ' (done)' : ''}.` })
  } else lines.push({ ok: null, text: 'Not a tree: it doesn\'t add to the 10 woody kinds.' })

  const layer = p.canopy_layer ?? ''
  const nLayers = f.layers.length
  if (TALL.has(layer)) lines.push({ ok: true, text: `In the tall shade layer, which should reach 12 m${heightM != null ? `: it is about ${heightM < 10 ? heightM.toFixed(1) : Math.round(heightM)} m now` : ''}.` })
  else if (layer === 'Sub-canopy') lines.push({ ok: true, text: 'In the middle shade layer.' })
  else if (layer === 'Understory' || layer === 'Shrub') lines.push({ ok: true, text: 'In the low layer under the shade.' })
  else if (/climb/i.test(layer) || /climb/i.test(p.growth_form ?? '')) lines.push({ ok: null, text: 'A climber: it adds no shade layer of its own; the tree it climbs does.' })
  else lines.push({ ok: null, text: layer ? `${layer}: not one of the shade layers.` : 'Its layer isn\'t set: set it under Change details.' })
  lines.push({ ok: nLayers >= 3, text: `The farm has plants in ${nLayers} shade layer${nLayers === 1 ? '' : 's'} (${f.layers.join(', ').toLowerCase() || 'none'}); three is preferred.` })

  if (tree || layer === 'Sub-canopy' || layer === 'Understory') {
    if (p.native_status === 'Native') lines.push({ ok: true, text: 'Native: the canopy Bird Friendly looks for is a native one.' })
    else if (p.native_status === 'Non-native') lines.push({ ok: false, text: 'Not native: it still gives shade, but the standard asks for a mixed, native canopy.' })
    else lines.push({ ok: null, text: 'Native or not isn\'t known yet.' })
  }
  if (p.shade_tree) lines.push({ ok: true, text: 'Marked as one of the farm\'s Bird Friendly shade trees.' })
  if ((p.functions ?? []).some((j) => j === 'bird_food' || j === 'fruit')) lines.push({ ok: true, text: 'Feeds birds (fruit, flowers or seed).' })

  const verdict = tree && p.native_status !== 'Non-native' ? 'yes' : tree || layer === 'Sub-canopy' || layer === 'Understory' || layer === 'Shrub' ? 'some' : 'no'
  return { verdict, lines }
}

export function BirdFriendlyCard({ p, all, heightM }: { p: Planting; all: Record<string, Planting>; heightM: number | null }) {
  const { verdict, lines } = birdFriendlyLines(p, all, heightM)
  return (
    <details className={`bf-card bf-${verdict}`}>
      <summary>
        <span aria-hidden>🐦</span> Bird Friendly
        <b>{verdict === 'yes' ? 'Counts towards it' : verdict === 'some' ? 'Helps a little' : 'Doesn\'t count'}</b>
      </summary>
      <ul>
        {lines.map((l, i) => <li key={i} className={l.ok === true ? 'ok' : l.ok === false ? 'no' : ''}><i aria-hidden>{l.ok === true ? '✓' : l.ok === false ? '✗' : '·'}</i>{l.text}</li>)}
      </ul>
      <p className="bf-more">The other check, at least 40% foliage cover in the dry season, is measured on the ground. Certificates › Bird Friendly has the whole list.</p>
    </details>
  )
}
