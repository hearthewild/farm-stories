// 🎙️ on a form: the phone's own speech-to-text (Android's speech recognizer, the iPhone's Speech framework) in the
// farmer's language, free. On the phone itself when its language pack is there; otherwise the phone's own service may
// use the internet, as its keyboard mic does. What is heard fills the form (parse.ts); nothing is saved until the
// farmer taps Save.
import { useRef, useState } from 'react'
import { Alert, Pressable, Text, View } from 'react-native'
import { ExpoSpeechRecognitionModule, useSpeechRecognitionEvent } from 'expo-speech-recognition'
import { getLang, LANGS, moneyIn, useT } from '../i18n/index.ts'
import { firstTry, secondTry } from '../lib/speech'
import type { Palette } from '../theme'

export function VoiceButton({ c, onHeard }: { c: Palette; onHeard: (text: string) => void }) {
  const t = useT()
  const [on, setOn] = useState(false)
  const [said, setSaid] = useState('')
  const next = useRef<{ lang: string; onPhone: boolean } | null>(null)   // what to try if the first way fails
  useSpeechRecognitionEvent('result', (e) => {
    const text = e.results?.[0]?.transcript ?? ''
    setSaid(text)
    if (e.isFinal && text) onHeard(text)
  })
  const again = useRef(false)
  useSpeechRecognitionEvent('end', () => {
    if (again.current && next.current) { again.current = false; const n = next.current; next.current = null; listen(n); return }
    setOn(false)
  })
  useSpeechRecognitionEvent('error', (e) => {
    if (on && next.current && ['language-not-supported', 'network', 'service-not-allowed'].includes(e.error)) { again.current = true; return }   // 'end' follows
    setOn(false)
    if (e.error === 'no-speech' || e.error === 'aborted') return
    Alert.alert(t('voice_failed'), e.error === 'language-not-supported' ? t('voice_no_language') : e.message || e.error)
  })
  const start = async () => {
    if (on) { ExpoSpeechRecognitionModule.stop(); return }
    const ok = await ExpoSpeechRecognitionModule.requestPermissionsAsync()
    if (!ok.granted) { Alert.alert(t('voice_failed'), t('voice_permission')); return }
    if (!ExpoSpeechRecognitionModule.isRecognitionAvailable()) { Alert.alert(t('voice_failed'), t('voice_none')); return }
    const lang = speechLang()
    const here = ExpoSpeechRecognitionModule.supportsOnDeviceRecognition() ? await installed() : []
    next.current = secondTry(lang, here); again.current = false
    setSaid('')
    setOn(true)
    listen(firstTry(lang, here))
  }
  return (
    <View style={{ gap: 6 }}>
      <Pressable onPress={start} accessibilityRole="button" accessibilityLabel={on ? t('voice_stop') : t('voice_say')}
        style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', gap: 10, alignSelf: 'flex-start',
          paddingHorizontal: 16, paddingVertical: 12, borderRadius: 999, backgroundColor: on ? c.warn : c.wash }, pressed && { opacity: 0.7 }]}>
        <Text style={{ fontSize: 20 }}>🎙️</Text>
        <Text style={{ fontSize: 16, fontWeight: '700', color: on ? '#fff' : c.brand }}>{on ? t('voice_listening') : t('voice_say')}</Text>
      </Pressable>
      {said ? <Text style={{ fontSize: 15, color: c.muted, fontStyle: 'italic' }}>“{said}”</Text> : null}
    </View>
  )
}

/** English as it is spoken here (a farmer in Kansas isn't heard as if in Karnataka); the others are India's. */
function speechLang(): string {
  const mine = Intl.DateTimeFormat().resolvedOptions().locale ?? ''
  if (getLang() === 'en' && moneyIn() !== 'INR' && /^en-[A-Z]{2}$/.test(mine)) return mine
  return LANGS.find((l) => l.code === getLang())?.speech ?? 'en-IN'
}

// offline where the phone can: never paid, never our server
const listen = (w: { lang: string; onPhone: boolean }) =>
  ExpoSpeechRecognitionModule.start({ lang: w.lang, interimResults: true, continuous: false, addsPunctuation: false, requiresOnDeviceRecognition: w.onPhone })

async function installed(): Promise<string[]> {
  try { return (await ExpoSpeechRecognitionModule.getSupportedLocales({})).installedLocales ?? [] } catch { return [] }
}
