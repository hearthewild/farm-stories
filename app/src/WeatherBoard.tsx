import { useState, type ReactNode } from 'react'
import { getUnits, useUnits } from './lib/units'
// Display units (Settings): the board's numbers are metric underneath.
const tv = (c: number) => getUnits().temp === 'F' ? c * 9 / 5 + 32 : c
const rv = (mm: number) => getUnits().rain === 'in' ? mm / 25.4 : mm
const ru = () => getUnits().rain === 'in' ? 'in' : 'mm'
const rd = (mm = 0) => getUnits().rain === 'in' ? (mm > 250 ? 0 : 1) : mm >= 10 ? 0 : 1
const wv = (kmh: number) => getUnits().wind === 'mph' ? `${Math.round(kmh / 1.609)} mph` : getUnits().wind === 'ms' ? `${(kmh / 3.6).toFixed(1)} m/s` : `${kmh} km/h`
import type { WxBoard, WxDay, WxHour, WxAdvice, WxFcDay } from './types'

/** The farm's weather, drawn natively (ported from Hear The Wild's weather board): now, wind, humidity and rain today,
 *  the week's forecast with what to do about it, the next 24 hours, and this year's temperature and rain against the
 *  usual. Tiles that come from a forecaster say so and can open its own page. */

const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const dShort = (d: string) => `${+d.slice(8)} ${MON[+d.slice(5, 7) - 1]}`
const mOf = (d: string) => +d.slice(5, 7) - 1
const kmh = (ms: number) => Math.round(ms * 3.6)
const COMPASS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']
const compass = (deg: number) => COMPASS[Math.round(((deg % 360) + 360) % 360 / 22.5) % 16]
const windWord = (k: number) => (k < 1 ? 'Calm' : k < 6 ? 'Light air' : k < 12 ? 'Light breeze' : k < 20 ? 'Gentle breeze' : k < 29 ? 'Moderate breeze' : k < 39 ? 'Fresh breeze' : 'Strong wind')
const SKY: Record<string, string> = { clearsky: 'Clear', fair: 'Fair', partlycloudy: 'Partly cloudy', cloudy: 'Cloudy', fog: 'Fog', rain: 'Rain', lightrain: 'Light rain', heavyrain: 'Heavy rain', rainshowers: 'Showers', lightrainshowers: 'Light showers', heavyrainshowers: 'Heavy showers', rainandthunder: 'Rain and thunder', heavyrainandthunder: 'Storms' }
const skyName = (s?: string | null) => (s ? SKY[s.replace(/_(day|night|polartwilight)$/, '')] ?? null : null)
const DAY = (d: string, today: string) => d === today ? 'Today' : new Date(d + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short' })

export function WeatherIcon({ symbol, size = 64 }: { symbol?: string | null; size?: number }) {
  const s = (symbol ?? '').replace(/_(day|night|polartwilight)$/, '')
  const night = /_night$/.test(symbol ?? '')
  const sun = night
    ? <path d="M40 22a14 14 0 1 0 12 20 12 12 0 0 1-12-20z" fill="#fde68a" />
    : <g><circle cx="38" cy="30" r="12" fill="#fbbf24" />{[0, 45, 90, 135, 180, 225, 270, 315].map((a) => <line key={a} x1="38" y1="30" x2={38 + 20 * Math.cos(a * Math.PI / 180)} y2={30 + 20 * Math.sin(a * Math.PI / 180)} stroke="#fbbf24" strokeWidth="3" strokeLinecap="round" strokeDasharray="0 14 6" />)}</g>
  const cloud = (fill = '#e2e8f0') => <path d="M20 54a12 12 0 0 1 2-24 16 16 0 0 1 30-4 12 12 0 0 1 8 28z" fill={fill} />
  const rain = (n: number) => [0, 1, 2].slice(0, n).map((i) => <line key={i} x1={28 + i * 12} y1="58" x2={24 + i * 12} y2="68" stroke="#38bdf8" strokeWidth="3" strokeLinecap="round" />)
  let body
  if (s.startsWith('clearsky') || s === 'fair') body = <>{sun}{s === 'fair' && <g transform="translate(14 14) scale(.7)">{cloud()}</g>}</>
  else if (s === 'partlycloudy') body = <>{sun}<g transform="translate(6 8)">{cloud()}</g></>
  else if (s === 'fog') body = <>{cloud('#cbd5e1')}{[58, 64, 70].map((y) => <line key={y} x1="14" x2="60" y1={y} y2={y} stroke="#94a3b8" strokeWidth="3" strokeLinecap="round" />)}</>
  else if (s.includes('thunder')) body = <>{cloud('#94a3b8')}<path d="M40 54 L32 66 H40 L36 76 L48 62 H40 L44 54Z" fill="#facc15" />{rain(1)}</>
  else if (s.includes('rain') || s.includes('sleet') || s.includes('snow')) body = <>{cloud('#cbd5e1')}{rain(s.includes('heavy') ? 3 : s.includes('light') ? 1 : 2)}</>
  else body = cloud()
  return <svg width={size} height={size} viewBox="0 0 76 76" aria-hidden="true">{body}</svg>
}

/** A tile; when it has a source page, a small link opens it (the tile itself stays put). */
function Tile({ cls = '', from, href, children }: { cls?: string; from?: string; href?: string | null; children: ReactNode }) {
  return (
    <section className={`wb-tile ${cls}`}>
      {children}
      {from && (href ? <a className="wb-go" href={href} target="_blank" rel="noopener noreferrer">{from} <i>↗</i></a> : <span className="wb-go">{from}</span>)}
    </section>
  )
}

function Spark({ hours }: { hours: WxHour[] }) {
  const ts = hours.map((h) => h.t ?? 0), lo = Math.min(...ts), hi = Math.max(...ts, lo + 1)
  const W = 200, H = 54, x = (i: number) => (i / (ts.length - 1)) * W, y = (v: number) => 6 + (H - 12) * (1 - (v - lo) / (hi - lo))
  const d = ts.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(' ')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="wb-spark" role="img" aria-label="Temperature over the next 24 hours">
      <defs><linearGradient id="wb-sp" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f2a93b" stopOpacity=".5" /><stop offset="1" stopColor="#f2a93b" stopOpacity="0" /></linearGradient></defs>
      <path d={`${d} L${W} ${H} L0 ${H}Z`} fill="url(#wb-sp)" /><path d={d} fill="none" stroke="#e09a2a" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" className="wb-draw" />
    </svg>
  )
}

