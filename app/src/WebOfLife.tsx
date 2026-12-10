// The farm's web of life, drawn from its own records (engine: web.py). Each part shows what was found in the last
// 12 months and how deep that is (the ring around it); each link is as strong as its weaker end (its thickness).
// Click a part to see who is behind it and its links; "What if it went?" follows the links to show what depends
// on it. Hear The Wild draws the same kind of web from what its microphone hears; this one uses everything the farm
// file holds.
import { useMemo, useState } from 'react'
import type { FarmWeb, WebLink, WebNode } from './farm'

const POS: Record<string, [number, number]> = {
  rain: [480, 62], nitrogen: [870, 78], water: [150, 190], trees: [480, 205], soil: [765, 220], decomposers: [920, 350],
  flowers: [285, 322], fruit: [705, 330], insects: [480, 380], pollinators: [185, 455], fruitbirds: [650, 475],
  frogs: [95, 615], insectbirds: [320, 580], bughunters: [505, 565], people: [905, 525], small: [720, 615],
  hunters: [885, 700], pests: [400, 710], crops: [590, 800],
}
const COLOR: Record<string, string> = {
  rain: '#3d7fb8', water: '#1f9a96', soil: '#9a6338', nitrogen: '#6f9a3a', trees: '#2f8a4e', flowers: '#c2508f',
  fruit: '#d0632f', decomposers: '#8b6a9e', pollinators: '#cf9418', insects: '#7a9a2a', bughunters: '#c4442b',
  pests: '#a3612e', insectbirds: '#2e8a6e', fruitbirds: '#b8457a', frogs: '#1f8a8a', small: '#857358',
  hunters: '#a8651c', crops: '#3f8a2c', people: '#5d6b62',
}
const BIRD = 'M-14 6c6-1 10-6 14-12 3-4 7-6 11-4l8-2-5 5c1 8-3 14-11 16-7 2-13 1-17-3z'
const GLYPH: Record<string, string> = {
  rain: 'M-14 4a10 10 0 0 1 3-17 12 12 0 0 1 22 2 8 8 0 0 1 3 15zM-8 10l-3 7M0 10l-3 7M8 10l-3 7',
  water: 'M0-15C6-6 11 0 11 6a11 11 0 0 1-22 0c0-6 5-12 11-21z',
  soil: 'M-15 5q15-16 30 0zM-15 11h30M-10 16h20M0-3v-7M0-8c3-3 6-3 7-2',
  nitrogen: 'M0-1c-8-2-12-8-12-14 7 0 12 5 12 14zM0-1v8M0 6l-7 6M0 6l7 6M-7 12h.1M7 12h.1',
  trees: 'M0-18c-11 5-15 14-15 21h30c0-7-4-16-15-21zM-2 3h4v14h-4z',
  flowers: 'M0-11a5 5 0 1 0 .1 0M10-3a5 5 0 1 0 .1 0M6 9a5 5 0 1 0 .1 0M-6 9a5 5 0 1 0 .1 0M-10-3a5 5 0 1 0 .1 0M0 1h.1',
  fruit: 'M-6 2a8 8 0 1 0 1 0zM6 4a7 7 0 1 0 1 0zM0-6c0-5 4-8 8-8',
  decomposers: 'M-13 0c0-9 6-14 13-14s13 5 13 14zM-4 0v12h8V0',
  pollinators: 'M-9 0a9 6 0 1 0 18 0a9 6 0 1 0-18 0M-3-6v12M3-6v12M-4-6c-4-8-12-8-12-2M4-6c4-8 12-8 12-2',
  insects: 'M0-10v20M-8-6l16 12M8-6L-8 6M0 0a6 9 0 1 0 1 0',
  bughunters: 'M0-12v24M-11 0a11 12 0 1 0 22 0a11 12 0 1 0-22 0M-6-5h.1M6-5h.1M-6 5h.1M6 5h.1',
  pests: 'M-12 0c4-6 20-6 24 0-4 6-20 6-24 0M-8-2v4M-2-3v6M4-3v6',
  insectbirds: BIRD, fruitbirds: BIRD,
  frogs: 'M-12 6c0-9 6-14 12-14s12 5 12 14zM-7-8a3 3 0 1 0 1 0M7-8a3 3 0 1 0 1 0',
  small: 'M-14 6c4-1 6-6 12-6s9 3 14-1c-2 5-6 9-14 9-5 0-9-1-12-2zM10-1l4-4',
  hunters: 'M-12 10c-2-12 2-22 12-22s14 10 12 22zM-5-4a3 3 0 1 0 1 0M5-4a3 3 0 1 0 1 0M0 0l-2 4h4z',
  crops: 'M0 14V-12M0-6c-6-1-8-6-8-9 5 0 8 3 8 9zM0 0c6-1 8-6 8-9-5 0-8 3-8 9zM0 6c-6-1-8-6-8-9 5 0 8 3 8 9z',
  people: 'M0-14a6 6 0 1 0 1 0M-11 14c0-9 5-14 11-14s11 5 11 14z',
}
// links that keep something down or harm it: losing their source makes the other end grow, not shrink
const CONTROL = new Set(['keep down', 'eat', 'hunt'])
const HARM = new Set(['damage'])
const support = (l: WebLink) => !CONTROL.has(l.verb) && !HARM.has(l.verb)
const GRADE: Record<WebLink['grade'], string> = { strong: 'Strong', growing: 'Growing', thin: 'Thin', missing: 'Not found yet' }

