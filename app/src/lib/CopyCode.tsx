// An address or code to copy: shown as code, with a Copy button that says when it worked. The desktop window turns
// text selection off outside the page, so selecting and pressing ⌘C was unreliable.
import { useState } from 'react'

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    const t = document.createElement('textarea')   // older webviews: the old way
    t.value = text
    t.style.position = 'fixed'; t.style.opacity = '0'
    document.body.appendChild(t)
    t.select()
    let ok = false
    try { ok = document.execCommand('copy') } catch { ok = false }
    t.remove()
    return ok
  }
}

export function CopyCode({ text, className }: { text: string; className?: string }) {
  const [said, setSaid] = useState('')
  return (
    <span className="copy-code">
      <code className={className}>{text}</code>
      <button type="button" className="copy-btn" onClick={async (e) => {
        e.preventDefault()
        const ok = await copyText(text)
        setSaid(ok ? 'Copied ✓' : 'Select it and press ⌘C')
        window.setTimeout(() => setSaid(''), 2500)
      }} aria-label={`Copy ${text}`}>{said || 'Copy'}</button>
    </span>
  )
}
