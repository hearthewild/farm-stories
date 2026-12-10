// Light, dark or auto (follow the phone), kept on the phone and set for the whole app, the tab bar included,
// like the desktop app's ☀︎ ☾ ◐ switch.
import { Appearance } from 'react-native'
import { getSetting, setSetting } from '../db'

export type Look = 'auto' | 'light' | 'dark'

export const savedLook = (): Look => {
  const v = getSetting('look')
  return v === 'light' || v === 'dark' ? v : 'auto'
}

export function setLook(l: Look) {
  setSetting('look', l)
  Appearance.setColorScheme(l)
}

/** At start: put back the look chosen last time. */
export function startLook() {
  const l = savedLook()
  if (l !== 'auto') Appearance.setColorScheme(l)
}
