// One plant's tools in its story panel: change its details, add a moment to its story (with a photo), and its growth:
// every height ever measured, kept, drawn over time. Everything goes into the farm file as moments in its story, so
// nothing is overwritten: a changed detail is a "changed" moment with before and after, a height a "measured" moment.
import { useEffect, useMemo, useState } from 'react'
import { addMoment, deletePlant, editPlant, plantsNear, removeMoment, type KindInfo, type NearPlant, type PlantChange, type Settings } from '../farm'
import { fullName } from '../lib/plantName'
import { KindPicker, useKinds } from './KindPicker'
import { ask } from '../lib/ask'
import { fmt, useUnits } from '../lib/units'
import type { Planting, StoryEvent } from '../types'
import { JOBS } from '../../../shared/storyWords'
export { JOBS, describeChanges } from '../../../shared/storyWords'


const todayISO = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10) }
const niceDay = (d: string) => new Date(d.slice(0, 10) + 'T00:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
/** A moment's time: now if it's today, else midday on that day (so it sorts within the day it happened). */
const atFor = (day: string) => (day === todayISO() ? new Date() : new Date(`${day}T12:00:00`)).toISOString().replace(/\.\d+Z$/, 'Z')   // midday here, not in London

/** A plant's height: centimetres under a metre, else metres; feet and inches for feet. */
export function heightText(m: number, unit: 'm' | 'ft'): string {
  if (unit === 'ft') {
    const inches = Math.round(m * 39.3701)
    const ft = Math.floor(inches / 12), inch = inches % 12
    return ft ? `${ft} ft${inch ? ` ${inch} in` : ''}` : `${inch} in`
  }
  if (m < 1) return `${Math.round(m * 100)} cm`
  return `${Number(m.toFixed(2))} m`
}

/** Moments a person added by hand that can be taken back out (not its planting, its name, or imported ones). */
export const removable = (e: StoryEvent) => !!e.uid && e.origin === 'manual' &&
  ['note', 'observation', 'measured', 'pruned', 'mulched', 'watered', 'input_applied', 'pest', 'disease', 'harvest', 'photo'].includes(e.kind)

export async function takeOut(settings: Settings, planting: string, e: StoryEvent, onChanged: () => void) {
  if (!e.uid || !(await ask(`Take this ${e.kind === 'measured' ? 'height' : 'moment'} out of its story?\n\nIt stays in the farm file, marked deleted.`, 'Take it out'))) return
  await removeMoment(settings, planting, e.uid)
  onChanged()
}

// ---------------------------------------------------------------- change its details
/** How it's doing. "Stressed" is alive and looking stressed: the look is kept as a moment, so it has a history. */
const STATUS: [string, string, string][] = [
  ['alive', 'Growing well', '🌿'], ['stressed', 'Stressed', '🥀'], ['planned', 'Planned', '📝'], ['dead', 'Died', '🍂'], ['removed', 'Taken out', '🪓'],
]
/** Where a plant came from: quick picks ("Natural" is one that came up on its own). */
export const SOURCES: [string, string][] = [['nursery', 'A nursery'], ['cutting', 'Our own cutting'], ['seed', 'Seed'], ['gift', 'A gift'], ['natural', 'Natural: came up on its own'], ['other', 'Something else']]
export const SOURCE_TEXT: Record<string, string> = { nursery: 'A nursery', cutting: 'Our own cutting', seed: 'Seed', gift: 'A gift', natural: 'Natural: came up on its own' }

/** Which nursery, who gave it, where the seed came from: kept in the same "came from" words, so every app and an
 *  older farm reads them ("A nursery: Green Leaf, Sakleshpur", "A gift from Ravi", "Seed from Aranya"). */
export const SOURCE_WHO: Record<string, [string, string]> = {
  nursery: ['Which nursery', 'its name and town'], gift: ['Who gave it', 'a name'], seed: ['Seed from where', 'optional: a farm, a seed bank, a person'],
}
export function sourceText(kind: string, who: string): string {
  const w = who.trim()
  if (!w) return SOURCE_TEXT[kind] ?? ''
  return kind === 'nursery' ? `A nursery: ${w}` : kind === 'gift' ? `A gift from ${w}` : kind === 'seed' ? `Seed from ${w}` : SOURCE_TEXT[kind] ?? w
}
export function splitSource(text: string | null | undefined): { kind: string; who: string } {
  const t = (text ?? '').trim()
  for (const [k, v] of Object.entries(SOURCE_TEXT)) if (t === v) return { kind: k, who: '' }
  const m = /^A nursery:\s*(.*)$/i.exec(t) ?? null
  if (m) return { kind: 'nursery', who: m[1] }
  const g = /^A gift from\s+(.*)$/i.exec(t)
  if (g) return { kind: 'gift', who: g[1] }
  const s = /^Seed from\s+(.*)$/i.exec(t)
  if (s) return { kind: 'seed', who: s[1] }
  return { kind: '', who: '' }
}
/** Jobs a plant does on the farm. */
const FORM_WORDS: Record<string, string> = { 'Climber/Vine': 'Climber or vine', 'Bamboo/Grass': 'Bamboo or grass' }
const NATIVE_WORDS: Record<string, string> = { Native: 'Native to India', 'Non-native': 'Not native', Verify: 'Not sure yet' }
export const isClimber = (form?: string | null, layer?: string | null) => /climb/i.test(form ?? '') || /^climber$/i.test(layer ?? '')

/** Its latest look (Healthy or Stressed) and when, from its story. */
export function latestHealth(p: Planting): { health: string; at: string } | null {
  for (let i = p.events.length - 1; i >= 0; i--) {
    const h = p.events[i].attrs?.health_status
    if (h) return { health: String(h), at: p.events[i].at }
  }
  return null
}

type Draft = {
  kind: string; variety: string; nickname: string; number: string; count: string; status: string; planted_on: string
  ended_on: string; end_reason: string; source: string; notes: string; support: string; mother: string
  shade_tree: boolean; functions: string[]; layer: string; form: string; native: string
}

export function PlantEdit({ settings, uid, p, plantings, at, onDone, onDeleted }: {
  settings: Settings; uid: string; p: Planting; plantings: Record<string, Planting>; at: [number, number] | null
  onDone: (saved: boolean) => void; onDeleted: () => void
}) {
  const kinds = useKinds(settings)
  const stressed = p.status === 'alive' && latestHealth(p)?.health === 'Stressed'
  const len = fmt(useUnits()).len
  // as it was when the form opened: a sync meanwhile brings a new `p`, which must not change what counts as changed
  const [start] = useState<Draft>(() => ({
    kind: p.common_name ?? p.label ?? '', variety: p.variety ?? '', nickname: p.nickname ?? '', number: p.number != null ? String(p.number) : '',
    count: String(p.count ?? 1), status: stressed ? 'stressed' : p.status, planted_on: p.planted_on ?? '', ended_on: p.ended_on ?? '',
    end_reason: p.end_reason ?? '', source: p.source ?? '', notes: p.notes ?? '', support: p.support_uid ?? '', mother: p.mother_uid ?? '',
    shade_tree: !!p.shade_tree, functions: [...(p.functions ?? [])].sort(), layer: p.canopy_layer ?? '', form: p.growth_form ?? '', native: p.native_status ?? '',
  }))
  const [whoText, setWhoText] = useState(() => splitSource(p.source).who)   // as typed, with the space before the next word
  const [v, setV] = useState(start)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [near, setNear] = useState<NearPlant[] | null | 'lost'>(null)
  const set = <K extends keyof Draft>(k: K, x: Draft[K]) => setV((d) => ({ ...d, [k]: x }))
  const txt = (k: keyof Draft) => (e: { target: { value: string } }) => set(k, e.target.value as never)
  const climber = isClimber(v.form, v.layer)
  const ended = v.status === 'dead' || v.status === 'removed'
  const kindName = v.kind.trim() || p.common_name || 'plant'
  // Trees near it, for a climber to go up: the nearest first, with how many already climb each.
  useEffect(() => {
    if (!climber || !at) return
    plantsNear(settings, at[0], at[1]).then((r) => setNear(r.plants.filter((x) => x.uid !== uid))).catch(() => setNear('lost'))
  }, [climber, at, settings, uid])
  // Plants of the same kind, for "a cutting from".
  const sameKind = useMemo(() => Object.entries(plantings)
    .filter(([u, x]) => u !== uid && x.status === 'alive' && (x.common_name ?? x.label) === (p.common_name ?? p.label))
    .map(([u, x]) => [u, fullName(x)] as [string, string]).sort((a, b) => a[1].localeCompare(b[1], undefined, { numeric: true })), [plantings, uid, p])
  const supports = useMemo(() => {
    const xs = (Array.isArray(near) ? near : []).map((x) => [x.uid, `${x.nickname ? `${x.nickname} (${x.name})` : x.name} · ${len(x.metres)}${x.climbers ? ` · ${x.climbers} on it` : ''}`] as [string, string])
    if (v.support && !xs.some(([u]) => u === v.support)) xs.unshift([v.support, plantings[v.support] ? fullName(plantings[v.support]) : (p.support ?? 'its tree')])
    return xs
  }, [near, v.support, plantings, p.support]) // eslint-disable-line react-hooks/exhaustive-deps
  // what the plant list says this kind can usually do: marked among the jobs, as a hint
  const canDo = useMemo(() => {
    const k = v.kind.trim().toLowerCase()
    const hit = kinds?.kinds.find((x) => x.name.toLowerCase() === k || x.also.some((a) => a.toLowerCase() === k))
    return hit?.jobs ?? []
  }, [kinds, v.kind])
  const pickKind = (k: KindInfo) => setV((d) => ({ ...d, kind: k.name, layer: k.layer ?? d.layer, form: k.form ?? d.form, native: k.native ?? d.native }))

  const save = async () => {
    const b: PlantChange = {}
    const same = (a: unknown, c: unknown) => JSON.stringify(a) === JSON.stringify(c)
    const kindChanged = v.kind.trim() !== start.kind.trim()
    if (kindChanged && v.kind.trim()) b.kind = v.kind.trim()
    for (const k of ['variety', 'nickname', 'planted_on', 'ended_on', 'end_reason', 'source', 'notes', 'support', 'mother'] as const)
      if (v[k].trim() !== start[k].trim()) b[k] = v[k].trim()
    if (!kindChanged && v.number.trim() !== start.number) {
      const n = Number(v.number); if (!Number.isInteger(n) || n < 1) { setErr('Its number should be a whole number, 1 or more.'); return }
      b.number = n
    }
    if (v.count.trim() !== start.count) {
      const n = Number(v.count); if (!Number.isInteger(n) || n < 1) { setErr('How many should be a whole number, 1 or more.'); return }
      b.count = n
    }
    if (v.status !== start.status) {
      if (v.status === 'stressed') b.status = 'stressed'
      else if (v.status === 'alive' && start.status === 'stressed') { b.status = 'alive'; b.health = 'Healthy' }
      else b.status = v.status
    }
    if (v.shade_tree !== start.shade_tree) b.shade_tree = v.shade_tree
    if (!same(v.functions, start.functions)) b.functions = v.functions
    // Its kind's details: only when they differ from what the kind has now (a new kind brings its own).
    for (const [k, col] of [['layer', 'layer'], ['form', 'form'], ['native', 'native']] as const)
      if (v[k] !== start[k] && !(kindChanged && !v[k])) b[col] = v[k]
    if (!Object.keys(b).length) { onDone(false); return }
    setBusy(true); setErr('')
    try { await editPlant(settings, uid, b); onDone(true) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!(await ask(`Delete ${fullName(p)}?\n\nFor a plant added by mistake. One that was really here and has gone is better marked “Died” or “Taken out”, which keeps its story. You can undo this.`, 'Delete it'))) return
    setBusy(true); setErr('')
    try { await deletePlant(settings, uid); onDeleted() } catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  const kindChanged = v.kind.trim() !== start.kind.trim()
  return (
    <form className="pt-form pe" onSubmit={(e) => { e.preventDefault(); save() }}>
      <header className="pe-head">
        <h4>Change its details</h4>
        <p>Its story keeps what each detail was before.</p>
      </header>

      <fieldset className="pe-sec">
        <legend><span aria-hidden>🌱</span> What it is</legend>
        <label className="wide">Kind
          <KindPicker value={v.kind} onChange={(x) => set('kind', x)} onPick={pickKind} kinds={kinds?.kinds} />
        </label>
        {kindChanged && <p className="pe-note wide">It becomes the next {kindName.toLowerCase()} in number order.</p>}
        <label>Variety<input value={v.variety} onChange={txt('variety')} placeholder="optional" /></label>
        <label>Type
          <select value={v.form} onChange={txt('form')}>
            <option value="">Not set</option>
            {v.form && !kinds?.forms.includes(v.form) && <option value={v.form}>{FORM_WORDS[v.form] ?? v.form}</option>}
            {(kinds?.forms ?? []).map((f) => <option key={f} value={f}>{FORM_WORDS[f] ?? f}</option>)}
          </select>
        </label>
        <label>Layer
          <select value={v.layer} onChange={txt('layer')}>
            <option value="">Not set</option>
            {v.layer && !kinds?.layers.includes(v.layer) && <option value={v.layer}>{v.layer}</option>}
            {(kinds?.layers ?? []).map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
        </label>
        <label>Native?
          <select value={v.native} onChange={txt('native')}>
            <option value="">Not set</option>
            {v.native && !kinds?.native.includes(v.native) && <option value={v.native}>{NATIVE_WORDS[v.native] ?? v.native}</option>}
            {(kinds?.native ?? []).map((f) => <option key={f} value={f}>{NATIVE_WORDS[f] ?? f}</option>)}
          </select>
        </label>
        <p className="pe-note wide">Type, layer and native go with the kind: changing them changes every {kindName.toLowerCase()}.</p>
      </fieldset>

      <fieldset className="pe-sec">
        <legend><span aria-hidden>🏷️</span> Name and number</legend>
        <label className="wide">Its own name
          <span className="pe-clear">
            <input value={v.nickname} onChange={txt('nickname')} placeholder="none yet" maxLength={60} />
            {v.nickname && <button type="button" className="x" onClick={() => set('nickname', '')} aria-label="Take its name away" title="Take its name away">×</button>}
          </span>
        </label>
        <label>Number<span className="pe-hash"><i aria-hidden>#</i><input inputMode="numeric" value={kindChanged ? '' : v.number} disabled={kindChanged} placeholder={kindChanged ? 'next' : ''} onChange={txt('number')} /></span></label>
        <label>How many here<input inputMode="numeric" value={v.count} onChange={txt('count')} /></label>
      </fieldset>

      <fieldset className="pe-sec">
        <legend><span aria-hidden>💚</span> How it's doing</legend>
        <div className="pe-status wide" role="radiogroup" aria-label="How it's doing">
          {STATUS.map(([k, l, ic]) => (
            <button key={k} type="button" role="radio" aria-checked={v.status === k} className={`s-${k}${v.status === k ? ' on' : ''}`} onClick={() => set('status', k)}>
              <span aria-hidden>{ic}</span>{l}
            </button>
          ))}
        </div>
        {ended && <>
          <label>When<input type="date" value={v.ended_on} max={todayISO()} onChange={txt('ended_on')} /></label>
          <label>Why<input value={v.end_reason} onChange={txt('end_reason')} placeholder="termites, too much water…" /></label>
        </>}
      </fieldset>

      <fieldset className="pe-sec">
        <legend><span aria-hidden>🪴</span> Where it came from</legend>
        <label>Planted on<input type="date" value={v.planted_on} max={todayISO()} onChange={txt('planted_on')} /></label>
        <label>Came from<input value={v.source} onChange={txt('source')} placeholder="a nursery, seed, a cutting…" /></label>
        <div className="pe-from wide" aria-label="Quick picks for where it came from">
          {SOURCES.filter(([k]) => k !== 'other').map(([k, l]) => {
            const on = splitSource(v.source).kind === k
            return <button key={k} type="button" className={on ? 'on' : ''} onClick={() => set('source', on ? '' : sourceText(k, splitSource(v.source).who))}>{l}</button>
          })}
        </div>
        {SOURCE_WHO[splitSource(v.source).kind] && (() => {
          const { kind, who } = splitSource(v.source)
          return <label className="wide">{SOURCE_WHO[kind][0]}<input value={whoText.trim() === who ? whoText : who} onChange={(e) => { setWhoText(e.target.value); set('source', sourceText(kind, e.target.value)) }} placeholder={SOURCE_WHO[kind][1]} /></label>
        })()}
        <label className="wide">A cutting from
          <select value={v.mother} onChange={txt('mother')}>
            <option value="">No: not a cutting, or not known</option>
            {v.mother && !sameKind.some(([u]) => u === v.mother) && <option value={v.mother}>{plantings[v.mother] ? fullName(plantings[v.mother]) : p.mother}</option>}
            {sameKind.map(([u, n]) => <option key={u} value={u}>{n}</option>)}
          </select>
        </label>
        {(climber || v.support) && (
          <label className="wide">Climbs on
            <select value={v.support} onChange={txt('support')}>
              <option value="">No tree</option>
              {supports.map(([u, n]) => <option key={u} value={u}>{n}</option>)}
            </select>
            {climber && at && !(Array.isArray(near) && near.length > 0) && <small className="pe-note">{near === null ? 'Looking for trees nearby…' : near === 'lost' ? 'The trees nearby could not be read.' : `No tree within ${len(15)} of it on the map.`}</small>}
          </label>
        )}
      </fieldset>

      <fieldset className="pe-sec">
        <legend><span aria-hidden>🐝</span> What it does on the farm</legend>
        <p className="pe-help wide">Pick the jobs <b>you</b> want this plant to do here: they're your plan for it, and the
          reports and Bird Friendly count them. {canDo.length > 0 && <>The ones marked <i className="pe-can" aria-hidden>✦</i> are
          what {v.kind || 'this kind'} can usually do, from the plant list.</>}</p>
        <div className="pe-jobs wide">
          <button type="button" className={v.shade_tree ? 'on' : ''} aria-pressed={v.shade_tree} onClick={() => set('shade_tree', !v.shade_tree)}>Shade tree for Bird Friendly</button>
          {Object.entries(JOBS).sort(([a], [b]) => Number(canDo.includes(b)) - Number(canDo.includes(a))).map(([k, l]) => {
            const on = v.functions.includes(k)
            return <button key={k} type="button" className={on ? 'on' : ''} aria-pressed={on} title={canDo.includes(k) ? `${v.kind || 'This kind'} can usually do this` : undefined}
              onClick={() => set('functions', on ? v.functions.filter((x) => x !== k) : [...v.functions, k].sort())}>{canDo.includes(k) && <i className="pe-can" aria-hidden>✦</i>}{l}</button>
          })}
        </div>
      </fieldset>

      <label className="pe-notes">Notes<textarea rows={3} value={v.notes} onChange={txt('notes')} /></label>
      {err && <p className="pt-err" role="alert">{err}</p>}
      <div className="pt-row pe-foot">
        <button className="solid" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
        <button type="button" className="ghost" onClick={() => onDone(false)}>Cancel</button>
        <button type="button" className="pe-del" disabled={busy} onClick={remove} title="For a plant added by mistake">Delete this plant</button>
      </div>
    </form>
  )
}

// ---------------------------------------------------------------- add to its story
const MOMENTS: [string, string][] = [
  ['note', 'A note'], ['observation', 'Noticed something'], ['measured', 'Measured its height'], ['pruned', 'Pruned'],
  ['mulched', 'Mulched'], ['watered', 'Watered'], ['input_applied', 'Fed or sprayed'], ['pest', 'Pest seen'],
  ['disease', 'Disease seen'], ['harvest', 'Harvested'], ['photo', 'A photo'],
]

export function AddMoment({ settings, uid, label, first, onDone }: { settings: Settings; uid: string; label: string | null; first?: string; onDone: (saved: boolean) => void }) {
  const u = useUnits()
  const [kind, setKind] = useState(first ?? 'note')
  const [day, setDay] = useState(todayISO())
  const [notes, setNotes] = useState('')
  const [h, setH] = useState('')
  const [health, setHealth] = useState<'' | 'Healthy' | 'Stressed'>('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const save = async () => {
    let height_m: number | undefined
    if (kind === 'measured') {
      const n = Number(h.replace(',', '.'))
      if (!h.trim() || !isFinite(n) || n <= 0) { setErr('Give its height as a number.'); return }
      height_m = u.length === 'ft' ? n / 3.28084 : n
    } else if (!notes.trim() && !photo) { setErr('Write something, or add a photo.'); return }
    setBusy(true); setErr('')
    try {
      await addMoment(settings, { planting: uid, label, kind, at: atFor(day), notes: notes.trim(), height_m, health: kind === 'measured' && health ? health : undefined, photo })
      onDone(true)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <form className="pt-form" onSubmit={(e) => { e.preventDefault(); save() }}>
      <h4>Add to its story</h4>
      <label>What<select value={kind} onChange={(e) => setKind(e.target.value)}>{MOMENTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      {kind === 'measured' && (
        <label>Height<span className="pt-unit"><input inputMode="decimal" value={h} onChange={(e) => setH(e.target.value)} autoFocus
          placeholder={u.length === 'ft' ? 'e.g. 4.5' : 'e.g. 1.35'} /><span>{u.length === 'ft' ? 'feet' : 'metres'}</span></span></label>
      )}
      {kind === 'measured' && (
        <label>How it looks<select value={health} onChange={(e) => setHealth(e.target.value as typeof health)}>
          <option value="">Not noted</option><option value="Healthy">Healthy</option><option value="Stressed">Stressed</option>
        </select></label>
      )}
      <label>On<input type="date" value={day} max={todayISO()} onChange={(e) => setDay(e.target.value)} /></label>
      <label>{kind === 'measured' ? 'Note' : 'What happened'}<textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)}
        placeholder={kind === 'measured' ? 'optional, e.g. to the top leaf' : 'In your own words'} /></label>
      <label>Photo<input type="file" accept="image/*" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} /></label>
      {err && <p className="pt-err" role="alert">{err}</p>}
      <div className="pt-row">
        <button className="solid" disabled={busy}>{busy ? 'Saving…' : 'Add it'}</button>
        <button type="button" className="ghost" onClick={() => onDone(false)}>Cancel</button>
      </div>
    </form>
  )
}

// ---------------------------------------------------------------- growth
type Pt = { e: StoryEvent; t: number; h: number }

/** Every height measured, the newest big, how much it grew, and a line of its growth over time. */
export function Growth({ settings, uid, p, live, onChanged, onAddHeight }: { settings: Settings; uid: string; p: Planting; live: boolean; onChanged: () => void; onAddHeight: () => void }) {
  const u = useUnits()
  const unit = u.length === 'ft' ? 'ft' : 'm'
  const pts: Pt[] = useMemo(() => p.events
    .filter((e) => e.kind === 'measured' && typeof e.attrs.height_m === 'number')
    .map((e) => ({ e, t: Date.parse(e.at), h: e.attrs.height_m as number }))
    .filter((x) => isFinite(x.t)).sort((a, b) => a.t - b.t), [p.events])
  const [hover, setHover] = useState<number | null>(null)
  const [list, setList] = useState(false)
  if (!pts.length) {
    return live ? (
      <section className="pt-growth pt-none">
        <h3>Its growth</h3>
        <p className="hint">No height measured yet. Measure it now and then, and its growth is drawn here.</p>
        <button className="ghost" onClick={onAddHeight}>Add a height</button>
      </section>
    ) : null
  }
  const last = pts[pts.length - 1], firstP = pts[0]
  const days = (last.t - firstP.t) / 864e5
  const grew = last.h - firstP.h
  const perYear = days >= 90 ? grew / (days / 365.25) : null

  // The chart: time across, height up from zero (heights are magnitudes, so the axis starts at 0).
  const W = 320, H = 150, L = 38, R = 14, T = 12, B = 24
  const top = niceTop(Math.max(...pts.map((x) => x.h)) * 1.08)
  const t0 = firstP.t, t1 = pts.length > 1 ? last.t : firstP.t + 864e5
  const x = (t: number) => pts.length > 1 ? L + (t - t0) / (t1 - t0) * (W - L - R) : (L + W - R) / 2
  const y = (h: number) => T + (1 - h / top) * (H - T - B)
  const ticks = [0, top / 2, top]
  const line = pts.map((q, i) => `${i ? 'L' : 'M'}${x(q.t).toFixed(1)},${y(q.h).toFixed(1)}`).join(' ')
  const yearOf = (t: number) => new Date(t).getFullYear()
  const xLabels = pts.length > 1 ? (yearOf(t0) === yearOf(t1) ? [niceDay(new Date(t0).toISOString()), niceDay(new Date(t1).toISOString())] : [String(yearOf(t0)), String(yearOf(t1))]) : []
  const hv = hover != null ? pts[hover] : null

  return (
    <section className="pt-growth">
      <h3>Its growth</h3>
      <div className="pt-hero">
        <b>{heightText(last.h, unit)}</b>
        <span>tall on {niceDay(last.e.at)}{pts.length > 1 && grew !== 0 && <> · {grew > 0 ? 'up' : 'down'} {heightText(Math.abs(grew), unit)} since {niceDay(firstP.e.at)}</>}
          {perYear != null && perYear > 0 && <> · about {heightText(perYear, unit)} a year</>}</span>
      </div>
      <div className="pt-chart">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Height over time: ${pts.map((q) => `${heightText(q.h, unit)} on ${niceDay(q.e.at)}`).join(', ')}`}>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" />
              <text x={L - 6} y={y(v) + 4} textAnchor="end" className="axis">{v === 0 ? '0' : heightText(v, unit)}</text>
            </g>
          ))}
          {xLabels.length === 2 && <>
            <text x={L} y={H - 6} className="axis">{xLabels[0]}</text>
            <text x={W - R} y={H - 6} textAnchor="end" className="axis">{xLabels[1]}</text>
          </>}
          {pts.length > 1 && <path d={line} className="line" />}
          {pts.map((q, i) => <circle key={i} cx={x(q.t)} cy={y(q.h)} r={4} className={`dot${hover === i ? ' on' : ''}`} />)}
          <text x={Math.min(x(last.t), W - R)} y={y(last.h) - 9} textAnchor={pts.length > 1 ? 'end' : 'middle'} className="value">{heightText(last.h, unit)}</text>
          {pts.map((q, i) => <circle key={'h' + i} cx={x(q.t)} cy={y(q.h)} r={13} className="hit"
            onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} tabIndex={0} />)}
        </svg>
        {hv && (
          <div className="pt-tip" style={{ left: `${(x(hv.t) / W) * 100}%`, top: `${(y(hv.h) / H) * 100}%` }}>
            <b>{heightText(hv.h, unit)}</b> on {niceDay(hv.e.at)}{hv.e.notes ? <><br />{hv.e.notes}</> : null}
          </div>
        )}
      </div>
      <div className="pt-row">
        {live && <button className="ghost" onClick={onAddHeight}>Add a height</button>}
        <button className="link" onClick={() => setList(!list)}>{list ? 'Hide' : 'Show'} all {pts.length} {pts.length === 1 ? 'height' : 'heights'}</button>
      </div>
      {list && (
        <table className="pt-list">
          <thead><tr><th>On</th><th>Height</th><th>Note</th><th /></tr></thead>
          <tbody>{[...pts].reverse().map((q, i) => (
            <tr key={i}>
              <td>{niceDay(q.e.at)}</td><td className="num">{heightText(q.h, unit)}</td><td>{q.e.notes ?? ''}</td>
              <td>{live && removable(q.e) && <button className="link" onClick={() => takeOut(settings, uid, q.e, onChanged)} aria-label="Take this height out">×</button>}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </section>
  )
}

/** A round number just above the tallest height, for the top of the chart. */
function niceTop(v: number): number {
  if (v <= 0) return 1
  const p = Math.pow(10, Math.floor(Math.log10(v)))
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p
  return 10 * p
}
