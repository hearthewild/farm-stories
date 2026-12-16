// The owner's OK on what workers sent, from the phone (as Waiting for your OK on the computer's Home): each entry with
// all its details, its photos and where a plant stands, then Approve, Send back or Decline. Only while the farm answers.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Image, Keyboard, Modal, Pressable, RefreshControl, ScrollView, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import Svg, { Circle, Path } from 'react-native-svg'
import { router, useNavigation } from 'expo-router'
import { farmMap } from '../db'
import { LAYER_COLOURS } from '../theme'
import { areaAt, fields, lately, placeOf, sketch, verdict, type Field, type HeldEntry, type LL, type Verdict } from '../lib/approvals'
import { askOwners, decide, heldPhoto, useApprovals } from '../lib/ownersOk'
import { checkLive, pairing, syncFromHeader, useLive } from '../lib/live'
import { plantName, type Planting } from '../lib/story'
import { grouped, signOf } from '../lib/currency.ts'
import { dateIn, dayName, getLang, kg, moneyIn, timeIn, useT, type Key } from '../i18n/index.ts'
import { en } from '../i18n/en.ts'
import { useLength } from '../ui/useLength'
import { Rise } from '../ui/look'
import { Button, Card, Input, SheetScroll, Title, askLeave, useLook } from '../simple/bits'

const ORANGE = '#c0602f'
const MARK: Record<Verdict, string> = { approved: '✓', declined: '✕', sent_back: '↩︎' }
const SAID: Record<Verdict, Key> = { approved: 'ok_approved', declined: 'ok_declined', sent_back: 'ok_sent_back' }
const PHOTO = /\.(jpe?g|png|webp|heic|gif)$/i

/** The card on Today, in Lite and Advanced: only on an owner's or manager's phone, and only when there is something to see. */
export function OwnersOkCard() {
  const a = useApprovals()
  const t = useT()
  const { c } = useLook()
  const u = useLength()
  if (!a) return null
  const n = a.waiting.length
  if (!n && !lately(a).length) return null
  const open = () => router.push('/approvals')
  if (!n) return (
    <Pressable onPress={open} accessibilityRole="button" style={({ pressed }) => [{ paddingHorizontal: 4, paddingVertical: 8 }, pressed && { opacity: 0.6 }]}>
      <Text style={{ color: c.muted, fontSize: 15 }}>✓ {t('ok_none')} · <Text style={{ color: c.brand, fontWeight: '600' }}>{t('ok_lately')} ›</Text></Text>
    </Pressable>
  )
  return (
    <Card c={c} tint={c.dark ? 'rgba(240,160,122,0.16)' : '#fdf0e4'}>
      <Title c={c}>⏳ {n === 1 ? t('ok_one') : t('ok_many', { n })}</Title>
      {a.waiting.slice(0, 2).map((e) => <Text key={e.uid} numberOfLines={2} style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{u.said(e.line)}</Text>)}
      {n > 2 && <Text style={{ color: c.muted, fontSize: 15 }}>+ {n - 2}</Text>}
      <Button c={c} label={t('ok_look')} onPress={open} />
    </Card>
  )
}

type Feature = { properties: { uid?: string; name?: string; layer?: string } | null; geometry: { type: string; coordinates: unknown } | null }
type Farm = { plants: Record<string, Planting>; spots: Map<string, LL>; areas: Feature[]; names: Map<string, string> }
/** The farm as the last sync brought it: names for ids, and what stands where. */
function readFarm(): Farm {
  const of = (k: string) => farmMap<{ features: Feature[] }>(k)?.features ?? []
  const areas = of('areas')
  return {
    plants: farmMap<Record<string, Planting>>('plantings') ?? {}, areas,
    spots: new Map(of('spots').filter((f) => f.geometry?.type === 'Point').map((f) => [String(f.properties?.uid), f.geometry!.coordinates as LL])),
    names: new Map(areas.map((f) => [String(f.properties?.uid), String(f.properties?.name ?? '')])),
  }
}