function Compass({ from, speed }: { from: number | null; speed: number }) {
  const to = from == null ? 0 : (from + 180) % 360
  const len = 14 + Math.min(1, speed / 30) * 14
  return (
    <svg viewBox="0 0 140 140" className="wb-compass" role="img" aria-label={from == null ? `Wind ${wv(speed)}` : `Wind ${wv(speed)} from the ${compass(from)}`}>
      <circle cx="70" cy="70" r="58" className="wb-dial" strokeWidth="3" />
      <circle cx="70" cy="70" r="44" fill="none" stroke="#c9dde8" strokeOpacity=".6" strokeWidth="1.5" strokeDasharray="2 5" />
      {Array.from({ length: 16 }, (_, i) => <line key={i} x1="70" x2="70" y1="14" y2={i % 4 ? 18 : 22} stroke="#8aa4b3" strokeWidth={i % 4 ? 1.2 : 2} transform={`rotate(${i * 22.5} 70 70)`} />)}
      {([['N', 70, 36], ['E', 106, 74], ['S', 70, 112], ['W', 34, 74]] as const).map(([l, x, y]) => <text key={l} x={x} y={y} textAnchor="middle" fontSize="13" fontWeight="700" fill={l === 'N' ? '#c4552b' : 'currentColor'} opacity={l === 'N' ? 1 : .6}>{l}</text>)}
      {from != null && (
        <g transform={`rotate(${to} 70 70)`} className="wb-arrow">
          <path d={`M70 ${70 - 24 - len} L80 ${70 - 24 - len + 18} L72 ${70 - 24 - len + 15} V${70 + 22} H68 V${70 - 24 - len + 15} L60 ${70 - 24 - len + 18}Z`} fill="#2878b5" />
        </g>
      )}
      <circle cx="70" cy="70" r="6" fill="#14281c" /><circle cx="70" cy="70" r="2.5" fill="#fff" />
      <rect x="44" y="84" width="52" height="18" rx="9" fill="#fff" fillOpacity=".92" /><text x="70" y="97" textAnchor="middle" fontSize="12.5" fontWeight="700" fill="#14281c">{wv(speed)}</text>
    </svg>
  )
}

