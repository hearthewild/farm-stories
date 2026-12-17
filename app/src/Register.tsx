// The working registers' shared pieces: a form for any record kind, a hook that loads a register, the choices the
// forms offer (blocks, crops, people, pumps), a year picker and a paper viewer. The pages (machines, harvests, work,
// stock, nursery, watering, budget) are built from these.
import { saveAndSay } from './lib/PictureMenu'
import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { ask, choose } from './lib/ask'
import { addBook, addBookMedia, changeBook, docBlob, dropBook, dropBookMedia, getBook, getWork, mediaUrl, type BookKind, type BookList, type BookRow, type Places, type RecordMedia, type Settings } from './farm'
import { formBody } from './lib/formBody'
import { localDay } from './lib/day'

export type FieldType = 'text' | 'date' | 'time' | 'number' | 'select' | 'bool' | 'area' | 'areas' | 'crop' | 'plants' | 'worker' | 'pump' | 'zone' | 'line' | 'stock' | 'species' | 'mother' | 'notes' | 'group' | 'water'
export type Field = { key: string; label: string; type?: FieldType; choices?: [string, string][]; wide?: boolean; hint?: string; placeholder?: string; step?: string; required?: boolean; attr?: boolean; clears?: string }   // clears: the other box this one stands in for (hours, days)

