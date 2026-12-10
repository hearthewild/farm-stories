import { useEffect, useState } from 'react'

// The app's own "are you sure?" card. The Mac web view never shows window.confirm and answers "no" without asking,
// so every question goes through here.
type Q = { text: string; yes: string; done: (ok: boolean) => void }
let show: ((q: Q | null) => void) | null = null

export function ask(text: string, yes = 'Yes, delete'): Promise<boolean> {
  return new Promise((done) => (show ? show({ text, yes, done }) : done(false)))
}

export function AskHost() {
  const [q, setQ] = useState<Q | null>(null)
  useEffect(() => { show = setQ; return () => { show = null } }, [])
  useEffect(() => {
    if (!q) return
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { q.done(false); setQ(null) } }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [q])
  if (!q) return null
  const answer = (ok: boolean) => { q.done(ok); setQ(null) }
  return (
    <div className="ask-veil" onClick={() => answer(false)}>
      <div className="ask-card" role="alertdialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
        {q.text.split('\n\n').map((p, i) => <p key={i}>{p}</p>)}
        <div className="ask-btns">
          <button className="ghost" onClick={() => answer(false)}>Cancel</button>
          <button className="primary" autoFocus onClick={() => answer(true)}>{q.yes}</button>
        </div>
      </div>
    </div>
  )
}
