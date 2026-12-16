// The journal: the farm's diary, laid out the way Day One works. Write for any day (a past day written up later
// too), with photos, Markdown and #tags; change or delete what was written (the earlier words are kept); find it
// again by the calendar, search, tags, stars, photos and "on this day". The farm also writes its own short day from
// its records (birds heard, wildlife seen, work, harvests, weather), so the diary lives even on days nobody writes;
// that can be switched off, or any part left out. An AI may read people's words and file the facts (plantings,
// work, sightings); that can be switched off too, and then nothing reads the journal at all.
import { KEY } from './lib/paths'
import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type ClipboardEvent, type DragEvent, type KeyboardEvent as RKey } from 'react'
import { getUnits, inUnits, useUnits } from './lib/units'
import { addEntryMedia, answerItem, changeEntry, dropBookMedia, dropEntry, entryVersions, fillFarmDays, getJournal, localStamp, logMoment, readEntryNow, readWaiting, saveEntry, setFarmDays, setReaderModel, type JournalQuery, type Settings } from './farm'
import type { Journal as JournalData, JournalDay, JournalEntry, JournalItem, JournalMedia } from './types'
import { Markdown, titleAndRest } from './lib/markdown'
import { Photo } from './Photo'
import { photoFacts } from './lib/photoGps'
import { printPage } from './PlantsReport'
import { OfflineAISetup } from './OfflineAI'
import { localDay } from './lib/day'
import { ask } from './lib/ask'

const TAG: Record<JournalItem['kind'], string> = {
  weather: 'Weather', planted: 'Planted', work: 'Work done', sighting: 'Seen', hunch: 'A hunch, not a fact', note: 'Note',
}
const STATUS: Record<JournalItem['status'], string> = { saved: 'Saved', question: 'One question', answered: 'Saved', skipped: 'Not saved' }
const KINDS: [string, string][] = [
  ['observation', 'Noticed something'], ['mulched', 'Mulched'], ['watered', 'Watered'], ['pruned', 'Pruned'],
  ['input_applied', 'Fed'], ['harvest', 'Harvest'], ['pest', 'Pest seen'], ['disease', 'Disease seen'],
  ['died', 'Died'], ['note', 'Note'],
]
// Day One's templates, for a farm: a few ways to start the page.
const PROMPTS: [string, string][] = [
  ['🌤 Today on the farm', '# Today on the farm\n\n**Weather:** \n\n**What we did:** \n\n**What we saw:** \n'],
  ['🚶 A walk round', '# A walk round the farm\n\n- \n- \n- \n\n**To do next:**\n- [ ] '],
  ['🌸 Flowering and fruiting', "# What's flowering and fruiting\n\n- **Flowering:** \n- **Fruiting:** \n- **Ready to pick:** \n"],
  ['🐞 Trouble spotted', '# Trouble spotted\n\n**Where:** \n**What it looks like:** \n**What we did:** \n#pests'],
  ['💭 Just a thought', ''],
]
// The farm's day: an icon for each line (engine/farmstories/daybook.py writes "**Label** words").
const FARM_ICON: Record<string, string> = {
  Weather: '🌦', Heard: '🎧', Seen: '👁', Planted: '🌱', Lost: '🍂', Work: '🛠', Watered: '💧', Harvest: '🧺', Done: '✅', Biodiversity: '🦋',
}

const dayDate = (d: string) => new Date(d + 'T12:00:00')
const fmt = (d: string, o: Intl.DateTimeFormatOptions) => dayDate(d).toLocaleDateString(undefined, o)
const longDay = (d: string) => fmt(d, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
const timeOf = (at: string) => { const t = new Date(at); return isNaN(t.getTime()) ? '' : t.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) }
const hhmm = (at: string) => { const t = new Date(at); return isNaN(t.getTime()) ? '12:00' : `${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}` }
const monthOf = (d: string) => d.slice(0, 7)
const addMonths = (m: string, n: number) => { const d = new Date(+m.slice(0, 4), +m.slice(5, 7) - 1 + n, 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }
const monthEnd = (m: string) => { const d = new Date(+m.slice(0, 4), +m.slice(5, 7), 0); return `${m}-${String(d.getDate()).padStart(2, '0')}` }
const words = (t: string) => (t.trim() ? t.trim().split(/\s+/).length : 0)
const isPhoto = (m: JournalMedia) => m.kind === 'photo'

type View = 'timeline' | 'calendar' | 'photos'
type Draft = { uid?: string; day: string; time: string; text: string; starred: boolean; media: JournalMedia[]; filed: number; kind: 'written' | 'farm' }

// ------------------------------------------------------------------ small pieces
function ItemCard({ it, busy, onAnswer, onPick }: { it: JournalItem; busy: boolean; onAnswer: (o: string) => void; onPick: (it: JournalItem) => void }) {
  return (
    <article className={`jitem k-${it.kind} s-${it.status}`}>
      <div className="jitem-top"><span className="tag">{TAG[it.kind] ?? it.kind}</span><span className="jstatus">{STATUS[it.status]}</span></div>
      <p className="jsum">{it.summary}</p>
      {it.plants.length > 0 && <p className="jmeta">On {it.plants.join(', ')}</p>}
      {it.status === 'question' && (
        <>
          <p className="jq">{it.question}</p>
          <div className="jopts">
            {it.options.map((o, i) => (
              <button key={o.id} className={i === 0 ? 'solid' : 'ghost'} disabled={busy} onClick={(e) => { e.stopPropagation(); if (o.id === 'pick') onPick(it); else onAnswer(o.id) }}>{o.label}</button>
            ))}
          </div>
        </>
      )}
    </article>
  )
}

/** What the AI did with an entry, in a few words. */
function readState(e: JournalEntry, ai: boolean, problem: string | null): string {
  if (e.kind === 'farm') return ''
  if (e.reader === 'none') return ai && e.text ? 'Not read by AI' : ''
  if (e.status === 'waiting') return ai ? `Waiting to be read${problem ? '' : '…'}` : ''
  if (e.status === 'failed') return 'Couldn’t be read'
  const filed = e.items.filter((i) => i.made.length).length
  const q = e.items.filter((i) => i.status === 'question').length
  return q ? `${q} ${q === 1 ? 'question' : 'questions'}` : filed ? `Filed ${filed} ${filed === 1 ? 'record' : 'records'}` : ''
}

function FarmDay({ e, onTag }: { e: JournalEntry; onTag?: (t: string) => void }) {
  const u = useUnits()
  if (e.edited) return <Markdown text={e.text} onTag={onTag} />
  const lines = inUnits(e.text, u).split(/\n\s*\n/).map((l) => l.trim()).filter(Boolean)
  return (
    <ul className="fday">
      {lines.map((l, i) => {
        const m = /^\*\*([^*]+)\*\*\s*(.*)$/.exec(l)
        return (
          <li key={i}>
            <span className="fday-ic" aria-hidden>{(m && FARM_ICON[m[1]]) ?? '•'}</span>
            <span>{m ? <><b>{m[1]}</b> {m[2]}</> : l}</span>
          </li>
        )
      })}
    </ul>
  )
}

function Thumbs({ media, settings, live, max = 4, onOpen }: { media: JournalMedia[]; settings: Settings; live: boolean; max?: number; onOpen?: (i: number) => void }) {
  const ph = media.filter(isPhoto)
  if (!ph.length) return null
  return (
    <div className={`jthumbs n${Math.min(ph.length, max)}`}>
      {ph.slice(0, max).map((m, i) => (
        <button key={m.uid} type="button" className="jthumb" onClick={(e) => { e.stopPropagation(); onOpen?.(i) }} aria-label={m.caption ?? 'Photo'}>
          <Photo path={m.name} settings={settings} live={live} className="jthumb-img" alt={m.caption ?? ''} />
          {i === max - 1 && ph.length > max && <span className="jthumb-more">+{ph.length - max}</span>}
        </button>
      ))}
    </div>
  )
}

function Lightbox({ media, start, settings, live, onClose }: { media: JournalMedia[]; start: number; settings: Settings; live: boolean; onClose: () => void }) {
  const ph = media.filter(isPhoto)
  const [i, setI] = useState(start)
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
      if (e.key === 'ArrowRight') setI((x) => (x + 1) % ph.length)
      if (e.key === 'ArrowLeft') setI((x) => (x - 1 + ph.length) % ph.length)
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [ph.length, onClose])
  const m = ph[i]
  if (!m) return null
  return (
    <div className="jlight" role="dialog" aria-label="Photo" onClick={onClose}>
      <figure onClick={(e) => e.stopPropagation()}>
        <Photo path={m.name} settings={settings} live={live} className="jlight-img" alt={m.caption ?? ''} />
        <figcaption>{m.caption}{ph.length > 1 && <span className="hint"> · {i + 1} of {ph.length}</span>}</figcaption>
        {ph.length > 1 && <>
          <button className="jlight-nav prev" onClick={() => setI((i - 1 + ph.length) % ph.length)} aria-label="Previous photo">‹</button>
          <button className="jlight-nav next" onClick={() => setI((i + 1) % ph.length)} aria-label="Next photo">›</button>
        </>}
      </figure>
    </div>
  )
}

