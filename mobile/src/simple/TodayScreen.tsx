// Today, Simple mode. With no farm yet: the language, the farm's name, and three ways in (start here, open a backup,
// or use the farm on a computer). With a farm: this month's money, what is owed, the harvest, and big buttons to add.
import { useState } from 'react'
import { Alert, ScrollView, Text, View } from 'react-native'
import { router } from 'expo-router'
import { LANGS, dayName, getLang, kg, money, monthName, setLang, useT } from '../i18n/index.ts'
import { farmDb, hasFarm, paired, setMode, startFarm } from '../farm/phone'
import { dayString, getSetting } from '../db'
import { CURRENCIES } from '../lib/currency.ts'
import { farmCurrency, setCurrency } from './currency'
import { meta } from '../farm/store.ts'
import { unsentRows } from '../farm/both.ts'
import { useSyncStatus } from '../lib/live'
import { TwoFarms } from './TwoFarms'
import { WhereFarm } from './WhereFarm'
import { OwnersOkCard } from '../screens/ApprovalsScreen'
import { Big, Button, Card, Chips, Input, Label, Title, farmChanged, useFarm, useFarmTick, useLook, useMonth } from './bits'
import { anythingKept, harvestTotals, moneyTotals, people, workTotals } from './data'
import { backupDue, autoOn, backupNow, foundAuto, lastBackup, makePassphrase, passphrase, pickBackup, restore } from './backup'
import { MoneyForm } from './MoneyScreen'
import { WorkForm } from './WorkScreen'
import { HarvestForm } from './HarvestScreen'
import { PlantForm } from './PlantsScreen'
import { PassphraseSheet, askPassphrase } from './Passphrase'

export function SimpleToday() {
  useFarmTick()
  return hasFarm() ? <Home /> : <Welcome />
}

