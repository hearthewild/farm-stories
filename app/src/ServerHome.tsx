// The farm on your server (docs/SELF-HOSTING.md): connecting to it, the band that says whether this computer is
// online or working on its own copy, what waits to be sent, and the two moves of the farm's home: "Make this computer
// the farm's home" (the server lets go, or this copy takes over when the server is gone) and "Send this farm to my
// server". The app always talks to the engine on this computer; in server mode that engine passes everything to the
// server and keeps the copy (engine/farmstories/homecopy.py).
import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { copyRefresh, copyState, farmStatus, homeKeep, homeSend, homeTake, outboxDrop, type CopyState, type FarmDevice, type Settings } from './farm'
import { hostSent, hostServerUse, pickFolder, type FarmHost } from './lib/farmhost'
import { ask } from './lib/ask'

const DAY = 864e5
function ago(at: string | null | undefined): string {
  if (!at) return 'never'
  const ms = Date.now() - new Date(at).getTime()
  if (ms < 90e3) return 'just now'
  if (ms < 36e5) return `${Math.round(ms / 6e4)} min ago`
  if (ms < DAY) return `${Math.round(ms / 36e5)} h ago`
  return `${Math.round(ms / DAY)} days ago`
}
const when = (at: string | null | undefined) => (at ? new Date(at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '')
const mb = (n?: number) => `${Math.round((n ?? 0) / 1048576)} MB`

/** "Use the farm on my server": the address and the farm's computer code, typed here once. */
export function ServerConnect({ host, onDone, onClose }: { host: FarmHost | null; onDone: (h: FarmHost) => void; onClose: () => void }) {
  const [url, setUrl] = useState(host?.server ?? '')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const h = await hostServerUse(url, code)
      if (h.error) setErr(h.error); else onDone(h)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <div className="scrim" onClick={onClose}>
      <article className="sheet" onClick={(e) => e.stopPropagation()} aria-label="Use the farm on my server">
        <button className="kind-x" aria-label="Close" onClick={onClose}>×</button>
        <h2>Use the farm on my server</h2>
        <p className="hint">This computer works on the farm on your server, and keeps a full copy of it here (photos, papers and the locked vault too), so it can be read, and field notes written, when the server can't be reached.</p>
        <label>Server address<input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://farm-server.your-tailnet.ts.net:8787" autoFocus /></label>
        <label>The farm's computer code<input value={code} onChange={(e) => setCode(e.target.value)} placeholder="0000-0000-0000" autoComplete="off" /></label>
        <p className="hint">Not the phones' pairing code: the computer code lets this computer copy the whole farm, so phones never get it. Find it in <b>Settings › Your farm</b> on the computer that sent the farm to the server, or on the server with <code>farmstories computer-code FARM</code>. A computer that sent the farm there finds it on its own. The code is kept only on this computer. The first copy is big (the whole farm); it is made in the background while you work.</p>
        {err && <p className="err">{err}</p>}
        <div className="set-actions">
          <button className="solid" disabled={busy || !url.trim() || !code.trim()} onClick={go}>{busy ? 'Connecting…' : 'Use it'}</button>
          <button className="ghost" onClick={onClose}>Cancel</button>
        </div>
      </article>
    </div>
  )
}