export const today = () => localDay()
export const niceDay = (d?: unknown) => d ? new Date(String(d) + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : ''
export const num = (n: unknown, d = 1) => n == null || n === '' ? '' : Number(n).toLocaleString(undefined, { maximumFractionDigits: d })
export const cap = (s: string) => s ? s[0].toUpperCase() + s.slice(1) : s

let placesCache: Promise<Places> | null = null
let placesOf = '', placesAt = 0        // whose farm they are, and when they were read: never another farm's blocks
export function usePlaces(settings: Settings, bump = 0): Places | null {
  const [p, setP] = useState<Places | null>(null)
  const [again, setAgain] = useState(0)
  useEffect(() => {
    const farm = `${settings.address}|${settings.code}`
    if (bump || !placesCache || placesOf !== farm || Date.now() - placesAt > 60_000) {
      placesCache = getWork<Places>(settings, 'places'); placesOf = farm; placesAt = Date.now()
    }
    let live = true, retry = 0
    const mine = placesCache
    mine.then((x) => { if (live) setP(x) }).catch(() => {
      if (placesCache === mine) placesCache = null
      if (live) retry = window.setTimeout(() => setAgain((n) => n + 1), 10_000)
    })
    return () => { live = false; window.clearTimeout(retry) }
  }, [settings, bump, again])
  return p
}

/** A register's rows, reloaded on demand. */
/** Sent when a form saves a row by itself (the row you were editing, saved as you opened another): registers reload. */
const BOOK_SAVED = 'farmstories-book-saved'

export function useBook(settings: Settings, kind: BookKind, from?: string, to?: string) {
  const [list, setList] = useState<BookList | null>(null)
  const [err, setErr] = useState('')
  const load = useCallback(() => getBook(settings, kind, from, to).then((l) => { setList(l); setErr('') }).catch((e: Error) => setErr(e.message)), [settings, kind, from, to])
  useEffect(() => { load() }, [load])
  useEffect(() => { const on = () => { load() }; window.addEventListener(BOOK_SAVED, on); return () => window.removeEventListener(BOOK_SAVED, on) }, [load])
  return { list, err, load }
}

/** A summary from /work/<what>, reloaded on demand. */
export function useWork<T>(settings: Settings, what: string, q: Record<string, string | number | undefined | null> = {}) {
  const [got, setGot] = useState<{ key: string; d: T } | null>(null)
  const [err, setErr] = useState('')
  const key = JSON.stringify(q)
  const want = useRef(key)         // what the page shows now: a slow answer for a year picked before is let go
  useEffect(() => { want.current = key }, [key])
  const load = useCallback(() => getWork<T>(settings, what, JSON.parse(key)).then((d) => { if (want.current === key) { setGot({ key, d }); setErr('') } })
    .catch((e: Error) => { if (want.current === key) setErr(e.message) }), [settings, what, key])
  useEffect(() => { load() }, [load])
  useEffect(() => { const on = () => { load() }; window.addEventListener(BOOK_SAVED, on); return () => window.removeEventListener(BOOK_SAVED, on) }, [load])
  // stale: another year (or block) was picked, and `data` is still the one before
  return { data: got ? got.d : null, stale: !!got && got.key !== key, err, load }
}

function Choice({ f, v, set, places, all, setAll }: { f: Field; v: unknown; set: (v: unknown) => void; places: Places | null; all?: Record<string, unknown>; setAll?: (p: Record<string, unknown>) => void }) {
  const s = v == null ? '' : String(v)
  const opts = (xs: { uid: string; name: string }[] | undefined, none = 'Not said') => (
    <select value={s} onChange={(e) => set(e.target.value || null)}><option value="">{none}</option>{s && !(xs ?? []).some((x) => x.uid === s) && <option value={s}>{places ? 'No longer on the farm' : 'Reading the list…'}</option>}{(xs ?? []).map((x) => <option key={x.uid} value={x.uid}>{x.name}</option>)}</select>)
  switch (f.type) {
    case 'plants': return <PlantsPick v={Array.isArray(v) ? (v as string[]) : []} set={set} places={places} all={all ?? {}} setAll={setAll} />
    case 'areas': return <AreasPick v={Array.isArray(v) ? (v as string[]) : []} set={set} places={places} />
    case 'date': return <input type="date" required={f.required} value={s} onChange={(e) => set(e.target.value || null)} />
    case 'time': return <input type="time" value={s} onChange={(e) => set(e.target.value || null)} />
    case 'number': return <input type="number" step={f.step ?? 'any'} required={f.required} value={s} placeholder={f.placeholder} onChange={(e) => set(e.target.value === '' ? null : Number(e.target.value))} />
    case 'bool': return <input type="checkbox" checked={v === 1 || v === true} onChange={(e) => set(e.target.checked)} />
    case 'select': return <select value={s} required={f.required} onChange={(e) => set(e.target.value || null)}>{(!f.required || !s) && <option value="">{f.required ? 'Choose…' : 'Not said'}</option>}{(f.choices ?? []).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
    case 'area': return opts(places?.areas.map((a) => ({ uid: a.uid, name: `${a.name}${a.ha ? ` (${num(a.ha, 2)} ha)` : ''}` })))
    case 'worker': return opts(places?.workers, 'Someone not on the list')
    case 'pump': return opts(places?.pumps)
    case 'zone': return opts(places?.zones.map((z) => ({ uid: z.uid, name: `${z.name}${z.flow_lph ? ` · ${num(z.flow_lph, 0)} L/h` : ''}` })))
    case 'line': return opts(places?.lines)
    case 'stock': return opts(places?.stock, 'Pick an item')
    case 'species': return opts(places?.species)
    case 'mother': return opts(places?.mothers)
    case 'group': return opts(places?.groups)
    case 'water': return opts(places?.waters.map((w) => ({ uid: w.uid, name: `${w.name} (${w.layer})` })))
    case 'crop': return <><input list="reg-crops" required={f.required} value={s} placeholder={f.placeholder ?? 'Pepper'} onChange={(e) => set(e.target.value || null)} />
      <datalist id="reg-crops">{(places?.crops ?? []).map((c) => <option key={c} value={c} />)}</datalist></>
    default: return <input required={f.required} value={s} placeholder={f.placeholder} onChange={(e) => set(e.target.value || null)} />
  }
}

/** Add or change one record. Fields marked `attr` live in the record's attrs. */
/** Which plants: search the farm's living plants (those of the crop first) and pick one or several. Picking the first
 * fills in the crop and the block if they are empty. */
/** One or several blocks: chips for those picked, and the farm's blocks to pick from as you type (all of them on focus). */
// search boxes that pick from the farm's own lists: no browser autofill, and none of the Mac's inline typing
// suggestions (its "Upp" bubble read as a second entry under the box)
const NO_SUGGEST = { autoComplete: 'off', autoCorrect: 'off', autoCapitalize: 'off', spellCheck: false, writingsuggestions: 'false' } as Record<string, string | boolean>

function AreasPick({ v, set, places }: { v: string[]; set: (v: unknown) => void; places: Places | null }) {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const areas = places?.areas ?? []
  const byUid = new Map(areas.map((a) => [a.uid, a]))
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const shown = areas.filter((a) => !v.includes(a.uid) && words.every((w) => a.name.toLowerCase().includes(w)))
  const pick = (uid: string) => { set([...v, uid]); setQ('') }
  // two blocks of one name (a plot and a grove both called "Upper") say which is which
  const twice = new Set(areas.map((a) => a.name.toLowerCase()).filter((n, i, all) => all.indexOf(n) !== i))
  return (
    <div className="pp">
      <div className="pp-box" onClick={() => setOpen(true)}>
        {v.map((u) => <span key={u} className="pp-chip">▦ {byUid.get(u)?.name ?? (places ? 'a block no longer on the map' : '…')}
          <button type="button" aria-label="Remove" onClick={(e) => { e.stopPropagation(); set(v.filter((x) => x !== u)) }}>×</button></span>)}
        <input {...NO_SUGGEST} value={q} placeholder={v.length ? 'Add another block' : 'Type or pick a block'}
          onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)} onChange={(e) => { setQ(e.target.value); setOpen(true) }}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (shown[0]) pick(shown[0].uid) } if (e.key === 'Backspace' && !q && v.length) set(v.slice(0, -1)) }} />
      </div>
      {open && shown.length > 0 && (
        <ul className="pp-list" role="listbox">
          {shown.map((a) => <li key={a.uid}><button type="button" onMouseDown={(e) => { e.preventDefault(); pick(a.uid) }}>{a.name}{a.ha || twice.has(a.name.toLowerCase()) ? <small> {[twice.has(a.name.toLowerCase()) ? a.layer : '', a.ha ? `${num(a.ha, 2)} ha` : ''].filter(Boolean).join(' · ')}</small> : null}</button></li>)}
        </ul>
      )}
      {!areas.length && <small>{places ? 'The farm has no blocks on its map yet.' : "The farm's blocks are still loading."}</small>}
    </div>
  )
}

