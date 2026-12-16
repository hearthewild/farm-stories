// One page going wrong must not close the app on a worker in the field: this shows in its place, with a way on.
// Everything saved is in the phone's own database and is untouched.
import { Pressable, Text, View } from 'react-native'
import type { ErrorBoundaryProps } from 'expo-router'
import { usePalette } from '../theme'
import { useT } from '../i18n/index.ts'

export function Broken({ error, retry }: ErrorBoundaryProps) {
  const c = usePalette()
  const t = useT()
  return (
    <View style={{ flex: 1, justifyContent: 'center', padding: 24, gap: 14, backgroundColor: c.paper }}>
      <Text style={{ fontSize: 22, fontWeight: '700', color: c.ink }}>{t('broken_title')}</Text>
      <Text style={{ fontSize: 16, lineHeight: 23, color: c.ink }}>{t('broken_text')}</Text>
      <Pressable onPress={() => { void retry() }} accessibilityRole="button"
        style={({ pressed }) => ({ padding: 16, borderRadius: 14, alignItems: 'center', backgroundColor: c.brand, opacity: pressed ? 0.8 : 1 })}>
        <Text style={{ color: c.onBrand, fontSize: 17, fontWeight: '700' }}>{t('broken_again')}</Text>
      </Pressable>
      <Text selectable style={{ fontSize: 13, color: c.muted }}>{error.message}</Text>
    </View>
  )
}