function Drop({ pct }: { pct: number }) {
  const y = 112 - 94 * Math.min(1, pct / 100)
  const D = 'M60 8 C60 8 20 52 20 82 a40 40 0 0 0 80 0 C100 52 60 8 60 8Z'
  const wave = (() => { let d = 'M0 6'; for (let x = 0; x <= 160; x += 20) d += ` Q${x + 5} 0 ${x + 10} 6 T${x + 20} 6`; return d + ' V120 H0 Z' })()
  return (
    <svg viewBox="0 0 120 124" className="wb-drop" role="img" aria-label={`Humidity ${pct}%`}>
      <defs><clipPath id="wb-dclip"><path d={D} /></clipPath>
        <linearGradient id="wb-dw" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#38bdf8" /><stop offset="1" stopColor="#0369a1" /></linearGradient></defs>
      <path d={D} className="wb-dial" strokeWidth="3" />
      <g clipPath="url(#wb-dclip)"><g style={{ transform: `translateY(${y}px)`, transition: 'transform 1.2s cubic-bezier(.2,.8,.2,1)' }}>
        <rect x="0" y="4" width="120" height="130" fill="url(#wb-dw)" /><g className="gauge-wave"><path d={wave} transform="translate(-20,-6)" fill="#38bdf8" /></g></g></g>
      <path d={D} fill="none" stroke="#9cc3d8" strokeWidth="3" />
      <text x="60" y="86" textAnchor="middle" fontSize="26" fontWeight="700" fill="#fff" stroke="#0369a1" strokeWidth=".6" paintOrder="stroke">{pct}%</text>
    </svg>
  )
}

function WetTile({ hum, r, from }: { hum: number | null; r: WxBoard['rain_today']; from: string }) {
  const hrs = r?.hours ? r.hours.slice(0, (r.until_hour ?? 23) + 1) : null
  const max = Math.max(0.5, ...(hrs ?? [0]))
  const word = !r ? '' : r.mm < 0.2 ? 'Dry so far' : r.mm < 2.5 ? 'A light shower' : r.mm < 15 ? 'A good rain' : r.mm < 65 ? 'Heavy rain' : 'Very heavy rain'
  return (
    <Tile cls="wb-wet" from={from}>
      <div className="tile-title">Humidity and rain today</div>
      <div className="wb-wetrow">
        {hum != null && <div className="wb-wethalf"><Drop pct={hum} /><div className="wb-sub"><b>{hum < 40 ? 'Dry air' : hum < 65 ? 'Comfortable' : hum < 85 ? 'Humid' : 'Very damp'}</b></div></div>}
        {r && <div className="wb-wethalf"><div className="wb-temp" style={{ fontSize: '2.125rem' }}>{rv(r.mm).toFixed(rd())}<small style={{ fontSize: '1.0313rem' }}> {ru()}</small></div><div className="wb-sub"><b>{word}</b> since midnight</div></div>}
      </div>
      {hrs && (
        <svg viewBox="0 0 240 34" className="wb-rtbars" role="img" aria-label={`Rain by hour since midnight, ${rv(r!.mm).toFixed(rd())} ${ru()} in all`}>
          {hrs.map((v, i) => <rect key={i} x={i * 10 + 1} y={30 - (v / max) * 28} width="8" height={Math.max(1, (v / max) * 28)} rx="2" fill={v > 0 ? '#38bdf8' : 'var(--line)'} />)}
        </svg>
      )}
      <div className="wb-sub" style={{ fontSize: '.8438rem' }}>{hum != null && hum >= 85 ? 'Fungus and mildew thrive: check leaves. ' : ''}{r ? (r.measured ? 'Rain measured by your weather station.' : 'Rain estimated from the forecast; no rain gauge connected.') : ''}</div>
    </Tile>
  )
}

