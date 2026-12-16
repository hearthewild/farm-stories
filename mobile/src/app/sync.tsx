// Sync, as a sheet over the tabs: opened from Today's "waiting" tile, the Farm tab and Settings.
import { useMemo } from 'react'
import { Keyboard, Pressable, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { router, useNavigation } from 'expo-router'
import { SyncScreen } from '../screens/SyncScreen'
import { getLang, useT } from '../i18n/index.ts'
import { usePalette } from '../theme'
import { appStyles } from '../ui/styles'

export default function Sync() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  // Done closes this sheet through its own navigator (after a sync the app's router could aim at another screen)
  const nav = useNavigation()
  const t = useT()
  const close = () => { Keyboard.dismiss(); if (nav.canGoBack()) nav.goBack(); else router.replace('/') }
  return (
    <SafeAreaView style={s.safe} edges={['top', 'bottom']}>
      <View style={[s.top, { justifyContent: 'space-between' }]}>
        <Text style={[s.h1, { flex: 1 }, getLang() !== 'en' && { fontFamily: undefined }]} accessibilityRole="header">{t('sync_title')}</Text>
        <Pressable onPress={close} hitSlop={12} accessibilityRole="button" accessibilityLabel={t('sync_close')}
          style={({ pressed }) => [s.closeBtn, pressed && { opacity: 0.6 }]}><Text style={s.closeText}>{t('done_go')}</Text></Pressable>
      </View>
      <SyncScreen />
    </SafeAreaView>
  )
}

export { Broken as ErrorBoundary } from '../ui/Broken'
