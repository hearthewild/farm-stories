// A dashboard you arrange: cards in a three-column grid, each a chart, a number, a table, a gauge, a note, the farm's
// write-up or one of the built-in sections. "Arrange" moves, sizes, hides and adds cards; the layout is the farm's
// (every device) or this computer's own. Reports (Reports.tsx) use the same cards as blocks. See docs/DASHBOARD.md.
import { localDay } from './lib/day'
import React, { useEffect, useMemo, useState, type ReactNode } from 'react'
import { saveAbout, seriesData, seriesList, type Card, type CardKind, type FarmAbout, type SeriesAsk, type SeriesData, type SeriesList, type Settings } from './farm'
import { Chart, NumbersTable, seriesName, valueText } from './lib/Chart'
import { ask } from './lib/ask'

export const PERIOD_LABEL: Record<string, string> = {
  today: 'Today', '7d': 'Last 7 days', '30d': 'Last 30 days', '90d': 'Last 90 days', this_month: 'This month', last_month: 'Last month',
  this_year: 'This year', last_year: 'Last year', '12m': 'Last 12 months', '5y': 'Last 5 years', all: 'Everything',
}
export const HOW_LABEL: Record<string, string> = { sum: 'Total', avg: 'Average', min: 'Lowest', max: 'Highest', count: 'How many', last: 'Latest', distinct: 'Different kinds' }
const STEP_LABEL: Record<string, string> = { '': 'Choose for me', hour: 'By hour', day: 'By day', week: 'By week', month: 'By month', year: 'By year', all: 'One number' }
export const FILTER_LABEL: Record<string, string> = {
  category: 'Category', supplier: 'Supplier', crop: 'Crop', area: 'Area', zone: 'Watering zone', person: 'Person', task: 'Task', grade: 'Grade',
  species: 'Kind of plant', plant: 'Plant', spot: 'Place', batch: 'Compost batch',
}
const KIND_LABEL: Record<string, [string, string]> = {
  chart: ['📈', 'Chart'], number: ['🔢', 'Number'], table: ['🧾', 'Table'], gauge: ['⏲️', 'Gauge'], note: ['📝', 'Note'],
}
export const BUILTIN_LABEL: Record<string, string> = {
  about: 'About this farm', nature_band: 'How rich the life is', nature_saved: 'What nature saved you', vitals: 'The farm at a glance',
  week_work: "This week's work", rings: "The farm's tree rings", wildlife_years: 'Who lives here, year by year', station: 'The weather station',
  journal: 'The living journal', who_shares: 'Who shares the farm',
  score: 'Nature score', talk: 'Farm assistant', switches: 'Switches', score_parts: 'What makes the score', weather: 'Weather and rain',
  tasks: 'Due this week', harvests: 'Harvests this year', work: 'Work this month', money: 'Money this year', water: 'Water',
  story: 'The farm story (whole report)', plants: 'Plant register (whole report)', survival: 'Survival (whole report)', nature: 'Nature (whole report)',
  harvest: 'Harvest (whole report)', invoice: "Nature's invoice (whole report)", wages: 'Wages (whole report)', sustain: 'Sustainability (whole report)',
  diary: 'Inspection diary (whole report)', 'story.what_we_did': 'What we did', 'story.plant_health': 'Plant health', 'story.weather': 'Weather',
  'story.hunches': 'Hunches worth checking', 'story.who_shared': 'Who shared the farm',
}

let listCache: { key: string; p: Promise<SeriesList> } | null = null
export function useSeriesList(settings: Settings, stamp?: unknown): SeriesList | null {
  const [l, setL] = useState<SeriesList | null>(null)
  useEffect(() => {
    const key = `${settings.address}|${settings.code}|${String(stamp ?? '')}`
    if (!listCache || listCache.key !== key) listCache = { key, p: seriesList(settings) }
    let on = true
    listCache.p.then((x) => on && setL(x)).catch(() => { listCache = null })
    return () => { on = false }
  }, [settings, stamp])
  return l
}

