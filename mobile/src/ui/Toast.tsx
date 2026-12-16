// A short word that something was kept ("Harvest saved"), over the foot of the screen, gone after a few seconds.
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Text, View } from 'react-native'
import { usePalette } from '../theme'

export function useToast(): [ReactNode, (words: string) => void] {
  const c = usePalette()
  const [said, setSaid] = useState<{ words: string; n: number } | null>(null)
  useEffect(() => { if (!said) return; const t = setTimeout(() => setSaid(null), 3500); return () => clearTimeout(t) }, [said])
  const say = useCallback((words: string) => setSaid((o) => ({ words, n: (o?.n ?? 0) + 1 })), [])
  const toast = said && (
    <View pointerEvents="none" accessibilityRole="alert" accessibilityLiveRegion="polite"
      style={{ position: 'absolute', left: 16, right: 16, bottom: 18, backgroundColor: c.brand, borderRadius: 14, paddingVertical: 14, paddingHorizontal: 16, elevation: 6, shadowColor: '#000', shadowOpacity: 0.25, shadowRadius: 10 }}>
      <Text style={{ color: c.onBrand, fontSize: 16, fontWeight: '700', textAlign: 'center' }}>✓ {said.words}</Text>
    </View>
  )
  return [toast, say]
}
