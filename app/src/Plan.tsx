// Plan my farm: choose goals, Claude (or the computer model) drafts a plan in metres, accept lines one by one.
// Accepted lines become planned plants on the map (dashed rings). The plan map here is drawn in metres from one
// corner; the spots are turned back into map places on this computer, so no map coordinates or farm name ever
// leave it. Here they are drawn on the real farm map.
import { fmt, getUnits } from './lib/units'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import { baseStyle, useSatellite, type Basemap } from './basemaps'
import { BasemapPicker } from './map/Basemaps'
import { withFarm } from './farmLayers'
import { copyPlan, decidePlan, draftPlan, dropPlan, getAi, getPlans, getTasks, openSettings, planToPlanner, renamePlan, setDesigner, talkPlan, undoPlanTalk, type Settings } from './farm'
import { MONTHS, partsOf, type Parts } from './lib/planParts'
import { printPage } from './Certs'
import { ask as confirm } from './lib/ask'
import type { FarmData, Plan, PlanItem, Plans, Task } from './types'

const HUES = ['#2f7d4f', '#c2702a', '#3f6fb5', '#a04a8a', '#8a8a22', '#2a8f8f', '#b5484a', '#6b5bb5', '#5f7f2a', '#9a6a3a', '#3a7f6a', '#7a4a2a']
const when = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const dueWord = (d: string | null) => d ? new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: d.slice(0, 4) !== String(new Date().getFullYear()) ? 'numeric' : undefined }) : 'someday'
const byWho = (b: string) => (b.startsWith('local:') ? `the computer model (${b.slice(6)})` : b.includes('haiku') ? 'Claude Haiku' : b === 'test' ? 'a test' : 'Claude Opus')

/** The plan on the real farm map: the chosen background (plain, map or satellite), the farm's drawn areas, lines and
 *  plants, and each plan line's spots in its own colour and number. Hover a line to light its spots; click a spot to
 *  find its line. */
function PlanMap({ data, settings, plan, focus, setFocus, onMap }: { data: FarmData | null; settings: Settings; plan?: Plan; focus: string | null; setFocus: (u: string | null) => void; onMap?: (m: maplibregl.Map | null) => void }) {
  const el = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const [bm, setBm] = useState<Basemap>(() => (localStorage.getItem('farmstories.basemap') as Basemap) || 'plain')
  const { picture, wait } = useSatellite(settings)
  const fc = useMemo(() => ({
    type: 'FeatureCollection' as const,
    features: (plan?.items ?? []).flatMap((it, n) => it.status === 'declined' ? [] : (it.map ?? []).map((ll) => ({
      type: 'Feature' as const, geometry: { type: 'Point' as const, coordinates: ll },
      properties: { uid: it.uid, n: n + 1, colour: HUES[n % HUES.length], on: it.status === 'accepted' ? 1 : 0 },
    }))),
  }), [plan])
  const fcRef = useRef(fc)
  fcRef.current = fc
  const ready = !!data
  useEffect(() => {
    if (!el.current || !ready) return
    const m = new maplibregl.Map({ container: el.current, style: { version: 8, sources: {}, layers: [] }, attributionControl: { compact: true } })
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    m.on('click', 'plan-pts', (e: maplibregl.MapLayerMouseEvent) => {
      const u = e.features?.[0]?.properties?.uid
      if (u) { setFocus(String(u)); window.dispatchEvent(new CustomEvent('farmstories:planline', { detail: String(u) })) }
    })
    m.on('mouseenter', 'plan-pts', () => (m.getCanvas().style.cursor = 'pointer'))
    m.on('mouseleave', 'plan-pts', () => (m.getCanvas().style.cursor = ''))
    setMap(m)
    onMap?.(m)
    return () => { onMap?.(null); m.remove(); setMap(null) }
  }, [ready, setFocus, onMap])
  useEffect(() => {
    if (!map || !data) return
    localStorage.setItem('farmstories.basemap', bm)
    map.setStyle(baseStyle(bm, picture), {
      transformStyle: (_p, next) => {
        const st = withFarm(next as maplibregl.StyleSpecification, data, bm)
        return {
          ...st,
          sources: { ...st.sources, plan: { type: 'geojson', data: fcRef.current } },
          layers: [...st.layers,
            { id: 'plan-halo', type: 'circle', source: 'plan', paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 5, 19, 13], 'circle-color': '#ffffff', 'circle-opacity': 0.85 } },
            { id: 'plan-pts', type: 'circle', source: 'plan', paint: {
              'circle-radius': ['interpolate', ['linear'], ['zoom'], 15, 3.5, 19, 10],
              'circle-color': ['case', ['==', ['get', 'on'], 1], ['get', 'colour'], 'rgba(255,255,255,0.15)'],
              'circle-stroke-color': ['get', 'colour'], 'circle-stroke-width': ['interpolate', ['linear'], ['zoom'], 15, 1.5, 19, 3] } },
            { id: 'plan-num', type: 'symbol', source: 'plan', minzoom: 17.5, layout: { 'text-field': ['to-string', ['get', 'n']], 'text-size': 12, 'text-font': ['Noto Sans Bold'], 'text-allow-overlap': false },
              paint: { 'text-color': '#ffffff', 'text-halo-color': ['get', 'colour'], 'text-halo-width': 1.2 } },
          ],
        } as maplibregl.StyleSpecification
      },
    })
  }, [map, bm, picture, data])
  // New plan or a decision: swap the spots and fit the farm and the plan.
  useEffect(() => {
    if (!map) return
    const go = () => {
      (map.getSource('plan') as maplibregl.GeoJSONSource | undefined)?.setData(fc)
      const b = new maplibregl.LngLatBounds()
      for (const f of fc.features) b.extend(f.geometry.coordinates as [number, number])
      for (const f of (data?.['spots.geojson']?.features ?? []) as { geometry?: { coordinates?: [number, number] } }[]) if (f.geometry?.coordinates) b.extend(f.geometry.coordinates)
      if (!b.isEmpty()) map.fitBounds(b, { padding: 50, maxZoom: 19, duration: 0 })
    }
    if (map.isStyleLoaded() && map.getSource('plan')) go()
    else map.once('idle', go)
  }, [map, fc, ready]) // eslint-disable-line react-hooks/exhaustive-deps
  // Light the focused line's spots, dim the rest.
  useEffect(() => {
    if (!map || !map.getLayer('plan-pts')) return
    const op = focus ? ['case', ['==', ['get', 'uid'], focus], 1, 0.25] : 1
    map.setPaintProperty('plan-pts', 'circle-opacity', op as maplibregl.ExpressionSpecification)
    map.setPaintProperty('plan-pts', 'circle-stroke-opacity', op as maplibregl.ExpressionSpecification)
  }, [map, focus])
  return (
    <div className="plan-mapbox">
      <div ref={el} className="planmap-gl" />
      <BasemapPicker value={bm} onChange={setBm} picture={picture} wait={wait} />
      {!data && <p className="hint plan-nomap">The farm map is still loading.</p>}
    </div>
  )
}