function Row({ k, v, sub }: { k: string; v: string; sub?: string }) {
  const { c } = useLook()
  return (
    <View style={{ flexDirection: 'row', gap: 12 }}>
      <Text style={{ color: c.muted, fontSize: 14, lineHeight: 22, width: '34%' }}>{k}</Text>
      <View style={{ flex: 1 }}>
        <Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{v}</Text>
        {sub ? <Text style={{ color: c.muted, fontSize: 14, lineHeight: 20 }}>{sub}</Text> : null}
      </View>
    </View>
  )
}

function HeldPhoto({ uid, name }: { uid: string; name: string }) {
  const { c } = useLook()
  const t = useT()
  const [bad, setBad] = useState(false)
  const [big, setBig] = useState(false)
  const src = useMemo(() => heldPhoto(uid, name), [uid, name])
  if (!src || bad) return <Text style={{ color: c.muted, fontSize: 14 }}>{t('ok_photo_bad')}</Text>
  return (
    <>
      <Pressable onPress={() => setBig(true)} accessibilityRole="imagebutton" accessibilityLabel={t('ok_photo_big')}>
        <Image source={src} onError={() => setBad(true)} resizeMode="cover" style={{ width: '100%', height: 220, borderRadius: 14, backgroundColor: c.wash }} />
      </Pressable>
      <Modal visible={big} animationType="fade" onRequestClose={() => setBig(false)}>
        <SafeAreaView style={{ flex: 1, backgroundColor: '#000' }}>
          <Pressable style={{ flex: 1 }} onPress={() => setBig(false)} accessibilityRole="button" accessibilityLabel={t('close')}>
            <Image source={src} resizeMode="contain" style={{ flex: 1 }} />
          </Pressable>
          <Pressable onPress={() => setBig(false)} accessibilityRole="button" style={{ padding: 18, alignItems: 'center' }}><Text style={{ color: '#fff', fontSize: 17, fontWeight: '700' }}>{t('close')}</Text></Pressable>
        </SafeAreaView>
      </Modal>
    </>
  )
}

