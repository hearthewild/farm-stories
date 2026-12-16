// Log: what happened, about which plant or place, a note and photos or videos; saved on the phone with GPS.
import { DONE, DoneBar } from '../ui/DoneBar'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Alert, FlatList, Image, Pressable, ScrollView, Text, TextInput, View } from 'react-native'
import { router, useFocusEffect, useLocalSearchParams } from 'expo-router'
import * as ImagePicker from 'expo-image-picker'
import { noFixWhy, quickFix } from '../ui/formBits'
import { useLength } from '../ui/useLength'
import { Directory, File, Paths } from 'expo-file-system'
import { usePalette } from '../theme'
import { LogEntry, Plant, nearestPlants, plantCount, recentEntries, saveEntry, searchPlants, uid } from '../db'
import { appStyles } from '../ui/styles'
import { useKeyboardScroll } from '../ui/keyboard'
import { useBack } from '../ui/useBack'
import { plantName, plantings } from '../lib/story'
import { HarvestForm, MoneyForm, RECORD_NAMES, WorkForm } from './RecordForms'
import { forgetRecord, recentRecords, type PhoneRecord, type RecordKind } from '../db'
import { cannotSend } from '../lib/pick'

type Mode = 'moment' | RecordKind
const MODES: [Mode, string][] = [['moment', '🌿 A moment'], ['harvest_lots', '🧺 Harvest'], ['work_days', '👷 Work day'], ['expenses', '₹ Money']]

