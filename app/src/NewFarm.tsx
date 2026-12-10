// "Start a new farm…": a name and a folder, and an empty farm file opens, ready to draw the farm on.
import { useState } from 'react'
import { hostNew, pickFolder, shortPath, type FarmHost } from './lib/farmhost'

export function NewFarm({ onDone, onClose }: { onDone: (h: FarmHost) => void; onClose: () => void }) {
  const [name, setName] = useState('')
  const [folder, setFolder] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const choose = async () => { const f = await pickFolder('Where should the new farm be kept?'); if (f) setFolder(f) }
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const h = await hostNew(name, folder)
      if (h.error) setErr(h.error); else onDone(h)
    } catch (e) { setErr(String((e as Error)?.message ?? e)) } finally { setBusy(false) }
  }
  return (
    <div className="scrim" onClick={onClose}>
      <article className="sheet" onClick={(e) => e.stopPropagation()} aria-label="Start a new farm">
        <button className="kind-x" aria-label="Close" onClick={onClose}>×</button>
        <h2>Start a new farm</h2>
        <p className="hint">An empty farm: draw its land, plots and plants on the map, then add the stories. Everything is kept in one file, in the folder you choose (a cloud folder keeps a copy safe), with its photos in a folder beside it.</p>
        <label>The farm's name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Hill Plot" autoFocus maxLength={80} /></label>
        <div className="set-actions">
          <button className="ghost" onClick={choose}>{folder ? 'Another folder…' : 'Choose a folder…'}</button>
          {folder && <small className="hint">{shortPath(folder)}</small>}
        </div>
        {err && <p className="err">{err}</p>}
        <div className="set-actions">
          <button className="solid" disabled={busy || !name.trim() || !folder} onClick={go}>{busy ? 'Starting…' : 'Start the farm'}</button>
          <button className="ghost" onClick={onClose}>Cancel</button>
        </div>
      </article>
    </div>
  )
}
