// Solar power: the inverters' readings, from the CSV logs their own monitoring app exports and from Solar Assistant's
// backups. Shown for both inverters together, or each on its own. Rain and temperatures are the weather station's.
// Whether a day was sunny is not claimed: off-grid, the panels are held back once the batteries are full, so their
// output says what was used and stored, not how much sun there was.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { getUnits, inUnits } from './lib/units'
import { getSolar, getSolarDay, importSolar, type Settings, type SolarDayDetail, type SolarImport, type SolarSummary } from './farm'
import { hasHost, pickFolder } from './lib/farmhost'

const COLORS = ['#f2b233', '#4a9fe0', '#4fb37a', '#d0679b']
const PV = '#f2b233', USE = '#4a9fe0', BATT = '#4fb37a'
const GOLD = 'linear-gradient(to top, #e8890c, #f7c948)'
const RAIN_MM = 2.5          // a rain day (India Meteorological Department)
const STALE_DAYS = 7
const mins = (t: string) => Number(t.slice(0, 2)) * 60 + Number(t.slice(3, 5))
const kwh = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 1 })
const dayLabel = (d: string) => new Date(d + 'T00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const monthLabel = (m: string) => new Date(m + '-01T00:00').toLocaleDateString(undefined, { month: 'short', year: '2-digit' })
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
const ageDays = (iso: string) => Math.floor((Date.now() - new Date(iso).getTime()) / 864e5)
const SOURCE: Record<string, string> = { csv: 'Inverter app', solar_assistant: 'Solar Assistant' }

// The page's own animations (sol- names only); they stop for anyone whose system asks for less motion.
const STYLE = `
.sol-anim .spin { animation: sol-spin 30s linear infinite; transform-box: fill-box; transform-origin: center; }
.sol-anim .glow { animation: sol-glow 2.6s ease-in-out infinite; }
.sol-anim .drift { animation: sol-drift 5s ease-in-out infinite alternate; }
.sol-anim .drop { animation: sol-drop 1.4s linear infinite; }
.sol-anim .fill { animation: sol-fill 1.4s cubic-bezier(.2,.8,.2,1) both; transform-box: fill-box; transform-origin: bottom; }
.sol-bar i { animation: sol-fill .7s cubic-bezier(.2,.8,.2,1) both; transform-origin: bottom; }
.sol-area { animation: sol-fade 1s ease-out both; }
@keyframes sol-spin { to { transform: rotate(360deg); } }
@keyframes sol-glow { 0%, 100% { opacity: .7; } 50% { opacity: 1; } }
@keyframes sol-drift { from { transform: translateX(-1.5px); } to { transform: translateX(1.5px); } }
@keyframes sol-drop { 0% { transform: translateY(-3px); opacity: 0; } 30% { opacity: 1; } 100% { transform: translateY(8px); opacity: 0; } }
@keyframes sol-fill { from { transform: scaleY(0); } }
@keyframes sol-fade { from { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .sol-anim *, .sol-bar i, .sol-area { animation: none !important; } }
.sol-head { display: flex; align-items: center; gap: 14px; }
.sol-hero { display: flex; gap: 14px; align-items: center; margin-bottom: 8px; }
.sol-hero h3 { margin: 0 0 6px; }
.sol-chips { display: flex; gap: 6px; flex-wrap: wrap; }
.sol-chip { display: inline-flex; align-items: center; gap: 5px; padding: 4px 10px; border-radius: 99px; font-size: 13px; background: light-dark(#fdf6e3, #2e2814); }
.sol-chip b { color: light-dark(#9a6a00, #f2c35b); font-weight: 600; }
.sol-bar { position: relative; display: flex; flex-direction: column-reverse; }
.sol-bar em { position: absolute; left: -2px; right: -2px; height: 2px; border-radius: 1px; background: ${USE}; }
.sol-mark { height: 15px; display: flex; align-items: flex-end; }
`

function Sun({ size = 36, spin = true }: { size?: number; spin?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden className="sol-anim">
      <defs><radialGradient id="solSun"><stop offset="0" stopColor="#fde68a" /><stop offset="1" stopColor="#f59e0b" /></radialGradient></defs>
      <g className={spin ? 'spin' : undefined}>
        {[0, 45, 90, 135, 180, 225, 270, 315].map((a) => <line key={a} x1="20" y1="3" x2="20" y2="8.5" stroke="#f2b233" strokeWidth="2.6" strokeLinecap="round" transform={`rotate(${a} 20 20)`} />)}
      </g>
      <circle cx="20" cy="20" r="8.5" fill="url(#solSun)" className={spin ? 'glow' : undefined} />
    </svg>
  )
}

function RainCloud({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden className="sol-anim">
      <g className="drift"><path d="M12 25H29A6 6 0 0 0 29.6 13A8.5 8.5 0 0 0 13.2 14.5A5.3 5.3 0 0 0 12 25Z" fill="#9fb4c7" /></g>
      {[15, 21, 27].map((x, i) => <line key={x} className="drop" style={{ animationDelay: `${i * 0.45}s` }} x1={x} y1="29" x2={x - 1.5} y2="33" stroke={USE} strokeWidth="2.2" strokeLinecap="round" />)}
    </svg>
  )
}

function Battery({ pct, full, size = 36 }: { pct: number; full: boolean; size?: number }) {
  const h = 22 * Math.max(0, Math.min(100, pct)) / 100
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden className="sol-anim">
      <rect x="12" y="7" width="16" height="28" rx="3" fill="none" stroke="currentColor" strokeOpacity=".5" strokeWidth="2" />
      <rect x="17" y="4" width="6" height="3" rx="1" fill="currentColor" fillOpacity=".5" />
      <rect className="fill" x="15" y={32 - h} width="10" height={h} rx="1.5" fill={full ? BATT : '#e0a83a'} />
      {full && <path className="glow" d="M21.5 12.5l-5 9h4l-1.2 7 5.2-9.2h-4z" fill="#fff" fillOpacity=".92" />}
    </svg>
  )
}

