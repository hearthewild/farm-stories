// Small pieces the map's sheets share: a labelled box, a chip, a button, the day stepper, and the GPS and day helpers.
import { Pressable, Text, TextInput, View } from 'react-native'
import * as Location from 'expo-location'
import type { Palette } from '../theme'
import { DONE } from './DoneBar'

export type Fix = { lon: number; lat: number; acc: number }

const dayOf = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const today = () => dayOf(new Date())   // the phone's own day, not UTC's (before 5:30 in India that is still yesterday)
export const shiftDay = (day: string, n: number) => { const d = new Date(`${day}T12:00:00`); d.setDate(d.getDate() + n); return dayOf(d) }
export const sayDay = (day: string) => new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })

export function metres(a: [number, number], b: [number, number]): number {
  const kx = 111320 * Math.cos((a[1] * Math.PI) / 180)
  return Math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * 110540)
}

/** A few seconds of GPS, keeping the best fixes: steadier than one reading under trees. */
export async function steadyFix(seconds = 5): Promise<Fix | null> {
  const perm = await Location.requestForegroundPermissionsAsync()
  if (!perm.granted) return null
  const fixes: Fix[] = []
  const sub = await Location.watchPositionAsync({ accuracy: Location.Accuracy.BestForNavigation, mayShowUserSettingsDialog: false, timeInterval: 500, distanceInterval: 0 },
    (p) => fixes.push({ lon: p.coords.longitude, lat: p.coords.latitude, acc: p.coords.accuracy ?? 99 }))
  await new Promise((r) => setTimeout(r, seconds * 1000))
  sub.remove()
  if (!fixes.length) return null
  const best = [...fixes].sort((a, b) => a.acc - b.acc).slice(0, Math.max(1, Math.ceil(fixes.length / 2)))
  return { lon: best.reduce((s, f) => s + f.lon, 0) / best.length, lat: best.reduce((s, f) => s + f.lat, 0) / best.length, acc: Math.round(best[best.length - 1].acc) }
}

export function Field({ c, label, ...p }: { c: Palette; label: string } & React.ComponentProps<typeof TextInput>) {
  return (
    <View style={{ gap: 4 }}>
      <Text style={{ color: c.muted, fontSize: 13 }}>{label}</Text>
      <TextInput inputAccessoryViewID={DONE} placeholderTextColor={c.faint} {...p} style={[{ borderWidth: 1, borderColor: c.rule, borderRadius: 10, padding: 12, fontSize: 16, color: c.ink, backgroundColor: c.paper }, p.style]} />
    </View>
  )
}

export function Chip({ c, on, label, onPress }: { c: Palette; on: boolean; label: string; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityState={{ selected: on }}
      style={({ pressed }) => ({ paddingHorizontal: 14, paddingVertical: 9, borderRadius: 20, borderWidth: 1, borderColor: on ? c.brand : c.rule, backgroundColor: on ? c.brand : pressed ? c.wash : 'transparent' })}>
      <Text style={{ color: on ? c.onBrand : c.ink, fontSize: 14 }}>{label}</Text>
    </Pressable>
  )
}

export function Btn({ c, label, onPress, ghost, big, disabled }: { c: Palette; label: string; onPress: () => void; ghost?: boolean; big?: boolean; disabled?: boolean }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button"
      style={({ pressed }) => [{
        flexGrow: 1, flexBasis: big ? '46%' : undefined, paddingVertical: big ? 16 : 11, paddingHorizontal: 14, borderRadius: 14, alignItems: 'center',
        backgroundColor: ghost ? 'transparent' : c.brand, borderWidth: ghost ? 1 : 0, borderColor: c.rule,
        opacity: disabled ? 0.4 : 1, transform: [{ scale: pressed ? 0.96 : 1 }],
      }, pressed && !ghost && { opacity: 0.85 }, pressed && ghost && { backgroundColor: c.wash }]}>
      <Text style={{ color: ghost ? c.ink : c.onBrand, fontSize: big ? 16 : 15, fontWeight: '600' }}>{label}</Text>
    </Pressable>
  )
}

export const stepper = (c: Palette) => ({ width: 48, height: 44, borderRadius: 10, borderWidth: 1, borderColor: c.rule, alignItems: 'center' as const, justifyContent: 'center' as const })
