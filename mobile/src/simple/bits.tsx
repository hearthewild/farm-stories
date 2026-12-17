// The pieces Simple mode's screens share: big clear numbers, chips to pick from, a money field, a day picker, and a
// hook that redraws a screen whenever the farm on the phone changes.
import { readMoney, readNumber } from '../lib/number.ts'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { router, useFocusEffect } from 'expo-router'
import { Alert, AppState, FlatList, Modal, Pressable, ScrollView, Text, TextInput, View } from 'react-native'
import { usePalette, TITLE, type Palette } from '../theme'
import { appStyles } from '../ui/styles'
import { DayCalendar } from '../ui/DayCalendar'
import { useKeyboardHeight } from '../ui/keyboard'
import { shiftDay, today } from '../ui/formBits'
import { dateIn, dayName, getLang, t as say, useT } from '../i18n/index.ts'
import { farmVersion, hasFarm } from '../farm/phone'
import { refreshMoney } from './currency'

// ---- the farm changed (a save, a sync, a restore): screens that show it draw again
const watchers = new Set<() => void>()
export const farmChanged = () => { refreshMoney(); watchers.forEach((f) => f()) }
/** Be told of every change to the phone's farm; returns the way to stop. */
export const onFarmChange = (f: () => void) => { watchers.add(f); return () => { watchers.delete(f) } }
/** A Simple tab's page, drawn only once there is a farm on the phone (every tab is drawn when the app opens). */
export function NeedsFarm({ children }: { children: ReactNode }) {
  useFarmTick()
  const { c } = useLook()
  const t = useT()
  if (hasFarm()) return <>{children}</>
  return (
    <View style={{ padding: 24, gap: 16 }}>
      <Text style={{ color: c.muted, fontSize: 17 }}>{t('start_on_today')}</Text>
      <Button c={c} label={t('start_farm')} onPress={() => router.navigate('/')} />
    </View>
  )
}

export function useFarmTick(): number {
  const [n, set] = useState(0)
  useEffect(() => { const f = () => set((x) => x + 1); watchers.add(f); return () => { watchers.delete(f) } }, [])
  return n
}

/** What a screen reads from the farm file, read again only when the farm or `on` (the month shown, say) changed: not each
 *  time the screen draws (a form opening over it, the language, the header's clock). */
export function useFarm<X>(read: () => X, on: string[]): X {
  const now = [farmVersion(), ...on].join('|')
  return useMemo(() => read(), [now])   // eslint-disable-line react-hooks/exhaustive-deps
}

/** The month a page shows. The app stays open for weeks: on coming back to it in a new month, a page that showed the
 *  month that was then running moves on to the new one; a month the farmer picked stays. */