type SkyKind = 'sunny' | 'partly' | 'cloudy'
const SKY: Record<SkyKind, string> = { sunny: 'sunny', partly: 'partly cloudy', cloudy: 'cloudy' }

/** How sunny a day was: a sun, a sun behind a cloud, or a cloud. `still` for the small ones on the bars. */
function Sky({ sky, size = 36, still = false }: { sky: SkyKind; size?: number; still?: boolean }) {
  if (sky === 'sunny') return <Sun size={size} spin={!still} />
  const part = sky === 'partly'
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden className={still ? undefined : 'sol-anim'}>
      {part && <g transform="translate(1 0) scale(.72)">
        <g className="spin">{[0, 45, 90, 135, 180, 225, 270, 315].map((a) => <line key={a} x1="20" y1="3" x2="20" y2="8.5" stroke="#f2b233" strokeWidth="2.8" strokeLinecap="round" transform={`rotate(${a} 20 20)`} />)}</g>
        <circle cx="20" cy="20" r="8.5" fill="#f5b52e" />
      </g>}
      <g className="drift"><path d="M11 31H29A6 6 0 0 0 29.6 19A8.5 8.5 0 0 0 13.2 20.5A5.3 5.3 0 0 0 11 31Z"
        fill={part ? '#e3e9f0' : '#9fb4c7'} stroke="#8aa0b5" strokeWidth={part ? 1.2 : 0} /></g>
    </svg>
  )
}

const Drop = () => <svg width="9" height="11" viewBox="0 0 10 12" aria-hidden><path d="M5 0C5 0 1 5.2 1 7.6a4 4 0 0 0 8 0C9 5.2 5 0 5 0z" fill={USE} /></svg>
const deg = (c: number) => Math.round(getUnits().temp === 'F' ? c * 9 / 5 + 32 : c)
const Thermo = () => <svg width="10" height="14" viewBox="0 0 10 16" aria-hidden><path d="M3 2.5a2 2 0 0 1 4 0v7.2a3.6 3.6 0 1 1-4 0z" fill="none" stroke="currentColor" strokeOpacity=".7" strokeWidth="1.4" /><circle cx="5" cy="12.6" r="1.9" fill="#e5654b" /></svg>

type Line = { key: string; color: string; kind: 'pv' | 'use' | 'batt'; area?: boolean; pts: { t: string; v: number | null }[] }
type Pt = { t: string; v: number }

