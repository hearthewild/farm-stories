// The Survival report: how the farm's plants fare over the years. A plant that died or was taken out stays in the
// farm file with its story, so it still counts here: how many of each kind lived, how many of each year's planting
// are still growing after 1, 2, 3 and 5 years, plants growing at the end of each year, why plants were lost and in
// which months they died. Filter by kind and place. Prints on A4 ("Save as PDF") or saves as a spreadsheet.
// The engine works it out (engine/farmstories/survival.py) and leaves threatened species out, as on every report.
import { useEffect, useMemo, useState } from 'react'
import { exportMap, plantSurvival, type Settings, type Survival, type SurvivalGroup } from './farm'
import { nice, printPage } from './PlantsReport'
import { csv } from './map/geo'
import { localDay } from './lib/day'
import type { FarmData } from './types'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const pct = (v: number | null | undefined) => (v == null ? '' : `${Math.round(v)}%`)
const low = (v: number | null | undefined) => (v != null && v < 70 ? ' sv-low' : '')
const yrs = (v: number | null) => (v == null ? '' : v < 1 ? `${Math.round(v * 12)} months` : `${Number(v.toFixed(1))} yrs`)
const HOW: Record<string, string> = { died: 'Died', 'taken out': 'Taken out', 'not found': 'Not found' }

