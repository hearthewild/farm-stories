// The weather card, ported from Hear The Wild (web/frontend/src/components/FarmStation.tsx) so both look and read
// the same. Data: GET /farm/weather from the engine (engine/farmstories/weather.py): the farm's station when it has
// the last 30 days, otherwise the area's NASA POWER days and MET Norway's current conditions, said to be so.
// No humid-hours tile: the station's hourly records are not copied into the farm file.
import { useEffect, useState, type ReactNode } from 'react'
import { getWeather, type Settings } from './farm'
import { fmt, inUnits, useUnits } from './lib/units'
import type { FarmWeather } from './types'

const r0 = (v: number | null | undefined) => (v == null ? '–' : Math.round(v).toLocaleString('en-IN'))
const r1 = (v: number | null | undefined) => (v == null ? '–' : (Math.round(v * 10) / 10).toLocaleString('en-IN'))
const clamp = (v: number, a = 0, b = 1) => Math.min(b, Math.max(a, v))

/** Colours that carry meaning (8 Dec 2026: "colour-code the numbers"). Each tile's number and picture
 *  take one tone from what the number means for the farm, the same words as the tile's text. */
type Tone = 'cold' | 'cool' | 'mild' | 'warm' | 'hot' | 'good' | 'watch' | 'bad' | 'rain' | 'none'
const tempTone = (t: number | null | undefined): Tone => (t == null ? 'mild' : t < 12 ? 'cold' : t < 20 ? 'cool' : t < 28 ? 'mild' : t < 34 ? 'warm' : 'hot')
const TONE: Record<Tone, string> = {
  cold: '#2f6fb3', cool: '#2f8f9d', mild: '#3c8a4e', warm: '#d08a1e', hot: '#c4452b',
  good: '#2e7d4f', watch: '#c47a12', bad: '#b8401f', rain: '#2f78b7', none: '#8b8579',
}

/** Farm numbers from the farm's own weather station (web/app/station.py). Without one, "Weather here": the same
 *  numbers from the area's NASA POWER days and MET Norway's current conditions, and it says so.
 *  Shows nothing when neither is available. Everything here is measured data or a standard formula, never a
 *  diagnosis: the wording says "check", not "you have". Each tile has a small picture of its number:
 *  a thermometer, a sprayer, a rain gauge, wet-spell steps, rain in against water out,
 *  and a damp-hours drop. */