function PlantsPick({ v, set, places, all, setAll }: { v: string[]; set: (v: unknown) => void; places: Places | null; all: Record<string, unknown>; setAll?: (p: Record<string, unknown>) => void }) {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const plants = places?.plants ?? []
  const byUid = new Map(plants.map((p) => [p.uid, p]))
  const crop = String(all.crop ?? '').trim().toLowerCase()
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const match = plants.filter((p) => !v.includes(p.uid) && words.every((w) => `${p.name} ${p.kind}`.toLowerCase().replace('#', ' ').includes(w.replace('#', ''))))
  const ofCrop = crop ? match.filter((p) => p.kind.toLowerCase() === crop) : []
  const shown = (ofCrop.length && !words.length ? ofCrop : words.length ? [...ofCrop, ...match.filter((p) => p.kind.toLowerCase() !== crop)] : match).slice(0, 40)
  const pick = (uid: string) => {
    const p = byUid.get(uid)
    set([...v, uid]); setQ('')
    if (p && !v.length && setAll) setAll({ ...(all.crop ? {} : { crop: p.kind }), ...(all.area_uid ? {} : { area_uid: p.area_uid }) })
  }
  return (
    <div className="pp">
      <div className="pp-box" onClick={() => setOpen(true)}>
        {v.map((u) => <span key={u} className="pp-chip">🌱 {byUid.get(u)?.name ?? (places ? 'a plant no longer on the farm' : '…')}
          <button type="button" aria-label="Remove" onClick={(e) => { e.stopPropagation(); set(v.filter((x) => x !== u)) }}>×</button></span>)}
        <input {...NO_SUGGEST} value={q} placeholder={v.length ? 'Add another' : crop ? `Which ${crop}? Type a number or a name` : 'Type a plant, a number or a name'}
          onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)} onChange={(e) => { setQ(e.target.value); setOpen(true) }}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); if (shown[0]) pick(shown[0].uid) } if (e.key === 'Backspace' && !q && v.length) set(v.slice(0, -1)) }} />
      </div>
      {open && shown.length > 0 && (
        <ul className="pp-list" role="listbox">
          {shown.map((p) => <li key={p.uid}><button type="button" onMouseDown={(e) => { e.preventDefault(); pick(p.uid) }}>{p.name}{p.name !== p.kind && !p.name.startsWith(p.kind) && <small> {p.kind}</small>}</button></li>)}
        </ul>
      )}
      {!plants.length && <small>{places ? 'The farm has no plants on its map yet.' : "The farm's plants are still loading."}</small>}
    </div>
  )
}

