// Soil and water, the parts that close the loop: water tests, what fed the soil, and what to grow where. Every number
// on "What to grow" says where it came from: the farm's own tests and station, or an estimate from public maps.
import { useEffect, useState } from 'react'
import { fetchSoilEstimate, getSoilAdvice, type Settings } from './farm'
import { niceDay, RecordForm, removeRecord, today, useBook, usePlaces, useWork, type Field } from './Register'
import { Gauge, range, val, type Value } from './Soil'
import { fmt, useUnits } from './lib/units'

/** The app's formatters for the units chosen in Settings › Units (the farm keeps metric). */
type Fmt = ReturnType<typeof fmt>
/** "500–1,000 mm" from "500 mm" and "1,000 mm": the unit said once. */
const fromTo = (a: string, b: string) => {
  const unit = b.replace(/^[-\d.,\s\u00a0\u202f]+/, '')
  return `${unit && a.endsWith(unit) ? a.slice(0, -unit.length).trim() : a}–${b}`
}

type Src = 'test' | 'farm_test' | 'area_test' | 'estimate' | 'station' | 'nasa' | 'water_test' | null
type Factor = { key: string; label: string; status: 'suits' | 'care' | 'poor'; said: string; source: Src; fix: string
  n?: { value: number; lo?: number; hi?: number; unit: string; when?: string } }
type Fit = { name: string; sci: string; group: string; icon: string; season: string
  life?: string; form?: string; stays?: 'season' | 'years'; life_note?: string | null; status: 'good' | 'care' | 'poor' | 'unknown'; sow: string | null; factors: Factor[]
  note: string; legume: boolean; shade: string; unknown: string[] }
type SoilVal = { label: string; unit: string; value: number; status?: string; range90?: [number, number]; square?: [number, number] }
type Soil = { source: Src; words: string; line?: string; nutrients_line?: string; credit?: string; day?: string; fetched_at?: string
  values: Record<string, SoilVal>; texture: string | null; texture_source?: string; texture_line?: string; of_area?: string | null; inside?: string; same_name?: string
  partial?: boolean; tested_parts?: string[]; untested_parts?: string[] }
type Place = { uid: string | null; name: string; label: string; kind: string | null; soil: Soil; water: { day: string; source: string | null; ec: number | null; ph: number | null } | null
  fed: { day: string; what: string; qty: number | null; unit: string | null }[]; fed_words: string; trust: 'own' | 'partly' | 'estimate' | 'none'; fits: Fit[]
  counts: { good: number; care: number; poor: number; unknown?: number }; tested_areas: string[] }
type Advice = { areas: Place[]; climate: { source: Src; words: string; line: string; rain_mm: number[] | null; temp_c: number[] | null }
  estimate: boolean; estimate_credit: string; ground_rule: string
  compare: { values: Record<string, SoilVal>; texture: string | null; fetched_at?: string; words: string } | null; next: (string | { text: string; day: string })[]; crops: number; fed_days: number }

const SHORT: Record<string, string> = { test: 'your soil test', farm_test: 'your farm soil test', area_test: 'your soil test', estimate: 'estimate',
  station: 'your station', nasa: 'NASA average', water_test: 'your water test' }
const MON = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D']
const MONTH = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const TRUST = { own: 'From your own records', partly: 'Partly your records, partly estimated', estimate: 'Estimated from public maps',
  none: 'No soil or weather numbers yet' }
