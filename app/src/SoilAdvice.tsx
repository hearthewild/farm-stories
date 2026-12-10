// Soil and water, the parts that close the loop: water tests, what fed the soil, and what to grow where. Every number
// on "What to grow" says where it came from: the farm's own tests and station, or an estimate from public maps.
import { useEffect, useState } from 'react'
import { fetchSoilEstimate, getSoilAdvice, type Settings } from './farm'
import { niceDay, RecordForm, removeRecord, today, useBook, usePlaces, useWork, type Field } from './Register'
import { Gauge, range, val, type Value } from './Soil'

type Src = 'test' | 'farm_test' | 'estimate' | 'station' | 'nasa' | 'water_test' | null
type Factor = { key: string; label: string; status: 'suits' | 'care' | 'poor'; said: string; source: Src; fix: string }
type Fit = { name: string; sci: string; group: string; season: string; status: 'good' | 'care' | 'poor'; sow: string | null; factors: Factor[]
  note: string; legume: boolean; shade: string; unknown: string[] }
type SoilVal = { label: string; unit: string; value: number; status?: string; range90?: [number, number]; square?: [number, number] }
type Soil = { source: Src; words: string; line?: string; nutrients_line?: string; credit?: string; day?: string; fetched_at?: string
  values: Record<string, SoilVal>; texture: string | null; texture_source?: string }
type Place = { uid: string | null; name: string; kind: string | null; soil: Soil; water: { day: string; source: string | null; ec: number | null; ph: number | null } | null
  fed: { day: string; what: string; qty: number | null; unit: string | null }[]; fed_words: string; trust: 'own' | 'partly' | 'estimate'; fits: Fit[]
  counts: { good: number; care: number; poor: number } }
type Advice = { areas: Place[]; climate: { source: Src; words: string; line: string; rain_mm: number[] | null; temp_c: number[] | null }
  estimate: boolean; estimate_credit: string; ground_rule: string; next: string[]; crops: number; fed_days: number }

const SHORT: Record<string, string> = { test: 'your soil test', farm_test: 'your farm soil test', estimate: 'estimate', station: 'your station',
  nasa: 'NASA average', water_test: 'your water test' }
const MON = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D']
const TRUST = { own: 'From your own records', partly: 'Partly from your records, partly estimated', estimate: 'Estimated from public maps' }
const STATUS = { good: 'Good fit', care: 'Could work with care', poor: 'Not a good fit' }
const MARK = { suits: '✓', care: '~', poor: '✗' }

/** Where a number came from, as a small badge: the farm's own (green) or an estimate (dashed). */
function From({ s }: { s: Src }) {
  if (!s) return null
  return <span className={`src-badge ${s === 'estimate' || s === 'nasa' ? 'est' : 'own'}`}>{SHORT[s] ?? s}</span>
}

