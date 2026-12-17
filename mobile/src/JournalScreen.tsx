// The journal on the phone: the farm's diary, read and written offline. Entries go to the computer at the next sync,
// and the computer's recent entries (the farm's own days too) come back, so the diary reads in the field. Write for any
// day up to today, add photos, star, change or delete; Markdown and #tags as on the computer.
import { dateIn, getLang, t, timeIn } from './i18n/index.ts'
import { DONE, DoneBar } from './ui/DoneBar'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Alert, FlatList, Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native'
import { TITLE, usePalette, type Palette } from './theme'
import {
  dayString, diaryDays, diaryEntries, diaryEntry, diaryStreak, dropDiary, getSetting, localStamp, starDiary, writeDiary,
  type DiaryEntry,
} from './db'
import { clean, keptFile } from './sync'
import { chooseShots, dropFile, pendingShot, shoot, type Shot } from './lib/photos'
import { readDraft, useDraft, writeDraft } from './lib/draft'
import { useRefresh } from './lib/live'
import { useBack } from './ui/useBack'
import { useKeyboardHeight } from './ui/keyboard'

const ICON: Record<string, string> = {
  Weather: '🌦', Heard: '🎧', Seen: '👁', Planted: '🌱', Lost: '🍂', Work: '🛠', Watered: '💧', Harvest: '🧺', Done: '✅', Biodiversity: '🦋',
}
// a page to start from, in the farmer's language
const PROMPTS = (): [string, string][] => [
  [t('diary_p1'), t('diary_p1_body')],
  [t('diary_p2'), t('diary_p2_body')],
  [t('diary_p3'), t('diary_p3_body')],
]
// Mon..Sun as one or two letters in the farmer's language (14 Dec 2026 was a Monday)
const WEEK = () => Array.from({ length: 7 }, (_, i) => dateIn(`2026-12-${14 + i}`, { weekday: 'narrow' }))
const monthOf = (d: string) => d.slice(0, 7)
const addMonths = (m: string, n: number) => { const d = new Date(+m.slice(0, 4), +m.slice(5, 7) - 1 + n, 1); return dayString(d).slice(0, 7) }
const addDays = (d: string, n: number) => { const t = new Date(d + 'T12:00:00'); t.setDate(t.getDate() + n); return dayString(t) }
const nice = (d: string, o: Intl.DateTimeFormatOptions) => dateIn(d, o)
const timeOf = (at: string) => timeIn(at)
const plain = (s: string) => s.replace(/^#{1,3}\s+/, '').replace(/^\s*([-*+]|\d+[.)])\s+(\[[ xX]\]\s*)?/, '').replace(/^>\s?/, '')
  .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/(\*\*|__|~~|==|`)/g, '')
function titleAndRest(text: string): [string, string] {
  const lines = (text || '').split('\n').map((l) => l.trim()).filter((l) => l && !/^(```|[-*_]{3,})$/.test(l) && !/^(#[A-Za-z][\w-]*\s*)+$/.test(l))
  return [plain(lines[0] ?? ''), lines.slice(1).map(plain).join(' ')]
}
const tagsIn = (t: string) => [...new Set((t.match(/(?<![\w&#/])#[A-Za-z][\w-]{1,40}/g) ?? []).map((x) => x.slice(1).toLowerCase()))]

/** The computer's address and pairing code, for photos kept there (shown when the computer can be reached). */
function useLaptop(): { base: string; code: string } | null {
  return useMemo(() => {
    const a = getSetting('laptop_address'), c = getSetting('pairing_code')
    return a && c ? { base: clean(a), code: c } : null
  }, [])
}

// ------------------------------------------------------------------ Markdown, read
function Inline({ text, c }: { text: string; c: Palette }): ReactNode {
  const out: ReactNode[] = []
  const re = /(\*\*[^*]+\*\*)|(==[^=]+==)|(~~[^~]+~~)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|(`[^`]+`)|((?<![\w&#/])#[A-Za-z][\w-]{1,40})/g
  let last = 0, n = 0, m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index))
    const t = m[0], k = n++
    if (m[1]) out.push(<Text key={k} style={{ fontWeight: '700' }}>{t.slice(2, -2)}</Text>)
    else if (m[2]) out.push(<Text key={k} style={{ backgroundColor: c.dark ? 'rgba(242,194,122,0.35)' : '#fdeaa0' }}>{t.slice(2, -2)}</Text>)
    else if (m[3]) out.push(<Text key={k} style={{ textDecorationLine: 'line-through' }}>{t.slice(2, -2)}</Text>)
    else if (m[4]) out.push(<Text key={k} style={{ fontStyle: 'italic' }}>{t.slice(1, -1)}</Text>)
    else if (m[5]) out.push(<Text key={k} style={{ fontFamily: Platform.OS === 'ios' ? 'Menlo' : 'monospace' }}>{t.slice(1, -1)}</Text>)
    else if (m[6]) out.push(<Text key={k} style={{ color: c.dark ? '#9fd0f2' : '#1f5f8f', fontWeight: '600' }}>{t}</Text>)
    last = m.index + t.length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

function Markdown({ text, c }: { text: string; c: Palette }) {
  const s = useMemo(() => styles(c), [c])
  const lines = (text || '').replace(/\r\n?/g, '\n').split('\n')
  return (
    <View style={{ gap: 6 }}>
      {lines.map((l, i) => {
        if (!l.trim()) return null
        const h = /^(#{1,3})\s+(.*)$/.exec(l)
        if (h) return <Text key={i} style={[s.mdH, h[1].length > 1 && { fontSize: 18 }]}><Inline text={h[2]} c={c} /></Text>
        if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) return <View key={i} style={s.hr} />
        const q = /^>\s?(.*)$/.exec(l)
        if (q) return <Text key={i} style={s.mdQuote}><Inline text={q[1]} c={c} /></Text>
        const chk = /^\s*[-*+]\s+\[( |x|X)\]\s*(.*)$/.exec(l)
        if (chk) return <Text key={i} style={[s.md, chk[1] !== ' ' && { color: c.muted, textDecorationLine: 'line-through' }]}>{chk[1] !== ' ' ? '☑︎  ' : '☐  '}<Inline text={chk[2]} c={c} /></Text>
        const li = /^\s*([-*+]|\d+[.)])\s+(.*)$/.exec(l)
        if (li) return <Text key={i} style={s.md}>{/\d/.test(li[1]) ? `${li[1]} ` : '•  '}<Inline text={li[2]} c={c} /></Text>
        return <Text key={i} style={s.md}><Inline text={l} c={c} /></Text>
      })}
    </View>
  )
}

function FarmDay({ e, c }: { e: DiaryEntry; c: Palette }) {
  const s = useMemo(() => styles(c), [c])
  if (e.remote?.edited) return <Markdown text={e.text} c={c} />
  return (
    <View style={{ gap: 4 }}>
      {e.text.split(/\n\s*\n/).map((l) => l.trim()).filter(Boolean).map((l, i) => {
        const m = /^\*\*([^*]+)\*\*\s*(.*)$/.exec(l)
        return (
          <View key={i} style={{ flexDirection: 'row', gap: 8 }}>
            <Text style={{ width: 20, fontSize: 14 }}>{(m && ICON[m[1]]) ?? '•'}</Text>
            <Text style={[s.small, { flex: 1 }]}>{m ? <><Text style={{ color: c.ink, fontWeight: '700' }}>{m[1]}</Text> {m[2]}</> : l}</Text>
          </View>
        )
      })}
    </View>
  )
}

function Photos({ e, computer, big, c }: { e: DiaryEntry; computer: { base: string; code: string } | null; big?: boolean; c: Palette }) {
  const s = useMemo(() => styles(c), [c])
  const local = e.photos.filter((p) => p.kind === 'photo')
  const remote = (e.remote?.media ?? []).filter((m) => m.kind === 'photo')
  if (!local.length && !remote.length) return null
  const size = big ? s.photoBig : s.photo
  return (
    <ScrollView keyboardShouldPersistTaps="handled" horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 6 }}>
      {/* an app update moves the app's folder on an iPhone: keptFile finds the photo where it is now */}
      {local.map((p) => <Image key={p.uid} source={{ uri: keptFile(p.path).uri }} style={size} />)}
      {remote.map((m) => computer
        ? <Image key={m.uid} source={{ uri: `${computer.base}/farm/media/${encodeURIComponent(m.name)}${big ? '' : '?w=480'}`, headers: { 'X-Farm-Code': computer.code } }} style={size} accessibilityLabel={m.caption ?? t('photo')} />
        : <View key={m.uid} style={[size, s.photoAway]}><Text style={s.faintSmall}>📷</Text></View>)}
    </ScrollView>
  )
}

// ------------------------------------------------------------------ the calendar
function Month({ month, days, day, today, onDay, onMonth, c }: {
  month: string; days: ReturnType<typeof diaryDays>; day: string | null; today: string; onDay: (d: string) => void; onMonth: (m: string) => void; c: Palette
}) {
  const s = useMemo(() => styles(c), [c])
  const first = new Date(+month.slice(0, 4), +month.slice(5, 7) - 1, 1)
  const lead = (first.getDay() + 6) % 7
  const n = new Date(+month.slice(0, 4), +month.slice(5, 7), 0).getDate()
  const cells: (string | null)[] = [...Array(lead).fill(null), ...Array.from({ length: n }, (_, i) => `${month}-${String(i + 1).padStart(2, '0')}`)]
  while (cells.length % 7) cells.push(null)
  return (
    <View style={s.card}>
      <View style={s.rowBetween}>
        <Pressable onPress={() => onMonth(addMonths(month, -1))} hitSlop={12}><Text style={s.nav}>‹</Text></Pressable>
        <Text style={s.cardTitle}>{dateIn(first, { month: 'long', year: 'numeric' })}</Text>
        <Pressable onPress={() => onMonth(addMonths(month, 1))} hitSlop={12} disabled={month >= monthOf(today)}><Text style={[s.nav, month >= monthOf(today) && { opacity: 0.3 }]}>›</Text></Pressable>
      </View>
      <View style={s.grid}>
        {WEEK().map((w, i) => <Text key={i} style={[s.cell, s.wd]}>{w}</Text>)}
        {cells.map((d, i) => {
          if (!d) return <View key={i} style={s.cell} />
          const x = days[d]
          return (
            <Pressable key={d} style={[s.cell, d === day && s.cellOn]} onPress={() => onDay(d)} disabled={d > today}
              accessibilityLabel={`${nice(d, { weekday: 'long', day: 'numeric', month: 'long' })}${x ? `: ${t('diary_cell_written', { n: x.written })}${x.farm ? t('diary_cell_farm') : ''}` : ''}`}>
              <Text style={[s.cellN, !!x?.written && { color: c.brand, fontWeight: '700' }, d === today && s.cellToday, d > today && { opacity: 0.35 }]}>{+d.slice(8)}</Text>
              <View style={s.dots}>
                {!!x?.written && <View style={[s.dot, { backgroundColor: c.brand }]} />}
                {!!x?.farm && <View style={[s.dot, { borderWidth: 1.2, borderColor: c.dark ? '#b5df6a' : '#3d7a3a' }]} />}
                {!!x?.photos && <View style={[s.dot, { backgroundColor: '#3d8fc4', borderRadius: 1 }]} />}
              </View>
            </Pressable>
          )
        })}
      </View>
    </View>
  )
}

// ------------------------------------------------------------------ writing
// What is being written is kept on the phone as it changes (lib/draft.ts): another tab, a call or the camera loses nothing.
type Page = { day: string; text: string; starred: boolean; shots: Shot[]; drop: string[] }
const draftKey = (entry: string | null) => `journal.${entry ?? 'new'}`
/** The entry being written when the page was last left: its uid, or null for a new one. */
type Writing = { entry: string | null; day: string }
const WRITING = 'journal.open'

function Editor({ entry, startDay, onDone, c }: { entry: DiaryEntry | null; startDay: string; onDone: (day: string | null) => void; c: Palette }) {
  const kbH = useKeyboardHeight()   // Android draws edge to edge, so the editor makes its own room (ui/keyboard.ts)
  const s = useMemo(() => styles(c), [c])
  const today = dayString(new Date())
  const [d, set, forget] = useDraft<Page>(draftKey(entry?.uid ?? null), { day: entry?.day ?? startDay, text: entry?.text ?? '', starred: entry?.starred ?? false, shots: [], drop: [] })
  const { day, text, starred, shots, drop } = d
  const setDay = (x: string) => set({ day: x }), setText = (x: string) => set({ text: x })
  const [sel, setSel] = useState({ start: 0, end: 0 })
  const add = (got: Shot[]) => { if (got.length) set((o) => ({ shots: [...o.shots, ...got] })) }
  useEffect(() => {
    writeDraft(WRITING, { entry: entry?.uid ?? null, day: startDay } satisfies Writing)
    void pendingShot('journal', 'journal').then((m) => { if (m) add([m]) })
  }, [])   // eslint-disable-line react-hooks/exhaustive-deps
  const close = (to: string | null) => { forget(); writeDraft(WRITING, null); onDone(to) }
  const camera = async () => { const m = await shoot('journal', 'journal'); if (m) add([m]) }
  const gallery = async () => add(await chooseShots('journal', true))
  // a mark around what is chosen, or a line start ("- ", "- [ ] ") where the cursor is
  const wrap = (m: string) => {
    setText(text.slice(0, sel.start) + m + text.slice(sel.start, sel.end) + m + text.slice(sel.end))
  }
  const line = (p: string) => {
    const at = text.lastIndexOf('\n', sel.start - 1) + 1
    setText(text.slice(0, at) + p + text.slice(at))
  }
  const kept = (entry?.photos ?? []).filter((p) => !drop.includes(p.uid))
  const empty = !text.trim() && !shots.length && !kept.length && !(entry?.remote?.media.length)

  const save = () => {
    if (empty) return Alert.alert(t('diary_need_text'))
    const keepTime = entry && entry.day === day ? new Date(entry.at) : null
    const when = keepTime && !isNaN(keepTime.getTime()) ? keepTime
      : day === today ? new Date() : new Date(`${day}T20:00:00`)
    const id = writeDiary({ uid: entry?.uid, at: localStamp(when), text, starred, photos: shots, dropPhotos: drop })
    for (const p of entry?.photos.filter((x) => drop.includes(x.uid)) ?? []) dropFile(p.path)
    close(diaryEntry(id)?.day ?? day)
  }
  const cancel = () => {
    if (text === (entry?.text ?? '') && !shots.length && !drop.length) return close(null)
    Alert.alert(t('diary_leave_q'), undefined, [
      { text: t('keep_writing'), style: 'cancel' },
      { text: t('leave'), style: 'destructive', onPress: () => { shots.forEach((x) => dropFile(x.path)); close(null) } },
    ])
  }
  useBack(cancel, true)

  return (
    <KeyboardAvoidingView style={{ flex: 1, paddingBottom: Platform.OS === 'android' ? kbH : 0 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <View style={[s.rowBetween, s.edHead]}>
        <Pressable onPress={cancel} hitSlop={10}><Text style={s.link}>{t('cancel')}</Text></Pressable>
        <View style={s.dayStep}>
          <Pressable onPress={() => setDay(addDays(day, -1))} hitSlop={10}><Text style={s.nav}>‹</Text></Pressable>
          <Text style={s.dayText}>{day === today ? t('today') : nice(day, { weekday: 'short', day: 'numeric', month: 'short' })}</Text>
          <Pressable onPress={() => setDay(addDays(day, 1))} disabled={day >= today} hitSlop={10}><Text style={[s.nav, day >= today && { opacity: 0.3 }]}>›</Text></Pressable>
        </View>
        <Pressable onPress={save} style={({ pressed }) => [s.saveSmall, pressed && s.pressed]}><Text style={s.saveText}>{t('save')}</Text></Pressable>
      </View>
      {day !== today && <Text style={[s.faintSmall, { paddingHorizontal: 16 }]}>{t('diary_written_for', { day: nice(day, { weekday: 'long', day: 'numeric', month: 'long' }) })}</Text>}
      <ScrollView horizontal style={{ flexGrow: 0 }} showsHorizontalScrollIndicator={false} contentContainerStyle={s.tools} keyboardShouldPersistTaps="always">
        <Pressable style={s.tool} onPress={camera}><Text style={s.toolText}>{t('diary_photo')}</Text></Pressable>
        <Pressable style={s.tool} onPress={gallery}><Text style={s.toolText}>{t('diary_gallery')}</Text></Pressable>
        <Pressable style={s.tool} onPress={() => set({ starred: !starred })} accessibilityState={{ selected: starred }}><Text style={[s.toolText, starred && { color: '#e5a823' }]}>★</Text></Pressable>
        <Pressable style={s.tool} onPress={() => wrap('**')}><Text style={[s.toolText, { fontWeight: '800' }]}>B</Text></Pressable>
        <Pressable style={s.tool} onPress={() => wrap('*')}><Text style={[s.toolText, { fontStyle: 'italic' }]}>I</Text></Pressable>
        <Pressable style={s.tool} onPress={() => line('- ')}><Text style={s.toolText}>{t('diary_list')}</Text></Pressable>
        <Pressable style={s.tool} onPress={() => line('- [ ] ')}><Text style={s.toolText}>{t('diary_todo')}</Text></Pressable>
        <Pressable style={s.tool} onPress={() => setText(text + (text.endsWith(' ') || !text ? '#' : ' #'))}><Text style={s.toolText}>{t('diary_tag')}</Text></Pressable>
      </ScrollView>
      {!entry && !text && (
        <View style={s.prompts}>
          {PROMPTS().map(([head, body]) => <Pressable key={head} style={s.chip} onPress={() => setText(body)}><Text style={s.chipText}>{head}</Text></Pressable>)}
        </View>
      )}
      <TextInput inputAccessoryViewID={DONE} style={s.write} value={text} onChangeText={setText} multiline autoFocus={!entry} textAlignVertical="top"
        onSelectionChange={(e) => setSel(e.nativeEvent.selection)} placeholder={t('diary_placeholder')} placeholderTextColor={c.faint} />
      {(kept.length > 0 || shots.length > 0 || !!entry?.remote?.media.length) && (
        <ScrollView keyboardShouldPersistTaps="handled" horizontal style={{ flexGrow: 0 }} contentContainerStyle={[s.tools, { paddingBottom: 10 }]}>
          {[...kept, ...shots].map((p) => (
            <View key={p.uid}>
              {p.kind === 'photo' ? <Image source={{ uri: keptFile(p.path).uri }} style={s.photo} /> : <View style={[s.photo, s.photoAway]}><Text style={s.faintSmall}>🎬</Text></View>}
              <Pressable style={s.x} hitSlop={8} accessibilityLabel={t('photo_out')}
                onPress={() => { if (shots.some((x) => x.uid === p.uid)) { dropFile(p.path); set((o) => ({ shots: o.shots.filter((x) => x.uid !== p.uid) })) } else set((o) => ({ drop: [...o.drop, p.uid] })) }}>
                <Text style={{ color: '#fff', fontSize: 12 }}>✕</Text>
              </Pressable>
            </View>
          ))}
          {!!entry?.remote?.media.length && <Text style={[s.faintSmall, { alignSelf: 'center' }]}>{t('diary_on_computer', { n: entry.remote.media.length })}</Text>}
        </ScrollView>
      )}
    </KeyboardAvoidingView>
  )
}

// ------------------------------------------------------------------ reading one
function Reader({ e, computer, onBack, onEdit, onChanged, c }: { e: DiaryEntry; computer: { base: string; code: string } | null; onBack: () => void; onEdit: () => void; onChanged: () => void; c: Palette }) {
  const s = useMemo(() => styles(c), [c])
  useBack(onBack)
  const del = () => Alert.alert(t(e.kind === 'farm' ? 'diary_del_farm_q' : 'diary_del_q'),
    t(e.pending === 'new' ? 'diary_del_new' : 'diary_del_sync'),
    [{ text: t('keep_it'), style: 'cancel' }, { text: t('delete'), style: 'destructive', onPress: () => {
      for (const p of dropDiary(e.uid)) dropFile(p)
      onChanged(); onBack()
    } }])
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 48 }}>
      <View style={s.rowBetween}>
        <Pressable onPress={onBack} hitSlop={10}><Text style={s.link}>{t('back')}</Text></Pressable>
        <View style={{ flexDirection: 'row', gap: 18 }}>
          <Pressable onPress={() => { starDiary(e.uid, !e.starred); onChanged() }} hitSlop={10}><Text style={[s.star, e.starred && s.starOn]}>★</Text></Pressable>
          <Pressable onPress={onEdit} hitSlop={10}><Text style={s.link}>{t('change')}</Text></Pressable>
          <Pressable onPress={del} hitSlop={10}><Text style={[s.link, { color: c.warn }]}>{t('delete')}</Text></Pressable>
        </View>
      </View>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
        <Text style={s.bigDay}>{+e.day.slice(8)}</Text>
        <View>
          <Text style={s.weekday}>{nice(e.day, { weekday: 'long' }).toUpperCase()}</Text>
          <Text style={s.faintSmall}>{nice(e.day, { month: 'long', year: 'numeric' })}{e.kind === 'written' ? ` · ${timeOf(e.at)}` : ''}</Text>
        </View>
      </View>
      {e.kind === 'farm' && <Text style={s.kicker}>{t('diary_farm_day')}{e.remote?.partial ? t('diary_so_far') : ''}. {t('diary_not_ai')}</Text>}
      <Photos e={e} computer={computer} big c={c} />
      {e.kind === 'farm' ? <FarmDay e={e} c={c} /> : <Markdown text={e.text} c={c} />}
      {e.pending && <Text style={[s.small, { color: c.warn }]}>{t('diary_pending_note')}</Text>}
      {!!e.remote?.questions && <Text style={s.small}>{e.remote.questions === 1 ? t('diary_ai_q1') : t('diary_ai_qn', { n: e.remote.questions })}</Text>}
    </ScrollView>
  )
}

// ------------------------------------------------------------------ the page
export function JournalScreen({ onChanged }: { onChanged?: () => void }) {
  const c = usePalette()
  const s = useMemo(() => styles(c), [c])
  const computer = useLaptop()
  const today = dayString(new Date())
  const older = dayString(new Date(new Date().setDate(new Date().getDate() - 120)))      // the phone keeps the days since; before them it can't say "nothing"
  const [month, setMonth] = useState(monthOf(today))
  const [day, setDay] = useState<string | null>(null)
  const [saves, setTick] = useState(0)
  const tick = useRefresh() + saves   // the tab stays open: a sync meanwhile shows by itself
  const [open, setOpen] = useState<string | null>(null)
  const [edit, setEdit] = useState<{ entry: DiaryEntry | null; day: string } | null>(() => {
    const w = readDraft<Writing>(WRITING)     // Android closed the app while something was being written: it opens again
    if (!w || !readDraft(draftKey(w.entry))) return null
    const e = w.entry ? diaryEntry(w.entry) : null
    return w.entry && !e ? null : { entry: e, day: w.day }
  })
  const bump = useCallback(() => { setTick((n) => n + 1); onChanged?.() }, [onChanged])
  const entries = useMemo(() => diaryEntries(month, day), [month, day, tick]) // eslint-disable-line react-hooks/exhaustive-deps
  const days = useMemo(() => diaryDays(month), [month, tick]) // eslint-disable-line react-hooks/exhaustive-deps
  const streak = useMemo(() => diaryStreak(), [tick]) // eslint-disable-line react-hooks/exhaustive-deps
  const opened = open ? diaryEntry(open) : null

  if (edit) return <Editor key={edit.entry?.uid ?? 'new'} entry={edit.entry} startDay={edit.day} c={c} onDone={(d) => { setEdit(null); if (d) { setMonth(monthOf(d)); setOpen(null); bump() } }} />
  if (opened) return <Reader e={opened} computer={computer} c={c} onBack={() => setOpen(null)} onEdit={() => setEdit({ entry: opened, day: opened.day })} onChanged={bump} />

  return (
    <>
    <DoneBar />
    <FlatList keyboardShouldPersistTaps="handled"
      data={entries}
      keyExtractor={(e) => e.uid}
      contentContainerStyle={{ padding: 16, gap: 10, paddingBottom: 48 }}
      ListHeaderComponent={
        <View style={{ gap: 12, marginBottom: 4 }}>
          <View style={s.hero}>
            <Text style={s.eyebrow}>{nice(today, { weekday: 'long', day: 'numeric', month: 'long' }).toUpperCase()}</Text>
            <Text style={s.heroTitle}>{t('diary_title')}</Text>
            {streak > 0 && <Text style={s.streak}>{t('diary_streak', { n: streak })}</Text>}
            <View style={{ flexDirection: 'row', gap: 10 }}>
              <Pressable style={({ pressed }) => [s.save, { flex: 1 }, pressed && s.pressed]} onPress={() => setEdit({ entry: null, day: today })}><Text style={s.saveText}>{t('diary_write_today')}</Text></Pressable>
              {day && day !== today && (
                <Pressable style={({ pressed }) => [s.btn, pressed && s.pressed]} onPress={() => setEdit({ entry: null, day })}><Text style={s.btnText}>{t('diary_for', { day: nice(day, { day: 'numeric', month: 'short' }) })}</Text></Pressable>
              )}
            </View>
          </View>
          <Month month={month} days={days} day={day} today={today} c={c} onDay={(d) => setDay(d === day ? null : d)} onMonth={(m) => { setMonth(m); setDay(null) }} />
          {day && <Pressable onPress={() => setDay(null)}><Text style={s.link}>{t('diary_showing', { day: nice(day, { weekday: 'long', day: 'numeric', month: 'long' }) })}</Text></Pressable>}
        </View>
      }
      renderItem={({ item: e, index }) => {
        const first = index === 0 || entries[index - 1].day !== e.day
        const [title, rest] = titleAndRest(e.text)
        const tags = e.kind === 'written' ? tagsIn(e.text) : []
        return (
          <View style={{ flexDirection: 'row', gap: 10 }}>
            <View style={s.dateCol}>
              {first && <><Text style={s.dateN}>{+e.day.slice(8)}</Text><Text style={s.dateW} numberOfLines={1} adjustsFontSizeToFit>{nice(e.day, { weekday: 'short' }).toUpperCase()}</Text></>}
            </View>
            <Pressable style={({ pressed }) => [s.entry, e.kind === 'farm' && s.entryFarm, e.starred && s.entryStar, pressed && s.pressedCard]} onPress={() => setOpen(e.uid)}>
              {e.kind === 'farm' ? (
                <>
                  <Text style={s.kicker}>{t('diary_farm_day')}{e.remote?.partial ? t('diary_so_far') : ''}</Text>
                  <FarmDay e={e} c={c} />
                </>
              ) : (
                <>
                  {!!title && <Text style={s.entryTitle} numberOfLines={2}>{title}</Text>}
                  {!!rest && <Text style={s.small} numberOfLines={3}>{rest}</Text>}
                  <Photos e={e} computer={computer} c={c} />
                </>
              )}
              <View style={s.foot}>
                <Text style={s.faintSmall}>{e.kind === 'farm' ? t('diary_from_records') : timeOf(e.at)}</Text>
                {tags.slice(0, 3).map((t) => <Text key={t} style={s.tag}>#{t}</Text>)}
                {e.pending && <Text style={[s.badge, { color: c.warn }]}>{t('diary_on_phone')}</Text>}
                {!!e.remote?.questions && <Text style={s.badge}>{t('diary_question')}</Text>}
                <View style={{ flex: 1 }} />
                <Pressable onPress={() => { starDiary(e.uid, !e.starred); bump() }} hitSlop={10}><Text style={[s.star, e.starred && s.starOn]}>★</Text></Pressable>
              </View>
            </Pressable>
          </View>
        )
      }}
      ListEmptyComponent={
        <View style={[s.card, { alignItems: 'center' }]}>
          <Text style={s.small}>{day ? t('diary_nothing_day', { day: nice(day, { weekday: 'long', day: 'numeric', month: 'long' }) }) : t('diary_nothing_month')}</Text>
          {day && day <= today && <Pressable onPress={() => setEdit({ entry: null, day })}><Text style={s.link}>{t('diary_write_day')}</Text></Pressable>}
          {day && getSetting('pairing_code') && day < older && <Text style={[s.faintSmall, { textAlign: 'center' }]}>{t('diary_older')}</Text>}
          {!day && <Text style={[s.faintSmall, { textAlign: 'center' }]}>{t('diary_sync_hint')}</Text>}
        </View>
      }
    />
    </>
  )
}

// letter-spacing suits English capitals; in Kannada, Tamil and Hindi it pulls a letter's parts apart
const spaced = (n: number) => (getLang() === 'en' ? n : 0)
const styles = (c: Palette) => StyleSheet.create({
  hero: { backgroundColor: c.card, borderRadius: 22, padding: 18, gap: 10 },
  eyebrow: { color: c.faint, fontSize: 12, letterSpacing: spaced(1.2) },
  heroTitle: { color: c.ink, fontSize: 30, fontFamily: TITLE, fontStyle: 'italic', fontWeight: '700' },
  streak: { color: c.dark ? '#f2c27a' : '#8a4a12', fontSize: 14, fontWeight: '600' },
  card: { backgroundColor: c.card, borderRadius: 18, padding: 14, gap: 8 },
  cardTitle: { color: c.ink, fontSize: 17, fontFamily: TITLE, fontWeight: '600' },
  rowBetween: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  nav: { color: c.brand, fontSize: 26, paddingHorizontal: 6 },
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  cell: { width: `${100 / 7}%`, alignItems: 'center', paddingVertical: 5, borderRadius: 10 },
  cellOn: { backgroundColor: c.wash },
  wd: { color: c.faint, fontSize: 11, fontWeight: '700', textAlign: 'center' },
  cellN: { color: c.ink, fontSize: 15, minWidth: 26, textAlign: 'center' },
  cellToday: { backgroundColor: c.brand, color: c.onBrand, borderRadius: 13, overflow: 'hidden', fontWeight: '700' },
  dots: { flexDirection: 'row', gap: 2, height: 6, marginTop: 2 },
  dot: { width: 5, height: 5, borderRadius: 3 },
  dateCol: { width: 38, alignItems: 'center', paddingTop: 8 },
  dateN: { color: c.ink, fontSize: 24, fontFamily: TITLE, fontWeight: '700' },
  dateW: { color: c.brand, fontSize: 10, fontWeight: '800', letterSpacing: spaced(1) },
  entry: { flex: 1, backgroundColor: c.card, borderRadius: 18, padding: 14, gap: 6, borderWidth: StyleSheet.hairlineWidth, borderColor: c.line },
  entryFarm: { borderStyle: 'dashed', borderColor: c.rule, backgroundColor: c.dark ? 'rgba(181,223,106,0.06)' : '#f5f9f0' },
  entryStar: { borderLeftWidth: 4, borderLeftColor: '#e5a823' },
  entryTitle: { color: c.ink, fontSize: 17, fontFamily: TITLE, fontWeight: '700' },
  kicker: { color: c.dark ? '#b5df6a' : '#3d7a3a', fontSize: 12, fontWeight: '700' },
  small: { color: c.muted, fontSize: 15, lineHeight: 21 },
  faintSmall: { color: c.faint, fontSize: 12 },
  foot: { flexDirection: 'row', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginTop: 2 },
  tag: { color: c.dark ? '#9fd0f2' : '#1f5f8f', fontSize: 12, fontWeight: '600' },
  badge: { color: c.muted, fontSize: 11, fontWeight: '600', paddingHorizontal: 7, paddingVertical: 2, borderRadius: 9, backgroundColor: c.wash, overflow: 'hidden' },
  star: { color: c.rule, fontSize: 20 },
  starOn: { color: '#e5a823' },
  photo: { width: 84, height: 84, borderRadius: 10, backgroundColor: c.wash },
  photoBig: { width: 260, height: 195, borderRadius: 14, backgroundColor: c.wash },
  photoAway: { alignItems: 'center', justifyContent: 'center' },
  pressed: { opacity: 0.85, transform: [{ scale: 0.97 }] },
  pressedCard: { opacity: 0.9 },
  save: { backgroundColor: c.brand, borderRadius: 14, paddingVertical: 14, alignItems: 'center' },
  saveSmall: { backgroundColor: c.brand, borderRadius: 12, paddingVertical: 8, paddingHorizontal: 18 },
  saveText: { color: c.onBrand, fontSize: 16, fontWeight: '700' },
  btn: { borderWidth: 1, borderColor: c.rule, borderRadius: 14, paddingVertical: 14, paddingHorizontal: 14, alignItems: 'center' },
  btnText: { color: c.ink, fontSize: 15, fontWeight: '600' },
  link: { color: c.brand, fontSize: 16, fontWeight: '600' },
  edHead: { paddingHorizontal: 16, paddingVertical: 10 },
  dayStep: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  dayText: { color: c.ink, fontSize: 16, fontWeight: '700', minWidth: 110, textAlign: 'center' },
  tools: { gap: 6, paddingHorizontal: 16, paddingVertical: 6 },
  tool: { paddingHorizontal: 12, paddingVertical: 8, borderRadius: 10, backgroundColor: c.wash },
  toolText: { color: c.ink, fontSize: 15 },
  prompts: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, paddingHorizontal: 16 },
  chip: { paddingHorizontal: 12, paddingVertical: 8, borderRadius: 18, borderWidth: 1, borderColor: c.rule },
  chipText: { color: c.ink, fontSize: 14 },
  write: { flex: 1, color: c.ink, fontSize: 18, lineHeight: 27, fontFamily: TITLE, paddingHorizontal: 18, paddingTop: 12 },
  x: { position: 'absolute', top: 4, right: 4, width: 22, height: 22, borderRadius: 11, backgroundColor: 'rgba(0,0,0,0.6)', alignItems: 'center', justifyContent: 'center' },
  bigDay: { color: c.ink, fontSize: 44, fontFamily: TITLE, fontWeight: '700' },
  weekday: { color: c.brand, fontSize: 13, fontWeight: '800', letterSpacing: spaced(1) },
  md: { color: c.ink, fontSize: 17, lineHeight: 26, fontFamily: TITLE },
  mdH: { color: c.ink, fontSize: 22, fontFamily: TITLE, fontWeight: '700' },
  mdQuote: { color: c.muted, fontSize: 17, lineHeight: 26, fontStyle: 'italic', borderLeftWidth: 3, borderLeftColor: c.brand, paddingLeft: 10 },
  hr: { height: StyleSheet.hairlineWidth, backgroundColor: c.rule, marginVertical: 6 },
})
