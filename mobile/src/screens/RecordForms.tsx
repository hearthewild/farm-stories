// Harvests, work days and money, written in the field: the same registers as the computer's Harvests, Labour and Money
// pages. Kept on the phone and sent at the next sync; the computer works out wages and lot codes as it always does.
import { DONE } from '../ui/DoneBar'
import { useMemo, useState } from 'react'
import { Alert, Image, Pressable, ScrollView, Text, TextInput, View } from 'react-native'
import * as ImagePicker from 'expo-image-picker'
import { Directory, File, Paths } from 'expo-file-system'
import { farmMap, saveRecord, uid, type RecordKind } from '../db'
import { usePalette } from '../theme'
import { appStyles } from '../ui/styles'
import { cannotSend } from '../lib/pick'
import { DayCalendar } from '../ui/DayCalendar'
import { sayDay, shiftDay, today } from '../ui/formBits'

export type Places = {
  areas?: { uid: string; name: string | null; layer: string }[]
  crops?: string[]
  workers?: { uid: string; name: string; day_wage: number | null }[]
  plants?: { uid: string; name: string; kind: string | null; area_uid: string | null }[]
  categories?: { expense?: string[]; sale?: string[] }
}
export const places = (): Places => farmMap<Places>('places') ?? {}

const dir = new Directory(Paths.document, 'media')
const yesterday = () => shiftDay(today(), -1)   // the phone's own day (UTC's is yesterday before 5:30 in India)
const num = (t: string) => { const v = parseFloat(t.replace(',', '.')); return isNaN(v) ? null : v }

type S = ReturnType<typeof appStyles>

function Choice<T extends string>({ s, items, on, set }: { s: S; items: [T, string][]; on: T | null; set: (v: T) => void }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={s.chips} keyboardShouldPersistTaps="handled">
      {items.map(([v, l]) => (
        <Pressable key={v} onPress={() => set(v)} accessibilityRole="button" accessibilityState={{ selected: on === v }}
          style={({ pressed }) => [s.chip, on === v && s.chipOn, pressed && { transform: [{ scale: 0.95 }] }]}>
          <Text style={[s.chipText, on === v && s.chipTextOn]}>{l}</Text>
        </Pressable>
      ))}
    </ScrollView>
  )
}

function Day({ s, c, day, set }: { s: S; c: ReturnType<typeof usePalette>; day: string; set: (d: string) => void }) {
  const [cal, setCal] = useState(false)
  const other = day !== today() && day !== yesterday()
  return (
    <>
      <Text style={s.label}>Day</Text>
      <View style={[s.row, { marginTop: 0, alignItems: 'center' }]}>
        <Choice s={s} items={[[today(), 'Today'], [yesterday(), 'Yesterday']]} on={day} set={set} />
        <Pressable onPress={() => setCal(true)} accessibilityRole="button" accessibilityLabel="Choose the day on a calendar"
          style={[s.input, { flex: 1, justifyContent: 'center' }, other && { borderColor: c.brand }]}>
          <Text style={{ color: other ? c.ink : c.brand, fontSize: 15 }}>📅 {other ? sayDay(day) : 'Another day…'}</Text>
        </Pressable>
      </View>
      <DayCalendar c={c} open={cal} day={day} max={today()} onPick={set} onClose={() => setCal(false)} />
    </>
  )
}

function usePhoto() {
  const [photo, setPhoto] = useState<string | null>(null)
  const take = async (camera: boolean) => {
    const perm = camera ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync()
    if (!perm.granted) return Alert.alert(camera ? 'Farm Stories needs the camera for this.' : 'Farm Stories needs your photos for this.')
    const r = camera ? await ImagePicker.launchCameraAsync({ quality: 0.7 }) : await ImagePicker.launchImageLibraryAsync({ quality: 0.7, mediaTypes: ['images'] })
    if (r.canceled || !r.assets?.[0]) return
    const no = cannotSend(r.assets[0])
    if (no) return Alert.alert('Not added', no)
    if (!dir.exists) dir.create({ intermediates: true })
    const src = r.assets[0].uri
    const dest = new File(dir, `${uid()}.${(src.split('?')[0].split('.').pop() || 'jpg').toLowerCase()}`)
    new File(src).copy(dest)
    setPhoto(dest.uri)
  }
  return { photo, setPhoto, take }
}

