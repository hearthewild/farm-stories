// The pieces Simple mode's screens share: big clear numbers, chips to pick from, a money field, a day picker, and a
// hook that redraws a screen whenever the farm on the phone changes.
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Pressable, ScrollView, Text, TextInput, View } from 'react-native'
import { usePalette, TITLE, type Palette } from '../theme'
import { appStyles } from '../ui/styles'
import { DayCalendar } from '../ui/DayCalendar'
import { shiftDay, today } from '../ui/formBits'
import { dayName, getLang, useT } from '../i18n/index.ts'
import { hasFarm } from '../farm/phone'

// ---- the farm changed (a save, a sync, a restore): screens that show it draw again
const watchers = new Set<() => void>()
export const farmChanged = () => watchers.forEach((f) => f())
/** Be told of every change to the phone's farm; returns the way to stop. */
export const onFarmChange = (f: () => void) => { watchers.add(f); return () => { watchers.delete(f) } }
/** A Simple tab's page, drawn only once there is a farm on the phone (every tab is drawn when the app opens). */
export function NeedsFarm({ children }: { children: ReactNode }) {
  useFarmTick()
  const { c } = useLook()
  const t = useT()
  if (hasFarm()) return <>{children}</>
  return <View style={{ padding: 24 }}><Text style={{ color: c.muted, fontSize: 17 }}>{t('start_on_today')}</Text></View>
}

export function useFarmTick(): number {
  const [n, set] = useState(0)
  useEffect(() => { const f = () => set((x) => x + 1); watchers.add(f); return () => { watchers.delete(f) } }, [])
  return n
}

export function useLook() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  return { c, s }
}

export function Card({ children, c, tint }: { children: ReactNode; c: Palette; tint?: string }) {
  return (
    <View style={{ backgroundColor: tint ?? c.card, borderRadius: 18, padding: 16, gap: 10, borderWidth: 1, borderColor: c.line }}>
      {children}
    </View>
  )
}

export function Title({ c, children }: { c: Palette; children: ReactNode }) {
  return <Text style={{ fontFamily: getLang() === 'en' ? TITLE : undefined, fontSize: 20, fontWeight: '600', color: c.ink }} accessibilityRole="header">{children}</Text>
}

/** A number big enough to read in the sun, with its label under it. */
export function Big({ c, label, value, tone }: { c: Palette; label: string; value: string; tone?: 'good' | 'bad' }) {
  const col = tone === 'good' ? (c.dark ? c.brand : '#1f7a4a') : tone === 'bad' ? c.warn : c.ink
  return (
    <View style={{ flex: 1, minWidth: 96 }} accessible accessibilityLabel={`${label}: ${value}`}>
      <Text style={{ fontSize: 24, fontWeight: '800', color: col }} numberOfLines={1} adjustsFontSizeToFit>{value}</Text>
      <Text style={{ fontSize: 13, color: c.muted, marginTop: 2 }}>{label}</Text>
    </View>
  )
}

export function Chips<T extends string>({ c, items, on, set, wrap }: { c: Palette; items: [T, string][]; on: T | null; set: (v: T) => void; wrap?: boolean }) {
  const inner = items.map(([v, l]) => (
    <Pressable key={v} onPress={() => set(v)} accessibilityRole="button" accessibilityState={{ selected: on === v }}
      style={({ pressed }) => [{ paddingHorizontal: 14, paddingVertical: 10, borderRadius: 999, borderWidth: 1,
        borderColor: on === v ? c.brand : c.rule, backgroundColor: on === v ? c.brand : 'transparent' }, pressed && { opacity: 0.7 }]}>
      <Text style={{ color: on === v ? c.onBrand : c.ink, fontSize: 15, fontWeight: on === v ? '700' : '500' }}>{l}</Text>
    </Pressable>
  ))
  if (wrap) return <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>{inner}</View>
  return <ScrollView horizontal showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: 8 }}>{inner}</ScrollView>
}

export function Label({ c, children }: { c: Palette; children: ReactNode }) {
  return <Text style={{ fontSize: 14, fontWeight: '700', color: c.muted, marginTop: 4 }}>{children}</Text>
}

export function Input({ c, big, ...p }: { c: Palette; big?: boolean } & React.ComponentProps<typeof TextInput>) {
  return (
    <TextInput placeholderTextColor={c.faint} {...p}
      style={[{ borderWidth: 1, borderColor: c.rule, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12,
        fontSize: big ? 26 : 17, fontWeight: big ? '700' : '400', color: c.ink, backgroundColor: c.paper }, p.style]} />
  )
}