export function WhatToGrow({ settings }: { settings: Settings }) {
  const [A, setA] = useState<Advice | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [at, setAt] = useState(0)
  const [showPoor, setShowPoor] = useState(false)
  useEffect(() => { getSoilAdvice<Advice>(settings).then(setA).catch((e: Error) => setErr(e.message)) }, [settings])
  const fetchMap = () => {
    setBusy(true); setErr('')
    fetchSoilEstimate<Advice>(settings).then(setA).catch((e: Error) => setErr(e.message)).finally(() => setBusy(false))
  }
  if (!A) return <p className="hint">{err || 'Working out what suits each area…'}</p>
  const P = A.areas[Math.min(at, A.areas.length - 1)]
  const farm = A.areas[0]
  const sameAsFarm = at > 0 && P.soil.source === farm.soil.source && P.soil.source !== 'test' && !P.fed.length
  const groups = (['good', 'care', 'poor'] as const).map((k) => [k, P.fits.filter((f) => f.status === k)] as const)
  const sv = Object.entries(P.soil.values)
  return (
    <div className="grow">
      <section className="fcard grow-head">
        <div className="grow-pick">
          <label>Area <select value={at} onChange={(e) => setAt(Number(e.target.value))}>
            {A.areas.map((a, i) => <option key={a.uid ?? 'farm'} value={i}>{a.name}{a.soil.source === 'test' ? ' · own test' : ''}</option>)}</select></label>
          <span className={`trust trust-${P.trust}`}>{TRUST[P.trust]}</span>
        </div>
        <div className="grow-facts">
          <div>
            <h3>Soil <From s={P.soil.source} /></h3>
            {sv.length === 0 ? <p className="hint">{P.soil.line}</p> : <ul className="grow-vals">
              {sv.filter(([k]) => ['ph', 'oc_pct', 'ec', 'n', 'p', 'k', 'n_total', 'clay', 'sand', 'cec'].includes(k)).map(([k, v]) => (
                <li key={k} className={v.status ? `s-${v.status}` : ''}><span>{v.label}</span> <b>{val(v.value)}</b>{v.unit ? ` ${v.unit === 'kg/acre' ? 'kg/acre' : v.unit}` : ''}
                  {v.range90 && <small className="hint"> (likely {val(v.range90[0])}–{val(v.range90[1])})</small>}</li>))}
              {P.soil.texture && <li><span>Texture</span> <b>{P.soil.texture}</b>{P.soil.texture_source === 'estimate' && <> <From s="estimate" /></>}</li>}
            </ul>}
            {P.soil.day && <p className="hint">Tested {niceDay(P.soil.day)}{P.soil.source === 'farm_test' && at > 0 ? ': a sample of the whole farm, not of this area' : ''}.</p>}
            {P.soil.source === 'estimate' && <><p className="est-line">{P.soil.line}</p><p className="hint">{P.soil.nutrients_line}</p></>}
            {sameAsFarm && <p className="hint">This area has no soil test of its own, so it gets the same soil numbers as the whole farm.</p>}
            <div className="row no-print">
              {!A.estimate && <button className="ghost small" disabled={busy} onClick={fetchMap}>{busy ? 'Asking SoilGrids… (up to a minute)' : 'Fetch an estimate from the public soil map'}</button>}
              {A.estimate && P.soil.source === 'estimate' && <button className="ghost small" disabled={busy} onClick={fetchMap}>{busy ? 'Asking SoilGrids…' : 'Fetch it again'}</button>}
            </div>
          </div>
          <div>
            <h3>Rain and warmth <From s={A.climate.source} /></h3>
            {A.climate.rain_mm && A.climate.temp_c ? <div className="grow-months-wrap"><table className="grow-months"><tbody>
              <tr><th>mm</th>{A.climate.rain_mm.map((r, i) => <td key={i}>{r}</td>)}</tr>
              <tr><th>°C</th>{A.climate.temp_c.map((t, i) => <td key={i}>{Math.round(t)}</td>)}</tr>
              <tr className="hint"><th />{MON.map((m, i) => <td key={i}>{m}</td>)}</tr></tbody></table></div> : null}
            <p className="hint">{A.climate.line}</p>
          </div>
          <div>
            <h3>Water {P.water && <From s="water_test" />}</h3>
            {P.water ? <p>{P.water.source ? `${P.water.source}: ` : ''}{P.water.ec != null ? `salts ${val(P.water.ec)} dS/m` : ''}{P.water.ph != null ? `, pH ${val(P.water.ph)}` : ''} <small className="hint">({niceDay(P.water.day)})</small></p>
              : <p className="hint">No water test yet. Add one under Water tests to check salt-shy crops.</p>}
            <h3>Fed this year</h3>
            <p className={P.fed_words ? '' : 'hint'}>{P.fed_words || 'Nothing recorded in the last year. Add compost, manure or bird droppings under Feeding the soil.'}</p>
          </div>
        </div>
      </section>
      {err && <p className="err">{err}</p>}
      {groups.map(([k, fits]) => fits.length === 0 ? null : (k === 'poor' && !showPoor)
        ? <p key={k} className="no-print"><button className="ghost small" onClick={() => setShowPoor(true)}>Show the {fits.length} that do not suit</button></p>
        : <section key={k} className={`fcard grow-group g-${k}`}>
          <h2 className="serif">{STATUS[k]} <small>· {fits.length}</small></h2>
          <ul className="grow-fits">{fits.map((f) => (
            <li key={f.name}>
              <div className="fit-head"><b>{f.name}</b> <i className="hint">{f.sci}</i>{f.legume && <span title="Adds nitrogen: feeds the next crop"> 🌱</span>}
                {f.shade === 'shade' && <span title="Grows under trees"> 🌳</span>}
                {f.sow && <span className="tag">sow around {f.sow}</span>}{f.season === 'perennial' && <span className="tag">perennial</span>}</div>
              <ul className="fit-factors">{f.factors.map((x) => (
                <li key={x.key} className={`f-${x.status}`}><span className="mark">{MARK[x.status]}</span> {x.label}: {x.said}
                  <From s={x.source} />{x.fix && <span className="fix"> → {x.fix}</span>}</li>))}</ul>
              {f.unknown.length > 0 && <p className="hint">Not known yet: {f.unknown.join(', ')}.</p>}
              <p className="hint">{f.note}</p>
            </li>))}</ul>
        </section>)}
      <section className="fcard">
        <h2 className="serif">For better advice</h2>
        <ul>{A.next.map((n) => <li key={n}>{n}</li>)}</ul>
        <p className="hint">{A.ground_rule} {A.crops} crops are in the list. {A.estimate ? A.estimate_credit + '.' : ''} Weather without a station: NASA POWER (public domain).</p>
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
