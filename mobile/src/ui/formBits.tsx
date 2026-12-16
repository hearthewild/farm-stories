// Small pieces the map's sheets share: a labelled box, a chip, a button, the day stepper, and the GPS and day helpers.
import { dateIn, t } from '../i18n/index.ts'
import { Pressable, Text, TextInput, View } from 'react-native'
import * as Location from 'expo-location'
import type { Palette } from '../theme'
import { DONE } from './DoneBar'

export type Fix = { lon: number; lat: number; acc: number }

const dayOf = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const today = () => dayOf(new Date())   // the phone's own day, not UTC's (before 5:30 in India that is still yesterday)
export const shiftDay = (day: string, n: number) => { const d = new Date(`${day}T12:00:00`); d.setDate(d.getDate() + n); return dayOf(d) }
export const sayDay = (day: string) => dateIn(day, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })

export function metres(a: [number, number], b: [number, number]): number {
  const kx = 111320 * Math.cos((a[1] * Math.PI) / 180)
  return Math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * 110540)
}

export type FixWait = { waitSeconds?: number; onWait?: (seconds: number) => void; stop?: { current: boolean }
  /** the best fix so far, in metres, while it waits for a closer one */
  onBetter?: (acc: number) => void }

const GOOD = 10, LONGEST = 25   // metres good enough for a plant's place; seconds it waits for that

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
 *  wait, so the screen can say so. The first fixes of a cold start are often 30 to 60 m off: it waits on for one within
 *  10 m, up to 25 s, and averages only fixes about as good as the best. */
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
      if (first) {
        const ran = (Date.now() - first) / 1000, top = Math.min(...fixes.map((f) => f.acc))
        if (ran >= seconds && (!seconds || top <= GOOD || ran >= LONGEST)) break
        if (ran >= seconds) o.onBetter?.(Math.round(top))
      }
      if (!first && Date.now() - start >= wait) return null
      if (!first && Date.now() - start >= 3000) o.onWait?.(Math.round((Date.now() - start) / 1000))
    }
  } finally { sub.remove() }
  const order = [...fixes].sort((a, b) => a.acc - b.acc)
  const best = order.slice(0, Math.max(1, Math.ceil(fixes.length / 2))).filter((f) => f.acc <= order[0].acc * 1.5)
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
  if (!perm?.granted) return [t('gps_off_t'), t('gps_off_why')]
  if (!(await Location.hasServicesEnabledAsync().catch(() => true))) return [t('gps_switched_t'), t('gps_switched_why')]
  return [t('gps_nofix_t'), t('gps_nofix_why')]
}

/** The words while waiting for the satellites. */
export const waitingWords = (s: number) => t('gps_waiting', { s })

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