export function FarmStation({ settings, live }: { settings: Settings; live: boolean }) {
  const [fw, setFw] = useState<FarmWeather | null>(null)
  useEffect(() => {
    if (!live) return
    getWeather(settings).then(setFw).catch(() => setFw(null))
  }, [settings, live])
  const u = useUnits()
  if (!fw || !fw.source) return null
  const f = fmt(u)
  const deg = (c: number | null | undefined) => (c == null ? '–' : u.temp === 'F' ? r0(c * 9 / 5 + 32) : r1(c))
  const mm = (v: number | null | undefined, exact = false) => (v == null ? '–' : u.rain === 'in' ? f.rain(v) : `${exact ? r1(v) : r0(v)} mm`)
  const now = fw.now, t = fw.today_summary
  const [thisYear, ...earlier] = fw.rain_30d
  const w7 = fw.water_7d, w30 = fw.water_30d
  const spray = now?.spray_ok == null ? null : now.spray_ok
  const area = fw.source === 'area'
  const upTo = fw.data_to ? new Date(`${fw.data_to}T12:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : ''
  const usual = fw.rain_30d_usual_mm
  const rain = thisYear?.rain_mm ?? null
  const rainTone: Tone = rain == null || usual == null ? 'rain' : rain < usual * 0.5 ? 'watch' : 'rain'
  const wet = fw.wet_spell_days
  const wetTone: Tone = wet >= 4 ? 'bad' : wet >= 2 ? 'watch' : 'good'
  const bal = w7?.balance_mm ?? null
  const balTone: Tone = bal == null ? 'none' : bal >= 0 ? 'good' : bal > -15 ? 'watch' : 'bad'
  const balWord = bal == null ? '' : bal >= 0 ? 'More rain than the plants used' : bal > -15 ? 'Drying a little' : 'Drying out: check the soil around the roots'
  return (
    <section className="fcard farm-station">
      <div className="cardhead"><h2 className="serif">{area ? 'Weather here' : 'Your weather station'}</h2>
        <span className="note">{area ? `From weather services for your area, not a station on your farm · days up to ${upTo}`
          : <>Station days up to {upTo} · since {new Date(fw.station_from ?? fw.first_day ?? fw.today).toLocaleDateString('en-IN', { month: 'short', year: 'numeric' })}</>}</span></div>
      <div className="fs-grid">
        <Tile tone={now?.t_c == null ? 'none' : tempTone(now.t_c)} pic={<Thermo t={now?.t_c ?? null} lo={t?.t_min ?? now?.next_24h?.t_min ?? null} hi={t?.t_max ?? now?.next_24h?.t_max ?? null} />}
          lab="Now" num={now?.t_c != null ? `${deg(now.t_c)}°` : '–'}>
          <div className="fs-sub">{now?.rh != null ? <>Humidity <b>{r0(now.rh)}%</b></> : ''}{now?.wind_ms != null ? <> · wind <b>{f.wind(now.wind_ms * 3.6)}</b></> : ''}</div>
          {!area && t && <div className="fs-sub">Today <b style={{ color: TONE[tempTone(t.t_min)] }}>{deg(t.t_min)}°</b> to <b style={{ color: TONE[tempTone(t.t_max)] }}>{deg(t.t_max)}°</b>, rain <b>{mm(t.rain_mm, true)}</b></div>}
          {area && now?.next_24h && <div className="fs-sub">Next 24 h {deg(now.next_24h.t_min)}° to {deg(now.next_24h.t_max)}°{now.rain_next_24h_mm != null ? `, rain ${mm(now.rain_next_24h_mm, true)}` : ''}</div>}
        </Tile>
        <Tile tone={spray === false ? 'watch' : spray ? 'good' : 'none'} cls={spray === false ? 'warn' : spray ? 'good' : ''} pic={<Sprayer ok={spray} />}
          lab="Spraying right now" num={spray == null ? 'No live reading' : spray ? 'Good to spray' : 'Wait'} small>
          {spray === false
            ? <div className="fs-chips">{now!.spray_reasons.map(r => <span key={r}>{inUnits(r, u)}</span>)}</div>
            : <div className="fs-sub">{spray ? 'Calm, dry and not too hot. Check the forecast below before you start.' : 'Needs a live reading from the station to tell.'}</div>}
        </Tile>
        <Tile tone={rainTone} pic={<Gauge mm={rain} usual={usual} />} lab={`Rain, ${area ? `30 days to ${upTo}` : 'last 30 days'}`} num={u.rain === 'in' ? mm(rain) : <>{r0(rain)} <small>mm</small></>}>
          {(earlier.length > 0 || usual != null) && <YearBars now={rain} years={earlier} usual={usual} say={(v) => (u.rain === 'in' ? f.rain(v) : r0(v))} />}
        </Tile>
        <Tile tone={wetTone} cls={wet >= 4 ? 'warn' : ''} pic={<Steps n={wet} />} lab="Wet spell (pepper foot rot)"
          num={<>{wet} <small>{wet === 1 ? 'rain day' : 'rain days'} in a row</small></>}>
          <div className="fs-sub">{wet >= 4 ? 'Soil stays soaked: check drainage around the vines and the base of the stems.' : <>Risk rises after 4 days in a row. <b>{fw.wet_days_14d}</b> rain days in the last 14.</>}</div>
        </Tile>
        <Tile tone={balTone} pic={<InOut rain={w7?.rain_mm ?? null} lost={w7?.et0_mm ?? null} />} lab="Water balance, 7 days"
          num={w7 ? `${bal! > 0 ? '+' : ''}${mm(bal)}` : '–'}>
          <div className="fs-sub">{w7 ? <><b style={{ color: TONE[balTone] }}>{balWord}.</b> Rain <b>{mm(w7.rain_mm)}</b> in, about <b>{mm(w7.et0_mm)}</b> lost{w7.sun_days && w7.et0_temp_mm != null && r0(w7.et0_temp_mm) !== r0(w7.et0_mm) ? ` (${mm(w7.et0_temp_mm)} by temperature alone)` : ''}.</> : 'Needs a week of full days.'}{w30 ? ` 30 days: ${w30.balance_mm > 0 ? '+' : ''}${mm(w30.balance_mm)}${w30.sun_days && w30.et0_temp_mm != null && r0(w30.et0_temp_mm) !== r0(w30.et0_mm) ? ` (${mm(w30.rain_mm - w30.et0_temp_mm)} by temperature alone)` : ''}.` : ''}</div>
        </Tile>
        <Tile tone="mild" pic={<Sun gdd={fw.gdd.value} />} lab={`Growing warmth since ${new Date(fw.gdd.since).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}`} num={<>{r0(fw.gdd.value)} <small>degree-days</small></>}>
          <div className="fs-sub">Warmth above {deg(fw.gdd.base_c)}° added up day by day: crops ripen and pests hatch as it builds.</div>
        </Tile>
      </div>
      <p className="hint" style={{ marginTop: 10 }}>{area
        ? <>Daily rain and temperature: NASA POWER (public domain), which runs a few days behind. Now and the next 24 hours: MET Norway (CC BY 4.0). Both are for the area around your farm, so a shower on your fields can differ. </>
        : <>Measured by your station{fw.filled_days ? `; days before it started or missed by it come from NASA POWER (public domain)` : ''}. {fw.now?.measured ? 'Now: your station. The next 24 hours' : 'Now and the next 24 hours'}: MET Norway (CC BY 4.0), for the area. </>}
        Water lost by evaporation: {fw.et0_how ?? 'estimated from temperature (Hargreaves method)'}. A rain day is {u.rain === 'in' ? f.rain(2.5) : '2.5 mm'} or more.
        {fw.errors.length > 0 && <> Not reached just now: {fw.errors.join('; ')}.</>}</p>
    </section>
  )
}

function Tile({ tone, cls = '', pic, lab, num, small, children }: { tone: Tone; cls?: string; pic: ReactNode; lab: string; num: ReactNode; small?: boolean; children?: ReactNode }) {
  return (
    <div className={`fs-tile ${cls}`} style={{ '--tone': TONE[tone] } as React.CSSProperties}>
      <div className="fs-pic" aria-hidden="true">{pic}</div>
      <div className="fs-body">
        <div className="fs-lab">{lab}</div>
        <div className={`fs-num ${small ? 'small' : ''}`}>{num}</div>
        {children}
      </div>
    </div>
  )
}

/** A thermometer filled to the temperature (0 to 40°), with today's low and high marked on the tube. */
function Thermo({ t, lo, hi }: { t: number | null; lo: number | null; hi: number | null }) {
  const y = (v: number) => 62 - clamp(v / 40) * 52
  const top = t == null ? 62 : y(t)
  return (
    <svg viewBox="0 0 40 84" width="40" height="84">
      <rect x="14" y="6" width="12" height="62" rx="6" fill="#fff" stroke="currentColor" strokeOpacity=".25" strokeWidth="2" />
      <rect x="17" y={top} width="6" height={68 - top} rx="3" fill="var(--tone)" className="fs-fill" />
      <circle cx="20" cy="72" r="9" fill="var(--tone)" stroke="#fff" strokeWidth="2" />
      {[0, 10, 20, 30, 40].map(v => <line key={v} x1="27" x2="31" y1={y(v)} y2={y(v)} stroke="currentColor" strokeOpacity=".35" strokeWidth="1.4" />)}
      {lo != null && <path d={`M8 ${y(lo)} l4 0`} stroke={TONE[tempTone(lo)]} strokeWidth="3" strokeLinecap="round" />}
      {hi != null && <path d={`M8 ${y(hi)} l4 0`} stroke={TONE[tempTone(hi)]} strokeWidth="3" strokeLinecap="round" />}
    </svg>
  )
}

/** A knapsack sprayer's nozzle with a green tick (good to spray) or an amber pause (wait). */
function Sprayer({ ok }: { ok: boolean | null }) {
  return (
    <svg viewBox="0 0 64 64" width="56" height="56">
      <rect x="6" y="18" width="22" height="34" rx="6" fill="var(--tone)" opacity=".18" stroke="var(--tone)" strokeWidth="2.5" />
      <path d="M12 18v-6h10v6" fill="none" stroke="var(--tone)" strokeWidth="2.5" strokeLinejoin="round" />
      <path d="M28 44h10l8-10h6" fill="none" stroke="var(--tone)" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
      {ok !== false && [0, 1, 2].map(i => <circle key={i} cx={56 + (i % 2) * 3} cy={28 + i * 4} r="1.6" fill="var(--tone)" className="fs-mist" style={{ animationDelay: `${i * 0.3}s` }} />)}
      <circle cx="46" cy="52" r="10" fill="var(--tone)" />
      {ok === false ? <path d="M43 47v10M49 47v10" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
        : ok ? <path d="M41 52l4 4 7-8" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
        : <path d="M42 52h8" stroke="#fff" strokeWidth="3" strokeLinecap="round" />}
    </svg>
  )
}

/** A rain gauge (a funnel over a glass tube, as WeeWX skins draw it) filled to this year's rain, with a dashed line at
 *  the usual amount for the area. The tube's scale is the larger of the two, so both always fit. */
function Gauge({ mm, usual }: { mm: number | null; usual: number | null }) {
  const full = Math.max(10, (mm ?? 0) * 1.15, (usual ?? 0) * 1.15)
  const y = (v: number) => 74 - clamp(v / full) * 50
  return (
    <svg viewBox="0 0 48 84" width="44" height="84">
      <path d="M6 6h36l-10 16H16z" fill="#e8f1f8" stroke="currentColor" strokeOpacity=".3" strokeWidth="2" strokeLinejoin="round" />
      <rect x="14" y="22" width="20" height="54" rx="3" fill="#f4f9fd" stroke="currentColor" strokeOpacity=".3" strokeWidth="2" />
      {mm != null && mm > 0 && <rect x="16" y={y(mm)} width="16" height={74 - y(mm)} rx="1.5" fill="var(--tone)" opacity=".85" className="fs-fill" />}
      {[0.25, 0.5, 0.75].map(f => <line key={f} x1="14" x2="19" y1={74 - f * 50} y2={74 - f * 50} stroke="currentColor" strokeOpacity=".3" strokeWidth="1.2" />)}
      {usual != null && <line x1="10" x2="38" y1={y(usual)} y2={y(usual)} stroke="#6b675e" strokeWidth="1.6" strokeDasharray="3 2" />}
      <rect x="18" y="76" width="12" height="5" rx="1.5" fill="currentColor" opacity=".25" />
    </svg>
  )
}

/** Rain in the same 30 days of earlier years, and the area's usual, as short bars beside this year's. */
function YearBars({ now, years, usual, say }: { say: (v: number) => string; now: number | null; years: { year: number; rain_mm: number | null }[]; usual: number | null }) {
  const rows: [string, number | null, boolean][] = [['This year', now, true], ...years.map(y => [String(y.year), y.rain_mm, false] as [string, number | null, boolean]), ...(usual != null ? [['Usual', usual, false] as [string, number | null, boolean]] : [])]
  const max = Math.max(1, ...rows.map(r => r[1] ?? 0))
  return (
    <div className="fs-bars">
      {rows.map(([k, v, me]) => (
        <div key={k} className={me ? 'me' : k === 'Usual' ? 'usual' : ''}>
          <span>{k}</span><i><b style={{ width: `${clamp((v ?? 0) / max) * 100}%` }} /></i><em>{v == null ? '–' : say(v)}</em>
        </div>
      ))}
    </div>
  )
}

/** Wet-spell steps: four drops that fill one per rain day in a row; the fourth (foot-rot risk) turns the row red. */
function Steps({ n }: { n: number }) {
  return (
    <svg viewBox="0 0 64 64" width="56" height="56">
      <path d="M10 26a12 12 0 0 1 22-7a10 10 0 0 1 20 4a8 8 0 0 1-2 15H14a8 8 0 0 1-4-12z" fill="var(--tone)" opacity=".16" stroke="var(--tone)" strokeWidth="2.4" strokeLinejoin="round" />
      {[0, 1, 2, 3].map(i => (
        <path key={i} d={`M${14 + i * 12} 46c3 4 4 6 4 8a4 4 0 0 1-8 0c0-2 1-4 4-8z`} fill={i < n ? 'var(--tone)' : 'none'}
          stroke="var(--tone)" strokeWidth="1.8" opacity={i < n ? 1 : 0.45} />
      ))}
    </svg>
  )
}

/** Water in (rain) against water out (taken up by plants and evaporated), as two bars side by side. */
function InOut({ rain, lost }: { rain: number | null; lost: number | null }) {
  const max = Math.max(1, rain ?? 0, lost ?? 0)
  const h = (v: number | null) => clamp((v ?? 0) / max) * 50
  return (
    <svg viewBox="0 0 64 84" width="56" height="84">
      <path d="M18 4c5 7 7 10 7 13a7 7 0 0 1-14 0c0-3 2-6 7-13z" fill={TONE.rain} />
      <path d="M46 20V6M40 12l6-6 6 6" fill="none" stroke={TONE.watch} strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      <rect x="9" y={78 - h(rain)} width="18" height={Math.max(2, h(rain))} rx="3" fill={TONE.rain} className="fs-fill" />
      <rect x="37" y={78 - h(lost)} width="18" height={Math.max(2, h(lost))} rx="3" fill={TONE.watch} className="fs-fill" />
      <line x1="4" x2="60" y1="79" y2="79" stroke="currentColor" strokeOpacity=".3" strokeWidth="2" />
    </svg>
  )
}

/** A sun whose rays grow with the year's warmth (a full ring at 4,000 degree-days). */
function Sun({ gdd }: { gdd: number | null }) {
  const n = Math.round(clamp((gdd ?? 0) / 4000) * 12)
  return (
    <svg viewBox="0 0 64 64" width="56" height="56">
      {Array.from({ length: 12 }, (_, i) => {
        const a = (i / 12) * Math.PI * 2
        return <line key={i} x1={32 + Math.cos(a) * 17} y1={32 + Math.sin(a) * 17} x2={32 + Math.cos(a) * 27} y2={32 + Math.sin(a) * 27}
          stroke="var(--tone)" strokeWidth="3" strokeLinecap="round" opacity={i < n ? 1 : 0.2} />
      })}
      <circle cx="32" cy="32" r="12" fill="var(--tone)" />
    </svg>
  )
}