function Line({ it, n, busy, decide, focus, picked, setFocus, pick, toPlanner }: { it: PlanItem; n: number; busy: boolean; decide: (s: PlanItem['status']) => void; focus: string | null; picked: boolean; setFocus: (u: string | null) => void; pick: () => void; toPlanner: () => void }) {
  return (
    <article id={`pl-${it.uid}`} className={`fcard planline s-${it.status} ${focus === it.uid ? 'focus' : ''} ${picked ? 'picked' : ''}`} aria-selected={picked}
      onMouseEnter={() => setFocus(it.uid)} onMouseLeave={() => setFocus(null)}
      onClick={(e) => { if (!(e.target as HTMLElement).closest('button, a, input, select')) pick() }}
      title={picked ? 'Picked: its spots are lit on the map. Click again to let go.' : 'Click to keep this line lit on the map'}>
      <header>
        <i className="num" style={{ background: HUES[n % HUES.length] }}>{n + 1}</i>
        <div>
          <h3>{it.count} × {it.what}</h3>
          <p className="meta">{[it.layer, it.area, it.season, it.spacing_m ? `${fmt(getUnits()).len(it.spacing_m)} apart` : ''].filter(Boolean).join(' · ')}</p>
        </div>
      </header>
      {it.why && <p>{it.why}</p>}
      {it.guild && it.guild !== '-' && <p className="guild"><b>Guild</b> {it.guild}</p>}
      <footer>
        {it.status === 'draft' && <>
          <button className="solid" disabled={busy} onClick={() => decide('accepted')} title={`Adds ${it.count} planned plants to the farm's planting records, shown dashed on the map. They become living plants when you log the planting.`}>Add {it.count} planned plants</button>
          <button className="ghost" disabled={busy} onClick={() => decide('declined')}>Leave out</button>
        </>}
        {it.status === 'accepted' && <><span className="ok">✓ {it.plantings.length || it.count} planned plants on the farm</span><button className="ghost" disabled={busy} onClick={() => decide('draft')}>Undo</button></>}
        {it.status === 'declined' && <><span className="faint">Left out</span><button className="ghost" disabled={busy} onClick={() => decide('draft')}>Bring back</button></>}
        {it.status !== 'declined' && (it.task
          ? <span className={`pl-task ${it.task.status === 'done' ? 'done' : ''}`} title="A task in the Planner, with steps: get the plants, mark the spots, plant, log it">
              📋 {it.task.status === 'done' ? 'Done in the Planner' : `In the Planner · ${dueWord(it.task.due)}`}</span>
          : <button className="ghost pl-add" disabled={busy} onClick={toPlanner} title="A task in the Planner, due when its season starts">＋ Planner</button>)}
      </footer>
    </article>
  )
}

/** A small picture for a note's heading, by its words (the planner names them freely). */
const NOTE_ICONS: [RegExp, string][] = [
  [/water|rain|irrigat|drip|well|stream|pond/i, '💧'], [/worr|risk|caution|careful|watch/i, '⚠️'], [/soil|compost|mulch|carbon/i, '🪱'],
  [/sector|wind|sun|shade|slope|climate|weather|frost|fire/i, '🧭'], [/coffee/i, '☕'], [/bird|wildlife|insect|pollinat|bee/i, '🐦'],
  [/what i see|now|today|the farm|overview|layout|zone/i, '👀'], [/money|cost|income|price|market|sell/i, '💰'],
  [/tree|canopy|forest|hedge|windbreak/i, '🌳'], [/pest|disease|weed|invasive/i, '🐛'], [/labour|work|people|time/i, '🧑‍🌾'],
  [/certif|organic|bird friendly|smithsonian/i, '✅'], [/assum|check|unsure|question/i, '❓'],
]
const noteIcon = (title: string) => NOTE_ICONS.find(([re]) => re.test(title))?.[1] ?? '📝'

