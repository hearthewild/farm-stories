// Today: the day's greeting in a deep-green hero, the quick ways in (log a moment, plant here), what the phone holds,
// the kinds of plant, this week's logging, and the diary, in the desktop app's look.
import { useMemo, useState } from 'react'
import { Pressable, ScrollView, Text, View } from 'react-native'
import { router } from 'expo-router'
import { usePalette } from '../theme'
import { keptGlance } from '../lib/glance'
import { dayString, diaryEntries, diaryPending, recordsPending, diaryStreak, farmMap, getSetting, kindCounts, setSetting, localPlants, logDays, mapPending, pendingCount, plantCount } from '../db'
import { appStyles } from '../ui/styles'
import { useLength } from '../ui/useLength'
import { WhereFarm } from '../simple/WhereFarm'
import { Badge, Bar, Chip, Hero, HeroButton, Rise } from '../ui/look'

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

const BARS = ['#1f6f4a', '#4e8f3a', '#7aa63c', '#b98a2e', '#c0602f']
const DAYS = ['S', 'M', 'T', 'W', 'T', 'F', 'S']

export function TodayScreen() {
  // a worker's phone (set on the computer, Who may see what) skips the diary and the week's logging: Jaganmayi's beta test
  const worker = keptGlance()?.role === 'worker'
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const u = useLength()
  const go = (to: '/log' | '/map' | '/sync' | '/journal') => router.navigate(to)
  const farm = farmMap<string>('farm')
  const p = pendingCount()
  const waiting = p.events + p.media + mapPending() + diaryPending() + recordsPending()
  const today = dayString(new Date())
  const todays = diaryEntries(today.slice(0, 7), today)
  const wrote = todays.filter((e) => e.kind === 'written').length
  const farmDay = todays.find((e) => e.kind === 'farm')
  const streak = diaryStreak()
  const last = getSetting('last_sync')
  const mine = localPlants().slice(0, 5)
  const kinds = kindCounts(5)
  const week = logDays(7)
  const most = Math.max(1, ...week)
  const hour = new Date().getHours()
  const [held, setHeld] = useState(heldEntries)
  const gotIt = (u: string) => {
    const gone: string[] = JSON.parse(getSetting('approvals_gone') ?? '[]')
    setSetting('approvals_gone', JSON.stringify([...gone, u]))
    setHeld(heldEntries())
  }
  const hello = hour < 12 ? 'Good morning.' : hour < 17 ? 'Good afternoon.' : 'Good evening.'
  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 40 }}>
      <Hero eyebrow={`${farm ?? 'Your farm'} · ${new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}`}
        title={`${hello} What happened on the farm?`}>
        <View style={s.row}>
          <HeroButton main label="Log a moment" onPress={() => go('/log')} />
          <HeroButton label="Plant here" onPress={() => go('/map')} />
        </View>
      </Hero>

      <WhereFarm advanced />

      <View style={s.row}>
        <Rise i={1} style={s.tile}>
          <Badge brand="plants" c={c} />
          <Text style={s.tileNum}>{plantCount()}</Text><Text style={s.tileLab}>plants and places on this phone</Text>
        </Rise>
        <Rise i={2} style={s.tile}>
          <Badge icon={waiting ? '⏳' : '✓'} c={c} tint={waiting ? (c.dark ? 'rgba(240,160,122,0.18)' : '#fbe8d8') : undefined} />
          <Pressable onPress={() => go('/sync')} style={({ pressed }) => [{ gap: 4 }, pressed && { opacity: 0.7 }]} accessibilityRole="button">
            <Text style={[s.tileNum, waiting > 0 && { color: c.warn }]}>{waiting}</Text>
            <Text style={s.tileLab}>{waiting ? 'waiting to go to the computer' : 'all sent to the computer'}</Text>
          </Pressable>
        </Rise>
      </View>

      {(held.back.length > 0 || held.waiting.length > 0) && (
        <Rise i={3} style={s.card}>
          <Badge icon={held.back.length ? '↩︎' : '⏳'} c={c} tint={held.back.length ? (c.dark ? 'rgba(240,160,122,0.18)' : '#fbe8d8') : undefined} />
          <Text style={s.cardTitle}>{held.back.length ? 'Sent back to do again' : 'Waiting for the owner’s OK'}</Text>
          {held.back.map((e) => (
            <View key={e.uid} style={{ gap: 4, paddingVertical: 6 }}>
              <Text style={s.body}>{u.said(e.line)}</Text>
              <Text style={[s.hint, { color: c.warn }]}>{e.decided_by ? `${e.decided_by}: ` : ''}{e.reason}</Text>
              <Pressable onPress={() => gotIt(e.uid)} accessibilityRole="button" style={({ pressed }) => [{ alignSelf: 'flex-start', paddingVertical: 6, paddingHorizontal: 12, borderRadius: 8, borderWidth: 1, borderColor: c.line }, pressed && { opacity: 0.7 }]}>
                <Text style={s.body}>Got it, I’ll do it again</Text>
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

      {mine.length > 0 && (
        <Rise i={6} style={s.card}>
          <Badge brand="soil" c={c} />
          <Text style={s.cardTitle}>Planted from this phone</Text>
          <View style={s.chips2}>{mine.map((x) => <Chip key={x.planting_uid} c={c} text={`${x.species}${x.count > 1 ? ` × ${x.count}` : ''}`} />)}</View>
          {mine.map((x) => <Text key={x.planting_uid} style={s.hint}>{x.species} · {x.planted_on} · {held.waiting.some((h) => h.uid === x.planting_uid) ? 'waiting for the owner’s OK' : held.back.some((h) => h.uid === x.planting_uid) ? 'sent back' : x.synced ? 'on the computer' : x.refused ? `not taken: ${x.refused}` : 'on this phone'}</Text>)}
        </Rise>)}

      <Text style={[s.hint, { textAlign: 'center', marginTop: 4 }]}>{last ?? 'Not synced yet. Sync at home to get your farm map and plant list.'}</Text>
    </ScrollView>
  )
}
