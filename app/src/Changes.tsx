// Undo for the whole app. Every save is recorded by the engine (see engine/farmstories/changes.py):
// - after a save, a small note offers "Undo" for a few seconds;
// - Cmd-Z and Shift-Cmd-Z undo and redo anywhere outside a text box (the map keeps its own, for drawing);
// - Recent changes lists them all, each with Undo or Redo.
import { KEY } from './lib/paths'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { said, useUnits } from './lib/units'
import { listChanges, undoChange, type Change, type ChangeGo, type ChangeNote, type Settings } from './farm'

type Toast = { text: string; act?: { label: string; run: () => void }; err?: boolean }

const typing = (t: EventTarget | null) => {
  const el = t as HTMLElement | null
  return !!el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName))
}

export function UndoHost({ settings, live, skipKeys, onChanged }: { settings: Settings; live: boolean; skipKeys: boolean; onChanged: () => void }) {
  const [toast, setToast] = useState<Toast | null>(null)
  const u = useUnits()
  const timer = useRef<number | undefined>(undefined)
  const busy = useRef(false)
  const show = useCallback((t: Toast | null, ms = 8000) => {
    window.clearTimeout(timer.current)
    setToast(t)
    if (t) timer.current = window.setTimeout(() => setToast(null), ms)
  }, [])

  const run = useCallback(async (id: number | null, want: 'undo' | 'redo') => {
    if (busy.current) return
    busy.current = true
    try {
      const r = await undoChange(settings, id, want)
      onChanged()
      show(r.kind === 'undo'
        ? { text: r.label, act: { label: 'Redo', run: () => run(null, 'redo') } }
        : { text: r.label, act: { label: 'Undo', run: () => run(null, 'undo') } })
    } catch (e) {
      show({ text: (e as Error).message, err: true }, 10000)
    } finally { busy.current = false }
  }, [settings, onChanged, show])

  // after a save: "Saved … Undo"
  useEffect(() => {
    const on = (e: Event) => {
      const n = (e as CustomEvent<ChangeNote>).detail
      if (n.path.startsWith('/map/')) return  // the map has its own undo, with its own note
      show({ text: n.label, act: { label: 'Undo', run: () => run(n.id, 'undo') } })
    }
    window.addEventListener('farmstories-change', on)
    return () => window.removeEventListener('farmstories-change', on)
  }, [run, show])

  // Cmd-Z / Shift-Cmd-Z
  useEffect(() => {
    if (!live) return
    const on = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey || e.key.toLowerCase() !== 'z' || skipKeys || typing(e.target)) return
      e.preventDefault()
      run(null, e.shiftKey ? 'redo' : 'undo')
    }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [live, skipKeys, run])

  useEffect(() => () => window.clearTimeout(timer.current), [])
  if (!toast) return null
  return (
    <div className={`undo-toast${toast.err ? ' err' : ''}`} role="status" aria-live="polite">
      <span>{said(toast.text, u)}</span>
      {toast.act && <button onClick={() => { const a = toast.act!; show(null); a.run() }}>{toast.act.label}</button>}
      <button className="x" aria-label="Close" onClick={() => show(null)}>×</button>
    </div>
  )
}

const when = (at: string) => {
  const d = new Date(at)
  const today = new Date().toDateString() === d.toDateString()
  const t = d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
  return today ? t : `${d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}, ${t}`
}

const isHere = (c: Change) => !c.device || c.device.startsWith('desktop')
const deviceName = (c: Change) => isHere(c) ? 'this computer' : (c.who || (c.device?.startsWith('phone') ? 'a phone' : 'another computer'))
const fromWords = (c: Change) => isHere(c) ? '' : ` · from ${deviceName(c)}`

/** Every recent change, newest first, each with Undo (or Redo once undone); a change's words open what it is about. */
export function RecentChanges({ settings, onChanged, onClose, onOpen }: {
  settings: Settings; onChanged: () => void; onClose: () => void
  /** open what a change is about: the plant on the map, the shape, or its page */
  onOpen?: (go: ChangeGo) => void
}) {
  const u = useUnits()
  const [list, setList] = useState<Change[] | null>(null)
  const [from, setFrom] = useState('')   // only one device's changes ('' = everyone's)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState<number | null>(null)
  const [why, setWhy] = useState<Record<number, string>>({})
  const load = useCallback(() => {
    listChanges(settings, 300).then((r) => { setList(r.changes); setErr('') }).catch((e: Error) => setErr(e.message))
  }, [settings])
  useEffect(load, [load])
  useEffect(() => {
    const on = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [onClose])
  // the devices in the list, named as the farm knows them, for "Made on …"
  const devices = useMemo(() => {
    const names = new Set<string>()
    for (const c of list ?? []) names.add(deviceName(c))
    return [...names].map((n) => [n, n] as [string, string])
  }, [list])
  const shown = from ? list?.filter((c) => deviceName(c) === from) : list
  const act = async (c: Change) => {
    setBusy(c.id); setWhy({ ...why, [c.id]: '' })
    try { await undoChange(settings, c.id, c.can); onChanged(); load() }
    catch (e) { setWhy({ ...why, [c.id]: (e as Error).message }) }
    finally { setBusy(null) }
  }
  return (
    <div className="scrim" onClick={onClose}>
      <article className="sheet changes-sheet" onClick={(e) => e.stopPropagation()} aria-label="Recent changes">
        <button className="kind-x" aria-label="Close" onClick={onClose}>×</button>
        <h2>Recent changes</h2>
        <p className="hint">Everything saved on this farm, newest first. Click a change to see it; Undo puts it back as it was; {KEY.mod}Z does the latest.
          A change made since to the same thing has to be undone first.</p>
        {err && <p className="err">{err}</p>}
        {list && !list.length && <p className="hint">Nothing changed yet. Saves from now on show up here.</p>}
        {devices.length > 1 && <label className="cl-from">Made on{' '}
          <select value={from} onChange={(e) => setFrom(e.target.value)} aria-label="Only the changes made on">
            <option value="">every device</option>
            {devices.map(([d, n]) => <option key={d} value={d}>{n}</option>)}
          </select></label>}
        <ol className="changes-list">
          {shown?.map((c) => (
            <li key={c.id} className={c.state === 'undone' ? 'undone' : ''}>
              <div className="cl-when">{when(c.at)}{fromWords(c)}</div>
              <div className="cl-what">
                {c.go && onOpen && c.state !== 'undone'
                  ? <button type="button" className="link cl-open" title="Show it" onClick={() => { onOpen(c.go!); onClose() }}>{said(c.label, u)}</button>
                  : said(c.label, u)}
                {c.state !== 'done' && c.since && <span className="cl-state"> · {c.state} {when(c.since)}</span>}</div>
              <button className="ghost" disabled={busy != null} onClick={() => act(c)}>{busy === c.id ? '…' : c.can === 'undo' ? 'Undo' : 'Redo'}</button>
              {why[c.id] && <p className="pt-err cl-why" role="alert">{why[c.id]}</p>}
            </li>
          ))}
        </ol>
      </article>
    </div>
  )
}