/** What depends on a part, by the web's own links: parts whose every working support comes from what is gone go too;
 * parts that lose some support are weaker; what it kept down grows. */
export function ripple(web: FarmWeb, start: string) {
  const lost = new Set([start])
  for (let changed = true; changed;) {
    changed = false
    for (const n of web.nodes) {
      if (lost.has(n.id) || !n.found) continue
      const ins = web.links.filter((l) => l.to === n.id && l.working && support(l))
      if (ins.length && ins.every((l) => lost.has(l.from))) { lost.add(n.id); changed = true }
    }
  }
  const weaker = new Set(web.links.filter((l) => l.working && support(l) && lost.has(l.from) && !lost.has(l.to)).map((l) => l.to))
  // what it kept down: more of it when nothing is left keeping it down, else fewer keeping it down
  const kept = new Set(web.links.filter((l) => l.working && CONTROL.has(l.verb) && lost.has(l.from) && !lost.has(l.to)).map((l) => l.to))
  const surge = new Set<string>(), lessKept = new Set<string>()
  for (const t of kept) {
    const ctl = web.links.filter((l) => l.to === t && l.working && CONTROL.has(l.verb))
    ;(ctl.every((l) => lost.has(l.from)) ? surge : lessKept).add(t)
    weaker.delete(t)
  }
  return { lost, weaker, surge, lessKept }
}

function arc(depth: number, r: number) {
  if (depth >= 0.999) return null
  const a = Math.max(0.0001, depth) * 2 * Math.PI
  return `M0 ${-r} A${r} ${r} 0 ${a > Math.PI ? 1 : 0} 1 ${(r * Math.sin(a)).toFixed(2)} ${(-r * Math.cos(a)).toFixed(2)}`
}