function Next24({ hours, total, from, href }: { hours: WxHour[]; total: number; from: string; href?: string | null }) {
  const blocks = Array.from({ length: 8 }, (_, i) => hours.slice(i * 3, i * 3 + 3)).filter((b) => b.length)
  const rows = blocks.map((b) => {
    const mid = b[Math.min(1, b.length - 1)]
    const mm = b.reduce((n, h) => n + (h.rain_mm ?? 0), 0)
    const ts = b.map((h) => h.t).filter((x): x is number => x != null)
    const hr = new Date(b[0].time).toLocaleTimeString('en-GB', { hour: 'numeric', hour12: true }).replace(' ', '').toLowerCase()
    return { hr, sym: mid.symbol, mm, t: ts.length ? ts.reduce((a, c) => a + c, 0) / ts.length : null }
  })
  const max = Math.max(1, ...rows.map((r) => r.mm))
  return (
    <Tile cls="wb-next" from={from} href={href}>
      <div className="wb-head"><div className="tile-title">Next 24 hours</div><div className="wb-total">{rv(total).toFixed(rd())}<small> {ru()}</small></div></div>
      <div className="wb-hours">
        {rows.map((r, i) => (
          <div key={i} className="wb-hr">
            <span className="wb-hrl">{r.hr}</span>
            <WeatherIcon symbol={r.sym} size={42} />
            <span className="wb-hrt">{r.t != null ? `${Math.round(tv(r.t))}°` : ''}</span>
            <span className="wb-hbar"><i style={{ height: `${Math.max(r.mm ? 10 : 0, (r.mm / max) * 100)}%` }} /></span>
            <span className="wb-hrm">{r.mm < 0.05 ? 'dry' : `${rv(r.mm).toFixed(rd())} ${ru()}`}</span>
          </div>
        ))}
      </div>
    </Tile>
  )
}

/** The week ahead: one column a day, the day's icon, high and low on a shared scale, and rain. */
function Week({ days, today, from, href }: { days: WxFcDay[]; today: string; from: string; href?: string | null }) {
  const ds = days.filter((d) => d.date >= today).slice(0, 8)
  if (!ds.length) return null
  const lo = Math.min(...ds.map((d) => d.t_min)), hi = Math.max(...ds.map((d) => d.t_max), lo + 1)
  const maxR = Math.max(5, ...ds.map((d) => d.rain_mm))
  const pos = (v: number) => ((v - lo) / (hi - lo)) * 100
  const total = ds.reduce((n, d) => n + d.rain_mm, 0)
  return (
    <Tile cls="wb-week" from={from} href={href}>
      <div className="wb-head"><div className="tile-title">The week ahead</div><span className={`wb-chip ${total >= 10 ? 'wet' : total < 1 ? 'dry' : 'same'}`}>{total < 1 ? 'Dry all week' : `${rv(total).toFixed(rd(total))} ${ru()} of rain`}</span></div>
      <div className="wk-days">
        {ds.map((d) => (
          <div key={d.date} className={`wk-day ${d.date === today ? 'today' : ''}`}>
            <span className="wk-name">{DAY(d.date, today)}</span>
            <WeatherIcon symbol={d.symbol} size={46} />
            <span className="wk-hi">{Math.round(tv(d.t_max))}°</span>
            <span className="wk-range"><i style={{ bottom: `${pos(d.t_min)}%`, top: `${100 - pos(d.t_max)}%` }} /></span>
            <span className="wk-lo">{Math.round(tv(d.t_min))}°</span>
            <span className="wk-rain"><i style={{ height: `${Math.min(100, (d.rain_mm / maxR) * 100)}%` }} /></span>
            <span className="wk-mm">{d.rain_mm < 0.5 ? '–' : `${rv(d.rain_mm).toFixed(rd(d.rain_mm))} ${ru()}`}</span>
            {d.wind_max_kmh >= 30 && <span className="wk-wind" title="Strongest gust">💨 {wv(d.wind_max_kmh)}</span>}
          </div>
        ))}
      </div>
    </Tile>
  )
}

