// "Where is my farm": under the farm's name in the sidebar. Which copy is in charge (this computer or your server),
// when it last moved, the last backup, and the phones and computers that have synced, each with when it was last seen
// and how many changes it still holds. The farm is only ever in one place at a time (scripts/farm-server.sh hand and
// back), so this is the whole answer to "has everything synced?".
import { createPortal } from 'react-dom'
import { useEffect, useState } from 'react'
import { farmStatus, forgetDevice, getApprovals, setApprovals, type Approvals, renameDevice, setDeviceRole, setNewRole, type FarmDevice, type FarmStatus, type Role, type Settings } from './farm'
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
/** One entry per device: the same phone paired again (a reinstall, a new code) shows once, as its newest; `older`
 *  are the entries it left behind. */
type DeviceGroup = { d: FarmDevice; older: FarmDevice[] }
function grouped(devices: FarmDevice[]): DeviceGroup[] {
  const at = (d: FarmDevice) => new Date(d.last_sync ?? d.last_seen).getTime()
  const m = new Map<string, FarmDevice[]>()
  for (const d of devices) {
    const k = (d.name ?? d.uid).trim().toLowerCase()
    m.set(k, [...(m.get(k) ?? []), d])
  }
  return [...m.values()].map((ds) => ds.sort((a, b) => at(b) - at(a))).map(([d, ...older]) => ({ d, older }))
    .sort((a, b) => at(b.d) - at(a.d))
}
const isPhone = (d: FarmDevice) => d.kind === 'phone' || /iphone|android|cph\d|pixel|galaxy|sm-/i.test(d.name ?? '')
const ROLE_NAME: Record<Role, string> = { owner: 'Owner', manager: 'Manager', worker: 'Worker' }
const ROLE_SAYS: Record<Role, string> = {
  owner: 'sees everything, and says who may see what',
  manager: 'sees everything, but can’t change who may see what',
  worker: 'records work, harvests, bills, photos and the journal; never shown money, wages or the switches',
}
const when = (at: string | null | undefined) => (at ? new Date(at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '')

/** The backup's state as a colour: none yet / fine / more than a day old / failed. */
function backupTone(st: FarmStatus | null): 'none' | 'ok' | 'old' | 'bad' {
  const b = st?.backup
  if (!b) return 'none'
  if (!b.ok || (b.failed && b.failed.length)) return 'bad'
  return Date.now() - new Date(b.at).getTime() > DAY ? 'old' : 'ok'
}

export function WhereFarm({ settings, live, away, onServerCopy, onSendBack }: { settings: Settings; live: boolean; away?: string | null; onServerCopy?: boolean; onSendBack?: () => void }) {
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
  const count = grouped(st.devices).length
  return (
    <>
      <button type="button" className={`where ${st.where}`} onClick={() => setOpen(true)} title="Where the farm is, and which devices have synced">
        <i />{st.where === 'server' ? 'On your server' : 'On this computer'}
        <small>
          {count ? `${count} device${count > 1 ? 's' : ''}` : 'no phones yet'}
          {waiting ? ` · ${waiting} waiting` : ''}
          {tone === 'bad' ? ' · backup failed' : tone === 'old' ? ' · backup old' : ''}
        </small>
      </button>
      {open && createPortal(<WhereSheet settings={settings} st={st} onClose={() => setOpen(false)} onChanged={() => farmStatus(settings).then(setSt).catch(() => {})} onServerCopy={onServerCopy} onSendBack={onSendBack} />, document.body)}
    </>
  )
}

function WhereSheet({ settings, st, onClose, onChanged, onServerCopy, onSendBack }: { settings: Settings; st: FarmStatus; onClose: () => void; onChanged: () => void; onServerCopy?: boolean; onSendBack?: () => void }) {
  useEffect(() => {
    const on = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [onClose])
  const [err, setErr] = useState('')
  const tone = backupTone(st)
  const groups = grouped(st.devices)
  const fresh = groups.filter((g) => Date.now() - new Date(g.d.last_sync ?? g.d.last_seen).getTime() <= 7 * DAY)
  const old = groups.filter((g) => !fresh.includes(g))
  const extra = groups.reduce((n, g) => n + g.older.length, 0)
  const tidy = async () => {
    if (!(await ask(`Take ${extra} old entr${extra > 1 ? 'ies' : 'y'} off the list? Each device keeps its newest entry; one comes back if it syncs again.`, 'Take them off'))) return
    try { for (const g of groups) for (const d of g.older) await forgetDevice(settings, d.uid); onChanged() } catch (e) { setErr((e as Error).message) }
  }
  // naming happens in the row itself: the desktop app's window has no prompt() box
  const [naming, setNaming] = useState<{ uid: string; text: string } | null>(null)
  const [appr, setAppr] = useState<Approvals | null>(null)
  useEffect(() => { getApprovals(settings).then(setAppr).catch(() => setAppr(null)) }, [settings])
  const name = (d: FarmDevice) => setNaming({ uid: d.uid, text: d.name ?? '' })
  const saveName = async () => {
    if (!naming) return
    const n = naming.text.trim()
    if (!n) { setNaming(null); return }
    try { await renameDevice(settings, naming.uid, n); setNaming(null); onChanged() } catch (e) { setErr((e as Error).message) }
  }
  const roles = st.roles ?? { new: 'owner' as const, devices: {} }
  const roleOf = (d: FarmDevice): Role => roles.devices[d.uid] ?? roles.new
  const canSet = (st.my_role ?? 'owner') === 'owner'
  const setRole = async (d: FarmDevice, r: Role) => {
    try { await setDeviceRole(settings, d.uid, r); onChanged() } catch (e) { setErr((e as Error).message) }
  }
  const setOk = async (body: { on?: boolean; device?: string; trusted?: boolean }) => {
    try { setAppr(await setApprovals(settings, body)) } catch (e) { setErr((e as Error).message) }
  }
  const setNew = async (r: 'owner' | 'worker') => {
    try { await setNewRole(settings, r); onChanged() } catch (e) { setErr((e as Error).message) }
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
        <section className="wf-home">
          <span className="wf-icon" aria-hidden>{st.where === 'server' ? '🗄️' : '💻'}</span>
          <div>
            <small className="wf-eyebrow">The home · in charge</small>
            <b>{st.where === 'server' ? 'Your server' : 'This computer'}</b>
            <small>{st.where === 'server'
              ? <>Has the farm{st.handed_at ? ` since ${when(st.handed_at)}` : ''}. Every copy sends its changes here.</>
              : <>Has the farm{st.back_at ? `, home since ${when(st.back_at)}` : ''}. Phones sync with it here.</>}</small>
            <small className={`where-backup ${tone}`}>{st.backup
              ? <>{tone === 'bad' ? 'Last backup failed' : 'Backed up'} {ago(st.backup.at)}{st.backup.stores?.length ? ` to ${st.backup.stores.join(' and ')}` : ''}</>
              : st.where === 'server' ? 'No backup from the server yet: the first runs within six hours.' : "Backups: this computer's own (Settings › Backup)."}</small>
          </div>
        </section>

        <section>
          <h3>Copies <small className="wf-count">{fresh.length + (st.where === 'server' && onServerCopy ? 1 : 0)}</small></h3>
          <div className="wf-copies">
            {st.where === 'server' && onServerCopy && <div className="wf-copy">
              <span className="wf-icon" aria-hidden>💻</span><div><b>This computer</b><small>works at once, sends behind the scenes</small></div>
            </div>}
            {fresh.map((g) => <Tile key={g.d.uid} g={g} />)}
            {!fresh.length && !(st.where === 'server' && onServerCopy) && <p className="hint">No phone has synced in the last week.</p>}
          </div>
          {old.length > 0 && <details className="wf-old">
            <summary>Not seen for over a week ({old.length})</summary>
            <div className="wf-copies">{old.map((g) => <Tile key={g.d.uid} g={g} />)}</div>
          </details>}
        </section>

        <section className="wf-move">
          {st.where === 'server' && onServerCopy && <>
            <p className="hint">Server giving trouble? Make this computer the home: the farm comes here and the server stops taking changes. You can send it back later.</p>
            <button type="button" className="ghost" onClick={() => { onClose(); window.dispatchEvent(new Event('farmstories-take-home')) }}>Make this computer the home…</button>
          </>}
          {st.where === 'computer' && onSendBack && <>
            <p className="hint">{st.server_url ? 'Send the farm back to your server: this computer then keeps a copy and works on it.' : 'Put the farm on your own server: this computer then keeps a copy and works on it.'}</p>
            <button type="button" className="ghost" onClick={() => { onClose(); onSendBack() }}>{st.server_url ? 'Make the server the home again…' : 'Send the farm to my server…'}</button>
          </>}
        </section>

        <section className="wf-roles">
          <h3>Who may see what</h3>
          <p className="hint">No logins: each phone is known to the farm. A <b>worker</b>’s phone {ROLE_SAYS.worker}. A <b>manager</b>{' '}
            {ROLE_SAYS.manager}. The farm’s own computers are always the owner’s.</p>
          {groups.length === 0 && <p className="hint">No phone has synced yet.</p>}
          <ol className="where-devices">
            {groups.map(({ d }) => (
              <li key={d.uid}>
                <div><b>{isPhone(d) ? '📱 ' : '💻 '}{d.name ?? (isPhone(d) ? 'A phone' : 'A device')}</b>
                  <small>{ROLE_SAYS[roleOf(d)]}{roles.devices[d.uid] ? '' : ' (not chosen yet)'}</small></div>
                <select value={roleOf(d)} disabled={!canSet} aria-label={`What ${d.name ?? 'this device'} may see`}
                  onChange={(e) => setRole(d, e.target.value as Role)}>
                  {(['owner', 'manager', 'worker'] as Role[]).map((r) => <option key={r} value={r}>{ROLE_NAME[r]}</option>)}
                </select>
              </li>))}
          </ol>
          {appr && (
            <div className="wf-ok">
              <label><input type="checkbox" checked={appr.on} disabled={!canSet} onChange={(e) => setOk({ on: e.target.checked })} />{' '}
                <b>Workers’ entries wait for my OK</b></label>
              <p className="hint">Bills, work days, harvests, new plants and changes to plants sent from a worker’s phone, or through the farm assistant and WhatsApp,
                wait on Home until you approve them, then become records. Send one back with a reason and the worker does it again.
                A trusted worker’s entries are saved straight away.</p>
              {appr.on && groups.filter(({ d }) => roleOf(d) === 'worker').map(({ d }) => (
                <label key={d.uid} className="wf-trust"><input type="checkbox" checked={appr.trusted.includes(d.uid)} disabled={!canSet}
                  onChange={(e) => setOk({ device: d.uid, trusted: e.target.checked })} /> Trust {d.name ?? 'this phone'}: save straight away</label>))}
            </div>)}
          <label className="wf-new">A phone that hasn’t been given a role is{' '}
            <select value={roles.new} disabled={!canSet} onChange={(e) => setNew(e.target.value as 'owner' | 'worker')}>
              <option value="owner">an owner’s (sees everything)</option>
              <option value="worker">a worker’s (no money)</option>
            </select>
          </label>
          <p className="hint">Once workers have the pairing code, choose “a worker’s” here, so a new phone sees no money until you say so.
            This keeps money off workers’ phones; it isn’t a lock against someone set on getting past it with the code.</p>
          {!canSet && <p className="hint">Only the farm’s owner can change these.</p>}
        </section>

        <details className="wf-manage">
          <summary>Manage devices: name them, take old ones off</summary>
          {extra > 0 && <p className="hint">{extra} old entr{extra > 1 ? 'ies' : 'y'} from devices paired again (a reinstall, a new code).
            {' '}<button type="button" className="ghost" onClick={tidy}>Take the old entries off</button></p>}
          <ol className="where-devices">
            {groups.map(({ d, older }) => {
              const stale = Date.now() - new Date(d.last_seen).getTime() > 7 * DAY
              return (
                <li key={d.uid} className={stale ? 'stale' : ''}>
                  <div>
                    {naming?.uid === d.uid
                      ? <form className="wf-name" onSubmit={(e) => { e.preventDefault(); void saveName() }}>
                          <input autoFocus value={naming.text} maxLength={60} aria-label="A name for this device"
                            placeholder="Asha’s phone" onChange={(e) => setNaming({ uid: d.uid, text: e.target.value })}
                            onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); setNaming(null) } }} />
                          <button type="submit" className="primary">Save</button>
                          <button type="button" className="ghost" onClick={() => setNaming(null)}>Cancel</button>
                        </form>
                      : <b>{d.name ?? (isPhone(d) ? 'A phone' : 'A device')}</b>}
                    <small>
                      seen {ago(d.last_seen)}{d.where ? ` on ${d.where === 'server' ? 'the server' : 'this computer'}` : ''}
                      {d.app_version ? ` · app ${d.app_version}` : ''}{older.length ? ` · ${older.length} older entr${older.length > 1 ? 'ies' : 'y'}` : ''}
                    </small>
                  </div>
                  <span className={`where-wait ${d.waiting ? 'some' : ''}`}>{d.waiting == null ? '' : d.waiting ? `${d.waiting} waiting` : 'all sent'}</span>
                  <button type="button" className="ghost" onClick={() => name(d)}>Name</button>
                  <button type="button" className="ghost" onClick={() => forget(d)} aria-label={`Take ${d.name ?? 'this device'} off the list`}>×</button>
                </li>)
            })}
          </ol>
          <p className="hint">"Waiting" is what a phone still holds, counted when it last synced. If a phone changed an entry that was also changed here, both are kept: nothing is overwritten.</p>
        </details>
      </article>
    </div>
  )
}

function Tile({ g }: { g: DeviceGroup }) {
  const { d } = g
  const t = new Date(d.last_sync ?? d.last_seen).getTime()
  const tone = Date.now() - t < DAY ? 'ok' : Date.now() - t < 7 * DAY ? 'old' : 'stale'
  return (
    <div className={`wf-copy ${tone}`} title={d.app_version ? `app ${d.app_version}` : undefined}>
      <span className="wf-icon" aria-hidden>{isPhone(d) ? '📱' : '💻'}</span>
      <div>
        <b>{d.name ?? (isPhone(d) ? 'A phone' : 'A computer')}</b>
        <small><i className="wf-dot" />{ago(d.last_sync ?? d.last_seen)}{d.waiting ? ` · ${d.waiting} waiting` : ''}</small>
      </div>
    </div>
  )
}
