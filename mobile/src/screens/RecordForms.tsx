// Harvests, work days and money, written in the field: the same registers as the computer's Harvests, Labour and Money
// pages. Kept on the phone and sent at the next sync; the computer works out wages and lot codes as it always does.
import { DONE } from '../ui/DoneBar'
import { useEffect, useMemo, useState } from 'react'
import { Alert, Image, Pressable, ScrollView, Text, TextInput, View } from 'react-native'
import { farmMap, getSetting, saveRecord, type RecordKind } from '../db'
import { usePalette } from '../theme'
import { appStyles } from '../ui/styles'
import { chooseShots, dropFile, pendingShot, shoot, type Shot } from '../lib/photos'
import { readMoney, readNumber } from '../lib/number.ts'
import { useDraft } from '../lib/draft'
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

const yesterday = () => shiftDay(today(), -1)   // the phone's own day (UTC's is yesterday before 5:30 in India)
/** A typed number: null when the box is empty, undefined (after saying so) when what is typed can't be read. */
const num = (t: string, what: string, like: string, read = readNumber): number | null | undefined => {
  if (!t.trim()) return null
  const v = read(t)
  if (v == null) { Alert.alert(`Check ${what}`, `“${t.trim()}” isn’t a number the app can read. Write it like ${like}.`); return undefined }
  return v
}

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

/** The day it happened: null is today, so a form left open over midnight doesn't keep yesterday. */
function Day({ s, c, day, set }: { s: S; c: ReturnType<typeof usePalette>; day: string | null; set: (d: string | null) => void }) {
  const [cal, setCal] = useState(false)
  const on = day ?? today()
  const other = on !== today() && on !== yesterday()
  const pick = (d: string) => set(d === today() ? null : d)
  return (
    <>
      <Text style={s.label}>Day</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
        {([[today(), 'Today'], [yesterday(), 'Yesterday']] as const).map(([v, l]) => (
          <Pressable key={l} onPress={() => pick(v)} accessibilityRole="button" accessibilityState={{ selected: on === v }} style={[s.chip, on === v && s.chipOn]}>
            <Text style={[s.chipText, on === v && s.chipTextOn]}>{l}</Text>
          </Pressable>))}
        <Pressable onPress={() => setCal(true)} accessibilityRole="button" accessibilityLabel="Choose the day on a calendar" style={[s.chip, other && s.chipOn]}>
          <Text style={[s.chipText, other && s.chipTextOn]}>📅 {other ? sayDay(on) : 'Another day'}</Text>
        </Pressable>
      </View>
      <DayCalendar c={c} open={cal} day={on} max={today()} onPick={pick} onClose={() => setCal(false)} />
    </>
  )
}

/** The form's photo: kept in its draft, also when Android closes the app while the camera is open. */
function usePhoto(owner: string, photo: Shot | null, put: (m: Shot | null) => void) {
  useEffect(() => { void pendingShot(owner, 'media').then((m) => { if (m) put(m) }) }, [])   // eslint-disable-line react-hooks/exhaustive-deps
  const take = async (camera: boolean) => {
    const m = camera ? await shoot(owner, 'media') : (await chooseShots('media', false))[0]
    if (m) put(m)
  }
  return { photo, drop: () => { if (photo) dropFile(photo.path); put(null) }, take }
}