function Welcome() {
  const { c } = useLook()
  const st = useSyncStatus()
  const t = useT()
  const [name, setName] = useState('')
  const [pass, setPass] = useState<string | null>(null)
  const [opening, setOpening] = useState(false)
  const [auto] = useState(foundAuto)
  const [cur, setCur] = useState(farmCurrency)
  const [abroad] = useState(() => farmCurrency() !== 'INR' || !/^Asia\/(Kolkata|Calcutta)$/.test(Intl.DateTimeFormat().resolvedOptions().timeZone ?? ''))
  const start = () => {
    if (!name.trim()) { Alert.alert(t('say_farm_name')); return }
    try { startFarm(name.trim()); setCurrency(cur, false); setPass(makePassphrase()) } catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) }
  }
  const fromBackup = async (found?: Uint8Array) => {
    try {
      const b = found ?? await pickBackup()
      if (!b) return
      const p = await askPassphrase()
      if (!p) return
      setOpening(true)
      const r = await restore(b, p)
      Alert.alert(t('restored'), t('restored_hint', { farm: r.farm ?? '' }))
    } catch (e) {
      const m = String((e as Error).message)
      Alert.alert(t('not_restored'), m === 'WRONG_PASSPHRASE' ? t('wrong_passphrase') : m === 'NOT_BACKUP' ? t('not_a_backup') : m)
    } finally { setOpening(false) }
  }
  // A phone paired with a computer gets the farm from it at each sync. When the computer won't share (a worker's
  // phone, or an older computer), say so, instead of offering to start a second farm.
  const shared = paired() ? getSetting('farm_shared') : null
  if (shared === 'worker' || shared === 'old') {
    const w = shared === 'worker'
    return (
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 60 }}>
        <Card c={c} tint={c.wash}>
          <Title c={c}>{t(w ? 'worker_phone' : 'old_computer')}</Title>
          <Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{t(w ? 'worker_phone_hint' : 'old_computer_hint')}</Text>
          <Button c={c} label={t('sync_again')} onPress={() => router.navigate('/sync')} />
          <Button c={c} ghost label={t('use_advanced')} onPress={() => setMode('advanced')} />
        </Card>
      </ScrollView>
    )
  }
  // its farm is on the way (or was cut off before it came): not the moment to offer a new one
  if (paired() && !shared && (st.syncing || (st.error && !st.at))) return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 60 }}>
      <Card c={c} tint={c.wash}>
        <Title c={c}>{t(st.syncing ? 'getting_farm' : 'getting_failed')}</Title>
        {!st.syncing && <><Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{st.error}</Text>
          <Button c={c} label={t('sync_again')} onPress={() => router.navigate('/sync')} /></>}
      </Card>
    </ScrollView>
  )
  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 60 }} keyboardShouldPersistTaps="handled">
      <Card c={c}>
        <Title c={c}>{t('welcome')}</Title>
        <Text style={{ color: c.muted, fontSize: 16, lineHeight: 22 }}>{t('welcome_hint')}</Text>
        <Label c={c}>{t('language')}</Label>
        <Chips c={c} wrap items={LANGS.map((l) => [l.code, l.name] as [typeof l.code, string])} on={getLang()} set={setLang} />
      </Card>
      <Card c={c}>
        <Label c={c}>{t('farm_name')}</Label>
        <Input c={c} value={name} onChangeText={setName} placeholder={t('farm_name_placeholder')} returnKeyType="done" onSubmitEditing={() => { if (name.trim()) start() }} />
        {abroad && <><Label c={c}>{t('currency')}</Label><Chips c={c} wrap items={[...new Set([cur, ...CURRENCIES])].slice(0, 26).map((x) => [x, x] as [string, string])} on={cur} set={setCur} /></>}
        <Button c={c} label={t('start_farm')} onPress={start} />
        <Text style={{ color: c.muted, fontSize: 14 }}>{t('stays_on_phone')}</Text>
      </Card>
      {auto && (
        <Card c={c} tint={c.wash}>
          <Title c={c}>💾 {t('auto_found')}</Title>
          <Text style={{ color: c.ink }}>{t('auto_found_hint')}</Text>
          <Button c={c} label={opening ? t('working') : t('auto_open')} onPress={() => fromBackup(auto)} disabled={opening} />
        </Card>
      )}
      <Button c={c} ghost label={opening ? t('working') : t('open_backup')} onPress={() => fromBackup()} disabled={opening} />
      <Button c={c} ghost label={t('have_computer')} onPress={() => router.navigate('/sync')} />
      <PassphraseSheet pass={pass} onClose={() => { setPass(null); farmChanged() }} />
    </ScrollView>
  )
}

/** A farm on this phone that the computer takes nothing of (a worker's phone, or an older computer): say so, and how much
 *  is only here. The Sync page's "all sent" is about the rest. */
function NotShared() {
  const { c } = useLook()
  const t = useT()
  const shared = paired() ? getSetting('farm_shared') : null
  if (shared !== 'worker' && shared !== 'old') return null
  const n = unsentRows(farmDb())
  return (
    <Card c={c} tint={c.wash}>
      <Title c={c}>{t(shared === 'worker' ? 'worker_phone' : 'old_computer')}</Title>
      <Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{t(shared === 'worker' ? 'worker_phone_hint' : 'old_computer_hint')}</Text>
      {n > 0 && <Text style={{ color: c.warn, fontSize: 16, fontWeight: '700' }}>{t('only_here', { n })}</Text>}
    </Card>
  )
}

