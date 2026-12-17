// Log: what happened, about which plant or place, a note and photos or videos; saved on the phone with GPS.
import { DONE, DoneBar } from '../ui/DoneBar'
import { memo, useCallback, useMemo, useRef, useState, useEffect } from 'react'
import { Alert, FlatList, Image, Pressable, ScrollView, Text, TextInput, View } from 'react-native'
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router'
import { noFixWhy, quickFix, sayDay } from '../ui/formBits'
import { useLength } from '../ui/useLength'
import type { Lengths } from '../lib/feet'
import { usePalette, type Palette } from '../theme'
import { LogEntry, Plant, forgetEntry, nearestPlants, plantCount, recentEntries, saveEntry, setEntryPlace, uid, waitForPlace } from '../db'
import { appStyles } from '../ui/styles'
import { useKeyboardScroll } from '../ui/keyboard'
import { useBack } from '../ui/useBack'
import { useToast } from '../ui/Toast'
import { everyPlant, lookFor, ownersWord, plantName } from '../lib/story'
import { HarvestForm, MoneyForm, RECORD_NAMES, WorkForm, places } from './RecordForms'
import { forgetRecord, getSetting, recentRecords, type PhoneRecord, type RecordKind } from '../db'
import { chooseShots, dropFile, pendingShot, shoot, type Shot } from '../lib/photos'
import { useDraft } from '../lib/draft'
import { useRefresh } from '../lib/live'

type Mode = 'moment' | RecordKind
const MODES: [Mode, string][] = [['moment', '🌿 A moment'], ['harvest_lots', '🧺 Harvest'], ['work_days', '👷 Work day'], ['expenses', '💰 Money']]

function recordLine(r: PhoneRecord, names: Record<string, string>): string {
  const b = r.body as Record<string, string | number | null>
  if (r.kind === 'harvest_lots') return [b.crop, b.weight_kg != null ? `${b.weight_kg} kg` : b.count != null ? `${b.count}` : null, b.fate].filter(Boolean).join(' · ')
  if (r.kind === 'work_days') return [b.person ?? names[String(b.worker_uid)] ?? 'A farm hand', b.task, b.hours ? `${b.hours} h` : b.days === 0.5 ? 'half a day' : 'a day'].filter(Boolean).join(' · ')
  return [b.kind === 'sale' ? 'Sold' : 'Spent', b.amount, b.what].filter((x) => x != null && x !== '').join(' · ')
}

const KINDS: [string, string, string][] = [
  ['observation', 'Saw something', '👀'],
  ['planted', 'Planted', '🌱'],
  ['mulched', 'Mulched', '🍂'],
  ['pruned', 'Pruned', '✂️'],
  ['watered', 'Watered', '💧'],
  ['input_applied', 'Applied input', '🧪'],
  ['harvest', 'Harvest', '🧺'],
  ['pest', 'Pest', '🐛'],
  ['disease', 'Disease', '🍄'],
  ['died', 'Died', '🥀'],
]

type Fix = { lat: number; lon: number; acc: number | null }

/** Where the phone is now: a position from the last seconds, else the satellites, waiting up to `waitSeconds`. */
async function getFix(waitSeconds: number, onWait?: (n: number) => void): Promise<Fix | null> {
  try {
    return await quickFix(15, { waitSeconds, onWait })
  } catch {
    return null // no GPS fix (e.g. indoors)
  }
}

// The moment being written, kept on the phone as it changes (lib/draft.ts)
type Draft = { mode: Mode; kind: string; subject: string; picked: string | null; notes: string; shots: Shot[] }
const EMPTY: Draft = { mode: 'moment', kind: 'observation', subject: '', picked: null, notes: '', shots: [] }
const SHOWN = 6

