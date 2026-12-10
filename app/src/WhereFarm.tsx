// "Where is my farm": under the farm's name in the sidebar. Which copy is in charge (this computer or your server),
// when it last moved, the last backup, and the phones and computers that have synced, each with when it was last seen
// and how many changes it still holds. The farm is only ever in one place at a time (scripts/farm-server.sh hand and
// back), so this is the whole answer to "has everything synced?".
import { useEffect, useState } from 'react'
import { farmStatus, forgetDevice, renameDevice, type FarmDevice, type FarmStatus, type Settings } from './farm'
import { ask } from './lib/ask'

const DAY = 864e5
function ago(at: string | null | undefined, now = Date.now()): string {
  if (!at) return 'never'
  const ms = now - new Date(at).getTime()
  if (ms < 90e3) return 'just now'
  if (ms < 36e5) return `${Math.round(ms / 6e4)} min ago`
  if (ms < DAY) return `${Math.round(ms / 36e5)} h ago`
  if (ms < 7 * DAY) return `${Math.round(ms / DAY)} days ago`
  return new Date(at).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}
const when = (at: string | null | undefined) => (at ? new Date(at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '')

/** The backup's state as a colour: none yet / fine / more than a day old / failed. */
function backupTone(st: FarmStatus | null): 'none' | 'ok' | 'old' | 'bad' {
  const b = st?.backup
  if (!b) return 'none'
  if (!b.ok || (b.failed && b.failed.length)) return 'bad'
  return Date.now() - new Date(b.at).getTime() > DAY ? 'old' : 'ok'
}

export function WhereFarm({ settings, live, away }: { settings: Settings; live: boolean; away?: string | null }) {
  const [st, setSt] = useState<FarmStatus | null>(null)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!live) { setSt(null); return }
    let on = true
    const get = () => farmStatus(settings).then((x) => { if (on) setSt(x) }).catch(() => { /* an older engine: no strip */ })
    get()
    const t = window.setInterval(get, 60e3)
    return () => { on = false; window.clearInterval(t) }
  }, [settings, live])

  if (away) return <p className="where away" role="status"><i />On your server. {away}</p>
  if (!st) return null
  const tone = backupTone(st)
  const waiting = st.devices.reduce((n, d) => n + (d.waiting ?? 0), 0)
  return (
    <>
      <button type="button" className={`where ${st.where}`} onClick={() => setOpen(true)} title="Where the farm is, and which devices have synced">
        <i />{st.where === 'server' ? 'On your server' : 'On this computer'}
        <small>
          {st.devices.length ? `${st.devices.length} device${st.devices.length > 1 ? 's' : ''}` : 'no phones yet'}
          {waiting ? ` · ${waiting} waiting` : ''}
          {tone === 'bad' ? ' · backup failed' : tone === 'old' ? ' · backup old' : ''}
        </small>
      </button>
      {open && <WhereSheet settings={settings} st={st} onClose={() => setOpen(false)} onChanged={() => farmStatus(settings).then(setSt).catch(() => {})} />}
    </>
  )
}

function WhereSheet({ settings, st, onClose, onChanged }: { settings: Settings; st: FarmStatus; onClose: () => void; onChanged: () => void }) {
  useEffect(() => {
    const on = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [onClose])
  const [err, setErr] = useState('')
  const tone = backupTone(st)
  const name = async (d: FarmDevice) => {
    const n = window.prompt('A name for this device', d.name ?? '')
    if (!n) return
    try { await renameDevice(settings, d.uid, n); onChanged() } catch (e) { setErr((e as Error).message) }
  }
  const forget = async (d: FarmDevice) => {
    if (!(await ask(`Take ${d.name ?? 'this device'} off the list? It comes back if it syncs again.`, 'Take it off'))) return
    try { await forgetDevice(settings, d.uid); onChanged() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <div className="scrim" onClick={onClose}>
      <article className="sheet where-sheet" onClick={(e) => e.stopPropagation()} aria-label="Where is my farm">
        <button className="kind-x" aria-label="Close" onClick={onClose}>×</button>
        <h2>Where is my farm</h2>
        {err && <p className="err">{err}</p>}
        <section>
          <h3>{st.where === 'server' ? 'On your server' : 'On this computer'}</h3>
          <p className="hint">
            {st.where === 'server'
              ? <>The server has the farm{st.handed_at ? ` since ${when(st.handed_at)}` : ''}. Phones and browsers sync with it; the copy on your computer is locked until you bring it home (<code>scripts/farm-server.sh back</code>).</>
              : <>This computer has the farm{st.back_at ? `, home since ${when(st.back_at)}` : ''}. Phones sync with it here{st.server_url ? ', or through your server while it stands in' : ''}.</>}
          </p>
          {st.server_url && <p className="hint">Server: <code>{st.server_url}</code>{st.handed_at && <> · last sent {when(st.handed_at)}</>}{st.back_at && <> · last brought home {when(st.back_at)}</>}</p>}
        </section>
        <section>
          <h3>Backups</h3>
          {st.backup
            ? <p className={`hint where-backup ${tone}`}>
                {tone === 'bad' ? 'The last backup failed' : 'Last backup'} {ago(st.backup.at)} ({when(st.backup.at)})
                {st.backup.stores?.length ? ` · to ${st.backup.stores.join(' and ')}` : ''}
                {st.backup.failed?.length ? ` · ${st.backup.failed.length} place${st.backup.failed.length > 1 ? 's' : ''} could not be reached` : ''}
              </p>
            : <p className="hint">{st.where === 'server' ? 'No backup from the server yet: the first runs within six hours.' : "On this computer, the computer's own backup keeps the farm (Settings → Backup)."}</p>}
        </section>
        <section>
          <h3>Devices that have synced</h3>
          {!st.devices.length && <p className="hint">No phone has synced with this farm yet.</p>}
          <ol className="where-devices">
            {st.devices.map((d) => {
              const stale = Date.now() - new Date(d.last_seen).getTime() > 7 * DAY
              return (
                <li key={d.uid} className={stale ? 'stale' : ''}>
                  <div>
                    <b>{d.name ?? (d.kind === 'phone' ? 'A phone' : 'A device')}</b>
                    <small>
                      seen {ago(d.last_seen)}{d.where ? ` on ${d.where === 'server' ? 'the server' : 'this computer'}` : ''}
                      {d.last_sync ? ` · last full sync ${ago(d.last_sync)}` : ''}
                      {d.app_version ? ` · app ${d.app_version}` : ''}
                    </small>
                  </div>
                  <span className={`where-wait ${d.waiting ? 'some' : ''}`}>{d.waiting == null ? '' : d.waiting ? `${d.waiting} waiting` : 'all sent'}</span>
                  <button type="button" className="ghost" onClick={() => name(d)}>Name</button>
                  <button type="button" className="ghost" onClick={() => forget(d)} aria-label={`Take ${d.name ?? 'this device'} off the list`}>×</button>
                </li>)
            })}
          </ol>
          <p className="hint">"Waiting" is what a phone still holds, counted when it last synced. If a phone changed an entry that was also changed here, both are kept as separate entries: nothing is overwritten.</p>
        </section>
      </article>
    </div>
  )
}
