// The long view: rain every year since 1981. NASA POWER's estimate for the area (blue) and the farm's own station
// (green) where it measured, the rains' start each year, and a switch to leave NASA out of the farm's sums.
import { useEffect, useState } from 'react'
import { getRainHistory, setUseOnline, type Settings } from './farm'
import type { RainHistory } from './types'
import { fmt, useUnits } from './lib/units'

const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const doyLabel = (doy: number) => { const d = new Date(2025, 0, doy); return `${d.getDate()} ${MON[d.getMonth()]}` }

export function RainHistoryCard({ settings }: { settings: Settings }) {
  const [h, setH] = useState<RainHistory | null>(null)
  const [hover, setHover] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const f = fmt(useUnits())
  useEffect(() => { getRainHistory(settings).then(setH).catch((e: Error) => setErr(e.message)) }, [settings])
  if (err) return <section className="fcard rh"><p className="err">{err}</p></section>
  if (!h || !h.years.length) return null
  const ys = h.years
  const max = Math.max(...ys.map((y) => Math.max(y.nasa_mm, y.station_mm ?? 0)), 1)
  const W = 900, H = 220, bw = W / ys.length
  const yOf = (mm: number) => H - (mm / max) * (H - 16)
  const sel = ys.find((y) => y.year === hover) ?? ys.find((y) => y.station_mm) ?? ys[ys.length - 1]
  const on = h.onset
  // days counted from where the search starts (1 April, or 1 October south of the equator, where rains can start in January)
  const from = h.south ? 274 : 91
  const into = (doy: number) => (doy - from + 365) % 365
  const avgOn = on.length ? (Math.round(on.reduce((n, o) => n + into(o.doy), 0) / on.length) + from - 1) % 365 + 1 : null
  const pct = h.station_vs_nasa_pct
  const toggle = async () => { await setUseOnline(settings, !h.online); setH({ ...h, online: !h.online }) }
  return (
    <section className="fcard rh">
      <header className="rh-head">
        <div>
          <p className="eyebrow">{ys[0].year}–{ys[ys.length - 1].year} · rain every year</p>
          <h2 className="serif">{h.nasa_mean_mm ? <>A usual year brings <b className="rh-big">{f.rain(h.nasa_mean_mm)}</b></> : 'Rain over the years'}</h2>
        </div>
        <label className={`rh-switch ${h.online ? 'on' : ''}`} title="Use NASA's estimate in the farm's water and planting sums">
          <input type="checkbox" checked={h.online} onChange={toggle} />
          <span className="rh-knob" />
          <span>{h.online ? 'NASA estimate used in the sums' : 'Station only in the sums'}</span>
        </label>
      </header>
      <div className="rh-chips">
        {h.wettest && <span className="rh-chip wet">💧 Wettest {h.wettest} · {f.rain(ys.find((y) => y.year === h.wettest)!.nasa_mm)}</span>}
        {h.driest && <span className="rh-chip dry">☀️ Driest {h.driest} · {f.rain(ys.find((y) => y.year === h.driest)!.nasa_mm)}</span>}
        {avgOn && <span className="rh-chip onset">🌧️ Rains usually start ~{doyLabel(avgOn)}</span>}
        {pct !== null && <span className={`rh-chip ${Math.abs(pct) > 15 ? 'warn' : 'ok'}`}>📡 Your station reads {Math.abs(pct)}% {pct >= 0 ? 'more' : 'less'} than NASA</span>}
      </div>
      <svg className="rh-chart" viewBox={`0 0 ${W} ${H + 22}`} onMouseLeave={() => setHover(null)} role="img" aria-label="Rain each year">
        {h.nasa_mean_mm && <g><line x1={0} x2={W} y1={yOf(h.nasa_mean_mm)} y2={yOf(h.nasa_mean_mm)} className="rh-mean" />
          <text x={W - 4} y={yOf(h.nasa_mean_mm) - 5} className="rh-mean-t" textAnchor="end">usual {f.rain(h.nasa_mean_mm)}</text></g>}
        {ys.map((y, i) => {
          const part = y.nasa_days < 360
          return (
            <g key={y.year} onMouseEnter={() => setHover(y.year)} className={`rh-yr ${sel.year === y.year ? 'sel' : ''}`}>
              <rect x={i * bw} y={0} width={bw} height={H} className="rh-hit" />
              <rect x={i * bw + bw * 0.12} y={yOf(y.nasa_mm)} width={bw * (y.station_mm ? 0.42 : 0.76)} height={H - yOf(y.nasa_mm)}
                className={`rh-bar nasa ${part ? 'part' : ''} ${y.year === h.wettest ? 'wet' : ''} ${y.year === h.driest ? 'dry' : ''}`}
                style={{ animationDelay: `${i * 18}ms` }} />
              {y.station_mm !== null && <rect x={i * bw + bw * 0.54} y={yOf(y.station_mm)} width={bw * 0.36} height={H - yOf(y.station_mm)}
                className="rh-bar station" style={{ animationDelay: `${i * 18 + 200}ms` }} />}
              {(i % 5 === 0 || i === ys.length - 1) && <text x={i === ys.length - 1 ? i * bw + bw : i * bw + bw / 2} y={H + 16} textAnchor={i === ys.length - 1 ? 'end' : 'middle'} className="rh-x">{y.year}</text>}
            </g>
          )
        })}
      </svg>
      <div className="rh-read">
        <b>{sel.year}</b>
        <span className="rh-dot nasa" />NASA {f.rain(sel.nasa_mm)}{sel.nasa_days < 360 ? ` (${sel.nasa_days} days so far)` : ''}
        {sel.station_mm !== null && <><span className="rh-dot station" />Your station {f.rain(sel.station_mm)} ({sel.station_days} days)</>}
      </div>
      {on.length > 0 && (
        <div className="rh-onset">
          <p className="eyebrow">When the rains began · first 5 days with 25 mm after 1 {h.south ? 'October' : 'April'}</p>
          <svg viewBox="0 0 900 46" className="rh-on-svg">
            {(h.south ? [274, 305, 335, 1, 32] : [91, 121, 152, 182, 213]).map((d) => <g key={d}><line x1={into(d) / 153 * 880 + 10} x2={into(d) / 153 * 880 + 10} y1={6} y2={34} className="rh-grid" />
              <text x={into(d) / 153 * 880 + 10} y={44} className="rh-x" textAnchor="middle">{doyLabel(d)}</text></g>)}
            {on.map((o, i) => <circle key={o.year} cx={into(o.doy) / 153 * 880 + 10} cy={20} r={o.year === hover ? 7 : 4.5}
              className={`rh-on ${o.from}`} style={{ animationDelay: `${i * 25}ms` }} onMouseEnter={() => setHover(o.year)}><title>{o.year}: {o.on}</title></circle>)}
          </svg>
        </div>
      )}
      <p className="hint rh-note"><span className="rh-dot nasa" />Blue: NASA POWER, an estimate for a ~50 km square from satellites and models, not the farm's gauge; it can be well off in a given month. <span className="rh-dot station" />Green: your station, which always wins where it measured. {h.source}.</p>
    </section>
  )
}