/** Points in time order, split wherever more than 10 minutes went unlogged: nothing is drawn where nothing was logged. */
function segments(pts: { t: string; v: number | null }[]): Pt[][] {
  const segs: Pt[][] = []
  for (const p of [...pts].filter((p) => p.v != null).sort((a, b) => a.t.localeCompare(b.t)) as Pt[]) {
    const seg = segs.at(-1)
    if (seg && mins(p.t) - mins(seg.at(-1)!.t) <= 10) seg.push(p); else segs.push([p])
  }
  return segs
}

function DayChart({ lines, fullPct }: { lines: Line[]; fullPct: number }) {
  const W = 600, H = 196, top = 22, bot = 166
  const peak = Math.max(500, ...lines.filter((l) => l.kind !== 'batt').flatMap((l) => l.pts.map((p) => p.v ?? 0)))
  const x = (t: string) => W * mins(t) / 1440
  const y = (w: number) => bot - (bot - top) * w / peak
  const yb = (p: number) => bot - (bot - top) * p / 100
  // daylight: from the first to the last time any panel gave over 20 W
  const sunny = lines.filter((l) => l.kind === 'pv').flatMap((l) => l.pts.filter((p) => (p.v ?? 0) > 20).map((p) => p.t)).sort()
  // when the batteries were full (and the panels held back)
  const batt = lines.find((l) => l.kind === 'batt')
  const full: [string, string][] = []
  for (const seg of segments(batt?.pts ?? [])) {
    let start: string | null = null
    seg.forEach((p, i) => {
      if (p.v >= fullPct && start === null) start = p.t
      if (start !== null && (p.v < fullPct || i === seg.length - 1)) { full.push([start, p.t]); start = null }
    })
  }
  const pv = lines.find((l) => l.kind === 'pv')
  const top1 = pv ? [...pv.pts].filter((p) => p.v != null).sort((a, b) => (b.v ?? 0) - (a.v ?? 0))[0] : undefined
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="sol-chart" role="img" aria-label="Solar power, use and battery through the day">
      <defs>
        <linearGradient id="solPv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f7c948" stopOpacity=".75" /><stop offset="1" stopColor="#f2b233" stopOpacity=".04" /></linearGradient>
      </defs>
      {sunny.length > 0 && <>
        <rect x={0} y={top} width={x(sunny[0])} height={bot - top} fill="currentColor" opacity=".05" />
        <rect x={x(sunny.at(-1)!)} y={top} width={W - x(sunny.at(-1)!)} height={bot - top} fill="currentColor" opacity=".05" />
      </>}
      {full.map(([a, b], i) => <rect key={i} x={x(a)} y={top} width={Math.max(1, x(b) - x(a))} height={bot - top} fill={BATT} opacity=".1" />)}
      {full.length > 0 && x(full[0][1]) - x(full[0][0]) > 90 && <text x={x(full[0][0]) + 4} y={top + 10} style={{ fill: BATT, opacity: .9 }}>batteries full: panels held back</text>}
      {[0, 6, 12, 18, 24].map((h) => <g key={h}><line x1={W * h / 24} x2={W * h / 24} y1={top} y2={bot} className="sol-grid" /><text x={Math.min(W - 12, W * h / 24 + 2)} y={H - 8}>{h}:00</text></g>)}
      <text x="4" y={top - 8}>{Math.round(peak).toLocaleString()} W</text>
      {lines.flatMap((l) => segments(l.pts).flatMap((seg, i) => {
        const pts = seg.map((p) => `${x(p.t).toFixed(1)},${(l.kind === 'batt' ? yb(p.v) : y(p.v)).toFixed(1)}`)
        const out = []
        if (l.area && seg.length > 1)
          out.push(<path key={l.key + 'a' + i} className="sol-area" d={`M${x(seg[0].t).toFixed(1)},${bot} L${pts.join(' L')} L${x(seg.at(-1)!.t).toFixed(1)},${bot} Z`}
            fill={l.color === PV ? 'url(#solPv)' : l.color} fillOpacity={l.color === PV ? 1 : .12} />)
        out.push(<polyline key={l.key + i} className={l.kind === 'batt' ? 'sol-batt' : 'sol-pv'} stroke={l.color} points={pts.join(' ')}
          style={l.kind === 'use' ? { strokeWidth: 1.2, opacity: .85 } : l.kind === 'pv' ? { strokeWidth: 1.8 } : undefined} />)
        return out
      }))}
      {top1 && (top1.v ?? 0) > 50 && <g transform={`translate(${x(top1.t) - 9},${y(top1.v!) - 20})`}>
        <Sun size={18} />
        <text x={x(top1.t) > W - 130 ? -4 : 22} y={13} textAnchor={x(top1.t) > W - 130 ? 'end' : 'start'} style={{ opacity: .85 }}>peak {Math.round(top1.v!).toLocaleString()} W at {top1.t}</text>
      </g>}
    </svg>
  )
}