/** The card's question to /series/data; a report's period wins over the card's own. */
export function cardSpec(c: Card, over?: { period?: string; from?: string; to?: string }) {
  const p = over && (over.period || over.from) ? over : c
  const spec: { series: SeriesAsk[]; period?: string; from?: string; to?: string; step?: string } = { series: c.series ?? [] }
  if (p.from || p.to) { spec.from = p.from; spec.to = p.to } else spec.period = p.period || (c.kind === 'gauge' ? '7d' : '30d')
  if (c.kind === 'number' || c.kind === 'gauge') spec.step = 'all'
  else if (c.step) spec.step = c.step
  return spec
}

function daysBetween(a: string, b: string) { return Math.round((Date.parse(b + 'T12:00:00') - Date.parse(a + 'T12:00:00')) / 864e5) }
function shift(d: string, n: number) { const t = new Date(d + 'T12:00:00'); t.setDate(t.getDate() + n); return localDay(t) }

function useCardData(settings: Settings, c: Card, over: { period?: string; from?: string; to?: string } | undefined, stamp: unknown) {
  const spec = cardSpec(c, over)
  const key = JSON.stringify(spec)
  const [d, setD] = useState<{ key: string; data?: SeriesData; before?: SeriesData; noBefore?: boolean; err?: string } | null>(null)
  useEffect(() => {
    if (!spec.series.length) return
    let on = true
    seriesData(settings, spec).then(async (data) => {
      let before: SeriesData | undefined, noBefore = false
      if (c.kind === 'number' && data.period !== 'all') {   // the same length of time just before, to compare
        const n = daysBetween(data.from, data.to) + 1
        before = await seriesData(settings, { ...spec, period: undefined, from: shift(data.from, -n), to: shift(data.from, -1) }).catch(() => { noBefore = true; return undefined })
      }
      if (on) setD({ key, data, before, noBefore })
    }).catch((e: Error) => on && setD((o) => (o?.key === key && o.data ? o : { key, err: e.message })))     // what is shown stays
    return () => { on = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings, key, stamp])
  return d && d.key === key ? d : null
}

function periodText(c: Card, data?: SeriesData) {
  if (c.from || c.to) return data ? `${data.from} to ${data.to}` : ''
  return PERIOD_LABEL[c.period || (c.kind === 'gauge' ? '7d' : '30d')] ?? ''
}

export function cardTitle(c: Card, list: SeriesList | null): string {
  if (c.title) return c.title
  if (c.kind === 'builtin') return BUILTIN_LABEL[c.name ?? ''] ?? ''
  if (c.kind === 'note' || c.kind === 'heading') return ''
  const names = filterNames(list)
  return (c.series ?? []).map((s) => {
    const info = list?.series.find((x) => x.key === s.key)
    const f = Object.values(s.filters ?? {}).map((v) => names[v] ?? v)
    return `${info?.label ?? s.key}${f.length ? ` · ${f.join(', ')}` : ''}`
  }).join(', ')
}

function filterNames(list: SeriesList | null): Record<string, string> {
  const out: Record<string, string> = {}
  for (const xs of Object.values(list?.choices ?? {})) for (const x of xs) out[x.value] = x.label
  return out
}

/** What a data card shows: the chart, the number, the table or the gauge. */
export function CardBody({ settings, card, over, stamp, list }: { settings: Settings; card: Card; over?: { period?: string; from?: string; to?: string }; stamp?: unknown; list: SeriesList | null }) {
  const d = useCardData(settings, card, over, stamp)
  if (card.kind === 'note' || card.kind === 'heading') return <div className="bd-note">{(card.text ?? '').split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>)}</div>
  if (!card.series?.length) return <p className="hint">Choose what to show.</p>
  if (!d) return <p className="hint bd-wait">Working it out…</p>
  if (d.err || !d.data) return <p className="hint">{d.err ?? 'Nothing to show.'}</p>
  const data = d.data
  const names = filterNames(list)
  const s0 = data.series[0]
  if (card.kind === 'number') {
    const now = s0.total, was = d.before?.series[0]?.total
    const pct = now != null && was != null && was !== 0 ? Math.round(((now - was) / Math.abs(was)) * 100) : null
    return (
      <div className="bd-number">
        <b>{valueText(now, s0.unit)}</b>
        <span className="hint">{HOW_LABEL[s0.how]?.toLowerCase()} · {periodText(card, data)}</span>
        {pct != null && <span className={`bd-change ${pct > 0 ? 'up' : pct < 0 ? 'down' : ''}`}>{pct > 0 ? '▲' : pct < 0 ? '▼' : '='} {Math.abs(pct)}% on the same stretch just before</span>}
        {pct == null && was == null && <span className="hint">{d.noBefore ? 'The days before could not be read.' : 'Nothing in the days before to compare with.'}</span>}
      </div>
    )
  }
  if (card.kind === 'gauge') {
    const v = s0.total
    const top = card.max || 100
    const f = v == null ? 0 : Math.max(0, Math.min(1, v / top))
    return (
      <div className="bd-gauge">
        <b>{valueText(v, s0.unit)}</b>
        <div className="bd-meter" role="meter" aria-valuemin={0} aria-valuemax={top} aria-valuenow={v ?? undefined} aria-label={seriesName(s0, names)}><i style={{ width: `${f * 100}%` }} /></div>
        <span className="hint">{HOW_LABEL[s0.how]?.toLowerCase()} of {periodText(card, data).toLowerCase()} · out of {valueText(top, s0.unit)}</span>
      </div>
    )
  }
  if (card.kind === 'table') return <NumbersTable data={relabel(data, names)} />
  return <Chart data={relabel(data, names)} kind={card.chart ?? 'line'} />
}

