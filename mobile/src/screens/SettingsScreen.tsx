// Settings: the look (light, dark or auto, as on the desktop), the farm this phone syncs with, what is on the phone,
// and about the app.
import { t } from '../i18n/index.ts'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Linking, Pressable, ScrollView, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { router, useFocusEffect, useNavigation } from 'expo-router'
import Constants from 'expo-constants'
import { PROJECT } from '../../../shared/project'
import { TITLE, usePalette } from '../theme'
import { diaryPending, recordsPending, farmMap, getSetting, mapPending, pendingCount, plantCount } from '../db'
import { appStyles } from '../ui/styles'
import { Badge, Rise } from '../ui/look'
import { savedLook, setLook, type Look } from '../ui/lookSetting'
import { SimpleSettings } from '../simple/SimpleSettings'
import { useMode } from '../simple/useMode'

const LOOKS: [Look, string, string][] = [['auto', '◐', 'Auto'], ['light', '☀︎', 'Light'], ['dark', '☾', 'Dark']]

function Row({ s, k, v }: { s: ReturnType<typeof appStyles>; k: string; v: string }) {
  return <View style={s.setRow}><Text style={s.setKey}>{k}</Text><Text style={s.setVal} numberOfLines={2}>{v}</Text></View>
}

export function SettingsScreen() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const [look, setL] = useState<Look>(savedLook())
  // read again when the Sync sheet closes and every few seconds (a sync on its own): it showed the old address
  const [, setTick] = useState(0)
  const nav = useNavigation()
  useFocusEffect(useCallback(() => { setTick((n) => n + 1) }, []))
  useEffect(() => { const t = setInterval(() => setTick((n) => n + 1), 3000); return () => clearInterval(t) }, [])
  const farm = farmMap<string>('farm')
  const address = getSetting('laptop_address')
  const last = getSetting('last_sync')
  const p = pendingCount()
  const waiting = p.events + p.media + mapPending() + diaryPending() + recordsPending()
  const pick = (l: Look) => { setL(l); setLook(l) }
  const simple = useMode() === 'simple'
  return (
    <SafeAreaView style={s.safe} edges={['top', 'bottom']}>
      <View style={[s.top, { justifyContent: 'space-between' }]}>
        <Text style={s.h1} accessibilityRole="header">{t('settings_title')}</Text>
        <Pressable onPress={() => { if (nav.canGoBack()) nav.goBack(); else router.replace('/') }} hitSlop={12} accessibilityRole="button" accessibilityLabel="Close settings"
          style={({ pressed }) => [s.closeBtn, pressed && { opacity: 0.6 }]}><Text style={s.closeText}>{t('done')}</Text></Pressable>
      </View>
      <ScrollView contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 40 }}>
        <SimpleSettings />
        <Rise style={s.card}>
          <Badge icon="🎨" c={c} />
          <Text style={s.cardTitle}>Look</Text>
          <Text style={s.hint}>Auto follows the phone, light in the day and dark at night if the phone does so.</Text>
          <View style={s.seg}>
            {LOOKS.map(([l, icon, label]) => (
              <Pressable key={l} onPress={() => pick(l)} accessibilityRole="button" accessibilityState={{ selected: look === l }}
                style={({ pressed }) => [s.segBtn, look === l && s.segOn, pressed && { transform: [{ scale: 0.96 }] }]}>
                <Text style={[s.segIcon, look === l && s.segTextOn]}>{icon}</Text>
                <Text style={[s.segText, look === l && s.segTextOn]}>{label}</Text>
              </Pressable>
            ))}
          </View>
        </Rise>

        {!simple && <Rise i={1} style={s.card}>
          <Badge icon="🏡" c={c} />
          <Text style={s.cardTitle}>Your farm</Text>
          <Row s={s} k="Farm" v={farm ?? 'Not synced yet'} />
          <Row s={s} k="Computer" v={address || 'Not paired yet'} />
          <Row s={s} k="Last sync" v={last ? (last.startsWith('Synced with') ? last.replace(/^Synced with .*? at /, '').split(': ')[0] : 'Not finished') : 'Never'} />
          <Pressable style={({ pressed }) => [s.btn, { marginTop: 6 }, pressed && s.pressedGhost]} onPress={() => router.push('/sync')}>
            <Text style={s.btnText}>Pair or sync</Text>
          </Pressable>
        </Rise>}

        {!simple && <Rise i={2} style={s.card}>
          <Badge icon="📱" c={c} />
          <Text style={s.cardTitle}>On this phone</Text>
          <Row s={s} k="Plants and places" v={String(plantCount())} />
          <Row s={s} k="Waiting for the computer" v={waiting ? `${waiting} (${p.events} records, ${p.media} photos and videos, ${diaryPending()} journal, ${mapPending()} map, ${recordsPending()} harvests, work and money)` : 'Nothing: all sent'} />
          <Text style={s.hint}>Everything stays on this phone until you sync it to your own computer. Nothing goes to the internet.</Text>
        </Rise>}

        <Rise i={3} style={[s.card, { alignItems: 'center' }]}>
          <View style={[s.mark, { width: 54, height: 54, borderRadius: 16, backgroundColor: c.dark ? 'rgba(181,223,106,0.16)' : '#1d4d34' }]}>
            <Text style={[s.markText, { fontSize: 30, color: c.dark ? c.brand : '#f0c674' }]}>❦</Text>
          </View>
          <Text style={{ fontFamily: TITLE, fontSize: 22, color: c.ink, fontWeight: '600' }}>Farm Stories</Text>
          <Text style={s.hint}>Version {Constants.expoConfig?.version ?? '?'} {PROJECT.stage} · free software (AGPL-3.0)</Text>
          <Pressable accessibilityRole="link" onPress={() => Linking.openURL(PROJECT.feedback)} hitSlop={8}>
            <Text style={[s.hint, { color: c.brand, textDecorationLine: 'underline' }]}>Report a problem or share an idea</Text>
          </Pressable>
          <Text style={[s.hint, { textAlign: 'center' }]}>Every plant on your farm has a story.</Text>
        </Rise>
      </ScrollView>
    </SafeAreaView>
  )
}
