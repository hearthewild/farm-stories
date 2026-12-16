// Settings for Simple mode and the farm on the phone: the language, Simple or Advanced, backups (make, open, the
// passphrase), the PGS-India record, and the computer this phone shares the farm with.
import { useState } from 'react'
import { Alert, Platform, Text, View } from 'react-native'
import { router } from 'expo-router'
import { LANGS, dayName, getLang, setLang, useT } from '../i18n/index.ts'
import { hasFarm, mode, paired, setMode, type Mode } from '../farm/phone'
import { dayString, getSetting, setSetting } from '../db'
import { CURRENCIES } from '../lib/currency.ts'
import { farmCurrency, setCurrency } from './currency'
import { Button, Card, Chips, Label, Title, farmChanged, useFarmTick, useLook } from './bits'
import { autoBackup, autoOn, backupFolder, backupNow, canPickFolder, forgetFolder, keptBackups, lastAuto, lastBackup, makePassphrase, passphrase, pickBackup, pickFolder, restore, setAuto } from './backup'
import { TwoFarms } from './TwoFarms'
import { WhereFarm } from './WhereFarm'
import { askPassphrase, PassphraseAsk, PassphraseSheet } from './Passphrase'
import { sharePgs } from './pgs'
import { today } from '../ui/formBits'
import { setLength, useLength } from '../ui/useLength'

const dayOf = (at: string) => (at ? dayName(dayString(new Date(at))) : '')     // the day here, not in London

