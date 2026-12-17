// The yearly inspection: PGS-India's Format-9 checklist, kept against the farm's records all year.
// Each subject is green (the records show it's fine, or you said so), amber (confirm before the inspection) or red
// (a fault: the records show a problem, or someone marked one). A fault gets a plan of to-dos and an alert.
import { LateInput } from './lib/LateInput'
import { useEffect, useState } from 'react'
import { changeTask, getInspection, markInspection, tickTask, seenInspection, signInspection, type InspSubject, type Inspection, type Settings } from './farm'
import { localDay } from './lib/day'

const ICON: Record<string, string> = { habitat: '🌳', diversity: '🌾', livestock: '🐄', soil: '💧', contamination: '🛡️', seeds: '🌱',
  fertility: '♻️', pests: '🐛', cleaning: '🧽', storage: '📦' }
const WORD = { ok: 'Fine', check: 'Confirm', fault: 'Fault' } as const
const VERDICT = {
  ready: ['✅', 'Ready for the inspection', 'Every subject is fine in the records or marked fine.'],
  confirm: ['📝', 'Nearly ready', 'No faults. A few subjects have nothing in the records either way: confirm them before the visit.'],
  minor: ['⚠️', 'A minor fault to fix', 'Minor faults can lower PGS Green status. A plan to fix each is in the Planner.'],
  major: ['⛔', 'A major fault to fix', 'A major fault means no certificate is issued. A plan to fix it is in the Planner.'],
} as const
const nice = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

export function InspectionCard({ settings, onDiary }: { settings: Settings; onDiary: (year: number) => void }) {
  const [year, setYear] = useState<number | undefined>(undefined)
  const [d, setD] = useState<Inspection | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getInspection(settings, year).then((r) => { setD(r); setErr('') }).catch((e: Error) => setErr(e.message)) }, [settings, year])
  if (err && !d) return <section className="fcard insp"><p className="err">{err}</p></section>
  if (!d) return null
  const mark = async (body: Record<string, unknown>) => {
    try { setD(await markInspection(settings, { year: d.year, ...body })); setErr('') } catch (e) { setErr((e as Error).message) }
  }
  const v = VERDICT[d.verdict]
  const fresh = (d.alerts ?? []).filter((a) => a.state === 'new' && a.year === d.year)
  const reload = () => getInspection(settings, d.year).then(setD).catch((e: Error) => setErr(e.message))
  const sel = d.subjects.find((s) => s.key === open)
  return (
    <section className={`fcard insp v-${d.verdict}`}>
      <header className="insp-head">
        <div>
          <p className="eyebrow">Yearly inspection · PGS-India Format-9</p>
          <h2 className="serif"><span className="insp-v">{v[0]}</span>{v[1]}</h2>
          <p className="hint">{v[2]}</p>
        </div>
        <div className="insp-side">
          <div className="years" role="radiogroup" aria-label="Year">
            {d.years.slice(0, 5).map((y) => <button key={y} role="radio" aria-checked={y === d.year} className={y === d.year ? 'chip on' : 'chip'} onClick={() => { setYear(y); setOpen(null) }}>{y}</button>)}
          </div>
          <div className="insp-count">
            <span className="ok"><b>{d.counts.ok}</b>fine</span><span className="check"><b>{d.counts.check}</b>to confirm</span><span className="fault"><b>{d.counts.fault}</b>faults</span>
          </div>
          <button className="solid" onClick={() => onDiary(d.year)}>🖨 The {d.year} diary to sign</button>
        </div>
      </header>

      {err && <p className="err">{err}</p>}
      {fresh.map((a) => (
        <div key={a.i} className={`insp-alert ${a.level}`}>
          <span>{a.level === 'major' ? '⛔' : '⚠️'}</span>
          <div><b>{a.n}. {a.title}: {a.level} fault</b><small>{a.faults.join('; ')} · seen {nice(a.seen_on)} · a plan to fix it is in the Planner</small></div>
          <button className="wc-btn off" onClick={async () => { const r = await seenInspection(settings, a.i); setD({ ...d, alerts: r.alerts }) }}>Got it</button>
        </div>
      ))}

      <div className="insp-grid">
        {d.subjects.map((s, i) => (
          <button key={s.key} className={`insp-tile ${s.state}${open === s.key ? ' sel' : ''}`} style={{ animationDelay: `${i * 45}ms` }}
            onClick={() => setOpen(open === s.key ? null : s.key)} aria-expanded={open === s.key}>
            <span className="insp-n">{s.n}</span>
            <span className="insp-ic" aria-hidden>{ICON[s.key]}</span>
            <b>{s.title}</b>
            <span className={`insp-tag ${s.state}`}>{s.state === 'fault' ? `${s.worst} fault` : WORD[s.state]}</span>
            {s.plan.length > 0 && <small>{s.plan.filter((t) => t.status === 'done').length}/{s.plan.length} fixed</small>}
          </button>
        ))}
      </div>
      {sel && <SubjectPanel key={`${d.year}:${sel.key}`} s={sel} mark={mark} settings={settings} reload={reload} />}

      <SignBox d={d} settings={settings} onData={setD} />
      <p className="hint insp-rule">{d.rule} From the farmer's copy of the form. Automatic checks read the diary, bills and map; they ask, they don't decide: mark “not a fault” with your reason if they're wrong.</p>
    </section>
  )
}

