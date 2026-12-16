// My farm › Biodiversity: the meter (0–100, five parts), and how it moved over any span of days.
import { useEffect, useMemo, useState } from 'react'
import { getBiodiversity, type BioHistory, type BioMeter, type Settings } from './farm'
import { RangePicker, rangeWords, type Range } from './RangePicker'
import { localDay } from './lib/day'

const COLORS: Record<string, string> = { birds: '#2e6f9e', roles: '#c2508f', balance: '#7a6bb8', trees: '#6f9a3a', wildlife: '#b9700b' }
const day = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const short = (d: string, long: boolean) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, long ? { month: 'short', year: '2-digit' } : { day: 'numeric', month: 'short' })

/** A half-dial from red-brown through ochre to green, a needle at the score. */
export function Gauge({ m, size = 260 }: { m: BioMeter; size?: number }) {
  const v = m.index ?? 0
  const a = Math.PI * (1 - v / 100)                       // 180° at 0, 0° at 100
  const cx = 130, cy = 130, r = 104
  const pt = (ang: number, rr = r) => `${cx + rr * Math.cos(ang)},${cy - rr * Math.sin(ang)}`
  const ticks = [0, 20, 40, 60, 80, 100]
  return (
    <svg viewBox="0 0 260 158" width={size} className="bio-gauge" role="img"
      aria-label={m.index == null ? 'Biodiversity not measured yet' : `Biodiversity ${Math.round(v)} out of 100: ${m.band}`}>
      <defs>
        <linearGradient id="bio-arc" x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="#c4552b" /><stop offset=".4" stopColor="#f2a93b" /><stop offset=".7" stopColor="#b5df6a" /><stop offset="1" stopColor="#1f9a5a" />
        </linearGradient>
      </defs>
      <path d={`M ${pt(Math.PI)} A ${r} ${r} 0 0 1 ${pt(0)}`} className="track" />
      <path d={`M ${pt(Math.PI)} A ${r} ${r} 0 0 1 ${pt(0)}`} stroke="url(#bio-arc)" className="arc" />
      {ticks.map((t) => { const ang = Math.PI * (1 - t / 100); return <line key={t} x1={pt(ang, r - 20).split(',')[0]} y1={pt(ang, r - 20).split(',')[1]} x2={pt(ang, r - 13).split(',')[0]} y2={pt(ang, r - 13).split(',')[1]} className="tick" /> })}
      {m.index != null && <g className="needle" style={{ transform: `rotate(${-(a * 180) / Math.PI + 90}deg)`, transformOrigin: `${cx}px ${cy}px` }}>
        <path d={`M ${cx - 5} ${cy} L ${cx} ${cy - r + 26} L ${cx + 5} ${cy} Z`} />
      </g>}
      <circle cx={cx} cy={cy} r="9" className="hub" />
      <text x={cx} y={cy - 34} className="num">{m.index == null ? '–' : Math.round(v)}</text>
      <text x={cx} y={cy + 24} className="word">{m.band ?? 'Not measured yet'}</text>
    </svg>
  )
}

