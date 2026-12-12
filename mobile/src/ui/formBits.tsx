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

export type FixWait = { waitSeconds?: number; onWait?: (seconds: number) => void; stop?: { current: boolean } }

/** Location is allowed and switched on. (Not Google's "Location Accuracy" dialog: it also asks to share location
 *  data with Google; the message says to switch location on instead.) */
async function gpsReady(): Promise<boolean> {
  const perm = await Location.requestForegroundPermissionsAsync()
  if (!perm.granted) return false
  return Location.hasServicesEnabledAsync().catch(() => true)
}

/** Some seconds of GPS, keeping the best fixes: steadier than one reading under trees. It first waits for the
 *  satellites, up to `waitSeconds` (90): a phone without a SIM or mobile data gets no help finding them (no assisted
 *  GPS), and its first fix in a while can take a minute or two even in the open. `onWait` is told each second of that
 *  wait, so the screen can say so. */
export async function steadyFix(seconds = 5, o: FixWait = {}): Promise<Fix | null> {
  if (!(await gpsReady())) return null
  const fixes: Fix[] = []
  let first = 0
  const sub = await Location.watchPositionAsync({ accuracy: Location.Accuracy.BestForNavigation, mayShowUserSettingsDialog: false, timeInterval: 500, distanceInterval: 0 },
    (p) => { if (!first) first = Date.now(); fixes.push({ lon: p.coords.longitude, lat: p.coords.latitude, acc: p.coords.accuracy ?? 99 }) })
  const start = Date.now(), wait = (o.waitSeconds ?? 90) * 1000
  try {
    for (;;) {
      await new Promise((r) => setTimeout(r, 500))
      if (o.stop?.current) return null
      if (first && Date.now() - first >= seconds * 1000) break
      if (!first && Date.now() - start >= wait) return null
      if (!first && Date.now() - start >= 3000) o.onWait?.(Math.round((Date.now() - start) / 1000))
    }
  } finally { sub.remove() }
  const best = [...fixes].sort((a, b) => a.acc - b.acc).slice(0, Math.max(1, Math.ceil(fixes.length / 2)))
  return { lon: best.reduce((s, f) => s + f.lon, 0) / best.length, lat: best.reduce((s, f) => s + f.lat, 0) / best.length, acc: Math.round(best[best.length - 1].acc) }
}

/** One quick position: a recent one the phone already has (`maxAgeSeconds`), else the first fix, waiting as above. */
export async function quickFix(maxAgeSeconds: number, o: FixWait = {}): Promise<Fix | null> {
  if (!(await gpsReady())) return null
  const last = await Location.getLastKnownPositionAsync({ maxAge: maxAgeSeconds * 1000, requiredAccuracy: 100 }).catch(() => null)
  if (last) return { lon: last.coords.longitude, lat: last.coords.latitude, acc: Math.round(last.coords.accuracy ?? 99) }
  return steadyFix(0, o)
}

/** Why there is no fix, in plain words: location not allowed, switched off, or the satellites not found yet. */
export async function noFixWhy(): Promise<[string, string]> {
  const perm = await Location.getForegroundPermissionsAsync().catch(() => null)
  if (!perm?.granted) return ['Location is off for Farm Stories', 'Allow it in the phone\'s Settings › Apps › Farm Stories › Location (or Permissions).']
  if (!(await Location.hasServicesEnabledAsync().catch(() => true))) return ['Location is switched off', 'Turn on Location in the phone\'s quick settings, then try again.']
  return ['No GPS fix yet', 'The phone is still looking for satellites. Stand in the open with the app on screen and try again: the first fix can take a few minutes on a phone without a SIM or mobile data; after that it is quick.']
}

/** The words while waiting for the satellites. */
export const waitingWords = (s: number) => `Looking for satellites… ${s} s. Stay in the open; the first fix can take a minute or two.`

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
