import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { adoptCertPlan, certPlanIdeas, forgetCertIdea, getCertPlan, getCerts, getDocs, markCert, setCert, tickTask, changeTask, type Settings } from './farm'
import { DocRow, DocUpload, useDocViewer } from './Papers'
import { GuidesCard } from './Guides'
import { InspectionCard } from './Inspection'
import type { Cert, CertItem, CertPlan, Certs, CertStatus, DocList, FarmDoc } from './types'
import { localDay } from './lib/day'

/** Certifications: each standard's requirements (researched from its official source, with the date checked), what
 *  the farm's own records already show, the farmer's own marks, what is due, and a record sheet for the certifier. */

const LABEL: Record<CertStatus, string> = { done: 'Done', going: 'Under way', todo: 'To do', na: 'Not needed', warn: 'Check', info: 'Later' }
const MARKS: CertStatus[] = ['done', 'going', 'todo', 'na']
const STATUSES = ['Planned', 'In Progress', 'Applied', 'Certified', 'Lapsed']

const nice = (d?: string | null) => (d ? new Date(d.slice(0, 10) + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
const daysTo = (d: string) => Math.round((new Date(d + 'T12:00:00').getTime() - Date.now()) / 864e5)

export function printPage() {
  const t = (window as unknown as { __TAURI_INTERNALS__?: { invoke: (cmd: string) => Promise<unknown> } }).__TAURI_INTERNALS__
  if (t) t.invoke('print_page').catch(() => window.print())
  else window.print()
}

export function Ring({ done, total }: { done: number; total: number }) {
  const f = total ? done / total : 0
  const c = 2 * Math.PI * 22
  return (
    <svg className="cert-ring" viewBox="0 0 56 56" role="img" aria-label={`${done} of ${total} done`}>
      <circle cx="28" cy="28" r="22" className="track" />
      <circle cx="28" cy="28" r="22" className="fill" strokeDasharray={`${c * f} ${c}`} transform="rotate(-90 28 28)" />
      <text x="28" y="32" textAnchor="middle">{done}/{total}</text>
    </svg>
  )
}

/** A plan for one step: researched options (plants, sizes, timing), more ideas from the farmer's chosen AI, and the
 *  to-dos made from the chosen ones. Done to-dos become dated records in the farm diary. */
function PlanPanel({ settings, cert, it, onChanged }: { settings: Settings; cert: string; it: CertItem; onChanged: () => void }) {
  const [p, setP] = useState<CertPlan | null>(null)
  const [pick, setPick] = useState<string[]>([])
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => { getCertPlan(settings, cert, it.key).then(setP).catch((e: Error) => setErr(e.message)) }, [settings, cert, it.key])
  const run = async (what: string, f: () => Promise<CertPlan>) => {
    setBusy(what); setErr('')
    try { setP(await f()); onChanged() } catch (e) { setErr((e as Error).message) }
    setBusy('')
  }
  if (!p) return <div className="cp-panel">{err ? <p className="err">{err}</p> : <p className="hint">Opening the plan…</p>}</div>
  const nice2 = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
  return (
    <div className="cp-panel">
      {p.tasks.length > 0 && (
        <div className="cp-todo">
          <p className="eyebrow">Your to-dos · {p.done} of {p.tasks.length} done</p>
          <div className="ci-bar"><i style={{ width: `${Math.round((p.done / p.tasks.length) * 100)}%` }} /></div>
          {p.tasks.map((t) => (
            <label key={t.uid} className={`cp-task ${t.status === 'done' ? 'done' : ''}`}>
              <input type="checkbox" checked={t.status === 'done'} onChange={() => run('tick', async () => { await tickTask(settings, t.uid, t.status === 'done'); return getCertPlan(settings, cert, it.key) })} />
              <span>{t.title}</span>{t.status === 'done' ? <em>done {nice2((t.done_at ?? '').slice(0, 10))}</em>
                : <input type="date" className="cp-due" aria-label="Due" value={t.due ?? ''} onClick={(e) => e.stopPropagation()}
                    onChange={(e) => { const v = e.target.value || null; void run('due', async () => { await changeTask(settings, t.uid, { due: v }); return getCertPlan(settings, cert, it.key) }) }} />}
            </label>
          ))}
          <p className="hint">Each one you tick off is written in the farm diary as work done that day, so the certifier can see it. They're also in the Planner, in the Certification list.</p>
        </div>
      )}
      <p className="eyebrow">{p.tasks.length ? 'More ways to do it' : 'Ways to do it'} · the rains usually start around {nice2(p.rains_start)}</p>
      <div className="cp-opts">
      {p.options.map((o) => {
        const taken = p.chosen.includes(o.key)
        return (
          <article key={o.key} className={`cp-opt ${taken ? 'taken' : ''} ${pick.includes(o.key) ? 'on' : ''}`}>
            <header>
              {!taken && <input type="checkbox" checked={pick.includes(o.key)} onChange={(e) => setPick(e.target.checked ? [...pick, o.key] : pick.filter((k) => k !== o.key))} aria-label={`Choose ${o.title}`} />}
              <h4>{o.title}</h4>
              {taken ? <span className="cp-badge">In your to-dos</span> : o.source === 'ai' ? <span className="cp-badge ai">AI idea</span> : null}
              {o.source === 'ai' && !taken && <button className="link" onClick={() => run('forget', () => forgetCertIdea(settings, cert, it.key, o.key))}>Remove</button>}
            </header>
            <p>{o.why}</p>
            {o.plants.length > 0 && (
              <div className="cp-plants">
                {o.plants.map((pl) => (
                  <div key={pl.name} className="cp-plant">
                    <b>{pl.name}</b>{pl.native ? <span className="cp-native">native</span> : null}
                    <i>{pl.sci}</i>
                    <span className="cp-row">{pl.row}</span>
                    <p>{pl.why}</p>
                  </div>
                ))}
              </div>
            )}
            <ol className="cp-steps">{o.steps.map((st) => <li key={st.title}><span>{st.title}</span><em>{nice2(st.due)}</em></li>)}</ol>
          </article>
        )
      })}
      </div>
      {err && <p className="err">{err}</p>}
      <div className="cp-btns">
        <button className="solid" disabled={!pick.length || !!busy} onClick={() => run('adopt', async () => { const r = await adoptCertPlan(settings, cert, it.key, pick); setPick([]); return r })}>
          {busy === 'adopt' ? 'Adding…' : pick.length ? `Add ${pick.length === 1 ? 'it' : 'them'} to my to-do list` : 'Tick the ways you want to do'}</button>
        <button className="ghost" disabled={!!busy} onClick={() => run('ideas', () => certPlanIdeas(settings, cert, it.key))}
          title="Asks the AI you chose in the journal (the computer model by default, free)">{busy === 'ideas' ? 'Thinking… (a minute on the computer)' : 'Ask the AI for more ideas'}</button>
      </div>
      {p.checked && <p className="hint">Researched options checked {nice2(p.checked)} for hill farms of the southern plateau. Ask your certifier what buffer they accept.</p>}
    </div>
  )
}

function Item({ it, onMark, settings, cert, onChanged }: { it: CertItem; onMark: (status: string, notes?: string) => Promise<void>; settings: Settings; cert: string; onChanged: () => void }) {
  const [open, setOpen] = useState(false)
  const [planOpen, setPlanOpen] = useState(false)
  const [typed, setTyped] = useState<string | null>(null)   // only what was typed here is sent: the kept notes may have changed since
  const notes = typed ?? it.notes ?? ''
  const plannable = it.how === 'manual' && it.status !== 'na'
  return (
    <li className={`cert-item st-${it.status}`}>
      <span className="dot" aria-hidden />
      <div className="ci-main">
        <p className="ci-what">{it.what}</p>
        <p className="ci-proof">Proof: {it.proof}</p>
        {it.says && <p className="ci-says">{it.how === 'auto' && !it.mine ? 'From your records: ' : ''}{it.says}</p>}
        {typeof it.progress === 'number' && it.progress < 1 && <div className="ci-bar"><i style={{ width: `${Math.round(it.progress * 100)}%` }} /></div>}
        {it.mine && it.notes && !open && <p className="ci-notes">{it.notes}</p>}
        {it.mine && it.evidence && !open && <p className="ci-notes">{it.evidence}</p>}
        {it.mine && !open && <p className="ci-mine">Marked by you{it.checked_on ? ` on ${nice(it.checked_on)}` : ''}</p>}
        {plannable && (it.status !== 'done' || planOpen) && (
          <button className={`ci-plan ${planOpen ? 'on' : ''}`} onClick={() => setPlanOpen(!planOpen)}>{planOpen ? 'Close the plan' : it.status === 'going' ? 'See the plan' : 'Plan it'}</button>
        )}
        {planOpen && <PlanPanel settings={settings} cert={cert} it={it} onChanged={onChanged} />}
        {open && (
          <div className="ci-edit">
            <textarea rows={2} placeholder="Notes or where the proof is kept (optional)" value={notes} onChange={(e) => setTyped(e.target.value)} />
            <div className="seg" role="radiogroup" aria-label="Mark this step">
              {MARKS.map((m) => <button key={m} role="radio" aria-checked={it.status === m} className={it.status === m ? 'on' : ''} onClick={() => onMark(m, typed ?? undefined).then(() => { setTyped(null); setOpen(false) })}>{LABEL[m]}</button>)}
              {it.how === 'auto' && <button onClick={() => onMark('auto').then(() => setOpen(false))}>From records</button>}
            </div>
          </div>
        )}
      </div>
      <button className={`ci-tag st-${it.status}`} onClick={() => setOpen(!open)} aria-expanded={open} title="Change this: done, under way, to do or not needed, with a note">
        {LABEL[it.status] ?? it.status} <span className="ci-chev" aria-hidden>▾</span></button>
    </li>
  )
}

function Details({ c, save }: { c: Cert; save: (b: Partial<Cert>) => Promise<void> }) {
  const [f, setF] = useState({ status: c.status ?? '', organic_since: c.organic_since ?? '', applied_on: c.applied_on ?? '', certified_on: c.certified_on ?? '',
    expires_on: c.expires_on ?? '', body: c.body ?? '', number: c.number ?? '' })
  const field = (k: keyof typeof f, label: string, type = 'date') => (
    <label>{label}<input type={type} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>
  )
  return (
    <div className="cert-details">
      <label>Status<select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
        {[...new Set([...STATUSES, f.status].filter(Boolean))].map((s) => <option key={s}>{s}</option>)}
      </select></label>
      {field('organic_since', 'Organic since')}
      {field('applied_on', 'Applied on')}
      {field('certified_on', 'Certified on')}
      {field('expires_on', 'Renew by')}
      {field('body', 'Certifier or group', 'text')}
      {field('number', 'Certificate number', 'text')}
      <button className="solid" onClick={() => save(f)}>Save</button>
    </div>
  )
}

function CertPapers({ c, settings, docs, lost, open, reload }: { lost: boolean; c: Cert; settings: Settings; docs: DocList | null; open: (d: FarmDoc) => void; reload: () => void }) {
  const mine = docs?.docs.filter((d) => d.cert_uid === c.uid) ?? []
  const certs = mine.filter((d) => d.kind === 'certificate').sort((a, b) => (b.expires_on ?? b.day ?? '').localeCompare(a.expires_on ?? a.day ?? ''))
  const records = mine.filter((d) => d.kind !== 'certificate')
  const today = localDay()
  return (
    <div className="cert-papers no-print">
      {certs.length > 0 && (
        <div className="cert-docs">
          {certs.map((d, i) => {
            const live = d.expires_on ? d.expires_on >= today : null
            return (
              <button key={d.uid} className={`cert-doc ${i === 0 ? 'newest' : ''}`} onClick={() => open(d)} title="Open the certificate">
                <span className="cert-doc-ico" aria-hidden>🏅</span>
                <span className="cert-doc-text"><b>{d.title}</b>
                  <small>{d.expires_on ? `${live ? 'Valid until' : 'Expired'} ${nice(d.expires_on)}` : d.day ? nice(d.day) : d.status === 'read' ? 'Reading waits on Farm papers' : 'Tap to open'}</small></span>
                {live && <span className="pill on">Valid</span>}
                <span className="cert-doc-open" aria-hidden>Open ↗</span>
              </button>
            )
          })}
        </div>
      )}
      <div className="cert-papers-head"><h4>{certs.length ? 'Records and other papers' : 'Papers for this certification'}</h4>
        {docs && <DocUpload settings={settings} kinds={docs.kinds} certUid={c.uid} kind="certificate" label="Add the certificate or records" onDone={reload} />}</div>
      {records.length > 0 ? (
        <details className="cert-records"><summary>{records.length} paper{records.length > 1 ? 's' : ''}: applications, pledges, appraisals, guides</summary>
          <ul className="doc-list">{records.map((d) => <DocRow key={d.uid} d={d} settings={settings} kinds={docs!.kinds} onChanged={reload} open={open} />)}</ul></details>
      ) : !docs ? <p className="hint">{lost ? 'The papers could not be read just now.' : 'Opening the papers…'}</p> : !certs.length && <p className="hint">No papers yet: add the certificate, the pledge, inspection reports or group papers. A PDF or a photo is enough.</p>}
    </div>
  )
}

function CertCard({ c, settings, onData, papers }: { c: Cert; settings: Settings; onData: (d: Certs) => void; papers: ReactNode }) {
  const [edit, setEdit] = useState(false)
  const [err, setErr] = useState('')
  const mark = async (key: string, status: string, notes?: string) => {
    setErr('')
    try { onData(await markCert(settings, { cert: c.uid, key, status, notes })) } catch (e) { setErr((e as Error).message) }
  }
  const save = async (b: Partial<Cert>) => {
    setErr('')
    try { onData(await setCert(settings, { uid: c.uid, ...b })); setEdit(false) } catch (e) { setErr((e as Error).message) }
  }
  const dates = [c.organic_since && `organic since ${nice(c.organic_since)}`, c.applied_on && `applied ${nice(c.applied_on)}`,
    c.certified_on && `certified ${nice(c.certified_on)}`, c.expires_on && `renew by ${nice(c.expires_on)}`].filter(Boolean)
  return (
    <article className="fcard cert">
      <header className="cert-head">
        <Ring done={c.done} total={c.total} />
        <div>
          <p className="eyebrow">{c.status ?? 'Planned'}{c.scope ? ` · ${c.scope}` : ''}</p>
          <h2 className="serif">{c.title}</h2>
          {c.about && <p className="hint">{c.about}</p>}
          {dates.length > 0 && <p className="cert-dates">{dates.join(' · ')}{c.body ? ` · ${c.body}` : ''}{c.number ? ` · No. ${c.number}` : ''}</p>}
        </div>
        <button className="ghost no-print" onClick={() => setEdit(!edit)}>{edit ? 'Close' : 'Dates and status'}</button>
      </header>
      {edit && <Details c={c} save={save} />}
      {err && <p className="err">{err}</p>}
      {papers}
      {c.items.length ? (
        <ul className="cert-items">{c.items.map((it) => <Item key={it.key} it={it} onMark={(s, n) => mark(it.key, s, n)} settings={settings} cert={c.uid} onChanged={() => getCerts(settings).then(onData).catch(() => {})} />)}</ul>
      ) : <p className="hint">No checklist for this one yet. Its rules haven't been checked against an official source.</p>}
      <p className="cert-src">Rules from {c.sources.map((s, i) => <span key={s.url}>{i ? ', ' : ''}<a href={s.url} target="_blank" rel="noreferrer">{s.title}</a></span>)}{c.sources.length ? '' : 'no source yet'}; checked {nice(c.checked)}. Always confirm with your certifier.</p>
    </article>
  )
}

/** The sheet a certifier asks for: every requirement, its proof and its state, on A4. */
function RecordSheet({ d }: { d: Certs }) {
  return (
    <article className="report cert-sheet print-only">
      <header className="r-head"><p className="eyebrow">Certification records</p><h1 className="serif">Requirements and proof</h1>
        <p>Printed {nice(new Date().toISOString())}. Farm facts from the farm's own records: {d.facts.tree_kinds} kinds of tree, {d.facts.layers.length} shade layers, {d.facts.areas} mapped areas, {d.facts.diary_months} months of farm diary in the last year.{d.designer.pdc ? ' Designed by a holder of a Permaculture Design Certificate.' : ''}</p>
      </header>
      {d.certs.map((c) => (
        <section key={c.uid}>
          <h2>{c.title} <small>({c.status ?? 'Planned'}, {c.done} of {c.total})</small></h2>
          <table><thead><tr><th>Requirement</th><th>Proof</th><th>State</th></tr></thead><tbody>
            {c.items.map((it) => <tr key={it.key}><td>{it.what}</td><td>{it.proof}{it.notes ? ` — ${it.notes}` : ''}</td><td>{LABEL[it.status]}{it.says ? `: ${it.says}` : ''}</td></tr>)}
          </tbody></table>
        </section>
      ))}
      {d.flags.length > 0 && <section><h2>Inputs to explain</h2><ul>{d.flags.map((f) => <li key={f.uid}>{nice(f.at)}: “{f.word}” ({f.what})</li>)}</ul></section>}
    </article>
  )
}

export function CertsPage({ settings, live, onDiary }: { settings: Settings; live: boolean; onDiary: (year: number) => void }) {
  const [d, setD] = useState<Certs | null>(null)
  const [err, setErr] = useState('')
  const [docs, setDocs] = useState<DocList | null>(null)
  const [noDocs, setNoDocs] = useState(false)
  const viewer = useDocViewer(settings)
  const loadDocs = useCallback(() => { getDocs(settings).then((x) => { setDocs(x); setNoDocs(false) }).catch(() => setNoDocs(true)) }, [settings])
  useEffect(() => { if (live) { getCerts(settings).then(setD).catch((e: Error) => setErr(e.message)); loadDocs() } }, [settings, live, loadDocs])
  if (!live) return <div className="page"><p className="hint">Certifications need the farm file open on this computer.</p></div>
  if (!d) return <div className="page">{err ? <p className="err">{err}</p> : <p className="hint">Reading the farm's records…</p>}</div>
  const done = d.certs.reduce((n, c) => n + c.done, 0)
  const total = d.certs.reduce((n, c) => n + c.total, 0)
  return (
    <div className="page certs">
      <section className="certs-head no-print">
        <p className="eyebrow">Certifications</p>
        <h1 className="hand">{done} of {total} steps done across {d.certs.length} {d.certs.length === 1 ? 'certification' : 'certifications'}.</h1>
        <p className="lede">Each step comes from the standard's own rules. Steps your records can answer are filled in for you; mark the rest yourself.</p>
        <div className="certs-bar">
          <button className="solid" onClick={printPage}>Print the records</button>
          {d.designer.pdc && <span className="pill">Permaculture Design Certificate holder</span>}
        </div>
      </section>

      <div className="no-print"><InspectionCard settings={settings} onDiary={onDiary} /></div>

      <div className="certs-top no-print">
        <section className="fcard ct ct-due">
          <h3><span className="ct-ico">⏳</span>What's due</h3>
          {d.due.length ? <div className="ct-dues">{d.due.map((x, i) => {
            const n = daysTo(x.on)
            const tone = n < 0 ? 'late' : n < 60 ? 'soon' : n < 180 ? 'near' : 'far'
            return (
              <div key={i} className={`ct-dueitem ${tone}`} style={{ animationDelay: `${i * 80}ms` }} title={`${x.what} · ${x.cert} · ${nice(x.on)}`}>
                <span className="ct-emoji">{/renew/i.test(x.what) ? '🔁' : /conversion/i.test(x.what) ? '🌱' : '📅'}</span>
                <div><b>{x.what}</b><small>{x.cert} · {nice(x.on)}</small></div>
                <span className="ct-days">{n < 0 ? 'late' : n > 365 ? <>{(n / 365).toFixed(1)}<i>yrs</i></> : <>{n}<i>days</i></>}</span>
              </div>
            )
          })}</div> : <p className="hint">Set “Organic since” and “Renew by” under a certification to count down.</p>}
        </section>
        <section className={`fcard ct ${d.flags.length ? 'ct-bad' : 'ct-good'}`}>
          <h3><span className="ct-ico">{d.flags.length ? '⚠️' : '🛡️'}</span>Inputs to check</h3>
          {d.flags.length ? <ul className="flags">{d.flags.slice(0, 8).map((f) => <li key={f.uid}><b>{nice(f.at)}</b> “{f.word}”: {f.what}</li>)}</ul>
            : <div className="ct-clear"><span className="ct-shield">✓</span><div><b>All clear</b><small>Nothing banned in the diary. Every new entry is checked.</small></div></div>}
        </section>
        <GuidesCard settings={settings} />
        <section className="fcard ct ct-facts">
          <h3><span className="ct-ico">📒</span>From the farm's records</h3>
          <div className="ct-stats">
            {([['🌳', d.facts.tree_kinds, 'kinds of tree'], ['🌿', d.facts.layers.length, 'shade layers'], ...(d.facts.tallest_m ? [['📏', `${d.facts.tallest_m} m`, 'tallest']] : []),
               ['🗺️', d.facts.areas, 'mapped areas'], ['📔', d.facts.diary_months, 'diary months this year']] as [string, string | number, string][]).map(([ic, v, l], i) => (
              <div key={l} className="ct-stat" style={{ animationDelay: `${i * 70}ms` }}><span>{ic}</span><b>{v}</b><small>{l}</small></div>
            ))}
          </div>
        </section>
      </div>

      <div className="certs-grid no-print">
        {d.certs.map((c) => <CertCard key={c.uid} c={c} settings={settings} onData={setD}
          papers={<CertPapers c={c} settings={settings} docs={docs} lost={noDocs} open={viewer.open} reload={loadDocs} />} />)}
      </div>
      <RecordSheet d={d} />
      {viewer.sheet}
    </div>
  )
}