function recordLine(r: PhoneRecord): string {
  const b = r.body as Record<string, string | number | null>
  if (r.kind === 'harvest_lots') return [b.crop, b.weight_kg != null ? `${b.weight_kg} kg` : b.count != null ? `${b.count}` : null, b.fate].filter(Boolean).join(' · ')
  if (r.kind === 'work_days') return [b.person ?? 'A farm hand', b.task, b.hours ? `${b.hours} h` : b.days === 0.5 ? 'half a day' : 'a day'].filter(Boolean).join(' · ')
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

type Shot = { uid: string; kind: 'photo' | 'video'; path: string }
type Fix = { lat: number; lon: number; acc: number | null }

const mediaDir = new Directory(Paths.document, 'media')

/** Where the record was made: a position from the last 2 minutes, else the satellites, waiting up to `waitSeconds`. */
async function getFix(waitSeconds = 20, onWait?: (n: number) => void): Promise<Fix | null> {
  try {
    return await quickFix(120, { waitSeconds, onWait })
  } catch {
    return null // no GPS fix (e.g. indoors)
  }
}

export function LogScreen() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const u = useLength()
  const kb = useKeyboardScroll()
  const [kind, setKind] = useState('observation')
  const [mode, setMode] = useState<Mode>('moment')
  const [records, setRecords] = useState<PhoneRecord[]>([])
  const [subject, setSubject] = useState('')
  const [notes, setNotes] = useState('')
  const [shots, setShots] = useState<Shot[]>([])
  const [saving, setSaving] = useState(false)
  const [entries, setEntries] = useState<LogEntry[]>([])
  const [near, setNear] = useState<(Plant & { metres: number })[]>([])
  const [picked, setPicked] = useState(false)
  const [pickedUid, setPickedUid] = useState<string | null>(null)
  const { plant, at } = useLocalSearchParams<{ plant?: string; at?: string }>()   // at: each tap its own, so the same plant can be chosen again
  const [asked, setAsked] = useState<string | undefined>()
  const [fromStory, setFromStory] = useState<string | undefined>()   // the plant's page Back and Cancel return to
  if (at !== asked) {   // "Log something" on a plant's story: that plant, chosen
    setAsked(at)
    if (plant) setFromStory(plant)
    const p = plant ? plantings()[plant] : undefined
    if (p) { setSubject(plantName(p)); setPicked(true); setPickedUid(plant!) }
  }

  const refresh = useCallback(() => { setEntries(recentEntries()); setRecords(recentRecords()) }, [])
  useEffect(() => {
    if (!mediaDir.exists) mediaDir.create({ intermediates: true })
  }, [])
  useFocusEffect(useCallback(() => () => setFromStory(undefined), []))   // gone to another tab: Back is that tab's again
  useFocusEffect(refresh)       // the tab stays open: what synced or changed elsewhere shows on coming back

  const suggestions = useMemo(() => (picked ? [] : searchPlants(subject)), [subject, picked])

  const keep = (uri: string, video: boolean) => {
    const id = uid()
    const ext = (uri.split('?')[0].split('.').pop() || (video ? 'mp4' : 'jpg')).toLowerCase()
    const dest = new File(mediaDir, `${id}.${ext}`)
    new File(uri).copy(dest)
    setShots((x) => [...x, { uid: id, kind: video ? 'video' : 'photo', path: dest.uri }])
  }

  const capture = async (video: boolean) => {
    const perm = await ImagePicker.requestCameraPermissionsAsync()
    if (!perm.granted) return Alert.alert('Camera permission is needed to take photos.')
    const res = await ImagePicker.launchCameraAsync({
      mediaTypes: video ? ['videos'] : ['images'], quality: 0.8, videoMaxDuration: 120,
    })
    if (!res.canceled) keep(res.assets[0].uri, video)
  }

  const fromGallery = async () => {
    const res = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images', 'videos'], quality: 0.8, allowsMultipleSelection: true, selectionLimit: 10,
    })
    if (res.canceled) return
    const no = res.assets.map(cannotSend).filter(Boolean)
    for (const a of res.assets) if (!cannotSend(a)) keep(a.uri, a.type === 'video')
    if (no.length) Alert.alert('Not added', [...new Set(no)].join('\n'))
  }

  const nearMe = async () => {
    const fix = await getFix(90)
    if (!fix) { const [t, why] = await noFixWhy(); return Alert.alert(t, why) }
    if (!plantCount()) return Alert.alert('Sync once with the computer to get your plant list.')
    setNear(nearestPlants(fix.lat, fix.lon))
  }

  const choose = (label: string, u?: string) => {
    setSubject(label)
    setPicked(true)
    setPickedUid(u ?? null)
    setNear([])
  }

  // Cancel: nothing is saved; the form is cleared, and a log started from a plant's story goes back to that plant.
  const started = !!(subject.trim() || notes.trim() || shots.length)
  const toStory = () => {   // the tab the plant was opened from, with the plant's page over it, as it was
    const u = fromStory!
    setFromStory(undefined)
    if (router.canGoBack()) router.back()
    setTimeout(() => router.push({ pathname: '/plant/[uid]', params: { uid: u } }), 0)   // after the tab has changed
  }
  const cancel = () => {
    for (const m of shots) { try { new File(m.path).delete() } catch { /* already gone */ } }
    setSubject(''); setPickedUid(null); setNotes(''); setShots([]); setPicked(false); setNear([]); setKind('observation')
    if (fromStory) toStory()
  }
  // Back keeps a note or photos begun (they are still in Log); with none there is nothing to keep.
  useBack(!fromStory ? undefined : notes.trim() || shots.length ? toStory : cancel)

  const save = async () => {
    if (!notes.trim() && shots.length === 0 && !subject.trim())
      return Alert.alert('Add a note, a photo or what it was about.')
    setSaving(true)
    const fix = await getFix()
    saveEntry({
      uid: uid(), at: new Date().toISOString(), kind,
      subject_label: subject.trim() || null, subject_uid: picked ? pickedUid : null, notes: notes.trim() || null,
      lat: fix?.lat ?? null, lon: fix?.lon ?? null, accuracy_m: fix?.acc ?? null, media: shots,
    })
    setSubject('')
    setPickedUid(null)
    setNotes('')
    setShots([])
    setPicked(false)
    setSaving(false)
    refresh()
  }

  return (
    <>
    <DoneBar />
    <FlatList<LogEntry | PhoneRecord>
      {...kb.scroll}
      data={mode === 'moment' ? entries : records.filter((r) => r.kind === mode)}
      keyExtractor={(e) => e.uid}
      keyboardShouldPersistTaps="handled"
      ListHeaderComponent={<>
        <View style={[s.form, s.card, { marginBottom: 12 }]}>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={s.chips}>
            {MODES.map(([m, l]) => (
              <Pressable key={m} onPress={() => setMode(m)} style={({ pressed }) => [s.chip, mode === m && s.chipOn, pressed && { transform: [{ scale: 0.95 }] }]}
                accessibilityRole="tab" accessibilityState={{ selected: mode === m }}>
                <Text style={[s.chipText, { fontWeight: '700' }, mode === m && s.chipTextOn]}>{l}</Text>
              </Pressable>
            ))}
          </ScrollView>
          {mode === 'harvest_lots' && <HarvestForm onSaved={refresh} />}
          {mode === 'work_days' && <WorkForm onSaved={refresh} />}
          {mode === 'expenses' && <MoneyForm onSaved={refresh} />}
          {mode === 'moment' && <>
          <Text style={s.label}>What happened?</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={s.chips}>
            {KINDS.map(([k, l, icon]) => (
              <Pressable key={k} onPress={() => setKind(k)} style={({ pressed }) => [s.chip, kind === k && s.chipOn, pressed && { transform: [{ scale: 0.95 }] }]}
                accessibilityRole="button" accessibilityState={{ selected: kind === k }}>
                <Text style={[s.chipText, kind === k && s.chipTextOn]}>{icon}  {l}</Text>
              </Pressable>
            ))}
          </ScrollView>
          <View style={s.rowBetween}>
            <Text style={s.label}>Which plant or place?</Text>
            <Pressable onPress={nearMe} hitSlop={10}><Text style={s.link}>Near me</Text></Pressable>
          </View>
          <TextInput key={asked ?? ''} inputAccessoryViewID={DONE} style={s.input} value={subject}
            onChangeText={(t) => { setSubject(t); setPicked(false); setPickedUid(null) }}
            placeholder="e.g. Black Pepper 12, Mango Grove" placeholderTextColor={c.faint} autoCapitalize="words" />
          {[...near.map((p) => ({ p, hint: u.acc(p.metres) })), ...suggestions.map((p) => ({ p, hint: p.species ?? '' }))]
            .slice(0, 6).map(({ p, hint }) => (
              <Pressable key={p.uid} onPress={() => choose(p.label, p.uid)} style={s.suggest}>
                <Text style={s.suggestText}>{p.label}</Text>
                {hint ? <Text style={s.suggestHint}>{hint}</Text> : null}
              </Pressable>
            ))}
          <Text style={s.label}>Note</Text>
          <TextInput inputAccessoryViewID={DONE} style={[s.input, s.note]} value={notes} onChangeText={setNotes} multiline
            placeholder="What did you see or do?" placeholderTextColor={c.faint} />
          <View style={s.row}>
            <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={() => capture(false)}><Text style={s.btnText}>Photo</Text></Pressable>
            <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={() => capture(true)}><Text style={s.btnText}>Video</Text></Pressable>
            <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={fromGallery}><Text style={s.btnText}>Gallery</Text></Pressable>
          </View>
          {shots.length > 0 && (
            <ScrollView horizontal contentContainerStyle={s.row}>
              {shots.map((m) => m.kind === 'photo'
                ? <Image key={m.uid} source={{ uri: m.path }} style={s.thumb} />
                : <View key={m.uid} style={[s.thumb, s.video]}><Text style={s.videoText}>Video</Text></View>)}
            </ScrollView>
          )}
          <Pressable style={({ pressed }) => [s.save, saving && { opacity: 0.6 }, pressed && s.pressed]} onPress={save} disabled={saving}>
            <Text style={s.saveText}>{saving ? 'Getting GPS…' : 'Save to farm story'}</Text>
          </Pressable>
          {(started || fromStory) && !saving && (
            <Pressable style={({ pressed }) => [s.btn, { alignSelf: 'stretch', alignItems: 'center' }, pressed && s.pressedGhost]} onPress={cancel}
              accessibilityRole="button" accessibilityLabel="Cancel: save nothing">
              <Text style={s.btnText}>Cancel</Text>
            </Pressable>)}
          <Text style={s.hint}>Saved on this phone, even with no signal. Use Sync at home to send it to your computer.</Text>
          </>}
        </View>
        <Text style={[s.cardTitle, { marginTop: 8 }]}>Recent</Text>
      </>}
      renderItem={({ item }) => ('body' in item ? (
        <View style={s.entry}>
          <Text style={s.entryTitle}>{RECORD_NAMES[item.kind][0]}  {recordLine(item)}</Text>
          <Text style={s.entryMeta}>
            {String(item.body.day ?? '')}{item.photo ? ' · photo' : ''} · {item.refused ? 'not taken by the computer' : item.synced ? 'on computer' : 'on phone'}
          </Text>
          {item.refused ? <Text style={[s.hint, { color: c.warn }]}>{item.refused}</Text> : null}
          {!item.synced && (
            <Pressable hitSlop={8} onPress={() => Alert.alert('Take this out?', 'It hasn’t gone to the computer yet.', [{ text: 'Keep it' }, { text: 'Take it out', style: 'destructive', onPress: () => { forgetRecord(item.uid); refresh() } }])}>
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
            {new Date(item.at).toLocaleString()} · {item.lat != null ? `GPS ±${u.acc(item.accuracy_m ?? 0)}` : 'no GPS'}
            {item.media.length ? ` · ${item.media.length} media` : ''} · {item.synced ? 'on computer' : 'on phone'}
          </Text>
          {item.notes ? <Text style={s.body}>{item.notes}</Text> : null}
        </View>
      ))}
      ListEmptyComponent={<Text style={s.hint}>Nothing logged yet.</Text>}
      contentContainerStyle={{ padding: 16, paddingBottom: 48 + kb.inset }}
    />
    </>
  )
}
