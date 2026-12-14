// "This phone has its own farm": on Lite's Today when a sync found the computer keeps another farm (sync.ts holds the
// Lite sync until one of these is chosen), and in Settings once "keep apart" was chosen. Beta feedback, 14 Dec.
import { useState } from 'react'
import { Alert, Text } from 'react-native'
import { getSetting } from '../db'
import { farmSize } from '../farm/both.ts'
import { farmDb } from '../farm/phone'
import { meta } from '../farm/store'
import { pairing, runSync } from '../lib/live'
import { useT } from '../i18n/index.ts'
import { Button, Card, Title, useFarmTick, useLook } from './bits'
import { addMine, askedFarm, chooseAgain, keepApart, takeTheirs } from './farmChoice'

export function TwoFarms({ settings }: { settings?: boolean }) {
  const { c } = useLook()
  const t = useT()
  useFarmTick()
  const [busy, setBusy] = useState(false)
  const theirs = askedFarm()
  const state = getSetting('farm_shared')
  if (!theirs || !pairing() || (settings ? state !== 'apart' : state !== 'ask')) return null
  const mine = meta(farmDb(), 'farm_name') ?? ''
  const sync = async (then?: string) => {
    const p = pairing()
    if (!p) return
    setBusy(true)
    try {
      await runSync(p.base, p.code, () => {})
      if (then) Alert.alert(t('two_done'), then)
    } catch (e) {
      Alert.alert(t('not_synced'), String((e as Error).message))
    } finally { setBusy(false) }
  }
  if (settings) {
    return (
      <Card c={c}>
        <Title c={c}>🌾 {t('two_farms')}</Title>
        <Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{t('two_apart', { mine, theirs })}</Text>
        <Button c={c} ghost label={busy ? t('working') : t('two_again')} disabled={busy} onPress={() => { chooseAgain(); void sync() }} />
      </Card>
    )
  }
  const n = farmSize(farmDb())
  const theirsNow = () => Alert.alert(t('two_theirs_q', { theirs }), t('two_theirs_hint', { mine }), [
    { text: t('cancel'), style: 'cancel' },
    { text: t('two_theirs'), onPress: () => { const kept = takeTheirs(); void sync(t('two_theirs_done', { theirs, file: kept })) } },
  ])
  const mineIn = () => Alert.alert(t('two_mine_q', { mine, theirs }), t('two_mine_hint'), [
    { text: t('cancel'), style: 'cancel' },
    { text: t('two_mine'), style: 'destructive', onPress: () => { addMine(); void sync(t('two_mine_done', { theirs })) } },
  ])
  return (
    <Card c={c} tint={c.wash}>
      <Title c={c}>🌾 {t('two_farms')}</Title>
      <Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>
        {t('two_farms_hint', { mine, theirs, money: n.money, work: n.work, harvests: n.harvests, plants: n.plants })}
      </Text>
      <Button c={c} label={busy ? t('working') : t('two_theirs')} disabled={busy} onPress={theirsNow} />
      <Button c={c} ghost label={t('two_mine')} disabled={busy} onPress={mineIn} />
      <Button c={c} ghost label={t('two_apart_btn')} disabled={busy} onPress={keepApart} />
    </Card>
  )
}
