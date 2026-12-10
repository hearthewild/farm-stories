// The yearly farm diary, for the organic inspector to read and sign: the year's work month by month, inputs,
// planting material, harvests, the Format-9 checklist with a column for the inspector's remarks, the farmer's
// declaration and signature lines. Printed from the system sheet ("Save as PDF" there for a file copy).
import { useEffect, useState } from 'react'
import { getDiary, type Diary, type Settings } from './farm'
import { printPage } from './Certs'
import type { FarmData } from './types'

const nice = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const short = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
const monthName = (m: string) => new Date(m + '-15T12:00:00').toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
const FIND = { ok: 'Fine', check: 'To confirm', fault: 'Fault' } as const

export function DiaryReport({ data, settings, year, setYear }: { data: FarmData; settings: Settings; year: number; setYear: (y: number) => void }) {
  const [d, setD] = useState<Diary | null>(null)
  const [err, setErr] = useState('')
  const [showName, setShowName] = useState(true)
  const [blank, setBlank] = useState(4)
  useEffect(() => { setD(null); getDiary(settings, year).then((r) => { setD(r); setErr('') }).catch((e: Error) => setErr(e.message)) }, [settings, year])
  const now = new Date().getFullYear()
  const years = d?.checklist.years ?? [now, now - 1, now - 2]
  const ck = d?.checklist
  return (
    <>
      <section className="report-controls no-print rp-opts">
        <div className="years" role="radiogroup" aria-label="Year">
          {years.slice(0, 6).map((y) => <button key={y} role="radio" aria-checked={y === year} className={y === year ? 'chip on' : 'chip'} onClick={() => setYear(y)}>{y}</button>)}
        </div>
        <div className="custom">
          <label className="check"><input type="checkbox" checked={showName} onChange={(e) => setShowName(e.target.checked)} /> Show the farm's name</label>
          <label>Blank lines for harvests <input type="number" min={0} max={12} value={blank} onChange={(e) => setBlank(Math.max(0, Math.min(12, Number(e.target.value) || 0)))} style={{ width: 56 }} /></label>
          <button className="solid" onClick={printPage}>Print or save as PDF</button>
        </div>
        <p className="hint">Print it before the inspection visit. The inspector writes remarks in the last column of the checklist and signs at the end; afterwards, record the signature on Certifications and keep a scan in Farm papers.</p>
        {err && <p className="err">{err}</p>}
      </section>

      {d && ck && (
        <article className="report diary">
          <header className="r-head">
            <span className="mark" aria-hidden>✍</span>
            <div>
              <p className="eyebrow">{showName && data.farm ? data.farm : 'Our farm'} · farm diary for the yearly organic inspection</p>
              <h1 className="serif">Farm diary {d.year}</h1>
            </div>
          </header>

          <table className="dr-facts">
            <tbody>
              <tr><th>Farmer</th><td className="fill" /><th>Certification</th><td>{d.cert ? `${d.cert.name}${d.cert.body ? ` · ${d.cert.body}` : ''}` : '—'}</td></tr>
              <tr><th>Village / place</th><td className="fill" /><th>Certificate no.</th><td>{d.cert?.number ?? ''}</td></tr>
              <tr><th>Total area</th><td>{d.area_ha != null ? `${d.area_ha} ha (${(d.area_ha * 2.471).toFixed(2)} acres)${d.area_from === 'as typed in' ? ', as typed in' : `, from ${d.area_from ?? 'the farm map'}`}` : ''}</td><th>Status</th>
                <td>{d.cert ? `${d.cert.status ?? ''}${d.cert.certified_on ? `, from ${nice(d.cert.certified_on)}` : ''}${d.cert.expires_on ? `, valid to ${nice(d.cert.expires_on)}` : ''}` : ''}</td></tr>
              <tr><th>Period</th><td>1 Jan – 31 Dec {d.year}</td><th>Scope</th><td>{d.cert?.scope ?? ''}</td></tr>
            </tbody>
          </table>

          <section className="r-numbers">
            <div className="t-green"><i aria-hidden>📔</i><b>{d.entries}</b><span>diary entries</span></div>
            <div className="t-lime"><i aria-hidden>🌱</i><b>{d.material.reduce((a, m) => a + m.n, 0)}</b><span>plants put in</span></div>
            <div className="t-amber"><i aria-hidden>♻️</i><b>{d.inputs.length}</b><span>inputs and compost</span></div>
            <div className="t-blue"><i aria-hidden>🧺</i><b>{d.harvests.length}</b><span>harvests written</span></div>
          </section>

          <h2 className="serif">1. The diary, month by month</h2>
          {d.months.length ? d.months.map((m) => (
            <div key={m.month} className="dr-month">
              <h3>{monthName(m.month)}</h3>
              <table className="dr-table">
                <tbody>{m.entries.map((e, i) => (
                  <tr key={i}><td className="d">{short(e.on)}</td><td className="w">{e.what}</td><td>{e.notes}{e.where ? <small> · {e.where}</small> : null}</td><td className="q">{e.qty ?? ''}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )) : <p className="hint">Nothing written in the diary for {d.year}.</p>}

          <h2 className="serif">2. Inputs used</h2>
          {d.inputs.length ? (
            <table className="dr-table"><thead><tr><th>Date</th><th>What</th><th>Details</th><th>Amount</th></tr></thead>
              <tbody>{d.inputs.map((e, i) => <tr key={i}><td className="d">{short(e.on)}</td><td className="w">{e.what}</td><td>{e.notes}</td><td className="q">{e.qty ?? ''}</td></tr>)}</tbody></table>
          ) : <p className="hint">No inputs written in the diary.</p>}
          {d.bought.length > 0 && (
            <>
              <h3>Bought in (from the bills)</h3>
              <table className="dr-table"><thead><tr><th>Date</th><th>What</th><th>Kind</th><th>From</th><th>Amount</th><th>Organic?</th></tr></thead>
                <tbody>{d.bought.map((b, i) => <tr key={i}><td className="d">{short(b.on)}</td><td>{b.what}</td><td>{b.category}</td><td>{b.supplier ?? ''}</td><td className="q">{b.qty ?? ''}</td><td>{b.organic ? 'yes' : b.organic === 0 ? 'no' : ''}</td></tr>)}</tbody></table>
            </>
          )}

          <h2 className="serif">3. Seed and planting material</h2>
          {d.material.length ? <p className="dr-chips">{d.material.map((m) => <span key={m.what}>{m.what} <b>×{m.n}</b></span>)}</p>
            : <p className="hint">Nothing planted in {d.year}.</p>}
          <p className="dr-line">Source of seed and saplings (nursery, own saved seed, untreated?): <span className="fill" /></p>

          <h2 className="serif">4. Crop production</h2>
          <table className="dr-table dr-grid">
            <thead><tr><th>Crop</th><th>Area</th><th>Harvest (written)</th><th>Expected yield</th><th>Used at home</th><th>Sold</th></tr></thead>
            <tbody>
              {d.harvests.map((h, i) => <tr key={i}><td>{h.where ?? ''}</td><td /><td>{short(h.on)}: {h.notes}{h.qty ? ` (${h.qty})` : ''}</td><td /><td /><td>{h.sold ?? ''}</td></tr>)}
              {d.sold.map((x, i) => <tr key={'s' + i}><td>{x.what}</td><td /><td /><td /><td /><td>{short(x.on)}{x.qty ? `: ${x.qty}` : ''}</td></tr>)}
              {Array.from({ length: blank }, (_, i) => <tr key={'b' + i} className="blank"><td /><td /><td /><td /><td /><td /></tr>)}
            </tbody>
          </table>

          <h2 className="serif">5. Inspection checklist <small>({ck.form.replace('PGS-India ', '')})</small></h2>
          <table className="dr-table dr-check">
            <thead><tr><th>#</th><th>Subject</th><th>What the records show</th><th>Fix / farmer's note</th><th className="rem">Inspector's remarks</th></tr></thead>
            <tbody>{ck.subjects.map((s) => {
              const bad = s.items.filter((i) => i.state === 'fault')
              const shown = bad.length ? bad : s.items.filter((i) => i.evidence && i.state !== null).sort((x, y) => (x.state === 'check' ? -1 : 0) - (y.state === 'check' ? -1 : 0)).slice(0, 2)
              return (
                <tr key={s.key} className={s.state}>
                  <td>{s.n}</td>
                  <td><b>{s.title}</b><small className={`st ${s.state}`}>{s.state === 'fault' ? `${s.worst} fault` : FIND[s.state]}</small></td>
                  <td>{shown.length ? shown.map((i) => <p key={i.key}>{bad.length ? `${i.what}. ` : ''}{i.evidence ?? ''}</p>) : <p className="muted">Nothing in the records either way.</p>}</td>
                  <td>{s.plan.length ? s.plan.map((t) => <p key={t.uid}>{t.status === 'done' ? '✓' : '○'} {t.title}{t.done_at ? ` (${short(t.done_at.slice(0, 10))})` : ''}</p>) : null}
                    {s.mark.notes && <p>{s.mark.notes}</p>}{s.mark.status === 'ok' && !bad.length && <p>Marked fine by the farmer.</p>}</td>
                  <td className="rem" />
                </tr>
              )
            })}</tbody>
          </table>
          <p className="hint">{ck.rule}</p>

          {d.flags.length > 0 && (
            <>
              <h2 className="serif">6. Entries to explain</h2>
              <p className="hint">The app found these words for inputs organic rules don't allow. Each may be innocent (a neighbour's field, a product refused): explain beside it.</p>
              <table className="dr-table"><tbody>{d.flags.map((f, i) => <tr key={i}><td className="d">{short(f.at)}</td><td>“{f.words}”</td><td>{f.what}</td><td className="rem" /></tr>)}</tbody></table>
            </>
          )}

          <section className="dr-sign">
            <h2 className="serif">Declaration</h2>
            <p>I declare that this diary is a true record of the work, inputs, planting material and harvests on this farm from
              1 January to 31 December {d.year}, that I have followed the PGS-India standards, and that I will give the Regional
              Council access to the fields, stores and records for checking.</p>
            <div className="dr-boxes">
              <div><h4>Farmer</h4><p>Name <span className="fill" /></p><p>Signature <span className="fill" /></p><p>Date <span className="fill" /></p></div>
              <div><h4>Inspector / peer appraiser</h4><p>Name <span className="fill" /></p><p>Organisation <span className="fill" /></p>
                <p>Result: ☐ No faults &nbsp; ☐ Minor fault &nbsp; ☐ Major fault</p><p>Signature <span className="fill" /></p><p>Date <span className="fill" /></p></div>
            </div>
          </section>

          <footer className="r-foot">
            <p><b>How this was made.</b> From the farm's own records in Farm Stories on {nice(d.made_on)}: the diary, the farm map, plantings and bills. Land papers, people's details and money amounts are left out.</p>
          </footer>
        </article>
      )}
    </>
  )
}
