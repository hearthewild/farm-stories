// Settings: one wide panel with a list of sections on the left. Each section is a card that saves itself, so
// nothing waits on a single Save button at the bottom of a long scroll.
import { CopyCode } from './lib/CopyCode'
import { KEY, OS_NAME, serveCommand } from './lib/paths'
import { PROJECT } from '../../shared/project'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { computerCode, copyState, getAbout, type CopyState, type FarmAbout, type Settings } from './farm'
import { AboutCard } from './Board'
import { useMoney } from './lib/money'
import { MORE } from './lib/currency'
import { CHOICES, getUnits, IMPERIAL, METRIC, setUnits, type Units } from './lib/units'
import { LocationBox } from './Location'
import { MailSettingsBox } from './Mail'
import { BackupBox } from './Backup'
import { AiCard } from './AiSettings'
import { FarmOSBox } from './FarmOS'
import { setTextSize, textSize, TEXT_SIZES } from './lib/textsize'
import { farmLabel, hasHost, hostAlone, hostPick, hostStop, revealFile, SERVER, shortPath, type FarmHost } from './lib/farmhost'

type Sec = { id: string; title: string; blurb: string; icon: ReactNode; needsFarm?: boolean }

const I = (d: string) => <svg viewBox="0 0 24 24" aria-hidden="true"><path d={d} /></svg>
const SECTIONS: Sec[] = [
  { id: 'farm', title: 'Your farm', blurb: 'Which farm this app talks to', icon: I('M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z') },
  { id: 'place', title: 'Location', blurb: 'GPS point for weather and rain records', icon: I('M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12zM12 12.6a2.6 2.6 0 1 0 0-5.2 2.6 2.6 0 0 0 0 5.2z'), needsFarm: true },
  { id: 'ai', title: 'AI', blurb: 'On or off, and your own Claude API key', icon: I('M12 3l1.8 4.6L18 9.4l-4.2 1.8L12 16l-1.8-4.8L6 9.4l4.2-1.8zM18.5 15l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8zM5 15l.6 1.4L7 17l-1.4.6L5 19l-.6-1.4L3 17l1.4-.6z'), needsFarm: true },
  { id: 'maps', title: 'Maps', blurb: 'Map backgrounds', icon: I('M9 4L3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14') },
  { id: 'money', title: 'Money', blurb: 'Currencies for the books', icon: I('M4 7h16v10H4zM12 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM4 10h2M18 14h2'), needsFarm: true },
  { id: 'units', title: 'Units', blurb: 'Metric or imperial on this computer', icon: I('M3 17l14-14 4 4L7 21zM7 13l2 2M10 10l2 2M13 7l2 2') },
  { id: 'text', title: 'Text size', blurb: 'Bigger words on this computer', icon: I('M4 19L9 5l5 14M5.8 14h6.4M15 19l3-8 3 8M15.9 16.6h4.2') },
  { id: 'mail', title: 'Email alerts', blurb: 'Morning to-dos, rain and certificate reminders', icon: I('M3 6h18v12H3zM3 7l9 6 9-6'), needsFarm: true },
  { id: 'farmos', title: 'Bring in from farmOS', blurb: 'Your farmOS history, read once into this farm', icon: I('M4 20h16M6 20V10l6-5 6 5v10M10 20v-5h4v5M3 4l3 3M21 4l-3 3'), needsFarm: true },
  { id: 'backup', title: 'Backups', blurb: 'Locked copies in your cloud folder', icon: I('M7 18a5 5 0 1 1 1-9.9A6 6 0 0 1 19.5 10 4 4 0 0 1 18 18zM12 10v6M9.5 13.5L12 16l2.5-2.5'), needsFarm: true },
]

function Card({ s, children, open }: { s: Sec; children: ReactNode; open: boolean }) {
  return (
    <section id={`set-${s.id}`} className="set-card" data-open={open}>
      <header><span className="set-icon">{s.icon}</span><div><h3>{s.title}</h3><p>{s.blurb}</p></div></header>
      {open ? children : <p className="hint">Connect to your farm first (Your farm, above).</p>}
    </section>
  )
}