function Home() {
  const { c } = useLook()
  const t = useT()
  const [form, setForm] = useState<null | 'spent' | 'earned' | 'work' | 'harvest' | 'plant'>(null)
  const [busy, setBusy] = useState(false)
  const [pass, setPass] = useState<string | null>(null)
  const [m] = useMonth()
  const tot = useFarm(() => ({ money: moneyTotals(`${m}-01`, `${m}-31`), work: workTotals(`${m}-01`, `${m}-31`), harvest: harvestTotals(`${m}-01`, `${m}-31`) }), [m])
  const owed = useFarm(people, []).filter((p) => p.owed > 0)
  const farm = meta(farmDb(), 'farm_name')
  const backup = async () => {
    setBusy(true)
    try { await backupNow() } catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) } finally { setBusy(false); farmChanged() }
  }
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 60 }}>
      <Text style={{ color: c.muted, fontSize: 15 }}>{farm} · {monthName(m)}</Text>
      {/* a computer with another farm: nothing is shared until the owner chooses */}
      <TwoFarms />
      <NotShared />
      {/* first, while the place is missing: weather, rain and advice all start from it (beta feedback) */}
      <WhereFarm />
      <OwnersOkCard />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10 }}>
        {([['spent', `− ${t('spent')}`], ['earned', `+ ${t('earned')}`], ['work', `+ ${t('work_day')}`], ['harvest', `+ ${t('harvest')}`]] as const).map(([k, l]) => (
          <View key={k} style={{ width: '48%', flexGrow: 1 }}><Button c={c} label={l} onPress={() => setForm(k)} /></View>
        ))}
        <View style={{ width: '48%', flexGrow: 1 }}><Button c={c} ghost label={`🌱 ${t('plant_add')}`} onPress={() => setForm('plant')} /></View>
        <View style={{ width: '48%', flexGrow: 1 }}><Button c={c} ghost label={`✎ ${t('write_diary')}`} onPress={() => router.navigate('/journal')} /></View>
      </View>
      <Card c={c}>
        <Title c={c}>{t('this_month')}</Title>
        <View style={{ flexDirection: 'row', gap: 12, flexWrap: 'wrap' }}>
          <Big c={c} label={t('money_in')} value={money(tot.money.sold)} tone="good" />
          <Big c={c} label={t('money_out')} value={money(tot.money.spent)} tone="bad" />
          <Big c={c} label={t('money_left')} value={money(tot.money.net, true)} tone={tot.money.net >= 0 ? 'good' : 'bad'} />
        </View>
        <View style={{ flexDirection: 'row', gap: 12 }}>
          <Big c={c} label={t('picked')} value={kg(tot.harvest.kg)} />
          <Big c={c} label={t('days_worked')} value={String(tot.work.days)} />
        </View>
      </Card>
      {owed.length > 0 && (
        <Card c={c}>
          <Title c={c}>{t('to_pay')}</Title>
          {owed.map((p) => (
            <View key={p.uid} style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
              <Text style={{ color: c.ink, fontSize: 16 }}>{p.name}</Text>
              <Text style={{ color: c.warn, fontSize: 16, fontWeight: '700' }}>{money(p.owed)}</Text>
            </View>
          ))}
          <Button c={c} ghost label={t('open_work')} onPress={() => router.navigate('/work')} />
        </Card>
      )}
      {/* a farm that came from a computer has no passphrase yet, so nothing would ever be backed up */}
      {!passphrase() && autoOn() && (
        <Card c={c} tint={c.wash}>
          <Title c={c}>💾 {t('backup_first')}</Title>
          <Text style={{ color: c.ink }}>{t('backup_first_hint')}</Text>
          <Button c={c} label={t('backup_make')} onPress={() => setPass(makePassphrase())} />
        </Card>
      )}
      <PassphraseSheet pass={pass} onClose={() => { setPass(null); farmChanged() }} />
      {!!passphrase() && backupDue() && anythingKept() && (
        <Card c={c} tint={c.wash}>
          <Title c={c}>💾 {t('backup_due')}</Title>
          <Text style={{ color: c.ink }}>{lastBackup() ? t('backup_last', { day: dayName(dayString(new Date(lastBackup()!))) }) : t('backup_never')}</Text>
          <Button c={c} label={busy ? t('working') : t('backup_now')} onPress={backup} disabled={busy} />
        </Card>
      )}
      <MoneyForm kind={form === 'spent' ? 'expense' : form === 'earned' ? 'sale' : null} onClose={() => setForm(null)} />
      <WorkForm open={form === 'work'} onClose={() => setForm(null)} />
      <HarvestForm open={form === 'harvest'} onClose={() => setForm(null)} />
      <PlantForm open={form === 'plant'} onClose={() => setForm(null)} />
    </ScrollView>
  )
}