function Chart({ h, show }: { h: BioHistory; show: Set<string> }) {
  const [hover, setHover] = useState<number | null>(null)
  const pts = h.points
  if (pts.length < 2) return <p className="hint">Not enough days in this span to draw a line yet.</p>
  const W = 720, H = 240, L = 34, R = 12, T = 12, B = 26
  const t0 = new Date(pts[0].day).getTime(), t1 = new Date(pts[pts.length - 1].day).getTime()
  const X = (d: string) => L + ((new Date(d).getTime() - t0) / Math.max(1, t1 - t0)) * (W - L - R)
  const Y = (v: number) => T + (1 - v / 100) * (H - T - B)
  const line = (k: 'index' | string) => {
    let d = '', pen = false
    for (const p of pts) {
      const v = (p as unknown as Record<string, number | null>)[k]
      if (v == null) { pen = false; continue }
      d += `${pen ? 'L' : 'M'}${X(p.day).toFixed(1)},${Y(v).toFixed(1)} `
      pen = true
    }
    return d
  }
  const long = t1 - t0 > 200 * 864e5
  const nLab = Math.min(6, pts.length)
  const labs = Array.from({ length: nLab }, (_, i) => pts[Math.round((i * (pts.length - 1)) / Math.max(1, nLab - 1))])
  const area = (() => {
    const first = pts.findIndex((p) => p.index != null)
    if (first < 0) return ''
    const run = pts.slice(first).filter((p) => p.index != null)
    return `M${X(run[0].day)},${Y(0)} ` + run.map((p) => `L${X(p.day).toFixed(1)},${Y(p.index!).toFixed(1)}`).join(' ') + ` L${X(run[run.length - 1].day)},${Y(0)} Z`
  })()
  const hp = hover != null ? pts[hover] : null
  return (
    <div className="bio-chart-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="bio-chart" role="img" aria-label="Biodiversity meter over time"
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect()
          const x = ((e.clientX - box.left) / box.width) * W
          let best = 0
          pts.forEach((p, i) => { if (Math.abs(X(p.day) - x) < Math.abs(X(pts[best].day) - x)) best = i })
          setHover(best)
        }}>
        <defs><linearGradient id="bio-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--brand)" stopOpacity=".32" /><stop offset="1" stopColor="var(--brand)" stopOpacity="0" /></linearGradient></defs>
        {[0, 20, 40, 60, 80, 100].map((v) => <g key={v}><line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} className="grid" /><text x={L - 6} y={Y(v) + 3} className="ylab">{v}</text></g>)}
        {labs.map((p) => <text key={p.day} x={X(p.day)} y={H - 8} className="xlab">{short(p.day, long)}</text>)}
        {[...show].filter((k) => k !== 'index').map((k) => <path key={k} d={line(k)} className="part" stroke={COLORS[k]} />)}
        {show.has('index') && <><path d={area} fill="url(#bio-fill)" /><path d={line('index')} className="main" /></>}
        {hp && <g>
          <line x1={X(hp.day)} x2={X(hp.day)} y1={T} y2={H - B} className="cursor" />
          {hp.index != null && show.has('index') && <circle cx={X(hp.day)} cy={Y(hp.index)} r="4.5" className="dot" />}
        </g>}
      </svg>
      {hp && <div className="bio-tip" style={{ left: `${(X(hp.day) / W) * 100}%` }}>
        <b>{day(hp.day)}</b>
        <span>Meter {hp.index == null ? 'not measured' : Math.round(hp.index)}</span>
        {h.parts.map((p) => { const v = (hp as unknown as Record<string, number | null>)[p.key]; return <span key={p.key} style={{ color: COLORS[p.key] }}>{p.label} {v == null ? '–' : Math.round(v)}</span> })}
      </div>}
    </div>
  )
}

