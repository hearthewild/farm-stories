// Plants, Lite mode (docs/studies/LITE-PLANTS.md): what is growing, by kind, with how many; a planting's page with its
// notes, and "it died" or "taken out"; and the form for a new planting: what, how many, when, which plot, and if
// wanted the spot where the farmer stands. Written into the farm file's own plant tables, shared with a computer.
import { ExcelButton } from './ExcelButton'
import { useMemo, useRef, useState } from 'react'
import { ActivityIndicator, Alert, Keyboard, Modal, Pressable, ScrollView, Text, View } from 'react-native'
import { SafeAreaView } from 'react-native-safe-area-context'
import { steadyFix, today } from '../ui/formBits'
import { useLength } from '../ui/useLength'
import { dayName, useT, type Key } from '../i18n/index.ts'
import { Button, Card, Chips, DayPick, Input, Label, Line, num, Title, useFarmTick, useLook, SheetScroll, askLeave } from './bits'
import { MapScreen } from '../MapScreen'
import { addPlant, addPlantNote, onePlant, plantGone, plantKinds, plantNotes, plantsOf, plotList, type PlantForm, type PlantKind } from './data'

const FORMS: PlantForm[] = ['tree', 'shrub', 'palm', 'climber', 'herb', 'plant']
const ENDED: Record<string, Key> = { removed: 'plant_removed', finished: 'plant_finished' }
const endedWord = (status: string): Key => ENDED[status] ?? 'plant_dead'
const ICON: Record<PlantForm, string> = { tree: '🌳', palm: '🌴', shrub: '🌿', climber: '🍃', herb: '🌱', plant: '🪴' }

export function PlantsScreen() {
  const { c } = useLook()
  const t = useT()
  useFarmTick()
  const [find, setFind] = useState('')
  const [form, setForm] = useState(false)
  const [kind, setKind] = useState<PlantKind | null>(null)
  const ks = plantKinds()
  const shown = find.trim() ? ks.filter((k) => k.name.toLowerCase().includes(find.trim().toLowerCase())) : ks
  const alive = ks.reduce((s, k) => s + k.alive, 0)
  // Beta feedback: the plants (and the farm's other things) on a map too, with their names and a filter
  const [view, setView] = useState<'list' | 'map'>('list')
  const [open, setOpen] = useState<string | null>(null)
  const top = (
    <View style={{ flexDirection: 'row', gap: 10, alignItems: 'center' }}>
      <View style={{ flex: 1 }}><Chips c={c} items={[['list', `☰ ${t('plants_list')}`], ['map', `🗺 ${t('plants_map')}`]]} on={view} set={setView} /></View>
      <Button c={c} label={`+ ${t('plant_add')}`} onPress={() => setForm(true)} />
    </View>
  )
  if (view === 'map') return (
    <View style={{ flex: 1 }}>
      <View style={{ padding: 12, paddingBottom: 8, backgroundColor: c.paper }}>{top}</View>
      {/* the same map as Advanced (walk or tap a boundary, plots, pipes, points), on this phone's own farm file */}
      <MapScreen onSaved={() => {}} lite={{ openPlant: setOpen, addPlant: () => setForm(true) }} />
      {open && <PlantSheet uid={open} onClose={() => setOpen(null)} />}
      {form && <PlantFormSheet onClose={() => setForm(false)} />}
    </View>
  )
  return (
    <ScrollView contentContainerStyle={{ padding: 16, gap: 14, paddingBottom: 60 }} keyboardShouldPersistTaps="handled">
      {top}
      <Card c={c}>
        <Title c={c}>{t('plants_growing', { n: alive.toLocaleString() })}</Title>
        {ks.length > 6 && <Input c={c} value={find} onChangeText={setFind} placeholder={t('plants_find')} />}
        {ks.length === 0 && <Text style={{ color: c.muted }}>{t('plants_none')}</Text>}
        {shown.map((k) => (
          <Line key={k.uid} c={c} title={`${ICON[k.form]} ${k.name}`} sub={k.gone ? t('plants_gone_n', { n: k.gone }) : undefined}
            right={k.alive.toLocaleString()} onPress={() => setKind(k)} />
        ))}
      </Card>
      {kind && <KindSheet kind={kind} onClose={() => setKind(null)} />}
      {form && <PlantFormSheet onClose={() => setForm(false)} />}
      <ExcelButton period={'all'} />
    </ScrollView>
  )
}

