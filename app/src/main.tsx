import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Same type family as Hear The Wild: Gelasio for names and stories, DM Sans
// for everything else. Both are SIL Open Font License, bundled for offline use.
import '@fontsource/gelasio/400.css'
import '@fontsource/gelasio/600.css'
import '@fontsource/gelasio/400-italic.css'
// Caveat: the handwritten voice of the journal and plant names (OFL).
import '@fontsource/caveat/500.css'
import '@fontsource/caveat/700.css'
import '@fontsource/dm-sans/400.css'
import '@fontsource/dm-sans/500.css'
import '@fontsource/dm-sans/700.css'
import './index.css'
import App from './App.tsx'
import { PageGuard } from './lib/PageGuard'
import { PictureMenu } from './lib/PictureMenu'
import { applyTextSize } from './lib/textsize'
import { OS_NAME } from './lib/paths'

applyTextSize()
document.documentElement.dataset.os = OS_NAME   // mac, windows or other: for the few looks that differ (shell.css)

// Web links open in the computer's own browser (the desktop window would otherwise ignore them). https only.
// Listened for while the click goes down, not up, so a link inside a pop-up works too.
document.addEventListener('click', (e) => {
  const a = (e.target as HTMLElement | null)?.closest?.('a[href]') as HTMLAnchorElement | null
  if (!a || !/^https:\/\//.test(a.href) || !('__TAURI_INTERNALS__' in window)) return
  e.preventDefault()
  import('@tauri-apps/plugin-opener').then((m) => m.openUrl(a.href)).catch((err) => console.error('could not open', a.href, err))
}, true) // capture: pop-ups stop clicks from bubbling (so they don't close themselves), which would hide links in them

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <PageGuard><App /></PageGuard>
    <PictureMenu />
  </StrictMode>,
)