export function BiodiversityTab({ settings }: { settings: Settings }) {
  const [range, setRange] = useState<Range>(() => ({ from: '', to: localDay(), label: 'Since records began', key: 'all' }))
  const [h, setH] = useState<BioHistory | null>(null)
  const [hFor, setHFor] = useState<Range | null>(null)
  const [err, setErr] = useState('')
  const [show, setShow] = useState<Set<string>>(() => new Set(['index']))
  useEffect(() => {
    let on = true
    getBiodiversity(settings, range.from, range.to).then((x) => { if (on) { setH(x); setHFor(range); setErr('') } }).catch((e: Error) => on && setErr(e.message))
    return () => { on = false }
  }, [settings, range])
  const parts = useMemo(() => h?.now.parts ?? [], [h])
  if (err && !h) return <p className="err">{err}</p>
  if (!h) return <p className="hint">Working out the meter…</p>
  const toggle = (k: string) => setShow((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n })
  const c = h.change
  return <>
    <section className="fcard bio-now">
      <div className="bio-dial">
        <p className="eyebrow">Biodiversity today</p>
        <Gauge m={h.now} />
        <p className="hint">{h.now.measured} of {parts.length} parts measured · out of 100</p>
      </div>
      <ul className="bio-parts">
        {parts.map((p) => (
          <li key={p.key}>
            <div className="bp-head"><b>{p.label}</b><span className="bp-num">{p.score == null ? '–' : Math.round(p.score)}</span></div>
            <div className="bp-bar"><span style={{ width: `${p.score ?? 0}%`, background: COLORS[p.key] }} /></div>
            <small>{p.score == null ? `Not measured yet: ${p.why}` : p.detail}</small>
          </li>
        ))}
      </ul>
    </section>

    <section className="fcard">
      <div className="bio-hist-head">
        <h2 className="serif">How it has moved</h2>
        {c && <span className={`tag ${c.word === 'up' ? 'ok' : c.word === 'down' ? 'warn' : ''}`}>
          {c.word === 'steady' ? 'Steady' : `${c.word === 'up' ? 'Up' : 'Down'} ${Math.abs(c.points).toFixed(0)} points`} from {day(c.from)} to {day(c.to)}</span>}
      </div>
      <div className="range-bar">
        <span className="hint">{hFor !== range ? (err || 'Working out the meter…') : range.key === 'all' ? `Since records began (${day(h.since)})` : rangeWords(range)}</span>
        <div className="row">
          <button className={`ghost small ${range.key === 'all' ? 'on' : ''}`} onClick={() => setRange({ from: '', to: localDay(), label: 'Since records began', key: 'all' })}>Since the start</button>
          <RangePicker key={range.key === 'all' ? 'all' : 'picked'} value={range} onChange={setRange} />
        </div>
      </div>
      <div className="bio-legend">
        <button className={show.has('index') ? 'on' : ''} onClick={() => toggle('index')}><i style={{ background: 'var(--brand)' }} />The meter</button>
        {h.parts.map((p) => <button key={p.key} className={show.has(p.key) ? 'on' : ''} onClick={() => toggle(p.key)}><i style={{ background: COLORS[p.key] }} />{p.label}</button>)}
      </div>
      <Chart h={h} show={show} />
      {c && <p className="hint">The change is worked out only on the parts measured at both ends ({c.on.map((k) => h.parts.find((p) => p.key === k)?.label.toLowerCase()).join(', ')}), so a microphone or a new kind of record starting is not counted as a gain. The meter itself jumps when a part starts being measured.</p>}
    </section>

    <details className="fcard bio-how">
      <summary>How the meter is worked out</summary>
      <p>Each part is scored from 0 to 100 against a reference, and the meter is the average of the parts that could be measured: a part without enough data is left out, never counted as zero. It is worked out again from the farm's records each time, so the whole history follows any record you add or correct.</p>
      <ul>
        <li><b>Birds heard</b>: estimated bird species in the 30 days before (Chao2 from the microphone), plus birds seen on the farm in those days on iNaturalist or in the journal that it did not hear; against {h.refs.birds}. Needs {h.refs.min_listening_days} listening days.</li>
        <li><b>Bird roles</b>: species in each role against {Object.entries(h.refs.roles).map(([k, n]) => `${n} ${k === 'nectar' ? 'pollinators' : k === 'insects' ? 'insect hunters' : k === 'hunters' ? 'hunters' : k + (k === 'wetland' ? ' birds' : ' eaters')}`).join(', ')}.</li>
        <li><b>Balance</b>: Hill numbers: the effective number of species over the number heard. Near 100 when many species share the farm, lower when a few dominate.</li>
        <li><b>Trees and layers</b>: kinds of trees and shrubs on the farm map (against {h.refs.trees}), canopy layers (against {h.refs.layers}), and the share that is native (half or more scores full).</li>
        <li><b>Other wildlife</b>: kinds other than birds (plants, insects, reptiles, frogs, mammals, fungi) seen on the farm on iNaturalist or noted in the journal in 12 months, against {h.refs.wildlife}. Sightings marked "around the farm" don't count. This one also follows how much people look.</li>
      </ul>
      <p className="hint">{h.wording}</p>
      <p className="hint">Built on: {h.sources.map((s, i) => <span key={i}>{i ? '; ' : ''}{s.url ? <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a> : s.title}</span>)}.</p>
      <p className="hint">Bands: {h.bands.slice().reverse().map((b) => `${b.word} from ${b.from}`).join(' · ')}.</p>
    </details>
  </>
}
