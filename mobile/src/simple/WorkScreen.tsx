// Work and wages, Simple mode: the people who work, what each is owed, a tap to pay them, and the days worked. A day's
// pay is their day wage × the days unless typed, the wage agreed on that day (a late entry pays right), as on the computer.
import { ExcelButton } from './ExcelButton'
import { useState } from 'react'
import { Alert, Modal, ScrollView, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { today } from '../ui/formBits'
import { dayName, money, useT } from '../i18n/index.ts'
import { taskName } from '../i18n/names'
import { WORK_TASKS } from '../farm/records.ts'
import { Big, Button, Card, Chips, DayPick, Input, Label, Line, MonthPick, monthSpan, cash, num, Title, useFarmTick, useLook, YearMonths, SheetScroll, askLeave } from './bits'
import { addPerson, addWork, dropWork, markPaid, payAll, people, setActive, setWage, totals, usualWage, workDays, type Person } from './data'
import { parseSpoken } from './parse'
import { VoiceButton } from './Voice'

export function WorkScreen() {
  const { c } = useLook()
  const t = useT()
  useFarmTick()
  const [month, setMonth] = useState(today().slice(0, 7))
  const [form, setForm] = useState(false)
  const [old, setOld] = useState(false)      // people who stopped: kept, and can come back
  const [newPerson, setNewPerson] = useState(false)
  const [person, setPerson] = useState<Person | null>(null)
  const ps = people()
  const gone = ps.filter((p) => !p.active && !p.owed)
  const owed = ps.reduce((a, p) => a + p.owed, 0)
  const [first, last] = monthSpan(month)
  const w = totals(first, last).work
  const days = workDays(first, last)
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 60 }}>
      <Card c={c}>
        <View style={{ flexDirection: 'row', gap: 12 }}>
          <Big c={c} label={t('owed_now')} value={money(owed)} tone={owed > 0 ? 'bad' : 'good'} />
          <Big c={c} label={t('people')} value={String(ps.filter((p) => p.active).length)} />
        </View>
      </Card>
      <View style={{ flexDirection: 'row', gap: 10 }}>
        <View style={{ flex: 2 }}><Button c={c} label={`+ ${t('work_day')}`} onPress={() => (ps.length ? setForm(true) : setNewPerson(true))} /></View>
        <View style={{ flex: 1 }}><Button c={c} ghost label={`+ ${t('person')}`} onPress={() => setNewPerson(true)} /></View>
      </View>
      <Card c={c}>
        <Title c={c}>{t('people')}</Title>
        {ps.length === 0 && <Text style={{ color: c.muted }}>{t('no_people')}</Text>}
        {ps.filter((p) => p.active || p.owed).map((p) => (
          <Line key={p.uid} c={c} title={p.name} onPress={() => setPerson(p)}
            sub={`${p.day_wage != null ? money(p.day_wage) + ' ' + t('per_day') : t('no_wage')}${p.last ? ' · ' + t('last_worked', { day: dayName(p.last) }) : ''}`}
            right={p.owed ? money(p.owed) : t('nothing_owed')} rightTone={p.owed ? 'bad' : 'good'} />
        ))}
        {gone.length > 0 && <Button c={c} ghost label={old ? t('hide_stopped') : t('show_stopped', { n: gone.length })} onPress={() => setOld(!old)} />}
        {old && gone.map((p) => <Line key={p.uid} c={c} title={p.name} onPress={() => setPerson(p)} sub={p.last ? t('last_worked', { day: dayName(p.last) }) : undefined} />)}
      </Card>
      <MonthPick c={c} month={month} set={setMonth} />
      <ExcelButton period={month} />
      {month.length === 4 && <YearMonths c={c} year={month} pick={setMonth} say={(a, b) => {
        const x = totals(a, b).work
        return x.days ? { right: money(x.pay), sub: `${t('days_worked')}: ${x.days}` } : null
      }} />}
      <Card c={c}>
        <View style={{ flexDirection: 'row', gap: 12 }}>
          <Big c={c} label={t('days_worked')} value={String(w.days)} />
          <Big c={c} label={t('wages')} value={money(w.pay)} />
        </View>
        {days.map((d) => (
          <Line key={d.uid} c={c} title={`${d.who} · ${d.task ? taskName(d.task) : t('farm_work')}`}
            sub={`${dayName(d.day)} · ${d.days === 1 ? t('full_day') : d.days === 0.5 ? t('half_day') : t('n_days', { n: d.days })} · ${d.paid ? t('paid') : t('not_paid')}`}
            right={d.wage != null ? money(d.wage) : undefined} rightTone={d.paid ? undefined : 'bad'}
            onPress={() => Alert.alert(`${d.who}, ${dayName(d.day)}`, d.wage != null ? money(d.wage) : '', [
              { text: d.paid ? t('mark_not_paid') : t('mark_paid'), onPress: () => markPaid(d.uid, !d.paid) },
              { text: t('remove'), style: 'destructive', onPress: () => dropWork(d.uid) },
              { text: t('cancel'), style: 'cancel' }])} />
        ))}
      </Card>
      <WorkForm open={form} onClose={() => setForm(false)} />
      <PersonForm open={newPerson} onClose={() => setNewPerson(false)} />
      <PersonSheet p={person} onClose={() => setPerson(null)} />
    </ScrollView>
  )
}

