// When the automatic backup runs (src/simple/backup.ts autoBackup, at most once in 20 hours): a few seconds after the
// app opens or comes back to the screen, and after a change to the farm (so a new farm gets its first one soon, and a
// farm changed since the day's backup gets another after half an hour).
import { AppState } from 'react-native'
import { autoBackup } from './backup'
import { onFarmChange } from './bits'
import { setSetting } from '../db'

export function startAutoBackup(): () => void {
  let t: ReturnType<typeof setTimeout> | null = null
  const soon = () => { if (t) clearTimeout(t); t = setTimeout(() => { t = null; autoBackup().catch(() => {}) }, 8000) }
  soon()
  const a = AppState.addEventListener('change', (s) => { if (s === 'active') soon() })
  const off = onFarmChange(() => { setSetting('auto_dirty', '1'); soon() })
  return () => { if (t) clearTimeout(t); a.remove(); off() }
}