function Details({ e, farm }: { e: HeldEntry; farm: Farm }) {
  const { c } = useLook()
  const t = useT()
  const u = useLength()
  const uid = String(e.body.planting ?? '')
  const mine = farm.plants[uid]
  const place = useMemo(() => {
    const p = placeOf(e, (mine?.spot_uid && farm.spots.get(mine.spot_uid)) || null)
    if (!p.at) return null
    const plants = Object.entries(farm.plants).filter(([k, x]) => k !== uid && x.status === 'alive' && x.spot_uid && farm.spots.has(x.spot_uid))
      .map(([, x]) => ({ name: plantName(x), at: farm.spots.get(x.spot_uid!)! }))
    return { ...p, area: areaAt(p.at, farm.areas), map: sketch(p.at, p.was, farm.areas, plants) }
  }, [e, farm, mine, uid])

  const cur = typeof e.body.currency === 'string' ? e.body.currency : moneyIn()
  const say = (k: string, v: unknown): string => {
    if (Array.isArray(v)) return v.map((x) => say(k, x)).filter(Boolean).join(', ')
    if (v && typeof v === 'object') { const o = v as Record<string, unknown>; return say(k, o.name ?? o.label ?? o.uid ?? '') }
    if (v === null || v === undefined || v === '') return ''
    if (k === 'money_kind') return t(v === 'sale' ? 'earned' : 'spent')
    if (k === 'paid' && typeof v === 'number') return `${signOf(cur)}${grouped(v, cur)}`
    if (typeof v === 'boolean') return t(v ? 'ok_yes' : 'ok_no')
    if (k === 'height_m') return u.len(Number(v))
    if (/_kg$/.test(k)) return kg(Number(v))
    if (['amount', 'wage', 'price', 'pay'].includes(k) && isFinite(Number(v))) return `${signOf(cur)}${grouped(Number(v), cur)}`
    if (/(_on|^day)$/.test(k) && /^\d{4}-\d\d-\d\d/.test(String(v))) return dateIn(String(v).slice(0, 10), { day: 'numeric', month: 'short', year: 'numeric' })
    const s = String(v)
    return farm.plants[s] ? plantName(farm.plants[s]) : farm.names.get(s) || (k === 'place' ? u.said(s) : s)
  }
  const word = (k: string): string => {
    const key = `okf_${k === 'area_uid' || k === 'area_uids' ? 'areas' : k === 'plantings' ? 'plants' : k}`
    return key in en ? t(key as Key) : (k[0].toUpperCase() + k.slice(1)).replace(/_/g, ' ')
  }
  const row = (f: Field) => ({ k: word(f.key), v: say(f.key, f.value) || (f.was !== undefined ? t('ok_taken_away') : ''), was: f.was !== undefined ? say(f.key, f.was) : '' })
  const moments = (Array.isArray(e.body.moments) ? e.body.moments : []) as { notes?: string; height_m?: number }[]
  const told = moments.map((m) => [m.notes, m.height_m ? u.len(m.height_m) : ''].filter(Boolean).join(' · ')).filter(Boolean)
  const files = e.media.filter((m) => !PHOTO.test(m.name))
  return (
    <View style={{ gap: 10, borderTopWidth: 1, borderTopColor: c.line, paddingTop: 10 }}>
      {e.what === 'plant_edit' && <Row k={t('ok_plant')} v={mine ? plantName(mine) : String(e.body.name ?? '')} />}
      {fields(e).map((f) => ({ key: f.key, ...row(f) })).filter((r) => r.v).map((r) => <Row key={r.key} k={r.k} v={r.v} sub={r.was ? t('ok_was', { v: r.was }) : undefined} />)}
      {told.map((m, i) => <Row key={i} k={t('ok_logged')} v={m} />)}
      {e.media.filter((m) => PHOTO.test(m.name)).map((m) => <HeldPhoto key={m.name} uid={e.uid} name={m.name} />)}
      {files.length > 0 && <Text style={{ color: c.muted, fontSize: 14 }}>{t('ok_file')}</Text>}
      {e.what === 'plant' && e.media.length === 0 && <Text style={{ color: c.muted, fontSize: 14 }}>{t('ok_no_photo')}</Text>}
      {place && <>
        <Row k={t(place.was ? 'ok_moved_to' : 'ok_where')} v={place.area ?? t('ok_outside')}
          sub={place.map.near.length ? t('ok_near', { v: place.map.near.map((x) => `${x.name} (${u.len(x.metres)})`).join(', ') }) : undefined} />
        <View accessible accessibilityRole="image" accessibilityLabel={t('ok_map', { m: u.acc(place.map.across) })}
          style={{ borderRadius: 14, overflow: 'hidden', borderWidth: 1, borderColor: c.rule, backgroundColor: c.dark ? '#1b3325' : '#f3eddc' }}>
          <Svg width="100%" style={{ aspectRatio: place.map.w / place.map.h }} viewBox={`0 0 ${place.map.w} ${place.map.h}`}>
            {place.map.areas.map((x, i) => <Path key={i} d={x.d} fill={LAYER_COLOURS[x.layer] ?? '#94d2bd'} fillOpacity={x.layer === 'land' ? 0.12 : 0.3} stroke={c.ink} strokeOpacity={0.45} strokeWidth={1} />)}
            {place.map.plants.map(([x, y], i) => <Circle key={i} cx={x} cy={y} r={3.2} fill={c.dark ? '#8fce7a' : '#2f7d4f'} />)}
            {place.map.was && <Circle cx={place.map.was[0]} cy={place.map.was[1]} r={7} fill="#8a8a8a" stroke="#fff" strokeWidth={2} />}
            <Circle cx={place.map.at[0]} cy={place.map.at[1]} r={8} fill="#fff" stroke={ORANGE} strokeWidth={4} />
          </Svg>
        </View>
        <Text style={{ color: c.muted, fontSize: 13 }}>{t('ok_map', { m: u.acc(place.map.across) })}{place.was ? ` ${t('ok_map_was')}` : ''}</Text>
        {place.how && <Text style={{ color: c.muted, fontSize: 13 }}>{place.how !== 'gps' ? t('ok_tapped') : place.acc ? t('ok_gps_acc', { m: u.acc(place.acc) }) : t('ok_gps')}</Text>}
      </>}
    </View>
  )
}