function Sheet({ open, onClose, children, foot }: { open: boolean; onClose: () => void; children: React.ReactNode; foot?: React.ReactNode }) {
  const { c } = useLook()
  return (
    <Modal visible={open} animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: c.paper }} edges={['top', 'bottom']}>
        <SheetScroll foot={foot}>{children}</SheetScroll>
      </SafeAreaView>
    </Modal>
  )
}

export function WorkForm({ open, onClose }: { open: boolean; onClose: () => void }) {
  return open ? <WorkFormBody onClose={onClose} /> : null
}

function WorkFormBody({ onClose }: { onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  const ps = people().filter((p) => p.active)
  const [who, setWho] = useState<string | null>(ps.length === 1 ? ps[0].uid : null)
  const [day, setDay] = useState(today())
  const [len, setLen] = useState<'1' | '0.5' | 'more'>('1')
  const [more, setMore] = useState('2')
  const [task, setTask] = useState<string | null>(null)
  const [pay, setPay] = useState('')
  const [paid, setPaid] = useState(true)
  const days = len === 'more' ? num(more) ?? 0 : Number(len)
  const wage = who ? usualWage(who, day) : null      // the wage agreed on the day chosen, not today's
  const usual = wage != null ? Math.round(wage * days * 100) / 100 : null
  const heard = (text: string) => {
    const h = parseSpoken(text, { people: ps })
    if (h.person) setWho(h.person)
    if (h.task) setTask(h.task)
    if (h.half) setLen('0.5')
    else if (h.days === 1 || h.days === 0.5) setLen(h.days === 1 ? '1' : '0.5')
    else if (h.days) { setLen('more'); setMore(String(h.days)) }
    if (h.amount) setPay(String(h.amount))
    if (h.unpaid) setPaid(false)
  }
  const leave = () => askLeave(!!(pay.trim() || task || len === 'more'), onClose)
  const save = (anyway = false) => {
    if (!who) { Alert.alert(t('who_worked')); return }
    if (!(days > 0)) { Alert.alert(t('how_long')); return }
    const typed = cash(pay)
    if (pay.trim() && typed == null) { Alert.alert(t('say_amount')); return }
    if (typed == null && usual == null && !anyway) { Alert.alert(t('pay_nothing'), undefined, [{ text: t('cancel'), style: 'cancel' }, { text: t('save_anyway'), onPress: () => save(true) }]); return }
    try {
      addWork({ day, worker: who, days, task, wage: typed, paid })
      onClose()
    } catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) }
  }
  return (
    <Sheet open onClose={leave} foot={<>
        <View style={{ flex: 1 }}><Button c={c} ghost label={t('cancel')} onPress={leave} /></View>
        <View style={{ flex: 1 }}><Button c={c} label={t('save')} onPress={() => save()} /></View>
    </>}>
      <Title c={c}>{t('add_work_day')}</Title>
      {ps.length === 0 && <Text style={{ color: c.warn }}>{t('no_people')}</Text>}
      <VoiceButton c={c} onHeard={heard} />
      <Label c={c}>{t('who_worked')}</Label>
      <Chips c={c} wrap items={ps.map((x) => [x.uid, x.name] as [string, string])} on={who} set={setWho} />
      <Label c={c}>{t('how_long')}</Label>
      <Chips c={c} items={[['1', t('full_day')], ['0.5', t('half_day')], ['more', t('more_days')]]} on={len} set={setLen} />
      {len === 'more' && <Input c={c} value={more} onChangeText={setMore} keyboardType="decimal-pad" accessibilityLabel={t('more_days')} />}
      <Label c={c}>{t('what_work')}</Label>
      <Chips c={c} wrap items={WORK_TASKS.map((x) => [x, taskName(x)] as [string, string])} on={task} set={setTask} />
      <Label c={c}>{t('pay')}</Label>
      <Input c={c} big value={pay} onChangeText={setPay} keyboardType="decimal-pad" placeholder={usual != null ? money(usual) : money(0)} />
      {usual != null && !pay && <Text style={{ color: c.muted }}>{t('usual_pay', { pay: money(usual) })}</Text>}
      <Chips c={c} items={[['yes', t('paid_now')], ['no', t('pay_later')]]} on={paid ? 'yes' : 'no'} set={(v) => setPaid(v === 'yes')} />
      <Label c={c}>{t('day')}</Label>
      <DayPick c={c} day={day} set={setDay} />
    </Sheet>
  )
}