export function RecordForm({ settings, kind, fields: asked, places: given, start, title, onDone, onCancel, extra, hasFile = false, onMoved }: {
  settings: Settings; kind: BookKind; fields: Field[] | ((d: Record<string, unknown>) => Field[]); places: Places | null; start: BookRow | Record<string, unknown>; title?: string
  onDone: (r: BookRow) => void; onCancel: () => void; extra?: (d: Record<string, unknown>, set: (p: Record<string, unknown>) => void) => ReactNode
  /** A photo or file chosen in `extra` and not sent yet, and what to do with it when the form goes on to another row:
   *  send it with the row just saved (`was` as it stood in the form), or drop it (no row). Never carry it to the next. */
  hasFile?: boolean; onMoved?: (saved: BookRow | null, was: Record<string, unknown>) => void | Promise<void>
}) {
  const fieldsOf = (v: Record<string, unknown>) => (typeof asked === 'function' ? asked(v) : asked)
  // the farm's plants, people and places as they are now: a plant named or a person added a moment ago is in the form
  const [opened] = useState(() => Date.now())
  const places = usePlaces(settings, opened) ?? given
  const init = (st: Record<string, unknown>) => {
    const a = (st.attrs ?? {}) as Record<string, unknown>
    return { ...st, ...Object.fromEntries(fieldsOf(st).filter((f) => f.attr).map((f) => [f.key, a[f.key] ?? null])) }
  }
  // the row on show: Edit on another row (or "+ A day" with the form open) hands a new `start`, and the form moves to
  // it. It used to keep the first row's values under the new row's uid, so Save wrote them over the other row.
  const [shown, setShown] = useState<Record<string, unknown>>(start)
  const [d, setD] = useState<Record<string, unknown>>(() => init(start))
  const [base, setBase] = useState<Record<string, unknown>>(() => init(start))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const set = (p: Record<string, unknown>) => setD((x) => ({ ...x, ...p }))
  const bodyOf = (v: Record<string, unknown>) => formBody(fieldsOf(v), v)
  const [moves, setMoves] = useState(0)
  const saveOf = (row: Record<string, unknown>, v: Record<string, unknown>) => {
    const uid = row.uid as string | undefined
    return uid ? changeBook(settings, kind, uid, bodyOf(v)) : addBook(settings, kind, bodyOf(v))
  }
  const dirty = hasFile || JSON.stringify(d) !== JSON.stringify(base)
  useEffect(() => {
    if (start === shown) return
    let live = true
    void (async () => {
      const said = dirty ? await choose(`You changed ${shown.uid ? 'the one you were editing' : 'the new one'} and haven\u2019t saved it. Save it before opening this one?`, 'Save it', 'Don\u2019t save') : 'no'
      if (said == null) return     // closed the card: stay on the one being edited
      if (said === 'yes') {
        try { const r = await saveOf(shown, d); await onMoved?.(r, shown); window.dispatchEvent(new Event(BOOK_SAVED)) } catch (x) { if (live) setErr(`Not saved: ${(x as Error).message}`); return }
      } else await onMoved?.(null, shown)
      if (!live) return
      setMoves((n) => n + 1); setErr(''); setShown(start); setD(init(start)); setBase(init(start))
    })()
    return () => { live = false }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start])
  // the form opens at the top of its page: Edit pressed far down a register must bring it into view, or it seems to do nothing
  const box = useRef<HTMLFormElement>(null)
  const which = String(shown.uid ?? '')
  useEffect(() => { box.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }) }, [which])
  return (
    <form ref={box} className="fcard money-form reg-form" onSubmit={(e) => {
      e.preventDefault(); setBusy(true); setErr('')
      saveOf(shown, d).then(onDone).catch((x: Error) => setErr(x.message)).finally(() => setBusy(false))
    }}>
      {title && <h3 className="serif">{title}</h3>}
      <div className="mf-grid">
        {fieldsOf(d).map((f) => (
          <label key={f.key} className={`${f.wide || f.type === 'notes' ? 'wide' : ''} ${f.type === 'bool' ? 'check' : ''}`}>{f.label}
            {f.type === 'notes' ? <textarea rows={2} value={String(d[f.key] ?? '')} onChange={(e) => set({ [f.key]: e.target.value || null })} />
              : <Choice f={f} v={d[f.key]} set={(v) => set({ [f.key]: v, ...(f.clears && v != null ? { [f.clears]: null } : {}) })} places={places} all={d} setAll={set} />}
            {f.hint && <small>{f.hint}</small>}
          </label>
        ))}
      </div>
      <Fragment key={moves}>{extra?.(d, set)}</Fragment>{/* afresh for another row: the box would still show the last file */}
      {err && <p className="err">{err}</p>}
      <div className="mf-actions">
        <button type="submit" className="primary" disabled={busy}>{busy ? 'Saving…' : shown.uid ? 'Save changes' : 'Add it'}</button>
        <button type="button" className="ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  )
}

