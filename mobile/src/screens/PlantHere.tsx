// "Plant here" on the phone: what the desktop's new-plant form asks, offline. Where it is comes from the GPS or from a
// spot tapped on the map (the GPS never overrides a tapped spot); a climber goes up the nearest free tree; a cutting
// knows its mother plant; a photo goes into its story. Everything waits on the phone until the next sync, when the
// plant goes to the computer before the photo, so the photo finds it.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Image, Modal, Pressable, ScrollView, Text, View } from 'react-native'
import { farmMap, getSetting, localPlants, savePlant, saveEntry, setSetting, uid, type PlantExtra } from '../db'
import { TITLE, type Palette } from '../theme'
import { useKeyboardScroll } from '../ui/keyboard'
import { plantName, plantings } from '../lib/story'
import { chooseShots, dropFile, pendingShot, shoot, type Shot } from '../lib/photos'
import { readDraft, writeDraft } from '../lib/draft'
import { readNumber } from '../lib/number.ts'
import { useT } from '../i18n/index.ts'
import { HeightMeasure } from '../ui/HeightMeasure'
import { useLength } from '../ui/useLength'
import { DayCalendar } from '../ui/DayCalendar'
import { Btn, Chip, Field, metres, noFixWhy, sayDay, shiftDay, steadyFix, stepper, today, waitingWords } from '../ui/formBits'

/** As the desktop says it (app/src/plant/PlantTools.tsx). */
const SOURCES: [string, string][] = [['nursery', 'A nursery'], ['cutting', 'Our own cutting'], ['seed', 'Seed'], ['gift', 'A gift'], ['natural', 'Came up on its own'], ['other', 'Something else']]
const SOURCE_TEXT: Record<string, string> = { nursery: 'A nursery', cutting: 'Our own cutting', seed: 'Seed', gift: 'A gift', natural: 'Natural: came up on its own' }
// which nursery, who gave it, where the seed came from: in the same words the desktop writes ("A nursery: …")
const SOURCE_WHO: Record<string, [string, string]> = { nursery: ['Which nursery', 'its name and town'], gift: ['Who gave it', 'a name'], seed: ['Seed from where', 'optional'] }
const sourceText = (kind: string, who: string) => { const w = who.trim(); if (!w) return SOURCE_TEXT[kind] ?? ''; return kind === 'nursery' ? `A nursery: ${w}` : kind === 'gift' ? `A gift from ${w}` : kind === 'seed' ? `Seed from ${w}` : SOURCE_TEXT[kind] ?? w }
const isClimber = (form?: string | null, layer?: string | null) => /climb/i.test(form ?? '') || /^climber$/i.test(layer ?? '')

export type Spot = { lon: number; lat: number; acc: number | null }
export type PlantDraft = {
  where: 'gps' | 'map'; at: Spot | null
  what: string; variety: string; count: string; day: string; from: string; fromText: string; fromWho?: string; mother: string
  /** a plant the farm already has but not on the map: this spot is where it stands (nothing new is made) */
  place?: string
  support: string | null    // null: not chosen yet (the nearest free tree is picked); '' no tree
  height: string; look: '' | 'Healthy' | 'Stressed'; name: string; notes: string
  photo: { uid: string; path: string } | null
}

/** A new form: GPS or the map, as this phone did last time. */
export const newDraft = (): PlantDraft => ({
  where: getSetting('plant.where') === 'map' ? 'map' : 'gps', at: null,
  what: '', variety: '', count: '1', day: today(), from: '', fromText: '', mother: '', support: null,
  height: '', look: '', name: '', notes: '', photo: null,
})

// The form being filled is kept on the phone as it changes (lib/draft.ts). Android may close the app while the camera
// is open (a phone short of memory, or on a call); it then opens afresh, and the map brings the form back with what was
// typed, and the photo just taken (15 Dec: a plant was saved without its photo). Back and Cancel ask first.
const DRAFT_KEY = 'plant'
export const keptDraft = () => readDraft<PlantDraft>(DRAFT_KEY)
export const dropDraft = () => writeDraft(DRAFT_KEY, null)
/** Something was told about the plant, so leaving the form would lose it. */
export const begun = (d: PlantDraft) => !!(d.what.trim() || d.photo || d.notes.trim() || d.name.trim() || d.variety.trim() || d.height.trim() || d.from)