function PhotoRow({ s, label, ph }: { s: S; label: string; ph: ReturnType<typeof usePhoto> }) {
  return (
    <>
      <View style={s.row}>
        <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={() => ph.take(true)}><Text style={s.btnText}>{label}</Text></Pressable>
        <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={() => ph.take(false)}><Text style={s.btnText}>From photos</Text></Pressable>
      </View>
      {ph.photo && (
        <Pressable onPress={() => ph.setPhoto(null)} accessibilityLabel="Remove the photo">
          <Image source={{ uri: ph.photo }} style={[s.thumb, { width: 110, height: 110 }]} />
          <Text style={s.hint}>Tap to take it away</Text>
        </Pressable>
      )}
    </>
  )
}

function Save({ s, label, onPress }: { s: S; label: string; onPress: () => void }) {
  return (
    <>
      <Pressable style={({ pressed }) => [s.save, pressed && s.pressed]} onPress={onPress} accessibilityRole="button"><Text style={s.saveText}>{label}</Text></Pressable>
      <Text style={s.hint}>Kept on this phone, even with no signal. It goes to your computer’s registers at the next sync.</Text>
    </>
  )
}

const okDay = (d: string) => /^\d{4}-\d{2}-\d{2}$/.test(d) || (Alert.alert('Write the day as 2026-12-10.'), false)

// ---------------------------------------------------------------- a harvest lot
const FATES: [string, string][] = [['sold', 'Sold'], ['kept', 'Kept'], ['processed', 'Processed'], ['given', 'Given'], ['lost', 'Lost']]

export function HarvestForm({ onSaved }: { onSaved: () => void }) {
  const c = usePalette(); const s = useMemo(() => appStyles(c), [c])
  const pl = useMemo(() => places(), [])
  const [day, setDay] = useState(today())
  const [crop, setCrop] = useState('')
  const [q, setQ] = useState('')
  const [chosen, setChosen] = useState<{ uid: string; name: string }[]>([])
  const [kg, setKg] = useState('')
  const [count, setCount] = useState('')
  const [fate, setFate] = useState<string>('sold')
  const [notes, setNotes] = useState('')
  const ph = usePhoto()
  const crops = (pl.crops ?? []).filter((x) => !crop || x.toLowerCase().includes(crop.toLowerCase())).slice(0, 8)
  const plantHits = q.trim() ? (pl.plants ?? []).filter((p) => p.name.toLowerCase().includes(q.trim().toLowerCase()) && !chosen.some((x) => x.uid === p.uid)).slice(0, 5) : []

  const save = () => {
    if (!crop.trim()) return Alert.alert('What was harvested?')
    if (!okDay(day)) return
    if (num(kg) == null && num(count) == null) return Alert.alert('Say how much: kilos or how many.')
    saveRecord('harvest_lots', {
      day, crop: crop.trim(), weight_kg: num(kg), count: count ? Math.round(num(count) ?? 0) : null, fate, notes: notes.trim() || null,
      ...(chosen.length ? { attrs: { plants: chosen.map((x) => x.uid) } } : {}),
    }, ph.photo)
    setCrop(''); setKg(''); setCount(''); setNotes(''); setChosen([]); ph.setPhoto(null)
    onSaved()
  }
  return (
    <View style={s.form}>
      <Day s={s} c={c} day={day} set={setDay} />
      <Text style={s.label}>Crop</Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={crop} onChangeText={setCrop} placeholder="Pepper, coffee, avocado…" placeholderTextColor={c.faint} autoCapitalize="words" />
      {crops.length > 0 && crops[0] !== crop && <Choice s={s} items={crops.map((x) => [x, x] as [string, string])} on={crop} set={setCrop} />}
      <Text style={s.label}>From which plants? <Text style={s.hint}>(if you know)</Text></Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={q} onChangeText={setQ} placeholder="A plant's name or number" placeholderTextColor={c.faint} />
      {plantHits.map((p) => (
        <Pressable key={p.uid} style={s.suggest} onPress={() => { setChosen((x) => [...x, { uid: p.uid, name: p.name }]); setQ(''); if (!crop && p.kind) setCrop(p.kind) }}>
          <Text style={s.suggestText}>{p.name}</Text>
        </Pressable>
      ))}
      {chosen.length > 0 && <Choice s={s} items={chosen.map((x) => [x.uid, `${x.name}  ✕`] as [string, string])} on={null} set={(u) => setChosen((x) => x.filter((y) => y.uid !== u))} />}
      <View style={s.row}>
        <View style={{ flex: 1 }}><Text style={s.label}>Kilos</Text><TextInput inputAccessoryViewID={DONE} style={s.input} value={kg} onChangeText={setKg} keyboardType="decimal-pad" placeholder="2.5" placeholderTextColor={c.faint} /></View>
        <View style={{ flex: 1 }}><Text style={s.label}>Or how many</Text><TextInput inputAccessoryViewID={DONE} style={s.input} value={count} onChangeText={setCount} keyboardType="number-pad" placeholder="40" placeholderTextColor={c.faint} /></View>
      </View>
      <Text style={s.label}>Where it went</Text>
      <Choice s={s} items={FATES} on={fate} set={setFate} />
      <Text style={s.label}>Note</Text>
      <TextInput inputAccessoryViewID={DONE} style={[s.input, s.note]} value={notes} onChangeText={setNotes} multiline placeholder="Grade, who bought it…" placeholderTextColor={c.faint} />
      <PhotoRow s={s} label="Photo of it" ph={ph} />
      <Save s={s} label="Save the harvest" onPress={save} />
    </View>
  )
}