function Saved({ msg }: { msg: string }) { return msg ? <span className={`set-saved ${msg.startsWith('✓') ? 'ok' : 'bad'}`} role="status">{msg}</span> : null }

function HostCard({ host, settings, onOpenFarm, onNewFarm }: { host: FarmHost | null; settings: Settings; onOpenFarm: (p?: string) => void; onNewFarm?: () => void }) {
  const [busy, setBusy] = useState('')
  const [h, setH] = useState(host)
  useEffect(() => { setH(host); setBusy('') }, [host])
  // the farm on the server: phones go to the server, and this computer keeps a copy (its folder, the farm's codes)
  const onServer = h?.path === SERVER
  const [cs, setCs] = useState<CopyState | null>(null)
  const [noCs, setNoCs] = useState(false)
  const [cc, setCc] = useState('')
  useEffect(() => {
    setCs(null); setCc(''); setNoCs(false)
    if (!h?.running) return
    if (onServer) copyState(settings).then(setCs).catch(() => setNoCs(true))
    else computerCode(settings).then((r) => setCc(r.computer_code)).catch(() => setCc(''))
  }, [h?.running, onServer, settings])
  const [name, ...others] = h?.phone ?? []
  const go = (what: string, p?: string) => { setBusy(what); onOpenFarm(p) }
  return (
    <>
      <div className={`host-now ${h?.running ? 'on' : h?.error ? 'bad' : ''}`}>
        <i />
        <div>
          <b>{onServer ? 'The farm on your server' : h?.path ? farmLabel(h.path) : 'No farm open'}</b>
          <small>{onServer ? (h?.server ?? '').replace(/^https?:\/\//, '') : h?.path ? shortPath(h.path) : 'Open a farm file (.gpkg) to start.'}</small>
          <small>{h?.running ? (onServer ? (!cs ? (noCs ? 'Open. The copy on this computer could not be checked just now.' : 'Open. Asking the server…') : cs.online ? 'Open, with a copy kept on this computer.' : 'Open from the copy on this computer (the server is not answering).') : 'Running on this computer.') : h?.error ?? 'Stopped.'}</small>
        </div>
      </div>
      <div className="set-actions">
        <button type="button" className="solid" aria-busy={busy === 'restart'} disabled={!!busy || !h?.path} onClick={() => go('restart', h!.path!)}>{h?.running ? 'Restart' : 'Start'}</button>
        <button type="button" className="ghost" aria-busy={busy === 'open'} disabled={!!busy} onClick={async () => { const p = await hostPick(); if (p) go('open', p) }}>Open another farm…</button>
        {onNewFarm && <button type="button" className="ghost" disabled={!!busy} onClick={onNewFarm}>Start a new farm…</button>}
        {h?.running && <button type="button" className="ghost" aria-busy={busy === 'stop'} disabled={!!busy} onClick={() => { setBusy('stop'); hostStop().then((x) => { setH(x); setBusy('') }) }}>Stop</button>}
      </div>
      {h?.path && !onServer && <label className="host-alone">
        <input type="checkbox" checked={!!h.alone} disabled={!!busy} onChange={(e) => { setBusy('alone'); hostAlone(e.target.checked).then((x) => { setH(x); setBusy('') }) }} />
        <span><b>Only this computer</b> — phones can't reach the farm. Turn it on when this computer is on a Wi-Fi you don't trust (a café, a hotel). While it is off, any device on the same Wi-Fi can find the farm, and syncs only with the pairing code.</span>
      </label>}
      {h?.running && !onServer && !h.alone && h.code && <div className="host-phone">
        <p className="hint">For the phone app (Sync tab), on the same Wi-Fi:</p>
        <div className="set-grid"><label>Computer address<CopyCode text={name ?? h.address ?? ''} /></label><label>Pairing code<CopyCode text={h.code} /></label></div>
        {others.length > 0 && <p className="hint">If the phone can't find it by name, use <code>{others.join(' or ')}</code> (that number can change when the router restarts).</p>}
        {cc && <p className="hint">Computer code, for another computer to use this farm once it is on your server: <CopyCode text={cc} />. Never give it to a phone: it can copy or replace the whole farm.</p>}
      </div>}
      {h?.running && onServer && <div className="host-phone">
        <p className="hint">Phones sync with your server, from anywhere on your private network:</p>
        <div className="set-grid"><label>Server address<CopyCode text={h.server ?? cs?.server ?? ''} /></label><label>Pairing code{cs?.pairing_code ? <CopyCode text={cs.pairing_code} /> : <code>{cs ? 'after the first copy' : '…'}</code>}</label></div>
        {cs?.folder && <div className="host-copy">
          <p className="hint">This computer's copy of the farm, read when the server can't be reached (changes made then wait
            and go to the server when it is back). The farm file, its photos and its locked papers sit side by side:</p>
          <code className="host-path">{cs.file ?? cs.folder}</code>
          <p className="hint">{cs.folder.includes('/Library/') ? 'It is in your own Library, inside your home folder, which Finder hides: use the button. ' : ''}
            For a backup by hand, copy the whole folder while Farm Stories is closed.</p>
          {hasHost() && <button type="button" className="ghost" onClick={() => revealFile(cs.file ?? cs.folder!)}>{OS_NAME === 'windows' ? 'Show in File Explorer' : OS_NAME === 'mac' ? 'Show in Finder' : 'Show the file'}</button>}
        </div>}
        {cs?.computer_code && <p className="hint">Computer code, for another computer: <CopyCode text={cs.computer_code} />. Never give it to a phone.</p>}
        {cs?.code_refused && <p className="err">{cs.error}</p>}
      </div>}
      {h?.error && h.log && <p className="hint">The farm's messages are in <code>{shortPath(h.log)}</code>.</p>}
      <p className="hint" style={{ marginTop: 12 }}>The farm starts when you open Farm Stories and stops cleanly when you quit it. Switch farms from the menu under the app's name too.</p>
    </>
  )
}

function FarmCard({ s, setS, onSave }: { s: Settings; setS: (s: Settings) => void; onSave: (s: Settings) => void }) {
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const test = async () => {
    setBusy(true); setMsg('')
    try {
      const r = await fetch(s.address.replace(/\/$/, '') + '/backup', { headers: { 'X-Farm-Code': s.code } })
      if (r.status === 401 || r.status === 403) setMsg('The pairing code is not right')
      else if (!r.ok) setMsg(`The farm answered, but with an error (${r.status})`)
      else { onSave(s); setMsg('✓ Connected and saved') }
    } catch { setMsg('No farm answers at that address. Is the farm server running?') }
    setBusy(false)
  }
  return (
    <>
      <div className="set-grid">
        <label>Farm address<input value={s.address} onChange={(e) => setS({ ...s, address: e.target.value })} /></label>
        <label>Pairing code<input value={s.code} onChange={(e) => setS({ ...s, code: e.target.value })} placeholder="1234-5678-9012" /></label>
      </div>
      <div className="set-actions"><button type="button" className="solid" aria-busy={busy} disabled={busy} onClick={test}>Connect</button><Saved msg={msg} /></div>
    </>
  )
}

/** The farm's write-up, shown at the top of the dashboard: edit it here or on the dashboard itself. */
function AboutSettings({ settings }: { settings: Settings }) {
  const [about, setAbout] = useState<FarmAbout | null>(null)
  useEffect(() => { getAbout(settings).then(setAbout).catch(() => setAbout(null)) }, [settings])
  if (!about) return null
  return <div className="set-about"><h3>About this farm</h3><AboutCard settings={settings} about={about} onSaved={setAbout} editable /></div>
}

function TextSizeCard() {
  const [v, setV] = useState(textSize)
  useEffect(() => { const on = () => setV(textSize()); window.addEventListener('farmstories-textsize', on); return () => window.removeEventListener('farmstories-textsize', on) }, [])
  return (
    <>
      <div className="set-textsizes" role="radiogroup" aria-label="Text size">
        {TEXT_SIZES.map(([x, label]) => (
          <button key={x} type="button" role="radio" aria-checked={Math.abs(v - x) < 0.005} className={Math.abs(v - x) < 0.005 ? 'on' : ''}
            onClick={() => setTextSize(x)} style={{ fontSize: `calc(1rem * ${x} / var(--text))` }}>{label}</button>
        ))}
      </div>
      <p className="hint">Only the words grow; maps, pictures and spacing stay as they are. {KEY.mod}+ and {KEY.mod}− change it from any page, {KEY.mod}0 goes back to Standard.</p>
    </>
  )
}

function MapsCard() {
  return (
    <>
      <p className="hint">Nothing to set up. Three backgrounds, none needing an account or a key:</p>
      <ul className="set-steps">
        <li><b>Plain</b>: no background, works offline.</li>
        <li><b>Map</b>: OpenStreetMap roads, villages and streams (needs the internet).</li>
        <li><b>Satellite</b>: the farm's own pictures from the EU's Sentinel-2 satellites, a new clear one about every month,
          kept in the farm folder so they work offline. Each dot of colour is 10 m: fields, groves and water, not single trees.
          Fetch or refresh them on <b>Land over time</b>.</li>
      </ul>
    </>
  )
}

function MoneyCard({ settings }: { settings: Settings }) {
  const mo = useMoney(settings)
  const [cur, setCur] = useState<{ base: string; display: string } | null>(null)
  const [msg, setMsg] = useState('')
  const c = cur ?? { base: mo.base, display: mo.display }
  const list = [...new Set([c.base, c.display, ...(mo.currencies.length ? mo.currencies : ['INR', 'USD', 'EUR', 'GBP', 'AUD']), ...MORE])]
  return (
    <>
      <p className="hint">The books are kept in the base currency; each bill is turned into it at the rate of its own day, so bills stay right if you change it later. Wages, machine costs, stock and budgets are plain numbers: they are read as the base currency, so type them again after a change. Screens show the display currency at today's rate (European Central Bank).</p>
      <div className="set-grid">
        <label>Base currency<select value={c.base} disabled={!mo.known} onChange={(e) => setCur({ ...c, base: e.target.value })}>{mo.known ? list.map((x) => <option key={x}>{x}</option>) : <option value={c.base}>…</option>}</select></label>
        <label>Show money in<select value={c.display} disabled={!mo.known} onChange={(e) => setCur({ ...c, display: e.target.value })}>{mo.known ? list.map((x) => <option key={x}>{x}</option>) : <option value={c.display}>…</option>}</select></label>
      </div>
      <div className="set-actions">
        <button type="button" className="solid" disabled={!cur} onClick={() => cur && mo.save(cur).then(() => { setCur(null); setMsg('✓ Saved') }).catch((x: Error) => setMsg(x.message))}>Save</button><Saved msg={msg} />
      </div>
    </>
  )
}

function UnitsCard() {
  const [un, setUn] = useState<Units>(getUnits)
  const [msg, setMsg] = useState('')
  const put = (u: Units) => { setUn(u); setUnits(u); setMsg('✓ Saved') }
  return (
    <>
      <p className="hint">How numbers are shown on this computer. The farm file always keeps metric, so this never changes a record. The farm’s phones follow this choice of metres or feet, unless a phone chooses its own.</p>
      <div className="units-quick">
        <button type="button" className={`ghost small ${JSON.stringify(un) === JSON.stringify(METRIC) ? 'on' : ''}`} onClick={() => put(METRIC)}>All metric</button>
        <button type="button" className={`ghost small ${JSON.stringify(un) === JSON.stringify(IMPERIAL) ? 'on' : ''}`} onClick={() => put(IMPERIAL)}>All imperial</button>
        <Saved msg={msg} />
      </div>
      <div className="set-grid three">
        {CHOICES.map((c) => (
          <label key={c.key}>{c.label}<select value={un[c.key]} onChange={(e) => put({ ...un, [c.key]: e.target.value } as Units)}>
            {c.opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        ))}
      </div>
    </>
  )
}

export function SettingsPanel({ settings, reached, onSave, onClose, host, onOpenFarm, onNewFarm, start }: { settings: Settings; reached: boolean; onSave: (s: Settings) => void; onClose: () => void; host: FarmHost | null; onOpenFarm: (p?: string) => void; onNewFarm?: () => void; start?: string }) {
  const [s, setS] = useState(settings)
  useEffect(() => setS(settings), [settings])
  const [at, setAt] = useState('farm')
  const body = useRef<HTMLDivElement>(null)
  const live = !!settings.code
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [onClose])
  useEffect(() => {   // highlight the section being read
    const el = body.current; if (!el) return
    const io = new IntersectionObserver((es) => { const v = es.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0]; if (v) setAt(v.target.id.slice(4)) },
      { root: el, rootMargin: '0px 0px -65% 0px' })
    el.querySelectorAll('.set-card').forEach((c) => io.observe(c)); return () => io.disconnect()
  }, [])
  const go = (id: string) => { setAt(id); body.current?.querySelector(`#set-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
  useEffect(() => { if (start) setTimeout(() => body.current?.querySelector(`#set-${start}`)?.scrollIntoView({ block: 'start' }), 50) }, [start])
  const card = (id: string, child: ReactNode) => { const x = SECTIONS.find((q) => q.id === id)!; return <Card key={id} s={x} open={!x.needsFarm || live}>{child}</Card> }
  return (
    <div className="scrim" onClick={onClose}>
      <div className="settings" role="dialog" aria-label="Settings" onClick={(e) => e.stopPropagation()}>
        <nav className="set-nav">
          <h2>Settings</h2>
          <p className={`set-conn ${live && reached ? 'on' : ''}`}><i />{!live ? 'Not connected' : reached ? 'Farm connected' : 'Farm not reached yet'}</p>
          {SECTIONS.map((x) => (
            <button key={x.id} type="button" className={at === x.id ? 'on' : ''} onClick={() => go(x.id)}>
              <span className="set-icon">{x.icon}</span>{x.title}
            </button>))}
          <p className="set-about">Farm Stories {__APP_VERSION__} <b className="beta">{PROJECT.stage}</b><br />
            <a href={PROJECT.feedback} target="_blank" rel="noreferrer">Report a problem or share an idea ↗</a></p>
        </nav>
        <div className="set-body" ref={body}>
          <button type="button" className="set-close" aria-label="Close settings" onClick={onClose}>×</button>
          {card('farm', hasHost() ? <>
            <HostCard host={host} settings={settings} onOpenFarm={onOpenFarm} onNewFarm={onNewFarm} />
            <details className="set-more"><summary>Connect to a farm on another computer instead</summary><FarmCard s={s} setS={setS} onSave={onSave} /></details>
            {live && <AboutSettings settings={settings} />}
          </> : <>
            <FarmCard s={s} setS={setS} onSave={onSave} />
            <details className="set-more"><summary>How to start the farm on this computer</summary>
              <p className="hint">In the engine folder run <code>{serveCommand()}</code>, then copy the pairing code it prints.</p></details>
            {live && <AboutSettings settings={settings} />}
          </>)}
          {card('place', <LocationBox settings={settings} />)}
          {card('ai', <AiCard settings={settings} />)}
          {card('maps', <MapsCard />)}
          {card('money', <MoneyCard settings={settings} />)}
          {card('units', <UnitsCard />)}
          {card('text', <TextSizeCard />)}
          {card('mail', <MailSettingsBox settings={settings} />)}
          {card('farmos', <FarmOSBox settings={settings} />)}
          {card('backup', <BackupBox settings={settings} />)}
        </div>
      </div>
    </div>
  )
}
