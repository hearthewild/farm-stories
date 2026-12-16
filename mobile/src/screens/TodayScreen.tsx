// Today: the day's greeting in a deep-green hero, the quick ways in (log a moment, plant here), what the phone holds,
// the kinds of plant, this week's logging, and the diary, in the desktop app's look.
import { useMemo, useState } from 'react'
import { Pressable, ScrollView, Text, View } from 'react-native'
import { router } from 'expo-router'
import { usePalette } from '../theme'
import { keptGlance } from '../lib/glance'
import { dayString, diaryEntries, diaryStreak, farmMap, getSetting, kindCounts, setSetting, localPlants, logDays, plantCount } from '../db'
import { useRefresh, waiting as toSend } from '../lib/live'
import { Chip as Pick, sayDay } from '../ui/formBits'
import { appStyles } from '../ui/styles'
import { useLength } from '../ui/useLength'
import { WhereFarm } from '../simple/WhereFarm'
import { OwnersOkCard } from './ApprovalsScreen'
import { Badge, Bar, Hero, HeroButton, Rise } from '../ui/look'

type Held = { uid: string; line: string; reason?: string | null; decided_by?: string | null }

/** What this phone sent that waits for the owner's OK, and what came back to be done again (kept at the last sync). */
function heldEntries(): { waiting: Held[]; back: Held[] } {
  try {
    const m = JSON.parse(getSetting('approvals_mine') ?? '{}') as { waiting?: Held[]; sent_back?: Held[] }
    const gone: string[] = JSON.parse(getSetting('approvals_gone') ?? '[]')
    return { waiting: m.waiting ?? [], back: (m.sent_back ?? []).filter((e) => !gone.includes(e.uid)) }
  } catch {
    return { waiting: [], back: [] }
  }
}

type Span = 'today' | 'week' | 'month' | 'all'
const SPANS: [Span, string][] = [['today', 'Today'], ['week', '7 days'], ['month', '30 days'], ['all', 'All']]
const BARS = ['#1f6f4a', '#4e8f3a', '#7aa63c', '#b98a2e', '#c0602f']
const DAYS = ['S', 'M', 'T', 'W', 'T', 'F', 'S']

