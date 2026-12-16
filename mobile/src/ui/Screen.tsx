// A tab's page: its title at the top, clear of the notch and the tab bar, in the light or dark theme.
import { useMemo, type ReactNode } from 'react'
import { Pressable, Text, View } from 'react-native'
import { router } from 'expo-router'
import { SafeAreaView } from 'react-native-safe-area-context'
import { StatusBar } from 'expo-status-bar'
import { usePalette } from '../theme'
import { appStyles } from './styles'
import { syncFromHeader, useLive, useSyncStatus } from '../lib/live'
import { getLang, useT } from '../i18n/index.ts'

export function Screen({ title, children }: { title: string; children: ReactNode }) {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const live = useLive()
  const st = useSyncStatus()
  const t = useT()
  // the pill: whether the farm is in reach, when the phone last synced with it, and a tap to sync now
  const ago = (iso: string | null) => {
    if (!iso) return t('ago_never')
    const m = Math.round((st.now - Date.parse(iso)) / 60000)
    return m < 1 ? t('ago_now') : m < 60 ? t('ago_m', { n: m }) : m < 1440 ? t('ago_h', { n: Math.round(m / 60) }) : t('ago_d', { n: Math.round(m / 1440) })
  }
  const said = !st.paired ? t('pill_pair') : st.syncing ? t('pill_syncing') : st.error ? t('pill_not_synced') : st.waiting ? t('pill_to_send', { n: st.waiting }) : ago(st.at)
  const press = () => { if (!st.paired || st.error) router.navigate('/sync'); else if (!st.syncing) syncFromHeader() }
  return (
    <SafeAreaView style={s.safe} edges={['top', 'bottom']}>
      <StatusBar style={c.dark ? 'light' : 'dark'} />
      <View style={[s.top, { justifyContent: 'space-between' }]}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, flex: 1, marginRight: 8 }}>
          <View style={s.mark}><Text style={[s.markText, { color: '#f2a93b' }]}>❦</Text></View>
          <Text style={[s.h1, { flexShrink: 1 }, getLang() !== 'en' && { fontFamily: undefined }]} accessibilityRole="header" numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.7}>{title}</Text>
          <Pressable onPress={press} onLongPress={() => router.navigate('/sync')} hitSlop={8} accessibilityRole="button"
            accessibilityLabel={t('pill_say', { reach: t(live ? 'reach_in' : 'reach_out'), ago: ago(st.at) })}
            style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', gap: 5, backgroundColor: c.wash, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 4, flexShrink: 0 }, pressed && { opacity: 0.6 }]}>
            <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: live ? (c.dark ? c.brand : '#2d9a5f') : '#a8a29a' }} />
            <Text style={{ color: st.error ? '#b4532a' : c.brand, fontSize: 12, fontWeight: '700' }} numberOfLines={1}>{said}</Text>
          </Pressable>
        </View>
        <Pressable onPress={() => router.navigate('/settings')} hitSlop={10} accessibilityRole="button" accessibilityLabel={t('settings_btn')}
          style={({ pressed }) => [s.gear, pressed && { opacity: 0.6, transform: [{ rotate: '30deg' }] }]}><Text style={s.gearText}>⚙︎</Text></Pressable>
      </View>
      <View style={{ flex: 1 }}>{children}</View>
    </SafeAreaView>
  )
}
