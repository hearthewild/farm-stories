// Money, Simple mode: what came in and went out this month, by kind, and a quick form to add a line (typed, or said).
// Work days with a pay are in here as Labour, as on the computer; they are changed on the Work page.
import { useState } from 'react'
import { Alert, Modal, ScrollView, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { today } from '../ui/formBits'
import { dayName, money, moneyOf, useT } from '../i18n/index.ts'
import { ExcelButton } from './ExcelButton'
import { catName, lineName } from '../i18n/names'
import { EXPENSE_CATEGORIES, SALE_CATEGORIES } from '../farm/records.ts'
import { Big, Button, Card, Chips, DayPick, Input, Label, Line, MonthPick, monthSpan, cash, Title, useFarmTick, useLook, YearMonths, SheetScroll, askLeave } from './bits'
import { addMoney, dropMoney, moneyLines, totals } from './data'
import { parseSpoken } from './parse'
import { VoiceButton } from './Voice'

const COMMON = ['Seeds and plants', 'Manure and compost', 'Labour', 'Fuel and power', 'Transport', 'Organic sprays', 'Fertiliser',
  'Tools and equipment', 'Repairs and servicing', 'Water and irrigation', 'Animal feed', 'Other']

// a line another register makes is changed there: the next save there would undo a change here
const FROM = { work: ['from_work', 'from_work_hint'], assets: ['from_assets', 'from_register_hint'], animals: ['from_animals', 'from_register_hint'] } as const

export function MoneyScreen() {
  const { c } = useLook()
  const t = useT()
  useFarmTick()
  const [month, setMonth] = useState(today().slice(0, 7))
  const [adding, setAdding] = useState<null | 'expense' | 'sale'>(null)
  const [first, last] = monthSpan(month)
  const tot = totals(first, last).money
  const lines = moneyLines(first, last)
  const from = (made: keyof typeof FROM) => Alert.alert(t(FROM[made][0]), t(FROM[made][1]))
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 60 }}>
      <MonthPick c={c} month={month} set={setMonth} />
      <ExcelButton period={month} />
      <Card c={c}>
        <View style={{ flexDirection: 'row', gap: 12, flexWrap: 'wrap' }}>
          <Big c={c} label={t('money_in')} value={money(tot.sold)} tone="good" />
          <Big c={c} label={t('money_out')} value={money(tot.spent)} tone="bad" />
          <Big c={c} label={t('money_left')} value={money(tot.net, true)} tone={tot.net >= 0 ? 'good' : 'bad'} />
        </View>
      </Card>
      <View style={{ flexDirection: 'row', gap: 10 }}>
        <View style={{ flex: 1 }}><Button c={c} label={`− ${t('spent')}`} onPress={() => setAdding('expense')} /></View>
        <View style={{ flex: 1 }}><Button c={c} label={`+ ${t('earned')}`} onPress={() => setAdding('sale')} /></View>
      </View>
      {month.length === 4 && <YearMonths c={c} year={month} pick={setMonth} say={(a, b) => {
        const m = totals(a, b).money
        return m.sold || m.spent ? { right: money(m.net, true), sub: `${t('money_in')} ${money(m.sold)} · ${t('money_out')} ${money(m.spent)}` } : null
      }} />}
      {tot.by_category.length > 0 && (
        <Card c={c}>
          <Title c={c}>{t('where_it_went')}</Title>
          {tot.by_category.map((x) => (
            <View key={x.category} style={{ gap: 4 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                <Text style={{ color: c.ink, fontSize: 15 }}>{catName(x.category)}</Text>
                <Text style={{ color: c.ink, fontSize: 15, fontWeight: '700' }}>{money(x.amount)}</Text>
              </View>
              <View style={{ height: 6, borderRadius: 3, backgroundColor: c.wash }}>
                <View style={{ height: 6, borderRadius: 3, backgroundColor: c.brand, width: `${Math.max(2, (100 * x.amount) / (tot.spent || 1))}%` }} />
              </View>
            </View>
          ))}
        </Card>
      )}
      <Card c={c}>
        <Title c={c}>{t('all_lines')}</Title>
        {lines.length === 0 && <Text style={{ color: c.muted }}>{t('nothing_yet')}</Text>}
        {lines.map((l) => (
          <Line key={l.uid} c={c} title={lineName(l)}
            sub={`${dayName(l.day)} · ${catName(l.category ?? 'Other')}${l.supplier ? ' · ' + l.supplier : ''}`}
            right={moneyOf(l.kind === 'sale' ? l.amount : -l.amount, l.currency, l.kind === 'sale')} rightTone={l.kind === 'sale' ? 'good' : undefined}
            onPress={l.made ? () => from(l.made!) : () => Alert.alert(t('remove_q'), `${lineName(l)} · ${moneyOf(l.amount, l.currency)}`, [
              { text: t('cancel'), style: 'cancel' }, { text: t('remove'), style: 'destructive', onPress: () => dropMoney(l.uid) }])} />
        ))}
      </Card>
      <MoneyForm kind={adding} onClose={() => setAdding(null)} />
    </ScrollView>
  )
}

