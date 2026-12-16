// Change a plant's details on the phone (15 Dec: a worker could read a breadfruit's page but not put it right). Works
// offline: only what changed is kept, shown on the phone at once, and sent at the next sync (PUT /plants/<uid>, as the
// computer's own panel does). A worker's change may wait for the owner's OK (engine approvals.py).
import { useEffect, useMemo, useState } from 'react'
import { readNumber } from '../lib/number.ts'
import { useT } from '../i18n/index.ts'
import { Alert, KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { savePlantEdit } from '../db'
import { latestHealth, plantName, plantings, type Planting } from '../lib/story'
import { TITLE, type Palette } from '../theme'
import { useKeyboardScroll } from '../ui/keyboard'
import { DayCalendar } from '../ui/DayCalendar'
import { DoneBar } from '../ui/DoneBar'
import { Btn, Chip, Field, sayDay, today } from '../ui/formBits'

type Draft = { kind: string; nickname: string; variety: string; count: string; planted_on: string; source: string; notes: string
  look: string; ended_on: string; end_reason: string }

const LOOKS: [string, string][] = [['Healthy', '🌿 Healthy'], ['Stressed', '🥀 Stressed'], ['dead', '🍂 Died'], ['removed', '🪓 Removed']]

const draftOf = (p: Planting): Draft => ({
  kind: p.common_name || p.label || '', nickname: p.nickname ?? '', variety: p.variety ?? '', count: String(p.count ?? 1),
  planted_on: p.planted_on ?? '', source: p.source ?? '', notes: p.notes ?? '',
  look: p.status === 'dead' || p.status === 'removed' ? p.status : latestHealth(p) ?? '', ended_on: p.ended_on ?? '', end_reason: p.end_reason ?? '',
})

export function PlantEdit({ c, uid, p, leaveRef, onDone }: { c: Palette; uid: string; p: Planting; leaveRef: { current: (() => void) | null }; onDone: (saved: boolean) => void }) {
  const t = useT()
  const kb = useKeyboardScroll()
  const [was] = useState(() => draftOf(p))   // as it was when the form opened: a sync meanwhile doesn't change what counts as changed
  const [d, setD] = useState<Draft>(was)
  const [cal, setCal] = useState<'planted_on' | 'ended_on' | null>(null)
  const set = (x: Partial<Draft>) => setD((o) => ({ ...o, ...x }))
  const gone = d.look === 'dead' || d.look === 'removed'

  const kinds = useMemo(() => [...new Set(Object.values(plantings()).map((x) => x.common_name || x.label).filter((x): x is string => !!x))], [])
  const typed = d.kind.trim().toLowerCase()
  const known = kinds.some((k) => k.toLowerCase() === typed)
  const hints = !typed || known ? [] : kinds.filter((k) => k.toLowerCase().includes(typed))
    .sort((a, b) => Number(!a.toLowerCase().startsWith(typed)) - Number(!b.toLowerCase().startsWith(typed))).slice(0, 6)

  const save = () => {
    const out: Record<string, unknown> = {}
    for (const k of ['kind', 'nickname', 'variety', 'planted_on', 'source', 'notes'] as const) if (d[k].trim() !== was[k].trim()) out[k] = d[k].trim()
    if ('kind' in out && !out.kind) return Alert.alert('What plant is it?', 'Its kind can’t be empty.')
    if (d.count.trim() !== was.count) {
      const n = readNumber(d.count)
      if (n == null || !Number.isInteger(n) || n < 1) return Alert.alert('How many?', 'A whole number, 1 or more.')
      out.count = n
    }
    if (d.look !== was.look) {
      if (gone) out.status = d.look
      else {
        if (p.status === 'dead' || p.status === 'removed') out.status = 'alive'
        if (d.look) out.health = d.look
      }
    }
    if (gone) {
      // the day shown, also when it is today: the farm may hear of it tomorrow, or the owner answer next week
      const ended = d.ended_on || today()
      if (ended !== was.ended_on) out.ended_on = ended
      if (d.end_reason.trim() !== was.end_reason.trim()) out.end_reason = d.end_reason.trim()
      if (d.planted_on && ended < d.planted_on) return Alert.alert('Check the days', 'It can’t end before it was planted.')
    }
    if (!Object.keys(out).length) return onDone(false)
    savePlantEdit(uid, plantName(p), out)
    onDone(true)
  }

  const cancel = () => {
    if ((Object.keys(d) as (keyof Draft)[]).every((k) => d[k] === was[k])) return onDone(false)
    Alert.alert(t('leave_form_q'), undefined, [{ text: t('keep_going'), style: 'cancel' }, { text: t('leave'), style: 'destructive', onPress: () => onDone(false) }])
  }
  useEffect(() => { leaveRef.current = cancel })

  const label = { color: c.muted, fontSize: 13 }
  const day = (k: 'planted_on' | 'ended_on', title: string, none: string) => (
    <View style={{ gap: 4 }}>
      <Text style={label}>{title}</Text>
      <Pressable onPress={() => setCal(k)} accessibilityRole="button" accessibilityLabel={`${title}: choose the day on a calendar`}
        style={({ pressed }) => ({ borderWidth: 1, borderColor: c.rule, borderRadius: 10, padding: 12, backgroundColor: pressed ? c.wash : c.paper })}>
        <Text style={{ color: d[k] ? c.ink : c.faint, fontSize: 16 }}>📅  {d[k] ? sayDay(d[k]) : none}</Text>
      </Pressable>
    </View>
  )
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.paper }} edges={['top', 'bottom']}>
      <DoneBar />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView {...kb.scroll} contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 40 + kb.inset }} keyboardShouldPersistTaps="handled">
          <Text style={{ fontFamily: TITLE, fontSize: 26, color: c.ink }} accessibilityRole="header">Change {plantName(p)}</Text>
          <Field c={c} label="What is it?" value={d.kind} onChangeText={(t) => set({ kind: t })} maxLength={120} onFocus={kb.focus} />
          {hints.length > 0 && (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: -6 }}>
              {hints.map((k) => <Chip key={k} c={c} on={false} label={k} onPress={() => set({ kind: k })} />)}
            </View>)}
          {typed !== '' && !known && <Text style={{ color: c.muted, fontSize: 13, marginTop: -6 }}>Not one of the farm’s kinds yet: it is added just as you type it.</Text>}
          <Field c={c} label="Its own name" value={d.nickname} onChangeText={(t) => set({ nickname: t })} placeholder="optional" maxLength={60} onFocus={kb.focus} />
          <Field c={c} label="Variety" value={d.variety} onChangeText={(t) => set({ variety: t })} placeholder="if you know" maxLength={120} onFocus={kb.focus} />
          <Field c={c} label="How many" value={d.count} onChangeText={(t) => set({ count: t })} keyboardType="number-pad" onFocus={kb.focus} style={{ width: 110 }} />
          {day('planted_on', 'Planted on', 'Not known')}
          <Field c={c} label="Came from" value={d.source} onChangeText={(t) => set({ source: t })} placeholder="A nursery, a cutting, a gift…" maxLength={300} onFocus={kb.focus} />
          <View style={{ gap: 6 }}>
            <Text style={label}>How it is doing</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
              {LOOKS.map(([k, l]) => <Chip key={k} c={c} on={d.look === k} label={l} onPress={() => set({ look: k })} />)}
            </View>
          </View>
          {gone && day('ended_on', d.look === 'dead' ? 'Died on' : 'Removed on', 'Today')}
          {gone && <Field c={c} label="Why" value={d.end_reason} onChangeText={(t) => set({ end_reason: t })} placeholder="Dried up, wind, cut down…" maxLength={300} onFocus={kb.focus} />}
          <Field c={c} label="Note" value={d.notes} onChangeText={(t) => set({ notes: t })} multiline maxLength={4000} onFocus={kb.focus} />
        </ScrollView>
          <View style={{ flexDirection: 'row', gap: 10, paddingHorizontal: 16, paddingVertical: 10 }}>
            <Btn c={c} ghost label={t('cancel')} onPress={cancel} />
            <Btn c={c} label="Save the changes" onPress={save} />
          </View>
      </KeyboardAvoidingView>
      <DayCalendar c={c} open={cal !== null} day={(cal && d[cal]) || today()} max={today()} onPick={(x) => { if (cal) set({ [cal]: x }) }} onClose={() => setCal(null)} title={cal === 'ended_on' ? 'The day' : 'Planted on'} />
    </SafeAreaView>
  )
}
