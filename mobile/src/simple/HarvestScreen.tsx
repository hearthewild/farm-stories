// Harvest and sales, Simple mode: what was picked, by crop, and — when some was sold — what it fetched, which goes into
// Money as a sale. The same harvest lots (H2026-001…) the computer keeps.
import { ExcelButton } from './ExcelButton'
import { useState } from 'react'
import { Alert, Modal, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { today } from '../ui/formBits'
import { dayName, kg, money, useT } from '../i18n/index.ts'
import { Big, Button, Card, Chips, DayPick, Input, Label, Line, MonthPick, monthSpan, cash, num, Title, useFarm, useFarmTick, useLook, useRows, ListPage, YearMonths, SheetScroll, askLeave } from './bits'
import { addHarvest, crops, dropLot, harvestTotals, lots, moneyTotals } from './data'
import { parseSpoken } from './parse'
import { VoiceButton } from './Voice'

export function HarvestScreen() {
  const { c } = useLook()
  const t = useT()
  useFarmTick()
  const [month, setMonth] = useState('all')
  const [form, setForm] = useState(false)
  const [first, last] = monthSpan(month)
  const h = useFarm(() => harvestTotals(first, last), [first, last])
  const sold = useFarm(() => moneyTotals(first, last).sold, [first, last])
  const [ls, more] = useRows((most) => lots(first, last, most), month)
  return (
    <>
    <ListPage c={c} rows={ls} more={more} top={<>
      <MonthPick c={c} month={month} set={setMonth} />
      <ExcelButton period={month} />
      <Card c={c}>
        <View style={{ flexDirection: 'row', gap: 12 }}>
          <Big c={c} label={t('picked')} value={kg(h.kg)} />
          <Big c={c} label={t('money_in')} value={money(sold)} tone="good" />
        </View>
        {h.by_crop.map((x) => (
          <View key={x.crop} style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Text style={{ color: c.ink, fontSize: 15 }}>{x.crop}</Text>
            <Text style={{ color: c.ink, fontSize: 15, fontWeight: '700' }}>{kg(x.kg)}</Text>
          </View>
        ))}
      </Card>
      {month.length === 4 && <YearMonths c={c} year={month} pick={setMonth} say={(a, b) => {
        const got = harvestTotals(a, b).kg, earned = moneyTotals(a, b).sold
        return got || earned ? { right: kg(got), sub: earned ? `${t('money_in')} ${money(earned)}` : undefined } : null
      }} />}
      <Button c={c} label={`+ ${t('harvest')}`} onPress={() => setForm(true)} />
      </>}
      head={<>
        <Title c={c}>{t('harvests')}</Title>
        {ls.length === 0 && <Text style={{ color: c.muted }}>{t('nothing_yet')}</Text>}
      </>}
      row={(l) => (
          <Line c={c} title={`${l.crop}${l.fate === 'sold' ? ' · ' + t('sold') : ''}`} sub={`${dayName(l.day)}${l.code ? ' · ' + l.code : ''}`}
            right={l.kg != null ? kg(l.kg) : undefined}
            onPress={() => Alert.alert(t('remove_q'), `${l.crop} ${l.kg != null ? kg(l.kg) : ''}\n${t('sale_stays')}`, [
              { text: t('cancel'), style: 'cancel' }, { text: t('remove'), style: 'destructive', onPress: () => dropLot(l.uid) }])} />
      )} />
      <HarvestForm open={form} onClose={() => setForm(false)} />
    </>
  )
}

export function HarvestForm({ open, onClose }: { open: boolean; onClose: () => void }) {
  return open ? <HarvestFormBody onClose={onClose} /> : null
}

function HarvestFormBody({ onClose }: { onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  const known = crops()
  const [crop, setCrop] = useState(known[0] ?? '')
  const [w, setW] = useState('')
  const [sold, setSold] = useState(false)
  const [price, setPrice] = useState('')
  const [buyer, setBuyer] = useState('')
  const [day, setDay] = useState(today())
  const heard = (text: string) => {
    const h = parseSpoken(text, { crops: known })
    if (h.crop) setCrop(h.crop)
    if (h.kg) setW(String(h.kg))
    if (h.sale) setSold(true)
    if (h.amount && (h.sale || h.kg)) { setPrice(String(h.amount)); setSold(true) }
  }
  const leave = () => askLeave(!!(crop.trim() !== (known[0] ?? '') || w.trim() || price.trim() || buyer.trim()), onClose)
  const save = (anyway = false) => {
    const k = num(w), p = cash(price)
    if (!crop.trim()) { Alert.alert(t('say_crop')); return }
    if (!k || k <= 0) { Alert.alert(t('say_kg')); return }
    if (sold && price.trim() && p == null) { Alert.alert(t('say_amount')); return }
    if (sold && !p && !anyway) { Alert.alert(t('sold_no_price'), undefined, [{ text: t('cancel'), style: 'cancel' }, { text: t('save_anyway'), onPress: () => save(true) }]); return }
    try { addHarvest({ day, crop: crop.trim(), kg: k, sold, soldFor: sold && p ? p : null, buyer: buyer.trim() }); onClose() }
    catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) }
  }
  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={leave}>
      <SafeAreaView style={{ flex: 1, backgroundColor: c.paper }} edges={['top', 'bottom']}>
        <SheetScroll foot={<>
            <View style={{ flex: 1 }}><Button c={c} ghost label={t('cancel')} onPress={leave} /></View>
            <View style={{ flex: 1 }}><Button c={c} label={t('save')} onPress={() => save()} /></View>
        </>}>
          <Title c={c}>{t('add_harvest')}</Title>
          <VoiceButton c={c} onHeard={heard} />
          <Label c={c}>{t('crop')}</Label>
          {known.length > 0 && <Chips c={c} wrap items={known.map((x) => [x, x] as [string, string])} on={crop} set={setCrop} />}
          <Input c={c} value={crop} onChangeText={setCrop} placeholder={t('crop_placeholder')} />
          <Label c={c}>{t('how_many_kg')}</Label>
          <Input c={c} big value={w} onChangeText={setW} keyboardType="decimal-pad" placeholder="0 kg" />
          <Chips c={c} items={[['kept', t('kept')], ['sold', t('sold_some')]]} on={sold ? 'sold' : 'kept'} set={(v) => setSold(v === 'sold')} />
          {sold && <>
            <Label c={c}>{t('sold_for')}</Label>
            <Input c={c} big value={price} onChangeText={setPrice} keyboardType="decimal-pad" placeholder={money(0)} />
            <Label c={c}>{t('buyer')}</Label>
            <Input c={c} value={buyer} onChangeText={setBuyer} placeholder={t('optional')} />
          </>}
          <Label c={c}>{t('day')}</Label>
          <DayPick c={c} day={day} set={setDay} />
        </SheetScroll>
      </SafeAreaView>
    </Modal>
  )
}
