// The farm at a glance, on the phone: nature's score, the weather and rain, what is due, the harvests, the work and the
// money, and the water. Read from the last sync in the field; fresh from the computer while it is in reach at home.
// Money spent and money earned are shown apart, and never added to anything nature does.
import { Fragment, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Pressable, ScrollView, Text, View } from 'react-native'
import { router } from 'expo-router'
import { usePalette, type Palette } from '../theme'
import { appStyles } from '../ui/styles'
import { Badge, Bar, Hero, HeroButton, Rise } from '../ui/look'
import { fetchGlance, keepGlance, keptGlance, type Glance, type PhoneCard } from '../lib/glance'
import { BoardCard } from './BoardCard'
import { isLive, pairing, useLive } from '../lib/live'
import { call } from '../sync'
import { tickSent, tickTask, tickedTasks } from '../db'
import { plantings } from '../lib/story'
import { SwitchesCard } from './SwitchesCard'
import { TalkCard } from './TalkCard'

// today's order: engine/farmstories/boards.py PHONE
const DEFAULT = ['score', 'about', 'talk', 'switches', 'score_parts', 'weather', 'tasks', 'harvests', 'work', 'money', 'water']
const BAND: Record<string, string> = { good: '#2d6a4f', fair: '#b08a1e', weak: '#c0622b', poor: '#9a3e1b' }
const band = (b: string | undefined, c: Palette) => BAND[(b ?? '').toLowerCase()] ?? c.brand
const n = (x: number | null | undefined, d = 0) => (x == null ? '—' : x.toLocaleString(undefined, { maximumFractionDigits: d }))
const ago = (iso: string) => {
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  return m < 2 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}
const dayWord = (d: string | null) => {
  if (!d) return ''
  const t = new Date().toISOString().slice(0, 10)
  if (d === t) return 'today'
  if (d < t) return 'late'
  return new Date(d + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short' })
}

export function FarmScreen() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const live = useLive()
  const [g, setG] = useState<Glance | null>(keptGlance())
  const [fresh, setFresh] = useState(false)
  const [ticked, setTicked] = useState<string[]>(tickedTasks())

  useEffect(() => {           // at home: ask the computer now, and keep the answer for the field
    if (!live) return
    const p = pairing()
    if (!p) return
    let on = true
    fetchGlance((path) => call(p.base, path, p.code)).then((x) => { if (on) { keepGlance(x); setG(x); setFresh(true) } }).catch(() => {})
    return () => { on = false }
  }, [live])

  const tick = async (uid: string) => {
    tickTask(uid)
    setTicked((x) => [...x, uid])
    // shown done at once; sent in the background (now if the farm answers, else with the next quiet sync)
    const p = pairing()
    if (p && isLive()) {
      call(p.base, `/tasks/${uid}/done`, p.code, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then(() => tickSent(uid)).catch(() => { /* sent at the next sync */ })
    }
  }

  if (!g) {
    return (
      <ScrollView contentContainerStyle={{ padding: 16, gap: 14 }}>
        <Hero eyebrow="Your farm" title="Sync once to see your farm here">
          <Text style={{ color: '#e8efe0', fontSize: 15 }}>The nature score, the weather, harvests, work, money and water come from your computer, and stay on the phone for the field.</Text>
          <HeroButton main label="Sync now" onPress={() => router.push('/sync')} />
        </Hero>
      </ScrollView>
    )
  }
  const stamp = live && fresh ? '● Live from your computer' : `As of your last sync, ${ago(g.at)}`
  const w = g.weather
  const crops = g.harvests?.by_crop.filter((x) => x.kg > 0) ?? []
  const maxKg = Math.max(1, ...crops.map((x) => x.kg))
  const stories = plantings()
  const tasks = (g.tasks ?? []).filter((t) => !ticked.includes(t.uid))

  const parts: Record<string, ReactNode> = {
    score: (
      <Hero eyebrow={stamp} title={g.score ? `Nature score ${g.score.score}` : 'Your farm'}>
        {g.score?.wording ? <Text style={{ color: '#e8efe0', fontSize: 15, lineHeight: 21 }}>{g.score.wording}</Text> : null}
        {!live && <HeroButton label="Sync now" onPress={() => router.push('/sync')} />}
      </Hero>
    ),
    about: (
      g.about?.show && g.about.text ? (
        <Rise i={0} style={s.card}>
          <Text style={s.hint}>{(g.about.title || 'About this farm').toUpperCase()}</Text>
          {g.about.text.split(/\n{2,}/).map((p, i) => <Text key={i} style={[s.body, { fontSize: 16, lineHeight: 24 }]}>{p}</Text>)}
        </Rise>
      ) : null
    ),
    talk: (
      <TalkCard live={live} />
    ),
    switches: (
      <SwitchesCard live={live} />
    ),
    score_parts: (
      g.score && (
        <Rise i={1} style={s.card}>
          <Badge brand="nature" c={c} />
          <Text style={s.cardTitle}>What makes the score</Text>
          {g.score.parts.map((p) => (
            <View key={p.label} style={{ gap: 4 }}>
              <View style={[s.rowBetween, { gap: 10 }]}><Text style={[s.body, { flex: 1 }]}>{p.label}</Text><Text style={[s.hint, { color: band(p.band, c), fontWeight: '700', flexShrink: 0 }]}>{n(p.score)}{p.band ? ` · ${p.band}` : ''}</Text></View>
              <Bar c={c} share={Math.max(0.02, Math.min(1, p.score / 100))} colour={band(p.band, c)} />
              {p.note ? <Text style={s.hint}>{p.note}</Text> : null}
            </View>
          ))}
        </Rise>
      )
    ),
    weather: (
      w && (
        <Rise i={2} style={s.card}>
          <Badge brand="weather" c={c} />
          <Text style={s.cardTitle}>Weather and rain</Text>
          {w.now && <Text style={[s.tileNum, { fontSize: 30 }]}>{n(w.now.t_c, 1)}°<Text style={s.hint}>  {w.now.rh != null ? `${n(w.now.rh)}% humid` : ''}</Text></Text>}
          {w.now?.next_24h && <Text style={s.body}>Next day {n(w.now.next_24h.t_min)}–{n(w.now.next_24h.t_max)}°, {w.now.rain_next_24h_mm ? `${n(w.now.rain_next_24h_mm)} mm rain likely` : 'no rain expected'}.</Text>}
          {w.now?.spray_ok != null && <Text style={s.hint}>{w.now.spray_ok ? '✓ Fine for spraying now' : '✕ Not a time to spray'}</Text>}
          {w.week && <Text style={s.body}>This week: {n(w.week.rain_mm)} mm rain, plants used {n(w.week.et0_mm)} mm. {w.week.balance_mm != null && w.week.balance_mm < 0 ? `Short by ${n(-w.week.balance_mm)} mm: water if dry.` : 'Enough water.'}</Text>}
          {w.rain30 && <Text style={s.hint}>Last 30 days: {n(w.rain30.mm)} mm, usually {n(w.rain30.usual)} mm.</Text>}
        </Rise>
      )
    ),
    tasks: (
      <Rise i={3} style={s.card}>
        <Badge icon="✅" c={c} />
        <Text style={s.cardTitle}>Due this week</Text>
        {g.tasks == null && <Text style={s.hint}>The task list wasn’t on the computer at the last sync.</Text>}
        {g.tasks != null && tasks.length === 0 && <Text style={s.hint}>Nothing due. Well done.</Text>}
        {tasks.map((t) => (
          <Pressable key={t.uid} onPress={() => tick(t.uid)} accessibilityRole="checkbox" accessibilityState={{ checked: false }}
            style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 8 }, pressed && { opacity: 0.6 }]}>
            <View style={{ width: 24, height: 24, borderRadius: 8, borderWidth: 2, borderColor: t.overdue ? c.warn : c.rule }} />
            <Text style={[s.body, { flex: 1 }]}>{t.title}</Text>
            <Text style={[s.hint, t.overdue && { color: c.warn, fontWeight: '700' }]}>{dayWord(t.due)}</Text>
          </Pressable>
        ))}
        {ticked.length > 0 && <Text style={s.hint}>{ticked.length} ticked here{live ? '' : ': told to the computer at the next sync'}.</Text>}
      </Rise>
    ),
    harvests: (
      g.harvests && (
        <Rise i={4} style={s.card}>
          <Badge brand="plants" c={c} />
          <Text style={s.cardTitle}>Harvests this year</Text>
          <Text style={[s.tileNum, { fontSize: 30 }]}>{n(g.harvests.total_kg, 1)} kg</Text>
          {crops.map((x) => (
            <View key={x.crop} style={s.kindRow}>
              <Text style={s.kindName} numberOfLines={1}>{x.crop}</Text>
              <View style={{ flex: 1 }}><Bar c={c} share={x.kg / maxKg} colour={c.brand} /></View>
              <Text style={[s.kindN, { width: 60 }]}>{n(x.kg, 1)} kg</Text>
            </View>
          ))}
          {g.harvests.by_plant.length > 0 && <Text style={[s.label, { marginTop: 6 }]}>Best plants</Text>}
          {g.harvests.by_plant.map((p) => (
            <Pressable key={p.uid} disabled={!stories[p.uid]} onPress={() => router.push({ pathname: '/plant/[uid]', params: { uid: p.uid } })}
              style={({ pressed }) => [s.rowBetween, { paddingVertical: 4 }, pressed && { opacity: 0.6 }]}>
              <Text style={[s.body, stories[p.uid] && { color: c.brand, fontWeight: '600' }]}>{p.name}{stories[p.uid] ? ' ›' : ''}</Text>
              <Text style={s.hint}>{p.kg ? `${n(p.kg, 1)} kg` : `${p.count} picked`}</Text>
            </Pressable>
          ))}
          <Pressable onPress={() => router.navigate({ pathname: '/log' })}><Text style={s.link}>Add a harvest ›</Text></Pressable>
        </Rise>
      )
    ),
    work: (
      g.labour && (
        <Rise i={5} style={s.card}>
          <Badge icon="👷" c={c} />
          <Text style={s.cardTitle}>Work this month</Text>
          <Text style={s.body}>{n(g.labour.days, 1)} days of work by {g.labour.people} {g.labour.people === 1 ? 'person' : 'people'}{g.money?.currency ? `, ${g.money.currency} ${n(g.labour.pay)} in pay` : ''}.{g.labour.unpaid ? ` ${n(g.labour.unpaid)} still to pay.` : ''}</Text>
          {g.labour.by_person.map((p) => (
            <View key={p.name} style={[s.kindRow, { paddingVertical: 2 }]}>
              <View style={{ width: 30, height: 30, borderRadius: 15, backgroundColor: c.wash, alignItems: 'center', justifyContent: 'center' }}>
                <Text style={{ color: c.brand, fontWeight: '700' }}>{p.name.slice(0, 1).toUpperCase()}</Text>
              </View>
              <Text style={[s.body, { flex: 1 }]} numberOfLines={1}>{p.name}</Text>
              <Text style={s.hint}>{n(p.days, 1)} d</Text>
            </View>
          ))}
        </Rise>
      )
    ),
    money: (
      g.money && (
        <Rise i={6} style={s.card}>
          <Badge icon="💰" c={c} />
          <Text style={s.cardTitle}>Money in {g.money.year}</Text>
          <View style={{ flexDirection: 'row', gap: 12 }}>
            <View style={{ flex: 1 }}><Text style={s.tileLab}>Spent on farming</Text><Text style={[s.tileNum, { fontSize: 24 }]}>{g.money.currency} {n(g.money.spent)}</Text></View>
            <View style={{ flex: 1 }}><Text style={s.tileLab}>Sold</Text><Text style={[s.tileNum, { fontSize: 24 }]}>{g.money.currency} {n(g.money.sold)}</Text></View>
          </View>
          <Pressable onPress={() => router.navigate({ pathname: '/log' })}><Text style={s.link}>Add an expense or sale ›</Text></Pressable>
        </Rise>
      )
    ),
    water: (
      g.water && (
        <Rise i={7} style={s.card}>
          <Badge brand="water" c={c} />
          <Text style={s.cardTitle}>Water</Text>
          <Text style={s.body}>The land kept {n(g.water.kept_pct)}% of this year’s rain{g.water.rain_mm != null ? ` (${n(g.water.rain_mm)} mm, usually ${n(g.water.normal_mm)} mm)` : ''}.</Text>
          {g.water.stored_l ? <Text style={s.hint}>Ponds, wells and tanks hold {n(g.water.stored_l / 1000)} thousand litres when full.</Text> : null}
        </Rise>
      )
    ),
  }
  // the farm's order for this screen (arranged on the computer); today's order until it has been read
  const order: PhoneCard[] = g.board ?? DEFAULT.map((name) => ({ uid: 'builtin-' + name, kind: 'builtin', name }))
  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 48 }}>
      {order.map((card, i) => card.kind === 'builtin'
        ? <Fragment key={card.uid}>{parts[card.name ?? ''] ?? null}</Fragment>
        : <BoardCard key={card.uid} card={card} data={g.series?.[card.uid]} i={i} currency={g.money?.currency} />)}

    </ScrollView>
  )
}