export function TodayScreen() {
  'use no memo'   // what is kept on the phone is read afresh each time it draws: on a sync, and on a tap below
  useRefresh()
  // a worker's phone (set on the computer, Who may see what) skips the diary and the week's logging: a worker's beta test
  const worker = keptGlance()?.role === 'worker'
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const u = useLength()
  const go = (to: '/log' | '/map' | '/sync' | '/journal') => router.navigate(to)
  const farm = farmMap<string>('farm')
  const waiting = toSend()
  const today = dayString(new Date())
  const todays = diaryEntries(today.slice(0, 7), today)
  const wrote = todays.filter((e) => e.kind === 'written').length
  const farmDay = todays.find((e) => e.kind === 'farm')
  const streak = diaryStreak()
  const last = getSetting('last_sync')
  // by the day it was added here, not the day it was planted: an old tree put on the map today is today's work
  const all = localPlants()
  const added = (x: { at: string }) => dayString(new Date(x.at))
  const back = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return dayString(d) }
  const since: Record<Span, string> = { today, week: back(6), month: back(29), all: '' }
  const inSpan = (k: Span) => all.filter((x) => added(x) >= since[k])
  const [span, setSpan] = useState<Span>('today')
  const [more, setMore] = useState(false)
  const picked = inSpan(span)
  const mine = more ? picked : picked.slice(0, 6)
  const kinds = kindCounts(5)
  const week = logDays(7)
  const most = Math.max(1, ...week)
  const hour = new Date().getHours()
  const [, again] = useState(0)
  const held = heldEntries()
  const gotIt = (u: string) => {
    const gone: string[] = JSON.parse(getSetting('approvals_gone') ?? '[]')
    setSetting('approvals_gone', JSON.stringify([...gone, u]))
    again((n) => n + 1)
  }
  const hello = hour < 12 ? 'Good morning.' : hour < 17 ? 'Good afternoon.' : 'Good evening.'
  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 40 }}>
      <Hero eyebrow={`${farm ?? 'Your farm'} · ${new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}`}
        title={`${hello} What happened on the farm?`}>
        <View style={s.row}>
          <HeroButton main label="Log a moment" onPress={() => go('/log')} />
          <HeroButton label="Plant here" onPress={() => router.navigate({ pathname: '/map', params: { plant: '1', at: String(Date.now()) } })} />
        </View>
      </Hero>

      {!worker && <WhereFarm advanced />}
      <OwnersOkCard />

      <View style={s.row}>
        <Rise i={1} style={s.tile}>
          <Badge brand="plants" c={c} />
          <Text style={s.tileNum}>{plantCount()}</Text><Text style={s.tileLab}>plants and places on this phone</Text>
        </Rise>
        <Rise i={2} style={s.tile}>
          <Badge icon={waiting ? '⏳' : '✓'} c={c} tint={waiting ? (c.dark ? 'rgba(240,160,122,0.18)' : '#fbe8d8') : undefined} />
          <Pressable onPress={() => go('/sync')} style={({ pressed }) => [{ gap: 4 }, pressed && { opacity: 0.7 }]} accessibilityRole="button">
            {waiting ? <Text style={[s.tileNum, { color: c.warn }]}>{waiting}</Text> : <Text style={[s.tileNum, { fontSize: 24, lineHeight: 41 }]}>All sent</Text>}
            <Text style={s.tileLab}>{waiting ? `still only on this phone. ${waiting === 1 ? 'It goes' : 'They go'} at the next sync` : 'Nothing is left to send from this phone'}</Text>
          </Pressable>
        </Rise>
      </View>

      {(held.back.length > 0 || held.waiting.length > 0) && (
        <Rise i={3} style={s.card}>
          <Badge icon={held.back.length ? '↩︎' : '⏳'} c={c} tint={held.back.length ? (c.dark ? 'rgba(240,160,122,0.18)' : '#fbe8d8') : undefined} />
          <Text style={s.cardTitle}>{held.back.length ? 'Sent back by the owner' : 'Waiting for the owner’s OK'}</Text>
          {held.back.map((e) => (
            <View key={e.uid} style={{ gap: 4, paddingVertical: 6 }}>
              <Text style={s.body}>{u.said(e.line)}</Text>
              <Text style={[s.hint, { color: c.warn }]}>Why: {e.reason}</Text>
              <Pressable onPress={() => gotIt(e.uid)} accessibilityRole="button" style={({ pressed }) => [{ alignSelf: 'flex-start', paddingVertical: 6, paddingHorizontal: 12, borderRadius: 8, borderWidth: 1, borderColor: c.line }, pressed && { opacity: 0.7 }]}>
                <Text style={s.body}>Got it</Text>
              </Pressable>
            </View>
          ))}
          {held.waiting.length > 0 && (
            <Text style={s.hint}>{held.back.length ? 'Still waiting for the owner’s OK: ' : ''}{held.waiting.map((e) => u.said(e.line)).join(' · ')}</Text>)}
        </Rise>)}

      {!worker && <Rise i={3}>
        <Pressable style={({ pressed }) => [s.card, s.diary, pressed && s.pressedGhost]} onPress={() => go('/journal')} accessibilityRole="button">
          <Badge brand="learn" c={c} tint={c.dark ? 'rgba(244,200,120,0.16)' : '#f8ecd2'} />
          <Text style={s.cardTitle}>The farm’s diary</Text>
          {streak > 0 && <View style={s.streak}><Text style={s.streakText}>🔥 {streak} {streak === 1 ? 'day' : 'days'} in a row</Text></View>}
          <Text style={s.body}>{wrote ? `${wrote} ${wrote === 1 ? 'entry' : 'entries'} written today.` : 'Nothing written today yet. Tap to write.'}</Text>
          {farmDay ? <Text style={s.hint} numberOfLines={2}>🌿 {farmDay.text.split(/\n\s*\n/)[0].replace(/\*\*/g, '')}</Text> : null}
        </Pressable>
      </Rise>}

      {!worker && <Rise i={4} style={s.card}>
        <Badge icon="✎" c={c} />
        <Text style={s.cardTitle}>This week’s logging</Text>
        <Text style={s.hint}>{week.reduce((a, b) => a + b, 0) || 'Nothing'} logged in the last seven days</Text>
        <View style={s.week}>
          {week.map((n, i) => {
            const d = new Date(); d.setDate(d.getDate() - (6 - i))
            return (
              <View key={i} style={s.weekCol}>
                <View style={[s.weekBar, { height: 6 + (n / most) * 54, backgroundColor: i === 6 ? c.warn : n ? c.brand : c.line }]} />
                <Text style={[s.weekDay, i === 6 && { color: c.ink, fontWeight: '700' }]}>{DAYS[d.getDay()]}</Text>
              </View>
            )
          })}
        </View>
      </Rise>}

      {kinds.length > 0 && (
        <Rise i={5} style={s.card}>
          <Badge brand="nature" c={c} />
          <Text style={s.cardTitle}>Kinds of plant</Text>
          {kinds.map((k, i) => (
            <View key={k.kind} style={s.kindRow}>
              <Text style={s.kindName} numberOfLines={1}>{k.kind}</Text>
              <Bar share={k.n / kinds[0].n} colour={BARS[i % BARS.length]} c={c} />
              <Text style={s.kindN}>{k.n}</Text>
            </View>
          ))}
        </Rise>)}

      {all.length > 0 && (
        <Rise i={6} style={s.card}>
          <Badge brand="soil" c={c} />
          <Text style={s.cardTitle}>Added from this phone</Text>
          <View style={s.chips2}>{SPANS.map(([k, l]) => <Pick key={k} c={c} on={span === k} label={`${l} · ${inSpan(k).length}`} onPress={() => { setSpan(k); setMore(false) }} />)}</View>
          {picked.length === 0 && <Text style={s.hint}>{span === 'today' ? 'No plants added today yet.' : 'No plants added in these days.'}</Text>}
          {mine.map((x) => {
            const state = held.waiting.some((h) => h.uid === x.planting_uid) ? 'waiting for the owner’s OK' : held.back.some((h) => h.uid === x.planting_uid) ? 'sent back'
              : x.refused ? `not taken: ${x.refused}` : x.synced ? '' : 'not sent yet'
            return (
              <Pressable key={x.planting_uid} onPress={() => router.push({ pathname: '/plant/[uid]', params: { uid: x.planting_uid } })} accessibilityRole="button"
                style={({ pressed }) => [{ paddingVertical: 7, borderTopWidth: 1, borderTopColor: c.line }, pressed && { opacity: 0.6 }]}>
                <Text style={s.body}>{x.species}{x.count > 1 ? ` × ${x.count}` : ''}</Text>
                <Text style={s.hint}>{[added(x) !== today && `added ${sayDay(added(x))}`, `planted ${x.planted_on === today ? 'today' : sayDay(x.planted_on)}`].filter(Boolean).join(' · ')}{state ? <Text style={{ color: c.warn }}> · {state}</Text> : null}</Text>
              </Pressable>)
          })}
          {picked.length > mine.length && <Pressable onPress={() => setMore(true)} accessibilityRole="button" style={{ paddingVertical: 8 }}><Text style={[s.body, { color: c.brand, fontWeight: '600' }]}>Show all {picked.length}</Text></Pressable>}
        </Rise>)}

      <Text style={[s.hint, { textAlign: 'center', marginTop: 4 }]}>{last ?? 'Not synced yet. Sync at home to get your farm map and plant list.'}</Text>
    </ScrollView>
  )
}
