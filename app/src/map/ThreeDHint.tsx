// Shown while the map is tilted: how to turn and tilt it, and buttons that do it for anyone who'd rather click.
import { useState } from 'react'
import type * as maplibregl from 'maplibre-gl'

const KEY = 'fs.threeDHint.closed'
const isMac = typeof navigator !== 'undefined' && /Mac/.test(navigator.platform)

export function ThreeDHint({ map }: { map: maplibregl.Map | null }) {
  const [open, setOpen] = useState(() => localStorage.getItem(KEY) !== '1')
  const turn = (by: number) => map?.easeTo({ bearing: map.getBearing() + by, duration: 500 })
  const tilt = (by: number) => map?.easeTo({ pitch: Math.max(0, Math.min(70, map.getPitch() + by)), duration: 400 })
  return (
    <div className="fm-3d" role="group" aria-label="Turn and tilt the map">
      {open && (
        <div className="fm-3d-help">
          <b>Turn the map around</b>
          <ul>
            <li><kbd>{isMac ? '⌃ Control' : 'Ctrl'}</kbd> + drag, or drag with the right mouse button{isMac ? ' (two fingers on a trackpad)' : ''}: left and right turns it, up and down tilts it.</li>
            <li><kbd>⇧ Shift</kbd> + arrow keys do the same.</li>
            <li>The compass at the top right turns it back to north.</li>
          </ul>
          <button className="link" onClick={() => { localStorage.setItem(KEY, '1'); setOpen(false) }}>Got it</button>
        </div>
      )}
      <div className="fm-3d-btns">
        <button onClick={() => turn(-30)} title="Turn left"><svg viewBox="0 0 24 24" aria-hidden><path d="M4 12a8 8 0 1 0 2.3-5.6M4 4v4h4" /></svg></button>
        <button onClick={() => turn(30)} title="Turn right"><svg viewBox="0 0 24 24" aria-hidden><path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v4h-4" /></svg></button>
        <button onClick={() => tilt(10)} title="Tilt more"><svg viewBox="0 0 24 24" aria-hidden><path d="M4 18h16M7 14l5-8 5 8" /></svg></button>
        <button onClick={() => tilt(-10)} title="Tilt less"><svg viewBox="0 0 24 24" aria-hidden><path d="M4 18h16M6 13h12" /></svg></button>
        <button onClick={() => map?.easeTo({ bearing: 0, duration: 600 })} title="Face north"><b>N</b></button>
        {!open && <button onClick={() => { localStorage.removeItem(KEY); setOpen(true) }} title="How to turn the map"><b>?</b></button>}
      </div>
    </div>
  )
}