const TRUST_ICON = { own: '✅', partly: '🗺️', estimate: '🗺️', none: '❔' }
/** "a", "a and b", "a, b and c". */
const and = (xs: string[]) => xs.length < 2 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`
const STATUS = { good: 'Good fit', care: 'With care', poor: 'Not suited' }
const ICON: Record<string, string> = { ph: '🧪', texture: '🪨', rain: '🌧️', warmth: '🌡️', cold: '❄️', salt: '🧂', water: '💧', feed: '🌿' }
const isEst = (s: Src) => s === 'estimate' || s === 'nasa'
const AREA_KEY = 'fs.growArea'

/** Where a number came from: a quiet dot (green: the farm's own; hollow ochre: an estimate), named on hover and for
 *  screen readers. */
function From({ s, word }: { s: Src; word?: boolean }) {
  if (!s) return null
  return <span className={`src ${isEst(s) ? 'est' : 'own'}`} title={`From ${SHORT[s] ?? s}`}>
    <i aria-hidden />{word ? SHORT[s] ?? s : <span className="sr">from {SHORT[s] ?? s}</span>}</span>
}

/** A tile in the My farm style: an icon, the number, what it is, and where it came from. */
function GTile({ icon, value, label, sub, src, tone, i }: { icon: string; value: string; label: string; sub?: string; src?: Src; tone: string; i: number }) {
  return <div className={`g-tile ${tone} ${isEst(src ?? null) ? 'is-est' : ''}`} style={{ ['--i' as string]: i }}>
    <span className="g-ico" aria-hidden>{icon}</span><b>{value}</b><span>{label}</span>{sub && <em>{sub}</em>}<From s={src ?? null} word /></div>
}

/** Twelve months of rain as small bars, with a caption, and the numbers as a list for screen readers. */
function Months({ rain, temp, u }: { rain: number[]; temp: number[]; u: Fmt }) {
  const max = Math.max(1, ...rain)
  const said = (i: number) => `${MONTH[i]}: ${u.rain(rain[i])} of rain, ${u.temp(temp[i])}`
  return <figure className="g-months-fig">
    <figcaption>Rain each month ({u.rainU === 'in' ? 'inches' : 'mm'})</figcaption>
    <div className="g-months" aria-hidden>
      {rain.map((r, i) => <div key={i} title={said(i)}>
        <span className="bar"><i style={{ height: `${Math.max(3, (100 * r) / max)}%`, ['--i' as string]: i }} /></span><small>{MON[i]}</small></div>)}
    </div>
    <ul className="sr">{rain.map((_, i) => <li key={i}>{said(i)}</li>)}</ul>
  </figure>
}

function tone(v: SoilVal | undefined): string {
  return v?.status === 'low' || v?.status === 'high' ? 'warm' : 'earth'
}

/** A row's words after its label, written here from the engine's numbers in the units chosen in Settings, so they read
 *  as the tiles do ("2,322 mm", or "91 in"); a row with no numbers as the engine said it. */
function rowWords(x: Factor, u: Fmt): string {
  const n = x.n
  if (!n) return x.said
  const one = n.unit === 'mm' ? u.rain : n.unit === '°C' ? u.temp : val
  const likes = n.lo != null && n.hi != null ? ` · likes ${fromTo(one(n.lo), one(n.hi))}` : ''
  if (x.key === 'ph') return `${val(n.value)}${likes}`
  if (x.key === 'rain') return `${u.rain(n.value)} ${n.when ?? ''}${likes}`
  if (x.key === 'warmth') return `${u.temp(n.value)} on average ${n.when ?? ''}${likes}`
  if (x.key === 'cold') return `${u.temp(n.value)} in the coldest month`
  return x.said
}

/** A crop as a card: its picture, a fit meter, one short row per thing that matters, and what would help. */
const FORM_ICON: Record<string, string> = { tree: '🌳', palm: '🌴', shrub: '🪴', climber: '🧗', herb: '🌿', grass: '🌾', 'ground cover': '🍃' }
/** The page's plant-form chips: palms go with trees, grasses and ground cover with herbs. */
const FORMS = [['tree', '🌳 Trees & palms', ['tree', 'palm']], ['shrub', '🪴 Shrubs', ['shrub']], ['climber', '🧗 Climbers', ['climber']],
  ['herb', '🌾 Herbs & grasses', ['herb', 'grass', 'ground cover']]] as const
const SPANS = [['season', '🌱 Annuals', 'one season in the ground'], ['years', '🌳 Perennials', 'stays for years']] as const
const LIFE_KEY = 'fs.growLife'
const FORM_KEY = 'fs.growForm'

function CropCard({ f, i, u }: { f: Fit; i: number; u: Fmt }) {
  const [open, setOpen] = useState(false)
  const n = f.factors.length || 1
  const pct = Math.round((100 * (f.factors.filter((x) => x.status === 'suits').length + 0.5 * f.factors.filter((x) => x.status === 'care').length)) / n)
  const fixes = f.factors.filter((x) => x.fix)
  // The rows shown: a legume's "adds nitrogen" is said by its tag instead. Estimates are counted among these only.
  const rows = f.factors.filter((x) => x.key !== 'feed' || x.status !== 'suits')
  const est = rows.filter((x) => isEst(x.source)).length
  return (
    <li className={`crop-card c-${f.status}`} style={{ ['--i' as string]: Math.min(i, 12) }}>
      <div className="cc-top">
        <span className={`cc-pic g-${f.group.replace(/\s+/g, '-')}`} aria-hidden>{f.icon}</span>
        <div className="cc-name"><b>{f.name}</b><i>{f.sci}</i></div>
        <span className="cc-meter" role="img" aria-label={`Fits ${pct}%`} title={`${pct}% of what it needs is here`}><svg viewBox="0 0 36 36" aria-hidden>
          <circle className="bg" cx="18" cy="18" r="15.5" /><circle className="fg" cx="18" cy="18" r="15.5" style={{ ['--p' as string]: pct }} /></svg>
          <small aria-hidden>{pct}%</small></span>
      </div>
      <div className="cc-tags">
        {f.sow && <span className="cc-tag">📅 sow around {f.sow}</span>}{f.form && <span className="cc-tag" title={f.life_note ?? undefined}>{FORM_ICON[f.form] ?? '🌿'} {f.form}{f.stays ? ` · ${f.stays === 'season' ? 'grown for one season' : 'stays for years'}` : ''}</span>}
        {f.legume && <span className="cc-tag feeds">🌱 feeds the soil</span>}{f.shade === 'shade' && <span className="cc-tag">⛅ likes shade</span>}
      </div>
      <ul className="cc-rows">{rows.map((x) => (
        <li key={x.key} className={`r-${x.status}`}>
          <span className="r-mark" aria-hidden>{x.status === 'care' ? '⚠' : x.status === 'poor' ? '✕' : ''}</span>
          <span className="r-ico" aria-hidden>{ICON[x.key] ?? '•'}</span>
          <span className="r-text">{x.status !== 'suits' && <span className="sr">{x.status === 'care' ? 'needs care: ' : 'not suited: '}</span>}
            <span className="r-lab">{x.label}</span> <span className="r-said">{rowWords(x, u)}</span></span>
          <From s={x.source} /></li>))}</ul>
      {fixes.length > 0 && (open || f.status !== 'good'
        ? <ul className="cc-fix">{fixes.map((x) => <li key={x.key}>→ {x.fix}</li>)}</ul> : null)}
      <p className="cc-note">{f.note}</p>
      {f.unknown.length > 0 && <p className="cc-unknown">Not checked yet: {and(f.unknown)}.</p>}
      <div className="cc-foot">
        {est > 0 && <span className="cc-est">{est === rows.length ? 'All from estimates' : `${est} of ${rows.length} from estimates`}</span>}
        {fixes.length > 0 && f.status === 'good' && <button className="linkish" onClick={() => setOpen(!open)}>{open ? 'Less' : 'What would help'}</button>}
      </div>
    </li>
  )
}

/** Your test beside the public map. The map never replaces a number the test gives; only a texture the test lacks is
 *  taken from it, and the page says so. What only the map gives is listed under the table, not as empty rows. */
function Compare({ own, map }: { own: Soil; map: NonNullable<Advice['compare']> }) {
  const rows: [string, string, string][] = [['ph', '🧪', 'pH'], ['oc_pct', '🍂', 'Organic carbon'], ['n_total', '🌿', 'Total nitrogen'],
    ['cec', '🧲', 'Holds nutrients (CEC)'], ['clay', '🟫', 'Clay'], ['sand', '⏳', 'Sand']]
  const show = (v?: SoilVal) => v ? `${val(v.value)}${v.unit && v.unit !== '' ? (v.unit === '%' ? '%' : ' ' + v.unit) : ''}` : '—'
  const likely = (b?: SoilVal) => b?.range90 && <small> (likely {val(b.range90[0])}–{val(b.range90[1])})</small>
  const ownTex = own.texture_source === 'estimate' ? null : own.texture
  const both = rows.filter(([key]) => own.values[key])
  const mapOnly = rows.filter(([key]) => !own.values[key] && map.values[key])
  return (
    <div className="g-compare">
      <p className="hint">{map.words}</p>
      {(both.length > 0 || ownTex) && <table><thead><tr><th></th><th>Your test</th><th>Public map</th></tr></thead>
        <tbody>
          {both.map(([key, icon, label]) => {
            const a = own.values[key]; const b = map.values[key]
            const far = a && b && b.range90 && (a.value < b.range90[0] || a.value > b.range90[1])
            return <tr key={key}><th scope="row">{icon} {label}</th><td><b>{show(a)}</b></td>
              <td>{show(b)}{likely(b)}{far && <small className="far"> · yours is outside it</small>}</td></tr>
          })}
          {ownTex && <tr><th scope="row">🪨 Texture</th><td><b>{ownTex}</b></td><td>{map.texture ?? '—'}</td></tr>}
        </tbody></table>}
      {(mapOnly.length > 0 || (!ownTex && map.texture)) && <>
        <p className="g-also">The map also says:</p>
        <ul className="g-also-list">
          {mapOnly.map(([key, icon, label]) => <li key={key}>{icon} {label}: <b>{show(map.values[key])}</b>{likely(map.values[key])}</li>)}
          {!ownTex && map.texture && <li>🪨 Texture: <b>{map.texture}</b>{own.texture_source === 'estimate' ? <small> (used here, as your test gives none)</small> : null}</li>}
        </ul></>}
    </div>
  )
}

export function WhatToGrow({ settings }: { settings: Settings }) {
  const [A, setA] = useState<Advice | null>(null)
  const [err, setErr] = useState('')
  // Which button asked the public soil map: only that one says it is waiting.
  const [busy, setBusy] = useState<'' | 'compare' | 'fetch' | 'again'>('')
  const [areaUid, setAreaUid] = useState<string>(() => localStorage.getItem(AREA_KEY) ?? '')
  const [show, setShow] = useState<'good' | 'care' | 'poor'>('good')
  const [span, setSpan] = useState<string>(() => localStorage.getItem(LIFE_KEY) ?? '')
  const [form, setForm] = useState<string>(() => localStorage.getItem(FORM_KEY) ?? '')
  const pickSpan = (v: string) => { const n = span === v ? '' : v; setSpan(n); localStorage.setItem(LIFE_KEY, n) }
  const pickForm = (v: string) => { const n = form === v ? '' : v; setForm(n); localStorage.setItem(FORM_KEY, n) }
  const [about, setAbout] = useState(false)
  const [cmp, setCmp] = useState(false)
  const u = fmt(useUnits())
  useEffect(() => { getSoilAdvice<Advice>(settings).then(setA).catch((e: Error) => setErr(e.message)) }, [settings])
  const fetchMap = (which: 'compare' | 'fetch' | 'again', then?: () => void) => {
    setBusy(which); setErr('')
    fetchSoilEstimate<Advice>(settings).then((a) => { setA(a); then?.() }).catch((e: Error) => setErr(e.message)).finally(() => setBusy(''))
  }
  const asking = <span role="status">Asking the public soil map… (it can take a few minutes on a slow connection)</span>
  const pickArea = (u: string) => { setAreaUid(u); localStorage.setItem(AREA_KEY, u) }
  if (!A) return <p className="hint">{err || 'Working out what suits each area…'}</p>
  const P = A.areas.find((a) => (a.uid ?? '') === areaUid) ?? A.areas[0]
  const sv = P.soil.values
  const inForm = (f: Fit, v: string) => !v || ((FORMS.find((x) => x[0] === v)?.[2] ?? []) as readonly string[]).includes(f.form ?? '')
  const inSpan = (f: Fit, v: string) => !v || f.stays === v
  const kept = P.fits.filter((f) => inSpan(f, span) && inForm(f, form))
  const fits = kept.filter((f) => f.status === show)
  const inTab = P.fits.filter((f) => f.status === show)
  const cl = A.climate
  const yearRain = cl.rain_mm ? cl.rain_mm.reduce((a, b) => a + b, 0) : null
  const meanT = cl.temp_c ? cl.temp_c.reduce((a, b) => a + b, 0) / 12 : null
  // No soil numbers and no weather: there is nothing to check a crop against, so no crop is shown as a fit.
  const nothing = (P.soil.source === null && !cl.rain_mm) || P.fits.every((f) => f.status === 'unknown')
  const tested = P.tested_areas.map((n) => A.areas.find((a) => (a.label ?? a.name) === n)).filter(Boolean) as Place[]
  const byLabel = (n: string) => A.areas.find((a) => (a.label ?? a.name) === n)
  const links = (ns: string[]) => ns.map((n, j) => { const t = byLabel(n); return <span key={n}>{j ? ', ' : ''}
    {t ? <button className="linkish" onClick={() => pickArea(t.uid ?? '')}>{n}</button> : n}</span> })
  let k = 0
  return (
    <div className="grow">
      <section className="g-hero">
        <div className="g-pick">
          <label><span className="eyebrow">Area</span>
            <select value={P.uid ?? ''} onChange={(e) => pickArea(e.target.value)}>
              {A.areas.map((a) => <option key={a.uid ?? 'farm'} value={a.uid ?? ''}>{a.label ?? a.name}{a.soil.source === 'test' && !a.soil.inside && !a.soil.same_name ? '  · own soil test' : ''}</option>)}</select></label>
          <span className={`trust trust-${P.trust}`}>{TRUST_ICON[P.trust]} {TRUST[P.trust]}</span>
        </div>
        {P.soil.same_name && <p className="g-note ok">🧪 Your soil test for this area is filed under <b>{P.soil.same_name}</b> (it has no shape on the map), so its numbers are used here.</p>}
        {P.soil.partial && <p className="g-note">🧩 <b>Only part of the farm has a soil test:</b> {links(P.soil.tested_parts ?? [])}.
          {(P.soil.untested_parts ?? []).length > 0 && <> No test yet for {links(P.soil.untested_parts ?? [])}.</>} One part's soil
          can be very different from another's, so the whole farm {A.estimate ? <>is shown from the public soil map (an estimate), and each tested part keeps its own numbers: pick it above.</> : <>has no numbers yet. Fetch an estimate from the public soil map for the rest, or pick a tested part above.</>}</p>}
        {P.soil.texture_line && <p className="g-note">🪨 {P.soil.texture_line}</p>}
        {P.soil.inside && <p className="g-note ok">🧪 This area lies in <b>{P.soil.inside}</b>, so {P.soil.inside}'s soil test is used here.</p>}
        {P.soil.source === 'area_test' && <p className="g-note">🧪 The whole farm has no soil test of its own, so it is shown from <b>{P.soil.of_area}</b>'s test.</p>}
        {(P.soil.source === 'estimate' || P.soil.source === null) && !P.soil.partial && tested.length > 0 && <p className="g-note">🧪 {tested.map((t, j) => <span key={t.uid}>{j ? ', ' : ''}
          <button className="linkish" onClick={() => pickArea(t.uid ?? '')}>{t.label ?? t.name}</button></span>)} {tested.length === 1 ? 'has' : 'have'} a soil test of {tested.length === 1 ? 'its' : 'their'} own. This area has none, so it uses the public map.</p>}
        <div className="g-tiles">
          {sv.ph && <GTile i={k++} icon="🧪" value={val(sv.ph.value)} label="soil pH" sub={sv.ph.range90 ? `likely ${val(sv.ph.range90[0])}–${val(sv.ph.range90[1])}` : sv.ph.status === 'low' ? 'acid' : sv.ph.status === 'high' ? 'alkaline' : 'in range'} src={P.soil.source} tone={tone(sv.ph)} />}
          {sv.oc_pct && <GTile i={k++} icon="🍂" value={`${val(sv.oc_pct.value)}%`} label="organic carbon" sub={sv.oc_pct.status === 'low' ? 'low: feed it' : sv.oc_pct.status ? 'good' : undefined} src={P.soil.source} tone={sv.oc_pct.status === 'low' ? 'warm' : 'leaf'} />}
          {P.soil.texture && <GTile i={k++} icon="🪨" value={P.soil.texture} label="texture" src={P.soil.texture_source === 'estimate' ? 'estimate' : P.soil.source} tone="earth" />}
          {(sv.n || sv.p || sv.k) && <GTile i={k++} icon="🌿" value={['n', 'p', 'k'].map((x) => sv[x] ? (sv[x].status === 'low' ? '↓' : sv[x].status === 'high' ? '↑' : '✓') : '–').join(' ')} label="N · P · K" sub={['n', 'p', 'k'].filter((x) => sv[x]?.status === 'low').map((x) => x.toUpperCase()).join(', ') ? `low in ${['n', 'p', 'k'].filter((x) => sv[x]?.status === 'low').map((x) => x.toUpperCase()).join(', ')}` : 'enough'} src={P.soil.source} tone="leaf" />}
          {sv.n_total && <GTile i={k++} icon="🌿" value={`${val(sv.n_total.value)} g/kg`} label="total nitrogen" sub="not the labs' available N" src={P.soil.source} tone="leaf" />}
          {sv.cec && <GTile i={k++} icon="🧲" value={val(sv.cec.value)} label="holds nutrients (CEC)" src={P.soil.source} tone="earth" />}
          {yearRain != null && <GTile i={k++} icon="🌧️" value={u.rain(Math.round(yearRain))} label="rain in a year" src={cl.source} tone="sky" />}
          {meanT != null && <GTile i={k++} icon="🌡️" value={u.temp(meanT)} label="average warmth" sub={cl.temp_c ? `${fromTo(u.temp(Math.min(...cl.temp_c)), u.temp(Math.max(...cl.temp_c)))} through the year` : ''} src={cl.source} tone="sun" />}
          <GTile i={k++} icon="💧" value={P.water?.ec != null ? `${val(P.water.ec)} dS/m` : 'no test'} label={P.water ? `salt in the ${P.water.source ?? ''} water`.replace('  ', ' ') : 'water'} sub={P.water ? (P.water.ec != null && P.water.ec > 0.7 ? 'salty for some crops' : 'fine for crops') : 'add one under Water tests'} src={P.water ? 'water_test' : null} tone="sky" />
          <GTile i={k++} icon="🐦" value={P.fed.length ? `${P.fed.length}×` : 'none'} label="fed in the last 12 months" sub={P.fed_words || 'compost, manure, droppings…'} tone="leaf" />
        </div>
        {cl.rain_mm && cl.temp_c && <Months rain={cl.rain_mm} temp={cl.temp_c} u={u} />}
        <div className="g-hero-foot">
          {P.soil.day && <span className="hint">🧪 Soil tested {niceDay(P.soil.day)}{P.soil.source === 'farm_test' && P.uid ? ' (a sample of the whole farm)' : ''}</span>}
          {P.soil.source === 'estimate' && <button className="linkish" onClick={() => setAbout(!about)}>ⓘ About this estimate</button>}
          {P.soil.source !== 'estimate' && P.soil.source !== null && <button className="linkish" aria-expanded={cmp} disabled={!!busy}
            onClick={() => A.compare ? setCmp(!cmp) : fetchMap('compare', () => setCmp(true))}>{busy === 'compare' ? asking : <>⚖️ {cmp ? 'Hide the comparison' : 'Compare with the public soil map'}</>}</button>}
          {!A.estimate && <button className="ghost small" disabled={!!busy} onClick={() => fetchMap('fetch')}>{busy === 'fetch' ? asking : '🗺️ Fetch an estimate from the public soil map'}</button>}
          {A.estimate && P.soil.source === 'estimate' && <button className="ghost small" disabled={!!busy} onClick={() => fetchMap('again')}>{busy === 'again' ? asking : 'Fetch it again'}</button>}
        </div>
        {cmp && A.compare && P.soil.source !== 'estimate' && P.soil.source !== null && <Compare own={P.soil} map={A.compare} />}
        {(about || (P.soil.source === null && !nothing)) && <div className="g-about">{P.soil.line && <p>{P.soil.line}</p>}{P.soil.nutrients_line && <p className="hint">{P.soil.nutrients_line}</p>}
          <p className="hint">{cl.line}</p></div>}
      </section>
      {err && <p className="err">{err}</p>}
      {nothing ? <section className="fcard empty-state g-nothing">
        <p><b>Not enough to go on yet.</b> Add a soil test, or fetch the public soil map's estimate, and open the Weather page
          once with internet. Then each crop is checked against your land.</p></section> : <>
      <div className="g-bar">
        <div className="seg" role="tablist">{(['good', 'care', 'poor'] as const).map((s) => <button key={s} role="tab" aria-selected={show === s} className={show === s ? 'on' : ''} onClick={() => setShow(s)}>
          {s === 'good' ? '🌟' : s === 'care' ? '🛠️' : '🚫'} {STATUS[s]} <small>{kept.filter((f) => f.status === s).length}</small></button>)}</div>
        <span className="g-legend"><From s="test" word /> <From s="estimate" word /></span>
      </div>
      <div className="g-chips" role="group" aria-label="Show only">
        {SPANS.map(([v, label, hint]) => <button key={v} className={`chip${span === v ? ' on' : ''}`} aria-pressed={span === v} title={hint}
          onClick={() => pickSpan(v)}>{label} <small>{inTab.filter((f) => inSpan(f, v) && inForm(f, form)).length}</small></button>)}
        <span className="g-chips-gap" aria-hidden />
        {FORMS.map(([v, label]) => <button key={v} className={`chip${form === v ? ' on' : ''}`} aria-pressed={form === v}
          onClick={() => pickForm(v)}>{label} <small>{inTab.filter((f) => inForm(f, v) && inSpan(f, span)).length}</small></button>)}
        {(span || form) && <button className="linkish" onClick={() => { pickSpan(span); pickForm(form) }}>Show all</button>}
      </div>
      {fits.length === 0 ? <p className="hint">{span || form ? 'None of these here: try another filter or tab.' : 'None here.'}</p>
        : <ul className="crop-grid" key={`${P.uid}-${show}-${span}-${form}`}>{fits.map((f, i) => <CropCard key={f.name} f={f} i={i} u={u} />)}</ul>}
      </>}
      <section className="fcard g-next">
        <h2 className="serif">🌱 For better advice</h2>
        <ul>{A.next.map((n, j) => <li key={j}>{typeof n === 'string' ? n : n.text.replace('{day}', niceDay(n.day))}</li>)}</ul>
        <p className="hint">{A.ground_rule} {A.crops} crops are in the list. {A.estimate ? A.estimate_credit + '.' : ''}
          {cl.source === 'station' ? ' Weather: your own weather station.' : cl.source === 'nasa' ? ' Weather: NASA POWER (public domain).' : ''}</p>
      </section>
    </div>
  )
}

type WTest = { uid: string; day: string | null; source: string | null; spot_uid: string | null; area_uid: string | null; spot: string | null; place: string | null
  doc_uid: string | null; lab: string | null; kit: boolean; notes: string | null; values: Value[]; flags: string[] }
type WaterList = { tests: WTest[]; params: { key: string; label: string; unit: string }[]; how: string }
const WCOLS = ['ph', 'ec', 'tds']
const SOURCES = ['borewell', 'open well', 'pond', 'tank', 'rain tank', 'stream', 'canal', 'tap', 'other']

export function WaterTests({ settings }: { settings: Settings }) {
  const { data: W, err, load } = useWork<WaterList>(settings, 'water_tests')
  const places = usePlaces(settings)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  if (!W) return <p className="hint">{err || 'Loading…'}</p>
  const fields: Field[] = [
    { key: 'day', label: 'Tested on', type: 'date', required: true },
    { key: 'source', label: 'Water from', type: 'select', choices: SOURCES.map((s) => [s, s[0].toUpperCase() + s.slice(1)]) },
    { key: 'spot_uid', label: 'Which one on the map', type: 'water' }, { key: 'area_uid', label: 'The area it waters', type: 'area' },
    { key: 'lab', label: 'Lab (or kit)', attr: true }, { key: 'kit', label: 'A home kit or meter, not a lab', type: 'bool', attr: true },
    ...W.params.map((p) => ({ key: p.key, label: `${p.label}${p.unit ? ` (${p.unit})` : ''}`, type: 'number', step: 'any', attr: !WCOLS.includes(p.key) } as Field)),
    { key: 'notes', label: 'Notes', type: 'notes', attr: true },
  ]
  const edit = (t: WTest) => {
    const v = Object.fromEntries(t.values.map((x) => [x.key, x.value]))
    setForm({ uid: t.uid, day: t.day, source: t.source, spot_uid: t.spot_uid, area_uid: t.area_uid, ...Object.fromEntries(WCOLS.map((k) => [k, v[k] ?? null])),
      attrs: { lab: t.lab, kit: t.kit, notes: t.notes, ...Object.fromEntries(Object.entries(v).filter(([k]) => !WCOLS.includes(k))) } })
  }
  return (
    <>
      <div className="row no-print soil-actions"><button className="primary" onClick={() => setForm({ day: today(), attrs: {} })}>Add a water test</button></div>
      {form && <RecordForm settings={settings} kind="water_tests" fields={fields} places={places} start={form} title={form.uid ? 'Change the water test' : 'A water test'}
        onDone={() => { setForm(null); load() }} onCancel={() => setForm(null)} />}
      {W.tests.length === 0 && <section className="fcard empty-state"><p className="serif">No water tests yet.</p>
        <p className="hint">A lab test of the well, borewell or pond (or a TDS meter's reading) shows whether its salt suits salt-shy crops and whether it will clog drippers. What to grow uses it.</p></section>}
      {W.tests.map((t) => (
        <section key={t.uid} className="fcard soil-test">
          <div className="cardhead">
            <h2 className="serif">💧 {t.spot || (t.source ? t.source[0].toUpperCase() + t.source.slice(1) : 'Water')}{t.day ? <small> · {niceDay(t.day)}</small> : null}</h2>
            <span className="ml-act no-print"><button className="ghost small" onClick={() => edit(t)}>Edit</button>
              <button className="ghost small" onClick={() => removeRecord(settings, 'water_tests', t.uid, 'this water test', load)}>Delete</button></span>
          </div>
          <p className="hint">{[t.place ? `waters ${t.place}` : null, t.lab, t.kit ? 'home kit or meter' : null].filter(Boolean).join(' · ')}</p>
          {t.flags.length > 0 && <p className="soil-sum"><b>Watch:</b> {t.flags.join(', ')}.</p>}
          <table className="soil-table">
            <thead><tr><th>Value</th><th className="n">Result</th><th>Unit</th><th>Usual range</th><th /><th>Since last test</th><th>What it means</th></tr></thead>
            <tbody>{t.values.map((v) => (
              <tr key={v.key} className={`s-${v.status}`}>
                <td>{v.label}</td><td className="n"><b>{val(v.value)}</b></td><td>{v.unit}</td><td>{range(v)}</td>
                <td><Gauge v={v} /> <span className={`tag st-${v.status}`}>{v.status === 'ok' ? 'fine' : v.status}</span></td>
                <td>{v.change == null ? '' : v.change === 0 ? 'same' : `${v.change > 0 ? '+' : ''}${val(v.change)}`}</td><td className="hint">{v.advice}</td>
              </tr>))}</tbody>
          </table>
          {t.notes && <p className="as-notes">{t.notes}</p>}
        </section>
      ))}
      <p className="hint">{W.how}</p>
    </>
  )
}

const FEEDS = ['compost', 'vermicompost', 'manure', 'bird droppings', 'bat guano', 'poultry litter', 'green manure', 'mulch', 'chop and drop',
  'wood ash', 'biochar', 'liquid manure', 'lime', 'rock phosphate', 'other']
const UNITS = ['kg', 'baskets', 'bags', 'cart loads', 'tractor loads', 'litres', 'square metres']
const cap = (s: string) => s[0].toUpperCase() + s.slice(1)

export function Feeding({ settings }: { settings: Settings }) {
  const { list, err, load } = useBook(settings, 'fertility_inputs')
  const places = usePlaces(settings)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  if (!list) return <p className="hint">{err || 'Loading…'}</p>
  const area = (u: unknown) => places?.areas.find((a) => a.uid === u)?.name ?? ''
  const fields: Field[] = [
    { key: 'day', label: 'Day', type: 'date', required: true },
    { key: 'what', label: 'What', type: 'select', required: true, choices: FEEDS.map((f) => [f, cap(f)]) },
    { key: 'area_uid', label: 'Where on the farm', type: 'area' },
    { key: 'qty', label: 'How much', type: 'number', step: 'any' },
    { key: 'unit', label: 'In', type: 'select', choices: UNITS.map((u) => [u, u]) },
    { key: 'notes', label: 'Notes', type: 'notes', placeholder: 'Under the jamun where the barbets roost' },
  ]
  return (
    <>
      <div className="row no-print soil-actions"><button className="primary" onClick={() => setForm({ day: today(), what: 'compost' })}>Record a feeding</button></div>
      <p className="hint">What goes onto the land to feed it: compost, manure, mulch, green manure, and what the birds and bats leave under
        their perches and roosts. What to grow counts the last year of it for each area. Compost marked “applied” on the Compost page is counted too: no need to type it twice.</p>
      {form && <RecordForm settings={settings} kind="fertility_inputs" fields={fields} places={places} start={form} title={form.uid ? 'Change the feeding' : 'Feeding the soil'}
        onDone={() => { setForm(null); load() }} onCancel={() => setForm(null)} />}
      {list.rows.length === 0 ? <section className="fcard empty-state"><p className="serif">Nothing recorded yet.</p>
        <p className="hint">Each time compost, manure or mulch goes onto an area, note it here. Birds roosting in a tree feed the ground under it: note that too.</p></section>
        : <section className="fcard"><table className="soil-table">
          <thead><tr><th>Day</th><th>What</th><th>Where</th><th className="n">How much</th><th>Notes</th><th /></tr></thead>
          <tbody>{list.rows.map((r) => (
            <tr key={r.uid}><td>{niceDay(r.day)}</td><td>{cap(String(r.what ?? ''))}</td><td>{area(r.area_uid)}</td>
              <td className="n">{r.qty != null ? `${val(Number(r.qty))} ${String(r.unit ?? '')}` : ''}</td><td className="hint">{String(r.notes ?? '')}</td>
              <td className="no-print"><button className="ghost small" onClick={() => setForm(r)}>Edit</button>
                <button className="ghost small" onClick={() => removeRecord(settings, 'fertility_inputs', r.uid, 'this feeding', load)}>Delete</button></td></tr>))}</tbody>
        </table></section>}
    </>
  )
}