function EntryCard({ e, showDate, ai, problem, settings, live, busy, onOpen, onTag, onStar, onAnswer, onPick, onPhoto }: {
  e: JournalEntry; showDate: boolean; ai: boolean; problem: string | null; settings: Settings; live: boolean; busy: boolean
  onOpen: () => void; onTag: (t: string) => void; onStar: () => void; onAnswer: (item: string, o: string) => void; onPick: (it: JournalItem) => void
  onPhoto: (i: number) => void
}) {
  const [title, rest] = titleAndRest(e.text)
  const state = readState(e, ai, problem)
  const questions = e.items.filter((i) => i.status === 'question')
  return (
    <div className={`jrow${showDate ? ' first' : ''}`}>
      <div className="jdate" aria-hidden={!showDate}>
        {showDate && <><b>{fmt(e.day, { day: 'numeric' })}</b><span>{fmt(e.day, { weekday: 'short' })}</span><small>{fmt(e.day, { month: 'short', year: 'numeric' })}</small></>}
      </div>
      <article className={`jcard${e.kind === 'farm' ? ' farm' : ''}${e.starred ? ' starred' : ''}`} onClick={onOpen} tabIndex={0}
        onKeyDown={(k) => { if (k.key === 'Enter') onOpen() }} aria-label={`${e.kind === 'farm' ? "The farm's day" : 'Entry'}, ${longDay(e.day)}`}>
        {e.kind === 'farm' ? (
          <>
            <p className="jcard-kicker">🌿 The farm’s day{e.partial ? ' · so far' : ''}{e.edited ? ' · changed by you' : ''}</p>
            <FarmDay e={e} onTag={onTag} />
          </>
        ) : (
          <div className="jcard-body">
            <div className="jcard-text">
              {title && <h3 className="jcard-title">{title}</h3>}
              {rest && <p className="jcard-rest">{rest}</p>}
              {!title && !rest && <p className="jcard-rest hint">Photos</p>}
            </div>
            <Thumbs media={e.media} settings={settings} live={live} onOpen={onPhoto} />
          </div>
        )}
        <div className="jcard-foot">
          <span className="jtime">{e.kind === 'farm' ? 'From the farm’s records' : timeOf(e.at)}</span>
          {e.tags.map((t) => <button key={t} type="button" className="md-tag" onClick={(x) => { x.stopPropagation(); onTag(t) }}>#{t}</button>)}
          {e.versions > 0 && e.kind !== 'farm' && <span className="jbadge">changed</span>}
          {state && <span className={`jbadge read s-${e.status}`}>{state}</span>}
          <button type="button" className={`jstar${e.starred ? ' on' : ''}`} onClick={(x) => { x.stopPropagation(); onStar() }} aria-pressed={e.starred} aria-label={e.starred ? 'Starred' : 'Star this entry'}>★</button>
        </div>
        {questions.length > 0 && (
          <div className="jitems" onClick={(x) => x.stopPropagation()}>
            {questions.map((it) => <ItemCard key={it.uid} it={it} busy={busy} onAnswer={(o) => onAnswer(it.uid, o)} onPick={onPick} />)}
          </div>
        )}
      </article>
    </div>
  )
}

function MonthGrid({ month, cal, selected, today, onPick, onMonth, big, entries, settings, live }: {
  month: string; cal: Record<string, JournalDay>; selected: string | null; today: string; onPick: (d: string) => void; onMonth: (m: string) => void
  big?: boolean; entries?: JournalEntry[]; settings: Settings; live: boolean
}) {
  const first = dayDate(`${month}-01`)
  const lead = (first.getDay() + 6) % 7          // weeks start on Monday
  const n = +monthEnd(month).slice(8)
  const cells: (string | null)[] = [...Array(lead).fill(null), ...Array.from({ length: n }, (_, i) => `${month}-${String(i + 1).padStart(2, '0')}`)]
  while (cells.length % 7) cells.push(null)
  const photoOf = (d: string) => entries?.find((e) => e.day === d && e.media.some(isPhoto))?.media.find(isPhoto)
  return (
    <div className={`jcal${big ? ' big' : ''}`}>
      <div className="jcal-head">
        <button className="ghost small" onClick={() => onMonth(addMonths(month, -1))} aria-label="Previous month">‹</button>
        <b>{first.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}</b>
        <button className="ghost small" onClick={() => onMonth(addMonths(month, 1))} aria-label="Next month">›</button>
        {monthOf(today) !== month && <button className="link small" onClick={() => { onMonth(monthOf(today)); onPick(today) }}>Today</button>}
      </div>
      <div className="jcal-grid" role="grid">
        {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((w, i) => <span key={i} className="jcal-wd">{big ? ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][i] : w}</span>)}
        {cells.map((d, i) => {
          if (!d) return <span key={i} className="jcal-pad" />
          const x = cal[d]
          const ph = big ? photoOf(d) : undefined
          return (
            <button key={d} role="gridcell" className={`jcal-day${d === selected ? ' sel' : ''}${d === today ? ' today' : ''}${x?.written ? ' wrote' : ''}${d > today ? ' later' : ''}`}
              onClick={() => onPick(d)} aria-label={`${longDay(d)}${x ? `: ${x.written} written${x.farm ? ", the farm's day" : ''}${x.photos ? `, ${x.photos} photos` : ''}` : ''}`}>
              {ph && <Photo path={ph.name} settings={settings} live={live} className="jcal-photo" />}
              <span className="jcal-n">{+d.slice(8)}</span>
              {x && (
                <span className="jcal-dots">
                  {x.written > 0 && <i className="w" />}{x.written > 1 && <i className="w" />}
                  {x.farm && <i className="f" />}
                  {x.photos > 0 && !ph && <i className="p" />}
                  {x.starred && <i className="s">★</i>}
                </span>
              )}
              {big && x?.first && <span className="jcal-first">{titleAndRest(x.first)[0]}</span>}
              {big && !x?.first && x?.farm && <span className="jcal-first farm">🌿 The farm’s day</span>}
            </button>
          )
        })}
      </div>
      <p className="jcal-key"><i className="w" /> written <i className="f" /> the farm’s day <i className="p" /> photos</p>
    </div>
  )
}

// ------------------------------------------------------------------ the editor
function Editor({ settings, live, init, ai, onClose, onSaved }: {
  settings: Settings; live: boolean; init: Draft; ai: boolean; onClose: () => void; onSaved: (day: string) => void
}) {
  const DRAFT = 'farmstories.journal.draft'
  const fresh = !init.uid
  const [d, setD] = useState<Draft>(() => {
    if (!fresh) return init
    // the draft left last time comes back whatever day it was for (with its day), as closing promised
    try { const x = JSON.parse(localStorage.getItem(DRAFT) ?? 'null') as Draft | null; if (x?.text?.trim()) return { ...init, day: x.day || init.day, text: x.text, starred: x.starred } } catch { /* no draft */ }
    return init
  })
  const [files, setFiles] = useState<{ f: File; url: string; taken: string }[]>([])
  const [gone, setGone] = useState<string[]>([])
  const [mode, setMode] = useState<'write' | 'read'>('write')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [photoDay, setPhotoDay] = useState('')
  const ta = useRef<HTMLTextAreaElement>(null)
  const fileIn = useRef<HTMLInputElement>(null)
  const today = localDay()
  // one id for this new entry, however many times Save is pressed: a retry after a photo failed never makes a second entry
  const newUid = useRef(crypto.randomUUID())

  useEffect(() => { if (fresh) localStorage.setItem(DRAFT, JSON.stringify({ day: d.day, text: d.text, starred: d.starred })) }, [fresh, d.day, d.text, d.starred])
  useEffect(() => () => files.forEach((x) => URL.revokeObjectURL(x.url)), [files])
  useEffect(() => { ta.current?.focus() }, [])

  const set = (p: Partial<Draft>) => setD((x) => ({ ...x, ...p }))
  const edit = (fn: (text: string, a: number, b: number) => [string, number, number]) => {
    const el = ta.current
    if (!el) return
    const [t, a, b] = fn(d.text, el.selectionStart, el.selectionEnd)
    set({ text: t })
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(a, b) })
  }
  const wrap = (l: string, r = l, hint = 'words') => edit((t, a, b) => {
    const mid = t.slice(a, b) || hint
    return [t.slice(0, a) + l + mid + r + t.slice(b), a + l.length, a + l.length + mid.length]
  })
  const prefix = (p: string | ((i: number) => string)) => edit((t, a, b) => {
    const s = t.lastIndexOf('\n', a - 1) + 1, e = t.indexOf('\n', b) < 0 ? t.length : t.indexOf('\n', b)
    const lines = t.slice(s, e).split('\n').map((l, i) => (typeof p === 'string' ? p : p(i)) + l.replace(/^(#{1,3}\s|[-*+]\s(\[[ xX]\]\s)?|\d+[.)]\s|>\s?)/, ''))
    const out = lines.join('\n')
    return [t.slice(0, s) + out + t.slice(e), s, s + out.length]
  })
  const link = () => edit((t, a, b) => {
    const label = t.slice(a, b) || 'link', ins = `[${label}](https://)`
    return [t.slice(0, a) + ins + t.slice(b), a + label.length + 3, a + ins.length - 1]
  })
  const insert = (s: string) => edit((t, a, b) => [t.slice(0, a) + s + t.slice(b), a + s.length, a + s.length])

  const addFiles = async (list: FileList | File[]) => {
    const ok = [...list].filter((f) => /^(image|video)\//.test(f.type) || /\.(jpe?g|png|heic|webp|mp4|mov|webm)$/i.test(f.name))
    if (!ok.length) { setErr('Only photos and videos can go in the journal.'); return }
    const add = await Promise.all(ok.map(async (f) => {
      const facts = f.type.startsWith('image/') ? await photoFacts(f).catch(() => ({ taken: undefined })) : { taken: undefined }
      return { f, url: URL.createObjectURL(f), taken: (facts.taken ?? '').slice(0, 19) }
    }))
    setFiles((x) => [...x, ...add])
    const t = add.find((x) => x.taken)?.taken.slice(0, 10)
    if (t && t !== d.day && t <= today) setPhotoDay(t)
    setErr('')
  }
  const onDrop = (e: DragEvent) => { e.preventDefault(); if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files) }
  const onPaste = (e: ClipboardEvent) => { const f = [...e.clipboardData.files]; if (f.length) { e.preventDefault(); addFiles(f) } }
  const onKey = (e: RKey) => {
    const mod = e.metaKey || e.ctrlKey
    if (mod && e.key === 'Enter') { e.preventDefault(); save() }
    else if (mod && e.key === 'b') { e.preventDefault(); wrap('**') }
    else if (mod && e.key === 'i') { e.preventDefault(); wrap('*') }
    else if (e.key === 'Escape') { e.preventDefault(); close() }
  }
  const kept = d.media.filter((m) => !gone.includes(m.uid))
  const empty = !d.text.trim() && !files.length && !kept.length
  const changed = fresh ? !empty : d.text !== init.text || d.day !== init.day || d.time !== init.time || d.starred !== init.starred || files.length > 0 || gone.length > 0

  const close = async () => {
    if (changed && !(await ask(fresh ? 'Close without saving? The words stay as a draft for next time.' : 'Close without saving your changes?'))) return
    onClose()
  }

  async function save() {
    if (empty || busy) return
    if (!fresh && d.kind === 'written' && d.text !== init.text && init.filed > 0 && ai &&
      !(await ask(`The AI filed ${init.filed} ${init.filed === 1 ? 'record' : 'records'} from the old words. Saving undoes ${init.filed === 1 ? 'it' : 'them'} and the new words are read again.\n\nThe old words are kept with the entry.`))) return
    setBusy(true); setErr('')
    try {
      const at = localStamp(new Date(`${d.day}T${d.time || '12:00'}:00`))
      let uid = d.uid
      if (fresh) {
        const got = await saveEntry(settings, d.text, { uid: newUid.current, at, photos: files.length > 0, starred: d.starred })
        uid = got.uid
        // saved by an earlier try with other words: the farm kept those, so these go as a change
        if (got.text != null && got.text.trim() !== d.text.trim()) await changeEntry(settings, uid, { text: d.text, starred: d.starred })
      } else if (d.text !== init.text || d.day !== init.day || d.time !== init.time || d.starred !== init.starred) {
        await changeEntry(settings, uid!, { ...(d.text !== init.text ? { text: d.text } : {}), ...(d.day !== init.day || d.time !== init.time ? { at } : {}), starred: d.starred })
      }
      for (const m of gone) await dropBookMedia(settings, m)
      for (const x of files) await addEntryMedia(settings, uid!, x.f, '', x.taken)
      if (fresh) localStorage.removeItem(DRAFT)
      onSaved(d.day)
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="jmodal" role="dialog" aria-label={fresh ? 'New entry' : 'Change entry'} onClick={close}>
      <div className="jeditor" onClick={(e) => e.stopPropagation()} onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
        <header className="jed-head">
          <div className="jed-when">
            <input type="date" value={d.day} max={today} onChange={(e) => e.target.value && set({ day: e.target.value })} aria-label="Day" />
            <input type="time" value={d.time} onChange={(e) => set({ time: e.target.value })} aria-label="Time" />
            <span className="jed-long">{longDay(d.day)}{d.day !== today ? ' · written up later' : ''}</span>
          </div>
          <button type="button" className={`jstar big${d.starred ? ' on' : ''}`} onClick={() => set({ starred: !d.starred })} aria-pressed={d.starred} aria-label="Star">★</button>
          <button type="button" className="ghost small" onClick={close} aria-label="Close">✕</button>
        </header>
        {photoDay && (
          <p className="jed-photoday">The photo was taken on {longDay(photoDay)}. <button className="link" onClick={() => { set({ day: photoDay }); setPhotoDay('') }}>Write it for that day</button> <button className="link" onClick={() => setPhotoDay('')}>Keep {fmt(d.day, { day: 'numeric', month: 'short' })}</button></p>
        )}
        <div className="jed-bar" role="toolbar" aria-label="Formatting">
          <button type="button" onClick={() => wrap('**')} title={`Bold (${KEY.mod}B)`}><b>B</b></button>
          <button type="button" onClick={() => wrap('*')} title={`Italic (${KEY.mod}I)`}><i>I</i></button>
          <button type="button" onClick={() => wrap('~~')} title="Strike through"><s>S</s></button>
          <button type="button" onClick={() => wrap('==')} title="Highlight"><mark>H</mark></button>
          <span className="sep" />
          <button type="button" onClick={() => prefix('# ')} title="Heading">H1</button>
          <button type="button" onClick={() => prefix('## ')} title="Smaller heading">H2</button>
          <button type="button" onClick={() => prefix('- ')} title="List">•</button>
          <button type="button" onClick={() => prefix((i) => `${i + 1}. `)} title="Numbered list">1.</button>
          <button type="button" onClick={() => prefix('- [ ] ')} title="Checklist">☐</button>
          <button type="button" onClick={() => prefix('> ')} title="Quote">❝</button>
          <button type="button" onClick={link} title="Link">🔗</button>
          <button type="button" onClick={() => insert('\n\n---\n\n')} title="Line across">―</button>
          <button type="button" onClick={() => insert(' #')} title="Tag">#</button>
          <span className="sep" />
          <button type="button" onClick={() => fileIn.current?.click()} title="Add photos or videos">📷 Photos</button>
          <input ref={fileIn} type="file" accept="image/*,video/*" multiple hidden onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = '' }} />
          <div className="jed-mode" role="tablist">
            <button role="tab" aria-selected={mode === 'write'} className={mode === 'write' ? 'on' : ''} onClick={() => setMode('write')}>Write</button>
            <button role="tab" aria-selected={mode === 'read'} className={mode === 'read' ? 'on' : ''} onClick={() => setMode('read')}>Preview</button>
          </div>
        </div>
        {fresh && !d.text.trim() && (
          <div className="jed-prompts">
            {PROMPTS.map(([t, body]) => <button key={t} type="button" className="chip" onClick={() => { set({ text: body }); ta.current?.focus() }}>{t}</button>)}
          </div>
        )}
        {mode === 'write'
          ? <textarea ref={ta} className="jed-text" value={d.text} onChange={(e) => set({ text: e.target.value })} onKeyDown={onKey} onPaste={onPaste}
              placeholder={'What happened on the farm?\n\nWrite it the way you’d tell a friend. **Bold**, *italic*, lists, - [ ] checklists and #tags all work. Drop photos here.'} />
          : <div className="jed-preview">{d.text.trim() ? <Markdown text={d.text} /> : <p className="hint">Nothing written yet.</p>}</div>}
        {(kept.length > 0 || files.length > 0) && (
          <div className="jed-photos">
            {kept.map((m) => (
              <figure key={m.uid}>
                {m.kind === 'photo' ? <Photo path={m.name} settings={settings} live={live} className="jed-ph" /> : <div className="jed-ph video">🎬</div>}
                <button type="button" onClick={() => setGone((g) => [...g, m.uid])} aria-label="Take this photo out">✕</button>
              </figure>
            ))}
            {files.map((x, i) => (
              <figure key={x.url}>
                {x.f.type.startsWith('image/') ? <img className="jed-ph" src={x.url} alt="" /> : <div className="jed-ph video">🎬</div>}
                <button type="button" onClick={() => setFiles((f) => f.filter((_, j) => j !== i))} aria-label="Take this photo out">✕</button>
              </figure>
            ))}
          </div>
        )}
        <footer className="jed-foot">
          <span className="hint">{words(d.text)} {words(d.text) === 1 ? 'word' : 'words'} · {d.kind === 'farm' ? 'Changed, the farm’s day becomes yours: it won’t be rewritten from the records.' : ai ? 'Kept as written; the AI reads it and files what you did and saw.' : 'Kept as written. No AI reads the journal.'}</span>
          {err && <span className="err">{err}</span>}
          <button className="ghost" onClick={close}>Cancel</button>
          <button className="solid" disabled={empty || busy || !changed} onClick={save} title={KEY.mod + KEY.enter}>{busy ? 'Saving…' : fresh ? 'Save to the journal' : 'Save changes'}</button>
        </footer>
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ reading one entry
function Reader({ e, settings, live, ai, busy, problem, onClose, onEdit, onDelete, onStar, onTag, onAnswer, onPick, onReadNow }: {
  e: JournalEntry; settings: Settings; live: boolean; ai: boolean; busy: boolean; problem: string | null
  onClose: () => void; onEdit: () => void; onDelete: () => void; onStar: () => void; onTag: (t: string) => void
  onAnswer: (item: string, o: string) => void; onPick: (it: JournalItem) => void; onReadNow: () => void
}) {
  const [light, setLight] = useState<number | null>(null)
  const [noOld, setNoOld] = useState(false)
  const [old, setOld] = useState<{ text: string; at: string; until: string }[] | null>(null)
  useEffect(() => {
    const k = (x: KeyboardEvent) => { if (x.key === 'Escape' && light === null) onClose() }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose, light])
  const filed = e.items.filter((i) => i.made.length).length
  const del = async () => {
    if (await ask(`Delete this ${e.kind === 'farm' ? "farm's day" : 'entry'} from ${longDay(e.day)}?${filed ? `\n\nWhat the AI filed from it goes too: ${filed} ${filed === 1 ? 'record' : 'records'} (notes, sightings, work, and any plants it added; plants it marked dead come back).` : ''}${e.kind === 'farm' ? "\n\nThe farm won't write this day again." : ''}\n\nIt is marked deleted in the farm file, not erased.`)) onDelete()
  }
  const state = readState(e, ai, problem)
  return (
    <div className="jmodal" role="dialog" aria-label={`Entry, ${longDay(e.day)}`} onClick={onClose}>
      <article className={`jreader${e.kind === 'farm' ? ' farm' : ''}`} onClick={(x) => x.stopPropagation()}>
        <header className="jr-head">
          <div className="jr-date"><b>{fmt(e.day, { day: 'numeric' })}</b><div><span>{fmt(e.day, { weekday: 'long' })}</span><small>{fmt(e.day, { month: 'long', year: 'numeric' })}{e.kind !== 'farm' ? ` · ${timeOf(e.at)}` : ''}</small></div></div>
          <div className="jr-acts">
            <button type="button" className={`jstar big${e.starred ? ' on' : ''}`} onClick={onStar} aria-pressed={e.starred} aria-label="Star">★</button>
            <button className="ghost small" onClick={onEdit}>Change</button>
            <button className="ghost small danger" onClick={del} disabled={busy}>Delete</button>
            <button className="ghost small" onClick={onClose} aria-label="Close">✕</button>
          </div>
        </header>
        {e.kind === 'farm' && <p className="jcard-kicker">🌿 The farm’s day{e.partial ? ', so far: it grows through the day' : ''}. Written from the farm’s records, not by AI.</p>}
        {e.media.some(isPhoto) && (
          <div className={`jr-photos n${Math.min(e.media.filter(isPhoto).length, 3)}`}>
            {e.media.filter(isPhoto).map((m, i) => (
              <button key={m.uid} type="button" onClick={() => setLight(i)} className="jr-ph"><Photo path={m.name} settings={settings} live={live} className="jr-img" alt={m.caption ?? ''} />{m.caption && <span>{m.caption}</span>}</button>
            ))}
          </div>
        )}
        <div className="jr-body">{e.kind === 'farm' ? <FarmDay e={e} onTag={onTag} /> : <Markdown text={e.text} onTag={onTag} />}</div>
        {e.status === 'waiting' && ai && <p className="hint">Kept as written. Waiting to be read{problem ? `: ${problem}` : '…'}</p>}
        {e.status === 'failed' && <p className="hint">Kept as written. It couldn’t be read ({e.error}); nothing was filed from it.</p>}
        {(e.reader === 'none' || e.status === 'failed') && e.kind !== 'farm' && e.text && ai && (
          <p className="hint">No AI has read this entry. <button className="link" onClick={onReadNow} disabled={busy}>Let the AI read it now</button></p>
        )}
        {e.items.length > 0 && (
          <section className="jr-filed">
            <p className="eyebrow">{state || 'What the AI found'}{e.reader && e.reader !== 'none' ? ` · read by ${e.reader.startsWith('local:') ? 'this computer' : 'Claude'}` : ''}</p>
            <div className="jitems">{e.items.map((it) => <ItemCard key={it.uid} it={it} busy={busy} onAnswer={(o) => onAnswer(it.uid, o)} onPick={onPick} />)}</div>
          </section>
        )}
        {e.versions > 0 && (
          <section className="jr-old">
            {old === null
              ? <button className="link" onClick={() => entryVersions(settings, e.uid).then((r) => setOld(r.versions)).catch(() => setNoOld(true))}>Earlier words ({e.versions}){noOld ? ': could not be read, try again' : ''}</button>
              : <>
                <p className="eyebrow">Earlier words, kept</p>
                {old.slice().reverse().map((v, i) => (
                  <details key={i}><summary>Until {new Date(v.until).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}</summary><Markdown text={v.text} /></details>
                ))}
              </>}
          </section>
        )}
      </article>
      {light !== null && <Lightbox media={e.media} start={light} settings={settings} live={live} onClose={() => setLight(null)} />}
    </div>
  )
}

function MomentForm({ settings, labels, onDone }: { settings: Settings; labels: string[]; onDone: () => void }) {
  const [kind, setKind] = useState('observation')
  const [label, setLabel] = useState('')
  const [notes, setNotes] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    try {
      await logMoment(settings, { kind, label, notes, at: new Date().toISOString().replace(/\.\d+Z$/, 'Z') })
      setNotes(''); setLabel(''); setErr(''); onDone()
    } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
  }
  return (
    <form className="moment" onSubmit={(e) => { e.preventDefault(); save() }}>
      <h3>Log a moment</h3>
      <label>What happened<select value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
      <label>Which plant or place (optional)<input list="moment-names" value={label} onChange={(e) => setLabel(e.target.value)} /></label>
      <datalist id="moment-names">{labels.map((l) => <option key={l} value={l} />)}</datalist>
      <label>Notes<textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
      <button className="solid" disabled={busy}>Save moment</button>
      {err && <p className="err">{err}</p>}
    </form>
  )
}

function SettingsPanel({ j, settings, onChange, onClose }: { j: JournalData; settings: Settings; onChange: () => void; onClose: () => void }) {
  const [err, setErr] = useState('')
  const computers = [...new Set([...j.local_models, ...(j.local_model ? [j.local_model] : [])])]
  const run = (p: Promise<unknown>) => p.then(onChange).catch((x: Error) => setErr(x.message))
  const pick = (v: string) => run(setReaderModel(settings, v.startsWith('local:') ? { model: 'local', local_model: v.slice(6) } : { model: v }))
  const parts = new Set(j.auto.parts)
  return (
    <div className="jmodal" role="dialog" aria-label="Journal settings" onClick={onClose}>
      <div className="jsettings" onClick={(e) => e.stopPropagation()}>
        <header><h2>The journal’s settings</h2><button className="ghost small" onClick={onClose} aria-label="Close">✕</button></header>
        <section>
          <label className="switch-row">
            <input type="checkbox" checked={j.auto.on} onChange={(e) => run(setFarmDays(settings, { on: e.target.checked }))} />
            <span><b>The farm writes its own day</b><small>A short entry each day from the farm’s records, so the diary lives even on days nobody writes. A day the computer was closed or offline is filled in when the app opens and the feeds come back. No AI writes these: they are counts and names straight from the records.</small></span>
          </label>
          {j.auto.on && (
            <div className="jparts">
              {j.auto.all.map((p) => (
                <label key={p.id} className="check"><input type="checkbox" checked={parts.has(p.id)}
                  onChange={(e) => run(setFarmDays(settings, { parts: j.auto.all.map((x) => x.id).filter((x) => (x === p.id ? e.target.checked : parts.has(x))) }))} /> {p.title}</label>
              ))}
            </div>
          )}
        </section>
        <section>
          <label className="switch-row">
            <input type="checkbox" checked={j.ai} onChange={(e) => run(setReaderModel(settings, { ai: e.target.checked }))} />
            <span><b>Let an AI read what people write</b><small>{j.ai ? 'Each entry is read soon after it is saved, and what you did and saw is filed: plantings, work, sightings, weather. If it isn’t sure, it asks here. Nothing else in the app sends the journal to an AI.' : 'Off: no AI reads the journal at all. Entries are only kept as written; nothing is filed from them. Any entry can still be given to the AI later, one at a time.'}</small></span>
          </label>
          {j.ai && <>
            <label className="model">Who reads it
              <select value={j.model === 'local' ? `local:${j.local_model}` : j.model} onChange={(e) => pick(e.target.value)}>
                {computers.map((m) => <option key={m} value={`local:${m}`}>This computer: {m} (free, nothing leaves it)</option>)}
                {!computers.length && <option value="local:">This computer (free): install a model first</option>}
                {j.models.filter((m) => m.id !== 'local').map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
              </select>
              <span className="hint">{j.model === 'local'
                ? (computers.length ? 'Free and private: read on this computer. Small models miss more, so check what they file.' : 'Free and private once set up: see Offline AI below. Until then, entries wait here, safe, and are read once a model is there.')
                : 'Sent to Claude: the words and the names of your plants and places, never land records or threatened plants. Paid per entry from your Anthropic API credits.'}</span>
            </label>
            {j.model !== 'local' && (
              <label className="model">If Claude can’t be reached
                <select value={j.local_model} onChange={(e) => run(setReaderModel(settings, { local_model: e.target.value }))}>
                  <option value="">Wait until it’s back online</option>
                  {computers.map((m) => <option key={m} value={m}>Read on this computer: {m}</option>)}
                </select>
              </label>
            )}
            <p className="hint">The Planner’s assistant answers with the same model.</p>
          </>}
        </section>
        {j.ai && <section><OfflineAISetup settings={settings} onModel={onChange} /></section>}
        {err && <p className="err">{err}</p>}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ the page
export function JournalView({ settings, live, labels, onFiled, onPick }: {
  settings: Settings; live: boolean; labels: string[]; onFiled: () => void; onPick: (it: JournalItem) => void
}) {
  const today = localDay()
  const [view, setView] = useState<View>(() => (localStorage.getItem('farmstories.journal.view') as View) || 'timeline')
  const [month, setMonth] = useState(monthOf(today))
  const [day, setDay] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [qLive, setQLive] = useState('')
  const [starred, setStarred] = useState(false)
  const [kind, setKind] = useState<'' | 'written' | 'farm'>('')
  const [j, setJ] = useState<JournalData | null>(null)
  const [more, setMore] = useState<JournalEntry[]>([])
  const [end, setEnd] = useState(false)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [light, setLight] = useState<{ media: JournalMedia[]; i: number } | null>(null)
  const [gear, setGear] = useState(false)
  const [form, setForm] = useState(false)
  useEffect(() => { localStorage.setItem('farmstories.journal.view', view) }, [view])
  useEffect(() => { const t = setTimeout(() => setQ(qLive.trim()), 250); return () => clearTimeout(t) }, [qLive])

  const query = useMemo<JournalQuery>(() => {
    const f: JournalQuery = { month, q, starred, kind, limit: 40 }
    if (day) { f.from = day; f.to = day }
    else if (view === 'calendar') { f.from = `${month}-01`; f.to = monthEnd(month); f.limit = 500 }
    else if (view === 'photos') f.limit = 400
    return f
  }, [month, q, starred, kind, day, view])

  const [jFor, setJFor] = useState<JournalQuery | null>(null)      // what `j` answers: another day or search may be asked already
  const want = useRef<JournalQuery | null>(null)
  // the month is only the small calendar's: turning it must not hide the entries
  const asking = !jFor || (['from', 'to', 'q', 'starred', 'kind', 'limit'] as const).some((k) => jFor[k] !== query[k])
  const load = useCallback(() => {
    if (!live) return
    want.current = query
    getJournal(settings, query).then((r) => { if (want.current === query) { setJ(r); setJFor(query); setMore([]); setEnd(r.entries.length < (query.limit ?? 40)); setErr('') } })
      .catch((e: Error) => { if (want.current === query) setErr(e.message) })
  }, [settings, live, query])
  useEffect(load, [load])
  const loadNow = useRef(load)            // for what ends later: by then another day or search may be open
  useEffect(() => { loadNow.current = load }, [load])
  // After a change (a star, an answer): as many entries as are shown now, so the one being read stays open and the
  // list stays as long as it was. The engine gives 500 at most.
  const shown = useRef(0)
  const again = () => {
    const limit = Math.min(500, Math.max(query.limit ?? 40, shown.current))
    return getJournal(settings, { ...query, limit }).then((r) => {
      if (want.current !== query) return           // another day was opened meanwhile
      setJ(r); setJFor(query); setMore((m) => m.filter((x) => !r.entries.some((y) => y.uid === x.uid) && shown.current > 500)); setErr('')
      if (shown.current <= 500) setEnd(r.entries.length < limit)
    })
  }
  // The farm's day for any day missed while the app was closed: written now, not in a minute and a half.
  useEffect(() => { if (live) fillFarmDays(settings).then((r) => { if (r.made || r.changed) loadNow.current() }).catch(() => {}) }, [live, settings.address, settings.code]) // eslint-disable-line react-hooks/exhaustive-deps

  // While something is being read, look again every two seconds.
  const reading = !!j && j.ai && (j.reader.busy || j.entries.some((e) => e.status === 'waiting'))
  useEffect(() => {
    if (!reading) return
    const t = setInterval(() => {
      getJournal(settings, { ...query, limit: Math.min(500, Math.max(query.limit ?? 40, shown.current)) }).then((r) => {
        if (want.current !== query) return
        setMore((m) => m.filter((x) => !r.entries.some((y) => y.uid === x.uid))); setJFor(query)
        setJ((old) => {
          const filed = (x: JournalData | null) => x?.entries.filter((e) => e.status === 'read').length ?? 0
          if (filed(r) > filed(old)) onFiled()
          return r
        })
      }).catch(() => {})
    }, 2000)
    return () => clearInterval(t)
  }, [reading, settings, query, onFiled])

  const entries = useMemo(() => [...(j?.entries ?? []), ...more], [j, more])
  useEffect(() => { shown.current = entries.length }, [entries])
  const opened = entries.find((e) => e.uid === open) ?? j?.on_this_day.find((e) => e.uid === open) ?? null
  const problem = j && !j.reader.busy ? j.reader.last_problem : null
  const act = (p: Promise<unknown>, filed = false) => { setBusy(true); return p.then(() => { if (filed) onFiled(); return again() }).catch((x: Error) => setErr(x.message)).finally(() => setBusy(false)) }
  const star = (e: JournalEntry) => act(changeEntry(settings, e.uid, { starred: !e.starred }))
  const answer = (item: string, option: string) => act(answerItem(settings, item, option), true)
  const tag = (t: string) => { setQLive('#' + t); setDay(null); setView('timeline'); setOpen(null) }
  const write = (d = day ?? today) => setDraft({ day: d > today ? today : d, time: d === today ? hhmm(new Date().toISOString()) : '20:00', text: '', starred: false, media: [], filed: 0, kind: 'written' })
  const change = (e: JournalEntry) => { setOpen(null); setDraft({ uid: e.uid, day: e.day, time: hhmm(e.at), text: e.text, starred: e.starred, media: e.media.filter((m) => m.from !== 'work'), filed: e.items.filter((i) => i.made.length).length, kind: e.kind }) }
  const older = () => {
    const last = entries[entries.length - 1]
    if (!last) return
    getJournal(settings, { ...query, before: last.at }).then((r) => { if (want.current !== query) return; setMore((m) => [...m, ...r.entries.filter((x) => !entries.some((y) => y.uid === x.uid))]); setEnd(r.entries.length < (query.limit ?? 40)) }).catch((e: Error) => setErr(e.message))
  }

  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to write in the journal.</p></div>

  const s = j?.stats
  const photos = entries.flatMap((e) => e.media.filter(isPhoto).map((m) => ({ m, e })))
  let lastDay = ''

  return (
    <div className="page journal2">
      <section className="jtop">
        <div className="jtop-title">
          <p className="eyebrow">{longDay(today)}</p>
          <h1 className="hand">The farm’s diary</h1>
          {s && (
            <div className="jstats">
              {s.streak > 0 && <span className="jstat streak" title={`Longest run: ${s.best_streak} days`}>🔥 <b>{s.streak}</b> {s.streak === 1 ? 'day' : 'days'} in a row</span>}
              {s.entries > 0 ? <>
                <span className="jstat"><b>{s.entries}</b> {s.entries === 1 ? 'entry' : 'entries'} written</span>
                <span className="jstat"><b>{s.days}</b> {s.days === 1 ? 'day' : 'days'}</span>
                <span className="jstat"><b>{s.words.toLocaleString()}</b> {s.words === 1 ? 'word' : 'words'}</span>
                {s.photos > 0 && <span className="jstat"><b>{s.photos}</b> {s.photos === 1 ? 'photo' : 'photos'}</span>}
              </> : <span className="jstat">Nothing written by people yet{j?.auto.on ? ': the farm keeps its own days below' : ''}</span>}
            </div>
          )}
        </div>
        <div className="jtop-acts">
          <button className="solid big" onClick={() => write(today)}>＋ Write today</button>
          {day && day !== today && <button className="ghost" onClick={() => write(day)}>Write for {fmt(day, { day: 'numeric', month: 'short' })}</button>}
        </div>
      </section>

      <div className="jtools no-print">
        <div className="jviews" role="tablist" aria-label="View">
          {([['timeline', '☰ Timeline'], ['calendar', '▦ Calendar'], ['photos', '◫ Photos']] as [View, string][]).map(([v, t]) => (
            <button key={v} role="tab" aria-selected={view === v} className={view === v ? 'on' : ''} onClick={() => setView(v)}>{t}</button>
          ))}
        </div>
        <input className="jsearch" type="search" placeholder="Search words or #tags" value={qLive} onChange={(e) => setQLive(e.target.value)} aria-label="Search the journal" />
        <button className={`chip${starred ? ' on' : ''}`} onClick={() => setStarred(!starred)} aria-pressed={starred}>★ Starred</button>
        <select value={kind} onChange={(e) => setKind(e.target.value as typeof kind)} aria-label="Show">
          <option value="">Everything</option><option value="written">What people wrote</option>{j?.auto.on && <option value="farm">The farm’s days</option>}
        </select>
        <button className="ghost small" onClick={printPage} title="Print or save these entries as a PDF">Print</button>
        <button className="ghost small" onClick={() => setGear(true)} aria-label="Journal settings">⚙︎ Settings</button>
      </div>

      {err && <p className="err">{err}</p>}
      {j?.ai_notice && <div className="jwait jnote" role="status"><p>{j.ai_notice}</p></div>}
      {j && j.ai_state === 'not_set_up' && (
        <div className="jwait jnote"><p><b>No computer model yet</b>, so entries are kept and wait{j.waiting ? ` (${j.waiting} so far)` : ''}. They are read once one is set up, or if you choose Claude.</p><button className="ghost" onClick={() => setGear(true)}>Set up offline AI</button></div>
      )}
      {j && j.ai && j.ai_state !== 'not_set_up' && problem && j.waiting > 0 && (
        <div className="jwait"><p><b>{j.waiting} {j.waiting === 1 ? 'entry is' : 'entries are'} waiting to be read.</b> {problem}.</p><button className="ghost" onClick={() => readWaiting(settings).then(() => loadNow.current())}>Try again</button></div>
      )}
      {(day || q || starred || kind) && (
        <p className="jfilter">
          Showing {day ? longDay(day) : 'all days'}{q ? `, matching “${q}”` : ''}{starred ? ', starred' : ''}{kind === 'farm' ? ", the farm's days" : kind === 'written' ? ', written by people' : ''}.
          {' '}<button className="link" onClick={() => { setDay(null); setQLive(''); setStarred(false); setKind('') }}>Show everything</button>
        </p>
      )}

      <div className="jcols">
        <main className="jmain">
          {view === 'calendar' && !day && j && (
            <MonthGrid big month={month} cal={j.calendar ?? {}} selected={day} today={today} onPick={(d) => { setDay(d) }} onMonth={(m) => { setMonth(m); setDay(null) }} entries={entries} settings={settings} live={live} />
          )}
          {view === 'photos' && (
            photos.length && !asking ? (
              <div className="jgallery">
                {photos.map(({ m, e }, i) => (
                  <button key={m.uid} className="jg-ph" onClick={() => setLight({ media: photos.map((x) => x.m), i })} title={`${longDay(e.day)}${m.caption ? ` · ${m.caption}` : ''}`}>
                    <Photo path={m.name} settings={settings} live={live} className="jg-img" alt={m.caption ?? ''} />
                    <span>{fmt(e.day, { day: 'numeric', month: 'short', year: 'numeric' })}</span>
                  </button>
                ))}
              </div>
            ) : asking ? !err && <p className="hint">Looking…</p> : j && <p className="quote">No photos yet. Add some to an entry: drop them on the page while you write.</p>
          )}
          {(view === 'timeline' || (view === 'calendar' && day)) && (
            <div className="jtimeline">
              {day && view === 'calendar' && <button className="link" onClick={() => setDay(null)}>‹ Back to {dayDate(`${month}-01`).toLocaleDateString(undefined, { month: 'long' })}</button>}
              {!asking && entries.map((e) => {
                const first = e.day !== lastDay
                const showMonth = first && e.day.slice(0, 7) !== lastDay.slice(0, 7)
                lastDay = e.day
                return (
                  <Fragment key={e.uid}>
                    {showMonth && !day && <h2 className="jmonth">{fmt(e.day, { month: 'long', year: 'numeric' })}</h2>}
                    <EntryCard e={e} showDate={first} ai={!!j?.ai} problem={problem} settings={settings} live={live} busy={busy}
                      onOpen={() => setOpen(e.uid)} onTag={tag} onStar={() => star(e)} onAnswer={answer} onPick={onPick}
                      onPhoto={(i) => setLight({ media: e.media, i })} />
                  </Fragment>
                )
              })}
              {j && (asking || !entries.length) && (asking ? !err && <p className="hint">Looking…</p> :
                day ? <div className="jempty"><p className="quote">Nothing written for {longDay(day)} yet.</p>{day <= today && <button className="solid" onClick={() => write(day)}>Write for this day</button>}</div>
                  : <p className="quote">{q || starred || kind ? 'Nothing matches.' : 'The first page is empty. Whatever you write becomes part of the farm’s story.'}</p>
              )}
              {j && !asking && entries.length > 0 && !end && !day && view === 'timeline' && <button className="ghost jolder" onClick={older}>Show older entries</button>}
            </div>
          )}
        </main>

        <aside className="jrail no-print">
          {j && view !== 'calendar' && (
            <MonthGrid month={month} cal={j.calendar ?? {}} selected={day} today={today} onPick={(d) => setDay(d === day ? null : d)} onMonth={setMonth} settings={settings} live={live} />
          )}
          {j && j.on_this_day.length > 0 && (
            <section className="jside-card">
              <p className="eyebrow">On this day</p>
              {j.on_this_day.slice(0, 4).map((e) => (
                <button key={e.uid} className="jotd" onClick={() => setOpen(e.uid)}>
                  <b>{e.day.slice(0, 4)}</b><span>{e.kind === 'farm' ? '🌿 ' : ''}{(e.kind === 'farm' ? inUnits(titleAndRest(e.text)[0] ?? '', getUnits()) : titleAndRest(e.text)[0]) || 'Photos'}</span>
                </button>
              ))}
            </section>
          )}
          {s && s.tags.length > 0 && (
            <section className="jside-card">
              <p className="eyebrow">Tags</p>
              <div className="jtags">{s.tags.slice(0, 24).map((t) => <button key={t.tag} className="md-tag" onClick={() => tag(t.tag)}>#{t.tag} <small>{t.n}</small></button>)}</div>
            </section>
          )}
          {j && (
            <section className="jside-card">
              <p className="eyebrow">How it works</p>
              <ul className="jhow">
                <li>Your words are kept exactly as written. Change them any time: the earlier words are kept too.</li>
                <li>{j.ai ? `${j.model === 'local' ? 'The model on this computer' : 'Claude'} reads what people write and files what you did and saw.` : 'No AI reads the journal.'} <button className="link" onClick={() => setGear(true)}>Change</button></li>
                <li>{j.auto.on ? 'The farm writes its own day from its records: birds heard, wildlife seen, work, harvests and weather.' : 'The farm’s own days are switched off.'} <button className="link" onClick={() => setGear(true)}>Change</button></li>
              </ul>
              {!form ? <button className="ghost small" onClick={() => setForm(true)}>Prefer a form? Log a moment</button>
                : <MomentForm settings={settings} labels={labels} onDone={() => { setForm(false); onFiled() }} />}
            </section>
          )}
        </aside>
      </div>

      {opened && (
        <Reader e={opened} settings={settings} live={live} ai={!!j?.ai} busy={busy} problem={problem} onClose={() => setOpen(null)}
          onEdit={() => change(opened)} onStar={() => star(opened)} onTag={tag} onAnswer={answer} onPick={onPick}
          onDelete={() => { setOpen(null); act(dropEntry(settings, opened.uid), true) }}
          onReadNow={() => act(readEntryNow(settings, opened.uid))} />
      )}
      {draft && <Editor settings={settings} live={live} init={draft} ai={!!j?.ai} onClose={() => setDraft(null)} onSaved={(d) => { setDraft(null); setMonth(monthOf(d)); loadNow.current(); onFiled() }} />}
      {light && <Lightbox media={light.media} start={light.i} settings={settings} live={live} onClose={() => setLight(null)} />}
      {gear && j && <SettingsPanel j={j} settings={settings} onChange={() => loadNow.current()} onClose={() => setGear(false)} />}
    </div>
  )
}
