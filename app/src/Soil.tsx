// Soil tests: each lab report's values for a sample, against the lab's normal range, marked low, within range or
// high, with how each moved since the last test of the same place. New reports are typed in (or read in from Farm
// papers) and the report itself can be attached.
import { useState } from 'react'
import { changeBook, uploadDoc, type Settings, type BookRow } from './farm'
import { Feeding, WaterTests, WhatToGrow } from './SoilAdvice'
import { DocChips, niceDay, RecordForm, removeRecord, today, usePlaces, useWork, type Field } from './Register'

export type Value = { key: string; label: string; unit: string; value: number; low: number | null; high: number | null; status: 'low' | 'ok' | 'high'
  lab_range: boolean; change: number | null; advice: string }
type Test = { uid: string; day: string | null; sample: string | null; area_uid: string | null; place: string | null; doc_uid: string | null; doc: string | null
  lab: string | null; report_no: string | null; collected_on: string | null; notes: string | null; texture: string | null; depth_cm: number | null; npk_unit: string; npk: Record<string, number | null>; values: Value[]; low: string[]; high: string[]; missing: string[] }
type Soil = { tests: Test[]; params: { key: string; label: string; unit: string; low: number | null; high: number | null }[]; how: string }

const COLS = ['ph', 'ec', 'oc_pct', 'n', 'p', 'k']
export const val = (x: number) => x.toLocaleString(undefined, { maximumFractionDigits: 2 })
export const range = (v: { low: number | null; high: number | null }) =>
  v.low != null && v.high != null ? `${val(v.low)}–${val(v.high)}` : v.low != null ? `over ${val(v.low)}` : v.high != null ? `under ${val(v.high)}` : '—'

/** Where a value sits against its range, as a small bar: the green band is the normal range. */
export function Gauge({ v }: { v: Value }) {
  const lo = v.low ?? 0, hi = v.high ?? (v.low ?? 1) * 2
  const max = Math.max(hi * 1.5, v.value * 1.1, 1)
  const pct = (x: number) => `${Math.min(100, Math.max(0, (100 * x) / max))}%`
  return (
    <span className="soil-gauge" aria-hidden>
      <span className="band" style={{ left: pct(lo), width: `calc(${pct(v.high ?? max)} - ${pct(lo)})` }} />
      <span className={`dot s-${v.status}`} style={{ left: pct(v.value) }} />
    </span>
  )
}

