// The unit for lengths and heights chosen in Settings, for the screens that show one.
import { useSyncExternalStore } from 'react'
import { getSetting, setSetting } from '../db'
import { LENGTHS, type Lengths, type LengthUnit } from '../lib/feet'

const listeners = new Set<() => void>()
let unit: LengthUnit | null = null
// chosen on this phone, else as on the farm's computer (kept at each sync), else metres
const now = (): LengthUnit => (unit ??= (getSetting('unit_length') || getSetting('farm_length')) === 'ft' ? 'ft' : 'm')
const tell = () => { unit = null; listeners.forEach((f) => f()) }
export function setLength(u: LengthUnit): void { setSetting('unit_length', u); tell() }
export function farmLength(u: unknown): void { if (u === 'ft' || u === 'm') { setSetting('farm_length', u); tell() } }
export const useLength = (): Lengths => LENGTHS[useSyncExternalStore((f) => { listeners.add(f); return () => { listeners.delete(f) } }, now)]
