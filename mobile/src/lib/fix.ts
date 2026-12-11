// Where the phone is, for the map's dot on Android. The map library's own location engine on Android updates slowly
// and jumps about, so the dot is drawn from the phone's fused GPS (expo-location), once a second while the map is in
// view. A fix much rougher than a recent good one is a jump, not a step, and is skipped for a while. iOS keeps the
// map's own dot, which is smooth.
import { useCallback, useState } from 'react'
import { Platform } from 'react-native'
import * as Location from 'expo-location'
import { useFocusEffect } from 'expo-router'

export type TimedFix = { lon: number; lat: number; acc: number; t: number }

/** A fix from the last so many milliseconds. */
export const recent = (f: { t: number } | null, ms: number) => !!f && Date.now() - f.t < ms

/** The phone's position on Android while the screen is in view (null on iOS). Bump `restart` after permission is given. */
export function useFix(restart: number): TimedFix | null {
  const [me, setMe] = useState<TimedFix | null>(null)
  const watch = useCallback(() => {
    if (Platform.OS !== 'android') return
    let sub: Location.LocationSubscription | null = null
    let gone = false
    let last: TimedFix | null = null
    ;(async () => {
      if (!(await Location.getForegroundPermissionsAsync()).granted) return
      const s = await Location.watchPositionAsync({ accuracy: Location.Accuracy.BestForNavigation, mayShowUserSettingsDialog: false, timeInterval: 1000, distanceInterval: 0 }, (p) => {
        const f = { lon: p.coords.longitude, lat: p.coords.latitude, acc: Math.round(p.coords.accuracy ?? 99), t: Date.now() }
        if (last && recent(last, 15000) && f.acc > Math.max(25, last.acc * 2.5)) return
        last = f
        setMe(f)
      })
      if (gone) s.remove(); else sub = s
    })()
    return () => { gone = true; sub?.remove() }
  }, [restart])   // eslint-disable-line react-hooks/exhaustive-deps
  useFocusEffect(watch)
  return me
}