/** Living plants and where they stand (from the last sync's map), for the trees a climber can go up. */
export type Where = Record<string, [number, number]>

export function PlantForm({ c, draft, where, leaveRef, onSave, onCancel, onPick }: {
  c: Palette; draft: PlantDraft; where: Where
  /** what Android's Back does in the sheet: the form's own Cancel, which asks first */
  leaveRef: { current: (() => void) | null }
  onSave: (what: string, at: [number, number]) => void; onCancel: () => void
  /** Close the sheet to tap the spot on the map; the form comes back with this draft. */
  onPick: (d: PlantDraft) => void
}) {
  const u = useLength()
  const kb = useKeyboardScroll()   // the sheet sits above the keyboard; this keeps the box being typed in inside it
  const [d, setD] = useState<PlantDraft>(draft)
  const [cal, setCal] = useState(false)
  const set = (x: Partial<PlantDraft>) => setD((o) => ({ ...o, ...x }))
  const [measuring, setMeasuring] = useState(false)
  const [locating, setLocating] = useState(draft.where === 'gps' && !draft.at)
  const t = useT()
  const [waitWords, setWaitWords] = useState('')
  const stop = useRef(false)       // the form is gone: a late GPS answer says nothing
  useEffect(() => { stop.current = false; return () => { stop.current = true } }, [])
  const ended = useRef(false)      // saved or thrown away: a late change doesn't bring the draft back
  useEffect(() => { if (!ended.current) writeDraft(DRAFT_KEY, d) }, [d])
  const close = () => { ended.current = true; stop.current = true; dropDraft(); if (d.photo) dropFile(d.photo.path); onCancel() }
  const cancel = () => {
    if (!begun(d)) return close()
    Alert.alert(t('leave_form_q'), undefined, [{ text: t('keep_going'), style: 'cancel' }, { text: t('leave'), style: 'destructive', onPress: close }])
  }
  useEffect(() => { leaveRef.current = cancel })

  // GPS: only when chosen, and a fix that comes after the farmer switched to the map is dropped.
  const locate = async (again: boolean) => {
    if (again) setLocating(true)
    setWaitWords('')
    const f = await steadyFix(5, { stop, onWait: (n) => setWaitWords(waitingWords(n)), onBetter: (m) => setWaitWords(t('gps_better', { m: u.acc(m) })) })
    if (stop.current) return
    setLocating(false); setWaitWords('')
    if (!f) { const [head, why] = await noFixWhy(); if (stop.current) return; return Alert.alert(head, `${why} Or pick the spot on the map.`) }
    setD((o) => (o.where === 'gps' ? { ...o, at: f } : o))
  }
  useEffect(() => {   // once, when the form opens on GPS
    if (draft.where !== 'gps' || draft.at) return
    const soon = setTimeout(() => { void locate(false) }, 0)
    return () => clearTimeout(soon)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const useGps = () => { setSetting('plant.where', 'gps'); set({ where: 'gps', at: null }); void locate(true) }
  const useMap = () => { setSetting('plant.where', 'map'); onPick({ ...d, where: 'map', at: d.where === 'map' ? d.at : null }) }

  // The farm's kinds, as the last sync knew them: suggestions while typing, and whether this one climbs.
  const all = useMemo(() => plantings(), [])
  const kinds = useMemo(() => {
    const m = new Map<string, { name: string; form: string | null; layer: string | null }>()
    for (const p of Object.values(all)) {
      const n = p.common_name || p.label
      if (n && !m.has(n.toLowerCase())) m.set(n.toLowerCase(), { name: n, form: p.growth_form ?? null, layer: p.canopy_layer })
    }
    return m
  }, [all])
  const known = kinds.get(d.what.trim().toLowerCase()) ?? null
  const hints = useMemo(() => {
    const t = d.what.trim().toLowerCase()
    if (!t || known) return []
    return [...kinds.values()].filter((k) => k.name.toLowerCase().includes(t)).sort((a, b) => Number(!a.name.toLowerCase().startsWith(t)) - Number(!b.name.toLowerCase().startsWith(t))).slice(0, 6)
  }, [d.what, known, kinds])
  const climber = !!known && isClimber(known.form, known.layer)
  // Plants of this kind the farm has but not on the map (often from farmOS): put one here instead of a new plant.
  const unplaced = useMemo(() => {
    if (!known) return []
    const queued = new Set(localPlants(false).map((p) => p.planting_uid))
    return Object.entries(all).filter(([u, p]) => (p.common_name || p.label || '').toLowerCase() === known.name.toLowerCase()
      && (p.status === 'alive' || p.status === 'planned') && !p.spot_uid && !p.support_uid && !queued.has(u))
      .sort((a, b) => (a[1].number ?? 0) - (b[1].number ?? 0))
  }, [known, all])
  const placing = d.place ? all[d.place] : undefined

  // A climber goes up a tree: living plants within 15 m that don't climb themselves, nearest first.
  const trees = useMemo(() => {
    if (!climber || !d.at) return []
    const here: [number, number] = [d.at.lon, d.at.lat]
    const on = new Map<string, number>()
    for (const p of Object.values(all)) if (p.support_uid && (p.status === 'alive' || p.status === 'planned')) on.set(p.support_uid, (on.get(p.support_uid) ?? 0) + 1)
    return Object.entries(all)
      .filter(([u, p]) => p.status === 'alive' && where[u] && !isClimber(p.growth_form, p.canopy_layer))
      .map(([u, p]) => ({ uid: u, name: plantName(p), m: Math.round(metres(here, where[u]) * 10) / 10, climbers: on.get(u) ?? 0 }))
      .filter((x) => x.m <= 15).sort((a, b) => a.m - b.m).slice(0, 8)
  }, [climber, d.at, all, where])
  const autoTree = (trees.find((x) => !x.climbers && x.m <= 3) ?? trees.find((x) => x.m <= 3))?.uid ?? ''
  const support = d.support ?? autoTree

  // A cutting comes from a plant of the same kind.
  const mothers = useMemo(() => !known ? [] : Object.entries(all)
    .filter(([, p]) => p.status === 'alive' && (p.common_name || p.label) === known.name)
    .map(([u, p]) => ({ uid: u, name: plantName(p) })).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })), [all, known])

  const keep = (m: Shot | null | undefined) => { if (m) setD((o) => { if (o.photo && o.photo.path !== m.path) dropFile(o.photo.path); return { ...o, photo: { uid: m.uid, path: m.path } } }) }
  useEffect(() => { void pendingShot('plant', 'media').then(keep) }, [])
  const camera = async () => keep(await shoot('plant', 'media'))
  const gallery = async () => keep((await chooseShots('media', false))[0])

  const save = () => {
    const what = d.what.trim()
    if (!what) return Alert.alert('What did you plant?')
    if (!d.at) return Alert.alert(d.where === 'gps' ? 'Still finding where you stand' : 'Pick the spot on the map first')
    let height_m: number | undefined
    if (d.height.trim()) {
      height_m = u.metres(d.height)
      if (!isFinite(height_m) || height_m <= 0 || height_m > 80) return Alert.alert(u.unit === 'ft' ? 'Give its height in feet, like 2 (262 at most)' : 'Give its height in metres, like 0.6 (80 at most)')
    }
    const many = d.count.trim() ? readNumber(d.count) : 1
    if (!placing && (many == null || !Number.isInteger(many) || many < 1)) return Alert.alert('How many?', 'A whole number, 1 or more.')
    const source = d.from === 'other' ? d.fromText.trim() : sourceText(d.from, d.fromWho ?? '')
    const extra: PlantExtra = {
      how: d.where === 'map' ? 'tapped' : 'gps', source: source || undefined,
      mother_uid: d.from === 'cutting' && d.mother ? d.mother : undefined,
      ...(climber ? (support ? { support_uid: support } : { support: 'none' as const }) : {}),
      height_m, health: d.look || undefined, nickname: d.name.trim() || undefined,
    }
    if (placing && d.place) {   // the farm's own plant, put on the map: only the spot travels
      savePlant({ planting_uid: d.place, spot_uid: uid(), species: what, variety: null, count: 1, planted_on: placing.planted_on ?? d.day,
        lat: d.at.lat, lon: d.at.lon, accuracy_m: d.at.acc, notes: null, extra: { place: true, how: d.where === 'map' ? 'tapped' : 'gps' } })
      const told = [d.notes.trim(), d.look === 'Stressed' ? 'Looks stressed' : d.look ? 'Looks healthy' : ''].filter(Boolean).join('. ')
      if (d.photo || told || height_m != null)   // what was told about it here is a moment in its story
        saveEntry({ uid: uid(), at: new Date().toISOString(), kind: height_m != null ? 'measured' : 'observation', subject_label: plantName(placing), subject_uid: d.place,
          notes: told || 'Put on the map', lat: d.at.lat, lon: d.at.lon, accuracy_m: d.at.acc, height_m,
          media: d.photo ? [{ uid: d.photo.uid, kind: 'photo', path: d.photo.path }] : [] })
      ended.current = true; dropDraft()
      return onSave(plantName(placing), [d.at.lon, d.at.lat])
    }
    const planting_uid = uid()
    savePlant({ planting_uid, spot_uid: uid(), species: what, variety: d.variety.trim() || null, count: many ?? 1,
      planted_on: d.day, lat: d.at.lat, lon: d.at.lon, accuracy_m: d.at.acc, notes: d.notes.trim() || null, extra })
    if (d.photo)   // its first moment, sent after the plant at sync
      saveEntry({ uid: uid(), at: new Date().toISOString(), kind: 'observation', subject_label: d.name.trim() || what, subject_uid: planting_uid,
        notes: 'When it was planted', lat: d.at.lat, lon: d.at.lon, accuracy_m: d.at.acc, media: [{ uid: d.photo.uid, kind: 'photo', path: d.photo.path }] })
    ended.current = true; dropDraft()
    onSave(d.name.trim() || what, [d.at.lon, d.at.lat])
  }

  const label = { color: c.muted, fontSize: 13 }
  return (
    <View style={{ flexShrink: 1 }}>
    <ScrollView {...kb.scroll} style={{ flexShrink: 1 }} contentContainerStyle={{ gap: 12, paddingBottom: 12 }} keyboardShouldPersistTaps="handled">
      <Text style={{ fontFamily: TITLE, fontSize: 24, color: c.ink }}>Plant here</Text>

      <View style={{ gap: 6 }}>
        <Text style={label}>Where is it?</Text>
        <View style={{ flexDirection: 'row', gap: 8 }}>
          <Chip c={c} on={d.where === 'gps'} label="📡 Where I stand" onPress={useGps} />
          <Chip c={c} on={d.where === 'map'} label="🗺️ A spot on the map" onPress={useMap} />
        </View>
        <Text style={{ color: c.ink, fontSize: 14 }}>
          {d.where === 'gps'
            ? (locating ? (waitWords || 'Finding where you stand… keep still') : d.at ? ((d.at.acc ?? 0) > 15 ? t('gps_rough', { m: u.acc(d.at.acc ?? 0) }) : `Your spot, fixed to ±${u.acc(d.at.acc ?? 0)}.`) : 'No GPS fix yet.')
            : d.at ? 'The spot you picked on the map.' : 'Not picked yet.'}
          {!locating && (d.where === 'map' || !d.at || (d.at.acc ?? 0) > 10) && (
            <Text onPress={d.where === 'map' ? useMap : useGps} style={{ color: c.brand, fontWeight: '600' }}>{d.where === 'map' ? (d.at ? '  Change it' : '  Pick it') : '  Try again'}</Text>)}
        </Text>
      </View>

      <Field c={c} label="What is it?" value={d.what} onChangeText={(t) => set({ what: t, support: null, mother: '', place: undefined })} placeholder="Black pepper, coffee, silver oak…" onFocus={kb.focus} returnKeyType="next" />
      {hints.length > 0 && (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: -4 }}>
          {hints.map((k) => <Chip key={k.name} c={c} on={false} label={k.name} onPress={() => set({ what: k.name, support: null, mother: '' })} />)}
        </View>)}
      {unplaced.length > 0 && (
        <View style={{ gap: 6, padding: 10, borderRadius: 12, backgroundColor: c.wash }}>
          <Text style={{ color: c.ink, fontSize: 14 }}>
            {unplaced.length === 1 ? 'The farm has this one but not on the map. Is this it?' : `The farm has ${unplaced.length} of these not on the map. Is it one of them?`}
          </Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
            {unplaced.map(([u, p]) => <Chip key={u} c={c} on={d.place === u} label={`📍 ${plantName(p)}`} onPress={() => set({ place: d.place === u ? undefined : u })} />)}
            <Chip c={c} on={!d.place} label="No, a new plant" onPress={() => set({ place: undefined })} />
          </View>
          {placing && <Text style={{ color: c.muted, fontSize: 13 }}>Saving puts {plantName(placing)} on the map here. Its day, where it came from and its story stay as the farm has them. A photo, height or note you add goes into its story.</Text>}
        </View>)}
      {d.what.trim() !== '' && !known && farmMap('plantings') !== null && hints.length === 0 && <Text style={{ color: c.muted, fontSize: 13, marginTop: -4 }}>New to the farm: the computer adds it to the plant list.</Text>}

      {climber && !placing && (
        <View style={{ gap: 6 }}>
          <Text style={label}>Climbs on</Text>
          {!d.at ? <Text style={{ color: c.muted }}>Once the spot is known, the trees near it show here.</Text> : (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
              {trees.map((x) => <Chip key={x.uid} c={c} on={support === x.uid} label={`${x.name} · ${u.len(x.m)}${x.climbers ? ` · ${x.climbers} on it` : ''}`} onPress={() => set({ support: x.uid })} />)}
              <Chip c={c} on={support === ''} label="No tree" onPress={() => set({ support: '' })} />
            </View>)}
          {d.at && <Text style={{ color: c.muted, fontSize: 13 }}>{!trees.length ? `No tree within ${u.len(15)}.` : autoTree ? 'The nearest free tree is chosen: change it if it went up another.' : `No tree within ${u.len(3)}, so none is chosen: pick the one it climbs.`}</Text>}
        </View>)}

      <View style={{ gap: 6 }}>
        <Text style={label}>A photo of it</Text>
        {d.photo ? (
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
            <Image source={{ uri: d.photo.path }} style={{ width: 72, height: 72, borderRadius: 10 }} />
            <Text style={{ flex: 1, color: c.muted, fontSize: 13 }}>Goes into its story at the next sync.</Text>
            <Pressable onPress={() => { if (d.photo) dropFile(d.photo.path); set({ photo: null }) }} accessibilityRole="button" accessibilityLabel="Leave the photo out" hitSlop={8}>
              <Text style={{ color: c.warn, fontSize: 15, fontWeight: '600' }}>Remove</Text>
            </Pressable>
          </View>
        ) : (
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Btn c={c} ghost label="📷 Take one" onPress={camera} />
            <Btn c={c} ghost label="🖼️ From the phone" onPress={gallery} />
          </View>)}
      </View>

      {/* a plant the farm has already keeps these as they are: only a new one is asked */}
      {!placing && <>
      <Field c={c} label="Variety (if you know)" value={d.variety} onChangeText={(t) => set({ variety: t })} placeholder="Panniyur 1" onFocus={kb.focus} />
      <Field c={c} label="How many" value={d.count} onChangeText={(t) => set({ count: t })} keyboardType="number-pad" onFocus={kb.focus} style={{ width: 110 }} />

      <View style={{ gap: 4 }}>
        <Text style={label}>Planted on</Text>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
          <Pressable onPress={() => set({ day: shiftDay(d.day, -1) })} accessibilityRole="button" accessibilityLabel="A day earlier" style={({ pressed }) => [stepper(c), pressed && { backgroundColor: c.wash }]}>
            <Text style={{ color: c.ink, fontSize: 20 }}>‹</Text>
          </Pressable>
          <Pressable onPress={() => setCal(true)} accessibilityRole="button" accessibilityLabel="Choose the day on a calendar" style={{ flex: 1, alignItems: 'center', paddingVertical: 6 }}>
            <Text style={{ color: c.ink, fontSize: 16 }}>{d.day === today() ? `Today, ${sayDay(d.day)}` : sayDay(d.day)}</Text>
            <Text style={{ color: c.brand, fontSize: 13 }}>📅 Pick on a calendar</Text>
          </Pressable>
          <Pressable onPress={() => set({ day: shiftDay(d.day, 1) })} disabled={d.day >= today()} accessibilityRole="button" accessibilityLabel="A day later" style={({ pressed }) => [stepper(c), d.day >= today() && { opacity: 0.35 }, pressed && { backgroundColor: c.wash }]}>
            <Text style={{ color: c.ink, fontSize: 20 }}>›</Text>
          </Pressable>
        </View>
        <DayCalendar c={c} open={cal} day={d.day} max={today()} onPick={(x) => set({ day: x })} onClose={() => setCal(false)} title="Planted on" />
        {d.day !== today() && <Pressable onPress={() => set({ day: today() })} accessibilityRole="button"><Text style={{ color: c.brand, fontSize: 14, paddingVertical: 4 }}>Back to today</Text></Pressable>}
      </View>

      <View style={{ gap: 6 }}>
        <Text style={label}>Came from</Text>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
          {SOURCES.map(([k, l]) => <Chip key={k} c={c} on={d.from === k} label={l} onPress={() => set({ from: d.from === k ? '' : k })} />)}
        </View>
        {d.from === 'other' && <Field c={c} label="Where it came from" value={d.fromText} onChangeText={(t) => set({ fromText: t })} onFocus={kb.focus} />}
        {SOURCE_WHO[d.from] && <Field c={c} label={SOURCE_WHO[d.from][0]} value={d.fromWho ?? ''} onChangeText={(t) => set({ fromWho: t })} placeholder={SOURCE_WHO[d.from][1]} onFocus={kb.focus} />}
        {d.from === 'cutting' && (mothers.length ? (
          <View style={{ gap: 6 }}>
            <Text style={label}>Cut from which plant?</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
              {mothers.slice(0, 12).map((m) => <Chip key={m.uid} c={c} on={d.mother === m.uid} label={m.name} onPress={() => set({ mother: d.mother === m.uid ? '' : m.uid })} />)}
            </View>
          </View>) : <Text style={{ color: c.muted, fontSize: 13 }}>{known ? `No living ${known.name} on the farm to cut from.` : 'Say what it is to choose its mother plant.'}</Text>)}
      </View>
      </>}

      <View style={{ flexDirection: 'row', gap: 12, alignItems: 'flex-end' }}>
        <View style={{ gap: 6 }}>
          <Field c={c} label={`Height now (${u.unit})`} value={d.height} onChangeText={(t) => set({ height: t })} keyboardType="decimal-pad" placeholder="optional" onFocus={kb.focus} style={{ width: 120 }} />
          <Pressable onPress={() => setMeasuring(true)} accessibilityRole="button" accessibilityLabel="Measure its height with the camera" hitSlop={6}>
            <Text style={{ color: c.brand, fontWeight: '600', fontSize: 14 }}>📐 Measure it</Text>
          </Pressable>
        </View>
        <View style={{ flex: 1, gap: 6 }}>
          <Text style={label}>How it looks</Text>
          <View style={{ flexDirection: 'row', gap: 6 }}>
            {(['Healthy', 'Stressed'] as const).map((x) => <Chip key={x} c={c} on={d.look === x} label={x} onPress={() => set({ look: d.look === x ? '' : x })} />)}
          </View>
        </View>
      </View>
      {!placing && <Field c={c} label="Its own name (optional)" value={d.name} onChangeText={(t) => set({ name: t })} placeholder="You can name it later" maxLength={60} onFocus={kb.focus} />}
      <Field c={c} label="Note" value={d.notes} onChangeText={(t) => set({ notes: t })} multiline placeholder="With compost, mulched…" onFocus={kb.focus} />
      <Modal visible={measuring} animationType="slide" onRequestClose={() => setMeasuring(false)}>
        <HeightMeasure c={c} name={d.name.trim() || undefined} onCancel={() => setMeasuring(false)} onDone={(m) => { set({ height: u.box(m) }); setMeasuring(false) }} />
      </Modal>
    </ScrollView>
      {/* always in sight: the form is longer than the screen, and Save was found only by scrolling (16 Dec) */}
      {(!d.what.trim() || !d.at) && (
        <Text style={{ color: c.warn, fontSize: 14, marginBottom: 8 }}>{!d.what.trim() ? 'To save it, say what it is.' : locating ? 'Still finding where you stand: wait a moment.' : 'To save it, say where it is.'}</Text>)}
      <View style={{ flexDirection: 'row', gap: 10 }}>
        <Btn c={c} ghost label={t('cancel')} onPress={cancel} />
        <Btn c={c} label="Save the plant" onPress={save} disabled={!d.at || !d.what.trim()} />
      </View>
    </View>
  )
}
