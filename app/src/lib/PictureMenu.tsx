import { useEffect, useRef, useState } from 'react'
import { hasHost, revealFile } from './farmhost'
import { OS_NAME } from './paths'
import { saveFile } from './saveFile'

// Right-click a photo, a bill or a video in the desktop app: Copy picture, Save to Downloads. The window's own
// "Copy Image" and "Download Image" do nothing there. A browser keeps its own menu, which works.
type Target = { x: number; y: number; url: string; title: string; img: HTMLImageElement | null }
type Said = { text: string; path?: string }
let tell: ((s: Said) => void) | null = null

/** A short message at the bottom of the window: what was saved, with a button that shows the file. */
export const sayDone = (text: string, path?: string | null) => tell?.({ text, path: path ?? undefined })

/** Save a file and say where it went. */
export async function saveAndSay(b: Blob, title: string) {
  try {
    const path = await saveFile(b, title)
    if (path) sayDone('Saved in Downloads', path)
  } catch (e) { sayDone(`Could not save it: ${e instanceof Error ? e.message : String(e)}`) }
}

async function png(img: HTMLImageElement): Promise<Blob> {
  await img.decode().catch(() => {})
  const c = document.createElement('canvas')
  c.width = img.naturalWidth; c.height = img.naturalHeight
  c.getContext('2d')!.drawImage(img, 0, 0)
  return new Promise((ok, no) => c.toBlob((b) => (b ? ok(b) : no(new Error('no picture'))), 'image/png'))
}

export function PictureMenu() {
  const [at, setAt] = useState<Target | null>(null)
  const [said, setSaid] = useState<Said | null>(null)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { tell = setSaid; return () => { tell = null } }, [])
  useEffect(() => {
    if (!said) return
    const t = window.setTimeout(() => setSaid(null), said.path ? 8000 : 4000)
    return () => window.clearTimeout(t)
  }, [said])
  useEffect(() => {
    const open = (e: MouseEvent) => {
      const el = (e.target as HTMLElement | null)?.closest?.('img, video') as HTMLImageElement | HTMLVideoElement | null
      const url = (el?.currentSrc || el?.src || '').split('#')[0]
      if (!el || !hasHost() || !url.startsWith('blob:')) { setAt(null); return }   // the farm's own photos and papers
      e.preventDefault(); e.stopPropagation()
      const img = el instanceof HTMLImageElement ? el : null
      const near = el.closest('.sheet, figure')?.querySelector('h2, header b, figcaption')?.textContent
      const title = img?.alt || near || el.closest('[title]')?.getAttribute('title') || (img ? 'Farm picture' : 'Farm video')
      setAt({ x: Math.min(e.clientX, innerWidth - 230), y: Math.min(e.clientY, innerHeight - 100), url, title, img })
    }
    document.addEventListener('contextmenu', open, true)
    return () => document.removeEventListener('contextmenu', open, true)
  }, [])
  useEffect(() => {
    if (!at) return
    box.current?.querySelector('button')?.focus()
    const shut = () => setAt(null)
    const down = (e: Event) => { if (!box.current?.contains(e.target as Node)) shut() }
    // Escape shuts only this menu, not the picture under it
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopImmediatePropagation(); shut() } }
    document.addEventListener('mousedown', down, true); document.addEventListener('wheel', shut, true)
    window.addEventListener('keydown', key, true); window.addEventListener('blur', shut); window.addEventListener('resize', shut)
    return () => {
      document.removeEventListener('mousedown', down, true); document.removeEventListener('wheel', shut, true)
      window.removeEventListener('keydown', key, true); window.removeEventListener('blur', shut); window.removeEventListener('resize', shut)
    }
  }, [at])
  const copy = async () => {
    const t = at!; setAt(null)
    try {
      // the promise goes in unfinished: the Mac allows a copy only while the click is being answered
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': png(t.img!) })])
      sayDone('Picture copied')
    } catch (e) { console.error('copy picture', e); sayDone('Could not copy it. Save to Downloads works instead.') }
  }
  const save = async () => {
    const t = at!; setAt(null)
    try { await saveAndSay(await (await fetch(t.url)).blob(), t.title) } catch { sayDone('Could not save it: the picture is no longer open') }
  }
  return <>
    {at && <div ref={box} className="fm-menu pic-menu" role="menu" style={{ left: at.x, top: at.y }}>
      {at.img && <button role="menuitem" onClick={copy}>Copy picture</button>}
      <button role="menuitem" onClick={save}>Save to Downloads</button>
    </div>}
    {said && <div className="pic-said" role="status">{said.text}
      {said.path && <button onClick={() => { revealFile(said.path!); setSaid(null) }}>{OS_NAME === 'mac' ? 'Show in Finder' : OS_NAME === 'windows' ? 'Show in File Explorer' : 'Show the file'}</button>}
    </div>}
  </>
}