function relabel(d: SeriesData, names: Record<string, string>): SeriesData {
  return { ...d, series: d.series.map((s) => ({ ...s, filters: Object.fromEntries(Object.entries(s.filters ?? {}).map(([k, v]) => [k, names[v] ?? v])) })) }
}

// ---------------------------------------------------------------- moving cards by dragging
/** Drag by a grip with the pointer (mouse, pen or finger): the card under the pointer is where it goes. Pointer events
 *  rather than HTML drag and drop, which the desktop app's web view and touch screens handle each their own way. */
export function useGripDrag(move: (from: number, to: number) => void, cellSelector: string) {
  const [drag, setDrag] = useState<{ from: number; over: number | null } | null>(null)
  const grip = (i: number) => ({
    onPointerDown: (e: React.PointerEvent) => {
      if (e.button !== 0) return
      e.preventDefault()
      let over: number | null = null
      setDrag({ from: i, over: null })
      document.body.classList.add('bd-dragging')
      const at = (x: number, y: number) => {
        const el = (document.elementFromPoint(x, y) as HTMLElement | null)?.closest<HTMLElement>(cellSelector)
        const n = el?.dataset.i != null ? Number(el.dataset.i) : null
        if (n !== over) { over = n; setDrag({ from: i, over: n }) }
      }
      const onMove = (ev: PointerEvent) => at(ev.clientX, ev.clientY)
      const onUp = () => {
        window.removeEventListener('pointermove', onMove)
        window.removeEventListener('pointerup', onUp)
        window.removeEventListener('pointercancel', onUp)
        document.body.classList.remove('bd-dragging')
        setDrag(null)
        if (over != null && over !== i) move(i, over)
      }
      window.addEventListener('pointermove', onMove)
      window.addEventListener('pointerup', onUp)
      window.addEventListener('pointercancel', onUp)
    },
    title: 'Drag to move',
    'aria-hidden': true as const,
  })
  return { drag, grip }
}

// ---------------------------------------------------------------- the write-up
export function AboutCard({ settings, about, onSaved, editable }: { settings: Settings; about: FarmAbout; onSaved: (a: FarmAbout) => void; editable: boolean }) {
  const [edit, setEdit] = useState(false)
  const [title, setTitle] = useState(about.title)
  const [text, setText] = useState(about.text)
  const [err, setErr] = useState('')
  const open = () => { setTitle(about.title); setText(about.text); setErr(''); setEdit(true) }   // what is being typed stays when the farm syncs
  const save = (b: Partial<FarmAbout>) => saveAbout(settings, b).then((a) => { onSaved(a); if (b.text !== undefined) setEdit(false); setErr('') }).catch((e: Error) => setErr(e.message))
  if (edit) {
    return (
      <section className="fcard bd-about editing">
        <label>Heading <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="About our farm" maxLength={120} /></label>
        <label>A few lines about the farm <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} maxLength={3000}
          placeholder="What it grows, how it is farmed, how it began, what you are working towards." /></label>
        <label className="bd-check"><input type="checkbox" checked={about.show} onChange={(e) => void save({ show: e.target.checked })} /> Show it on the dashboard</label>
        {err && <p className="err">{err}</p>}
        <div className="row"><button className="primary" onClick={() => void save({ title, text })}>Save</button><button className="ghost" onClick={() => setEdit(false)}>Cancel</button></div>
      </section>
    )
  }
  if (!about.text) {
    return editable ? (
      <section className="fcard bd-about empty">
        <p className="eyebrow">About this farm</p>
        <p className="hint">A few lines about the farm for everyone who opens it: what it grows, how it is farmed, its story.</p>
        <button className="ghost" onClick={open}>Write about the farm</button>
      </section>
    ) : null
  }
  return (
    <section className="fcard bd-about">
      <div className="row-head"><p className="eyebrow">{about.title || 'About this farm'}</p>{editable && <button className="link" onClick={open}>Edit</button>}</div>
      {about.text.split(/\n{2,}/).map((p, i) => <p key={i} className="bd-about-text">{p}</p>)}
    </section>
  )
}