/** A number typed by hand: 1,250.50 or 1250,5 → 1250.5. */
export const num = (s: string): number | null => {
  const v = parseFloat(s.replace(/[₹\s]/g, '').replace(/,(?=\d{3}(\D|$))/g, '').replace(',', '.'))
  return isNaN(v) ? null : v
}

export function DayPick({ c, day, set }: { c: Palette; day: string; set: (d: string) => void }) {
  const t = useT()
  const [cal, setCal] = useState(false)
  const y = shiftDay(today(), -1)
  const other = day !== today() && day !== y
  return (
    <>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        <Chips c={c} items={[[today(), t('today')], [y, t('yesterday')]]} on={day} set={set} wrap />
        <Pressable onPress={() => setCal(true)} accessibilityRole="button"
          style={{ paddingHorizontal: 14, paddingVertical: 10, borderRadius: 999, borderWidth: 1, borderColor: other ? c.brand : c.rule }}>
          <Text style={{ color: c.brand, fontSize: 15 }}>📅 {other ? dayName(day) : t('another_day')}</Text>
        </Pressable>
      </View>
      <DayCalendar c={c} open={cal} day={day} max={today()} onPick={set} onClose={() => setCal(false)} />
    </>
  )
}

export function Button({ c, label, onPress, ghost, disabled, danger }: { c: Palette; label: string; onPress: () => void; ghost?: boolean; disabled?: boolean; danger?: boolean }) {
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" accessibilityState={{ disabled: !!disabled }}
      style={({ pressed }) => [{ borderRadius: 14, paddingVertical: 14, paddingHorizontal: 18, alignItems: 'center',
        backgroundColor: ghost ? 'transparent' : danger ? c.warn : c.brand, borderWidth: ghost ? 1 : 0, borderColor: danger ? c.warn : c.rule,
        opacity: disabled ? 0.45 : 1 }, pressed && { opacity: 0.75 }]}>
      <Text style={{ color: ghost ? (danger ? c.warn : c.brand) : c.onBrand, fontSize: 17, fontWeight: '700' }}>{label}</Text>
    </Pressable>
  )
}

/** One line of a list: what, when, and how much, with a tap to open it. */
export function Line({ c, title, sub, right, rightTone, onPress }: { c: Palette; title: string; sub?: string; right?: string; rightTone?: 'good' | 'bad'; onPress?: () => void }) {
  return (
    <Pressable onPress={onPress} disabled={!onPress} accessibilityRole={onPress ? 'button' : undefined}
      style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: c.line, gap: 10 }, pressed && { opacity: 0.6 }]}>
      <View style={{ flex: 1 }}>
        <Text style={{ fontSize: 16, color: c.ink }} numberOfLines={2}>{title}</Text>
        {sub ? <Text style={{ fontSize: 13, color: c.muted, marginTop: 2 }} numberOfLines={1}>{sub}</Text> : null}
      </View>
      {right ? <Text style={{ fontSize: 16, fontWeight: '700', color: rightTone === 'good' ? (c.dark ? c.brand : '#1f7a4a') : rightTone === 'bad' ? c.warn : c.ink }}>{right}</Text> : null}
    </Pressable>
  )
}

/** This month, last month, …: the month the page shows. */
export function MonthPick({ c, month, set }: { c: Palette; month: string; set: (m: string) => void }) {
  const t = useT()
  const shift = (n: number) => { const d = new Date(`${month}-15T12:00:00`); d.setMonth(d.getMonth() + n); return d.toISOString().slice(0, 7) }
  const now = today().slice(0, 7)
  const label = month === 'all' ? t('all_time') : new Date(`${month}-15T12:00:00`).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
      <Pressable onPress={() => set(month === 'all' ? now : shift(-1))} hitSlop={12} accessibilityRole="button" accessibilityLabel={t('earlier')}>
        <Text style={{ fontSize: 26, color: c.brand, paddingHorizontal: 8 }}>‹</Text>
      </Pressable>
      <Pressable onPress={() => set(month === 'all' ? now : 'all')} accessibilityRole="button">
        <Text style={{ fontSize: 17, fontWeight: '700', color: c.ink }}>{label}</Text>
      </Pressable>
      <Pressable onPress={() => month !== 'all' && month < now && set(shift(1))} hitSlop={12} accessibilityRole="button" accessibilityLabel={t('later')}
        disabled={month === 'all' || month >= now}>
        <Text style={{ fontSize: 26, color: month === 'all' || month >= now ? c.faint : c.brand, paddingHorizontal: 8 }}>›</Text>
      </Pressable>
    </View>
  )
}
export const monthSpan = (m: string): [string, string] => (m === 'all' ? ['', '9999'] : [`${m}-01`, `${m}-31`])
