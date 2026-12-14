// Sync: send what the phone holds to the computer over home Wi-Fi, and bring back the farm map and plant list.
import { useCallback, useMemo, useState } from 'react'
import { Alert, Keyboard, Pressable, ScrollView, Text, TextInput } from 'react-native'
import { router, useFocusEffect } from 'expo-router'
import { useT } from '../i18n/index.ts'
import { usePalette } from '../theme'
import { diaryPending, recordsPending, getSetting, mapPending, pendingCount, setSetting } from '../db'
import { runSync } from '../lib/live'
import { syncedWhere } from '../sync'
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
  const [status, setStatus] = useState(getSetting('last_sync') ?? '')
  const [pending, setPending] = useState(pendingCount())
  const waitingNow = pending.events + pending.media + diaryPending() + mapPending() + recordsPending()
  useFocusEffect(useCallback(() => setPending(pendingCount()), []))

  const run = async () => {
    Keyboard.dismiss()   // the keyboard covered the progress and the result
    if (!address.trim() || !code.trim()) return Alert.alert('Enter the computer address and pairing code shown on the computer.')
    setSetting('laptop_address', address.trim())
    setSetting('pairing_code', code.trim())
    setBusy(true)
    setDone(false)
    try {
      const r = await runSync(address, code.trim(), setStatus)
      const msg = `Synced with ${r.farm} on ${syncedWhere(address)} at ${new Date().toLocaleTimeString()}: ${r.sent} records, ${r.media} photos/videos, ${r.diary} journal entries, ${r.records} harvests, work days and money, and ${r.mapped} map changes sent. ${r.plants} plants and places on this phone.${r.refused.length ? ` Not taken: ${r.refused.join('; ')}` : ''}`
      setStatus(msg)
      setSetting('last_sync', msg)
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
      <Hero eyebrow="Phone ⇄ your farm" title={waitingNow ? `${waitingNow} ${waitingNow === 1 ? 'thing is' : 'things are'} waiting to go to the computer.` : 'Everything on this phone is on the computer.'}>
        <Text style={{ color: 'rgba(244,239,226,0.8)', fontSize: 15, lineHeight: 21 }}>
          Use the address and pairing code from Settings › Your farm on your computer, or your own server&apos;s address. Nothing goes anywhere else.
        </Text>
      </Hero>
      <Rise i={1} style={[s.card, { gap: 8 }]}>
      <Text style={s.label}>Computer address</Text>
      <TextInput style={s.input} value={address} returnKeyType="next" onChangeText={setAddress} onEndEditing={() => { if (address.trim()) setSetting('laptop_address', address.trim()) }} autoCapitalize="none"
        autoCorrect={false} keyboardType="url" placeholder="http://192.168.1.20:8787" />
      <Text style={s.label}>Pairing code</Text>
      <TextInput style={s.input} value={code} onChangeText={setCode} onEndEditing={() => { if (code.trim()) setSetting('pairing_code', code.trim()) }} autoCapitalize="none"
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
          <Text style={s.saveText}>{busy ? 'Syncing…' : 'Sync now'}</Text>
        </Pressable>
      )}
      {status ? <Text style={s.body} accessibilityLiveRegion="polite">{status}</Text> : null}
      </Rise>
      <Text style={s.hint}>Waiting on this phone: {pending.events} records, {pending.media} photos/videos, {diaryPending()} journal changes and photos, {mapPending()} map changes, {recordsPending()} harvests, work days and money.</Text>
    </ScrollView>
  )
}