// ---------------------------------------------------------------- a day's work
export function WorkForm({ onSaved }: { onSaved: () => void }) {
  const c = usePalette(); const s = useMemo(() => appStyles(c), [c])
  const pl = useMemo(() => places(), [])
  const blocks = (pl.areas ?? []).filter((a) => a.name && a.layer !== 'land')
  const [day, setDay] = useState(today())
  const [who, setWho] = useState<string | null>(null)        // a worker's uid
  const [person, setPerson] = useState('')                   // or someone new, by name
  const [task, setTask] = useState('')
  const [areas, setAreas] = useState<string[]>([])
  const [howLong, setHowLong] = useState<'day' | 'half' | 'hours'>('day')
  const [hours, setHours] = useState('')
  const [notes, setNotes] = useState('')
  const ph = usePhoto()

  const save = () => {
    if (!who && !person.trim()) return Alert.alert('Who worked?')
    if (!okDay(day)) return
    if (howLong === 'hours' && !num(hours)) return Alert.alert('How many hours?')
    saveRecord('work_days', {
      day, ...(who ? { worker_uid: who } : { person: person.trim() }), task: task.trim() || null, notes: notes.trim() || null,
      ...(howLong === 'hours' ? { hours: num(hours) } : { days: howLong === 'half' ? 0.5 : 1 }),
      ...(areas.length ? { attrs: { areas } } : {}),
    }, ph.photo)
    setWho(null); setPerson(''); setTask(''); setAreas([]); setHours(''); setNotes(''); ph.setPhoto(null)
    onSaved()
  }
  return (
    <View style={s.form}>
      <Day s={s} c={c} day={day} set={setDay} />
      <Text style={s.label}>Who</Text>
      {(pl.workers ?? []).length > 0
        ? <Choice s={s} items={(pl.workers ?? []).map((w) => [w.uid, w.name] as [string, string])} on={who} set={(u) => { setWho(u === who ? null : u); setPerson('') }} />
        : <Text style={s.hint}>Sync once to bring the people from the computer’s Labour page.</Text>}
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={person} onChangeText={(t) => { setPerson(t); setWho(null) }} placeholder="Or someone new: their name" placeholderTextColor={c.faint} autoCapitalize="words" />
      <Text style={s.label}>What they did</Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={task} onChangeText={setTask} placeholder="Weeding, pepper picking, mulching…" placeholderTextColor={c.faint} />
      <Text style={s.label}>How long</Text>
      <Choice s={s} items={[['day', 'A day'], ['half', 'Half a day'], ['hours', 'Hours']]} on={howLong} set={setHowLong} />
      {howLong === 'hours' && <TextInput inputAccessoryViewID={DONE} style={s.input} value={hours} onChangeText={setHours} keyboardType="decimal-pad" placeholder="4" placeholderTextColor={c.faint} />}
      {blocks.length > 0 && (
        <>
          <Text style={s.label}>Where <Text style={s.hint}>(one or more)</Text></Text>
          <Choice s={s} items={blocks.map((a) => [a.uid, (areas.includes(a.uid) ? '✓ ' : '') + a.name] as [string, string])} on={null}
            set={(u) => setAreas((x) => (x.includes(u) ? x.filter((y) => y !== u) : [...x, u]))} />
        </>
      )}
      <Text style={s.label}>Note</Text>
      <TextInput inputAccessoryViewID={DONE} style={[s.input, s.note]} value={notes} onChangeText={setNotes} multiline placeholder="Anything to remember" placeholderTextColor={c.faint} />
      <PhotoRow s={s} label="Photo of the work" ph={ph} />
      <Text style={s.hint}>The pay is worked out on the computer from their rate on that day.</Text>
      <Save s={s} label="Save the work day" onPress={save} />
    </View>
  )
}

