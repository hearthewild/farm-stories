import { useState } from 'react'

/** A date or time box that is kept once it is finished with (leaving it, or Enter), not at every key: typing 17 Dec
 *  passes through 1 Dec, and saving that on the way put wrong dates on the record and reset the box under the cursor. */
export function LateInput({ type, value, onSave, label }: { type: 'date' | 'time'; value: string | null | undefined; onSave: (v: string | null) => void; label?: string }) {
  const given = value ?? ''
  const [was, setWas] = useState(given)
  const [v, setV] = useState(given)
  if (was !== given) { setWas(given); if (v === was) setV(given) }       // changed elsewhere, and not being typed in here
  const keep = (el: HTMLInputElement) => {
    if (el.validity.badInput) { el.value = given; setV(given); return }  // half a date is no date: what was there stays
    if (el.value !== given) onSave(el.value || null)
  }
  return <input type={type} aria-label={label} value={v} onChange={(e) => setV(e.target.value)} onBlur={(e) => keep(e.currentTarget)}
    onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); keep(e.currentTarget) } }} />
}
