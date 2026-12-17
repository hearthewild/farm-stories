// Sync: send what the phone holds to the computer over home Wi-Fi, and bring back the farm map and plant list.
import { useCallback, useMemo, useState } from 'react'
import { Alert, Keyboard, Pressable, ScrollView, Text, TextInput } from 'react-native'
import { router, useFocusEffect } from 'expo-router'
import { useT } from '../i18n/index.ts'
import { usePalette } from '../theme'
import { farmPending } from '../farm/phone'
import { pairingCode } from '../lib/number.ts'
import { diaryPending, recordsPending, getSetting, mapPending, pendingCount, setSetting, unsentTicks } from '../db'
import { countWords, keepLast, lastWords, runSync, waiting } from '../lib/live'
import { appStyles } from '../ui/styles'
import { Hero, Rise } from '../ui/look'
import { useKeyboardScroll } from '../ui/keyboard'

export function SyncScreen() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const kb = useKeyboardScroll()
  const [address, setAddress] = useState(getSetting('laptop_address') ?? '')
  const [code, setCode] = useState(getSetting('pairing_code') ?? '')
  const t = useT()
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)   // a sync that worked: "Sync completed", and Done goes back to logging
  const [status, setStatus] = useState<string | null>(null)   // what it is doing or what went wrong; else the last sync
  const [pending, setPending] = useState(pendingCount())
  const waitingNow = waiting(), last = lastWords()
  useFocusEffect(useCallback(() => setPending(pendingCount()), []))

  const run = async () => {
    Keyboard.dismiss()   // the keyboard covered the progress and the result
    if (!address.trim() || !code.trim()) return Alert.alert(t('sync_need_both'))
    const at = address.trim()
    setSetting('laptop_address', at)
    setSetting('pairing_code', pairingCode(code))
    setBusy(true)
    setDone(false)
    try {
      const r = await runSync(at, pairingCode(code), setStatus)
      keepLast(r, address)
      setStatus(null)
      setDone(true)
    } catch (e) {
      setStatus((e as Error).message)
    } finally {
      setBusy(false)
      setPending(pendingCount())
    }
  }

  return (
    <ScrollView {...kb.scroll}
      contentContainerStyle={{ padding: 16, gap: 12, paddingBottom: 16 + kb.inset }} keyboardShouldPersistTaps="handled">
      <Hero eyebrow={t('sync_eyebrow')} title={waitingNow ? t(waitingNow === 1 ? 'sync_wait_one' : 'sync_wait_many', { n: waitingNow }) : getSetting('last_sync_at') ? t('sync_all_sent') : t('sync_join')}>
        <Text style={{ color: 'rgba(244,239,226,0.8)', fontSize: 15, lineHeight: 21 }}>
          {t('sync_where_hint')}
        </Text>
      </Hero>
      <Rise i={1} style={[s.card, { gap: 8 }]}>
      <Text style={s.label}>{t('sync_address')}</Text>
      <TextInput style={s.input} value={address} returnKeyType="next" onChangeText={setAddress} onEndEditing={() => { if (address.trim()) setSetting('laptop_address', address.trim()) }} autoCapitalize="none"
        autoCorrect={false} keyboardType="url" placeholder="http://192.168.1.20:8787" />
      <Text style={s.label}>{t('sync_code')}</Text>
      <TextInput style={s.input} value={code} onChangeText={setCode} onEndEditing={() => { if (code.trim()) setSetting('pairing_code', pairingCode(code)) }} autoCapitalize="none"
        autoCorrect={false} keyboardType="numbers-and-punctuation" placeholder="1234-5678-9012"
        returnKeyType="go" onSubmitEditing={() => { if (!busy) run() }} />
      {done ? <>
        <Text style={[s.label, { fontSize: 18 }]} accessibilityLiveRegion="polite">✓ {t('sync_done')}</Text>
        <Text style={s.body}>{t('sync_done_hint')}</Text>
        <Pressable style={({ pressed }) => [s.save, pressed && s.pressed]} onPress={() => router.canGoBack() ? router.back() : router.navigate('/')}>
          <Text style={s.saveText}>{t('done_go')}</Text>
        </Pressable>
      </> : (
        <Pressable style={({ pressed }) => [s.save, busy && { opacity: 0.6 }, pressed && s.pressed]} onPress={run} disabled={busy}>
          <Text style={s.saveText}>{busy ? t('pill_syncing') : t('sync_now')}</Text>
        </Pressable>
      )}
      {status ?? last ? <Text style={s.body} accessibilityLiveRegion="polite">{status ?? last}</Text> : null}
      </Rise>
      {waitingNow > 0 && <Text style={s.hint}>{t('sync_waits', { what: countWords([['place', mapPending()], ['moment', pending.events], ['record', recordsPending() + farmPending()], ['diary', diaryPending()], ['media', pending.media], ['tick', unsentTicks().length]]) })}</Text>}
    </ScrollView>
  )
}