const TONE_ICON: Record<WxAdvice['tone'], string> = { rain: '🌧', dry: '☀️', heat: '🌡', wind: '💨', damp: '🍄', good: '🌿' }

function Advice({ items }: { items: WxAdvice[] }) {
  if (!items.length) return null
  return (
    <section className="wb-tile wb-advice">
      <div className="tile-title">What to do this week</div>
      <ul>
        {items.map((a, i) => (
          <li key={i} className={`adv-${a.tone}`}>
            <span className="adv-ic" aria-hidden>{TONE_ICON[a.tone]}</span>
            <div><p className="adv-what"><b>{a.what}</b></p><p className="adv-do">{a.do}</p></div>
            <span className="adv-when">{a.when}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function usualT(normal: number[], date: string) {
  const m = mOf(date), d = +date.slice(8), dim = new Date(+date.slice(0, 4), m + 1, 0).getDate()
  const f = (d - 15) / dim, k = f >= 0 ? (m + 1) % 12 : (m + 11) % 12
  return normal[m] + (normal[k] - normal[m]) * Math.abs(f)
}

function TempChart({ b }: { b: WxBoard }) {
  const days = b.days.filter((d) => d.t_mean != null && d.t_max != null && d.t_min != null)
  const n = b.normal
  if (days.length < 3 || !n) return <section className="wb-tile wb-temp-c"><div className="tile-title">Temperature</div><p className="hint">{days.length < 3 ? 'Not enough days recorded yet.' : 'The usual weather for your area could not be read just now.'}</p></section>
  const W = 640, H = 230, L = 36, R = 14, T = 16, B = 28
  const lo = Math.floor(Math.min(...days.map((d) => d.t_min!)) - 1), hi = Math.ceil(Math.max(...days.map((d) => d.t_max!)) + 1)
  const x = (i: number) => L + (i / (days.length - 1)) * (W - L - R), y = (v: number) => T + (H - T - B) * (1 - (v - lo) / (hi - lo))
  const mean = days.map((d, i) => [x(i), y(d.t_mean!)] as const), usual = days.map((d, i) => [x(i), y(usualT(n.t_mean, d.date))] as const)
  const P = (pts: readonly (readonly [number, number])[]) => pts.map(([a, c], i) => `${i ? 'L' : 'M'}${a.toFixed(1)} ${c.toFixed(1)}`).join(' ')
  const band = `${days.map((d, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(d.t_max!).toFixed(1)}`).join(' ')} ${days.slice().reverse().map((d, i) => `L${x(days.length - 1 - i).toFixed(1)} ${y(d.t_min!).toFixed(1)}`).join(' ')}Z`
  const avg = days.reduce((a, d) => a + d.t_mean!, 0) / days.length
  const avgU = days.reduce((a, d) => a + usualT(n.t_mean, d.date), 0) / days.length, diff = avg - avgU
  const hot = days.reduce((a, d) => (d.t_max! > a.t_max! ? d : a)), cold = days.reduce((a, d) => (d.t_min! < a.t_min! ? d : a))
  const hotI = days.indexOf(hot), coldI = days.indexOf(cold)
  const ticks = [0, 1, 2, 3].map((k) => lo + ((hi - lo) * k) / 3)
  const labels = [0, .25, .5, .75, 1].map((f) => Math.round(f * (days.length - 1)))
  return (
    <section className="wb-tile wb-temp-c">
      <div className="wb-head"><div className="tile-title">Temperature this year</div>
        <span className={`wb-chip ${diff > 0.7 ? 'hot' : diff < -0.7 ? 'cool' : 'same'}`}>{Math.abs(diff) < 0.7 ? 'About as warm as usual' : `${(Math.abs(diff) * (getUnits().temp === 'F' ? 1.8 : 1)).toFixed(1)}° ${diff > 0 ? 'warmer' : 'cooler'} than usual`}</span></div>
      <svg viewBox={`0 0 ${W} ${H}`} className="wb-chart" role="img" aria-label={`Daily temperature against the usual. Average ${tv(avg).toFixed(1)} degrees, usual ${tv(avgU).toFixed(1)}.`}>
        <defs>
          <linearGradient id="tb-band" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f2a93b" stopOpacity=".42" /><stop offset="1" stopColor="#7fb8d6" stopOpacity=".38" /></linearGradient>
          <linearGradient id="tb-line" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#c4552b" /><stop offset="1" stopColor="#e09a2a" /></linearGradient>
        </defs>
        {ticks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--line)" /><text x={L - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--faint)">{Math.round(tv(v))}°</text></g>)}
        <path d={band} fill="url(#tb-band)" />
        <path d={P(usual)} fill="none" stroke="#2878b5" strokeWidth="2.5" strokeDasharray="6 5" strokeLinecap="round" />
        <path d={P(mean)} fill="none" stroke="url(#tb-line)" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round" className="wb-draw" />
        <g><circle cx={x(hotI)} cy={y(hot.t_max!)} r="6" fill="#c4552b" stroke="#fff" strokeWidth="2" /><text x={Math.min(W - 70, Math.max(L + 6, x(hotI) - 24))} y={y(hot.t_max!) - 10} fontSize="12" fontWeight="700" fill="#c4552b">Hottest {Math.round(tv(hot.t_max!))}°, {dShort(hot.date)}</text></g>
        <g><circle cx={x(coldI)} cy={y(cold.t_min!)} r="6" fill="#2878b5" stroke="#fff" strokeWidth="2" /><text x={Math.min(W - 78, Math.max(L + 6, x(coldI) - 24))} y={y(cold.t_min!) + 20} fontSize="12" fontWeight="700" fill="#2878b5">Coolest {Math.round(tv(cold.t_min!))}°, {dShort(cold.date)}</text></g>
        {labels.map((i) => <text key={i} x={x(i)} y={H - 8} textAnchor={i === 0 ? 'start' : i === days.length - 1 ? 'end' : 'middle'} fontSize="11.5" fill="var(--faint)">{dShort(days[i].date)}</text>)}
      </svg>
      <div className="wb-legend"><span><i className="a" />Daily average</span><span><i className="b" />Day's low to high</span><span><i className="c" />Usual for the date</span></div>
      <span className="wb-go">{b.station_days ? `${b.station_days} days from your station; usual from NASA POWER` : 'NASA POWER'}</span>
    </section>
  )
}

function RainCompare({ b }: { b: WxBoard }) {
  const [mode, setMode] = useState<'run' | 'month'>('run')
  const days = b.days.filter((d) => d.rain_mm != null)
  const n = b.normal
  if (days.length < 3 || !n) return null
  const usual = (d: WxDay) => n.rain_mm_per_day[mOf(d.date)]
  let a = 0, c = 0
  const run = days.map((d) => ({ date: d.date, mine: (a += d.rain_mm!), avg: (c += usual(d)) }))
  const mine = a, avg = c, ratio = avg > 0.5 ? mine / avg : null
  const word = ratio == null ? '' : ratio > 1.25 ? 'Wetter than usual' : ratio < 0.75 ? 'Drier than usual' : 'About the usual rain'
  const tone = ratio == null ? 'same' : ratio > 1.25 ? 'wet' : ratio < 0.75 ? 'dry' : 'same'
  const months: { m: number; mine: number; avg: number; n: number }[] = []
  days.forEach((d) => { const m = mOf(d.date); let r = months.find((x) => x.m === m); if (!r) { r = { m, mine: 0, avg: 0, n: 0 }; months.push(r) } r.mine += d.rain_mm!; r.avg += usual(d); r.n++ })
  const W = 1180, H = 250, L = 46, R = 16, T = 18, B = 30
  const top = Math.max(10, ...(mode === 'run' ? run.flatMap((r) => [r.mine, r.avg]) : months.flatMap((r) => [r.mine, r.avg]))) * 1.12
  const y = (v: number) => T + (H - T - B) * (1 - v / top)
  const ticks = [0, .25, .5, .75, 1].map((f) => top * f)
  const x = (i: number) => L + (i / (run.length - 1)) * (W - L - R)
  const line = (k: 'mine' | 'avg') => run.map((r, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(r[k]).toFixed(1)}`).join(' ')
  const slot = (W - L - R) / months.length
  const first = days[0].date, last = days[days.length - 1].date
  const lab = [0, .25, .5, .75, 1].map((f) => Math.round(f * (run.length - 1)))
  return (
    <section className="wb-tile wb-rain">
      <div className="wb-head">
        <div><div className="tile-title">Rain so far, this year against the usual</div>
          <div className="wb-rainnums"><span><b>{rv(mine).toFixed(rd(mine))}</b> {ru()} fell</span><span className="wb-sep">vs</span><span><b>{rv(avg).toFixed(rd(avg))}</b> {ru()} usual</span>{word && <span className={`wb-chip ${tone}`}>{word}{ratio != null && ` · ${Math.round(ratio * 100)}% of usual`}</span>}</div></div>
        <span className="seg" role="group" aria-label="Chart style">
          <button type="button" className={mode === 'run' ? 'on' : ''} aria-pressed={mode === 'run'} onClick={() => setMode('run')}>Running total</button>
          <button type="button" className={mode === 'month' ? 'on' : ''} aria-pressed={mode === 'month'} onClick={() => setMode('month')}>Month by month</button>
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="wb-chart wide" role="img" aria-label={`Rain from ${dShort(first)} to ${dShort(last)}: ${rv(mine).toFixed(rd(mine))} ${ru()} against ${rv(avg).toFixed(rd(avg))} usual.`}>
        <defs><linearGradient id="rc-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#38a3d8" stopOpacity=".55" /><stop offset="1" stopColor="#38a3d8" stopOpacity=".04" /></linearGradient></defs>
        {ticks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--line)" /><text x={L - 7} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--faint)">{rv(v).toFixed(getUnits().rain === 'in' && top < 250 ? 1 : 0)}</text></g>)}
        {mode === 'run' ? <>
          <path d={`${line('mine')} L${x(run.length - 1)} ${y(0)} L${x(0)} ${y(0)}Z`} fill="url(#rc-fill)" />
          <path d={line('avg')} fill="none" stroke="#e09a2a" strokeWidth="3" strokeDasharray="7 6" strokeLinecap="round" />
          <path d={line('mine')} fill="none" stroke="#1f7fb8" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" className="wb-draw" />
          <circle cx={x(run.length - 1)} cy={y(mine)} r="6" fill="#fff" stroke="#1f7fb8" strokeWidth="3.5" /><circle cx={x(run.length - 1)} cy={y(avg)} r="5" fill="#fff" stroke="#e09a2a" strokeWidth="3" />
          {lab.map((i) => <text key={i} x={x(i)} y={H - 8} textAnchor={i === 0 ? 'start' : i === run.length - 1 ? 'end' : 'middle'} fontSize="11.5" fill="var(--faint)">{dShort(run[i].date)}</text>)}
        </> : months.map((r, i) => {
          const bw = Math.min(54, slot * .32), cx = L + slot * (i + .5)
          return (
            <g key={r.m}>
              <rect x={cx - bw - 3} y={y(r.mine)} width={bw} height={y(0) - y(r.mine)} rx="6" fill="#1f7fb8"><title>{`${MON[r.m]}: ${rv(r.mine).toFixed(rd(r.mine))} ${ru()}`}</title></rect>
              <rect x={cx + 3} y={y(r.avg)} width={bw} height={y(0) - y(r.avg)} rx="6" fill="#e9b765"><title>{`${MON[r.m]} usual: ${rv(r.avg).toFixed(rd(r.avg))} ${ru()}`}</title></rect>
              <text x={cx - bw / 2 - 3} y={y(r.mine) - 6} textAnchor="middle" fontSize="12" fontWeight="700" fill="#1f7fb8">{getUnits().rain === 'in' ? rv(r.mine).toFixed(rd(r.mine)) : Math.round(r.mine)}</text>
              <text x={cx + bw / 2 + 3} y={y(r.avg) - 6} textAnchor="middle" fontSize="12" fontWeight="700" fill="#b9700b">{getUnits().rain === 'in' ? rv(r.avg).toFixed(rd(r.avg)) : Math.round(r.avg)}</text>
              <text x={cx} y={H - 8} textAnchor="middle" fontSize="12.5" fill="var(--muted)">{MON[r.m]}{r.n < 26 ? ` (${r.n} days)` : ''}</text>
            </g>
          )
        })}
      </svg>
      <div className="wb-legend"><span><i className="d" />This year</span><span><i className="e" />Usual for the same days</span><span className="faint">{dShort(first)} to {dShort(last)} · {days.length} days recorded</span></div>
    </section>
  )
}