const when = (iso: string) => { const x = new Date(iso); return `${sayDay(`${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`)}, ${x.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}` }
const where = ({ uid: id, synced, refused, synced_at }: LogEntry | PhoneRecord, owner: ReturnType<typeof ownersWord>, asked: string | null) => {
  if (refused) return 'not taken by the farm'
  if (!synced) return 'on this phone, goes at the next sync'
  const w = owner(id)
  return !w ? (asked && synced_at && synced_at > asked ? 'sent to the farm' : 'on the farm') : w.state === 'waiting' ? 'waiting for the owner’s OK' : `sent back${w.reason ? `: ${w.reason}` : ''}`
}

/** One line of the list below the form. Kept as drawn while the form is typed in: fifty of them made each key slow. */
const Row = memo(function Row({ item, c, s, u, names, owner, asked, refresh }: { item: LogEntry | PhoneRecord; c: Palette; s: ReturnType<typeof appStyles>; u: Lengths
  names: Record<string, string>; owner: ReturnType<typeof ownersWord>; asked: string | null; refresh: () => void }) {
  const away = (title: string, go: () => void) => Alert.alert(title, 'It hasn’t gone to the computer.', [{ text: 'Keep it', style: 'cancel' }, { text: 'Take it out', style: 'destructive', onPress: () => { go(); refresh() } }])
  return 'body' in item ? (
    <View style={s.entry}>
      <Text style={s.entryTitle}>{RECORD_NAMES[item.kind][0]}  {recordLine(item, names)}</Text>
      <Text style={s.entryMeta}>
        {item.body.day ? sayDay(String(item.body.day)) : ''}{item.photo ? ' · photo' : ''} · {where(item, owner, asked)}
      </Text>
      {item.refused ? <Text style={[s.hint, { color: c.warn }]}>{item.refused}</Text> : null}
      {!item.synced && (
        <Pressable hitSlop={8} accessibilityRole="button" onPress={() => away('Take this out?', () => { forgetRecord(item.uid); if (item.photo) dropFile(item.photo) })}>
          <Text style={[s.link, { marginTop: 2 }]}>Take it out</Text>
        </Pressable>
      )}
    </View>
  ) : (
    <View style={s.entry}>
      <Text style={s.entryTitle}>
        {(() => { const k = KINDS.find(([x]) => x === item.kind); return k ? `${k[2]}  ${k[1]}` : item.kind })()}{item.subject_label ? ` · ${item.subject_label}` : ''}
      </Text>
      <Text style={s.entryMeta}>
        {when(item.at)} · {item.lat != null ? `GPS ±${u.acc(item.accuracy_m ?? 0)}` : 'no GPS'}
        {item.media.length ? ` · ${item.media.length} photo${item.media.length === 1 ? '' : 's'}` : ''} · {where(item, owner, asked)}
      </Text>
      {item.notes ? <Text style={s.body}>{item.notes}</Text> : null}
      {item.refused ? <Text style={[s.hint, { color: c.warn }]}>{item.refused}</Text> : null}
      {!item.synced && (
        <Pressable hitSlop={8} accessibilityRole="button" onPress={() => away('Take this out?', () => { for (const f of forgetEntry(item.uid)) dropFile(f) })}>
          <Text style={[s.link, { marginTop: 2 }]}>Take it out</Text>
        </Pressable>
      )}
    </View>
  )
})

export function LogScreen() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const u = useLength()
  const kb = useKeyboardScroll()
  const [d, set] = useDraft('log.moment', EMPTY)
  const { mode, kind, subject, notes, shots } = d
  const [near, setNear] = useState<(Plant & { metres: number })[]>([])
  const [looking, setLooking] = useState('')       // "Near me" is finding the phone
  const [toast, say] = useToast()
  const [saves, setSaves] = useState(0)
  const n = useRefresh() + saves                   // the tab stays open: what synced or changed elsewhere shows by itself
  const { plant, at, add } = useLocalSearchParams<{ plant?: string; at?: string; add?: RecordKind }>()   // at: each tap its own, so the same plant can be chosen again
  const [fromStory, setFromStory] = useState<string | undefined>()   // the plant's page Back and Cancel return to

  const refresh = useCallback(() => setSaves((x) => x + 1), [])
  const plants = useMemo(() => everyPlant(), [n])   // eslint-disable-line react-hooks/exhaustive-deps
  const entries = useMemo(() => recentEntries(), [n])   // eslint-disable-line react-hooks/exhaustive-deps
  const records = useMemo(() => recentRecords(), [n])   // eslint-disable-line react-hooks/exhaustive-deps
  const owner = useMemo(() => ownersWord(), [n])   // eslint-disable-line react-hooks/exhaustive-deps
  const asked = useMemo(() => getSetting('approvals_at'), [n])   // eslint-disable-line react-hooks/exhaustive-deps -- sent since then: it may wait for the owner's OK
  const names = useMemo(() => Object.fromEntries((places().workers ?? []).map((w) => [w.uid, w.name])), [n])   // eslint-disable-line react-hooks/exhaustive-deps

  // "Log something" on a plant's page: that plant, chosen. A note already begun about something else is not given to it unasked.
  const opened = useRef<string | undefined>(undefined)
  useFocusEffect(useCallback(() => {
    if (!at || at === opened.current) return
    opened.current = at
    if (add) return set({ mode: add })       // "Add a harvest" on the Farm screen
    const p = plant ? everyPlant()[plant] : undefined
    if (!p) return
    const about = () => set({ mode: 'moment', subject: plantName(p), picked: plant! })
    setFromStory(plant)
    if ((d.notes.trim() || d.shots.length) && d.picked !== plant) {
      set({ mode: 'moment' })
      Alert.alert('You have a note begun', `It is about ${d.subject.trim() || 'nothing yet'}. Make it about ${plantName(p)}?`, [
        { text: 'Start a new one', style: 'destructive', onPress: () => { for (const m of d.shots) dropFile(m.path); set({ ...EMPTY, subject: plantName(p), picked: plant! }) } },
        { text: 'Leave it as it is', style: 'cancel' },
        { text: `About ${plantName(p)}`, onPress: about },
      ])
    } else about()
  }, [at, plant, add]))   // eslint-disable-line react-hooks/exhaustive-deps
  useFocusEffect(useCallback(() => () => setFromStory(undefined), []))   // gone to another tab: Back is that tab's again
  useEffect(() => {   // a photo taken just before Android closed the app
    void pendingShot('log', 'media').then((m) => { if (m) set((o) => ({ shots: [...o.shots, m] })) })
  }, [set])

  const { best: found, n: foundN } = useMemo(() => lookFor(d.picked ? '' : subject, SHOWN, plants, true), [subject, d.picked, plants])

  const capture = async (video: boolean) => {
    const m = await shoot('log', 'media', video)
    if (m) set((o) => ({ shots: [...o.shots, m] }))
  }
  const fromGallery = async () => {
    const got = await chooseShots('media', true)
    if (got.length) set((o) => ({ shots: [...o.shots, ...got] }))
  }
  const takeOut = (m: Shot) => Alert.alert(m.kind === 'video' ? 'Take this video out?' : 'Take this photo out?', undefined, [
    { text: 'Keep it', style: 'cancel' },
    { text: 'Take it out', style: 'destructive', onPress: () => { dropFile(m.path); set((o) => ({ shots: o.shots.filter((x) => x.uid !== m.uid) })) } }])

  const nearMe = async () => {
    if (looking) return
    if (!plantCount()) return Alert.alert('No plants on this phone yet', 'Sync once with the farm’s computer to bring them.')
    setLooking('Finding you…')
    const fix = await getFix(90, (x) => setLooking(`Finding you… ${x} s`))
    setLooking('')
    if (!fix) { const [t, why] = await noFixWhy(); return Alert.alert(t, why) }
    // what was typed or chosen while the phone was being found stays
    set((o) => (o.picked === d.picked && o.subject === subject ? { picked: null, subject: '' } : {}))
    setNear(nearestPlants(fix.lat, fix.lon, SHOWN))
  }

  const choose = (label: string, id: string) => { set({ subject: label, picked: id }); setNear([]) }

  // Cancel: nothing is saved; the form is cleared, and a log started from a plant's story goes back to that plant.
  const started = !!(subject.trim() || notes.trim() || shots.length)
  const toStory = () => {   // the tab the plant was opened from, with the plant's page over it, as it was
    const id = fromStory!
    setFromStory(undefined)
    if (router.canGoBack()) router.back()
    setTimeout(() => router.push({ pathname: '/plant/[uid]', params: { uid: id } }), 0)   // after the tab has changed
  }
  const empty = () => { set({ ...EMPTY, mode: 'moment' }); setNear([]) }
  const leave = () => {
    for (const m of shots) dropFile(m.path)
    empty()
    if (fromStory) toStory()
  }
  const cancel = () => {
    if (!notes.trim() && !shots.length) return leave()
    Alert.alert('Throw this note away?', shots.length ? 'Its photos go too.' : undefined, [{ text: 'Keep writing', style: 'cancel' }, { text: 'Throw it away', style: 'destructive', onPress: leave }])
  }
  // Back keeps a note or photos begun (they are still in Log); with none there is nothing to keep.
  useBack(!fromStory ? undefined : notes.trim() || shots.length ? toStory : leave)

  const keep = () => {
    const id = uid()
    // Saved at once, and its place added when the satellites are found: a phone put away meanwhile loses nothing
    waitForPlace(id)
    try {
      saveEntry({ uid: id, at: new Date().toISOString(), kind, subject_label: subject.trim() || null, subject_uid: d.picked,
        notes: notes.trim() || null, lat: null, lon: null, accuracy_m: null, media: shots })
    } catch (e) {
      setEntryPlace(id, null)
      return Alert.alert('Not saved', (e as Error).message)
    }
    void getFix(20).then((f) => { setEntryPlace(id, f); refresh() })
    empty()
    setFromStory(undefined)
    refresh()
    say('Saved')
  }
  const save = () => {
    if (!notes.trim() && shots.length === 0 && !subject.trim())
      return Alert.alert('Nothing to save yet', 'Add a note, a photo or what it was about.')
    const p = d.picked ? plants[d.picked] : undefined
    if (kind === 'died' && p?.status === 'alive')
      return Alert.alert(`Did ${plantName(p)} die?`, 'It is marked as dead on the farm.', [{ text: 'No, go back', style: 'cancel' }, { text: 'Yes, it died', style: 'destructive', onPress: keep }])
    keep()
  }
  const done = (words: string) => { refresh(); say(words) }

  const row = useCallback(({ item }: { item: LogEntry | PhoneRecord }) => <Row {...{ item, c, s, u, names, owner, asked, refresh }} />, [c, s, u, names, owner, asked, refresh])

  return (
    <View style={{ flex: 1 }}>
    <DoneBar />
    <FlatList<LogEntry | PhoneRecord>
      {...kb.scroll}
      data={mode === 'moment' ? entries : records.filter((r) => r.kind === mode)}
      keyExtractor={(e) => e.uid}
      keyboardShouldPersistTaps="handled"
      ListHeaderComponent={<>
        <View style={[s.form, s.card, { marginBottom: 12 }]}>
          <ScrollView keyboardShouldPersistTaps="handled" horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={s.chips}>
            {MODES.map(([m, l]) => (
              <Pressable key={m} onPress={() => set({ mode: m })} style={({ pressed }) => [s.chip, mode === m && s.chipOn, pressed && { transform: [{ scale: 0.95 }] }]}
                accessibilityRole="tab" accessibilityState={{ selected: mode === m }}>
                <Text style={[s.chipText, { fontWeight: '700' }, mode === m && s.chipTextOn]}>{l}</Text>
              </Pressable>
            ))}
          </ScrollView>
          {mode === 'harvest_lots' && <HarvestForm n={n} onSaved={done} />}
          {mode === 'work_days' && <WorkForm n={n} onSaved={done} />}
          {mode === 'expenses' && <MoneyForm n={n} onSaved={done} />}
          {mode === 'moment' && <>
          <Text style={s.label}>What happened?</Text>
          <ScrollView keyboardShouldPersistTaps="handled" horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={s.chips}>
            {KINDS.map(([k, l, icon]) => (
              <Pressable key={k} onPress={() => set({ kind: k })} style={({ pressed }) => [s.chip, kind === k && s.chipOn, pressed && { transform: [{ scale: 0.95 }] }]}
                accessibilityRole="button" accessibilityState={{ selected: kind === k }}>
                <Text style={[s.chipText, kind === k && s.chipTextOn]}>{icon}  {l}</Text>
              </Pressable>
            ))}
          </ScrollView>
          <View style={s.rowBetween}>
            <Text style={s.label}>Which plant or place?</Text>
            <Pressable onPress={nearMe} hitSlop={10} accessibilityRole="button"><Text style={s.link}>{looking || '📡 Near me'}</Text></Pressable>
          </View>
          <TextInput inputAccessoryViewID={DONE} style={s.input} value={subject} onFocus={kb.focus}
            onChangeText={(t) => { set({ subject: t, picked: null }); setNear([]) }}
            placeholder="e.g. Black Pepper 12, Mango Grove" placeholderTextColor={c.faint} autoCapitalize="words" />
          {d.picked && plants[d.picked] && plants[d.picked].status !== 'alive' && <Text style={s.hint}>This one is marked {plants[d.picked].status} on the farm.</Text>}
          {[...near.map((p) => ({ uid: p.uid, name: plants[p.uid] ? plantName(plants[p.uid]) : p.label, hint: u.acc(p.metres) })),
            ...found.map(([id, p]) => ({ uid: id, name: plantName(p), hint: p.status !== 'alive' ? p.status : [p.nickname ? p.common_name : null, p.area].filter(Boolean).join(' · ') }))]
            .map(({ uid: id, name, hint }) => (
              <Pressable key={id} onPress={() => choose(name, id)} style={s.suggest} accessibilityRole="button">
                <Text style={[s.suggestText, { flexShrink: 1 }]} numberOfLines={1}>{name}</Text>
                {hint ? <Text style={[s.suggestHint, { flexShrink: 1, marginLeft: 10 }]} numberOfLines={1}>{hint}</Text> : null}
              </Pressable>
            ))}
          {foundN > SHOWN && <Text style={s.hint}>{foundN - SHOWN} more: type its number too, like “{found[0][1].common_name ?? 'Pepper'} 12”.</Text>}
          <Text style={s.label}>Note</Text>
          <TextInput inputAccessoryViewID={DONE} style={[s.input, s.note]} value={notes} onChangeText={(t) => set({ notes: t })} multiline onFocus={kb.focus}
            placeholder="What did you see or do?" placeholderTextColor={c.faint} />
          <View style={s.row}>
            <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={() => capture(false)}><Text style={s.btnText}>Photo</Text></Pressable>
            <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={() => capture(true)}><Text style={s.btnText}>Video</Text></Pressable>
            <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={fromGallery}><Text style={s.btnText}>Gallery</Text></Pressable>
          </View>
          {shots.length > 0 && (
            <ScrollView keyboardShouldPersistTaps="handled" horizontal contentContainerStyle={s.row}>
              {shots.map((m) => (
                <Pressable key={m.uid} onPress={() => takeOut(m)} accessibilityRole="button" accessibilityLabel={`Take this ${m.kind} out`}>
                  {m.kind === 'photo' ? <Image source={{ uri: m.path }} style={s.thumb} /> : <View style={[s.thumb, s.video]}><Text style={s.videoText}>Video</Text></View>}
                  <Text style={{ position: 'absolute', top: 3, right: 3, width: 24, height: 24, borderRadius: 12, overflow: 'hidden', textAlign: 'center', lineHeight: 24, backgroundColor: 'rgba(0,0,0,0.6)', color: '#fff', fontWeight: '700' }}>✕</Text>
                </Pressable>))}
            </ScrollView>
          )}
          <Pressable style={({ pressed }) => [s.save, pressed && s.pressed]} onPress={save} accessibilityRole="button">
            <Text style={s.saveText}>Save to farm story</Text>
          </Pressable>
          {(started || fromStory) && (
            <Pressable style={({ pressed }) => [s.btn, { alignSelf: 'stretch', alignItems: 'center' }, pressed && s.pressedGhost]} onPress={cancel}
              accessibilityRole="button" accessibilityLabel="Cancel: save nothing">
              <Text style={s.btnText}>Cancel</Text>
            </Pressable>)}
          <Text style={s.hint}>Saved on this phone, even with no signal. It goes to the farm by itself when its computer is in reach.</Text>
          </>}
        </View>
        <Text style={[s.cardTitle, { marginTop: 8 }]}>Recent</Text>
      </>}
      renderItem={row}
      ListEmptyComponent={<Text style={s.hint}>Nothing logged yet.</Text>}
      contentContainerStyle={{ padding: 16, paddingBottom: 48 + kb.inset }}
    />
    {toast}
    </View>
  )
}