export async function removeRecord(settings: Settings, kind: BookKind, uid: string, what: string, then: () => void) {
  if (await ask(`Delete ${what}? It stays in the farm file, marked deleted.`)) await dropBook(settings, kind, uid).then(then).catch((e: Error) => said(`Not deleted: ${e.message}`))
}

/** Something the farmer must know, on a card of its own. */
export const said = (text: string) => ask(text, 'OK').then(() => {})
/** The record is in the farm and its photo is not. Said, never thrown: the form would stay open, and a second Save
 *  would add the record again. */
export const noPhoto = (e: unknown) => said(`Saved, but the photo did not go with it: ${(e as Error).message}\n\nAdd it to the record later.`)

/** A year to look at; with `all`, also "All years" (year 0). */
export function YearPick({ year, setYear, from = 2019, all }: { year: number; setYear: (y: number) => void; from?: number; all?: boolean }) {
  const now = new Date().getFullYear()
  const ys = Array.from({ length: now - from + 1 }, (_, i) => now - i)
  return <select className="year-pick" aria-label="Year" value={year} onChange={(e) => setYear(Number(e.target.value))}>
    {all && <option value={0}>All years</option>}{ys.map((y) => <option key={y} value={y}>{y}</option>)}</select>
}

/** A span of days to show: a week, a month, a year, or the farmer's own dates. `key` is what the picker shows. */
export type Period = { key: string; from: string; to: string; label: string; year: number }
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const short = (s: string) => { const [y, m, d] = s.split('-').map(Number); return `${d} ${MONTHS[m - 1].slice(0, 3)} ${y}` }

export function periodOf(key: string, from?: string, to?: string, now = new Date()): Period {
  const y = now.getFullYear(), m = now.getMonth()
  if (key === 'week') {      // Monday to Sunday, the week of today
    const mon = new Date(y, m, now.getDate() - ((now.getDay() + 6) % 7))
    return { key, from: iso(mon), to: iso(new Date(mon.getFullYear(), mon.getMonth(), mon.getDate() + 6)), label: 'this week', year: y }
  }
  if (key === 'month') return { key, from: iso(new Date(y, m, 1)), to: iso(new Date(y, m + 1, 0)), label: MONTHS[m], year: y }
  if (key === 'lastmonth') { const a = new Date(y, m - 1, 1); return { key, from: iso(a), to: iso(new Date(y, m, 0)), label: `${MONTHS[a.getMonth()]} ${a.getFullYear()}`, year: a.getFullYear() } }
  if (key === 'last30') return { key, from: iso(new Date(y, m, now.getDate() - 29)), to: iso(now), label: 'the last 30 days', year: y }
  if (/^\d{4}$/.test(key)) return { key, from: `${key}-01-01`, to: `${key}-12-31`, label: key, year: Number(key) }
  const f = from || iso(new Date(y, m, 1)), t = to && to >= f ? to : iso(now)
  return { key: 'custom', from: f, to: t, label: `${short(f)} to ${short(t)}`, year: Number(t.slice(0, 4)) }
}