export function useMonth(): [string, (m: string) => void] {
  const [st, set] = useState(() => ({ month: today().slice(0, 7), now: today().slice(0, 7) }))
  const look = useCallback(() => set((x) => { const now = today().slice(0, 7); return now === x.now ? x : { now, month: x.month === x.now ? now : x.month } }), [])
  useFocusEffect(look)
  useEffect(() => { const s = AppState.addEventListener('change', (v) => { if (v === 'active') look() }); return () => s.remove() }, [look])
  return [st.month, useCallback((month: string) => set((x) => ({ ...x, month })), [])]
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
      style={({ pressed }) => [{ paddingHorizontal: 14, paddingVertical: 10, borderRadius: 999, borderWidth: 1, justifyContent: 'center',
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

/** A number typed by hand: 1,250.50 · 1,20,000 · 2,5 · ೧೨೦. */
export const num = readNumber
/** The same in a box for money, where 1.250 is 1250. */
export const cash = readMoney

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
      <Text style={{ color: ghost ? (danger ? c.warn : c.brand) : c.onBrand, fontSize: 17, fontWeight: '700', textAlign: 'center' }}>{label}</Text>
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
        {sub ? <Text style={{ fontSize: 13, color: c.muted, marginTop: 2 }} numberOfLines={2}>{sub}</Text> : null}
      </View>
      {right ? <Text style={{ fontSize: 16, fontWeight: '700', color: rightTone === 'good' ? (c.dark ? c.brand : '#1f7a4a') : rightTone === 'bad' ? c.warn : c.ink }}>{right}</Text> : null}
    </Pressable>
  )
}

/** The time the page shows: a month ("2026-12"), a whole year ("2026"), or all time ("all"). Chips choose which;
 *  the arrows step a month or a year; tapping a year opens every year to pick from. Beta feedback: a farmer wanted the
 *  year's money, work and harvest, any year, not only month by month. */
export function MonthPick({ c, month, set }: { c: Palette; month: string; set: (m: string) => void }) {
  const t = useT()
  const [years, setYears] = useState(false)
  const [cal, setCal] = useState<null | 'from' | 'to'>(null)
  const now = today().slice(0, 7), thisYear = now.slice(0, 4)
  // "from~to": any two days (beta feedback: pick the dates you want, and share just those as Excel)
  const kind: 'month' | 'year' | 'all' | 'dates' = month === 'all' ? 'all' : month.includes('~') ? 'dates' : month.length === 4 ? 'year' : 'month'
  const shift = (n: number) => {
    if (kind === 'year') return String(Number(month) + n)
    const d = new Date(`${month}-15T12:00:00`); d.setMonth(d.getMonth() + n); return d.toISOString().slice(0, 7)
  }
  const label = kind === 'all' ? t('all_time') : kind === 'year' ? month
    : dateIn(month, { month: 'long', year: 'numeric' })
  const latest = kind === 'all' || (kind === 'year' ? month >= thisYear : month >= now)
  const [from, to] = kind === 'dates' ? month.split('~') : monthSpan(month)
  const setDay = (which: 'from' | 'to', d: string) => { const a = which === 'from' ? d : from, b = which === 'to' ? d : to; set(a <= b ? `${a}~${b}` : `${b}~${a}`) }
  const choose = (k: string) => k === 'dates' ? set(`${kind === 'all' ? `${now}-01` : from}~${kind === 'all' || to > today() ? today() : to}`) : set(k === 'all' ? 'all' : k === 'year' ? (kind === 'month' ? month.slice(0, 4) : thisYear) : (kind === 'year' && month !== thisYear ? `${month}-12` : now))
  return (
    <View style={{ gap: 8 }}>
      <Chips c={c} items={[['month', t('by_month')], ['year', t('by_year')], ['dates', t('by_dates')], ['all', t('all_time')]]} on={kind} set={choose} wrap />
      {kind === 'dates' && (
        <View style={{ flexDirection: 'row', gap: 8 }}>
          {(['from', 'to'] as const).map((w) => (
            <Pressable key={w} onPress={() => setCal(w)} accessibilityRole="button"
              style={{ flex: 1, paddingHorizontal: 12, paddingVertical: 10, borderRadius: 14, borderWidth: 1, borderColor: c.brand }}>
              <Text style={{ color: c.muted, fontSize: 13 }}>{t(w === 'from' ? 'date_from' : 'date_to')}</Text>
              <Text style={{ color: c.ink, fontSize: 16, fontWeight: '700' }}>📅 {dayName(w === 'from' ? from : to)}</Text>
            </Pressable>))}
        </View>
      )}
      {/* only with two days to show: "All time" has none, and the calendar can't draw an empty day */}
      {kind === 'dates' && <DayCalendar c={c} open={cal !== null} day={cal === 'to' ? to : from} max={today()} onPick={(d) => cal && setDay(cal, d)} onClose={() => setCal(null)} />}
      {kind !== 'all' && kind !== 'dates' && (
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <Pressable onPress={() => set(shift(-1))} hitSlop={12} accessibilityRole="button" accessibilityLabel={t('earlier')}>
            <Text style={{ fontSize: 26, color: c.brand, paddingHorizontal: 8 }}>‹</Text>
          </Pressable>
          <Pressable onPress={() => setYears(true)} accessibilityRole="button" accessibilityHint={t('pick_year')}>
            <Text style={{ fontSize: 17, fontWeight: '700', color: c.ink }}>{label} ▾</Text>
          </Pressable>
          <Pressable onPress={() => !latest && set(shift(1))} hitSlop={12} accessibilityRole="button" accessibilityLabel={t('later')} disabled={latest}>
            <Text style={{ fontSize: 26, color: latest ? c.faint : c.brand, paddingHorizontal: 8 }}>›</Text>
          </Pressable>
        </View>
      )}
      {years && (
        <Modal transparent animationType="fade" onRequestClose={() => setYears(false)}>
          <Pressable onPress={() => setYears(false)} style={{ flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', justifyContent: 'center', padding: 32 }}>
            <View style={{ backgroundColor: c.card, borderRadius: 16, padding: 16, maxHeight: 460 }}>
              <Title c={c}>{t('pick_year')}</Title>
              <ScrollView keyboardShouldPersistTaps="handled">
                {Array.from({ length: 30 }, (_, i) => String(Number(thisYear) - i)).map((y) => (
                  <Pressable key={y} onPress={() => { set(kind === 'month' ? (y === thisYear ? now : `${y}-12`) : y); setYears(false) }}
                    style={{ paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: c.line }} accessibilityRole="button">
                    <Text style={{ fontSize: 17, color: y === month.slice(0, 4) ? c.brand : c.ink, fontWeight: y === month.slice(0, 4) ? '700' : '400' }}>{y}</Text>
                  </Pressable>
                ))}
              </ScrollView>
            </View>
          </Pressable>
        </Modal>
      )}
    </View>
  )
}
const lastOf = (m: string) => `${m}-${String(new Date(+m.slice(0, 4), +m.slice(5, 7), 0).getDate()).padStart(2, '0')}`
export const monthSpan = (m: string): [string, string] => (m === 'all' ? ['', '9999'] : m.includes('~') ? m.split('~') as [string, string] : m.length === 4 ? [`${m}-01-01`, `${m}-12-31`] : [`${m}-01`, lastOf(m)])

/** Closing a form with something typed in it asks first: Back, Cancel and a swipe down all come here. */
export function askLeave(typed: boolean, close: () => void): void {
  if (!typed) return close()
  Alert.alert(say('leave_form_q'), undefined, [{ text: say('keep_going'), style: 'cancel' }, { text: say('leave'), style: 'destructive', onPress: close }])
}

/** In a year's view: the year month by month, one line each (what `say` gives for that month's span), newest first;
 *  tapping a month shows it. Months with nothing in them are left out. */
export function YearMonths({ c, year, say, pick }: { c: Palette; year: string; say: (first: string, last: string) => { right: string; sub?: string } | null; pick: (m: string) => void }) {
  const t = useT()
  const now = today().slice(0, 7)
  const rows = useFarm(() => Array.from({ length: 12 }, (_, i) => `${year}-${String(12 - i).padStart(2, '0')}`).filter((m) => m <= now)
    .map((m) => ({ m, r: say(`${m}-01`, `${m}-31`) })).filter((x) => x.r), [year, now, getLang()])
  if (!rows.length) return null
  return (
    <Card c={c}>
      <Title c={c}>{t('month_by_month')}</Title>
      {rows.map(({ m, r }) => (
        <Line key={m} c={c} title={dateIn(m, { month: 'long' })} sub={r!.sub} right={r!.right} onPress={() => pick(m)} />
      ))}
    </Card>
  )
}

/** The rows of a long list, a screenful or two at first and more as it is scrolled: `read` gives the first so many for
 *  what is shown (`on`: the month, say), and the second thing back asks for more. */
export function useRows<T>(read: (most: number) => T[], on: string): [T[], () => void] {
  const [st, set] = useState({ on, most: 60 })
  const most = st.on === on ? st.most : 60
  const rows = useFarm(() => read(most), [on, String(most)])
  return [rows, () => { if (rows.length >= most) set({ on, most: most * 2 }) }]
}

/** A page that ends in a long list. It looks as a Card with Lines in it, but only the rows near the screen are drawn: a
 *  farm's years of bills or work, all drawn at once, held the phone for seconds. */
export function ListPage<T extends { uid: string }>({ c, top, head, rows, row, more, foot, gap = 14 }: {
  c: Palette; top?: ReactNode; head: ReactNode; rows: T[]; row: (x: T) => ReactNode; more?: () => void; foot?: ReactNode; gap?: number }) {
  const side = { backgroundColor: c.card, borderColor: c.line, borderLeftWidth: 1, borderRightWidth: 1, paddingHorizontal: 16 }
  return (
    <FlatList data={rows} keyExtractor={(x) => x.uid} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, paddingBottom: 60 }}
      initialNumToRender={12} onEndReached={more} onEndReachedThreshold={1.5}
      ListHeaderComponent={<View style={{ gap }}>
        {top}
        <View style={[side, { borderTopWidth: 1, borderTopLeftRadius: 18, borderTopRightRadius: 18, paddingTop: head ? 16 : 6, gap: 10 }]}>{head}</View>
      </View>}
      renderItem={({ item }) => <View style={[side, { paddingTop: 10 }]}>{row(item)}</View>}
      ListFooterComponent={<View style={{ gap }}>
        <View style={[side, { borderBottomWidth: 1, borderBottomLeftRadius: 18, borderBottomRightRadius: 18, height: 17 }]} />
        {foot}
      </View>} />
  )
}

/** A form sheet's scrolling body. The app is drawn edge to edge, so the keyboard covers the bottom of a sheet: this
 *  adds the keyboard's height at the foot, so every box and button can be scrolled above it (beta feedback: the
 *  plant form's spot button and Save were stuck under the keyboard). */
/** `foot`: the buttons, always in sight under the form (a long form hid Save below the screen) and above the keyboard. */
export function SheetScroll({ children, gap = 10, foot }: { children: ReactNode; gap?: number; foot?: ReactNode }) {
  const kb = useKeyboardHeight()
  if (!foot) return (
    <ScrollView contentContainerStyle={{ padding: 16, gap, paddingBottom: 60 + kb }} keyboardShouldPersistTaps="handled">
      {children}
    </ScrollView>
  )
  return (
    <View style={{ flex: 1, paddingBottom: kb }}>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 16, gap, paddingBottom: 24 }} keyboardShouldPersistTaps="handled">
        {children}
      </ScrollView>
      <View style={{ flexDirection: 'row', gap: 10, paddingHorizontal: 16, paddingVertical: 10 }}>{foot}</View>
    </View>
  )
}
