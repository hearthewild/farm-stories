// The backup passphrase: shown once, large, to write down; and asked for when a backup is opened on a phone.
import { useEffect, useState } from 'react'
import { Modal, Share, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { useT } from '../i18n/index.ts'
import { Button, Input, Title, useLook } from './bits'

export function PassphraseSheet({ pass, onClose }: { pass: string | null; onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  return (
    <Modal visible={!!pass} animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: c.paper, padding: 20, gap: 16 }} edges={['top', 'bottom']}>
        <Title c={c}>🔑 {t('pass_title')}</Title>
        <Text style={{ color: c.ink, fontSize: 16, lineHeight: 23 }}>{t('pass_hint')}</Text>
        <View style={{ backgroundColor: c.card, borderRadius: 16, padding: 18, borderWidth: 2, borderColor: c.brand }}>
          {/* one piece, so a long press copies all of it (beta feedback); it still breaks only after a dash, never
              inside a group of four */}
          <Text selectable style={{ fontSize: 26, fontWeight: '800', letterSpacing: 2, color: c.ink, fontVariant: ['tabular-nums'], textAlign: 'center' }}>{(pass ?? '').split('-').reduce((a, g, i) => a + (i === 0 ? '' : i === 3 ? '-\n' : '-') + g, '')}</Text>
        </View>
        <Button c={c} ghost label={t('pass_share')} onPress={() => { if (pass) Share.share({ message: pass }).catch(() => {}) }} />
        <Text style={{ color: c.warn, fontSize: 15, lineHeight: 21 }}>{t('pass_warning')}</Text>
        <Button c={c} label={t('pass_written')} onPress={onClose} />
      </SafeAreaView>
    </Modal>
  )
}

// ---- asking for it: askPassphrase() opens the one PassphraseAsk mounted at the app's root
// The newest mounted asker answers: iOS can't show a modal over another, so a sheet (Settings) mounts its own.
const askers: ((done: (p: string | null) => void) => void)[] = []
export const askPassphrase = (): Promise<string | null> =>
  new Promise((res) => { const a = askers[askers.length - 1]; if (a) a(res); else res(null) })

export function PassphraseAsk() {
  const { c } = useLook()
  const t = useT()
  const [done, setDone] = useState<((p: string | null) => void) | null>(null)
  const [p, setP] = useState('')
  useEffect(() => {
    const a = (d: (p: string | null) => void) => { setP(''); setDone(() => d) }
    askers.push(a)
    return () => { const i = askers.indexOf(a); if (i >= 0) askers.splice(i, 1) }
  }, [])
  const close = (v: string | null) => { done?.(v); setDone(null) }
  return (
    <Modal visible={!!done} transparent animationType="fade" onRequestClose={() => close(null)}>
      <View style={{ flex: 1, backgroundColor: 'rgba(0,0,0,0.45)', justifyContent: 'center', padding: 20 }}>
        <View style={{ backgroundColor: c.paper, borderRadius: 18, padding: 18, gap: 12 }}>
          <Title c={c}>🔑 {t('pass_ask')}</Title>
          <Text style={{ color: c.muted }}>{t('pass_ask_hint')}</Text>
          <Input c={c} value={p} onChangeText={setP} autoCapitalize="characters" autoCorrect={false} placeholder="ABCD-EFGH-…" autoFocus />
          <View style={{ flexDirection: 'row', gap: 10 }}>
            <View style={{ flex: 1 }}><Button c={c} ghost label={t('cancel')} onPress={() => close(null)} /></View>
            <View style={{ flex: 1 }}><Button c={c} label={t('open')} onPress={() => close(p.trim() || null)} /></View>
          </View>
        </View>
      </View>
    </Modal>
  )
}