function PersonForm({ open, onClose }: { open: boolean; onClose: () => void }) {
  return open ? <PersonFormBody onClose={onClose} /> : null
}

function PersonFormBody({ onClose }: { onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  const [name, setName] = useState('')
  const [wage, setW] = useState('')
  const leave = () => askLeave(!!(name.trim() || wage.trim()), onClose)
  const save = () => {
    if (!name.trim()) { Alert.alert(t('say_name')); return }
    if (wage.trim() && cash(wage) == null) { Alert.alert(t('say_amount')); return }
    try { addPerson(name.trim(), cash(wage)); onClose() } catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) }
  }
  return (
    <Sheet open onClose={leave} foot={<>
        <View style={{ flex: 1 }}><Button c={c} ghost label={t('cancel')} onPress={leave} /></View>
        <View style={{ flex: 1 }}><Button c={c} label={t('save')} onPress={save} /></View>
    </>}>
      <Title c={c}>{t('add_person')}</Title>
      <Label c={c}>{t('name')}</Label>
      <Input c={c} value={name} onChangeText={setName} autoFocus />
      <Label c={c}>{t('day_wage')}</Label>
      <Input c={c} big value={wage} onChangeText={setW} keyboardType="decimal-pad" placeholder={money(0)} />
    </Sheet>
  )
}

function PersonSheet({ p, onClose }: { p: Person | null; onClose: () => void }) {
  return p ? <PersonSheetBody key={p.uid} p={p} onClose={onClose} /> : null
}

function PersonSheetBody({ p, onClose }: { p: Person; onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  const [wage, setW] = useState(p.day_wage != null ? String(p.day_wage) : '')
  const was = p.day_wage != null ? String(p.day_wage) : ''
  const leave = () => askLeave(wage.trim() !== was, onClose)
  const saveWage = () => {
    if (wage.trim() === was) { onClose(); return }
    const v = cash(wage)                             // an emptied box: no usual pay any more
    if (wage.trim() && v == null) { Alert.alert(t('say_amount')); return }
    if (v !== p.day_wage) setWage(p.uid, v, today())
    onClose()
  }
  return (
    <Sheet open onClose={leave}>
      <Title c={c}>{p.name}</Title>
      <Big c={c} label={t('owed_now')} value={money(p.owed)} tone={p.owed ? 'bad' : 'good'} />
      {p.owed > 0 && <Button c={c} label={t('pay_all', { pay: money(p.owed) })} onPress={() => Alert.alert(t('pay_all_q', { name: p.name }), money(p.owed), [
        { text: t('cancel'), style: 'cancel' }, { text: t('paid'), onPress: () => { payAll(p.uid); onClose() } }])} />}
      <Label c={c}>{t('day_wage_from_today')}</Label>
      <Input c={c} value={wage} onChangeText={setW} keyboardType="decimal-pad" />
      <Text style={{ color: c.muted }}>{t('wage_change_hint')}</Text>
      <Button c={c} label={t('save')} onPress={saveWage} />
      <Button c={c} ghost danger={!!p.active} label={p.active ? t('stopped_working') : t('working_again')} onPress={() => { setActive(p.uid, !p.active); onClose() }} />
      <Button c={c} ghost label={t('close')} onPress={leave} />
    </Sheet>
  )
}
