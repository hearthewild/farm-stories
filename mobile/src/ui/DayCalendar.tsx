// A calendar that pops up to choose a day: months with ‹ ›, and the year (tap it) from a list, so a day years back
// is a few taps instead of one tap a day. Plain views, no native module.
import { useState } from 'react'
import { Modal, Pressable, ScrollView, Text, View } from 'react-native'
import type { Palette } from '../theme'
import { dateIn, t } from '../i18n/index.ts'

const pad = (n: number) => String(n).padStart(2, '0')
const WEEK = () => Array.from({ length: 7 }, (_, i) => dateIn(`2026-12-${14 + i}`, { weekday: 'short' }))   // Mon first

/** day and max: YYYY-MM-DD. Days after max can't be chosen. */
export function DayCalendar({ c, open, day, max, onPick, onClose, title }: {
  c: Palette; open: boolean; day: string; max?: string; onPick: (day: string) => void; onClose: () => void; title?: string
}) {
  const [y0, m0] = day.split('-').map(Number)
  const [ym, setYm] = useState<[number, number]>([y0, m0])
  const [years, setYears] = useState(false)
  const [y, m] = ym
  const maxY = max ? Number(max.slice(0, 4)) : new Date().getFullYear() + 5
  const first = new Date(y, m - 1, 1)
  const lead = (first.getDay() + 6) % 7                  // Monday first
  const days = new Date(y, m, 0).getDate()
  const cells: (number | null)[] = [...Array(lead).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)]
  while (cells.length % 7) cells.push(null)
  const step = (n: number) => { const d = new Date(y, m - 1 + n, 1); setYm([d.getFullYear(), d.getMonth() + 1]) }
  const laterOff = !!max && `${y}-${pad(m)}` >= max.slice(0, 7)

  return (
    <Modal visible={open} transparent animationType="fade" onRequestClose={onClose} onShow={() => { setYm([y0, m0]); setYears(false) }}>
      <Pressable style={{ flex: 1, backgroundColor: 'rgba(0,0,0,0.35)', justifyContent: 'center', padding: 20 }} onPress={onClose}>
        <Pressable style={{ backgroundColor: c.card, borderRadius: 16, padding: 16, gap: 10 }} onPress={() => {}}>
          <Text style={{ color: c.ink, fontSize: 18, fontWeight: '600' }}>{title ?? t('choose_day')}</Text>
          <View style={{ flexDirection: 'row', alignItems: 'center' }}>
            <Pressable onPress={() => step(-1)} hitSlop={10} accessibilityRole="button" accessibilityLabel={t('month_before')} style={{ padding: 8 }}>
              <Text style={{ color: c.ink, fontSize: 22 }}>‹</Text>
            </Pressable>
            <Pressable onPress={() => setYears((v) => !v)} accessibilityRole="button" accessibilityLabel={t('choose_year')} style={{ flex: 1, alignItems: 'center' }}>
              <Text style={{ color: c.ink, fontSize: 17 }}>{dateIn(`${y}-${pad(m)}`, { month: 'long' })} <Text style={{ color: c.brand, fontWeight: '600' }}>{y} ▾</Text></Text>
            </Pressable>
            <Pressable onPress={() => step(1)} disabled={laterOff} hitSlop={10} accessibilityRole="button" accessibilityLabel={t('month_after')} style={{ padding: 8, opacity: laterOff ? 0.3 : 1 }}>
              <Text style={{ color: c.ink, fontSize: 22 }}>›</Text>
            </Pressable>
          </View>
          {years ? (
            <ScrollView keyboardShouldPersistTaps="handled" style={{ maxHeight: 300 }} contentContainerStyle={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, justifyContent: 'center' }}>
              {Array.from({ length: maxY - 1980 + 1 }, (_, i) => maxY - i).map((yy) => (
                <Pressable key={yy} onPress={() => { setYm([yy, max && `${yy}-${pad(m)}` > max.slice(0, 7) ? Number(max.slice(5, 7)) : m]); setYears(false) }}
                  accessibilityRole="button" style={{ width: 76, paddingVertical: 10, borderRadius: 10, alignItems: 'center', backgroundColor: yy === y ? c.brand : c.wash }}>
                  <Text style={{ color: yy === y ? c.onBrand : c.ink, fontSize: 16 }}>{yy}</Text>
                </Pressable>))}
            </ScrollView>
          ) : (
            <View>
              <View style={{ flexDirection: 'row' }}>
                {WEEK().map((w, i) => <Text key={i} style={{ flex: 1, textAlign: 'center', color: c.muted, fontSize: 12 }}>{w}</Text>)}
              </View>
              {Array.from({ length: cells.length / 7 }, (_, r) => (
                <View key={r} style={{ flexDirection: 'row' }}>
                  {cells.slice(r * 7, r * 7 + 7).map((n, i) => {
                    if (n == null) return <View key={i} style={{ flex: 1, height: 42 }} />
                    const id = `${y}-${pad(m)}-${pad(n)}`
                    const off = !!max && id > max
                    const on = id === day
                    return (
                      <Pressable key={i} disabled={off} onPress={() => { onPick(id); onClose() }} accessibilityRole="button" accessibilityLabel={id}
                        style={{ flex: 1, height: 42, alignItems: 'center', justifyContent: 'center' }}>
                        <View style={{ width: 36, height: 36, borderRadius: 18, alignItems: 'center', justifyContent: 'center', backgroundColor: on ? c.brand : 'transparent' }}>
                          <Text style={{ color: on ? c.onBrand : off ? c.muted : c.ink, opacity: off ? 0.4 : 1, fontSize: 16 }}>{n}</Text>
                        </View>
                      </Pressable>)
                  })}
                </View>))}
            </View>
          )}
          <Pressable onPress={onClose} accessibilityRole="button" style={{ alignSelf: 'flex-end', padding: 6 }}>
            <Text style={{ color: c.brand, fontSize: 16 }}>{t('cancel')}</Text>
          </Pressable>
        </Pressable>
      </Pressable>
    </Modal>
  )
}