// ---------------------------------------------------------------- the board
export function Board({ settings, cards, builtins, about, onAbout, stamp, own, farmSet, onSave, extraTools, title, noOwn, onDone, note, startEdit }: {
  settings: Settings; cards: Card[]; builtins: Record<string, ReactNode | null>; about?: FarmAbout; onAbout?: (a: FarmAbout) => void
  stamp?: unknown; own: boolean; farmSet: boolean; onSave: (cards: Card[] | null, own: boolean) => Promise<unknown>; extraTools?: ReactNode; title?: string
  noOwn?: boolean; onDone?: () => void; note?: string; startEdit?: boolean
}) {
  const list = useSeriesList(settings, stamp)
  const [edit, setEdit] = useState(!!startEdit)
  const [editing, setEditing] = useState<{ card: Card; at: number | null } | null>(null)
  const [err, setErr] = useState('')
  const [mineNext, setMineNext] = useState(own)
  useEffect(() => setMineNext(own), [own])
  const save = (next: Card[] | null, mine = mineNext) => onSave(next, mine).then(() => { setErr(''); return true }).catch((e: Error) => { setErr(e.message); return false })
  const move = (i: number, to: number) => {
    if (to < 0 || to >= cards.length || to === i) return
    const next = [...cards]; const [c] = next.splice(i, 1); next.splice(to, 0, c); void save(next)
  }
  const { drag, grip } = useGripDrag((i, to) => move(i, to), '.bd-cell')
  const hiddenBuiltins = useMemo(() => Object.keys(builtins).filter((n) => !cards.some((c) => c.kind === 'builtin' && c.name === n)), [builtins, cards])

  const body = (c: Card): ReactNode => {
    if (c.kind === 'builtin') {
      if (c.name === 'about' && onAbout) return about ? (about.show || edit ? <AboutCard settings={settings} about={about} onSaved={onAbout} editable /> : null) : null
      return builtins[c.name ?? ''] ?? null
    }
    const t = cardTitle(c, list)
    return (
      <section className={`fcard bd-card k-${c.kind}`}>
        {c.kind !== 'note' && <div className="row-head"><h3 className="bd-title">{t}</h3>{c.kind === 'chart' && <span className="hint">{periodText(c)}</span>}</div>}
        {c.kind === 'note' && c.title && <h3 className="bd-title">{c.title}</h3>}
        <CardBody settings={settings} card={c} stamp={stamp} list={list} />
      </section>
    )
  }

  return (
    <div className={`board${edit ? ' arranging' : ''}`}>
      <div className="bd-tools no-print">
        {title && <h2 className="serif bd-head">{title}</h2>}
        {!edit && <button className="ghost small" onClick={() => setEdit(true)} title="Add, move, size and hide cards">✏️ Arrange</button>}
        {edit && <>
          <button className="primary small" onClick={() => setEditing({ card: { uid: '', kind: 'chart', size: 1, series: [], period: '30d', chart: 'line' }, at: null })}>+ Add a card</button>
          {hiddenBuiltins.length > 0 && (
            <select className="small" value="" onChange={(e) => { if (e.target.value) void save([...cards, { uid: 'builtin-' + e.target.value, kind: 'builtin', name: e.target.value, size: e.target.value === 'journal' ? 1 : e.target.value === 'who_shares' ? 2 : 3 }]) }}>
              <option value="">Put back a built-in card…</option>
              {hiddenBuiltins.map((n) => <option key={n} value={n}>{BUILTIN_LABEL[n] ?? n}</option>)}
            </select>
          )}
          {!noOwn && <label className="bd-check" title="Keep this arrangement on this computer only; other devices keep the farm's">
            <input type="checkbox" checked={mineNext} onChange={(e) => { const mine = e.target.checked; setMineNext(mine)
              // unticked: only this computer's own arrangement goes, never the farm's (own stays true)
              void save(mine ? cards : null, true).then((ok) => { if (!ok) setMineNext(!mine) }) }} /> Only on this computer
          </label>}
          {!mineNext && farmSet && <button className="link" onClick={async () => { if (await ask('Go back to the dashboard as it came, for every computer and phone?', 'Go back')) void save(null, false) }}>Back to the built-in layout</button>}
          {extraTools}
          <button className="ghost small" onClick={() => { setEdit(false); onDone?.() }}>Done</button>
        </>}
      </div>
      {edit && <p className="hint no-print">Drag a card by its ⠿, or use its arrows, to move it. {note ?? (mineNext ? 'This arrangement is kept on this computer only.' : 'This arrangement is the farm’s: every computer sees it.')}</p>}
      {err && <p className="err">{err}</p>}
      <div className="bd-grid">
        {cards.map((c, i) => {
          const b = body(c)
          if (!b && !edit) return null
          return (
            <div key={c.uid} data-i={i} className={`bd-cell s${c.size}${drag?.from === i ? ' dragging' : ''}${drag && drag.over === i && drag.from !== i ? (drag.from < i ? ' drop-after' : ' drop-before') : ''}`}>
              {edit && (
                <div className="bd-bar">
                  <span className="bd-grip" {...grip(i)}>⠿</span>
                  <span className="bd-name">{cardTitle(c, list) || (c.kind === 'note' ? 'Note' : '')}</span>
                  <button className="ghost small" aria-label="Move earlier" onClick={() => move(i, i - 1)} disabled={i === 0}>◀</button>
                  <button className="ghost small" aria-label="Move later" onClick={() => move(i, i + 1)} disabled={i === cards.length - 1}>▶</button>
                  {!noOwn && <select className="small" aria-label="Width" value={c.size} onChange={(e) => void save(cards.map((x, j) => j === i ? { ...x, size: Number(e.target.value) as 1 | 2 | 3 } : x))}>
                    <option value={1}>⅓ wide</option><option value={2}>⅔ wide</option><option value={3}>Full width</option>
                  </select>}
                  {c.kind !== 'builtin' && <button className="ghost small" onClick={() => setEditing({ card: c, at: i })}>Change</button>}
                  <button className="ghost small" onClick={() => void save(cards.filter((_, j) => j !== i))}>{c.kind === 'builtin' ? 'Hide' : 'Remove'}</button>
                </div>
              )}
              {b ?? <section className="fcard bd-card"><p className="hint">{BUILTIN_LABEL[c.name ?? ''] ?? 'This card'} shows nothing here yet.</p></section>}
            </div>
          )
        })}
      </div>
      {editing && list && (
        <CardEditor settings={settings} list={list} card={editing.card} onClose={() => setEditing(null)}
          onSave={(c) => {
            const next = editing.at == null ? [...cards, c] : cards.map((x, j) => (j === editing.at ? c : x))
            return onSave(next, mineNext).then(() => { setErr(''); setEditing(null) })      // not saved: the editor stays open and says so
          }} />
      )}
    </div>
  )
}

