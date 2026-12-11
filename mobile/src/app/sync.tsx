// Sync, as a sheet over the tabs: opened from Today's "waiting" tile, the Farm tab and Settings.
import { useMemo } from 'react'
import { Keyboard, Pressable, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { router } from 'expo-router'
import { SyncScreen } from '../screens/SyncScreen'
import { usePalette } from '../theme'
import { appStyles } from '../ui/styles'

export default function Sync() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  return (
    <SafeAreaView style={s.safe} edges={['top', 'bottom']}>
      <View style={[s.top, { justifyContent: 'space-between' }]}>
        <Text style={s.h1} accessibilityRole="header">Sync</Text>
        <Pressable onPress={() => { Keyboard.dismiss(); if (router.canDismiss()) router.dismiss(); else if (router.canGoBack()) router.back(); else router.replace('/') }} hitSlop={12} accessibilityRole="button" accessibilityLabel="Close sync"
          style={({ pressed }) => [s.closeBtn, pressed && { opacity: 0.6 }]}><Text style={s.closeText}>Done</Text></Pressable>
      </View>
      <SyncScreen />
    </SafeAreaView>
  )
}