export function WeatherBoard({ b }: { b: WxBoard }) {
  useUnits()          // re-draw when the units change
  const now = b.now
  const fc = b.forecast
  const fcFrom = fc ? `Forecast: ${fc.name}` : 'Forecast'
  const nowFrom = now?.provider === 'station' ? `Your station${b.station_name ? ` · ${b.station_name}` : ''}` : fcFrom
  const wind = now?.wind_ms != null ? kmh(now.wind_ms) : null
  const hum = now?.humidity != null ? Math.round(now.humidity) : null
  const hours = b.hours
  const hiLo = hours.length ? [Math.max(...hours.map((h) => h.t ?? -99)), Math.min(...hours.map((h) => h.t ?? 99))] : null
  return (
    <div className="wb">
      <div className="wb-row r1">
        {now?.t != null && (
          <Tile cls="wb-sky" from={nowFrom}>
            <div className="tile-title">Right now</div>
            <div className="wb-now"><WeatherIcon symbol={now.symbol ?? 'partlycloudy_day'} size={72} />
              <div><div className="wb-temp">{Math.round(tv(now.t))}°</div><div className="wb-sub">{skyName(now.symbol) ?? ''}{now.feels != null && Math.abs(now.feels - now.t) >= 1 ? ` · feels ${Math.round(tv(now.feels))}°` : ''}</div></div></div>
            {now.today?.t_min != null && now.today.t_max != null ? <div className="wb-sub">Today so far: {Math.round(tv(now.today.t_min))}° to {Math.round(tv(now.today.t_max))}°</div>
              : hiLo && <div className="wb-sub">Next 24 hours: {Math.round(tv(hiLo[1]))}° to {Math.round(tv(hiLo[0]))}°</div>}
            {hours.length > 3 && <Spark hours={hours} />}
            {now.pressure_hpa != null && <div className="wb-sub" style={{ fontSize: '.8438rem' }}>Pressure {Math.round(now.pressure_hpa)} hPa{now.trend_hpa != null ? `, ${now.trend_hpa > 0.5 ? 'rising' : now.trend_hpa < -0.5 ? 'falling' : 'steady'}` : ''}{now.sunrise && now.sunset ? ` · sun ${now.sunrise.slice(0, 5)} to ${now.sunset.slice(0, 5)}` : ''}</div>}
          </Tile>
        )}
        {wind != null && (
          <Tile cls="wb-windt" from={nowFrom}>
            <div className="tile-title">Wind</div>
            <Compass from={now?.wind_from ?? null} speed={wind} />
            <div className="wb-sub"><b>{windWord(wind)}</b>{now?.wind_from != null && <> from the {compass(now.wind_from)}</>}{now?.gust_ms != null && now.gust_ms * 3.6 > wind + 3 ? `, gusts ${wv(kmh(now.gust_ms))}` : ''}</div>
          </Tile>
        )}
        {(hum != null || b.rain_today) && <WetTile hum={hum} r={b.rain_today} from={b.rain_today?.measured ? 'Your station' : fcFrom} />}
      </div>
      <div className="wb-row r2">
        {fc?.days && <Week days={fc.days} today={b.today} from={fcFrom} href={fc.link} />}
        <Advice items={b.advice} />
      </div>
      <div className="wb-row r2">
        {hours.length > 0 && <Next24 hours={hours} total={b.rain_next_24h_mm} from={fcFrom} href={fc?.link} />}
        <TempChart b={b} />
      </div>
      <RainCompare b={b} />
    </div>
  )
}