/** The band at the top while the farm is on the server: offline, copying, or changes waiting to be sent. */
export function CopyBand({ settings, onOpen }: { settings: Settings; onOpen: (path: string) => void }) {
  const [st, setSt] = useState<CopyState | null>(null)
  const [open, setOpen] = useState(false)
  const [takeFirst, setTakeFirst] = useState(false)
  const seen = useRef<string | null>(null)
  const seenNews = useRef<string | null>(null)
  const [asked, setAsked] = useState(false)
  const get = useCallback(() => copyState(settings).then((x) => {
    // a new copy came in (a phone's entries, another computer's): the open pages show it without being reopened
    // (a copy of only this computer's own changes just refreshes the data; one with news also reloads the page)
    if (x.copied_at && seen.current && x.copied_at !== seen.current) {
      window.dispatchEvent(new CustomEvent('farmstories-copied', { detail: { news: !!x.news_at && x.news_at !== seenNews.current } }))
    }
    seen.current = x.copied_at
    seenNews.current = x.news_at ?? null
    setSt(x)
  }).catch(() => setSt(null)), [settings])
  const syncNow = () => {
    setAsked(true)
    copyRefresh(settings).catch(() => {}).finally(() => {
      get()
      window.setTimeout(get, 2000); window.setTimeout(get, 6000); window.setTimeout(() => { setAsked(false); get() }, 12000)
    })
  }
  useEffect(() => {
    get()
    const t = window.setInterval(get, 8e3)
    // a save: show "sending" now, then "all sent" a moment later
    const saved = () => { get(); window.setTimeout(get, 1500); window.setTimeout(get, 5000) }
    window.addEventListener('farmstories-change', saved)
    // "Where is my farm" › Make this computer the home: this dialog, at that step
    const take = () => { setTakeFirst(true); setOpen(true) }
    window.addEventListener('farmstories-take-home', take)
    return () => { window.clearInterval(t); window.removeEventListener('farmstories-change', saved); window.removeEventListener('farmstories-take-home', take) }
  }, [get])
  if (!st) return null
  const p = st.progress
  const copying = st.busy && p?.total ? ` ${Math.min(100, Math.round(100 * (p.done ?? 0) / p.total))}% of ${p.stage === 'farm' ? 'the farm file' : p.stage === 'vault' ? "the vault's locked files" : 'photos and papers'}` : ''
  const failed = st.outbox.filter((x) => x.state === 'failed').length
  const tone = st.moved ? 'moved' : !st.online ? 'off' : failed ? 'bad' : st.busy || st.waiting ? 'busy' : 'ok'
  const text = st.moved ? `This computer is now the farm's home (${st.moved.how === 'moved' ? 'moved from the server' : 'taken over from the copy'}).`
    : !st.online ? (st.has_copy ? (st.local_first
      ? `Offline: working on your copy from ${when(st.copied_at)}.${st.waiting ? ` ${st.waiting} change${st.waiting > 1 ? 's' : ''} will go to the farm when it is back.` : ' Changes you make go to the farm when it is back.'}`
      : `Offline: your copy from ${when(st.copied_at)}. Field notes, journal entries, records, photos and papers you add now go to the farm when it is back.`)
      : "The server can't be reached, and this computer has no copy of the farm yet.")
    : st.busy && !(st.local_first && st.has_copy) ? `Copying the farm to this computer…${copying}`
    : failed ? `${failed} change${failed > 1 ? 's' : ''} from this computer could not be sent. Have a look.`
    : st.waiting ? `Sending ${st.waiting} change${st.waiting > 1 ? 's' : ''}${st.local_first ? '' : ' made offline'} to the farm…`
    : null
  return (
    <>
      {text
        ? <button type="button" className={`copy-band ${tone}`} onClick={() => setOpen(true)}>{text}{st.moved ? ' Open it.' : ''}</button>
        : <button type="button" className="copy-band quiet" onClick={() => setOpen(true)} title="This computer's copy of the farm">
          {st.local_first ? (st.busy ? <>All saved · bringing in the farm's latest…</> : <>All saved · sent to the farm · copy {ago(st.copied_at)}</>) : <>Copy {ago(st.copied_at)}</>}</button>}
      {st.online && !st.moved && <button type="button" className="copy-sync" disabled={asked || !!st.busy} onClick={syncNow}
        title="Send what is waiting and bring in the farm's latest (a phone's entries) now">{asked || st.busy ? 'Syncing…' : 'Sync now'}</button>}
      {open && createPortal(<CopySheet settings={settings} st={st} onChanged={get} onClose={() => { setOpen(false); setTakeFirst(false) }} onOpen={onOpen} takeFirst={takeFirst} />, document.body)}
    </>
  )
}

function CopySheet({ settings, st, onChanged, onClose, onOpen, takeFirst }: { settings: Settings; st: CopyState; onChanged: () => void; onClose: () => void; onOpen: (path: string) => void; takeFirst?: boolean }) {
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState('')
  const [others, setOthers] = useState<FarmDevice[] | null>(null)
  const [taking, setTaking] = useState(!!takeFirst)
  useEffect(() => {
    const on = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [onClose])
  useEffect(() => {
    if (!taking || !st.online) return
    farmStatus(settings).then((x) => setOthers(x.devices.filter((d) => d.kind === 'computer'))).catch(() => setOthers(null))
  }, [taking, st.online, settings])
  const take = async () => {
    const folder = await pickFolder('Choose the folder for the farm on this computer (an empty one)')
    if (!folder) return
    setBusy('Moving the farm here…'); setErr('')
    try {
      const r = await homeTake(settings, folder)
      onChanged()
      if (failed.length || r.failed) return   // what the farm refused is only listed here: shown before the farm is opened
      onOpen(r.farm)
      onClose()
    } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const p = st.progress
  const failed = st.outbox.filter((x) => x.state === 'failed')
  const outbox = (
    <ol className="copy-outbox">
      {(st.moved ? failed : st.outbox).map((x) => (
        <li key={x.id} className={x.state}>
          <b>{x.label ?? x.path}</b> <small>{when(x.at)}{x.state === 'failed' ? ` · not taken: ${x.error}` : ' · waiting'}</small>
          {x.state === 'failed' && <button type="button" className="ghost" onClick={async () => {
            if (await ask('Let this change go? It is in this computer\'s copy only, and will not reach the farm.', 'Let it go')) outboxDrop(settings, x.id).then(onChanged)
          }}>Let it go</button>}
        </li>))}
    </ol>)
  return (
    <div className="scrim" onClick={onClose}>
      <article className="sheet copy-sheet" onClick={(e) => e.stopPropagation()} aria-label="The farm on your server">
        <button className="kind-x" aria-label="Close" onClick={onClose}>×</button>
        <h2>The farm on your server</h2>
        {err && <p className="err">{err}</p>}
        {st.moved ? <section>
          <p>This computer is now the farm's home: <code>{st.moved.farm}</code></p>
          {failed.length > 0 && <>
            <p className="err">The farm didn't take {failed.length === 1 ? 'this change' : `these ${failed.length} changes`} from this computer. Note {failed.length === 1 ? 'it' : 'them'} down and enter {failed.length === 1 ? 'it' : 'them'} again in the farm:</p>
            {outbox}
          </>}
          <button className="solid" onClick={() => { onOpen(st.moved!.farm); onClose() }}>Open it</button>
        </section> : <>
          <section>
            <h3>{st.online ? 'Online' : 'Offline'}</h3>
            <p className="hint">
              Server <code>{st.server}</code> · last answered {ago(st.server_seen_at)}<br />
              This computer's copy: {st.has_copy ? `${when(st.copied_at)} (${ago(st.copied_at)})` : 'not made yet'}
              {st.busy && p?.total ? ` · copying ${mb(p.done)} of ${mb(p.total)}` : ''}
            </p>
            {st.error && <p className="err">{st.error}</p>}
            <button className="ghost" disabled={!st.online || !!st.busy} onClick={() => copyRefresh(settings).then(onChanged)}>Refresh the copy now</button>
          </section>
          <section>
            <h3>Made offline, waiting to be sent</h3>
            {!st.outbox.length && <p className="hint">Nothing waiting.</p>}
            {outbox}
            <p className="hint">{st.local_first
              ? 'Your everyday changes (records, the map, plants, tasks, money, the journal, undo) are made on this computer at once and sent to the farm behind the scenes, online or offline. Reading papers with AI, imports, settings and backups go to the farm and wait for it.'
              : 'Offline, this computer takes journal entries, work days, harvests and other new records, new plants on the map, photos, papers and vault papers. Changing or deleting what is already there waits for the server.'}</p>
          </section>
          <section>
            <h3>Make this computer the farm's home</h3>
            {!taking ? <>
              <p className="hint">For when you move the farm off the server, or the server is gone for good.</p>
              <button className="ghost" onClick={() => setTaking(true)}>Make this computer the farm's home…</button>
            </> : <>
              {st.online
                ? <p>The server answers, so it lets go: it takes a last snapshot, stops taking changes, and this computer fetches the last of the farm. Phones then keep their notes until they are pointed at this computer.</p>
                : <p><b>The server can't be reached</b> (it last answered {ago(st.server_seen_at)}). This computer's copy, from <b>{when(st.copied_at)}</b> ({ago(st.copied_at)}), becomes the farm{st.waiting ? `, with the ${st.waiting} change${st.waiting > 1 ? 's' : ''} made here since` : ''}. Anything the server took after that comes across if it ever answers again, and it then stops taking changes.</p>}
              {others && others.length > 0 && <>
                <p className="hint">Computers that use the farm on the server (the freshest copy is the one that talked to the server last):</p>
                <ul className="copy-others">{others.map((d) => <li key={d.uid}>{d.name ?? 'A computer'} · {ago(d.last_seen)}</li>)}</ul>
              </>}
              {!st.online && <p className="hint">If another computer has a newer copy, make that one the home instead.</p>}
              {failed.length > 0 && <p className="err">{failed.length} change{failed.length > 1 ? 's' : ''} from this computer {failed.length > 1 ? 'were' : 'was'} not taken by the farm (the list above) and won't be in it. {failed.length > 1 ? 'They stay' : 'It stays'} listed here after the move.</p>}
              <div className="set-actions">
                <button className="solid" disabled={!!busy || !st.has_copy} onClick={take}>{busy || 'Choose a folder and make it the home…'}</button>
                <button className="ghost" onClick={() => setTaking(false)}>Not now</button>
              </div>
            </>}
          </section>
        </>}
      </article>
    </div>
  )
}

/** On the computer that is the farm's home, when a server is set: send the farm back to it. */
export function SendHome({ settings, path, onDone, onClose }: { settings: Settings; path: string; onDone: (h: FarmHost) => void; onClose: () => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      await homeSend(settings)
      onDone(await hostSent(path))
    } catch (e) { setErr((e as Error).message); setBusy(false); look() }
  }
  // the line dropped at the very end of an earlier try: nobody knows yet which of the two has the farm
  const [doubt, setDoubt] = useState(false)
  const look = useCallback(() => { farmStatus(settings).then((x) => setDoubt(!!x.unsettled)).catch(() => {}) }, [settings])
  useEffect(look, [look])
  const keep = async () => {
    if (!await ask('Keep the farm on this computer? Do this only when the server is gone or can’t be started. If it does come back, it stops taking changes by itself, and what phones sent it comes here.', 'Keep it here')) return
    try { await homeKeep(settings); onClose() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <div className="scrim" onClick={busy ? undefined : onClose}>
      <article className="sheet" onClick={(e) => e.stopPropagation()} aria-label="Send this farm to my server">
        <h2>Send this farm to my server</h2>
        <p>The farm, its new photos and papers, and the vault's locked files go to your server, which becomes the farm's home again. Only the parts it doesn't have travel. This file is then put aside (renamed <code>.on-server</code>) and the app uses the farm on the server, with a copy here.</p>
        {err ? <p className="err">{err}</p> : doubt && <p className="err">The line dropped at the very end last time, so it isn’t known yet whether the server has the farm. Send it again: the server says, and it is finished. Until then nothing can be saved here.</p>}
        <div className="set-actions">
          <button className="solid" disabled={busy} onClick={go}>{busy ? 'Sending…' : doubt ? 'Send it again' : 'Send it'}</button>
          {doubt && <button className="ghost" disabled={busy} onClick={keep}>The server is gone: keep the farm here…</button>}
          <button className="ghost" disabled={busy} onClick={onClose}>Cancel</button>
        </div>
      </article>
    </div>
  )
}
