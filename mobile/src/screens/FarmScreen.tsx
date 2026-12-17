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
import { readingAge, STILL_NOW } from '../lib/weatherNow.ts'
import { today } from '../ui/formBits'
import { BoardCard } from './BoardCard'
import { isLive, pairing, useLive, useRefresh, useSyncStatus } from '../lib/live'
import { call } from '../sync'
import { tickTask, tickedTasks, unsentTicks, untickTask } from '../db'
import { plantings } from '../lib/story'
import { SwitchesCard } from './SwitchesCard'
import { TalkCard } from './TalkCard'

// today's order: engine/farmstories/boards.py PHONE
const DEFAULT = ['score', 'about', 'talk', 'switches', 'score_parts', 'weather', 'tasks', 'harvests', 'work', 'money', 'water']
// what each built-in card is called while arranging
const NAMES: Record<string, string> = {
  score: 'Nature score', about: 'About this farm', talk: 'Tell the farm', switches: 'Switches', score_parts: 'The score’s parts',
  weather: 'Weather', tasks: 'What is due', harvests: 'Harvests', work: 'Work this month', money: 'Money', water: 'Water',
}
const cardName = (c: PhoneCard, g: Glance) => c.kind === 'builtin' ? NAMES[c.name ?? ''] ?? c.name ?? 'A card'
  : c.title || (c.kind === 'note' ? 'A note' : (g.series?.[c.uid]?.series ?? []).map((x) => x.label).join(', ') || 'A chart or number')
