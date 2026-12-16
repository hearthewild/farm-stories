// The farm's season at a glance: when the rains start, when the soil is moist, and when the farmer plants.
import { useEffect, useState } from 'react'
import { getSeasons, type Settings } from './farm'
import type { SeasonInsight } from './types'

const MON = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D']
const X = (doy: number) => 8 + (doy / 365) * 284

export function SeasonCard({ settings }: { settings: Settings }) {
  const [s, setS] = useState<SeasonInsight | null>(null)
  useEffect(() => { getSeasons(settings).then(setS).catch(() => {}) }, [settings])
  if (!s || !s.usual_onset_doy) return null
  // south of the equator the season runs over the new year: two pieces on a January to December line
  const a = s.best_from_doy, b = s.season_end_doy ?? (s.south ? 181 : 365)
  const grow = a ? (b < a ? [[a, 365], [1, b]] : [[a, b]]) : []
  const turn = s.curve.findIndex((c, i) => i > 0 && c.doy < s.curve[i - 1].doy)
  const curves = turn > 0 ? [s.curve.slice(0, turn), s.curve.slice(turn)] : [s.curve]
  return (
    <section className="fcard season">
      <p className="eyebrow">🌦️ Your season</p>
      <svg viewBox="0 0 300 86" className="season-svg" role="img" aria-label="The season through the year">
        {grow.map(([f, t]) => <rect key={f} x={X(f)} y={14} width={Math.max(4, X(t) - X(f))} height={30} rx={6} className="season-grow" />)}
        {curves.map((cs, i) => <polyline key={i} className="season-soil" points={cs.map((c) => `${X(c.doy)},${44 - (c.full_pct / 100) * 30}`).join(' ')} />)}
        {s.onset.map((o) => <circle key={o.year} cx={X(o.doy)} cy={54} r={2.2} className={`season-on ${o.from}`} />)}
        <line x1={X(s.usual_onset_doy)} x2={X(s.usual_onset_doy)} y1={8} y2={60} className="season-mark onset" />
        {s.usual_planting_doy && <line x1={X(s.usual_planting_doy)} x2={X(s.usual_planting_doy)} y1={8} y2={60} className="season-mark plant" />}
        {s.planting.map((p) => <text key={p.year} x={X(p.doy)} y={70} className="season-pl" textAnchor="middle">🌱</text>)}
        {MON.map((m, i) => <text key={i} x={X(i * 30.4 + 15)} y={84} className="season-m" textAnchor="middle">{m}</text>)}
      </svg>
      <div className="season-keys">
        <span><i className="k onset" />Rains start ~{s.usual_onset_label}</span>
        {s.best_from_label && <span><i className="k grow" />Moist {s.best_from_label} – {s.season_end_label}</span>}
        {s.usual_planting_label && <span><i className="k plant" />You plant ~{s.usual_planting_label}</span>}
      </div>
      <ul className="season-find">{s.findings.map((f, i) => <li key={i}>{f}</li>)}</ul>
      <details className="w-how"><summary>How it's worked out</summary><p>{s.how}</p>
        <p>{s.online ? `${s.years} years: your station's days, and NASA POWER's estimate before them.` : `Your station's days only (${s.station_years.join(', ')}).`}</p></details>
    </section>
  )
}