export function MoneyForm({ kind, onClose }: { kind: null | 'expense' | 'sale'; onClose: () => void }) {
  return kind ? <MoneyFormBody kind={kind} onClose={onClose} /> : null
}

function MoneyFormBody({ kind, onClose }: { kind: 'expense' | 'sale'; onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  const [sale, setSale] = useState(kind === 'sale')
  const [day, setDay] = useState(today())
  const [amount, setAmount] = useState('')
  const [cat, setCat] = useState<string | null>(null)
  const [what, setWhat] = useState('')
  const [who, setWho] = useState('')
  const [said, setSaid] = useState('')
  const leave = () => askLeave(!!(amount.trim() || what.trim() || who.trim()), onClose)
  const cats = sale ? SALE_CATEGORIES : COMMON.filter((x) => EXPENSE_CATEGORIES.includes(x))
  const heard = (text: string) => {
    const h = parseSpoken(text)
    if (h.amount) setAmount(String(h.amount))
    const selling = sale || !!h.sale
    if (h.sale && !sale) { setSale(true); setCat(null) }
    if (h.category && !selling) setCat(h.category)
    setWhat((w) => (!w.trim() || w === said ? text : w))     // typed words are never replaced by spoken ones
    setSaid(text)
  }
  const save = () => {
    const a = cash(amount)
    if (!a || a <= 0) { Alert.alert(t('say_amount')); return }
    try {
      addMoney({ day, sale, amount: a, category: cat ?? (sale ? 'Other produce' : 'Other'), what: what.trim(), who: who.trim() })
      onClose()
    } catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) }
  }
  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={leave}>
      <SafeAreaView style={{ flex: 1, backgroundColor: c.paper }} edges={['top', 'bottom']}>
        <SheetScroll foot={<>
            <View style={{ flex: 1 }}><Button c={c} ghost label={t('cancel')} onPress={leave} /></View>
            <View style={{ flex: 1 }}><Button c={c} label={t('save')} onPress={save} /></View>
        </>}>
          <Title c={c}>{sale ? t('add_earned') : t('add_spent')}</Title>
          <Chips c={c} items={[['expense', t('spent')], ['sale', t('earned')]]} on={sale ? 'sale' : 'expense'} set={(v) => { setSale(v === 'sale'); setCat(null) }} />
          <VoiceButton c={c} onHeard={heard} />
          <Label c={c}>{t('how_much')}</Label>
          <Input c={c} big value={amount} onChangeText={setAmount} keyboardType="decimal-pad" placeholder={money(0)} accessibilityLabel={t('how_much')} />
          <Label c={c}>{t('for_what')}</Label>
          <Chips c={c} wrap items={cats.map((x) => [x, catName(x)] as [string, string])} on={cat} set={setCat} />
          <Input c={c} value={what} onChangeText={setWhat} placeholder={t('what_placeholder')} accessibilityLabel={t('for_what')} />
          <Label c={c}>{sale ? t('buyer') : t('shop')}</Label>
          <Input c={c} value={who} onChangeText={setWho} placeholder={t('optional')} />
          <Label c={c}>{t('day')}</Label>
          <DayPick c={c} day={day} set={setDay} />
        </SheetScroll>
      </SafeAreaView>
    </Modal>
  )
}