function SubjectPanel({ s, mark, settings, reload }: { s: InspSubject; mark: (b: Record<string, unknown>) => Promise<void>; settings: Settings; reload: () => Promise<void> }) {
  const [other, setOther] = useState(s.mark.other ?? '')
  return (
    <div className="insp-panel">
      <div className="insp-panel-head">
        <h3><span aria-hidden>{ICON[s.key]}</span> {s.n}. {s.title}</h3>
        <span className="hint">Faults here are {s.level} unless the form says otherwise.</span>
        <button className={s.mark.status === 'ok' ? 'wc-btn' : 'wc-btn off'} onClick={() => mark({ subject: s.key, status: s.mark.status === 'ok' ? null : 'ok' })}>
          {s.mark.status === 'ok' ? '✓ Marked all fine' : 'Mark all fine'}</button>
      </div>
      <ul className="insp-items">
        {s.items.map((it) => (
          <li key={it.key} className={it.state ?? 'none'}>
            <i className="dot" />
            <div>
              <b>{it.what}</b> <span className={`lvl ${it.level}`}>{it.level}</span>
              {it.evidence && <small className="ev">{it.auto ? '📒 ' : ''}{it.evidence}</small>}
              <small className="adv">Advice on the form: {it.advice}</small>
            </div>
            {it.key !== 'other' && (
              <div className="insp-acts">
                <button className={it.marked ? 'wc-btn bad' : 'wc-btn off'} onClick={() => mark({ subject: s.key, fault: it.key, found: it.marked ? null : true })}>{it.marked ? 'Fault marked' : 'Fault found'}</button>
                <button className={it.cleared ? 'wc-btn' : 'wc-btn off'} onClick={() => mark({ subject: s.key, fault: it.key, found: it.cleared ? null : false })}>{it.cleared ? 'Not a fault ✓' : 'Not a fault'}</button>
              </div>
            )}
          </li>
        ))}
      </ul>
      <div className="insp-other">
        <input placeholder="Another fault the inspector noted (optional)" value={other} onChange={(e) => setOther(e.target.value)} />
        <button className="wc-btn off" onClick={() => mark({ subject: s.key, other })}>{other ? 'Save' : 'Clear'}</button>
      </div>
      {s.plan.length > 0 && (
        <div className="insp-plan">
          <h4>Plan to put it right <small>(in the Planner's Certification list; done to-dos go in the diary)</small></h4>
          <ul className="insp-plan-list">{s.plan.map((t) => (
            <li key={t.uid} className={t.status}>
              <label className="insp-tick"><input type="checkbox" checked={t.status === 'done'} onChange={() => void tickTask(settings, t.uid, t.status === 'done').then(reload)} />
                <span>{t.title}</span></label>
              <label className="insp-due">by <LateInput type="date" value={t.due} onSave={(due) => void changeTask(settings, t.uid, { due }).then(reload)} /></label>
            </li>))}</ul>
        </div>
      )}
    </div>
  )
}

function SignBox({ d, settings, onData }: { d: Inspection; settings: Settings; onData: (x: Inspection) => void }) {
  const [f, setF] = useState({ inspector: '', org: '', on: localDay(), result: 'pass' })
  const [err, setErr] = useState('')
  if (d.signed) return (
    <div className="insp-signed">
      <span>✍️</span>
      <div><b>{d.year} diary signed by {d.signed.inspector}{d.signed.org ? `, ${d.signed.org}` : ''}</b>
        <small>on {nice(d.signed.on)}{d.signed.result ? ` · result: ${d.signed.result === 'pass' ? 'no faults' : `${d.signed.result} fault`}` : ''}. Keep the signed copy in Farm papers.</small></div>
      <button className="link" onClick={async () => onData(await signInspection(settings, { year: d.year, clear: true }))}>Undo</button>
    </div>
  )
  return (
    <details className="insp-sign">
      <summary>After the visit: record that the inspector signed the {d.year} diary</summary>
      <div className="insp-sign-row">
        <input placeholder="Inspector's name" value={f.inspector} onChange={(e) => setF({ ...f, inspector: e.target.value })} />
        <input placeholder="Organisation (Regional Council)" value={f.org} onChange={(e) => setF({ ...f, org: e.target.value })} />
        <input type="date" value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} />
        <select value={f.result} onChange={(e) => setF({ ...f, result: e.target.value })}>
          <option value="pass">No faults</option><option value="minor">Minor fault</option><option value="major">Major fault</option>
        </select>
        <button className="solid" onClick={async () => { try { onData(await signInspection(settings, { year: d.year, ...f })); setErr('') } catch (e) { setErr((e as Error).message) } }}>Save</button>
      </div>
      {err && <p className="err">{err}</p>}
      <p className="hint">This also marks “Peer appraisal” done on the PGS checklist.</p>
    </details>
  )
}