// ---------------------------------------------------------------- money spent or earned
export function MoneyForm({ onSaved }: { onSaved: () => void }) {
  const c = usePalette(); const s = useMemo(() => appStyles(c), [c])
  const pl = useMemo(() => places(), [])
  const [day, setDay] = useState(today())
  const [kind, setKind] = useState<'expense' | 'sale'>('expense')
  const [amount, setAmount] = useState('')
  const [what, setWhat] = useState('')
  const [cat, setCat] = useState<string | null>(null)
  const [supplier, setSupplier] = useState('')
  const [notes, setNotes] = useState('')
  const ph = usePhoto()
  const cats = (pl.categories?.[kind] ?? []).map((x) => [x, x] as [string, string])

  const save = () => {
    const a = num(amount)
    if (a == null || a < 0) return Alert.alert('How much?')
    if (!okDay(day)) return
    if (!what.trim()) return Alert.alert(kind === 'sale' ? 'What was sold?' : 'What was it for?')
    saveRecord('expenses', { day, kind, amount: a, what: what.trim(), category: cat, supplier: supplier.trim() || null, notes: notes.trim() || null }, ph.photo)
    setAmount(''); setWhat(''); setCat(null); setSupplier(''); setNotes(''); ph.setPhoto(null)
    onSaved()
  }
  return (
    <View style={s.form}>
      <Choice s={s} items={[['expense', 'Spent'], ['sale', 'Sold or earned']]} on={kind} set={(k) => { setKind(k); setCat(null) }} />
      <Day s={s} c={c} day={day} set={setDay} />
      <Text style={s.label}>Amount</Text>
      <TextInput inputAccessoryViewID={DONE} style={[s.input, { fontSize: 22 }]} value={amount} onChangeText={setAmount} keyboardType="decimal-pad" placeholder="0" placeholderTextColor={c.faint} />
      <Text style={s.label}>{kind === 'sale' ? 'What was sold' : 'What for'}</Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={what} onChangeText={setWhat} placeholder={kind === 'sale' ? '10 kg pepper' : 'Neem cake, 2 bags'} placeholderTextColor={c.faint} />
      {cats.length > 0 && <><Text style={s.label}>Kind</Text><Choice s={s} items={cats} on={cat} set={(v) => setCat(v === cat ? null : v)} /></>}
      <Text style={s.label}>{kind === 'sale' ? 'Bought by' : 'From'}</Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={supplier} onChangeText={setSupplier} placeholder="Shop or person" placeholderTextColor={c.faint} autoCapitalize="words" />
      <Text style={s.label}>Note</Text>
      <TextInput inputAccessoryViewID={DONE} style={[s.input, s.note]} value={notes} onChangeText={setNotes} multiline placeholderTextColor={c.faint} />
      <PhotoRow s={s} label="Photo of the bill" ph={ph} />
      <Save s={s} label={kind === 'sale' ? 'Save the sale' : 'Save the expense'} onPress={save} />
    </View>
  )
}

export const RECORD_NAMES: Record<RecordKind, [string, string]> = { harvest_lots: ['🧺', 'Harvest'], work_days: ['👷', 'Work day'], expenses: ['₹', 'Money'], plant_edit: ['✏️', 'Plant'] }