/** Pick a period: this week, this month, last month, the last 30 days, a year, or your own dates. */
export function PeriodPick({ p, set, from = 2019 }: { p: Period; set: (p: Period) => void; from?: number }) {
  const now = new Date().getFullYear()
  const ys = Array.from({ length: now - from + 1 }, (_, i) => String(now - i))
  return (
    <span className="period-pick">
      <select className="year-pick" aria-label="Which days" value={p.key} onChange={(e) => set(periodOf(e.target.value, p.from, p.to))}>
        <option value="week">This week</option><option value="month">This month</option><option value="lastmonth">Last month</option>
        <option value="last30">Last 30 days</option>
        {ys.map((y) => <option key={y} value={y}>{y}</option>)}
        <option value="custom">Your own dates…</option>
      </select>
      {p.key === 'custom' && <>
        <input type="date" aria-label="From" value={p.from} max={p.to} onChange={(e) => e.target.value && set(periodOf('custom', e.target.value, p.to))} />
        <span className="hint">to</span>
        <input type="date" aria-label="To" value={p.to} min={p.from} onChange={(e) => e.target.value && set(periodOf('custom', p.from, e.target.value))} />
      </>}
    </span>
  )
}

export function Tile({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: 'ok' | 'warn' | 'out' | 'in' }) {
  return <div className={`fcard mt-tile ${tone ?? ''}`}><span className="eyebrow">{label}</span><b>{value}</b>{sub && <small>{sub}</small>}</div>
}

/** Bars by name. With onPick, each bar is a button (pressed while it is `on`), for a page to show what is behind it. */
export function Bars({ rows, value, label, fmt, on, onPick }: { rows: Record<string, unknown>[]; value: string; label: string; fmt: (n: number) => string; on?: string | null; onPick?: (name: string) => void }) {
  const max = Math.max(1, ...rows.map((r) => Number(r[value]) || 0))
  const inner = (r: Record<string, unknown>) => <><span>{String(r[label])}</span><span className="bar"><span style={{ width: `${(Number(r[value]) || 0) / max * 100}%` }} /></span><b>{fmt(Number(r[value]) || 0)}</b></>
  return <ul className={`mb-cats${onPick ? ' picks' : ''}${on ? ' has-on' : ''}`}>{rows.map((r, i) => <li key={i} className={on === String(r[label]) ? 'on' : ''}>
    {onPick ? <button type="button" aria-pressed={on === String(r[label])} onClick={() => onPick(String(r[label]))}>{inner(r)}</button> : inner(r)}</li>)}</ul>
}

/** A paper from Farm papers, shown over the page. */
export function DocChips({ settings, docs: all_ }: { settings: Settings; docs: { uid: string; title: string; locked?: boolean }[] }) {
  const locked = all_.filter((d) => d.locked).length
  const docs = all_.filter((d) => !d.locked)
  const [view, setView] = useState<{ url: string; type: string; title: string } | null>(null)
  const [err, setErr] = useState('')
  const [all, setAll] = useState(false)
  const open = async (uid: string, title: string) => {
    try {
      const b = await docBlob(settings, uid)
      const url = URL.createObjectURL(b)
      if (b.type === 'application/pdf' || b.type.startsWith('image/')) setView({ url, type: b.type, title })
      else { URL.revokeObjectURL(url); await saveAndSay(b, title) }
    } catch (e) { setErr((e as Error).message) }
  }
  if (!docs.length && !locked) return null
  return (
    <div className="doc-chips">
      {locked > 0 && <span className="chip locked" title="Open the vault in Farm papers to see them">🔒 {locked} {locked === 1 ? 'paper' : 'papers'} in the vault</span>}
      {(all ? docs : docs.slice(0, 6)).map((d) => <button key={d.uid} type="button" className="chip" onClick={() => open(d.uid, d.title)} title="Open">📄 {d.title}</button>)}
      {docs.length > 6 && <button type="button" className="ghost small" onClick={() => setAll(!all)}>{all ? 'Fewer' : `All ${docs.length} papers`}</button>}
      {err && <span className="err">{err}</span>}
      {view && (
        <div className="scrim" onClick={() => { URL.revokeObjectURL(view.url); setView(null) }}>
          <div className="sheet doc-view" onClick={(e) => e.stopPropagation()}>
            <div className="cardhead"><h2 className="serif">{view.title}</h2><button className="ghost" onClick={() => { URL.revokeObjectURL(view.url); setView(null) }}>Close</button></div>
            {view.type.startsWith('image/') ? <img src={view.url} alt={view.title} /> : <iframe title={view.title} src={view.url} />}
          </div>
        </div>
      )}
    </div>
  )
}

