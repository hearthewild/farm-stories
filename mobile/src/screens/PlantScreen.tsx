// One plant's whole story on the phone, as on the computer's map: what it is, how it is doing, and every moment of its
// life, newest first. Read from the last sync, so it works in the field; photos come from the computer when in reach
// and are kept on the phone after that.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Image, Keyboard, Modal, Pressable, ScrollView, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { router } from 'expo-router'
import { usePalette } from '../theme'
import { appStyles } from '../ui/styles'
import { Badge, Chip, Rise } from '../ui/look'
import { age, describe, kindIcon, kindLabel, everyPlant, latestHealth, niceDate, plantName, type Planting } from '../lib/story'
import { photoUri, useLive, useRefresh, useSyncStatus } from '../lib/live'
import { HeightMeasure } from '../ui/HeightMeasure'
import { dayOfStamp, forgetRecord, refusedEdit, removeLocalShape, saveEntry, uid as newUid } from '../db'
import { PlantEdit } from './PlantEdit'
import { useLength } from '../ui/useLength'
import { Btn } from '../ui/formBits'

function Photo({ path, c, live }: { path: string; c: ReturnType<typeof usePalette>; live: boolean }) {
  const [tries, setTries] = useState(0)
  const [uri, setUri] = useState<string | null | undefined>(undefined)
  useEffect(() => { let on = true; photoUri(path).then((u) => { if (on) setUri(u) }); return () => { on = false } }, [path, live, tries])
  if (uri) return <Image source={{ uri }} style={{ width: '100%', aspectRatio: 4 / 3, borderRadius: 14, backgroundColor: c.wash }} resizeMode="cover" accessibilityLabel="A photo from its story" />
  return (
    <Pressable disabled={uri === undefined || !live} onPress={() => { setUri(undefined); setTries((n) => n + 1) }}
      style={{ height: 70, borderRadius: 14, backgroundColor: c.wash, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 12 }}>
      <Text style={{ color: c.muted, fontSize: 14, textAlign: 'center' }}>{uri === undefined ? 'Fetching the photo…' : live ? '📷 The photo could not be fetched. Tap to try again.' : '📷 Photo on your computer: it shows here after you open it once at home'}</Text>
    </Pressable>
  )
}

function Fact({ k, v, s }: { k: string; v: string | null | undefined; s: ReturnType<typeof appStyles> }) {
  if (!v) return null
  return <View style={s.setRow}><Text style={s.setKey}>{k}</Text><Text style={s.setVal} numberOfLines={3}>{v}</Text></View>
}

const words = (x: string | null | undefined) => (x ? x.replace(/_/g, ' ').replace(/^./, (a) => a.toUpperCase()) : null)

const NEW = { send: 'Goes to the farm at the next sync', sent: 'Sent to the farm', owner: 'Waiting for the owner’s OK', refused: 'Not taken' }
const CHANGE = { send: 'Your change goes at the next sync', sent: 'Your change was sent', owner: 'Your change waits for the owner’s OK', refused: 'Not taken' }

