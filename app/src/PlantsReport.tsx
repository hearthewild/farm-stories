// The plants report: every plant on the farm, filtered by kind, how it's doing and where it grows. A small map of
// where they are, each kind's numbers and harvests, then one row per plant (its number, name, place, age, height,
// harvest). Prints on A4 ("Save as PDF") or saves as a spreadsheet. Threatened species are never on it: the engine
// leaves them out of the register.
import { useEffect, useMemo, useState } from 'react'
import { exportMap, plantRegister, type PlantRegister, type RegisterPlant, type Settings } from './farm'
import { heightText } from './plant/PlantTools'
import { useUnits } from './lib/units'
import { csv } from './map/geo'
import { localDay } from './lib/day'
import type { FarmData } from './types'

type Status = 'all' | 'living' | 'well' | 'stressed' | 'check' | 'planned' | 'gone'
const STATUSES: [Status, string][] = [
  ['living', 'Living'], ['well', 'Growing well'], ['stressed', 'Stressed'], ['check', 'To check on the ground'], ['planned', 'Planned'], ['gone', 'Died or taken out'], ['all', 'All, gone too'],
]
const fits = (p: RegisterPlant, s: Status) =>
  s === 'all' ? true : s === 'living' ? p.status === 'alive' : s === 'well' ? p.status === 'alive' && !p.stressed
    : s === 'stressed' ? p.status === 'alive' && p.stressed : s === 'check' ? p.to_check : s === 'planned' ? p.status === 'planned'
      : p.status === 'dead' || p.status === 'removed'

const statusText = (p: RegisterPlant) =>
  p.status === 'alive' ? (p.stressed ? 'Stressed' : 'Growing well') : p.status === 'dead' ? 'Died' : p.status === 'removed' ? 'Taken out' : p.status === 'planned' ? 'Planned' : p.status