/** One photo or video of a record, loaded through the farm (it needs the pairing code). */
function Thumb({ settings, m, onOpen }: { settings: Settings; m: RecordMedia; onOpen: (url: string) => void }) {
  const [lost, setLost] = useState(false)
  const [url, setUrl] = useState<string | null>(null)
  const [bad, setBad] = useState(false)
  useEffect(() => { let on = true; mediaUrl(settings, m.name, true).then((u) => on && setUrl(u)).catch(() => on && setLost(true)); return () => { on = false } }, [settings, m.name])
  return (
    <button type="button" className={`thumb ${m.kind}`} title={m.caption ?? ''} onClick={() => url && onOpen(url)}>
      {!url ? (lost ? <span title="This photo could not be loaded">⚠</span> : <span className="photo-wait" />) : m.kind === 'video' ? (bad ? <span>🎬</span> : <video src={url + '#t=0.5'} muted preload="metadata" onError={() => setBad(true)} />) : m.kind === 'photo' ? <img src={url} alt={m.caption ?? ''} loading="lazy" /> : <span>📄</span>}
      {m.kind === 'video' && <span className="play" aria-hidden>▶</span>}
    </button>
  )
}

/** The photos and videos of a record, with a button to add more. */
export function MediaStrip({ settings, kind, uid, media, onChange, add = true }: {
  settings: Settings; kind: BookKind; uid: string; media: RecordMedia[]; onChange: () => void; add?: boolean
}) {
  const [view, setView] = useState<{ m: RecordMedia; url: string } | null>(null)
  const [noPlay, setNoPlay] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  if (!media.length && !add) return null
  return (
    <div className="media-strip">
      {media.map((m) => <Thumb key={m.uid} settings={settings} m={m} onOpen={(url) => setView({ m, url })} />)}
      {add && (
        <label className="thumb add no-print" title="Add a photo or video">
          {busy ? '…' : '＋'}
          <input type="file" accept="image/*,video/*" hidden onChange={(e) => {
            const f = e.target.files?.[0]; if (!f) return
            setBusy(true); setErr('')
            addBookMedia(settings, kind, uid, f).then(onChange).catch((x: Error) => setErr(x.message)).finally(() => { setBusy(false); e.target.value = '' })
          }} />
        </label>
      )}
      {err && <span className="err">{err}</span>}
      {view && (
        <div className="scrim" onClick={() => setView(null)}>
          <div className="sheet doc-view" onClick={(e) => e.stopPropagation()}>
            <div className="cardhead"><h2 className="serif">{view.m.caption || (view.m.kind === 'video' ? 'Video' : 'Photo')}</h2>
              <div className="row">
                <button className="ghost small" onClick={async () => { if (await ask('Remove this from the record? The file stays in the farm folder.')) dropBookMedia(settings, view.m.uid).then(() => { setView(null); onChange() }) }}>Remove</button>
                <button className="ghost" onClick={() => { setView(null); setNoPlay(false) }}>Close</button></div></div>
            {view.m.kind === 'video' ? (noPlay
              ? <p className="hint">This video can't play inside the app: the phone saved it in a format (VP9) the app's viewer can't read. The file is kept with the record; open it in a video player such as VLC, or add a frame from it as a photo.</p>
              : <video src={view.url} controls autoPlay onError={() => setNoPlay(true)} />) : view.m.kind === 'photo' ? <img src={view.url} alt={view.m.caption ?? ''} /> : <iframe title="Paper" src={view.url} />}
          </div>
        </div>
      )}
    </div>
  )
}
