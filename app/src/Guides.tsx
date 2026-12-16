// The organic rules, watched: each standard's official documents are looked at weekly; changes show here.
import { useEffect, useState } from 'react'
import { said } from './Register'
import { checkGuides, getGuides, seenGuide, type GuideStatus, type Settings } from './farm'

const nice = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

export function GuidesCard({ settings }: { settings: Settings }) {
  const [g, setG] = useState<GuideStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState<number | null>(null)
  useEffect(() => { getGuides(settings).then(setG).catch(() => {}) }, [settings])
  if (!g) return null
  const fresh = g.changes.filter((c) => c.state === 'new')
  const broken = g.sources.filter((s) => s.error)
  return (
    <section className={`fcard ct ${fresh.length ? 'ct-bad' : 'ct-rules'}`}>
      <h3><span className="ct-ico">{fresh.length ? '📣' : '📜'}</span>Organic rules watched</h3>
      {fresh.length ? fresh.map((c) => (
        <div key={c.i} className="gd-change">
          <b>{c.section ? '📋 ' : ''}{c.title}</b><small>changed {nice(c.seen_on)} · {c.added} lines added, {c.gone} gone</small>
          {c.section && <small className="gd-subj">{c.subjects?.length ? `Under: ${c.subjects.join(', ')}. ` : ''}The checklist in the app follows the old form until it is updated.</small>}
          <div className="cp-btns">
            <button className="wc-btn" onClick={() => setOpen(open === c.i ? null : c.i)}>{open === c.i ? 'Hide' : 'What changed'}</button>
            <a className="wc-btn off" href={c.url} target="_blank" rel="noreferrer">Open the document ↗</a>
            <button className="wc-btn off" onClick={() => seenGuide(settings, c.i).then(setG).catch((e: Error) => said(`Not saved: ${e.message}`))}>I've checked it</button>
          </div>
          {open === c.i && <div className="gd-diff">{c.sample_added.map((l, k) => <p key={'a' + k} className="add">+ {l}</p>)}{c.sample_gone.map((l, k) => <p key={'g' + k} className="gone">− {l}</p>)}</div>}
        </div>
      )) : (
        <div className="ct-clear"><span className="ct-shield blue">✓</span><div><b>No changes</b>
          <small>{g.sources.length} official documents{g.checked_on ? `, last looked at ${nice(g.checked_on)}` : ', not looked at yet'}. Checked every week.</small>
          {g.sources.flatMap((x) => x.sections ?? []).filter((x) => x.since).map((x) => <small key={x.key}>📋 {x.title} watched on its own: {x.lines} lines, unchanged since {nice(x.since!)}.</small>)}</div></div>
      )}
      {broken.length > 0 && <p className="hint">Couldn't reach: {broken.map((s) => s.title).join(', ')}. Trying again next week.</p>}
      <button className="link" disabled={busy} onClick={async () => { setBusy(true); try { setG(await checkGuides(settings)) } catch (e) { void said((e as Error).message) } finally { setBusy(false) } }}>{busy ? 'Looking…' : 'Look now'}</button>
    </section>
  )
}