function PhotoRow({ s, label, ph }: { s: S; label: string; ph: ReturnType<typeof usePhoto> }) {
  return (
    <>
      <View style={s.row}>
        <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={() => ph.take(true)}><Text style={s.btnText}>{label}</Text></Pressable>
        <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} onPress={() => ph.take(false)}><Text style={s.btnText}>From photos</Text></Pressable>
      </View>
      {ph.photo && (
        <Pressable onPress={ph.drop} accessibilityRole="button" accessibilityLabel="Remove the photo">
          <Image source={{ uri: ph.photo.path }} style={[s.thumb, { width: 110, height: 110 }]} />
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
      <Text style={s.hint}>Kept on this phone, even with no signal. It goes to the farm’s registers at the next sync.</Text>
    </>
  )
}

// ---------------------------------------------------------------- a harvest lot
const FATES: [string, string][] = [['sold', 'Sold'], ['kept', 'Kept'], ['processed', 'Processed'], ['given', 'Given'], ['lost', 'Lost']]

type Harvest = { day: string | null; crop: string; chosen: { uid: string; name: string }[]; kg: string; count: string; fate: string; notes: string; photo: Shot | null }
const HARVEST: Harvest = { day: null, crop: '', chosen: [], kg: '', count: '', fate: 'sold', notes: '', photo: null }
type Props = { n: number; onSaved: (words: string) => void }   // n: goes up when the farm's lists may have changed

export function HarvestForm({ n, onSaved }: Props) {
  const c = usePalette(); const s = useMemo(() => appStyles(c), [c])
  const pl = useMemo(() => places(), [n])   // eslint-disable-line react-hooks/exhaustive-deps
  const [d, set, clear] = useDraft('log.harvest', HARVEST)
  const { crop, chosen, kg, count, fate, notes } = d
  const [q, setQ] = useState('')
  const ph = usePhoto('harvest', d.photo, (photo) => set({ photo }))
  const crops = (pl.crops ?? []).filter((x) => !crop || x.toLowerCase().includes(crop.toLowerCase())).slice(0, 8)
  const words = q.trim().toLowerCase().replace('#', ' ').split(/\s+/).filter(Boolean)
  const hits = words.length ? (pl.plants ?? []).filter((p) => !chosen.some((x) => x.uid === p.uid) && words.every((w) => (/^\d+$/.test(w) ? new RegExp(`(^|\\D)${w}(\\D|$)`) : { test: (t: string) => t.includes(w) }).test(`${p.name} ${p.kind ?? ''}`.toLowerCase()))) : []
  const plantHits = hits.slice(0, 5)

  const save = () => {
    if (!crop.trim()) return Alert.alert('What was harvested?')
    const weight = num(kg, 'the kilos', '2.5'), many = num(count, 'how many', '40')
    if (weight === undefined || many === undefined) return
    if (!weight && !many) return Alert.alert('How much?', 'Say the kilos, or how many.')
    saveRecord('harvest_lots', {
      day: d.day ?? today(), crop: crop.trim(), weight_kg: weight, count: many == null ? null : Math.round(many), fate, notes: notes.trim() || null,
      ...(chosen.length ? { attrs: { plants: chosen.map((x) => x.uid) } } : {}),
    }, d.photo?.path ?? null)
    clear(); setQ('')
    onSaved('Harvest saved')
  }
  return (
    <View style={s.form}>
      <Day s={s} c={c} day={d.day} set={(day) => set({ day })} />
      <Text style={s.label}>Crop</Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={crop} onChangeText={(t) => set({ crop: t })} placeholder="Pepper, coffee, avocado…" placeholderTextColor={c.faint} autoCapitalize="words" />
      {crops.length > 0 && crops[0] !== crop && <Choice s={s} items={crops.map((x) => [x, x] as [string, string])} on={crop} set={(t) => set({ crop: t })} />}
      <Text style={s.label}>From which plants? <Text style={s.hint}>(if you know)</Text></Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={q} onChangeText={setQ} placeholder="A plant's name or number" placeholderTextColor={c.faint} />
      {plantHits.map((p) => (
        <Pressable key={p.uid} style={s.suggest} onPress={() => { set((o) => ({ chosen: [...o.chosen, { uid: p.uid, name: p.name }], ...(!o.crop && p.kind ? { crop: p.kind } : {}) })); setQ('') }}>
          <Text style={s.suggestText}>{p.name}</Text>
        </Pressable>
      ))}
      {hits.length > plantHits.length && <Text style={s.hint}>{hits.length - plantHits.length} more: type its number too.</Text>}
      {chosen.length > 0 && <Choice s={s} items={chosen.map((x) => [x.uid, `${x.name}  ✕`] as [string, string])} on={null} set={(u) => set((o) => ({ chosen: o.chosen.filter((y) => y.uid !== u) }))} />}
      <View style={s.row}>
        <View style={{ flex: 1 }}><Text style={s.label}>Kilos</Text><TextInput inputAccessoryViewID={DONE} style={s.input} value={kg} onChangeText={(t) => set({ kg: t })} keyboardType="decimal-pad" placeholder="2.5" placeholderTextColor={c.faint} /></View>
        <View style={{ flex: 1 }}><Text style={s.label}>Or how many</Text><TextInput inputAccessoryViewID={DONE} style={s.input} value={count} onChangeText={(t) => set({ count: t })} keyboardType="number-pad" placeholder="40" placeholderTextColor={c.faint} /></View>
      </View>
      <Text style={s.label}>Where it went</Text>
      <Choice s={s} items={FATES} on={fate} set={(t) => set({ fate: t })} />
      <Text style={s.label}>Note</Text>
      <TextInput inputAccessoryViewID={DONE} style={[s.input, s.note]} value={notes} onChangeText={(t) => set({ notes: t })} multiline placeholder="Grade, who bought it…" placeholderTextColor={c.faint} />
      <PhotoRow s={s} label="Photo of it" ph={ph} />
      <Save s={s} label="Save the harvest" onPress={save} />
    </View>
  )
}

// ---------------------------------------------------------------- a day's work
type Work = { day: string | null; who: string | null; person: string; task: string; areas: string[]; howLong: 'day' | 'half' | 'hours'; hours: string; notes: string; photo: Shot | null }
const WORK: Work = { day: null, who: null, person: '', task: '', areas: [], howLong: 'day', hours: '', notes: '', photo: null }

export function WorkForm({ n, onSaved }: Props) {
  const c = usePalette(); const s = useMemo(() => appStyles(c), [c])
  const pl = useMemo(() => places(), [n])   // eslint-disable-line react-hooks/exhaustive-deps
  const blocks = (pl.areas ?? []).filter((a) => a.name && a.layer !== 'land')
  const [d, set, clear] = useDraft('log.work', WORK)      // who: a worker's uid; person: or someone new, by name
  const { who, person, task, areas, howLong, hours, notes } = d
  const ph = usePhoto('work', d.photo, (photo) => set({ photo }))

  const save = () => {
    if (!who && !person.trim()) return Alert.alert('Who worked?')
    const h = howLong === 'hours' ? num(hours, 'the hours', '4') : null
    if (h === undefined) return
    if (howLong === 'hours' && (!h || h > 24)) return Alert.alert('How many hours?', 'Between 1 and 24.')
    saveRecord('work_days', {
      day: d.day ?? today(), ...(who ? { worker_uid: who } : { person: person.trim() }), task: task.trim() || null, notes: notes.trim() || null,
      ...(howLong === 'hours' ? { hours: h } : { days: howLong === 'half' ? 0.5 : 1 }),
      ...(areas.length ? { attrs: { areas } } : {}),
    }, d.photo?.path ?? null)
    clear()
    onSaved('Work day saved')
  }
  return (
    <View style={s.form}>
      <Day s={s} c={c} day={d.day} set={(day) => set({ day })} />
      <Text style={s.label}>Who</Text>
      {(pl.workers ?? []).length > 0
        ? <Choice s={s} items={(pl.workers ?? []).map((w) => [w.uid, w.name] as [string, string])} on={who} set={(u) => set({ who: u === who ? null : u, person: '' })} />
        : <Text style={s.hint}>{farmMap('places') ? 'No people on the computer’s Labour page yet.' : getSetting('last_sync_at') ? 'The list of people didn’t come with the last sync. It is tried again at the next one.' : 'Sync once to bring the people from the computer’s Labour page.'}</Text>}
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={person} onChangeText={(t) => set({ person: t, who: null })} placeholder="Or someone new: their name" placeholderTextColor={c.faint} autoCapitalize="words" />
      <Text style={s.label}>What they did</Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={task} onChangeText={(t) => set({ task: t })} placeholder="Weeding, pepper picking, mulching…" placeholderTextColor={c.faint} />
      <Text style={s.label}>How long</Text>
      <Choice s={s} items={[['day', 'A day'], ['half', 'Half a day'], ['hours', 'Hours']]} on={howLong} set={(x) => set({ howLong: x })} />
      {howLong === 'hours' && <TextInput inputAccessoryViewID={DONE} style={s.input} value={hours} onChangeText={(t) => set({ hours: t })} keyboardType="decimal-pad" placeholder="4" placeholderTextColor={c.faint} />}
      {blocks.length > 0 && (
        <>
          <Text style={s.label}>Where <Text style={s.hint}>(one or more)</Text></Text>
          <Choice s={s} items={blocks.map((a) => [a.uid, (areas.includes(a.uid) ? '✓ ' : '') + a.name] as [string, string])} on={null}
            set={(u) => set((o) => ({ areas: o.areas.includes(u) ? o.areas.filter((y) => y !== u) : [...o.areas, u] }))} />
        </>
      )}
      <Text style={s.label}>Note</Text>
      <TextInput inputAccessoryViewID={DONE} style={[s.input, s.note]} value={notes} onChangeText={(t) => set({ notes: t })} multiline placeholder="Anything to remember" placeholderTextColor={c.faint} />
      <PhotoRow s={s} label="Photo of the work" ph={ph} />
      <Text style={s.hint}>The pay is worked out on the computer from their rate on that day.</Text>
      <Save s={s} label="Save the work day" onPress={save} />
    </View>
  )
}

// ---------------------------------------------------------------- money spent or earned
type Money = { day: string | null; kind: 'expense' | 'sale'; amount: string; what: string; cat: string | null; supplier: string; notes: string; photo: Shot | null }
const MONEY: Money = { day: null, kind: 'expense', amount: '', what: '', cat: null, supplier: '', notes: '', photo: null }

export function MoneyForm({ n, onSaved }: Props) {
  const c = usePalette(); const s = useMemo(() => appStyles(c), [c])
  const pl = useMemo(() => places(), [n])   // eslint-disable-line react-hooks/exhaustive-deps
  const [d, set, clear] = useDraft('log.money', MONEY)
  const { kind, amount, what, cat, supplier, notes } = d
  const ph = usePhoto('money', d.photo, (photo) => set({ photo }))
  const cats = (pl.categories?.[kind] ?? []).map((x) => [x, x] as [string, string])

  const save = () => {
    const a = num(amount, 'the amount', '1,250', readMoney)
    if (a === undefined) return
    if (!a) return Alert.alert('How much?')
    if (!what.trim()) return Alert.alert(kind === 'sale' ? 'What was sold?' : 'What was it for?')
    saveRecord('expenses', { day: d.day ?? today(), kind, amount: a, what: what.trim(), category: cat, supplier: supplier.trim() || null, notes: notes.trim() || null }, d.photo?.path ?? null)
    clear()
    onSaved(kind === 'sale' ? 'Sale saved' : 'Expense saved')
  }
  return (
    <View style={s.form}>
      <Choice s={s} items={[['expense', 'Spent'], ['sale', 'Sold or earned']]} on={kind} set={(k) => set({ kind: k, cat: null })} />
      <Day s={s} c={c} day={d.day} set={(day) => set({ day })} />
      <Text style={s.label}>Amount</Text>
      <TextInput inputAccessoryViewID={DONE} style={[s.input, { fontSize: 22 }]} value={amount} onChangeText={(t) => set({ amount: t })} keyboardType="decimal-pad" placeholder="0" placeholderTextColor={c.faint} />
      <Text style={s.label}>{kind === 'sale' ? 'What was sold' : 'What for'}</Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={what} onChangeText={(t) => set({ what: t })} placeholder={kind === 'sale' ? '10 kg pepper' : 'Neem cake, 2 bags'} placeholderTextColor={c.faint} />
      {cats.length > 0 && <><Text style={s.label}>Kind</Text><Choice s={s} items={cats} on={cat} set={(v) => set({ cat: v === cat ? null : v })} /></>}
      <Text style={s.label}>{kind === 'sale' ? 'Bought by' : 'From'}</Text>
      <TextInput inputAccessoryViewID={DONE} style={s.input} value={supplier} onChangeText={(t) => set({ supplier: t })} placeholder="Shop or person" placeholderTextColor={c.faint} autoCapitalize="words" />
      <Text style={s.label}>Note</Text>
      <TextInput inputAccessoryViewID={DONE} style={[s.input, s.note]} value={notes} onChangeText={(t) => set({ notes: t })} multiline placeholderTextColor={c.faint} />
      <PhotoRow s={s} label="Photo of the bill" ph={ph} />
      <Save s={s} label={kind === 'sale' ? 'Save the sale' : 'Save the expense'} onPress={save} />
    </View>
  )
}

export const RECORD_NAMES: Record<RecordKind, [string, string]> = { harvest_lots: ['🧺', 'Harvest'], work_days: ['👷', 'Work day'], expenses: ['💰', 'Money'], plant_edit: ['✏️', 'Plant'] }
