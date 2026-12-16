// A plant's height from where you stand, the way foresters do it with a clinometer: say how far you are from its
// foot, aim the phone at the foot, then at the top. The phone's tilt gives both angles, and
//   height = distance × (tan(top angle) − tan(foot angle))
// so the height of your eyes doesn't matter. Offline, any phone. Within about 5–10% for a tree when the distance is
// right and the top is in view; a step is about 0.75 m.
import { useEffect, useRef, useState } from 'react'
import { Keyboard, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { Accelerometer } from 'expo-sensors'
import { CameraView, useCameraPermissions } from 'expo-camera'
import type { Palette } from '../theme'
import { DONE, DoneBar } from './DoneBar'
import { Btn, Chip } from './formBits'
import { useKeyboardHeight } from './keyboard'
import { useLength } from './useLength'

const STEP_M = 0.75
const deg = (r: number) => (r * 180) / Math.PI

/** The camera's angle above the level, in radians, from the phone's tilt: Android reports "up", iOS "down", so the
 *  sign comes from the long edge (the phone is held upright, so that one is clear). null when held too flat. */
export function elevation(a: { x: number; y: number; z: number }): number | null {
  const n = Math.hypot(a.x, a.y, a.z)
  if (!n || Math.abs(a.y) / n < 0.25) return null
  const s = a.y >= 0 ? 1 : -1
  return Math.asin(Math.max(-1, Math.min(1, (-s * a.z) / n)))
}

/** The height in metres from a distance and the two angles, or a reason it can't be. */
export function heightFrom(distance: number, foot: number, top: number): number | string {
  if (!(distance > 0)) return 'Say how far you are from it.'
  if (top - foot < (2 * Math.PI) / 180) return 'The top has to be above the foot: aim at the very top.'
  if (top > (85 * Math.PI) / 180) return 'Too steep: step back and measure again.'
  const h = distance * (Math.tan(top) - Math.tan(foot))
  if (!(h > 0.05) || h > 80) return 'That doesn’t look right: measure again.'
  return Math.round(h * 10) / 10
}

export function HeightMeasure({ c, name, onDone, onCancel }: { c: Palette; name?: string; onDone: (m: number) => void; onCancel: () => void }) {
  const inset = useSafeAreaInsets()
  const kb = useKeyboardHeight()
  const u = useLength(), feet = u.unit === 'ft'
  const [perm, ask] = useCameraPermissions()
  const [step, setStep] = useState<'distance' | 'aim'>('distance')
  const [dist, setDist] = useState('')
  const [steps, setSteps] = useState('')
  const [angle, setAngle] = useState<number | null>(null)
  const [foot, setFoot] = useState<number | null>(null)
  const [top, setTop] = useState<number | null>(null)
  const smooth = useRef<number | null>(null)

  const metres = u.metres(dist)
  useEffect(() => {
    if (step !== 'aim') return
    Accelerometer.setUpdateInterval(50)
    const sub = Accelerometer.addListener((a) => {
      const e = elevation(a)
      if (e == null) { smooth.current = null; setAngle(null); return }
      smooth.current = smooth.current == null ? e : smooth.current + 0.2 * (e - smooth.current)   // steady the hand
      setAngle(smooth.current)
    })
    return () => sub.remove()
  }, [step])

  const result = foot != null && top != null ? heightFrom(metres, foot, top) : null
  const again = () => { setFoot(null); setTop(null) }

  // The question comes first and the buttons stay above the keyboard: under the explanation, the box was hidden behind it
  if (step === 'distance') return (
    <View style={{ flex: 1, backgroundColor: c.card, paddingBottom: kb && Platform.OS === 'android' ? kb + inset.bottom : kb }}>
    <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 20, paddingTop: inset.top + 20, gap: 14 }}
      keyboardShouldPersistTaps="handled" keyboardDismissMode="interactive">
      <DoneBar />
      <Text style={{ color: c.ink, fontSize: 24, fontWeight: '600' }}>Measure {name ? `${name}'s` : 'its'} height</Text>
      <Text style={{ color: c.ink, fontSize: 15, fontWeight: '600' }}>How far are you from its foot?</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {(feet ? [10, 15, 30, 50, 65] : [3, 5, 10, 15, 20]).map((m) => <Chip key={m} c={c} on={dist === String(m)} label={`${m} ${u.unit}`} onPress={() => { setDist(String(m)); setSteps('') }} />)}
      </View>
      <View style={{ flexDirection: 'row', gap: 12, alignItems: 'center' }}>
        <TextInput inputAccessoryViewID={DONE} value={dist} onChangeText={(t) => { setDist(t); setSteps('') }} keyboardType="decimal-pad" placeholder={feet ? 'feet' : 'metres'}
          placeholderTextColor={c.faint} accessibilityLabel={`Distance in ${feet ? 'feet' : 'metres'}`} style={[box(c), { width: 120 }]} />
        <Text style={{ color: c.muted }}>or</Text>
        <TextInput inputAccessoryViewID={DONE} value={steps} keyboardType="number-pad" placeholder="steps" placeholderTextColor={c.faint} accessibilityLabel="Steps counted"
          onChangeText={(t) => { setSteps(t); const n = parseInt(t, 10); setDist(n > 0 ? u.box(n * STEP_M) : '') }} style={[box(c), { width: 100 }]} />
      </View>
      <Text style={{ color: c.muted, fontSize: 13 }}>{feet ? 'A step is about 2½ ft: 10 steps is about 25 ft.' : `A step is about ${STEP_M} m: 10 steps is about 7.5 m.`}</Text>
      <View style={{ gap: 4 }}>
        <Text style={{ color: c.ink, fontSize: 15, fontWeight: '600' }}>How it works</Text>
        <Text style={{ color: c.muted, fontSize: 15 }}>1. Say how far you are from its foot, in {feet ? 'feet' : 'metres'} or in steps.</Text>
        <Text style={{ color: c.muted, fontSize: 15 }}>2. Aim the line on the camera at its foot, then at its very top.</Text>
        <Text style={{ color: c.muted, fontSize: 15 }}>3. The phone’s tilt gives the height. No signal needed.</Text>
      </View>
      <View style={{ gap: 4, padding: 12, borderRadius: 12, backgroundColor: c.paper }}>
        <Text style={{ color: c.ink, fontSize: 14, fontWeight: '600' }}>For a good answer (within about 5–10%)</Text>
        <Text style={{ color: c.muted, fontSize: 14 }}>• Stand about as far away as it is tall, where you can see its foot and its very top.</Text>
        <Text style={{ color: c.muted, fontSize: 14 }}>• Level ground, and the distance measured to its foot, not guessed.</Text>
        <Text style={{ color: c.muted, fontSize: 14 }}>• Hold the phone upright and steady; press when the line is on the spot.</Text>
      </View>
    </ScrollView>
      <View style={{ flexDirection: 'row', gap: 10, paddingHorizontal: 20, paddingTop: 10, paddingBottom: kb ? 10 : inset.bottom + 14 }}>
        <Btn c={c} ghost label="Cancel" onPress={onCancel} />
        <Btn c={c} label="Next: aim" disabled={!(metres > 0)} onPress={() => { Keyboard.dismiss(); setStep('aim'); if (perm && !perm.granted && perm.canAskAgain) void ask() }} />
      </View>
    </View>
  )

  const aimingAt = foot == null ? 'foot' : top == null ? 'top' : null
  return (
    <View style={{ flex: 1, backgroundColor: '#000' }}>
      {perm?.granted ? <CameraView style={StyleSheet.absoluteFill} facing="back" animateShutter={false} /> : (
        <View style={[StyleSheet.absoluteFill, { alignItems: 'center', justifyContent: 'center', padding: 30 }]}>
          <Text style={{ color: '#fff', textAlign: 'center', fontSize: 15 }}>{'Without the camera, aim along the phone’s long edge, as you would a ruler.'}</Text>
          {perm && !perm.granted && perm.canAskAgain && <Pressable onPress={() => void ask()} style={{ marginTop: 12 }}><Text style={{ color: '#b5df6a', fontWeight: '600', fontSize: 16 }}>Use the camera</Text></Pressable>}
        </View>)}
      {/* the line to aim with, across the middle */}
      <View pointerEvents="none" style={{ position: 'absolute', left: 0, right: 0, top: '50%', height: 2, backgroundColor: '#f4a261' }} />
      <View pointerEvents="none" style={{ position: 'absolute', left: '50%', top: '50%', width: 22, height: 22, marginLeft: -11, marginTop: -11, borderRadius: 11, borderWidth: 2, borderColor: '#f4a261' }} />

      <View style={[ov.top, { paddingTop: inset.top + 12 }]}>
        <Text style={ov.big}>{aimingAt === 'foot' ? 'Aim the line at its foot' : aimingAt === 'top' ? 'Now at its very top' : typeof result === 'number' ? `About ${u.len(result)} tall` : 'Measure again'}</Text>
        <Text style={ov.small}>{angle == null ? 'Hold the phone upright, screen towards you.' : `${deg(angle) >= 0 ? '↑' : '↓'} ${Math.abs(deg(angle)).toFixed(0)}° · ${u.len(metres)} away`}</Text>
        {typeof result === 'string' && <Text style={[ov.small, { color: '#ffd29a' }]}>{result}</Text>}
      </View>

      <View style={[ov.bottom, { paddingBottom: inset.bottom + 14 }]}>
        {aimingAt ? (
          <Pressable disabled={angle == null} onPress={() => (aimingAt === 'foot' ? setFoot(angle) : setTop(angle))} accessibilityRole="button"
            style={({ pressed }) => [ov.shoot, { opacity: angle == null ? 0.4 : pressed ? 0.7 : 1 }]}>
            <Text style={ov.shootText}>{aimingAt === 'foot' ? 'Foot here' : 'Top here'}</Text>
          </Pressable>
        ) : typeof result === 'number' ? (
          <Pressable onPress={() => onDone(result)} accessibilityRole="button" style={({ pressed }) => [ov.shoot, pressed && { opacity: 0.7 }]}>
            <Text style={ov.shootText}>Use {u.len(result)}</Text>
          </Pressable>
        ) : null}
        <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
          <Pressable onPress={() => { again(); setStep('distance') }} hitSlop={10}><Text style={ov.link}>‹ Distance</Text></Pressable>
          {(foot != null) && <Pressable onPress={again} hitSlop={10}><Text style={ov.link}>Start again</Text></Pressable>}
          <Pressable onPress={onCancel} hitSlop={10}><Text style={ov.link}>Cancel</Text></Pressable>
        </View>
      </View>
    </View>
  )
}

const box = (c: Palette) => ({ borderWidth: 1, borderColor: c.rule, borderRadius: 10, padding: 12, fontSize: 16, color: c.ink, backgroundColor: c.paper })
const ov = StyleSheet.create({
  top: { position: 'absolute', top: 0, left: 0, right: 0, padding: 16, backgroundColor: 'rgba(0,0,0,0.45)', gap: 4 },
  big: { color: '#fff', fontSize: 22, fontWeight: '700' },
  small: { color: '#eee', fontSize: 15 },
  bottom: { position: 'absolute', bottom: 0, left: 0, right: 0, padding: 16, gap: 14, backgroundColor: 'rgba(0,0,0,0.45)' },
  shoot: { backgroundColor: '#f4a261', borderRadius: 16, paddingVertical: 16, alignItems: 'center' },
  shootText: { color: '#3b1d08', fontSize: 18, fontWeight: '700' },
  link: { color: '#fff', fontSize: 16, fontWeight: '600' },
})