const builtin = (name: string): PhoneCard => ({ uid: 'builtin-' + name, kind: 'builtin', name })
const BAND: Record<string, string> = { good: '#2d6a4f', fair: '#b08a1e', weak: '#c0622b', poor: '#9a3e1b' }
const band = (b: string | undefined, c: Palette) => BAND[(b ?? '').toLowerCase()] ?? c.brand
const n = (x: number | null | undefined, d = 0) => (x == null ? '—' : x.toLocaleString(undefined, { maximumFractionDigits: d }))
const ago = (iso: string) => {
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  return m < 2 ? 'just now' : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}
const ageNow = (g: Glance) => readingAge(g.weather?.now?.age_min, g.at, Date.now())
const dayWord = (d: string | null) => {
  if (!d) return ''
  const t = today()
  if (d === t) return 'today'
  if (d < t) return 'late'
  return new Date(d + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short' })
}

export function FarmScreen() {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const live = useLive()
  const synced = useRefresh()
  const [got, setG] = useState<Glance | null>(keptGlance())
  const kept = useMemo(() => keptGlance(), [synced])       // eslint-disable-line react-hooks/exhaustive-deps -- a quiet sync may bring it while this page is open
  const g = got ?? kept
  const [fresh, setFresh] = useState(false)
  const [failed, setFailed] = useState(false)
  const [ticked, setTicked] = useState<string[]>(tickedTasks())
  // arranging this phone's Farm screen: the order being made, cards hidden while arranging, and the save in progress
  const [arr, setArr] = useState<PhoneCard[] | null>(null)
  const [hidden, setHidden] = useState<PhoneCard[]>([])
  const [busy, setBusy] = useState('')

  useEffect(() => {           // at home: ask the computer now, and keep the answer for the field
    if (!live) return
    const p = pairing()
    if (!p) return
    let on = true
    fetchGlance((path) => call(p.base, path, p.code)).then((x) => { if (on) { keepGlance(x); setG(x); setFresh(true); setFailed(false) } }).catch(() => { if (on) setFailed(true) })
    return () => { on = false }
  }, [live])

  // shown done at once, and sent by itself some seconds later (or at the next sync): until then it can be undone
  const tick = (uid: string) => { tickTask(uid); setTicked((x) => [...x, uid]) }
  const untick = (uid: string) => { untickTask(uid); setTicked((x) => x.filter((y) => y !== uid)) }
  const st = useSyncStatus()
  const undo = useMemo(() => new Set(unsentTicks().map((x) => x.uid)), [ticked, synced])   // eslint-disable-line react-hooks/exhaustive-deps

  if (!g) {
    return (
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14 }}>
        {st.syncing || (live && pairing() && !failed && !st.error) ? <Hero eyebrow="Your farm" title="Getting your farm from the computer…" /> : <Hero eyebrow="Your farm" title={st.error ? 'Your farm did not come yet' : 'Sync once to see your farm here'}>
          <Text style={{ color: '#e8efe0', fontSize: 15 }}>The nature score, the weather, harvests, work, money and water come from your computer, and stay on the phone for the field.</Text>
          {st.error ? <Text style={{ color: '#e8efe0', fontSize: 15 }}>{st.error}</Text> : null}
          <HeroButton main label="Sync now" onPress={() => router.push('/sync')} />
        </Hero>}
      </ScrollView>
    )
  }
  const stamp = live && fresh ? '● Live from your computer' : `As of your last sync, ${ago(g.at)}`
  const w = g.weather
  const age = ageNow(g)      // of the weather, in minutes: an old "now" isn't said, nor the next day's weather once that day is over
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
          {w.now && age < STILL_NOW && <Text style={[s.tileNum, { fontSize: 30 }]}>{n(w.now.t_c, 1)}°<Text style={s.hint}>  {w.now.rh != null ? `${n(w.now.rh)}% humid` : ''}</Text></Text>}
          {w.now?.next_24h && age < 1440 && <Text style={s.body}>Next day {n(w.now.next_24h.t_min)}–{n(w.now.next_24h.t_max)}°, {w.now.rain_next_24h_mm ? `${n(w.now.rain_next_24h_mm)} mm rain likely` : 'no rain expected'}.</Text>}
          {w.now?.spray_ok != null && age < STILL_NOW && <Text style={s.hint}>{w.now.spray_ok ? '✓ Fine for spraying now' : '✕ Not a time to spray'}</Text>}
          {w.week && <Text style={s.body}>This week: {n(w.week.rain_mm)} mm rain, plants used {n(w.week.et0_mm)} mm. {w.week.balance_mm != null && w.week.balance_mm < 0 ? `Short by ${n(-w.week.balance_mm)} mm: water if dry.` : 'Enough water.'}</Text>}
          {w.rain30 && <Text style={s.hint}>Last 30 days: {n(w.rain30.mm)} mm, usually {n(w.rain30.usual)} mm.</Text>}
        </Rise>
      )
    ),
    tasks: (
      <Rise i={3} style={s.card}>
        <Badge icon="✅" c={c} />
        <Text style={s.cardTitle}>Due this week</Text>
        {g.tasks == null && <Text style={s.hint}>The task list could not be read when the farm was last asked.</Text>}
        {g.tasks != null && tasks.length === 0 && <Text style={s.hint}>Nothing due. Well done.</Text>}
        {tasks.map((t) => (
          <Pressable key={t.uid} onPress={() => tick(t.uid)} accessibilityRole="checkbox" accessibilityState={{ checked: false }}
            style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 8 }, pressed && { opacity: 0.6 }]}>
            <View style={{ width: 24, height: 24, borderRadius: 8, borderWidth: 2, borderColor: t.overdue ? c.warn : c.rule }} />
            <Text style={[s.body, { flex: 1 }]}>{t.title}</Text>
            <Text style={[s.hint, t.overdue && { color: c.warn, fontWeight: '700' }]}>{dayWord(t.due)}</Text>
          </Pressable>
        ))}
        {(g.tasks ?? []).filter((t) => undo.has(t.uid)).map((t) => (
          <Pressable key={t.uid} onPress={() => untick(t.uid)} accessibilityRole="checkbox" accessibilityState={{ checked: true }} accessibilityLabel={`${t.title}, done. Tap to undo`}
            style={({ pressed }) => [{ flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 8 }, pressed && { opacity: 0.6 }]}>
            <View style={{ width: 24, height: 24, borderRadius: 8, backgroundColor: c.brand, alignItems: 'center', justifyContent: 'center' }}><Text style={{ color: c.onBrand, fontWeight: '800' }}>✓</Text></View>
            <Text style={[s.hint, { flex: 1, textDecorationLine: 'line-through' }]}>{t.title}</Text>
            <Text style={[s.link, { marginTop: 0 }]}>Undo</Text>
          </Pressable>
        ))}
        {ticked.length > 0 && <Text style={s.hint}>{ticked.length} ticked here{undo.size ? ': sent to the farm at the next sync' : ''}.</Text>}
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
              <Bar c={c} share={x.kg / maxKg} colour={c.brand} />
              <Text style={[s.kindN, { width: 76 }]} numberOfLines={1}>{n(x.kg, 1)} kg</Text>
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
          <Pressable onPress={() => router.navigate({ pathname: '/log', params: { add: 'harvest_lots', at: String(Date.now()) } })}><Text style={s.link}>Add a harvest ›</Text></Pressable>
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
          <Pressable onPress={() => router.navigate({ pathname: '/log', params: { add: 'expenses', at: String(Date.now()) } })}><Text style={s.link}>Add an expense or sale ›</Text></Pressable>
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
  // the farm's order for this screen (arranged on the computer), or this phone's own; today's order until it has been read
  // a worker's phone (set on the computer) leaves out the farm's money, the work and pay, and the switches
  const NOT_FOR_WORKERS = ['money', 'work', 'switches']
  const forMe = (x: PhoneCard) => g.role !== 'worker' || x.kind !== 'builtin' || !NOT_FOR_WORKERS.includes(x.name ?? '')
  const order: PhoneCard[] = (g.board ?? DEFAULT.map(builtin)).filter(forMe)

  const startArrange = () => {
    setArr(order)
    setHidden(DEFAULT.filter((name) => !order.some((x) => x.kind === 'builtin' && x.name === name)).map(builtin).filter(forMe))
    setBusy('')
  }
  const move = (i: number, by: number) => setArr((a) => {
    if (!a) return a
    const j = i + by
    if (j < 0 || j >= a.length) return a
    const b = [...a]; [b[i], b[j]] = [b[j], b[i]]; return b
  })
  const hide = (i: number) => { const x = arr![i]; setArr(arr!.filter((_, k) => k !== i)); setHidden((h) => [...h, x]) }
  const show = (x: PhoneCard) => { setHidden((h) => h.filter((y) => y.uid !== x.uid)); setArr((a) => [...(a ?? []), x]) }
  // saved as this phone's own order (the farm's layout and the other phones stay as they are); "farm" goes back to it
  const save = async (back = false) => {
    const p = pairing()
    if (!p || !isLive()) { setBusy('Your computer needs to be in reach to save this. Try again at home.'); return }
    setBusy('Saving…')
    try {
      await call(p.base, '/boards/layout', p.code, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ screen: 'phone', own: true, cards: back ? null : arr }) })
      const x = await fetchGlance((path) => call(p.base, path, p.code))
      keepGlance(x); setG(x); setFresh(true); setArr(null)
    } catch (e) {
      setBusy((e as Error).message)
    }
  }

  if (arr) {
    const btn = (label: string, onPress: () => void, off = false) => (
      <Pressable key={label} disabled={off} onPress={onPress} hitSlop={6}
        style={({ pressed }) => [{ minWidth: 40, height: 40, borderRadius: 10, alignItems: 'center', justifyContent: 'center', backgroundColor: c.wash, paddingHorizontal: 10 }, (off || pressed) && { opacity: 0.35 }]}>
        <Text style={{ color: c.brand, fontWeight: '700', fontSize: 16 }}>{label}</Text>
      </Pressable>
    )
    return (
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 10, paddingBottom: 48 }}>
        <Text style={s.cardTitle}>Arrange this phone’s Farm screen</Text>
        <Text style={s.hint}>Move cards up or down, or hide them. This changes only this phone; the farm’s own layout is made on the computer.</Text>
        {arr.map((x, i) => (
          <View key={x.uid} style={[s.card, { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 10 }]}>
            <Text style={[s.body, { flex: 1 }]} numberOfLines={2}>{cardName(x, g)}</Text>
            {btn('↑', () => move(i, -1), i === 0)}
            {btn('↓', () => move(i, 1), i === arr.length - 1)}
            {btn('Hide', () => hide(i))}
          </View>
        ))}
        {hidden.length > 0 && <Text style={[s.label, { marginTop: 8 }]}>Hidden</Text>}
        {hidden.map((x) => (
          <View key={x.uid} style={[s.card, { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 10, opacity: 0.8 }]}>
            <Text style={[s.body, { flex: 1 }]} numberOfLines={2}>{cardName(x, g)}</Text>
            {btn('Show', () => show(x))}
          </View>
        ))}
        {busy ? <Text style={s.hint}>{busy}</Text> : null}
        <View style={{ flexDirection: 'row', gap: 10, marginTop: 8 }}>
          <View style={{ flex: 1 }}><HeroButton main label="Save" onPress={() => save()} /></View>
          <Pressable onPress={() => setArr(null)} style={({ pressed }) => [{ flex: 1, borderRadius: 999, borderWidth: 1.5, borderColor: c.brand, alignItems: 'center', justifyContent: 'center' }, pressed && { opacity: 0.6 }]}>
            <Text style={{ color: c.brand, fontWeight: '700', fontSize: 16 }}>Cancel</Text>
          </Pressable>
        </View>
        {g.boardOwn && <Pressable onPress={() => save(true)}><Text style={s.link}>Use the farm’s layout again ›</Text></Pressable>}
      </ScrollView>
    )
  }

  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 48 }}>
      {order.map((card, i) => card.kind === 'builtin'
        ? <Fragment key={card.uid}>{parts[card.name ?? ''] ?? null}</Fragment>
        : <BoardCard key={card.uid} card={card} data={g.series?.[card.uid]} i={i} currency={g.money?.currency} />)}
      <Pressable onPress={startArrange} style={({ pressed }) => [{ alignSelf: 'center', paddingVertical: 10 }, pressed && { opacity: 0.6 }]}>
        <Text style={s.link}>✏️ Arrange this screen{g.boardOwn ? ' (this phone’s own order)' : ''}</Text>
      </Pressable>
    </ScrollView>
  )
}
