import { useEffect, useState } from 'react'
import { mode, onMode, type Mode } from '../farm/phone'

/** The app's mode, redrawn when it is switched. */
export function useMode(): Mode {
  const [m, set] = useState<Mode>(mode())
  useEffect(() => onMode(() => set(mode())), [])
  return m
}