export function ApprovalsScreen() {
  const { c, s } = useLook()
  const t = useT()
  const u = useLength()
  const live = useLive()
  const a = useApprovals()
  const farm = useMemo(() => readFarm(), [])
  const [open, setOpen] = useState<string | null>(null)
  const [no, setNo] = useState<{ e: HeldEntry; as: 'declined' | 'sent_back'; text: string } | null>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState<{ uid: string; line: string; text: string } | null>(null)
  const [still, setStill] = useState(false)      // just after a decision the list moves up under the finger
  const [pulling, setPulling] = useState(false)
  const [asked, setAsked] = useState<'' | 'yes' | 'no'>('')     // whether the farm has answered since this page opened
  const going = useRef(false), decided = useRef(false), timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const load = useCallback(async (force = false) => {
    const p = pairing()
    if (!p || going.current) return
    const got = (await checkLive(force)) && !going.current ? await askOwners(p.base, p.code).catch(() => null) : null
    if (!going.current) setAsked(got ? 'yes' : 'no')
  }, [])
  useEffect(() => {
    void load()
    const i = setInterval(() => { void load() }, 20000)
    // what was approved belongs on this phone too: fetched when the page is closed
    return () => { clearInterval(i); if (timer.current) clearTimeout(timer.current); if (decided.current) void syncFromHeader() }
  }, [load])
  const nav = useNavigation()
  const close = () => { if (nav.canGoBack()) nav.goBack(); else router.replace('/') }

  const act = async (e: HeldEntry, as: Verdict, reason = '') => {
    if (going.current) return   // a second tap in the same instant
    going.current = true; setBusy(e.uid); setErr(null)
    try {
      const r = await decide(e, as, reason)
      if (r.ok) {
        decided.current = true; setAsked('yes')
        setNo(null); setOpen(null); setStill(true)
        if (timer.current) clearTimeout(timer.current)
        timer.current = setTimeout(() => setStill(false), 900)
        return
      }
      const w = r.why
      setNo(null)
      setErr({ uid: e.uid, line: e.line, text: typeof w === 'object' ? w.said : w === 'changed' ? t('ok_changed') : w === 'gone' ? t('ok_gone') : w === 'old' ? t('ok_old') : t('ok_already', { what: t(SAID[w]) }) })
      if (w === 'changed') setOpen(e.uid)
    } finally { going.current = false; setBusy('') }
  }
  const waiting = a?.waiting ?? [], past = a ? lately(a) : []
  const off = !live || still || !!busy
  const when = (x: string) => `${dayName(dayOf(x))}, ${timeIn(x)}`
  const shut = () => { if (no && !busy) askLeave(!!no.text.trim(), () => { Keyboard.dismiss(); setNo(null) }) }
  const problem = (text: string) => <Text accessibilityRole="alert" style={{ color: c.warn, fontSize: 15, lineHeight: 21 }}>{text}</Text>
  return (
    <SafeAreaView style={s.safe} edges={['top', 'bottom']}>
      <View style={[s.top, { gap: 10 }]}>
        <Text style={[s.h1, { flex: 1, fontSize: 24 }, getLang() !== 'en' && { fontFamily: undefined }]} accessibilityRole="header">{t('ok_title')}</Text>
        <Pressable onPress={close} hitSlop={12} accessibilityRole="button" style={({ pressed }) => [s.closeBtn, pressed && { opacity: 0.6 }]}><Text style={s.closeText}>{t('done_go')}</Text></Pressable>
      </View>
      <ScrollView contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 48 }}
        refreshControl={<RefreshControl refreshing={pulling} tintColor={c.brand} onRefresh={() => { setPulling(true); void load(true).finally(() => setPulling(false)) }} />}>
        {!live && <Card c={c} tint={c.wash}><Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{t('ok_offline')}</Text></Card>}
        {err && !waiting.some((e) => e.uid === err.uid) && <Card c={c}><Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{u.said(err.line)}</Text>{problem(err.text)}</Card>}
        {waiting.length === 0 ? <Card c={c}><Text style={{ color: c.ink, fontSize: 17, lineHeight: 24 }}>{asked === 'yes' ? `✓ ${t('ok_none')}` : t(asked === 'no' ? 'ok_unanswered' : 'ok_asking')}</Text></Card>
          : <Text style={{ color: c.muted, fontSize: 15, lineHeight: 21 }}>{t('ok_hint')}</Text>}
        {waiting.map((e, i) => (
          <Rise key={e.uid} i={Math.min(i, 5)}>
            <Card c={c}>
              <Text style={{ color: c.ink, fontSize: 18, lineHeight: 25, fontWeight: '600' }}>{u.said(e.line)}</Text>
              <Text style={{ color: c.muted, fontSize: 14 }}>{e.by ?? t('ok_a_phone')} · {when(e.at)}{e.media.length ? ` · 📷 ${e.media.length}` : ''}</Text>
              {err?.uid === e.uid && problem(err.text)}
              <Pressable onPress={() => setOpen(open === e.uid ? null : e.uid)} accessibilityRole="button" accessibilityState={{ expanded: open === e.uid }} style={{ paddingVertical: 8, alignSelf: 'flex-start' }}>
                <Text style={{ color: c.brand, fontSize: 16, fontWeight: '600' }}>{open === e.uid ? `${t('ok_hide')} ▴` : `${t('ok_details')} ▾`}</Text>
              </Pressable>
              {open === e.uid && <Details e={e} farm={farm} />}
              <Button c={c} label={busy === e.uid && !no ? t('working') : t('ok_approve')} disabled={off} onPress={() => void act(e, 'approved')} />
              <View style={{ flexDirection: 'row', gap: 10 }}>
                <View style={{ flex: 1 }}><Button c={c} ghost label={t('ok_back')} disabled={off} onPress={() => setNo({ e, as: 'sent_back', text: '' })} /></View>
                <View style={{ flex: 1 }}><Button c={c} ghost danger label={t('ok_decline')} disabled={off} onPress={() => setNo({ e, as: 'declined', text: '' })} /></View>
              </View>
            </Card>
          </Rise>))}
        {past.length > 0 && (
          <Card c={c}>
            <Title c={c}>{t('ok_lately')}</Title>
            {past.map((e) => (
              <View key={e.uid} style={{ gap: 2, paddingVertical: 4 }}>
                <Text style={{ color: c.ink, fontSize: 15, lineHeight: 21 }}><Text style={{ fontWeight: '700' }}>{MARK[verdict(e)]} {t(SAID[verdict(e)])}</Text> {u.said(e.line)}</Text>
                <Text style={{ color: c.muted, fontSize: 13 }}>{when(e.decided_at!)}</Text>
              </View>))}
            <Text style={{ color: c.muted, fontSize: 14, lineHeight: 20 }}>{t('ok_undo')}</Text>
          </Card>)}
      </ScrollView>
      <Modal visible={!!no} animationType="slide" onRequestClose={shut}>
        {no && <SafeAreaView style={s.safe} edges={['top', 'bottom']}>
          <SheetScroll foot={<>
            <View style={{ flex: 1 }}><Button c={c} ghost label={t('cancel')} disabled={!!busy} onPress={shut} /></View>
            <View style={{ flex: 1 }}><Button c={c} danger={no.as === 'declined'} label={busy ? t('working') : t(no.as === 'declined' ? 'ok_decline_go' : 'ok_send_back')}
              disabled={!!busy || (no.as === 'sent_back' && !no.text.trim())} onPress={() => void act(no.e, no.as, no.text.trim())} /></View>
          </>}>
            <Title c={c}>{t(no.as === 'declined' ? 'ok_decline_q' : 'ok_back_q')}</Title>
            <Text style={{ color: c.ink, fontSize: 16, lineHeight: 22 }}>{u.said(no.e.line)}</Text>
            {no.as === 'declined' && <Text style={{ color: c.muted, fontSize: 15, lineHeight: 21 }}>{t('ok_decline_hint')}</Text>}
            <Input c={c} autoFocus value={no.text} maxLength={280} multiline onChangeText={(x) => setNo({ ...no, text: x })} placeholder={t(no.as === 'declined' ? 'ok_decline_eg' : 'ok_back_eg')} style={{ minHeight: 90, textAlignVertical: 'top' }} />
          </SheetScroll>
        </SafeAreaView>}
      </Modal>
    </SafeAreaView>
  )
}

const dayOf = (x: string) => { const d = new Date(x); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }
