// A form being filled, kept on the phone as it changes: it comes back after another tab, another chip, or Android
// closing the app while the camera or a call is open. Saving or cancelling the form clears it.
import { useCallback, useRef, useState } from 'react'
import { getSetting, setSetting } from '../db'

const KEEP_MS = 12 * 3600e3

export function readDraft<T extends object>(key: string): T | null {
  try {
    const v = JSON.parse(getSetting(`draft.${key}`) || 'null') as { t: number; d: T } | null
    return v && Date.now() - v.t < KEEP_MS ? v.d : null
  } catch { return null }
}
export const writeDraft = (key: string, d: object | null) => setSetting(`draft.${key}`, d ? JSON.stringify({ t: Date.now(), d }) : '')

/** [the form, change it, empty it]. A change starts from the newest form, also one made while the camera was open. */
export function useDraft<T extends object>(key: string, empty: T): [T, (x: Partial<T> | ((o: T) => Partial<T>)) => void, () => void] {
  const [d, setD] = useState<T>(() => ({ ...empty, ...readDraft<T>(key) }))
  const now = useRef(d)
  const set = useCallback((x: Partial<T> | ((o: T) => Partial<T>)) => {
    now.current = { ...now.current, ...(typeof x === 'function' ? x(now.current) : x) }
    writeDraft(key, now.current)
    setD(now.current)
  }, [key])
  const clear = useCallback(() => { now.current = empty; writeDraft(key, null); setD(empty) }, [key])   // eslint-disable-line react-hooks/exhaustive-deps
  return [d, set, clear]
}
