// Switches on the phone: the farm's valves, motors and lights, switched through the farm (which talks to Home
// Assistant). Only while the farm answers: a switch is never queued for later. What it shows is what Home Assistant
// reports. Valves and motors are only ever switched on for a number of minutes (the farm refuses otherwise).
import { useCallback, useEffect, useMemo, useState } from 'react'
import { ActivityIndicator, Pressable, Text, View } from 'react-native'
import { usePalette } from '../theme'
import { appStyles } from '../ui/styles'
import { Badge, Rise } from '../ui/look'
import { pairing } from '../lib/live'
import { call } from '../sync'

type Device = {
  uid: string; name: string; layer: string; domain: string; can_switch: boolean; timed: boolean
  state: string | null; on: boolean; unit: string | null
  timer: { by: string; until: string | null } | null
}
type Controls = { on: boolean; error: string | null; devices: Device[]; pretend?: boolean; notes?: string[] }

const ICON: Record<string, string> = { valve: '🚰', borewell: '⚙️', switch: '💡', sensor: '📟', tank: '🛢️', equipment: '🔧', gate: '🚪' }
const left = (until: string, now: number) => {
  const m = Math.max(0, Math.ceil((new Date(until).getTime() - now) / 60000))
  return `${m} min left`
}

export function SwitchesCard({ live }: { live: boolean }) {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const [x, setX] = useState<Controls | null>(null)
  const [plan, setPlan] = useState<Record<string, number>>({})   // valve spot -> the watering plan's minutes
  const [busy, setBusy] = useState('')
  const [lost, setLost] = useState(false)     // the last look went unanswered: what is shown is from the one before
  const [err, setErr] = useState('')
  const [now, setNow] = useState(() => Date.now())

  const load = useCallback(() => {
    const p = pairing()
    if (!p) return
    call<Controls>(p.base, '/controls', p.code, {}, 8000).then((r) => { setX(r); setLost(false) })
      .catch((e: Error & { status?: number }) => { if ([401, 403, 404].includes(e.status ?? 0)) setX(null); else setLost(true) })     // not for this phone, or no answer
  }, [])
  useEffect(() => {
    const p = pairing()
    if (!live || !p || !x?.on) return
    call<{ zones: { spot: string | null; minutes: number; skip?: boolean }[]; skip: boolean }>(p.base, '/controls/watering', p.code, {}, 15000)
      .then((w) => setPlan(w.skip ? {} : Object.fromEntries(w.zones.filter((z) => z.spot && z.minutes && !z.skip).map((z) => [z.spot as string, z.minutes]))))
      .catch(() => undefined)
  }, [live, x?.on])
  useEffect(() => {
    if (!live) return
    load()
    const a = setInterval(() => { load(); setNow(Date.now()) }, 5000)
    return () => clearInterval(a)
  }, [live, load])

  if (!live || !x?.on || x.devices.length === 0) return null

  const act = async (d: Device, on: boolean, minutes?: number) => {
    const p = pairing()
    if (!p) return
    setBusy(d.uid); setErr('')
    try {
      await call(p.base, '/controls/switch', p.code, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ spot: d.uid, on, minutes }) }, 15000)
      load()
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy('')
    }
  }
  const Btn = ({ label, main, onPress, off }: { label: string; main?: boolean; onPress: () => void; off?: boolean }) => (
    <Pressable onPress={onPress} disabled={off} accessibilityRole="button"
      style={({ pressed }) => [{ paddingVertical: 10, paddingHorizontal: 14, borderRadius: 12, backgroundColor: main ? c.brand : c.wash, opacity: off ? 0.5 : 1 }, pressed && { opacity: 0.6 }]}>
      <Text style={{ color: main ? c.onBrand : c.brand, fontWeight: '700', fontSize: 15 }}>{label}</Text>
    </Pressable>
  )

  return (
    <Rise i={1} style={s.card}>
      <Badge icon="🎛️" c={c} />
      <Text style={s.cardTitle}>Switches</Text>
      {lost ? <Text style={[s.hint, { color: c.warn }]}>The farm didn’t answer just now. This is how it was a moment ago.</Text> : null}
      {x.pretend ? <Text style={s.hint}>Pretend switches on the demo farm: nothing real is switched.</Text> : null}
      {(x.notes ?? []).map((n) => <Text key={n} style={s.hint}>⚠️ {n}</Text>)}
      {x.error ? <Text style={[s.hint, { color: c.warn }]}>{x.error}</Text> : null}
      {err ? <Text style={[s.hint, { color: c.warn }]}>{err}</Text> : null}
      {x.devices.map((d) => {
        const known = d.state != null
        const state = !known ? 'No answer' : d.can_switch ? (d.on ? (d.domain === 'valve' ? 'Open' : 'On') : (d.domain === 'valve' ? 'Closed' : 'Off')) : `${d.state}${d.unit ? ' ' + d.unit : ''}`
        return (
          <View key={d.uid} style={{ gap: 8, paddingVertical: 8, borderTopWidth: 1, borderTopColor: c.line }}>
            <View style={[s.rowBetween, { gap: 10 }]}>
              <Text style={{ fontSize: 26 }}>{ICON[d.layer] ?? '🔌'}</Text>
              <View style={{ flex: 1 }}>
                <Text style={[s.body, { fontWeight: '700' }]}>{d.name}</Text>
                {d.on && d.timer ? <Text style={s.hint}>{d.timer.until ? left(d.timer.until, now) : 'Stays on'} · {d.timer.by}</Text> : null}
              </View>
              <Text style={{ paddingVertical: 3, paddingHorizontal: 10, borderRadius: 99, overflow: 'hidden', fontWeight: '700',
                backgroundColor: d.on ? c.brand : c.wash, color: d.on ? c.onBrand : known ? c.muted : c.warn }}>{state}</Text>
            </View>
            {d.can_switch && known && (
              <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
                {busy === d.uid ? <ActivityIndicator color={c.brand} /> : d.on
                  ? <Btn main label={d.domain === 'valve' ? 'Close now' : 'Turn off'} onPress={() => act(d, false)} />
                  : <>
                      {plan[d.uid] ? <Btn main label={`As planned ${plan[d.uid]} min`} onPress={() => act(d, true, plan[d.uid])} /> : null}
                      {!d.timed && <Btn main label="Turn on" onPress={() => act(d, true)} />}
                      <Btn main={d.timed} label={`${d.timed ? (d.domain === 'valve' ? 'Open' : 'Run') : 'On'} 15 min`} onPress={() => act(d, true, 15)} />
                      <Btn label="30 min" onPress={() => act(d, true, 30)} />
                    </>}
              </View>
            )}
          </View>
        )
      })}
    </Rise>
  )
}