export function SurvivalReport({ data, settings }: { data: FarmData; settings: Settings }) {
  const [kind, setKind] = useState(() => localStorage.getItem('farmstories.survival.kind') ?? '')
  const [area, setArea] = useState('')
  const [rep, setRep] = useState<Survival | null>(null)
  const [saysFor, setSaysFor] = useState({ kind: '', area: '' })       // what `rep` is about: another may be picked already
  const [err, setErr] = useState('')
  const [saved, setSaved] = useState('')
  const [showName, setShowName] = useState(false)
  useEffect(() => {
    let on = true
    plantSurvival(settings, kind, area).then((r) => {
      if (!on) return
      setRep(r); setSaysFor({ kind, area }); setErr('')
      if (kind && !r.kinds.includes(kind)) setKind('')     // the kind kept from before isn't on this farm (or was renamed)
    }).catch((e: Error) => on && setErr(e.message))
    return () => { on = false }
  }, [settings, kind, area])
  useEffect(() => { localStorage.setItem('farmstories.survival.kind', kind) }, [kind])

  const save = async () => {
    if (!rep) return
    setSaved('')
    const grp = (title: string, rows: SurvivalGroup[]) => [[title, 'Planted', 'Growing', 'Died', 'Taken out', 'Survival %', 'First-year survival %', 'Lost after (years, average)'],
      ...rows.map((r) => [r.name, r.planted, r.growing, r.died, r.taken_out, r.survival ?? '', r.first_year ?? '', r.lost_after_years ?? '']), []]
    const rows = [
      ['Year', 'Planted', 'Died', 'Taken out', 'Growing at the end of the year'], ...rep.years.map((y) => [y.year, y.planted, y.died, y.taken_out, y.growing]), [],
      ['Year planted', 'Planted', 'Growing now', ...rep.milestones.map((m) => `After ${m} ${m === 1 ? 'year' : 'years'} %`)],
      ...rep.cohorts.map((c) => [c.year, c.planted, c.growing, ...rep.milestones.map((m) => c[`after_${m}`] ?? '')]), [],
      ...grp('Kind', rep.by_kind), ...grp('Where', rep.by_area), ...grp('Came from', rep.by_source),
      ['How it was lost', 'Why', 'Plants'], ...rep.reasons.map((r) => [HOW[r.how], r.reason, r.count]),
    ]
    try {
      const r = await exportMap(settings, `survival-${(saysFor.kind || 'all').toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${localDay(new Date())}`, 'csv', csv(rows))
      setSaved(r.saved.replace(/^\/Users\/[^/]+/, '~'))
    } catch (e) { setSaved((e as Error).message) }
  }

  const t = rep?.totals
  const lost = t ? t.died + t.taken_out : 0
  return (
    <>
      <section className="report-controls no-print rp-opts pr-opts">
        <div className="pr-filters">
          <label>Kind
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">Every kind</option>
              {(rep?.kinds ?? []).map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
          </label>
          <label>Where
            <select value={area} onChange={(e) => setArea(e.target.value)}>
              <option value="">The whole farm</option>
              {(rep?.areas ?? []).map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
          </label>
        </div>
        <div className="custom">
          <label className="check"><input type="checkbox" checked={showName} onChange={(e) => setShowName(e.target.checked)} /> Show the farm's name</label>
          <button className="solid" onClick={printPage}>Save as PDF</button>
          <button className="ghost" onClick={save} disabled={!rep?.years.length}>Save as a spreadsheet</button>
        </div>
        {saved && <p className="hint">Saved: {saved}</p>}
        <p className="hint">Plants that died or were taken out stay in the farm file, so they count here. Threatened species are never on a report.</p>
        {err && <p className="err">{err}</p>}
      </section>

      {rep && t && (
        <article className="report plants-report survival-report">
          <header className="r-head">
            <span className="mark" aria-hidden>❦</span>
            <div>
              <p className="eyebrow">{showName && data.farm ? data.farm : 'Our farm'} · Farm Stories · survival</p>
              <h1 className="serif">{saysFor.kind || 'Every plant'}{saysFor.area ? ` in ${saysFor.area}` : ''}: how they've fared</h1>
              <p className="pr-sub">Since {rep.years[0]?.year ?? '—'} · {nice(rep.today)}</p>
            </div>
          </header>

          <section className="r-numbers">
            <div className="t-lime"><i aria-hidden>🌱</i><b>{t.planted}</b><span>planted</span></div>
            <div className="t-green"><i aria-hidden>🌳</i><b>{t.growing}</b><span>still growing</span></div>
            <div className="t-amber"><i aria-hidden>🍂</i><b>{lost}</b><span>{t.died} died · {t.taken_out} taken out</span></div>
            <div className="t-blue"><i aria-hidden>💚</i><b>{pct(t.survival) || '—'}</b><span>survival{t.first_year != null ? ` · ${pct(t.first_year)} lived their first year` : ''}</span></div>
          </section>

          {rep.years.length > 1 && <GrowingChart years={rep.years} />}

          <h2 className="serif pr-h">Each year</h2>
          <table className="pr-table">
            <thead><tr><th>Year</th><th className="num">Planted</th><th className="num">Died</th><th className="num">Taken out</th><th className="num">Growing at the end</th></tr></thead>
            <tbody>
              {[...rep.years].reverse().map((y) => (
                <tr key={y.year}><td><b>{y.year}</b>{y.year === new Date(rep.today).getFullYear() && <span className="faint"> · so far</span>}</td>
                  <td className="num">{y.planted || ''}</td><td className="num">{y.died || ''}</td><td className="num">{y.taken_out || ''}</td><td className="num">{y.growing}</td></tr>
              ))}
            </tbody>
          </table>

          {rep.cohorts.length > 0 && <>
            <h2 className="serif pr-h">By the year they were planted</h2>
            <p className="sv-note">Of each year's planting, how many were still growing 1, 2, 3 and 5 years later. A blank means that many years haven't passed yet.</p>
            <table className="pr-table">
              <thead><tr><th>Planted in</th><th className="num">Planted</th>{rep.milestones.map((m) => <th key={m} className="num">After {m} {m === 1 ? 'year' : 'years'}</th>)}<th className="num">Growing now</th></tr></thead>
              <tbody>
                {[...rep.cohorts].reverse().map((c) => (
                  <tr key={c.year}><td><b>{c.year}</b></td><td className="num">{c.planted}</td>
                    {rep.milestones.map((m) => <td key={m} className={`num${low(c[`after_${m}`])}`}>{pct(c[`after_${m}`])}</td>)}
                    <td className="num">{c.growing} <span className="faint">({pct(c.survival)})</span></td></tr>
                ))}
              </tbody>
            </table>
          </>}

          {!saysFor.kind && rep.by_kind.length > 1 && <Groups title="Each kind" rows={rep.by_kind} onPick={setKind} />}
          {!saysFor.area && rep.by_area.length > 1 && <Groups title="Where they grow" rows={rep.by_area} onPick={(a) => setArea(rep.areas.includes(a) ? a : '')} />}
          {rep.by_source.length > 1 && <Groups title="Where they came from" rows={rep.by_source} />}
          {rep.by_layer.length > 1 && <Groups title="By layer" rows={rep.by_layer} />}

          <h2 className="serif pr-h">Why plants were lost</h2>
          {rep.reasons.length ? (
            <table className="pr-table">
              <thead><tr><th>How</th><th>Why</th><th className="num">Plants</th></tr></thead>
              <tbody>{rep.reasons.map((r, i) => <tr key={i}><td><span className={`pr-st ${r.how === 'died' ? 'dead' : 'removed'}`}>{HOW[r.how]}</span></td><td>{r.reason}</td><td className="num">{r.count}</td></tr>)}</tbody>
            </table>
          ) : <p className="sv-note">No plant has died or been taken out{saysFor.kind ? ` among the ${saysFor.kind}` : ''}{saysFor.area ? ` in ${saysFor.area}` : ''} yet. When one does, mark it on its card (“Died” or “Taken out”, with why): it stays in the farm file and shows here, by year, kind and reason.</p>}

          {rep.died_by_month.some(Boolean) && <>
            <h2 className="serif pr-h">The months plants died in</h2>
            <MonthStrip months={rep.died_by_month} />
          </>}

          <footer className="r-foot">
            <p><b>How we know.</b> Each plant's story in the farm file: the day it was planted and, for a plant that died or was taken out, the day and the reason
              written on its card. A row of several plants counts each one. Survival is the plants still growing out of all those planted; planned plants and
              ones deleted as a mistake aren't counted.{t.undated ? ` ${t.undated} ${t.undated === 1 ? 'plant has' : 'plants have'} no planting day and ${t.undated === 1 ? 'counts' : 'count'} from when ${t.undated === 1 ? 'it was' : 'they were'} added.` : ''}{t.not_found ? ` “Taken out” includes ${t.not_found} not found on the ground.` : ''}</p>
            <p>Made with Farm Stories on {nice(rep.today)}.</p>
          </footer>
        </article>
      )}
    </>
  )
}

function Groups({ title, rows, onPick }: { title: string; rows: SurvivalGroup[]; onPick?: (name: string) => void }) {
  return <>
    <h2 className="serif pr-h">{title}</h2>
    <table className="pr-table">
      <thead><tr><th>{title === 'Each kind' ? 'Kind' : title === 'By layer' ? 'Layer' : title === 'Where they grow' ? 'Where' : 'Came from'}</th>
        <th className="num">Planted</th><th className="num">Growing</th><th className="num">Died</th><th className="num">Taken out</th>
        <th className="num">Survival</th><th className="num">First year</th><th className="num">Lost after</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.name} className={onPick ? 'pr-click' : undefined} onClick={onPick ? () => onPick(r.name!) : undefined} title={onPick ? `Only ${r.name}` : undefined}>
            <td><b>{r.name}</b></td><td className="num">{r.planted}</td><td className="num">{r.growing}</td><td className="num">{r.died || ''}</td><td className="num">{r.taken_out || ''}</td>
            <td className={`num${low(r.survival)}`}>{pct(r.survival)}</td><td className={`num${low(r.first_year)}`}>{pct(r.first_year)}</td><td className="num">{yrs(r.lost_after_years)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </>
}

/** Plants growing at the end of each year (this year: now), one bar per year, with what happened that year on hover. */
function GrowingChart({ years }: { years: Survival['years'] }) {
  const [hover, setHover] = useState<number | null>(null)
  const W = 680, H = 200, L = 40, R = 8, T = 18, B = 26
  const max = Math.max(...years.map((y) => y.growing), 1)
  const step = niceStep(max)
  const top = Math.ceil(max / step) * step
  const bw = (W - L - R) / years.length
  const x = (i: number) => L + i * bw
  const y = (v: number) => T + (H - T - B) * (1 - v / top)
  const ticks = useMemo(() => Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step), [top, step])
  const h = hover != null ? years[hover] : null
  const last = years.length - 1
  return (
    <figure className="sv-chart">
      <figcaption>Plants growing at the end of each year</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Plants growing at the end of each year, from ${years[0].year} to ${years[last].year}: ${years.map((v) => `${v.year} ${v.growing}`).join(', ')}`}
        onMouseLeave={() => setHover(null)}>
        {ticks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v ? 'sv-grid' : 'sv-base'} /><text x={L - 6} y={y(v) + 4} className="sv-tick" textAnchor="end">{v}</text></g>)}
        {years.map((v, i) => {
          const w = Math.max(Math.min(bw * 0.62, 34), 4), cx = x(i) + bw / 2, top = y(v.growing), hgt = y(0) - top
          return <g key={v.year}>
            {hgt > 0 && <path className={`sv-bar${hover === i ? ' on' : ''}`} d={barPath(cx - w / 2, top, w, hgt, Math.min(4, hgt))} />}
            {(years.length <= 12 || i === last || (last - i) % 2 === 0) && <text x={cx} y={H - 8} className="sv-tick" textAnchor="middle">{years.length <= 12 ? v.year : `’${String(v.year).slice(2)}`}</text>}
            {i === last && <text x={cx} y={top - 5} className="sv-val" textAnchor="middle">{v.growing}</text>}
            <rect x={x(i)} y={T} width={bw} height={H - T - B} fill="transparent" onMouseEnter={() => setHover(i)} />
          </g>
        })}
      </svg>
      {h && (
        <div className="sv-tip" style={{ left: `${((x(hover!) + bw / 2) / W) * 100}%` }}>
          <b>{h.year}</b>
          <span>{h.growing} growing at the end{h.year === new Date().getFullYear() ? ' (so far)' : ''}</span>
          <span>{h.planted} planted · {h.died} died · {h.taken_out} taken out</span>
        </div>
      )}
    </figure>
  )
}

/** In which months plants died: twelve small bars, January to December. */
function MonthStrip({ months }: { months: number[] }) {
  const max = Math.max(...months, 1)
  return (
    <div className="sv-months" role="img" aria-label={`Plants that died, by month: ${months.map((n, i) => `${MONTHS[i]} ${n}`).join(', ')}`}>
      {months.map((n, i) => (
        <div key={i} title={`${MONTHS[i]}: ${n} died`}>
          <span className="sv-m-n">{n || ''}</span>
          <i style={{ height: `${(n / max) * 100}%` }} />
          <span className="sv-m-l">{MONTHS[i]}</span>
        </div>
      ))}
    </div>
  )
}

function niceStep(max: number): number {
  const raw = max / 4, p = 10 ** Math.floor(Math.log10(raw)), f = raw / p
  return Math.max(1, (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p)  // whole plants
}

/** A bar with its top corners rounded (r) and a square foot on the baseline. */
function barPath(x: number, y: number, w: number, h: number, r: number): string {
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`
}