// ---------------------------------------------------------------- the card editor
export function CardEditor({ settings, list, card, onSave, onClose, kinds = ['chart', 'number', 'table', 'gauge', 'note'] }: {
  settings: Settings; list: SeriesList; card: Card; onSave: (c: Card) => Promise<unknown> | void; onClose: () => void; kinds?: CardKind[]
}) {
  const [c, setC] = useState<Card>({ ...card, uid: card.uid || crypto.randomUUID().replace(/-/g, '') })
  const [err, setErr] = useState('')
  const [pick, setPick] = useState(!(card.series?.length) && card.kind !== 'note' && card.kind !== 'heading')
  const [find, setFind] = useState('')
  const [custom, setCustom] = useState(!!(card.from || card.to))
  const set = (p: Partial<Card>) => setC((x) => ({ ...x, ...p }))
  const one = c.kind === 'number' || c.kind === 'gauge'
  const ser = c.series ?? []
  const groups = useMemo(() => {
    const q = find.trim().toLowerCase()
    const by = new Map<string, typeof list.series>()
    for (const s of list.series) if (!q || `${s.label} ${s.group} ${s.about}`.toLowerCase().includes(q)) by.set(s.group, [...(by.get(s.group) ?? []), s])
    return [...by.entries()]
  }, [list, find])
  const add = (key: string) => {
    const info = list.series.find((s) => s.key === key)
    const next = one ? [{ key }] : [...ser, { key }].slice(0, 6)
    set({ series: next, ...(c.kind === 'chart' && !c.step && info && ['sum', 'count', 'distinct'].includes(info.how) ? { chart: 'bar' as const } : {}) })
    setPick(false); setFind('')
  }
  const text = c.kind === 'note' || c.kind === 'heading'
  const ok = text ? !!c.text?.trim() : ser.length > 0
  return (
    <div className="scrim" onClick={onClose}>
      <article className="sheet bd-editor" onClick={(e) => e.stopPropagation()} aria-label="A card">
        <button className="kind-x" aria-label="Close" onClick={onClose}>×</button>
        <h2>{card.uid ? 'Change the card' : 'Add a card'}</h2>
        <div className="bd-kinds" role="radiogroup" aria-label="What kind of card">
          {kinds.map((k) => (
            <button key={k} role="radio" aria-checked={c.kind === k} className={c.kind === k ? 'on' : ''}
              onClick={() => set({ kind: k, ...((k === 'number' || k === 'gauge') && ser.length > 1 ? { series: ser.slice(0, 1) } : {}) })}>
              <span aria-hidden>{KIND_LABEL[k]?.[0] ?? '🔤'}</span>{KIND_LABEL[k]?.[1] ?? 'Heading'}
            </button>
          ))}
        </div>
        <div className="bd-ed-grid">
          <div className="bd-ed-form">
            {text ? (
              <label>{c.kind === 'heading' ? 'Heading' : 'Your words'}<textarea rows={c.kind === 'heading' ? 1 : 6} value={c.text ?? ''} onChange={(e) => set({ text: e.target.value })} /></label>
            ) : <>
              <p className="eyebrow">What to show</p>
              {ser.map((s, i) => {
                const info = list.series.find((x) => x.key === s.key)
                return (
                  <div key={i} className="bd-ser">
                    <div className="row"><b>{info?.label ?? s.key}</b><span className="hint">{info?.unit === 'money' ? list.currency : info?.unit}</span>
                      <button className="link" onClick={() => set({ series: ser.filter((_, j) => j !== i) })}>Remove</button></div>
                    {info && info.hows.length > 1 && (
                      <label>Combine <select value={s.how ?? info.how} onChange={(e) => set({ series: ser.map((x, j) => j === i ? { ...x, how: e.target.value } : x) })}>
                        {info.hows.map((h) => <option key={h} value={h}>{HOW_LABEL[h] ?? h}</option>)}
                      </select></label>
                    )}
                    {info?.by.map((f) => (list.choices[f]?.length ?? 0) > 0 && (
                      <label key={f}>{FILTER_LABEL[f] ?? f} <select value={s.filters?.[f] ?? ''} onChange={(e) => {
                        const filters = { ...(s.filters ?? {}) }
                        if (e.target.value) filters[f] = e.target.value; else delete filters[f]
                        set({ series: ser.map((x, j) => j === i ? { ...x, filters } : x) })
                      }}>
                        <option value="">{f === 'plant' ? 'Choose a plant' : 'All'}</option>
                        {list.choices[f].map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                      </select></label>
                    ))}
                  </div>
                )
              })}
              {(!one || ser.length === 0) && ser.length < 6 && !pick && <button className="ghost small" onClick={() => setPick(true)}>{ser.length ? '+ Another series on the same card' : '+ Choose what to show'}</button>}
              {one && ser.length === 1 && !pick && <button className="ghost small" onClick={() => setPick(true)}>Choose another</button>}
              {pick && (
                <div className="bd-pick">
                  <input autoFocus placeholder="Find: rain, labour, harvest, tank…" value={find} onChange={(e) => setFind(e.target.value)} />
                  <div className="bd-pick-list">
                    {groups.map(([g, xs]) => (
                      <div key={g}><p className="eyebrow">{g}</p>
                        {xs.map((s) => <button key={s.key} className="bd-pick-item" onClick={() => add(s.key)}><b>{s.label}</b>{s.about && <small>{s.about}</small>}</button>)}
                      </div>
                    ))}
                    {groups.length === 0 && <p className="hint">Nothing by that name.</p>}
                  </div>
                </div>
              )}
              <p className="eyebrow">Over what time</p>
              <label>Period <select value={custom ? 'custom' : (c.period ?? (c.kind === 'gauge' ? '7d' : '30d'))} onChange={(e) => {
                if (e.target.value === 'custom') { setCustom(true); set({ period: undefined, from: list.today.slice(0, 4) + '-01-01', to: list.today }) }
                else { setCustom(false); set({ period: e.target.value, from: undefined, to: undefined }) }
              }}>
                {list.periods.map((p) => <option key={p} value={p}>{PERIOD_LABEL[p] ?? p}</option>)}
                <option value="custom">Between two dates…</option>
              </select></label>
              {custom && <div className="row"><label>From <input type="date" value={c.from ?? ''} onChange={(e) => set({ from: e.target.value })} /></label>
                <label>To <input type="date" value={c.to ?? ''} onChange={(e) => set({ to: e.target.value })} /></label></div>}
              {(c.kind === 'chart' || c.kind === 'table') && (
                <label>Steps <select value={c.step ?? ''} onChange={(e) => set({ step: e.target.value || undefined })}>
                  {Object.entries(STEP_LABEL).filter(([k]) => k !== 'all').map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select></label>
              )}
              {c.kind === 'chart' && (
                <div className="bd-kinds small" role="radiogroup" aria-label="Drawn as">
                  {(['line', 'bar', 'area'] as const).map((k) => <button key={k} role="radio" aria-checked={(c.chart ?? 'line') === k} className={(c.chart ?? 'line') === k ? 'on' : ''} onClick={() => set({ chart: k })}>{k === 'line' ? 'Line' : k === 'bar' ? 'Bars' : 'Area'}</button>)}
                </div>
              )}
              {c.kind === 'gauge' && <label>Full at <input type="number" value={c.max ?? 100} onChange={(e) => set({ max: Number(e.target.value) || 100 })} /></label>}
            </>}
            <p className="eyebrow">How it looks</p>
            <label>Title <input value={c.title ?? ''} placeholder={cardTitle({ ...c, title: undefined }, list) || 'A title'} onChange={(e) => set({ title: e.target.value || undefined })} /></label>
            {c.kind !== 'heading' && <label>Width <select value={c.size} onChange={(e) => set({ size: Number(e.target.value) as 1 | 2 | 3 })}>
              <option value={1}>A third</option><option value={2}>Two thirds</option><option value={3}>Full width</option>
            </select></label>}
          </div>
          <div className="bd-ed-preview">
            <p className="eyebrow">How it will look</p>
            {ok ? (
              <section className={`fcard bd-card k-${c.kind}`}>
                {!text && <h3 className="bd-title">{cardTitle(c, list)}</h3>}
                <CardBody settings={settings} card={c} list={list} />
              </section>
            ) : <p className="hint">{text ? 'Write something first.' : 'Choose what to show, and it appears here.'}</p>}
          </div>
        </div>
        {err && <p className="err">{err}</p>}
        <div className="row bd-ed-actions">
          <button className="primary" disabled={!ok || (c.kind === 'chart' && ser.some((s) => list.series.find((x) => x.key === s.key)?.by.includes('plant') && !s.filters?.plant && s.key === 'plants.height'))}
            onClick={() => { setErr(''); void Promise.resolve(onSave(c)).catch((e: Error) => setErr(`Not saved: ${e.message}`)) }}>{card.uid ? 'Save' : 'Add it'}</button>
          <button className="ghost" onClick={onClose}>Cancel</button>
        </div>
      </article>
    </div>
  )
}
