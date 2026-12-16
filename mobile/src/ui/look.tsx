// The desktop app's livelier look on the phone: a deep-green hero with soft light in it, cards that ease in, icon
// badges that gently bob, little bars and warm name chips. Everything respects "Reduce Motion".
import { useEffect, useState, type ReactNode } from 'react'
import { AccessibilityInfo, Animated, Easing, Pressable, StyleSheet, Text, View, type ViewStyle } from 'react-native'
import { SvgXml } from 'react-native-svg'
import { TITLE, type Palette } from '../theme'
import { brandSvg, type BrandIcon } from '../../../shared/brandIcons'

let calm = false
AccessibilityInfo.isReduceMotionEnabled().then((v) => { calm = v }).catch(() => {})

/** Eases in from below, one card after another (i = its place in the page). */
export function Rise({ i = 0, children, style }: { i?: number; children: ReactNode; style?: ViewStyle | ViewStyle[] }) {
  const a = useState(() => new Animated.Value(calm ? 1 : 0))[0]
  useEffect(() => {
    if (calm) return
    Animated.timing(a, { toValue: 1, duration: 420, delay: 70 * i, easing: Easing.out(Easing.back(1.4)), useNativeDriver: true }).start()
  }, [a, i])
  return (
    <Animated.View style={[style, { opacity: a, transform: [{ translateY: a.interpolate({ inputRange: [0, 1], outputRange: [18, 0] }) }] }]}>
      {children}
    </Animated.View>
  )
}

/** A small rounded badge with an emoji that bobs slowly, like the desktop cards' corner icons. */
/** A card's icon: one of the brand's own (brand) or an emoji (icon). */
export function Badge({ icon, brand, c, tint }: { icon?: string; brand?: BrandIcon; c: Palette; tint?: string }) {
  const a = useState(() => new Animated.Value(0))[0]
  useEffect(() => {
    if (calm) return
    const loop = Animated.loop(Animated.sequence([
      Animated.timing(a, { toValue: 1, duration: 1600, easing: Easing.inOut(Easing.sin), useNativeDriver: true }),
      Animated.timing(a, { toValue: 0, duration: 1600, easing: Easing.inOut(Easing.sin), useNativeDriver: true }),
    ]))
    loop.start()
    return () => loop.stop()
  }, [a])
  return (
    <Animated.View style={[look.badge, { backgroundColor: tint ?? c.wash, transform: [{ translateY: a.interpolate({ inputRange: [0, 1], outputRange: [0, -3] }) }] }]}>
      {brand ? <SvgXml xml={brandSvg(brand, 30)} width={30} height={30} /> : <Text style={{ fontSize: 20 }}>{icon}</Text>}
    </Animated.View>
  )
}

/** The deep-green card at the top of a page: soft light in two corners, a small caps line and a serif headline. */
export function Hero({ eyebrow, title, children }: { eyebrow: string; title: string; children?: ReactNode }) {
  return (
    <Rise style={look.hero}>
      <View style={[look.glow, { top: -90, right: -70, backgroundColor: 'rgba(181,223,106,0.13)' }]} />
      <View style={[look.glow, { bottom: -120, left: -60, width: 260, height: 260, backgroundColor: 'rgba(0,0,0,0.18)' }]} />
      <View style={[look.glow, { top: 30, right: 40, width: 90, height: 90, backgroundColor: 'rgba(244,200,120,0.09)' }]} />
      <Text style={look.heroEyebrow}>{eyebrow.toUpperCase()}</Text>
      <Text style={look.heroTitle}>{title}</Text>
      {children}
    </Rise>
  )
}

/** The hero's buttons: gold for the main one, a light outline for the other. */
export function HeroButton({ label, onPress, main }: { label: string; onPress: () => void; main?: boolean }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button"
      style={({ pressed }) => [look.hb, main ? look.hbMain : look.hbGhost, pressed && { transform: [{ scale: 0.96 }], opacity: 0.9 }]}>
      <Text style={[look.hbText, { color: main ? '#2b1d08' : '#f4efe2' }]}>{label}</Text>
    </Pressable>
  )
}

/** A thin bar, its share of the biggest. */
export function Bar({ share, colour, c }: { share: number; colour: string; c: Palette }) {
  const a = useState(() => new Animated.Value(calm ? share : 0))[0]
  useEffect(() => {
    if (!calm) Animated.timing(a, { toValue: share, duration: 700, delay: 200, easing: Easing.out(Easing.cubic), useNativeDriver: false }).start()
  }, [a, share])
  return (
    <View style={[look.track, { backgroundColor: c.line }]}>
      <Animated.View style={[look.fill, { backgroundColor: colour, width: a.interpolate({ inputRange: [0, 1], outputRange: ['0%', '100%'] }) }]} />
    </View>
  )
}

/** A warm chip, as the desktop shows plants with names. */
export function Chip({ text, c, good }: { text: string; c: Palette; good?: boolean }) {
  return <View style={[look.chip, { backgroundColor: good ? c.wash : c.dark ? 'rgba(240,160,122,0.16)' : '#f6e3d6' }]}><Text style={[look.chipText, { color: good ? c.brand : c.dark ? '#f0b49a' : '#9a3e1b' }]}>{text}</Text></View>
}

export const SHADOW = { shadowColor: '#14281c', shadowOpacity: 0.07, shadowRadius: 14, shadowOffset: { width: 0, height: 6 }, elevation: 2 }

const look = StyleSheet.create({
  badge: { position: 'absolute', top: 12, right: 12, width: 40, height: 40, borderRadius: 13, alignItems: 'center', justifyContent: 'center' },
  hero: { backgroundColor: '#1d4d34', borderRadius: 26, padding: 20, gap: 12, overflow: 'hidden', ...SHADOW, shadowOpacity: 0.2 },
  glow: { position: 'absolute', width: 220, height: 220, borderRadius: 999 },
  heroEyebrow: { color: 'rgba(244,239,226,0.72)', fontSize: 12, letterSpacing: 1.4, fontWeight: '600' },
  heroTitle: { color: '#f8f3e6', fontSize: 27, lineHeight: 33, fontFamily: TITLE, fontStyle: 'italic' },
  hb: { flex: 1, borderRadius: 999, paddingVertical: 14, paddingHorizontal: 14, alignItems: 'center' },
  hbMain: { backgroundColor: '#f0c674' },
  hbGhost: { borderWidth: 1.5, borderColor: 'rgba(244,239,226,0.55)' },
  hbText: { fontSize: 16, fontWeight: '700' },
  track: { height: 8, borderRadius: 4, overflow: 'hidden', flex: 1 },
  fill: { height: 8, borderRadius: 4 },
  chip: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999 },
  chipText: { fontSize: 15, fontWeight: '700' },
})