const statusClass = (p: RegisterPlant) => p.status === 'alive' ? (p.stressed ? 'stressed' : 'well') : p.status
export const nice = (d: string) => new Date(d.slice(0, 10) + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
/** "6½ yrs", "8 months" */
function age(from: string | null, to: string | null): string {
  if (!from) return ''
  const ms = new Date((to ?? localDay(new Date())) + 'T12:00:00').getTime() - new Date(from + 'T12:00:00').getTime()
  const months = Math.floor(ms / (30.44 * 864e5))
  if (months < 0) return ''
  if (months < 12) return `${months} ${months === 1 ? 'month' : 'months'}`
  const y = months / 12, whole = Math.floor(y), half = y - whole >= 0.5
  return `${whole}${half ? '½' : ''} ${whole === 1 && !half ? 'yr' : 'yrs'}`
}
const kg = (n: number) => n >= 100 ? `${Math.round(n).toLocaleString()} kg` : `${Number(n.toFixed(1))} kg`
const tag = (p: RegisterPlant) => `${p.label ?? p.kind}${p.number != null ? ` #${p.number}` : ''}`

export function printPage() {
  const t = (window as unknown as { __TAURI_INTERNALS__?: { invoke: (cmd: string) => Promise<unknown> } }).__TAURI_INTERNALS__
  if (t) t.invoke('print_page').catch(() => window.print())
  else window.print()
}

/** Back to the top, where the choices are: a kind chosen from the table far down shows from its start. */
const toTop = () => window.setTimeout(() => document.querySelector('.pr-opts')?.scrollIntoView({ block: 'start', behavior: 'smooth' }), 30)

export function PlantsReport({ data, settings }: { data: FarmData; settings: Settings }) {
  const u = useUnits()
  const thisYear = new Date().getFullYear()
  const [year, setYear] = useState(thisYear)
  const [reg, setReg] = useState<PlantRegister | null>(null)
  const [regYear, setRegYear] = useState(0)
  const [err, setErr] = useState('')
  const [kind, setKind] = useState(() => localStorage.getItem('farmstories.plantsReport.kind') ?? '')
  const [status, setStatus] = useState<Status>('living')
  const [area, setArea] = useState('')
  const [saved, setSaved] = useState('')
  const [showName, setShowName] = useState(false)
  useEffect(() => { let on = true; plantRegister(settings, year).then((r) => {
    if (!on) return
    setReg(r); setRegYear(year); setErr('')
    setKind((k) => (k && !r.plants.some((p) => p.kind === k) ? '' : k))     // kept from before, but not on this farm (or renamed)
  }).catch((e: Error) => on && setErr(e.message)); return () => { on = false } }, [settings, year])
  useEffect(() => { localStorage.setItem('farmstories.plantsReport.kind', kind) }, [kind])

  const all = reg?.plants ?? []
  // kinds with how many are living, most first
  const kinds = useMemo(() => {
    const m = new Map<string, number>()
    for (const p of all) m.set(p.kind, (m.get(p.kind) ?? 0) + (p.status === 'alive' ? p.count : 0))
    return [...m.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  }, [all])
  const areas = useMemo(() => [...new Set(all.map((p) => p.area).filter(Boolean) as string[])].sort(), [all])
  const shown = useMemo(() => all
    .filter((p) => (!kind || p.kind === kind) && fits(p, status) && (!area || p.area === area))
    .sort((a, b) => a.kind.localeCompare(b.kind) || (a.number ?? 1e9) - (b.number ?? 1e9) || tag(a).localeCompare(tag(b))), [all, kind, status, area])
  const byKind = useMemo(() => {
    const m = new Map<string, { kind: string; living: number; stressed: number; check: number; gone: number; first: string | null; kgYear: number; kg: number; tallest: number | null }>()
    for (const p of all.filter((x) => (!kind || x.kind === kind) && (!area || x.area === area))) {
      const r = m.get(p.kind) ?? { kind: p.kind, living: 0, stressed: 0, check: 0, gone: 0, first: null, kgYear: 0, kg: 0, tallest: null }
      if (p.status === 'alive') { r.living += p.count; if (p.stressed) r.stressed += p.count }
      if (p.to_check) r.check += 1
      if (p.status === 'dead' || p.status === 'removed') r.gone += p.count
      if (p.planted_on && (!r.first || p.planted_on < r.first)) r.first = p.planted_on
      if (p.height_m != null && p.status === 'alive') r.tallest = Math.max(r.tallest ?? 0, p.height_m)
      r.kgYear += p.harvest_kg_year; r.kg += p.harvest_kg
      m.set(p.kind, r)
    }
    return [...m.values()].sort((a, b) => b.living - a.living || a.kind.localeCompare(b.kind))
  }, [all, kind, area])
  const living = shown.filter((p) => p.status === 'alive').reduce((a, p) => a + p.count, 0)
  const stressed = shown.filter((p) => p.status === 'alive' && p.stressed).reduce((a, p) => a + p.count, 0)
  const kgYear = shown.reduce((a, p) => a + p.harvest_kg_year, 0)
  // Picked for a crop and not for named plants (the usual way with coffee and pepper): in the harvest book, not in the sums above
  const unnamed = useMemo(() => {
    const named = new Map<string, number>()
    for (const p of all) named.set(p.kind, (named.get(p.kind) ?? 0) + p.harvest_kg_year)
    return Object.entries(reg?.harvest_by_kind ?? {}).map(([k, h]) => [k, h.kg_year - (named.get(k) ?? 0)] as const)
      .filter(([k, n]) => n >= 0.05 && (!kind || k === kind)).sort((a, b) => b[1] - a[1])
  }, [all, reg, kind])
  const title = kind || 'Every plant'
  const statusName = STATUSES.find(([k]) => k === status)?.[1] ?? ''

  const save = async () => {
    setSaved('')
    const head = ['Kind', 'Number', 'Name', 'Where', 'How many', 'Planted on', 'Age', 'Status', 'To check', 'Height (m)', 'Height on', 'Last noted',
      `Harvest ${year} (kg)`, 'Harvest all years (kg)', 'Variety', 'Came from']
    const body = shown.map((p) => [p.kind, p.number, p.nickname, p.area, p.count, p.planted_on, age(p.planted_on, p.ended_on), statusText(p), p.to_check ? 'yes' : '',
      p.height_m, p.height_on, p.last_noted?.slice(0, 10), p.harvest_kg_year || '', p.harvest_kg || '', p.variety, p.source])
    try {
      const r = await exportMap(settings, `plants-${(kind || 'all').toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${localDay(new Date())}`, 'csv', csv([head, ...body]))
      setSaved(r.saved.replace(/^\/Users\/[^/]+/, '~'))
    } catch (e) { setSaved((e as Error).message) }
  }

  return (
    <>
      <section className="report-controls no-print rp-opts pr-opts">
        <div className="pr-filters">
          <label>Kind
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">Every kind{reg ? ` (${kinds.reduce((a, [, n]) => a + n, 0)} living)` : ''}</option>
              {kinds.map(([k, n]) => <option key={k} value={k}>{k} ({n})</option>)}
            </select>
          </label>
          <label>Where
            <select value={area} onChange={(e) => setArea(e.target.value)}>
              <option value="">The whole farm</option>
              {areas.map((a) => <option key={a} value={a}>{a}</option>)}
            </select>
          </label>
          <label>Harvests in
            <select value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {Array.from({ length: 6 }, (_, i) => thisYear - i).map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
          </label>
        </div>
        <div className="years" role="radiogroup" aria-label="How they're doing">
          {STATUSES.map(([k, t]) => (
            <button key={k} role="radio" aria-checked={status === k} className={status === k ? 'chip on' : 'chip'} onClick={() => setStatus(k)}>{t}</button>
          ))}
        </div>
        <div className="custom">
          <label className="check"><input type="checkbox" checked={showName} onChange={(e) => setShowName(e.target.checked)} /> Show the farm's name</label>
          <button className="solid" onClick={printPage} disabled={regYear !== year}>Save as PDF</button>
          <button className="ghost" onClick={save} disabled={!shown.length || regYear !== year}>Save as a spreadsheet</button>
        </div>
        {saved && <p className="hint">Saved: {saved}</p>}
        <p className="hint">Threatened species are never on a report.</p>
        {err && <p className="err">{err}</p>}
      </section>

      {regYear !== year && !err && <p className="hint no-print">Reading the plants…</p>}
      {reg && regYear === year && (
        <article className="report plants-report">
          {kind && <button type="button" className="ghost no-print pr-back" onClick={() => { setKind(''); toTop() }}>‹ Every kind</button>}
          <header className="r-head">
            <span className="mark" aria-hidden>❦</span>
            <div>
              <p className="eyebrow">{showName && data.farm ? data.farm : 'Our farm'} · Farm Stories · plants</p>
              <h1 className="serif">{title}{area ? ` in ${area}` : ''}</h1>
              <p className="pr-sub">{statusName} · {nice(localDay(new Date()))}</p>
            </div>
          </header>

          <section className="r-numbers">
            <div className="t-green"><i aria-hidden>🌳</i><b>{living}</b><span>living</span></div>
            <div className="t-amber"><i aria-hidden>🥀</i><b>{stressed}</b><span>looking stressed</span></div>
            <div className="t-lime"><i aria-hidden>🌱</i><b>{kind ? shown.length : byKind.length}</b><span>{kind ? (shown.length === 1 ? 'plant listed' : 'plants listed') : 'kinds'}</span></div>
            <div className="t-blue"><i aria-hidden>🧺</i><b>{kgYear ? kg(kgYear) : '—'}</b><span>harvested in {year} from named plants</span></div>
          </section>
          {unnamed.length > 0 && <p className="hint">{area
            ? 'Harvests written down for a crop, and not for named plants, are not counted here.'
            : <>Another <b>{kg(unnamed.reduce((n, [, x]) => n + x, 0))}</b> picked in {year} {kind ? 'is written down for the crop' : 'is written down for a crop'}, not for named plants{kind ? '' : `: ${unnamed.slice(0, 5).map(([k, x]) => `${k} ${kg(x)}`).join(', ')}${unnamed.length > 5 ? ' and others' : ''}`}. All of it is under Harvests.</>}</p>}

          <WhereMap data={data} plants={shown} />

          {!kind && byKind.length > 1 && (
            <>
              <h2 className="serif pr-h">Each kind</h2>
              <div className="pr-scroll"><table className="pr-table pr-kinds">
                <thead><tr><th>Kind</th><th className="num">Living</th><th className="num">Stressed</th><th className="num">To check</th><th className="num">Gone</th><th>First planted</th><th className="num">Tallest</th><th className="num">Harvest {year}</th><th className="num">All years</th></tr></thead>
                <tbody>
                  {byKind.map((r) => (
                    <tr key={r.kind} onClick={() => { setKind(r.kind); toTop() }} className="pr-click" title={`Only ${r.kind}`}>
                      <td><b>{r.kind}</b></td><td className="num">{r.living || ''}</td><td className="num">{r.stressed || ''}</td><td className="num">{r.check || ''}</td>
                      <td className="num">{r.gone || ''}</td><td>{r.first ? nice(r.first) : ''}</td><td className="num">{r.tallest != null ? heightText(r.tallest, u.length === 'ft' ? 'ft' : 'm') : ''}</td>
                      <td className="num">{r.kgYear ? kg(r.kgYear) : ''}</td><td className="num">{r.kg ? kg(r.kg) : ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            </>
          )}

          <h2 className="serif pr-h">{shown.length ? `The ${shown.length === 1 ? 'plant' : `${shown.length} plants`}` : 'No plants match'}</h2>
          {shown.length > 0 && (
            <div className="pr-scroll"><table className="pr-table">
              <thead><tr><th className="num">No.</th>{!kind && <th>Kind</th>}<th>Name</th><th>Where</th><th className="num">How many</th><th>Planted</th><th>How it's doing</th><th className="num">Height</th><th className="num">Harvest {year}</th></tr></thead>
              <tbody>
                {shown.map((p) => (
                  <tr key={p.uid}>
                    <td className="num">{p.number != null ? `#${p.number}` : ''}</td>
                    {!kind && <td>{p.kind}</td>}
                    <td>{p.nickname ?? ''}{p.variety && <span className="faint">{p.nickname ? ' · ' : ''}{p.variety}</span>}</td>
                    <td>{p.area ?? ''}</td>
                    <td className="num">{p.count}</td>
                    <td>{p.planted_on ? <>{nice(p.planted_on)}<span className="faint"> · {age(p.planted_on, p.ended_on)}</span></> : <span className="faint">not known</span>}</td>
                    <td><span className={`pr-st ${statusClass(p)}`}>{statusText(p)}</span>{p.to_check && <span className="pr-check">to check</span>}</td>
                    <td className="num">{p.height_m != null ? heightText(p.height_m, u.length === 'ft' ? 'ft' : 'm') : ''}</td>
                    <td className="num">{p.harvest_kg_year ? kg(p.harvest_kg_year) : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}

          <footer className="r-foot">
            <p><b>How we know.</b> Each plant's story in the farm file: when it was planted, its heights and how it looked when measured, and the harvests
              written down. “To check on the ground” marks plants carried over from an older record that nobody has seen since. Threatened species are never named.</p>
            <p>Made with Farm Stories on {nice(localDay(new Date()))}.</p>
          </footer>
        </article>
      )}
    </>
  )
}

/** Where the plants grow: the farm's areas as faint outlines and each plant as a dot, coloured by how it's doing. */
function WhereMap({ data, plants }: { data: FarmData; plants: RegisterPlant[] }) {
  const view = useMemo(() => {
    const want = new Map(plants.map((p) => [p.uid, statusClass(p)]))
    const dots: [number, number, string][] = []
    for (const f of data['spots.geojson'].features) {
      const pr = f.properties as Record<string, unknown>
      const st = want.get(String(pr.planting_uid ?? pr.last_planting_uid ?? ''))     // a gone plant is only its spot's last one
      if (!st || f.geometry?.type !== 'Point') continue
      const [x, y] = (f.geometry as GeoJSON.Point).coordinates
      dots.push([x, y, st])
    }
    const rings: number[][][] = []
    for (const f of data['areas.geojson'].features) {
      const g = f.geometry as GeoJSON.Geometry | null
      if (!g) continue
      if (g.type === 'Polygon') rings.push(g.coordinates[0])
      else if (g.type === 'MultiPolygon') for (const p of g.coordinates) rings.push(p[0])
    }
    const pts = [...rings.flat(), ...dots.map(([x, y]) => [x, y])]
    if (!dots.length || !pts.length) return null
    let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity]
    for (const [x, y] of pts) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y) }
    const kx = Math.cos(((y0 + y1) / 2) * Math.PI / 180)
    const W = 1000, wDeg = Math.max((x1 - x0) * kx, 1e-6), hDeg = Math.max(y1 - y0, 1e-6)
    const H = Math.min(420, Math.max(180, (W * hDeg) / wDeg))
    const s = Math.min((W - 20) / wDeg, (H - 20) / hDeg)
    const ox = (W - wDeg * s) / 2, oy = (H - hDeg * s) / 2
    const P = (x: number, y: number): [number, number] => [ox + (x - x0) * kx * s, H - oy - (y - y0) * s]
    return {
      W, H,
      paths: rings.map((r) => r.map(([x, y], i) => `${i ? 'L' : 'M'}${P(x, y).map((v) => v.toFixed(1)).join(' ')}`).join('') + 'Z'),
      dots: dots.map(([x, y, st]) => [...P(x, y), st] as [number, number, string]),
    }
  }, [data, plants])
  if (!view) return null
  return (
    <figure className="pr-map">
      <svg viewBox={`0 0 ${view.W} ${view.H}`} role="img" aria-label="Where these plants grow on the farm">
        {view.paths.map((d, i) => <path key={i} d={d} />)}
        {view.dots.map(([x, y, st], i) => <circle key={i} cx={x} cy={y} r={view.dots.length > 150 ? 5 : 7} className={st} />)}
      </svg>
      <figcaption>
        <span><i className="well" />growing well</span><span><i className="stressed" />stressed</span><span><i className="planned" />planned</span><span><i className="dead" />gone</span>
      </figcaption>
    </figure>
  )
}