/** Overview, year by year, month by month: the plan's readable parts on screen. */
function PlanRead({ parts, tab }: { parts: Parts; tab: 'overview' | 'years' | 'months' }) {
  const now = new Date().getMonth() + 1
  if (tab === 'overview') return (
    <div className="pr-overview">
      {parts.overview && <p className="serif lede">{parts.overview}</p>}
      {parts.notes.length > 0 && <div className="pr-notes">
        {parts.notes.map((n, i) => <article key={i} className="pr-note"><h4><span className="pr-ic" aria-hidden>{noteIcon(n.title)}</span>{n.title}</h4><p>{n.text}</p></article>)}
      </div>}
      {parts.avoid.length > 0 && <div className="pr-avoid"><h4><span className="pr-ic" aria-hidden>🚫</span>Never plant here</h4>
        <ul>{parts.avoid.map((x, i) => <li key={i}><b>{x.plant}</b>{x.why && <span> · {x.why}</span>}</li>)}</ul></div>}
      {!parts.overview && !parts.notes.length && <p className="hint">This plan has no overview.</p>}
    </div>
  )
  if (tab === 'years') return parts.years.length ? (
    <ol className="pr-years">
      {parts.years.map((y, i) => <li key={i}><b>{y.when}</b><ul>{y.steps.map((t, j) => <li key={j}>{t}</li>)}</ul></li>)}
    </ol>
  ) : <p className="hint">This plan has no year-by-year steps. Draft a new plan to get them.</p>
  const by = new Map(parts.months.map((m) => [m.month, m.steps]))
  return parts.months.length ? (
    <div className="pr-months">
      {MONTHS.map((name, i) => (
        <article key={name} className={`pr-month ${i + 1 === now ? 'now' : ''} ${by.get(i + 1)?.length ? '' : 'empty'}`}>
          <h4>{name}{i + 1 === now && <small> · now</small>}</h4>
          {by.get(i + 1)?.length ? <ul>{by.get(i + 1)!.map((t, j) => <li key={j}>{t}</li>)}</ul> : <p className="faint">Nothing special</p>}
        </article>
      ))}
    </div>
  ) : <p className="hint">This plan has no month-by-month steps. Draft a new plan to get them.</p>
}

/** Talk the plan over with the planner that drafted it: ask why, or ask for a change. A change rewrites the lines
 *  still to decide (lines already added stay on the farm) and can be undone one step. */
const TRY = ['Why did you choose these trees?', 'Move the fruit trees closer to the house', 'Fewer plants, and only ones that need no watering', 'Add a windbreak on the west side', 'Make it cheaper to start this year']
function PlanTalk({ plan, busy, say, undo }: { plan: Plan; busy: boolean; say: (t: string) => Promise<boolean>; undo: () => void }) {
  const [text, setText] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const chat = plan.chat ?? []
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [chat.length, busy])
  const send = async (t: string) => { const w = t.trim(); if (!w || busy) return; setText(''); if (!await say(w)) setText(w) }
  return (
    <div className="pt-talk">
      <p className="hint">Ask the planner about this plan, or tell it what to change. It sees the plan, the farm in metres and what you said before. A change redraws the lines still to decide; lines you added stay on the farm.</p>
      <div className="pt-log" aria-live="polite">
        {chat.length === 0 && <div className="pt-try">{TRY.map((t) => <button key={t} className="chip" disabled={busy} onClick={() => send(t)}>{t}</button>)}</div>}
        {chat.map((m, i) => (
          <div key={i} className={`pt-msg ${m.role === 'person' ? 'pt-me' : 'pt-ai'}`}>
            <p>{m.text}</p>
            {m.role === 'planner' && m.changed && m.by !== 'undo' && <small>✎ The plan changed · {byWho(m.by ?? '')}</small>}
          </div>
        ))}
        {busy && <div className="pt-msg pt-ai thinking"><p>Thinking… (a minute or two for a change)</p></div>}
        <div ref={end} />
      </div>
      <form className="pt-say" onSubmit={(e) => { e.preventDefault(); send(text) }}>
        <textarea rows={2} value={text} placeholder="e.g. Put the jackfruit on the east edge instead, and add pepper on the silver oaks" disabled={busy}
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(text) } }} aria-label="Say to the planner" />
        <div className="pt-go">
          {plan.can_undo && <button type="button" className="ghost" disabled={busy} onClick={undo} title="Back to the plan before the last change">↶ Undo that change</button>}
          <button className="solid" disabled={busy || !text.trim()}>Send</button>
        </div>
      </form>
    </div>
  )
}

/** Detail pages for the print: the plan cut into pieces, each pictured close up to fill a page. */
type Detail = { img: string; label: string; lines: { n: number; what: string; here: number; colour: string }[] }

/** The plan on paper, all of it in one place: overview and notes, the map, year by year, the 12 months, every line
 *  with a box to tick in the field, and the plan's tasks in the Planner with their steps. */
