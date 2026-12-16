// Rainwater harvesting calculator: a roof (or yard), a tank and a daily use, replayed over the farm's own daily rain.
import { useEffect, useState } from 'react'
import { harvestCalc, type HarvestCalc, type Settings } from './farm'
import { getUnits, inUnits } from './lib/units'
import type { RoofInfo } from './waterTypes'

const L = (l: number | null | undefined) => l == null ? '–' : getUnits().volume === 'gal' ? `${Math.round(l / 3.785).toLocaleString()} gal`
  : l >= 1e5 ? `${(l / 1e5).toFixed(l >= 1e6 ? 0 : 1)} lakh L` : `${Math.round(l).toLocaleString()} L`
const KEY = 'fs-rainharvest'


export default function RainHarvest({ settings, roofs }: { settings: Settings; roofs: RoofInfo[] }) {
  const saved = (() => { try { return JSON.parse(localStorage.getItem(KEY) || '{}') } catch { return {} } })()
  const [area, setArea] = useState<string>(saved.area ?? String(Math.round(roofs.find((r) => r.harvest)?.m2 ?? roofs[0]?.m2 ?? 100)))
  const [surface, setSurface] = useState<string>(saved.surface ?? 'metal')
  const [tank, setTank] = useState<string>(saved.tank ?? '10000')
  const [use, setUse] = useState<string>(saved.use ?? '200')
  const counted = roofs.filter((x) => !x.same_as)
  const [picked, setPicked] = useState<string[]>(saved.picked ?? [])
  const pick = (uids: string[]) => { setPicked(uids); setArea(String(Math.round(counted.filter((x) => uids.includes(x.uid)).reduce((t, x) => t + x.m2, 0)))) }
  const known = picked.filter((u) => counted.some((x) => x.uid === u))
  const [r, setR] = useState<HarvestCalc | null>(null)
  const [err, setErr] = useState('')

  useEffect(() => {
    localStorage.setItem(KEY, JSON.stringify({ area, surface, tank, use, picked: known }))
    const a = Number(area), t = Number(tank), d = Number(use)
    if (!(a > 0) || !(t >= 0) || !(d >= 0)) return
    const id = setTimeout(() => {
      harvestCalc(settings, { area_m2: a, surface, tank_l: t, use_l_day: d, ...(known.length ? { roofs: known } : {}) }).then((x) => { setR(x); setErr('') }).catch((e: Error) => setErr(e.message))
    }, 300)
    return () => clearTimeout(id)
  }, [settings, area, surface, tank, use, known.join()])

  const peak = r ? Math.max(1, ...r.monthly.map((m) => Math.max(m.shed_l, m.used_l + m.short_l))) : 1
  const lvMax = r ? Math.max(1, r.tank_l, ...r.level.map((x) => x.l)) : 1
  return (
    <section className="fcard rh">
      <p className="eyebrow">Rainwater harvesting calculator</p>
      <h2>How much can a roof catch, and how big a tank?</h2>
      <p className="hint">Replays every day of rain on record at the farm: the roof fills the tank, the day's use comes out, what doesn't fit overflows.</p>
      <div className="rh-in">
        <label>Roof or yard
          <span className="rh-row"><input type="number" min="1" value={area} onChange={(e) => { setPicked([]); setArea(e.target.value) }} /> m²</span>
          {counted.length > 0 && <span className="rh-chips">{counted.map((x) => <button key={x.uid} type="button" className={`chip ${known.length === 1 && known[0] === x.uid ? 'on' : ''}`} onClick={() => pick([x.uid])}>{x.name}</button>)}
            <button type="button" className={`chip ${known.length > 1 ? 'on' : ''}`} onClick={() => pick(counted.map((x) => x.uid))}>All roofs</button></span>}
        </label>
        <label>Made of
          {known.length && r?.parts ? (
            <span className="rh-parts">{r.parts.map((p, i) => <span key={i}>{p.name}: {Math.round(p.m2)} m², {p.label.toLowerCase()} ({Math.round(p.coeff * 100)}%)</span>)}
              <small>As set for {known.length > 1 ? 'each roof' : 'this roof'} on the Rooftop harvest card. Type an area to use one material instead.</small></span>
          ) : (
            <select value={surface} onChange={(e) => setSurface(e.target.value)}>
              {Object.entries(r?.surfaces ?? { metal: { label: 'Metal or GI sheet roof', coeff: 0.9 } }).map(([k, v]) => <option key={k} value={k}>{v.label} (sheds {Math.round(v.coeff * 100)}%)</option>)}
            </select>
          )}</label>
        <label>Tank or sump
          <span className="rh-row"><input type="number" min="0" step="500" value={tank} onChange={(e) => setTank(e.target.value)} /> litres</span></label>
        <label>Water used a day
          <span className="rh-row"><input type="number" min="0" step="10" value={use} onChange={(e) => setUse(e.target.value)} /> litres</span></label>
      </div>
      {err && <p className="error">{err}</p>}
      {r && (
        <>
          <div className="rh-tiles">
            <div><b>{L(r.could_catch_year_l)}</b><span>the roof can catch in a usual year ({inUnits(`${r.normal_year_mm} mm`, getUnits())})</span></div>
            <div><b>{L(r.steady_l_day)}</b><span>a day, all year, if a big enough tank carried the rains into the dry months</span></div>
            <div><b>{r.covered_pct}%</b><span>of days this tank covered {Number(r.use_l_day).toLocaleString()} L</span></div>
            <div><b>{L(r.use_year_l)}</b><span>used in a year at this rate</span></div>
          </div>
          {r.sizes.length > 0 && (
            <p className="rh-sizes">Smallest tank for {Number(r.use_l_day).toLocaleString()} L a day: {r.sizes.map((s) => (
              <span key={s.target}><b>{s.tank_l ? L(s.tank_l) : 'not possible'}</b> for {s.target === 100 ? 'every day' : `${s.target}% of days`}</span>
            ))}{r.sizes[r.sizes.length - 1].tank_l == null && <em> The roof doesn't catch enough for that much use every day: use less in the dry months, or add roof.</em>}</p>
          )}
          <div className="rh-charts">
            <div>
              <h4>An average month</h4>
              <svg viewBox="0 0 240 110" className="rh-bars" role="img" aria-label="Water caught and used each month">
                {r.monthly.map((m, i) => {
                  const x = 6 + i * 19.5, h1 = 90 * m.shed_l / peak, h2 = 90 * m.used_l / peak, h3 = 90 * m.short_l / peak
                  return (<g key={m.month}>
                    <title>{`${m.month}: ${inUnits(`${m.rain_mm} mm rain`, getUnits())}, roof shed ${L(m.shed_l)}, used ${L(m.used_l)}, short ${L(m.short_l)}`}</title>
                    <rect x={x} y={95 - h1} width={8} height={h1} className="rh-shed" />
                    <rect x={x + 9} y={95 - h2} width={8} height={h2} className="rh-used" />
                    <rect x={x + 9} y={95 - h2 - h3} width={8} height={h3} className="rh-short" />
                    <text x={x + 8} y={106} textAnchor="middle">{m.month[0]}</text>
                  </g>)
                })}
              </svg>
              <p className="rh-key"><i className="rh-shed" /> caught off the roof <i className="rh-used" /> used from the tank <i className="rh-short" /> short</p>
            </div>
            <div>
              <h4>The tank over the last year</h4>
              <svg viewBox="0 0 240 110" className="rh-level" role="img" aria-label="Water in the tank each day">
                <line x1="0" x2="240" y1={95 - 90 * r.tank_l / lvMax} y2={95 - 90 * r.tank_l / lvMax} className="rh-full" />
                <polyline points={r.level.map((p, i) => `${(240 * i / Math.max(1, r.level.length - 1)).toFixed(1)},${(95 - 90 * p.l / lvMax).toFixed(1)}`).join(' ')} />
                {r.level.length > 0 && <><text x="0" y="108">{r.level[0].day.slice(0, 7)}</text><text x="240" y="108" textAnchor="end">{r.level[r.level.length - 1].day.slice(0, 7)}</text></>}
              </svg>
              <p className="rh-key">Dashed line: the tank full ({L(r.tank_l)}).</p>
            </div>
          </div>
          {r.years.length > 0 && (
            <table className="w-roof-years">
              <thead><tr><th>Year</th><th>Rain</th><th>Roof shed</th><th>Into the tank</th><th>Overflowed</th><th>Short</th><th>Days covered</th></tr></thead>
              <tbody>{r.years.map((y) => (
                <tr key={y.year}><td>{y.year}{y.partial ? '*' : ''}</td><td>{inUnits(`${y.rain_mm} mm`, getUnits())}</td><td>{L(y.could_catch_l)}</td><td>{L(y.caught_l)}</td><td>{L(y.overflow_l)}</td><td>{L(y.short_l)}</td><td>{y.covered_pct}%</td></tr>
              ))}</tbody>
            </table>
          )}
          <details className="w-how"><summary>How it's worked out</summary><p>{r.how}</p>
            <p>Rain: {r.rain_from}, {r.record.from} to {r.record.to} ({r.record.days} days). Shares shed are the usual design values for rooftop harvesting.</p></details>
        </>
      )}
    </section>
  )
}
