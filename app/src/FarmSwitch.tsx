// The farm switcher under the app's name in the sidebar: which farm file is open, recent ones, open another.
import { useEffect, useRef, useState } from 'react'
import { farmLabel, hasHost, hostForget, hostPick, shortPath, SERVER, type FarmHost } from './lib/farmhost'

// the farm on the server (docs/SELF-HOSTING.md) has the name "server" in the recent list
const label = (p: string) => (p === SERVER ? 'The farm on your server' : farmLabel(p))
const where = (p: string, host: FarmHost | null) => (p === SERVER ? (host?.server ?? '').replace(/^https?:\/\//, '') : shortPath(p))

export function FarmSwitch({ host, farmName, onOpen, onDemo, onServer, onSend, onNew }: { host: FarmHost | null; farmName: string; onOpen: (path?: string) => void; onDemo?: () => void; onNew?: () => void; onServer?: () => void; onSend?: () => void }) {
  const [open, setOpen] = useState(false)
  const [recent, setRecent] = useState<string[]>([])
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { setRecent([...(host?.recent ?? []), ...(host?.server && !host.recent.includes(SERVER) ? [SERVER] : [])]) }, [host])
  useEffect(() => {
    if (!open) return
    const off = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    window.addEventListener('mousedown', off); window.addEventListener('keydown', esc)
    return () => { window.removeEventListener('mousedown', off); window.removeEventListener('keydown', esc) }
  }, [open])
  if (!hasHost()) return <small>{farmName}</small>
  const pick = async () => { setOpen(false); const p = await hostPick(); if (p) onOpen(p) }
  return (
    <div className="fsw" ref={box}>
      <button type="button" className="fsw-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}
        title={host?.path ? where(host.path, host) : 'Open a farm'}>
        <i className={host?.running ? 'on' : host?.error ? 'bad' : ''} />{farmName || (host?.path ? label(host.path) : 'Open a farm')}<span aria-hidden>▾</span>
      </button>
      {open && (
        <div className="fsw-menu" role="menu">
          <p className="fsw-title">Farms on this computer</p>
          {recent.map((p) => (
            <div key={p} className={`fsw-row ${p === host?.path ? 'cur' : ''}`}>
              <button type="button" role="menuitem" onClick={() => { setOpen(false); if (p !== host?.path || !host?.running) onOpen(p) }}>
                <b>{label(p)}</b><small>{where(p, host)}</small>
              </button>
              {p !== host?.path && <button type="button" className="fsw-x" title="Take off this list (the file stays)" aria-label={`Take ${label(p)} off the list`}
                onClick={() => hostForget(p).then(setRecent)}>×</button>}
            </div>))}
          <button type="button" role="menuitem" className="fsw-open" onClick={pick}>Open another farm file…</button>
          {onNew && <button type="button" role="menuitem" className="fsw-open" onClick={() => { setOpen(false); onNew() }}>Start a new farm…</button>}
          {onServer && <button type="button" role="menuitem" className="fsw-open" onClick={() => { setOpen(false); onServer() }}>
            {host?.server ? 'Change my server…' : 'Use the farm on my server…'}</button>}
          {onSend && host?.server && host.running && host.path && host.path !== SERVER && <button type="button" role="menuitem" className="fsw-open"
            title="Your server becomes the farm's home again" onClick={() => { setOpen(false); onSend() }}>Send this farm to my server…</button>}
          {onDemo && <button type="button" role="menuitem" className="fsw-open" title="A made-up farm to look around: nothing in it is real"
            onClick={() => { setOpen(false); onDemo() }}>Open the demo farm</button>}
          {host?.path && <button type="button" role="menuitem" className="fsw-open" onClick={() => { setOpen(false); onOpen(host.path!) }}>Restart this farm</button>}
        </div>)}
    </div>
  )
}
