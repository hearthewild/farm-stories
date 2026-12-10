// A tab's page: its title at the top, clear of the notch and the tab bar, in the light or dark theme.
import { useMemo, type ReactNode } from 'react'
import { Pressable, Text, View } from 'react-native'
import { router } from 'expo-router'
import { SafeAreaView } from 'react-native-safe-area-context'
import { StatusBar } from 'expo-status-bar'
import { usePalette } from '../theme'
import { appStyles } from './styles'
import { useLive } from '../lib/live'

export function Screen({ title, children }: { title: string; children: ReactNode }) {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const live = useLive()
  return (
    <SafeAreaView style={s.safe} edges={['top', 'bottom']}>
      <StatusBar style={c.dark ? 'light' : 'dark'} />
      <View style={[s.top, { justifyContent: 'space-between' }]}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, flexShrink: 1 }}>
          <View style={s.mark}><Text style={[s.markText, { color: '#f2a93b' }]}>❦</Text></View>
          <Text style={s.h1} accessibilityRole="header" numberOfLines={1}>{title}</Text>
          {live && <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, backgroundColor: c.wash, borderRadius: 999, paddingHorizontal: 9, paddingVertical: 4 }}
            accessibilityLabel="Your computer is in reach: live">
            <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: c.dark ? c.brand : '#2d9a5f' }} />
            <Text style={{ color: c.brand, fontSize: 12, fontWeight: '700' }}>Live</Text>
          </View>}
        </View>
        <Pressable onPress={() => router.navigate('/settings')} hitSlop={10} accessibilityRole="button" accessibilityLabel="Settings"
          style={({ pressed }) => [s.gear, pressed && { opacity: 0.6, transform: [{ rotate: '30deg' }] }]}><Text style={s.gearText}>⚙︎</Text></Pressable>
      </View>
      <View style={{ flex: 1 }}>{children}</View>
    </SafeAreaView>
  )
}