export function SimpleSettings() {
  const { c } = useLook()
  const t = useT()
  useFarmTick()
  const { unit } = useLength()
  const [m, setM] = useState<Mode>(mode())
  const [busy, setBusy] = useState<string | null>(null)
  const [show, setShow] = useState<string | null>(null)
  const pick = (v: Mode) => {
    const r = setMode(v)
    if (!r.ok) {
      Alert.alert(t('advanced_needs_computer'), t('advanced_needs_computer_hint'), [
        { text: t('cancel'), style: 'cancel' }, { text: t('pair_computer'), onPress: () => router.navigate('/sync') }])
      return
    }
    setM(v)
  }
  const run = async (what: string, fn: () => Promise<unknown>) => {
    setBusy(what)
    try { await fn() } catch (e) {
      const msg = String((e as Error).message)
      Alert.alert(t('not_done'), msg === 'WRONG_PASSPHRASE' ? t('wrong_passphrase') : msg === 'NOT_BACKUP' ? t('not_a_backup') : msg)
    } finally { setBusy(null); farmChanged() }
  }
  const openBackup = (kept?: () => Uint8Array) => run('restore', async () => {
    const b = kept ? kept() : await pickBackup()
    if (!b) return
    const p = await askPassphrase()
    if (!p) return
    const go = () => run('restore', async () => { const r = await restore(b, p); Alert.alert(t('restored'), t('restored_hint', { farm: r.farm ?? '' })) })
    if (hasFarm()) Alert.alert(t('restore_q'), t('restore_replace'), [{ text: t('cancel'), style: 'cancel' }, { text: t('restore'), style: 'destructive', onPress: go }])
    else await go()
  })
  const kept = keptBackups()         // an earlier farm's, never written over
  const stopComputer = () => Alert.alert(t('stop_computer_q'), t('stop_computer_hint'), [
    { text: t('cancel'), style: 'cancel' },
    { text: t('stop_computer'), style: 'destructive', onPress: () => {
      setSetting('laptop_address', ''); setSetting('pairing_code', ''); setSetting('farm_home', 'phone'); setMode('simple')
      setM('simple'); farmChanged()
    } }])
  return (
    <>
      <Card c={c}>
        <Title c={c}>🗣️ {t('language')}</Title>
        <Chips c={c} wrap items={LANGS.map((l) => [l.code, l.name] as [typeof l.code, string])} on={getLang()} set={setLang} />
      </Card>
      <Card c={c}>
        <Title c={c}>📏 {t('units_length')}</Title>
        <Chips c={c} items={[['m', t('units_m')], ['ft', t('units_ft')]]} on={unit} set={setLength} />
      </Card>
      {m === 'simple' && hasFarm() && !paired() && (
        <Card c={c}>
          <Title c={c}>💰 {t('currency')}</Title>
          <Chips c={c} wrap items={[...new Set([farmCurrency(), ...CURRENCIES])].map((x) => [x, x] as [string, string])} on={farmCurrency()}
            set={(x) => { if (x !== farmCurrency()) Alert.alert(t('currency_q', { cur: x }), t('currency_hint'), [{ text: t('cancel'), style: 'cancel' }, { text: t('change_it'), onPress: () => { setCurrency(x, true); farmChanged() } }]) }} />
        </Card>
      )}
      <Card c={c}>
        <Title c={c}>🧭 {t('mode')}</Title>
        <Chips c={c} items={[['simple', t('mode_simple')], ['advanced', t('mode_advanced')]]} on={m} set={pick} />
        <Text style={{ color: c.muted }}>{m === 'simple' ? t('mode_simple_hint') : t('mode_advanced_hint')}</Text>
      </Card>
      {(hasFarm() || m === 'advanced') && <WhereFarm settings advanced={m === 'advanced'} />}
      {m === 'simple' && <TwoFarms settings />}
      {hasFarm() && (
        <Card c={c}>
          <Title c={c}>💾 {t('backups')}</Title>
          <Label c={c}>{t('auto_backup')}</Label>
          <Chips c={c} items={[['on', t('on')], ['off', t('off')]]} on={autoOn() ? 'on' : 'off'}
            set={(v) => { setAuto(v === 'on'); if (v === 'on' && !passphrase()) setShow(makePassphrase()); farmChanged(); if (v === 'on') run('auto', () => autoBackup(true)) }} />
          <Text style={{ color: c.muted }}>{autoOn() ? t(Platform.OS === 'ios' ? 'auto_hint_ios' : 'auto_hint_android') : t('auto_off_hint')}</Text>
          {autoOn() && <Text style={{ color: c.ink }}>{lastAuto() ? t('auto_last', { day: dayOf(lastAuto()!) }) : t('auto_soon')}</Text>}
          {autoOn() && getSetting('auto_backup_error') ? <Text style={{ color: c.warn }}>{t('auto_failed')} {getSetting('auto_backup_error')}</Text> : null}
          {canPickFolder && (
            <>
              <Label c={c}>{t('folder_backup')}</Label>
              <Text style={{ color: c.muted }}>{backupFolder() ? t('folder_on', { day: dayOf(getSetting('last_folder_backup') ?? '') }) : t('folder_hint')}</Text>
              {backupFolder()
                ? <Button c={c} ghost label={t('folder_stop')} onPress={() => { forgetFolder(); farmChanged() }} />
                : <Button c={c} ghost label={busy === 'folder' ? t('working') : t('folder_pick')} disabled={!!busy} onPress={() => run('folder', () => pickFolder())} />}
            </>
          )}
          <Label c={c}>{t('backup_send')}</Label>
          <Text style={{ color: c.muted }}>{lastBackup() ? t('backup_last', { day: dayOf(lastBackup()!) }) : t('backup_never')}</Text>
          <Button c={c} label={busy === 'backup' ? t('working') : t('backup_now_photos')} disabled={!!busy} onPress={() => { if (!passphrase()) return setShow(makePassphrase()); run('backup', () => backupNow()) }} />
          <Text style={{ color: c.muted, fontSize: 13 }}>{t('backup_where')}</Text>
          <Button c={c} ghost label={t('show_passphrase')} onPress={() => setShow(passphrase() ?? makePassphrase())} />
        </Card>
      )}
      {kept.length > 0 && (
        <Card c={c}>
          <Title c={c}>💾 {t('kept_backup')}</Title>
          <Text style={{ color: c.muted }}>{t('kept_backup_hint')}</Text>
          {kept.map((k) => <Button key={k.name} c={c} ghost label={busy === 'restore' ? t('working') : `${t('auto_open')}${k.at ? ` · ${dayOf(k.at)}` : ''}`} disabled={!!busy} onPress={() => openBackup(k.read)} />)}
        </Card>
      )}
      <Card c={c}>
        <Button c={c} ghost label={busy === 'restore' ? t('working') : t('open_backup')} disabled={!!busy} onPress={() => openBackup()} />
        {hasFarm() && farmCurrency() === 'INR' && <Button c={c} ghost label={busy === 'pgs' ? t('working') : t('pgs_make', { year: today().slice(0, 4) })} disabled={!!busy}
          onPress={() => run('pgs', () => sharePgs(today().slice(0, 4)))} />}
      </Card>
      <Card c={c}>
        <Title c={c}>💻 {t('computer')}</Title>
        <Label c={c}>{paired() ? t('computer_paired', { where: getSetting('laptop_address') ?? '' }) : t('computer_none')}</Label>
        <Text style={{ color: c.muted }}>{paired() ? t('computer_paired_hint') : t('computer_none_hint')}</Text>
        {paired() ? <Button c={c} ghost danger label={t('stop_computer')} onPress={stopComputer} />
          : <Button c={c} ghost label={t('pair_computer')} onPress={() => router.navigate('/sync')} />}
      </Card>
      <PassphraseSheet pass={show} onClose={() => setShow(null)} />
      <PassphraseAsk />
      <View />
    </>
  )
}