function PlanSheet({ plan, goals, snap, parts, tasks, details }: { plan: Plan; goals: Record<string, string>; snap: string | null; parts: Parts; tasks: Task[]; details: Detail[] }) {
  const word = { draft: 'To decide', accepted: 'Added', declined: 'Left out' } as const
  const by = new Map(parts.months.map((m) => [m.month, m.steps]))
  return (
    <section className="print-only plan-sheet">
      <p className="ps-eyebrow">Plan my farm · printed {when(new Date().toISOString())}</p>
      <h1>{plan.name}</h1>
      <p className="ps-meta">Drafted {when(plan.at)} by {byWho(plan.by)} · {plan.goals.map((g) => goals[g] ?? g).join(' · ')}</p>
      {parts.overview && <p className="ps-sum">{parts.overview}</p>}
      {snap && <img className="ps-map" src={snap} alt="The plan on the farm map" />}
      {snap && details.length > 0 && <p className="ps-meta">The boxes on the map are the close-up pages at the end ({details.length}).</p>}
      {parts.notes.length > 0 && <div className="ps-notesgrid">
        {parts.notes.map((n, i) => <div key={i}><b>{n.title}</b> {n.text}</div>)}
      </div>}
      {parts.years.length > 0 && <>
        <h2>Year by year</h2>
        <table><tbody>{parts.years.map((y, i) => <tr key={i}><th scope="row">{y.when}</th><td>{y.steps.join(' · ')}</td></tr>)}</tbody></table>
      </>}
      {parts.months.length > 0 && <>
        <h2>Month by month</h2>
        <table className="ps-months"><tbody>{MONTHS.map((m, i) => <tr key={m}><td className="ps-box">☐</td><th scope="row">{m}</th><td>{(by.get(i + 1) ?? []).join(' · ') || '·'}</td></tr>)}</tbody></table>
      </>}
      <h2>What to plant</h2>
      <table>
        <thead><tr><th aria-label="Done" /><th>#</th><th>What</th><th>Where</th><th>When</th><th>Why</th><th>Now</th></tr></thead>
        <tbody>
          {plan.items.map((it, n) => (
            <tr key={it.uid} className={it.status}>
              <td className="ps-box">☐</td>
              <td><i className="num" style={{ background: HUES[n % HUES.length] }}>{n + 1}</i></td>
              <td><b>{it.count} × {it.what}</b>{(it.layer || it.spacing_m) && <><br /><span>{[it.layer, it.spacing_m ? `${fmt(getUnits()).len(it.spacing_m)} apart` : ''].filter(Boolean).join(' · ')}</span></>}</td>
              <td>{it.area || '·'}</td>
              <td>{it.season || '·'}{it.task && <><br /><span>Planner: {dueWord(it.task.due)}</span></>}</td>
              <td>{it.why}{it.guild && it.guild !== '-' && <><br /><span>Guild: {it.guild}</span></>}</td>
              <td>{word[it.status]}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {tasks.length > 0 && <>
        <h2>In the Planner</h2>
        <table className="ps-tasks"><tbody>{tasks.map((t) => (
          <tr key={t.uid}><td className="ps-box">{t.status === 'done' ? '☑' : '☐'}</td><th scope="row">{dueWord(t.due)}</th>
            <td><b>{t.title}</b>{t.attrs.steps?.length ? <><br /><span>{t.attrs.steps.map((x) => (x.done ? '✓ ' : '') + x.text).join(' · ')}</span></> : null}</td></tr>
        ))}</tbody></table>
      </>}
      {parts.avoid.length > 0 && <p className="ps-avoid"><b>Never plant here:</b> {parts.avoid.map((x) => x.plant + (x.why ? ` (${x.why})` : '')).join('; ')}</p>}
      <div className="ps-notes"><b>Notes from the field</b></div>
      {details.map((d, i) => (
        <div key={i} className="ps-detail">
          <p className="ps-eyebrow">{plan.name} · close-up {i + 1} of {details.length} · {d.label}</p>
          <img src={d.img} alt={`Close-up ${i + 1}: ${d.label}`} />
          <p className="ps-dlines">{d.lines.map((l) => <span key={l.n}><i className="num" style={{ background: l.colour }}>{l.n}</i> {l.what}{l.here > 1 ? ` (${l.here} here)` : ''}</span>)}</p>
        </div>
      ))}
    </section>
  )
}

export function PlanPage({ settings, live, data, onChanged, go }: { settings: Settings; live: boolean; data: FarmData | null; onChanged: () => void; go?: (v: 'planner') => void }) {
  const [p, setP] = useState<Plans | null>(null)
  const [goals, setGoals] = useState<string[]>(['birds', 'soil'])
  const [note, setNote] = useState('')
  const [use, setUse] = useState<'auto' | 'claude' | 'local'>('auto')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [which, setWhich] = useState<string | null>(null)
  const [focus, setFocus] = useState<string | null>(null)
  const [picked, setPicked] = useState<string | null>(null)   // a line clicked: stays lit on the map until let go
  const [asking, setAsking] = useState(false)
  const [show, setShow] = useState<'all' | 'draft' | 'accepted' | 'declined'>('all')
  const [naming, setNaming] = useState<string | null>(null)
  const [said, setSaid] = useState('')
  const [snap, setSnap] = useState<string | null>(null)
  const [tab, setTab] = useState<'overview' | 'years' | 'months' | 'lines' | 'talk'>('overview')
  const [printTasks, setPrintTasks] = useState<Task[]>([])
  const [details, setDetails] = useState<Detail[]>([])
  const [printing, setPrinting] = useState<string | false>(false)
  const [aiOn, setAiOn] = useState(true)
  useEffect(() => {   // AI on or off for the farm (Settings › AI), again whenever it changes there
    if (!live) return
    const look = () => getAi(settings).then((a) => setAiOn(a.on)).catch(() => setAiOn(true))
    look()
    window.addEventListener('farmstories:ai', look); return () => window.removeEventListener('farmstories:ai', look)
  }, [settings, live])
  const mapRef = useRef<maplibregl.Map | null>(null)
  const onMap = useCallback((m: maplibregl.Map | null) => { mapRef.current = m }, [])
  useEffect(() => {   // a spot clicked on the plan's map: show its line
    const f = (e: Event) => { setPicked((e as CustomEvent).detail); setTab('lines'); setShow('all'); setTimeout(() => document.getElementById(`pl-${(e as CustomEvent).detail}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 60) }
    window.addEventListener('farmstories:planline', f); return () => window.removeEventListener('farmstories:planline', f)
  }, [])
  useEffect(() => { if (!said) return; const t = setTimeout(() => setSaid(''), 6000); return () => clearTimeout(t) }, [said])
  useEffect(() => {
    if (live) getPlans(settings).then(setP).catch((e: Error) => setErr(e.message))
  }, [settings, live])
  const plan = useMemo(() => p?.plans.find((x) => x.uid === which) ?? p?.plans[0], [p, which])
  const parts = useMemo(() => (plan ? partsOf(plan) : null), [plan])
  /** Pick a line (or let it go): it stays lit, and the map moves to its spots. */
  const pickLine = (uid: string) => {
    const next = picked === uid ? null : uid
    setPicked(next)
    const m = mapRef.current, it = plan?.items.find((x) => x.uid === next)
    if (!m || !it?.map?.length) return
    const b = new maplibregl.LngLatBounds()
    for (const ll of it.map) b.extend(ll as [number, number])
    m.fitBounds(b, { padding: 80, maxZoom: 19.5, duration: 600 })
  }
  useEffect(() => {   // Escape lets a picked line go; a new plan starts with none
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape') setPicked(null) }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [])
  useEffect(() => { setPicked(null) }, [plan?.uid])
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to plan it.</p></div>
  if (!p) return <div className="page">{err ? <p className="err">{err}</p> : <p className="hint">Opening the plans…</p>}</div>

  const ask = async () => {
    setBusy(true); setErr('')
    try { const out = await draftPlan(settings, goals, note, use); setP(out); setWhich(out.plans[0]?.uid ?? null); setAsking(false); setShow('all'); setTab('overview') } catch (e) { setErr((e as Error).message) }
    setBusy(false)
  }
  const decide = async (uid: string, s: PlanItem['status']) => {
    setBusy(true)
    try { const out = await decidePlan(settings, uid, s); setP({ ...p, plans: p.plans.map((x) => out.plans.find((y) => y.uid === x.uid) ?? x) }); onChanged() } catch (e) { setErr((e as Error).message) }
    setBusy(false)
  }
  const pdc = async (on: boolean) => {
    const d = await setDesigner(settings, { ...p.designer, pdc: on }); setP({ ...p, designer: d })
  }
  const accepted = plan?.items.filter((i) => i.status === 'accepted').length ?? 0
  const open = plan?.items.filter((i) => i.status === 'draft') ?? []
  const planned = plan?.items.filter((i) => i.status === 'accepted').reduce((n, i) => n + (i.plantings.length || i.count), 0) ?? 0
  const addAll = async () => { for (const it of open) await decide(it.uid, 'accepted') }
  const showAsk = asking || !plan
  const toPlan = plan?.items.filter((i) => i.status !== 'declined' && !i.task) ?? []
  const inPlanner = plan?.items.filter((i) => i.task).length ?? 0
  const run = async (f: () => Promise<Plans>, msg?: (o: Plans) => string) => {
    setBusy(true); setErr('')
    try { const out = await f(); setP(out); if (msg) setSaid(msg(out)); return out } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const rename = async () => {
    if (!plan || naming === null) return
    if (naming.trim() && naming.trim() !== plan.name) await run(() => renamePlan(settings, plan.uid, naming))
    setNaming(null)
  }
  const copy = async () => {
    if (!plan) return
    const out = await run(() => copyPlan(settings, plan.uid), () => 'A copy to try another version: its lines are to decide again.')
    if (out && 'made' in out) setWhich(String(out.made))
  }
  const drop = async () => {
    if (!plan) return
    const left = plan.items.filter((i) => i.status === 'accepted').reduce((n, i) => n + (i.plantings.length || i.count), 0)
    if (!await confirm(`Delete the plan \u201c${plan.name}\u201d?\n\n${left ? `The ${left} planned plants it added stay on the farm map (undo its lines first to take them off). ` : ''}${inPlanner ? 'Its tasks stay in the Planner. ' : ''}The farm file keeps it, marked deleted.`, 'Delete the plan')) return
    await run(() => dropPlan(settings, plan.uid), () => 'Plan deleted.')
    setWhich(null)
  }
  const toPlanner = (items?: string[]) => plan && run(() => planToPlanner(settings, plan.uid, items),
    (o) => { const n = (o as Plans & { added: number }).added; return n ? `${n} ${n === 1 ? 'task' : 'tasks'} added to the Planner, in the list \u201c🌱 ${plan.name}\u201d, each due when its season starts.` : 'Those lines are in the Planner already.' })
  // The map is drawn by the graphics card, so it is pictured first, then the page prints with the pictures: the whole
  // plan (with boxes for the close-ups), then each box close up, a page each, so every number can be read.
  const print = async () => {
    const want = new Set(plan?.items.map((i) => i.task?.uid).filter(Boolean) as string[])
    if (want.size) {
      try {
        const [o, d] = await Promise.all([getTasks(settings), getTasks(settings, { done: true })])
        const seen = new Map([...o.tasks, ...d.tasks].filter((t) => want.has(t.uid)).map((t) => [t.uid, t]))
        setPrintTasks([...seen.values()].sort((a, b) => (a.due ?? '9').localeCompare(b.due ?? '9')))
      } catch { setPrintTasks([]) }
    } else setPrintTasks([])
    const m = mapRef.current
    if (!m || !plan) { setDetails([]); printPage(); return }
    setPrinting('Picturing the map…')
    try {
      const out = await pictureForPrint(m, plan, (d, n) => setPrinting(`Picturing the map… ${d} of ${n}`))
      setSnap(out.whole); setDetails(out.details)
    } catch (e) { console.warn('The map could not be pictured for printing:', e); setDetails([]) }
    setPrinting(false)
    setTimeout(printPage, 300)
  }
  const say = async (text: string) => {
    if (!plan) return false
    setBusy(true); setErr('')
    try { const out = await talkPlan(settings, plan.uid, text, use); setP({ ...p, plans: p.plans.map((x) => out.plans.find((y) => y.uid === x.uid) ?? x) }); onChanged(); return true }
    catch (e) { setErr((e as Error).message); return false } finally { setBusy(false) }
  }
  const undoTalk = async () => {
    if (!plan) return
    setBusy(true); setErr('')
    try { const out = await undoPlanTalk(settings, plan.uid); setP({ ...p, plans: p.plans.map((x) => out.plans.find((y) => y.uid === x.uid) ?? x) }) }
    catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="page plan">
      {plan && parts && <PlanSheet plan={plan} goals={p.goals} snap={snap} parts={parts} tasks={printTasks} details={details} />}
      <div className="fp-head plan-top no-print">
        <div>
          <p className="eyebrow">Plan my farm</p>
          <h1 className="serif">{plan ? 'Your plan' : 'Plan what to plant next'}</h1>
          <ol className="plan-steps">
            <li className={showAsk ? 'on' : 'done'}>Choose what the farm needs</li>
            <li className={!showAsk && open.length ? 'on' : !showAsk ? 'done' : ''}>Look at each line on the map</li>
            <li className={!showAsk && !open.length ? 'on' : ''}>Add the ones you like: they become planned plants</li>
          </ol>
        </div>
        {plan && !asking && <button className="ghost" onClick={() => setAsking(true)}>Draft a new plan</button>}
      </div>
      {p.plans.length > 0 && (
        <nav className="plan-shelf no-print" aria-label="Your plans">
          {p.plans.map((x) => {
            const added = x.items.filter((i) => i.status === 'accepted').length
            const tasks = x.items.filter((i) => i.task).length
            return (
              <button key={x.uid} className={`ps-card ${plan?.uid === x.uid && !asking ? 'on' : ''}`} aria-pressed={plan?.uid === x.uid}
                onClick={() => { setWhich(x.uid); setAsking(false); setShow('all'); setNaming(null) }}>
                <b>{x.name}</b>
                <span>{when(x.at)} · {x.items.length} lines</span>
                <span className="ps-bar"><i style={{ width: `${x.items.length ? (added / x.items.length) * 100 : 0}%` }} /></span>
                <span>{added} added{tasks ? ` · 📋 ${tasks} in the Planner` : ''}</span>
              </button>
            )
          })}
          <button className={`ps-card ps-new ${asking ? 'on' : ''}`} onClick={() => setAsking(true)}><b>＋ A new plan</b><span>Choose goals, get a draft</span></button>
        </nav>
      )}
      {showAsk && <section className="plan-ask fcard no-print">
        <h2 className="serif">What should the farm do next?</h2>
        <div className="chips" role="group" aria-label="Goals">
          {Object.entries(p.goals).map(([k, v]) => (
            <button key={k} className={`chip ${goals.includes(k) ? 'on' : ''}`} aria-pressed={goals.includes(k)}
              onClick={() => setGoals(goals.includes(k) ? goals.filter((g) => g !== k) : [...goals, k])}>{v}</button>
          ))}
        </div>
        <textarea rows={3} placeholder="Anything else? e.g. the east edge floods in August; we'd like more shade by the house." value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="plan-go">
          <label className="pdc"><input type="checkbox" checked={p.designer.pdc} onChange={(e) => pdc(e.target.checked)} /> I hold a Permaculture Design Certificate <span className="faint">(zones, sectors and guilds in the plan)</span></label>
          <div className="seg" role="radiogroup" aria-label="Who drafts">
            {(['auto', 'claude', 'local'] as const).map((u) => (
              <button key={u} role="radio" aria-checked={use === u} className={use === u ? 'on' : ''} onClick={() => setUse(u)}>
                {u === 'auto' ? 'Claude, else computer' : u === 'claude' ? 'Claude only' : 'Computer only (offline)'}
              </button>
            ))}
          </div>
          <button className="solid big" disabled={busy || !goals.length || !aiOn} onClick={ask}>{busy ? 'Drafting… (a minute or two)' : 'Draft a plan'}</button>
        </div>
        {!aiOn && <p className="plan-aioff" role="status">Drafting a plan needs AI, which is turned off for this farm.
          <button className="solid" onClick={() => { openSettings('ai'); }}>Turn on AI in Settings</button></p>}
        {err && <p className="err">{err}</p>}
        <p className="hint">The planner sees the farm in metres from one corner, what grows where and the usual weather. It never sees the farm's name, its place on the map, land records or rare plants.</p>
        {plan && <button className="ghost" onClick={() => setAsking(false)}>Back to the plan</button>}
      </section>}

      {plan ? (
        <section className="plan-body no-print">
          <div className="plan-map fcard">
            <PlanMap data={data} settings={settings} plan={plan} focus={focus ?? picked} setFocus={setFocus} onMap={onMap} />
            <p className="legend"><span className="lg-ring" /> a spot to decide <span className="lg-dot" /> added as planned · numbers match the lines · click a spot to find its line</p>
          </div>
          <div className="plan-lines">
            <header className="plan-head">
              <div>
                {naming === null
                  ? <h2 className="serif plan-name">{plan.name} <button className="ghost icon" onClick={() => setNaming(plan.name)} aria-label="Rename the plan" title="Rename">✎</button></h2>
                  : <form className="plan-rename" onSubmit={(e) => { e.preventDefault(); rename() }}>
                      <input autoFocus value={naming} maxLength={80} onChange={(e) => setNaming(e.target.value)} onKeyDown={(e) => e.key === 'Escape' && setNaming(null)} aria-label="The plan's name" />
                      <button className="solid" disabled={busy || !naming.trim()}>Save</button>
                      <button type="button" className="ghost" onClick={() => setNaming(null)}>Cancel</button>
                    </form>}
                <p className="eyebrow">Drafted {when(plan.at)} by {byWho(plan.by)} · kept in the farm file</p>
                <div className="plan-actions">
                  {toPlan.length > 0
                    ? <button className="solid" disabled={busy} onClick={() => toPlanner()} title="Each line not left out becomes a task with steps, due when its season starts">📋 Add to the Planner ({toPlan.length})</button>
                    : inPlanner > 0 && <button className="ghost" onClick={() => go?.('planner')}>📋 All in the Planner: open it</button>}
                  <button className="ghost" disabled={!!printing} onClick={print}>{printing || '🖨 Print'}</button>
                  <button className="ghost" disabled={busy} onClick={copy} title="Try another version without changing this one">⧉ Make a copy</button>
                  <button className="ghost danger" disabled={busy} onClick={drop}>Delete</button>
                </div>
                {said && <p className="ok plan-said" role="status">{said}{said.includes('Planner') && go && <> <button className="link" onClick={() => go('planner')}>Open the Planner</button></>}</p>}
                {err && !showAsk && <p className="err">{err}</p>}
                <div className="plan-progress"><span style={{ width: `${plan.items.length ? (accepted / plan.items.length) * 100 : 0}%` }} /></div>
                <p className="hint">{accepted} of {plan.items.length} lines added{planned ? `: ${planned} planned plants on the farm` : ''}. Added plants go into the farm's planting records as planned (dashed on the map) and become living plants when you log the planting.</p>
              </div>
            </header>
            <nav className="plan-tabs" role="tablist" aria-label="The plan">
              {([['overview', 'Overview'], ['years', 'Year by year'], ['months', 'Month by month'], ['lines', `What to plant (${plan.items.length})`], ['talk', `💬 Talk it over${plan.chat?.length ? ` (${Math.ceil(plan.chat.length / 2)})` : ''}`]] as const).map(([k, l]) =>
                <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}
            </nav>
            {tab !== 'lines' && tab !== 'talk' && parts && <PlanRead parts={parts} tab={tab} />}
            {tab === 'talk' && <PlanTalk plan={plan} busy={busy} say={say} undo={undoTalk} />}
            {tab === 'lines' && <>
            <div className="plan-tools">
              <div className="seg" role="radiogroup" aria-label="Show">
                {([['all', 'All'], ['draft', `To decide (${open.length})`], ['accepted', `Added (${accepted})`], ['declined', 'Left out']] as const).map(([k, l]) =>
                  <button key={k} role="radio" aria-checked={show === k} className={show === k ? 'on' : ''} onClick={() => setShow(k)}>{l}</button>)}
              </div>
              {open.length > 1 && <button className="ghost" disabled={busy} onClick={addAll}>Add all {open.length}</button>}
            </div>
            <div className="planlines">
              {plan.items.map((it, n) => (show === 'all' || it.status === show) && <Line key={it.uid} it={it} n={n} busy={busy} decide={(s) => decide(it.uid, s)} focus={focus ?? picked} picked={picked === it.uid} setFocus={setFocus} pick={() => pickLine(it.uid)} toPlanner={() => toPlanner([it.uid])} />)}
            </div>
            </>}
          </div>
        </section>
      ) : (
        <p className="hint no-print">No plans yet. Choose goals and press Draft a plan.</p>
      )}
    </div>
  )
}

/** Pictures for the print. The map is made page-shaped and sharp for a moment (it is clipped by its box on screen, but
 *  draws whole): first the whole plan with numbered boxes, then each box that has spots in it, close up (about 140 m
 *  across). Then the map goes back as it was. */
async function pictureForPrint(m: maplibregl.Map, plan: Plan, step: (done: number, of: number) => void): Promise<{ whole: string; details: Detail[] }> {
  const W = 800, H = 900, ACROSS = 140   // CSS pixels of the page-shaped map (drawn at twice that); metres across one close-up
  const box = m.getContainer(), was = { w: box.style.width, h: box.style.height }, ratio = m.getPixelRatio(), cam = { center: m.getCenter(), zoom: m.getZoom() }
  const numSize = m.getLayer('plan-num') ? m.getLayoutProperty('plan-num', 'text-size') : undefined
  const settle = () => new Promise<void>((r) => { const t = setTimeout(r, 12000); m.once('idle', () => { clearTimeout(t); r() }) })
  const shot = () => new Promise<string>((r) => {
    const t = setTimeout(() => r(m.getCanvas().toDataURL('image/jpeg', 0.92)), 4000)
    m.once('render', () => { clearTimeout(t); r(m.getCanvas().toDataURL('image/jpeg', 0.92)) }); m.triggerRepaint()
  })
  box.style.width = `${W}px`; box.style.height = `${H}px`
  m.setPixelRatio(Math.max(2, ratio)); m.resize()
  try { if (numSize !== undefined) m.setLayoutProperty('plan-num', 'text-size', 15) } catch { /* the map is still loading */ }
  try {
    if (!m.isStyleLoaded()) await settle()
    const shown = plan.items.map((it, n) => ({ it, n })).filter(({ it }) => it.status !== 'declined')
    const pts = shown.flatMap(({ it, n }) => (it.map ?? []).map((ll) => ({ ll: ll as [number, number], n })))
    if (!pts.length) { await settle(); return { whole: await shot(), details: [] } }
    const lat = pts.reduce((a, p) => a + p.ll[1], 0) / pts.length
    const kx = 111320 * Math.cos((lat * Math.PI) / 180), ky = 110574
    const lon0 = Math.min(...pts.map((p) => p.ll[0])), lat0 = Math.min(...pts.map((p) => p.ll[1]))
    const xs = pts.map((p) => (p.ll[0] - lon0) * kx), ys = pts.map((p) => (p.ll[1] - lat0) * ky)
    const tw = ACROSS, th = (ACROSS * H) / W
    const spanX = Math.max(...xs) + 10, spanY = Math.max(...ys) + 10
    const nx = Math.max(1, Math.ceil(spanX / tw)), ny = Math.max(1, Math.ceil(spanY / th))
    const ox = (spanX - nx * tw) / 2 - 5, oy = (spanY - ny * th) / 2 - 5   // the grid centred on the spots
    const dir = (c: number, r: number) => {
      const ns = ny === 1 ? '' : r === ny - 1 ? 'north' : r === 0 ? 'south' : 'middle'
      const ew = nx === 1 ? '' : c === 0 ? 'west' : c === nx - 1 ? 'east' : 'middle'
      return [ns, ew].filter(Boolean).join('-').replace('middle-middle', 'middle') || 'the whole plan'
    }
    const corner = (x: number, y: number): [number, number] => [lon0 + x / kx, lat0 + y / ky]
    const tiles: { c: number; r: number; ll: [number, number][]; lines: Detail['lines'] }[] = []
    for (let r = ny - 1; r >= 0; r--) for (let c = 0; c < nx; c++) {
      const x0 = ox + c * tw, y0 = oy + r * th
      const count = new Map<number, number>()
      pts.forEach((p, i) => { if (xs[i] >= x0 && xs[i] < x0 + tw && ys[i] >= y0 && ys[i] < y0 + th) count.set(p.n, (count.get(p.n) ?? 0) + 1) })
      if (!count.size) continue
      tiles.push({ c, r, ll: [corner(x0, y0), corner(x0 + tw, y0 + th)],
        lines: [...count].sort((a, b) => a[0] - b[0]).map(([n, here]) => ({ n: n + 1, what: `${plan.items[n].count} × ${plan.items[n].what}`, here, colour: HUES[n % HUES.length] })) })
    }
    const many = tiles.length > 1
    if (many) try {   // the whole plan, with the close-ups' boxes numbered on it (left off if the map won't take them)
      m.addSource('print-tiles', { type: 'geojson', data: { type: 'FeatureCollection', features: tiles.map((t, i) => ({ type: 'Feature', properties: { n: String(i + 1) },
        geometry: { type: 'Polygon', coordinates: [[t.ll[0], [t.ll[1][0], t.ll[0][1]], t.ll[1], [t.ll[0][0], t.ll[1][1]], t.ll[0]]] } })) } })
      m.addLayer({ id: 'print-tiles-line', type: 'line', source: 'print-tiles', paint: { 'line-color': '#111', 'line-width': 1.5, 'line-dasharray': [3, 2] } })
      m.addLayer({ id: 'print-tiles-n', type: 'symbol', source: 'print-tiles', layout: { 'text-field': ['get', 'n'], 'text-size': 24, 'text-font': ['Noto Sans Bold'], 'text-allow-overlap': true },
        paint: { 'text-color': '#111', 'text-halo-color': '#fff', 'text-halo-width': 2.5 } })
    } catch { /* printed without the boxes */ }
    const all = new maplibregl.LngLatBounds()
    for (const p of pts) all.extend(p.ll)
    for (const t of tiles) { all.extend(t.ll[0]); all.extend(t.ll[1]) }
    m.fitBounds(all, { padding: 24, maxZoom: 19, duration: 0 })
    await settle()
    step(1, tiles.length + 1)
    const whole = await shot()
    if (!many) return { whole, details: [] }
    if (m.getLayer('print-tiles-n')) { m.removeLayer('print-tiles-n'); m.removeLayer('print-tiles-line'); m.removeSource('print-tiles') }
    const details: Detail[] = []
    for (const t of tiles.slice(0, 24)) {
      m.fitBounds(new maplibregl.LngLatBounds(t.ll[0], t.ll[1]), { padding: 0, duration: 0, maxZoom: 21 })
      await settle()
      step(details.length + 2, Math.min(tiles.length, 24) + 1)
      details.push({ img: await shot(), label: `${dir(t.c, t.r)} (box ${details.length + 1} on the first map)`, lines: t.lines })
    }
    return { whole, details }
  } finally {
    try {
      if (m.getLayer('print-tiles-n')) { m.removeLayer('print-tiles-n'); m.removeLayer('print-tiles-line'); m.removeSource('print-tiles') }
      if (numSize !== undefined) m.setLayoutProperty('plan-num', 'text-size', numSize)
    } catch { /* the map was reloaded meanwhile */ }
    box.style.width = was.w; box.style.height = was.h
    m.setPixelRatio(ratio); m.resize(); m.jumpTo(cam)
  }
}