export function PlantScreen({ uid }: { uid: string }) {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const live = useLive()
  const sync = useSyncStatus()
  const u = useLength()
  // to another tab: every plant page over the tabs goes, or the tabs' page would be opened a second time under them
  const toTab = (to: Parameters<typeof router.navigate>[0]) => { if (router.canDismiss()) router.dismissAll(); else router.back(); router.navigate(to) }
  const [edits, setEdits] = useState(0)
  const synced = useRefresh()   // the owner's OK came while this page was open
  const all = useMemo(() => everyPlant(), [edits, synced])   // eslint-disable-line react-hooks/exhaustive-deps
  const no = useMemo(() => refusedEdit(uid), [uid, edits])   // eslint-disable-line react-hooks/exhaustive-deps
  const [editing, setEditing] = useState(false)
  const leaveRef = useRef<(() => void) | null>(null)
  const p: Planting | undefined = all[uid]
  const [measuring, setMeasuring] = useState(false)
  const [measured, setMeasured] = useState<number | null>(null)
  // a height measured here goes into its story at the next sync, as "Add a height" does on the computer
  const keepHeight = (m: number) => {
    setMeasuring(false)
    if (!p) return
    saveEntry({ uid: newUid(), at: new Date().toISOString(), kind: 'measured', subject_label: plantName(p), subject_uid: uid,
      notes: null, lat: null, lon: null, accuracy_m: null, height_m: m, media: [] })
    setMeasured(m)
    setEdits((n) => n + 1)
    Alert.alert(`${u.len(m)} kept`, 'It goes into its story at the next sync.')
  }
  useEffect(() => { Keyboard.dismiss() }, [])   // opened from the map's search, the keyboard covered its buttons
  const open = (u: string | null) => { if (u && all[u]) router.push({ pathname: '/plant/[uid]', params: { uid: u } }) }

  const head = (
    <View style={[s.top, { justifyContent: 'space-between' }]}>
      <Text style={s.h1} accessibilityRole="header" numberOfLines={1}>{p ? plantName(p) : 'Plant'}</Text>
      <Pressable onPress={() => router.back()} hitSlop={12} accessibilityRole="button" accessibilityLabel="Close"
        style={({ pressed }) => [s.closeBtn, pressed && { opacity: 0.6 }]}><Text style={s.closeText}>Done</Text></Pressable>
    </View>
  )
  if (!p) {
    return (
      <SafeAreaView style={s.safe} edges={['top', 'bottom']}>{head}
        <View style={{ padding: 16 }}><Text style={s.body}>This plant isn’t on the phone yet. Sync with your computer to bring every plant’s story here.</Text></View>
      </SafeAreaView>
    )
  }
  const story = [...(p.events ?? [])].reverse()
  const photos = story.reduce((n, e) => n + (e.media?.length ?? 0), 0)
  const health = latestHealth(p)
  const held = Object.entries(all).filter(([, x]) => x.support_uid === uid && x.status === 'alive')
  const kind = p.common_name || p.label

  return (
    <SafeAreaView style={s.safe} edges={['top', 'bottom']}>
      {head}
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 48 }}>
        <Rise style={s.card}>
          {p.status === 'alive' ? <Badge brand="plants" c={c} /> : <Badge icon="🍂" c={c} />}
          {p.nickname ? <Text style={s.hint}>{[kind, p.number != null ? `#${p.number}` : null].filter(Boolean).join(' ')}</Text> : null}
          {p.scientific_name ? <Text style={[s.hint, { fontStyle: 'italic' }]}>{p.scientific_name}</Text> : null}
          {p.area ? <Text style={s.body}>In {p.area}</Text> : null}
          <View style={[s.row, { flexWrap: 'wrap' }]}>
            {p.status !== 'alive' && <Chip c={c} text={p.ended_on ? `${words(p.status)} ${niceDate(p.ended_on)}` : words(p.status) ?? ''} />}
            {p.to_check && <Chip c={c} text="To check on the ground" />}
            {p.waits && <Chip c={c} text={`${p.waits === 'refused' ? '✕' : '⏳'} ${(p.isNew ? NEW : CHANGE)[p.waits]}`} />}
            {live && !sync.syncing && !sync.error && sync.at && sync.now - Date.parse(sync.at) < 5 * 60_000 && !p.isNew && !p.waits && <Chip c={c} good text="✓ Up to date with the farm" />}
          </View>
          {no && p.waits !== 'refused' && <Chip c={c} text="✕ Your last change wasn’t taken" />}
          {p.isNew && <Text style={s.hint}>{p.refused ? `The farm didn’t take it: ${p.refused}` : 'You can put it in the right place now. Change its details or log about it once it is on the farm.'}</Text>}
          {p.refused ? <Btn c={c} label="Take it off this phone" onPress={() => Alert.alert('Take it off this phone?', 'The farm didn’t take it, so it is only here. You can then add it again the right way.', [
            { text: 'Keep it', style: 'cancel' }, { text: 'Take it off', style: 'destructive', onPress: () => { removeLocalShape(uid); toTab('/') } }])} /> : null}
        </Rise>

        <View style={{ flexDirection: 'row', gap: 12 }}>
          <Rise i={1} style={s.tile}><Text style={s.tileNum}>{age(p) ?? '—'}</Text><Text style={s.tileLab}>{p.status === 'alive' ? 'on the farm' : 'it lived'}</Text></Rise>
          <Rise i={2} style={s.tile}><Text style={s.tileNum}>{story.length}</Text><Text style={s.tileLab}>{story.length === 1 ? 'moment' : 'moments'}{photos ? ` · ${photos} photo${photos === 1 ? '' : 's'}` : ''}</Text></Rise>
        </View>

        <Rise i={3} style={s.card}>
          <Text style={s.cardTitle}>About it</Text>
          <Fact s={s} k="How it is doing" v={health ?? words(p.status)} />
          <Fact s={s} k="Planted" v={p.planted_on ? niceDate(p.planted_on) : null} />
          <Fact s={s} k="Came from" v={p.source} />
          <Fact s={s} k="Variety" v={p.variety} />
          <Fact s={s} k="How many" v={p.count && p.count > 1 ? String(p.count) : null} />
          <Fact s={s} k="Layer" v={words(p.canopy_layer)} />
          <Fact s={s} k="Form" v={p.growth_form} />
          <Fact s={s} k="Native" v={words(p.native_status)} />
          <Fact s={s} k="What it does" v={p.functions?.length ? p.functions.map((f) => f.replace(/_/g, ' ')).join(', ') : null} />
          {p.support && <Pressable onPress={() => open(p.support_uid)}><Fact s={s} k="Climbs on" v={p.support + ' ›'} /></Pressable>}
          {p.mother && <Pressable onPress={() => open(p.mother_uid)}><Fact s={s} k="Grown from" v={p.mother + ' ›'} /></Pressable>}
          {held.length > 0 && <Text style={s.hint}>Holds up: {held.map(([, x]) => plantName(x)).join(', ')}</Text>}
          {p.notes ? <Text style={[s.body, { marginTop: 6 }]}>{p.notes}</Text> : null}
        </Rise>

        {no && (
          <View style={s.card}>
            <Text style={[s.body, { color: c.warn }]}>Your last change wasn’t taken: {no.why}</Text>
            <Pressable hitSlop={8} accessibilityRole="button" onPress={() => { forgetRecord(no.uid); setEdits((n) => n + 1) }}><Text style={s.link}>Got it</Text></Pressable>
          </View>)}
        {!p.isNew && <Pressable style={({ pressed }) => [s.btn, { alignSelf: 'stretch', alignItems: 'center' }, pressed && s.pressedGhost]} accessibilityRole="button"
          onPress={() => setEditing(true)}>
          <Text style={s.btnText}>✏️ Change its details</Text>
        </Pressable>}
        <Modal visible={editing} animationType="slide" onRequestClose={() => (leaveRef.current ?? (() => setEditing(false)))()}>
          <PlantEdit c={c} uid={uid} p={p} leaveRef={leaveRef} onDone={(saved) => { setEditing(false); if (saved) setEdits((n) => n + 1) }} />
        </Modal>
        {!p.isNew && <Pressable style={({ pressed }) => [s.btn, { alignSelf: 'stretch', alignItems: 'center' }, pressed && s.pressedGhost]} accessibilityRole="button"
          accessibilityLabel="Measure its height with the camera" onPress={() => setMeasuring(true)}>
          <Text style={s.btnText}>📐 Measure its height{measured != null ? ` · ${u.len(measured)} kept` : ''}</Text>
        </Pressable>}
        {p.waits !== 'refused' && p.status === 'alive' && (p.spot_uid || p.isNew) && <Pressable style={({ pressed }) => [s.btn, { alignSelf: 'stretch', alignItems: 'center' }, pressed && s.pressedGhost]} accessibilityRole="button"
          onPress={() => toTab({ pathname: '/map', params: { move: uid, at: String(Date.now()) } })}>
          <Text style={s.btnText}>📍 Wrong place? Move it on the map</Text>
        </Pressable>}
        <Modal visible={measuring} animationType="slide" onRequestClose={() => setMeasuring(false)}>
          <HeightMeasure c={c} name={p ? plantName(p) : undefined} onCancel={() => setMeasuring(false)} onDone={keepHeight} />
        </Modal>
        <View style={{ flexDirection: 'row', gap: 10 }}>
          {!p.isNew && <Pressable style={({ pressed }) => [s.save, { flex: 1, marginTop: 0 }, pressed && s.pressed]} accessibilityRole="button"
            onPress={() => toTab({ pathname: '/log', params: { plant: uid, at: String(Date.now()) } })}>
            <Text style={s.saveText}>Log something</Text>
          </Pressable>}
          <Pressable style={({ pressed }) => [s.btn, pressed && s.pressedGhost]} accessibilityRole="button"
            onPress={() => toTab({ pathname: '/map', params: { show: uid, at: String(Date.now()) } })}>
            <Text style={s.btnText}>On the map</Text>
          </Pressable>
        </View>

        <Rise i={4} style={s.card}>
          <Text style={s.cardTitle}>Its story</Text>
          {story.length === 0 && <Text style={s.hint}>Nothing told yet.</Text>}
          {story.map((e, i) => (
            <View key={e.uid ?? `${e.at}-${i}`} style={[s.entry, { gap: 6 }]}>
              <Text style={s.entryMeta}>{niceDate(dayOfStamp(e.at))}</Text>
              <Text style={s.entryTitle}>{kindIcon(e.kind)} {kindLabel(e.kind)}{describe(e) ? <Text style={{ fontWeight: '400', color: c.muted }}>{'  ' + u.said(describe(e))}</Text> : null}</Text>
              {e.notes ? <Text style={s.body}>{e.notes}</Text> : null}
              {(e.media ?? []).filter((m) => /\.(jpe?g|png|webp|heic)$/i.test(m)).slice(0, 4).map((m) => <Photo key={m} path={m} c={c} live={live} />)}
            </View>
          ))}
        </Rise>
      </ScrollView>
    </SafeAreaView>
  )
}