/** One kind's plantings, newest first; each opens its own page. */
function KindSheet({ kind, onClose }: { kind: PlantKind; onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  useFarmTick()
  const [open, setOpen] = useState<string | null>(null)
  const ps = plantsOf(kind.uid)
  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: c.paper }} edges={['top', 'bottom']}>
        <SheetScroll gap={12}>
          <Title c={c}>{ICON[kind.form]} {kind.name}</Title>
          <Card c={c}>
            {ps.map((p) => (
              <Line key={p.uid} c={c}
                title={`${p.count > 1 ? `${p.count.toLocaleString()} × ` : ''}${p.label || kind.name}${p.number && p.count === 1 ? ` #${p.number}` : ''}`}
                sub={[p.day ? dayName(p.day) : '', p.plot ?? '', p.at ? '📍' : '', p.status !== 'alive' ? t(endedWord(p.status)) : ''].filter(Boolean).join(' · ')}
                onPress={() => setOpen(p.uid)} />
            ))}
          </Card>
          <Button c={c} ghost label={t('done_go')} onPress={onClose} />
        </SheetScroll>
        {open && <PlantSheet uid={open} onClose={() => setOpen(null)} />}
      </SafeAreaView>
    </Modal>
  )
}

/** A planting's page: when, where, its notes; add a note; it died or was taken out. */
function PlantSheet({ uid, onClose }: { uid: string; onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  useFarmTick()
  const p = onePlant(uid)
  const [note, setNote] = useState('')
  const [day, setDay] = useState(today())
  const [end, setEnd] = useState<null | 'dead' | 'removed'>(null)
  const [why, setWhy] = useState('')
  if (!p) return null
  const ns = plantNotes(uid)
  const leave = () => askLeave(!!(note.trim() || (end && why.trim())), onClose)
  const saveNote = () => {
    if (!note.trim()) { Alert.alert(t('plant_note_empty')); return }
    try { addPlantNote(uid, note, day); setNote('') } catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) }
  }
  const saveEnd = () => {
    try { plantGone(uid, day, why, end === 'removed'); setEnd(null); setWhy('') } catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) }
  }
  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={leave}>
      <SafeAreaView style={{ flex: 1, backgroundColor: c.paper }} edges={['top', 'bottom']}>
        <SheetScroll>
          <Title c={c}>{ICON[p.form]} {p.count > 1 ? `${p.count.toLocaleString()} × ` : ''}{p.label || p.name}{p.number && p.count === 1 ? ` #${p.number}` : ''}</Title>
          <Text style={{ color: c.ink, fontSize: 15 }}>
            {[p.day ? t('plant_planted_on', { day: dayName(p.day) }) : '', p.plot ? t('plant_in', { plot: p.plot }) : '', p.at ? `📍 ${t('plant_has_spot')}` : ''].filter(Boolean).join('\n')}
          </Text>
          {p.status !== 'alive' && (
            <Text style={{ color: c.warn, fontSize: 15, fontWeight: '700' }}>
              {t(endedWord(p.status))}{p.ended_on ? ` · ${dayName(p.ended_on)}` : ''}{p.why ? ` · ${p.why}` : ''}
            </Text>
          )}
          <Card c={c}>
            <Title c={c}>{t('plant_notes')}</Title>
            {ns.length === 0 && <Text style={{ color: c.muted }}>{t('nothing_yet')}</Text>}
            {ns.map((n) => <Line key={n.uid} c={c} title={n.kind === 'died' ? `${t('plant_dead')}${n.text ? ': ' + n.text : ''}` : n.text || n.kind} sub={dayName(n.day)} />)}
          </Card>
          <Label c={c}>{t('day')}</Label>
          <DayPick c={c} day={day} set={setDay} />
          <Input c={c} value={note} onChangeText={setNote} placeholder={t('plant_note_hint')} multiline />
          <Button c={c} label={t('plant_note_add')} onPress={saveNote} />
          {p.status === 'alive' && !end && (
            <View style={{ flexDirection: 'row', gap: 10 }}>
              <View style={{ flex: 1 }}><Button c={c} ghost danger label={t('plant_died')} onPress={() => setEnd('dead')} /></View>
              <View style={{ flex: 1 }}><Button c={c} ghost label={t('plant_took_out')} onPress={() => setEnd('removed')} /></View>
            </View>
          )}
          {end && <>
            <Label c={c}>{t(end === 'dead' ? 'plant_why_died' : 'plant_why_out')}</Label>
            <Input c={c} value={why} onChangeText={setWhy} placeholder={t('optional')} />
            <View style={{ flexDirection: 'row', gap: 10 }}>
              <View style={{ flex: 1 }}><Button c={c} ghost label={t('cancel')} onPress={() => setEnd(null)} /></View>
              <View style={{ flex: 1 }}><Button c={c} danger label={t('save')} onPress={saveEnd} /></View>
            </View>
          </>}
          <Button c={c} ghost label={t('done_go')} onPress={leave} />
        </SheetScroll>
      </SafeAreaView>
    </Modal>
  )
}

