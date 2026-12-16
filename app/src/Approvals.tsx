// Workers' entries waiting for the owner's OK (engine approvals.py, docs/ROLES.md): shown at the top of Home while any
// wait. Approve makes it a record (photos too); Send back asks why, and the worker's phone shows the reason.
import { useEffect, useRef, useState } from 'react'
import { approveEntry, declineEntry, getApprovals, sendBackEntry, type Approvals, type HeldEntry, type Settings } from './farm'
import { said, useUnits } from './lib/units'
import { HeldDetails } from './HeldDetails'
import type { FarmData } from './types'

const when = (t: string) => new Date(t).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

const DAY = 86400000
/** What was decided in the last three days, newest first: an entry must not just vanish (an owner looked for one they had approved). */
const lately = (a: Approvals) => a.decided.filter((e) => e.decided_at && Date.now() - Date.parse(e.decided_at) < 3 * DAY)
  .sort((x, y) => (y.decided_at ?? '').localeCompare(x.decided_at ?? '')).slice(0, 8)
const verdict = (e: HeldEntry) => (e.state === 'approved' ? '✓ Approved' : e.reason?.startsWith('Declined') ? '✕ Declined' : '↩ Sent back')

export function WaitingForOk({ settings, live, data }: { settings: Settings; live: boolean; data: FarmData | null }) {
  const [a, setA] = useState<Approvals | null>(null)
  const [back, setBack] = useState<{ uid: string; text: string; no?: boolean } | null>(null)   // sending back, or (no) declining
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState<string | null>(null)   // whose details show
  const [err, setErr] = useState('')
  const [still, setStill] = useState(false)   // just after a decision: the list moves up under the mouse
  const timer = useRef(0)
  const going = useRef(false)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const u = useUnits()
  useEffect(() => {
    if (!live) return
    getApprovals(settings).then(setA).catch(() => setA(null))   // a worker's or manager's computer, an older farm: nothing
  }, [settings, live, data])
  const past = a ? lately(a) : []
  if (!a || (a.waiting.length === 0 && past.length === 0)) return null
  const act = async (e: HeldEntry, fn: () => Promise<Approvals>) => {
    if (going.current) return   // a second click in the same instant
    going.current = true; setBusy(e.uid); setErr('')
    try {
      setA(await fn()); setStill(true)
      window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setStill(false), 900)
      setBack((b) => (b?.uid === e.uid ? null : b))   // a reason being typed for another entry stays
      // this window's own saves are not news (App.tsx), so ask for the farm again: an approved plant belongs on the map now
      window.dispatchEvent(new CustomEvent('farmstories-copied'))
    } catch (x) { setErr((x as Error).message) } finally { going.current = false; setBusy('') }
  }
  const decided = past.length > 0 && (
    <details className="ok-past">
      <summary>Decided lately: {past.length}</summary>
      <ul>{past.map((e) => <li key={e.uid}><b>{verdict(e)}</b> {said(e.line, u)} <small>{when(e.decided_at!)}</small></li>)}</ul>
      <p className="hint">To take one back, open Recent changes and click Undo.</p>
    </details>
  )
  if (a.waiting.length === 0) return <section className="fcard ok-none" aria-label="Workers’ entries">✓ No entries wait for your OK. {decided}</section>
  return (
    <section className="fcard ok-wait" aria-label="Waiting for your OK">
      <p className="eyebrow">⏳ Waiting for your OK</p>
      <h3>{a.waiting.length} {a.waiting.length === 1 ? 'entry' : 'entries'} from workers</h3>
      <p className="hint">Each becomes a record when you approve it. Send one back with a reason and the worker’s phone shows it,
        so they can do it again. Decline one you don’t want at all.</p>
      {err && <p className="err" role="alert">{err}</p>}
      <ol className="ok-list">
        {a.waiting.map((e) => (
          <li key={e.uid}>
            <div>
              <b>{said(e.line, u)}</b>
              <small>{e.by ?? 'A phone'} · {when(e.at)}{e.media.length ? ` · 📷 ${e.media.length}` : ''}</small>
              <button type="button" className="link ok-more" aria-expanded={open === e.uid} onClick={() => setOpen(open === e.uid ? null : e.uid)}>
                {open === e.uid ? 'Hide details' : e.what === 'plant' || e.what === 'plant_edit' ? 'See details and the map' : 'See details'}</button>
            </div>
            {back?.uid === e.uid
              ? <form className="ok-back" onSubmit={(ev) => { ev.preventDefault(); void act(e, () => (back.no ? declineEntry : sendBackEntry)(settings, e.uid, back.text)) }}>
                  {back.no && <span className="hint">Discard it, photos too? It is never saved.</span>}
                  <input autoFocus value={back.text} maxLength={280} placeholder={back.no ? 'Why (optional), e.g. entered twice' : 'What to fix, e.g. it was one day, not two'}
                    aria-label={back.no ? 'Why it is declined (optional)' : 'Why it is sent back'} onChange={(ev) => setBack({ ...back, text: ev.target.value })}
                    onKeyDown={(ev) => { if (ev.key === 'Escape') setBack(null) }} />
                  <button type="submit" className="solid" disabled={(!back.no && !back.text.trim()) || busy === e.uid}>{back.no ? 'Decline' : 'Send back'}</button>
                  <button type="button" className="ghost" onClick={() => setBack(null)}>Cancel</button>
                </form>
              : <div className="ok-acts">
                  <button type="button" className="solid" disabled={still || !!busy} onClick={() => act(e, () => approveEntry(settings, e.uid))}>Approve</button>
                  <button type="button" className="ghost" disabled={busy === e.uid} onClick={() => setBack({ uid: e.uid, text: '' })}>Send back…</button>
                  <button type="button" className="ghost" disabled={busy === e.uid} onClick={() => setBack({ uid: e.uid, text: '', no: true })}>Decline…</button>
                </div>}
            {open === e.uid && <HeldDetails settings={settings} e={e} data={data} />}
          </li>))}
      </ol>
      {decided}
    </section>
  )
}