/** One bar: gold together, or stacked inverter colours split; the blue line is what was used. */
function Bar({ total, used, parts, peak, names, split }: { total: number; used: number; parts: Record<string, number>; peak: number; names: string[]; split: boolean }) {
  const h = (v: number) => Math.max(v > 0 ? 2 : 0, 70 * v / peak)
  return (
    <span className="sol-bar">
      {split
        ? names.map((n, i) => <i key={n} style={{ height: `${h(parts[n] ?? 0)}px`, background: COLORS[i % COLORS.length], borderRadius: i === names.length - 1 ? '3px 3px 0 0' : 0 }} />)
        : <i style={{ height: `${Math.max(2, h(total))}px`, background: GOLD }} />}
      {used > 0 && <em style={{ bottom: `${h(used)}px` }} />}
    </span>
  )
}

export function Solar({ settings }: { settings: Settings }) {
  const [s, setS] = useState<SolarSummary | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [last, setLast] = useState<SolarImport | null>(null)
  const [path, setPath] = useState('')
  const [day, setDay] = useState('')
  const [month, setMonth] = useState('')
  const [split, setSplit] = useState(false)
  const [dayData, setDayData] = useState<SolarDayDetail | null>(null)

  const picked = useRef(false)
  const pickLatest = useCallback((x: SolarSummary) => {   // the newest whole day, and its month
    const whole = x.totals.filter((t) => t.hours >= 20)
    const d = (whole.length ? whole : x.totals).at(-1)?.day || ''
    picked.current = !!d
    setDay(d)
    setMonth(d.slice(0, 7))
  }, [])
  const load = useCallback(() => getSolar(settings).then((x) => {
    setS(x); setErr('')
    if (!picked.current) pickLatest(x)
  }).catch((e: Error) => setErr(e.message)), [settings, pickLatest])
  useEffect(() => { void load() }, [load])
  const [dayErr, setDayErr] = useState('')
  const [dayAgain, setDayAgain] = useState(0)
  useEffect(() => {
    if (!day) return
    let on = true
    getSolarDay(settings, day).then((x) => { if (on) { setDayData(x); setDayErr('') } }).catch((e: Error) => { if (on) setDayErr(e.message) })
    return () => { on = false }
  }, [settings, day, dayAgain])

  const run = async (folder: string) => {
    if (!folder) return
    setBusy(true); setErr('')
    try { const r = await importSolar(settings, folder); setLast(r); setS(r.summary); pickLatest(r.summary) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const choose = async () => { const f = await pickFolder('Choose the folder with the inverter logs (datalog_….csv) or Solar Assistant backups (.zip)'); if (f) { setPath(f); void run(f) } }

  const names = s?.inverters ?? []
  const totals = useMemo(() => s?.totals ?? [], [s])
  const fullPct = s?.full_pct ?? 98
  // per day and per month, each inverter's share, for the split view
  const { splitDay, months } = useMemo(() => {
    const splitDay: Record<string, Record<string, number>> = {}
    for (const d of s?.days ?? []) (splitDay[d.day] ??= {})[d.inverter] = d.pv_kwh
    const months: { month: string; pv_kwh: number; out_kwh: number; days: number; whole: number; rain: number; sunny: number; cloudy: number; sky: number; parts: Record<string, number> }[] = []
    for (const t of totals) {
      const m = t.day.slice(0, 7)
      let row = months.at(-1)
      if (!row || row.month !== m) { row = { month: m, pv_kwh: 0, out_kwh: 0, days: 0, whole: 0, rain: 0, sunny: 0, cloudy: 0, sky: 0, parts: {} }; months.push(row) }
      row.pv_kwh += t.pv_kwh; row.out_kwh += t.out_kwh; row.days += 1
      if (t.hours >= 20) row.whole += 1
      if ((t.rain_mm ?? 0) >= RAIN_MM) row.rain += 1
      if (t.sky) { row.sky += 1; if (t.sky === 'sunny') row.sunny += 1; if (t.sky === 'cloudy') row.cloudy += 1 }
      for (const [n, v] of Object.entries(splitDay[t.day] ?? {})) row.parts[n] = (row.parts[n] ?? 0) + v
    }
    return { splitDay, months }
  }, [s, totals])
  const dayPeak = Math.max(1, ...totals.map((t) => t.pv_kwh))
  const monthPeak = Math.max(1, ...months.map((m) => m.pv_kwh))
  const inMonth = totals.filter((t) => t.day.startsWith(month))
  const pickMonth = (m: string) => { setMonth(m); const ds = totals.filter((t) => t.day.startsWith(m)); if (!day.startsWith(m) && ds.length) setDay(ds.at(-1)!.day) }
  const marksOn = (d: string) => (s?.marks ?? []).filter((m) => m.start.slice(0, 10) <= d && m.end.slice(0, 10) >= d)
  // when the batteries are usually full: after that the panels are held back
  const fulls = totals.filter((t) => t.full_at).map((t) => t.full_at!).sort()
  const typicalFull = fulls.length ? fulls[Math.floor(fulls.length / 2)] : null

  // where the readings come from, and how fresh they are
  const sources = s?.sources ?? []
  const newest = [...sources].sort((a, b) => a.last.localeCompare(b.last)).at(-1)
  const stale = newest && ageDays(newest.last) > STALE_DAYS
  const sa = s?.solar_assistant

  const today = totals.find((t) => t.day === day)
  const rows = s?.days.filter((d) => d.day === day) ?? []
  const lines: Line[] = !dayData ? [] : split
    ? Object.entries(dayData.inverters).flatMap(([n, rs], i) => {
      const c = COLORS[Math.max(0, names.indexOf(n)) % COLORS.length]
      const out: Line[] = [{ key: n + 'pv', color: c, kind: 'pv', area: true, pts: rs.map((r) => ({ t: r.t, v: r.pv_w })) }]
      if (i === 0) out.push({ key: n + 'b', color: BATT, kind: 'batt', pts: rs.map((r) => ({ t: r.t, v: r.batt_pct })) })
      return out
    })
    : [{ key: 'pv', color: PV, kind: 'pv', area: true, pts: dayData.together.map((r) => ({ t: r.t, v: r.pv_w })) },
      { key: 'use', color: USE, kind: 'use', pts: dayData.together.map((r) => ({ t: r.t, v: r.out_w })) },
      { key: 'b', color: BATT, kind: 'batt', pts: dayData.together.map((r) => ({ t: r.t, v: r.batt_pct })) }]
  const both = rows.length > 1 && {
    hours: Math.max(...rows.map((d) => d.hours)), pv: rows.reduce((a, d) => a + d.pv_kwh, 0), out: rows.reduce((a, d) => a + d.out_kwh, 0),
    peak: Math.max(0, ...(dayData?.together ?? []).map((r) => r.pv_w)),
    bmin: Math.min(...rows.map((d) => d.batt_min ?? 999)), bmax: Math.max(...rows.map((d) => d.batt_max ?? -1)),
  }
  const battMax = Math.max(-1, ...rows.map((d) => d.batt_max ?? -1))
  const rainy = (today?.rain_mm ?? 0) >= RAIN_MM

  return (
    <div className="page sol">
      <style>{STYLE}</style>
      <div className="sol-head">
        <div><p className="eyebrow">Solar power</p><h1>What the panels made, and where it went</h1></div>
        <Sun size={52} />
      </div>
      {err && <p className="error">{err}</p>}

      {sources.length > 0 && (
        <section className="fcard">
          <h3>Where the readings come from</h3>
          <table className="w-roof-years">
            <thead><tr><th>From</th><th>Readings</th><th>First</th><th>Newest</th><th>Last imported</th></tr></thead>
            <tbody>{sources.map((x) => (
              <tr key={x.source}><td>{x.label}</td><td>{x.readings.toLocaleString()}</td><td>{dayLabel(x.first.slice(0, 10))}</td>
                <td>{when(x.last)}</td><td>{x.imported ? when(x.imported) : '–'}</td></tr>
            ))}</tbody>
          </table>
          {stale && newest && (
            <p className="sol-warn">⚠️ The newest reading is {ageDays(newest.last)} days old ({when(newest.last)}). Readings only come in when you import
              them: download a fresh backup from Solar Assistant and import it below to fill the gap. Nothing already here is read twice.</p>
          )}
          {sa && Object.keys(sa.names).length > 0 && (
            <p className="hint">Solar Assistant calls them {Object.entries(sa.names).map(([k, v]) => `${k.replace('_', ' ')} (${v})`).join(' and ')}
              {sa.matched_by === 'PV voltage' ? ', matched to the inverter logs by each inverter’s PV voltage in full sun.' : ', in order.'}</p>
          )}
        </section>
      )}

      <section className="fcard">
        <h3>Import readings</h3>
        <p className="hint">Choose a folder with the CSV logs the inverters' monitoring app exports (datalog_….csv), or with Solar Assistant backups
          (the .zip from its backup page), or type the path of one backup. Subfolders are read too. A reading already in is skipped, so importing
          again is safe. The first two-year backup takes about a minute; after that only new days are read.</p>
        <div className="sol-import">
          {hasHost() && <button type="button" className="primary" disabled={busy} onClick={() => void choose()}>{busy ? 'Importing…' : 'Choose a folder…'}</button>}
          <input value={path} onChange={(e) => setPath(e.target.value)} placeholder="or type a folder's or a backup's path" />
          <button type="button" className="ghost" disabled={busy || !path} onClick={() => void run(path)}>Import</button>
        </div>
        {last && last.files > 0 && <p className="hint">Inverter logs: {last.files} files.</p>}
        {last && last.backups.length > 0 && (
          <p className="hint">Solar Assistant: {last.backups.length} {last.backups.length === 1 ? 'backup' : 'backups'}
            {last.backups.some((b) => b.from) && `, ${dayLabel(last.backups.map((b) => b.from).filter(Boolean).sort()[0]!.slice(0, 10))} to ${dayLabel(last.backups.map((b) => b.to).filter(Boolean).sort().at(-1)!.slice(0, 10))}`}.</p>
        )}
        {last && <p className="hint">{last.readings.toLocaleString()} readings: {last.added.toLocaleString()} new{Object.keys(last.by_inverter).length > 0 && ` (${Object.entries(last.by_inverter).map(([k, v]) => `${k}: ${v.toLocaleString()}`).join(', ')})`}.</p>}
        {last && last.cut_short.length > 0 && (
          <p className="sol-warn">⚠️ {last.cut_short.length} files stop at 1,500 rows and cover only a few days ({[...new Set(last.cut_short.map((c) => `${c.from} to ${c.to}`))].join('; ')}).
            The monitoring app seems to cut an export at 1,500 rows, so a whole year needs exporting a few days at a time, or as daily files.</p>
        )}
      </section>

      {s && s.readings > 0 && (
        <>
          <div className="sol-tiles">
            <div><b>{names.length}</b><span>{names.join(' and ')}</span></div>
            <div><b>{totals.length}</b><span>days with readings, {s.whole_days} of them whole days</span></div>
            <div><b>{s.avg_pv_kwh ?? '–'} kWh</b><span>made on an average whole day</span></div>
            {typicalFull && <div><b>{typicalFull}</b><span>batteries full on a typical day ({fulls.length} of {totals.length} days filled)</span></div>}
          </div>
          {typicalFull && mins(typicalFull) < 12 * 60 && (
            <p className="hint">On most days the batteries are full by mid-morning, and from then on the inverters hold the panels back. Daytime
              jobs (a pump run, charging, heating water) can use that sun at no cost; at night they'd come out of the batteries.</p>
          )}

          {names.length > 1 && (
            <div className="seg" role="radiogroup" aria-label="Show the inverters">
              {([[false, 'Both together'], [true, 'Each inverter']] as const).map(([k, l]) => <button key={l} type="button" className={split === k ? 'on' : ''} onClick={() => setSplit(k)}>{l}</button>)}
            </div>
          )}

          {months.length > 1 && (
            <section className="fcard">
              <h3>Each month</h3>
              <div className="sol-days">
                {months.map((m) => (
                  <button key={m.month} type="button" className={`sol-day ${m.month === month ? 'on' : ''} ${m.whole < 20 ? 'part' : ''}`} onClick={() => pickMonth(m.month)}
                    title={`${monthLabel(m.month)}: ${kwh(m.pv_kwh)} kWh made, ${kwh(m.out_kwh)} kWh used, ${m.days} days with readings (${m.whole} whole), ${m.rain} rain days${m.sky ? `, ${m.sunny} sunny and ${m.cloudy} cloudy days` : ''}`}>
                    <span className="sol-mark">{m.rain >= 10 ? <Drop /> : m.sky > 0 && m.sunny * 2 >= m.sky && <Sky sky="sunny" size={15} still />}</span>
                    <Bar total={m.pv_kwh} used={m.out_kwh} parts={m.parts} peak={monthPeak} names={names} split={split} />
                    <small>{monthLabel(m.month)}</small>
                  </button>
                ))}
              </div>
              <p className="sol-key"><span><i style={{ background: GOLD }} />made</span><span><i style={{ background: USE, height: 3 }} />used</span><span><Drop /> 10 or more rain days</span><span><Sky sky="sunny" size={12} still /> sunny on half the days or more</span><span style={{ opacity: .7 }}>faded: under 20 whole days logged</span></p>
            </section>
          )}

          <section className="fcard">
            <h3>Each day{months.length > 1 && month ? `: ${new Date(month + '-01T00:00').toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}` : ''}</h3>
            <div className="sol-days">
              {(months.length > 1 ? inMonth : totals).map((t) => (
                <button key={t.day} type="button" className={`sol-day ${t.day === day ? 'on' : ''} ${t.hours < 20 ? 'part' : ''}`} onClick={() => setDay(t.day)}
                  title={`${t.day}: ${t.pv_kwh} kWh made, ${t.out_kwh} kWh used, ${t.hours} h logged${t.rain_mm != null ? `, ${inUnits(`${t.rain_mm} mm rain`, getUnits())}` : ''}${t.t_max != null ? `, ${deg(t.t_max)}°/${t.t_min != null ? deg(t.t_min) : "–"}°` : ''}${t.full_at ? `, batteries full at ${t.full_at}` : ''}${t.sky && t.sun != null ? `, ${SKY[t.sky]} (${Math.round(t.sun * 100)}% of a clear day's sun)` : ''}`}>
                  <span className="sol-mark">{(t.rain_mm ?? 0) >= RAIN_MM ? <Drop /> : t.sky && <Sky sky={t.sky} size={15} still />}</span>
                  <Bar total={t.pv_kwh} used={t.out_kwh} parts={splitDay[t.day] ?? {}} peak={dayPeak} names={names} split={split} />
                  <small>{t.day.slice(5)}</small>
                </button>
              ))}
            </div>
            <p className="sol-key">{split ? names.map((n, i) => <span key={n}><i style={{ background: COLORS[i % COLORS.length] }} />{n}</span>) : <span><i style={{ background: GOLD }} />made</span>}
              <span><i style={{ background: USE, height: 3 }} />used</span><span><Drop /> rain day</span>
              <span><Sky sky="sunny" size={12} still /> sunny</span><span><Sky sky="partly" size={12} still /> partly cloudy</span><span><Sky sky="cloudy" size={12} still /> cloudy (satellite, for the area)</span>
              <span style={{ opacity: .7 }}>faded: under 20 hours logged</span></p>
          </section>

          {day && dayData?.day !== day && (dayErr ? <p className="error">{dayErr} <button className="ghost small" onClick={() => { setDayErr(''); setDayAgain((n) => n + 1) }}>Try again</button></p> : <p className="hint">Reading this day…</p>)}
          {day && dayData?.day === day && (
            <section className="fcard">
              <div className="sol-hero">
                {rainy ? <RainCloud size={60} /> : today?.sky ? <Sky sky={today.sky} size={60} /> : <Battery pct={today?.full_at ? 100 : Math.max(0, battMax)} full={!!today?.full_at} size={60} />}
                <div>
                  <h3>{new Date(day + 'T00:00').toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</h3>
                  {today && <div className="sol-chips">
                    <span className="sol-chip"><Sun size={16} spin={false} />made <b>{today.pv_kwh.toFixed(1)} kWh</b></span>
                    <span className="sol-chip">used <b>{today.out_kwh.toFixed(1)} kWh</b></span>
                    {today.sky && today.sun != null
                      ? <span className="sol-chip" title="NASA POWER's daily sunlight from satellites, for the area around the farm"><Sky sky={today.sky} size={16} still />{SKY[today.sky]}: <b>{Math.round(today.sun * 100)}%</b> of a clear day's sun</span>
                      : ageDays(day) <= 7 && <span className="sol-chip">how sunny: the satellite's figure comes in a few days late</span>}
                    {today.full_at ? <span className="sol-chip"><Battery pct={100} full size={16} />batteries full by <b>{today.full_at}</b></span>
                      : battMax >= 0 && <span className="sol-chip"><Battery pct={battMax} full={false} size={16} />batteries reached <b>{battMax}%</b></span>}
                    {today.t_max != null && <span className="sol-chip"><Thermo /><b>{deg(today.t_max)}°</b> / {today.t_min != null ? deg(today.t_min) : '–'}°</span>}
                    {today.rain_mm != null && <span className="sol-chip"><Drop />{today.rain_mm >= 0.1 ? <b>{inUnits(`${today.rain_mm} mm`, getUnits())}</b> : 'no rain'}</span>}
                  </div>}
                </div>
              </div>
              <DayChart lines={lines} fullPct={fullPct} />
              {split
                ? <p className="sol-key">{Object.keys(dayData.inverters).map((n) => <span key={n}><i style={{ background: COLORS[Math.max(0, names.indexOf(n)) % COLORS.length] }} />{n}</span>)}<span><i style={{ background: BATT }} />battery % (dashed)</span></p>
                : <p className="sol-key"><span><i style={{ background: PV }} />panels, all inverters</span><span><i style={{ background: USE }} />used</span><span><i style={{ background: BATT }} />battery % (dashed)</span></p>}
              <table className="w-roof-years">
                <thead><tr><th>Inverter</th><th>From</th><th>Logged</th><th>Made</th><th>Used</th><th>Peak</th><th>Battery</th></tr></thead>
                <tbody>
                  {(split || !both) && rows.map((d) => (
                    <tr key={d.inverter}><td>{d.inverter}</td><td>{SOURCE[d.source] ?? d.source}</td><td>{d.from}–{d.to} ({d.hours} h)</td><td>{d.pv_kwh} kWh</td><td>{d.out_kwh} kWh</td><td>{d.pv_peak_w.toLocaleString()} W</td><td>{d.batt_min ?? '–'}–{d.batt_max ?? '–'}%</td></tr>
                  ))}
                  {both && (
                    <tr><td><b>Both together</b></td><td>{[...new Set(rows.map((d) => SOURCE[d.source] ?? d.source))].join(', ')}</td><td>{both.hours} h</td><td><b>{both.pv.toFixed(2)} kWh</b></td><td>{both.out.toFixed(2)} kWh</td>
                      <td>{both.peak ? `${both.peak.toLocaleString()} W` : '–'}</td><td>{both.bmin === 999 ? '–' : both.bmin}–{both.bmax < 0 ? '–' : both.bmax}%</td></tr>
                  )}
                </tbody>
              </table>
              {marksOn(day).length > 0 && <p className="hint">Marked this day: {[...new Set(marksOn(day).map((m) => `${m.label} ${m.start.slice(11, 16)}–${m.end.slice(11, 16)}`))].join(', ')}.</p>}
            </section>
          )}
          <details className="w-how"><summary>How it's worked out</summary><p>{s.how}</p></details>
        </>
      )}
      {s && s.readings === 0 && <p className="hint">No inverter readings yet.</p>}
    </div>
  )
}