export function PlantForm({ open, onClose }: { open: boolean; onClose: () => void }) {
  return open ? <PlantFormSheet onClose={onClose} /> : null
}

/** A new planting: one plant or a group. */
function PlantFormSheet({ onClose }: { onClose: () => void }) {
  const { c } = useLook()
  const t = useT()
  const u = useLength()
  const known = useMemo(() => plantKinds(), [])
  const plots = useMemo(() => plotList(), [])
  const [name, setName] = useState('')
  const [form, setForm] = useState<PlantForm>('tree')
  const [count, setCount] = useState('1')
  const [day, setDay] = useState(today())
  const [plot, setPlot] = useState('')
  const [at, setAt] = useState<[number, number] | null>(null)
  const [gps, setGps] = useState('')
  const [better, setBetter] = useState('')
  const [taking, setTaking] = useState<number | null>(null)   // seconds spent looking, while the GPS box shows
  const [note, setNote] = useState('')
  const stop = useRef(false)
  const have = known.find((k) => k.name.toLowerCase() === name.trim().toLowerCase())
  const pick = (n: string) => { setName(n); const k = known.find((x) => x.name === n); if (k) setForm(k.form) }
  // Beta feedback: the keyboard stayed up over the button while the GPS looked, and nothing said it was working.
  // The keyboard goes, and a box says "Taking your location" until the spot is in (or Cancel).
  const here = async () => {
    Keyboard.dismiss()
    stop.current = false
    setGps(''); setBetter(''); setTaking(0)
    const t0 = Date.now()
    const tick = setInterval(() => setTaking(Math.round((Date.now() - t0) / 1000)), 1000)
    try {
      const f = await steadyFix(5, { stop, onBetter: (m) => setBetter(t('gps_better', { m: u.acc(m) })) })
      if (stop.current) return
      if (!f) { setGps(t('where_nofix')); return }
      setAt([f.lon, f.lat]); setGps(`${t('plant_spot_saved')} · ${f.lat.toFixed(5)}, ${f.lon.toFixed(5)} (±${u.acc(f.acc)})${f.acc > 15 ? `\n${t('gps_rough', { m: u.acc(f.acc) })}` : ''}`)
    } catch (e) { setGps(String((e as Error).message)) } finally { clearInterval(tick); setTaking(null) }
  }
  const close = () => askLeave(!!(name.trim() || note.trim() || plot.trim() || at), () => { stop.current = true; onClose() })
  const save = () => {
    const n = num(count)
    if (!name.trim()) { Alert.alert(t('plant_say_what')); return }
    if (!n || n < 1) { Alert.alert(t('plant_say_count')); return }
    try {
      addPlant({ kind: name, form, count: n, day, plot, at, note })
      stop.current = true
      Alert.alert(t('plant_saved'), t('plant_saved_hint', { n: Math.round(n), what: name.trim() }))
      onClose()
    } catch (e) { Alert.alert(t('not_saved'), String((e as Error).message)) }
  }
  return (
    <Modal visible animationType="slide" presentationStyle="pageSheet" onRequestClose={close}>
      <SafeAreaView style={{ flex: 1, backgroundColor: c.paper }} edges={['top', 'bottom']}>
        <SheetScroll foot={<>
            <View style={{ flex: 1 }}><Button c={c} ghost label={t('cancel')} onPress={close} /></View>
            <View style={{ flex: 1 }}><Button c={c} label={t('save')} onPress={save} /></View>
        </>}>
          <Title c={c}>{t('plant_add')}</Title>
          <Label c={c}>{t('plant_what')}</Label>
          {known.length > 0 && <Chips c={c} wrap items={known.slice(0, 12).map((k) => [k.name, k.name] as [string, string])} on={have?.name ?? null} set={pick} />}
          <Input c={c} value={name} onChangeText={setName} placeholder={t('plant_what_hint')} />
          {!have && name.trim() !== '' && <>
            <Label c={c}>{t('plant_form')}</Label>
            <Chips c={c} wrap items={FORMS.map((f) => [f, `${ICON[f]} ${t(`form_${f}` as Key)}`] as [PlantForm, string])} on={form} set={setForm} />
          </>}
          <Label c={c}>{t('plant_how_many')}</Label>
          <Input c={c} big value={count} onChangeText={setCount} keyboardType="number-pad" />
          <Label c={c}>{t('plant_when')}</Label>
          <DayPick c={c} day={day} set={setDay} />
          <Label c={c}>{t('plant_plot')}</Label>
          {plots.length > 0 && <Chips c={c} wrap items={plots.map((p) => [p.name, p.name] as [string, string])} on={plots.some((p) => p.name === plot) ? plot : null} set={setPlot} />}
          <Input c={c} value={plot} onChangeText={setPlot} placeholder={t('plant_plot_hint')} />
          <Label c={c}>{t('plant_spot')}</Label>
          <Button c={c} ghost label={`📍 ${at ? t('plant_spot_again') : t('plant_spot_here')}`} onPress={here} />
          {gps !== '' && <Text style={{ color: at ? c.ink : c.warn }}>{at ? '✓ ' : ''}{gps}</Text>}
          <Label c={c}>{t('plant_note')}</Label>
          <Input c={c} value={note} onChangeText={setNote} placeholder={t('optional')} multiline />
        </SheetScroll>
        {taking !== null && (
          <View style={{ position: 'absolute', top: 0, bottom: 0, left: 0, right: 0, backgroundColor: 'rgba(0,0,0,0.45)', alignItems: 'center', justifyContent: 'center', padding: 32 }}>
            <View style={{ backgroundColor: c.card, borderRadius: 18, padding: 24, gap: 14, alignItems: 'center', width: '100%', maxWidth: 360 }}>
              <ActivityIndicator size="large" color={c.brand} />
              <Text style={{ color: c.ink, fontSize: 18, fontWeight: '700', textAlign: 'center' }}>{t('plant_spot_taking')}</Text>
              <Text style={{ color: c.muted, fontSize: 15, textAlign: 'center' }}>{better || t('plant_spot_still')}{taking > 3 ? ` · ${taking} s` : ''}</Text>
              <Pressable onPress={() => { stop.current = true; setTaking(null) }} hitSlop={10} accessibilityRole="button">
                <Text style={{ color: c.brand, fontSize: 16, fontWeight: '700' }}>{t('cancel')}</Text>
              </Pressable>
            </View>
          </View>
        )}
      </SafeAreaView>
    </Modal>
  )
}