function SoilTests({ settings }: { settings: Settings }) {
  const { data: S, err, load } = useWork<Soil>(settings, 'soil')
  const places = usePlaces(settings)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [upErr, setUpErr] = useState('')
  if (!S) return <p className="hint">{err || 'Loading…'}</p>
  const fields: Field[] = [
    { key: 'day', label: 'Report date', type: 'date', required: true }, { key: 'collected_on', label: 'Sample taken on', type: 'date', attr: true },
    { key: 'lab', label: 'Lab', attr: true }, { key: 'report_no', label: 'Report number', attr: true },
    { key: 'sample', label: 'Sample (as the report names it)', placeholder: 'Survey number, block' }, { key: 'area_uid', label: 'Where on the farm', type: 'area' },
    { key: 'texture', label: 'Soil texture', type: 'select', attr: true, hint: 'Sandy loam is sandy; clay loam is clayey', choices: [['sandy', 'Sandy (gritty, drains fast)'], ['loamy', 'Loamy (crumbly)'], ['clayey', 'Clayey (sticky when wet)']] },
    { key: 'depth_cm', label: 'Sample depth (cm)', type: 'number', attr: true, placeholder: '15' },
    { key: 'npk_unit', label: 'N, P, K given in', type: 'select', attr: true, choices: [['kg/acre', 'kg per acre'], ['kg/ha', 'kg per hectare']] },
    ...S.params.map((p) => ({ key: p.key, label: `${p.label}${p.unit ? ` (${p.unit === 'kg/acre' ? 'kg' : p.unit})` : ''}`, type: 'number', step: 'any', attr: !COLS.includes(p.key) } as Field)),
    { key: 'notes', label: 'Notes', type: 'notes', attr: true },
  ]
  const keepReport = async (r: BookRow) => {
    if (!file) return
    try { const d = await uploadDoc(settings, file, { kind: 'soil_report', day: String(r.day ?? ''), title: `Soil test ${String(r.day ?? '')}` }); await changeBook(settings, 'soil_tests', r.uid, { doc_uid: d.uid }) } catch (e) { setUpErr(`The soil test is saved, but the report couldn’t be added: ${(e as Error).message}. Choose Edit on the test to add it again.`) }
  }
  const edit = (t: Test) => {
    // N, P and K as the report gives them: its own ranges are kept in the same unit
    const v: Record<string, number | null> = { ...Object.fromEntries(t.values.map((x) => [x.key, x.value])), ...t.npk }
    setUpErr('')
    setForm({ uid: t.uid, day: t.day, sample: t.sample, area_uid: t.area_uid, doc_uid: t.doc_uid, ...Object.fromEntries(COLS.map((k) => [k, v[k] ?? null])),
      attrs: { lab: t.lab, report_no: t.report_no, collected_on: t.collected_on, notes: t.notes, npk_unit: t.npk_unit, texture: t.texture, depth_cm: t.depth_cm,
        ...Object.fromEntries(Object.entries(v).filter(([k]) => !COLS.includes(k))) } })
  }
  return (
    <>
      <div className="row no-print soil-actions"><button className="primary" onClick={() => { setUpErr(''); setForm({ day: today(), attrs: { npk_unit: 'kg/acre' } }) }}>Add a soil test</button></div>
      {upErr && <p className="err" onClick={() => setUpErr('')}>{upErr}</p>}
      {form && <RecordForm settings={settings} kind="soil_tests" fields={fields} places={places} start={form} title={form.uid ? 'Change the soil test' : 'A soil test report'}
        extra={() => <label className="mf-file">The report itself (PDF, photo or spreadsheet, optional)<input type="file" accept="application/pdf,image/*,.xlsx,.xls,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>}
        hasFile={!!file} onMoved={async (r) => { if (r) await keepReport(r); setFile(null) }}
        onDone={async (r) => { await keepReport(r); setFile(null); setForm(null); load() }} onCancel={() => { setForm(null); setFile(null) }} />}
      {S.tests.length === 0 && <section className="fcard empty-state"><p className="serif">No soil tests yet.</p><p className="hint">Type in a lab report's values (or read one in from Farm papers). Each value is checked against the normal range, and later tests show how the soil changed.</p></section>}
      {S.tests.map((t) => (
        <section key={t.uid} className="fcard soil-test">
          <div className="cardhead">
            <h2 className="serif">🧪 {t.place || t.sample || 'Sample'}{t.day ? <small> · {niceDay(t.day)}</small> : null}</h2>
            <span className="ml-act no-print"><button className="ghost small" onClick={() => edit(t)}>Edit</button>
              <button className="ghost small" onClick={() => removeRecord(settings, 'soil_tests', t.uid, 'this soil test', load)}>Delete</button></span>
          </div>
          <p className="hint">{[t.texture ? `${t.texture} soil` : null, t.depth_cm ? `top ${t.depth_cm} cm` : null, t.lab, t.report_no ? `report ${t.report_no}` : null, t.collected_on ? `sample taken ${niceDay(t.collected_on)}` : null,
            t.sample && t.place ? `sample "${t.sample}"` : null].filter(Boolean).join(' · ')}</p>
          {(t.low.length > 0 || t.high.length > 0) && <p className="soil-sum">
            {t.low.length > 0 && <span><b>Low:</b> {t.low.join(', ')}. </span>}{t.high.length > 0 && <span><b>High:</b> {t.high.join(', ')}.</span>}</p>}
          <table className="soil-table">
            <thead><tr><th>Value</th><th className="n">Result</th><th>Unit</th><th>Normal range</th><th /><th>Since last test</th><th>If low</th></tr></thead>
            <tbody>{t.values.map((v) => (
              <tr key={v.key} className={`s-${v.status}`}>
                <td>{v.label}</td><td className="n"><b>{val(v.value)}</b></td><td>{v.unit}</td>
                <td>{range(v)}{v.lab_range ? '' : ' *'}</td><td><Gauge v={v} /> <span className={`tag st-${v.status}`}>{v.status === 'ok' ? 'in range' : v.status}</span></td>
                <td>{v.change == null ? '' : v.change === 0 ? 'same' : `${v.change > 0 ? '+' : ''}${val(v.change)}`}</td><td className="hint">{v.advice}</td>
              </tr>))}</tbody>
          </table>
          {t.missing.length > 0 && <p className="hint">Not in this report: {t.missing.join(', ')}.</p>}
          {t.notes && <p className="as-notes">{t.notes}</p>}
          {t.doc_uid && <DocChips settings={settings} docs={[{ uid: t.doc_uid, title: t.doc || 'The report' }]} />}
        </section>
      ))}
      <p className="hint">{S.how} * the usual range, where the report printed none.</p>
    </>
  )
}

type Tab = 'grow' | 'soil' | 'water' | 'feed'
const TABS: [Tab, string][] = [['grow', 'What to grow'], ['soil', 'Soil tests'], ['water', 'Water tests'], ['feed', 'Feeding the soil']]

/** Soil and water: the farm's soil and water tests, what fed its soil, and what to grow where, from them. */
export function SoilPage({ settings, live }: { settings: Settings; live: boolean }) {
  const [tab, setTab] = useState<Tab>(() => (localStorage.getItem('fs.soilTab') as Tab) || 'grow')
  const pick = (t: Tab) => { setTab(t); localStorage.setItem('fs.soilTab', t) }
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep soil and water records.</p></div>
  return (
    <div className="page soil">
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Soil and water</p><h1 className="serif">{tab === 'grow' ? 'What suits this land.' : tab === 'water' ? 'What is in the water.' : tab === 'feed' ? 'What has fed the soil.' : 'What the soil has, and what it lacks.'}</h1></div>
        <div className="seg no-print" role="tablist">{TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => pick(k)}>{l}</button>)}</div>
      </div>
      {tab === 'grow' && <WhatToGrow settings={settings} />}
      {tab === 'soil' && <SoilTests settings={settings} />}
      {tab === 'water' && <WaterTests settings={settings} />}
      {tab === 'feed' && <Feeding settings={settings} />}
    </div>
  )
}