export function WebOfLife({ web, compact = false, onOpen }: { web: FarmWeb; compact?: boolean; onOpen?: () => void }) {
  const [sel, setSel] = useState<string | null>(null)
  const [hover, setHover] = useState<string | null>(null)
  const [gone, setGone] = useState<string | null>(null)
  const byId = useMemo(() => Object.fromEntries(web.nodes.map((n) => [n.id, n])) as Record<string, WebNode>, [web])
  const rip = useMemo(() => (gone ? ripple(web, gone) : null), [web, gone])
  const focus = compact ? null : hover ?? sel
  const near = (l: WebLink) => !!focus && (l.from === focus || l.to === focus)
  const node = sel ? byId[sel] : null
  const label = (id: string) => byId[id]?.label ?? id
  const list = (s: Set<string>) => [...s].map(label).join(', ')

  const svg = (
    <svg className={`wol-svg${compact ? ' compact' : ''}`} viewBox="0 0 1000 880" role="img"
      aria-label={`The farm's web of life: ${web.connected.found} of ${web.connected.parts} parts found, ${web.connected.strong} of ${web.connected.of} links strong. ${web.nodes.map((n) => `${n.label}: ${n.found ? n.note : 'not found yet'}`).join('. ')}`}>
      <defs>
        <marker id="wol-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" className="wol-arrow" /></marker>
      </defs>
      {web.links.map((l) => {
        const [ax, ay] = POS[l.from], [bx, by] = POS[l.to]
        const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy), ux = dx / len, uy = dy / len
        const x1 = ax + ux * 40, y1 = ay + uy * 40, x2 = bx - ux * 44, y2 = by - uy * 44
        const bend = 10 + 0.07 * len, mx = (x1 + x2) / 2 - uy * bend, my = (y1 + y2) / 2 + ux * bend
        const cut = !!rip && (rip.lost.has(l.from) || rip.lost.has(l.to))
        const cls = ['wol-link', `g-${l.grade}`, near(l) ? 'near' : '', focus && !near(l) ? 'far' : '', cut ? 'cut' : ''].join(' ')
        return (
          <g key={`${l.from}-${l.to}`} className={cls}>
            <path d={`M${x1} ${y1} Q${mx} ${my} ${x2} ${y2}`} fill="none" strokeWidth={compact ? 2 + 4 * l.strength : 1 + 2.6 * l.strength}
              strokeDasharray={l.working ? undefined : '4 5'} markerEnd="url(#wol-arr)" />
            {!compact && (near(l) || (rip && cut)) && (
              <text x={(x1 + x2) / 4 + mx / 2} y={(y1 + y2) / 4 + my / 2 + 4} className="wol-verb halo" textAnchor="middle">{l.verb}</text>
            )}
          </g>
        )
      })}
      {web.nodes.map((n) => {
        const [x, y] = POS[n.id] ?? [0, 0]
        const c = COLOR[n.id] ?? 'var(--brand)'
        const st = rip ? (rip.lost.has(n.id) ? 'lost' : rip.surge.has(n.id) ? 'surge' : rip.weaker.has(n.id) ? 'weaker' : '') : ''
        const dim = !!focus && focus !== n.id && !web.links.some((l) => (l.from === focus && l.to === n.id) || (l.to === focus && l.from === n.id))
        const a = arc(n.depth, 37)
        return (
          <g key={n.id} transform={`translate(${x} ${y})`} className={`wol-node${n.found ? '' : ' missing'}${sel === n.id ? ' sel' : ''}${dim ? ' dim' : ''}${st ? ` ${st}` : ''}`}
            onMouseEnter={() => !compact && setHover(n.id)} onMouseLeave={() => !compact && setHover(null)}
            onClick={() => { if (compact) return; setSel(sel === n.id ? null : n.id) }}
            role={compact ? undefined : 'button'} tabIndex={compact ? undefined : 0}
            onKeyDown={(e) => { if (!compact && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); setSel(sel === n.id ? null : n.id) } }}
            aria-label={compact ? undefined : `${n.label}: ${n.found ? n.note : 'not found yet'}`}>
            <circle r="37" className="wol-depth-bg" />
            {n.found && (a ? <path d={a} className="wol-depth" stroke={c} /> : <circle r="37" className="wol-depth" stroke={c} />)}
            <circle r="30" className="wol-disc" stroke={c} strokeDasharray={n.found ? undefined : '3 4'} />
            <path d={GLYPH[n.id] ?? ''} fill="none" stroke={c} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="wol-glyph" />
            {st === 'surge' && <circle r="46" className="wol-surge" />}
            <text y={compact ? 60 : 56} className="wol-label halo" textAnchor="middle">{n.label}{st === 'surge' ? ' ↑' : ''}</text>
            {!compact && <text y="74" className="wol-note halo" textAnchor="middle" style={{ fill: n.found ? c : undefined }}>{n.found ? shortNote(n) : 'not found yet'}</text>}
          </g>
        )
      })}
    </svg>
  )

  if (compact) return onOpen ? <button className="wol-compact" onClick={onOpen} aria-label="Open the web of life">{svg}</button> : svg

  return (
    <div className="wol">
      <div className="wol-art">{svg}</div>
      <aside className="wol-side">
        {node ? (
          <>
            <p className="eyebrow" style={{ color: COLOR[node.id] }}>{node.found ? 'Found on the farm' : 'Not found yet'}</p>
            <h3 className="serif">{node.label}</h3>
            <p className="hint">{node.about}. From the records of the last 12 months.</p>
            {node.found && <p className="wol-big">{node.note}</p>}
            <div className="wol-depthbar" title="How deep this part is, against a modest reference for a small farm">
              <i style={{ width: `${Math.round(node.depth * 100)}%`, background: COLOR[node.id] }} />
            </div>
            <p className="hint">{node.kinds != null ? `${node.kinds} of a reference ${node.ref} kinds` : `${Math.round(node.depth * 100)}% of the reference`}{node.depth >= 1 ? ': full' : ''}</p>
            {node.hint && <p className="wol-tip">💡 {node.hint}</p>}
            {node.names.length > 0 && (
              <ul className="wol-names">
                {node.names.map((x) => <li key={x}>{x}</li>)}
                {node.more > 0 && <li className="more">and {node.more} more</li>}
              </ul>
            )}
            {node.unnamed > 0 && <p className="hint">And {node.unnamed} threatened {node.unnamed === 1 ? 'kind' : 'kinds'}, never named.</p>}
            <p className="eyebrow">Its links</p>
            <ul className="wol-links">
              {web.links.filter((l) => l.from === node.id || l.to === node.id).map((l) => (
                <li key={`${l.from}-${l.to}`}>
                  <span>{label(l.from)} <em>{l.verb}</em> {label(l.to)}</span>
                  <b className={`g-${l.grade}`}>{GRADE[l.grade]}</b>
                </li>
              ))}
            </ul>
            <div className="wol-actions">
              {node.found && <button className={gone === node.id ? 'solid small' : 'ghost small'} onClick={() => setGone(gone === node.id ? null : node.id)}>
                {gone === node.id ? 'Bring it back' : 'What if it went?'}</button>}
              <button className="link" onClick={() => { setSel(null); setGone(null) }}>Back to the whole web</button>
            </div>
            {rip && gone === node.id && (
              <p className="wol-ripple">
                Without {node.label.toLowerCase()}: {rip.lost.size > 1 ? <><b>{list(new Set([...rip.lost].filter((x) => x !== gone)))}</b> would lose all they rely on here. </> : <>nothing else loses everything it relies on here. </>}
                {rip.weaker.size > 0 && <>{list(rip.weaker)} would be weaker. </>}
                {rip.surge.size > 0 && <>There would be more {list(rip.surge).toLowerCase()}, with nothing left keeping them down. </>}
                {rip.lessKept.size > 0 && <>Fewer would be keeping {list(rip.lessKept).toLowerCase()} down. </>}
                <span className="hint">Worked out from the links in this web, not a forecast.</span>
              </p>
            )}
          </>
        ) : (
          <>
            <p className="eyebrow">How connected the web is</p>
            <p className="wol-score"><b>{web.connected.score}</b><span>/ 100</span></p>
            <p>{web.connected.strong} of {web.connected.of} links are strong, and {web.connected.found} of {web.connected.parts} parts were found in the last 12 months.</p>
            {web.connected.weakest.length > 0 && <>
              <p className="eyebrow">Where it is thinnest</p>
              <ul className="wol-links">
                {web.connected.weakest.map((l) => {
                  const weak = (byId[l.from]?.depth ?? 0) <= (byId[l.to]?.depth ?? 0) ? l.from : l.to
                  return (
                    <li key={`${l.from}-${l.to}`}>
                      <button className="link" onClick={() => setSel(weak)}>{label(l.from)} <em>{l.verb}</em> {label(l.to)}</button>
                      <b className={`g-${l.grade}`}>{GRADE[l.grade]}</b>
                    </li>
                  )
                })}
              </ul>
            </>}
            <p className="eyebrow">Reading it</p>
            <p className="hint">The ring around each part is how much of it was found, against a modest reference for a small farm. A link is as thick as its weaker end; dashed ones have an end not found yet. Click a part to see who is behind it, and what would follow if it went.</p>
            <p className="hint">{web.wording}</p>
          </>
        )}
      </aside>
    </div>
  )
}

function shortNote(n: WebNode) {
  return n.note.length > 30 ? n.note.split(' · ')[0].split(', ')[0] : n.note
}
