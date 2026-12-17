import { LateInput } from './lib/LateInput'
import { ask } from './lib/ask'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { PlannerOverview } from './PlannerOverview'
import { addTask, changeTask, dismissSuggested, dropTask, getSuggested, getTasks, parseTask, saveTaskList, takeSuggested, tickTask, type Settings } from './farm'
import { SeasonCard } from './Season'
import { AssistantPanel, useHelperModel } from './Assistant'
import type { Task, TaskBoard, TaskList, TaskParse, TaskSuggestion } from './types'

/** The planner: the farmer's own to-dos and what the farm suggests, in lists, by day, and on a month calendar.
 *  Quick add reads plain words ("water the nursery every tue 7am !1 #Planting"); nothing the farm suggests is added
 *  until the farmer says so. */

type Smart = 'overview' | 'today' | 'week' | 'calendar' | 'someday' | 'all' | 'done'
const SMART: [Smart, string, string][] = [['overview', 'Overview', '🌿'], ['today', 'Today', '☀️'], ['week', 'Next 7 days', '🗓️'], ['calendar', 'Calendar', '📅'], ['someday', 'Someday', '🌙'], ['all', 'All open', '📋'], ['done', 'Done', '✅']]
const PRIO = ['', 'low', 'medium', 'high']
const REPEATS: [string, string][] = [['', 'Does not repeat'], ['daily', 'Every day'], ['weekly', 'Every week'], ['days:14', 'Every 2 weeks'], ['monthly', 'Every month'], ['yearly', 'Every year']]

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const addDays = (s: string, n: number) => { const d = new Date(s + 'T12:00:00'); d.setDate(d.getDate() + n); return iso(d) }
const dayName = (s: string, today: string) => {
  if (s === today) return 'Today'
  if (s === addDays(today, 1)) return 'Tomorrow'
  if (s === addDays(today, -1)) return 'Yesterday'
  const d = new Date(s + 'T12:00:00')
  const near = Math.abs((d.getTime() - new Date(today + 'T12:00:00').getTime()) / 864e5) < 7
  return d.toLocaleDateString(undefined, near ? { weekday: 'long' } : { weekday: 'short', day: 'numeric', month: 'short', year: d.getFullYear() !== +today.slice(0, 4) ? 'numeric' : undefined })
}
const repeatWord = (r: string | null) => !r ? '' : r === 'daily' ? 'every day' : r === 'weekly' ? 'every week' : r === 'monthly' ? 'every month' : r === 'yearly' ? 'every year' : r.startsWith('days:') ? `every ${r.slice(5)} days` : r

function QuickAdd({ settings, list, defaultDue, onAdded }: { settings: Settings; list?: string; defaultDue?: string; onAdded: () => void }) {
  const [text, setText] = useState('')
  const [p, setP] = useState<TaskParse | null>(null)
  const [err, setErr] = useState('')
  const t = useRef<number>(0)
  const adding = useRef(false)
  useEffect(() => {
    window.clearTimeout(t.current)
    if (!text.trim()) { setP(null); return }
    t.current = window.setTimeout(() => parseTask(settings, text).then(setP).catch(() => {}), 180)
  }, [text, settings])
  const go = async () => {
    if (!text.trim() || adding.current) return   // Enter pressed twice adds it once
    adding.current = true
    setErr('')
    try {
      await addTask(settings, { text, ...(list && !p?.list ? { list_uid: list } : {}), ...(defaultDue && !p?.due && !p?.repeat ? { due: defaultDue } : {}) })
      setText((now) => now === text ? '' : now); setP(null); onAdded()   // what was typed meanwhile stays
    } catch (e) { setErr((e as Error).message) } finally { adding.current = false }
  }
  const chips = p ? [p.due && `📅 ${dayName(p.due, iso(new Date()))}`, p.due_time && `⏰ ${p.due_time}`, p.repeat && `🔁 ${repeatWord(p.repeat)}`,
    p.priority > 0 && `⚑ ${PRIO[p.priority]}`, p.list && `# ${p.list}`].filter(Boolean) : []
  return (
    <div className="pl-add">
      <span className="pl-add-plus" aria-hidden>＋</span>
      <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') go() }}
        placeholder={defaultDue ? 'Add a task: “water the nursery 7am”, “check traps every fri !1”' : 'Add a task: “plant pepper 20 May #Planting”'} aria-label="Add a task" />
      {chips.length > 0 && <div className="pl-chips">{chips.map((c) => <span key={c as string}>{c}</span>)}</div>}
      {err && <p className="err">{err}</p>}
    </div>
  )
}

function TaskRow({ t, lists, settings, today, onChanged, open, setOpen }: {
  t: Task; lists: TaskList[]; settings: Settings; today: string; onChanged: () => void; open: boolean; setOpen: (o: boolean) => void
}) {
  const [f, setF] = useState(t)
  const [step, setStep] = useState('')
  const [gone, setGone] = useState(false)
  const [err, setErr] = useState('')
  // the task as the farm has it now; words being typed in its title or notes stay
  const [was, setWas] = useState(t)
  if (was !== t) { setWas(t); setF((x) => ({ ...t, title: x.title !== was.title ? x.title : t.title, notes: x.notes !== was.notes ? x.notes : t.notes })) }
  const l = lists.find((x) => x.uid === t.list_uid)
  const steps = f.attrs.steps ?? []
  const save = async (b: Partial<Task> & { steps?: { text: string; done: boolean }[] }) => run(() => changeTask(settings, t.uid, b))
  const run = async (fn: () => Promise<unknown>) => {
    setErr('')
    try { await fn(); onChanged(); return true } catch (e) { setErr((e as Error).message); return false }
  }
  const tick = async () => {
    if (gone) return
    if (t.status === 'done') { await run(() => tickTask(settings, t.uid, true)); return }
    setGone(true)
    window.setTimeout(async () => { if (!await run(() => tickTask(settings, t.uid)) || t.repeat) setGone(false) }, 380)
  }
  const late = t.status === 'open' && t.due && t.due < today
  return (
    <li className={`pl-task p${t.priority} ${t.status} ${gone ? 'gone' : ''} ${open ? 'open expanded' : ''}`} draggable onDragStart={(e) => e.dataTransfer.setData('text/task', t.uid)}>
      <button className="pl-check" onClick={tick} aria-label={t.status === 'done' ? 'Mark not done' : 'Mark done'}><span>✓</span></button>
      <div className="pl-body" onClick={() => setOpen(!open)}>
        <div className="pl-line">
          <span className="pl-title">{t.title}</span>
          {t.source !== 'user' && <span className="pl-src" title={t.reason ?? ''}>{t.source === 'ai' ? '✨' : '🌱'}</span>}
          {steps.length > 0 && <span className="pl-meta">☑ {steps.filter((s) => s.done).length}/{steps.length}</span>}
        </div>
        <div className="pl-line pl-sub">
          {t.due && <span className={`pl-due ${late ? 'late' : t.due === today ? 'today' : ''}`}>{dayName(t.due, today)}{t.due_time ? ` · ${t.due_time}` : ''}</span>}
          {t.repeat && <span className="pl-meta">🔁 {repeatWord(t.repeat)}</span>}
          {l && <span className="pl-list"><i style={{ background: l.colour }} />{l.name}</span>}
          {t.reason && !open && <span className="pl-reason">{t.reason}</span>}
        </div>
        {err && <p className="err">{err}</p>}
      </div>
      {open && (
        <div className="pl-edit" onClick={(e) => e.stopPropagation()}>
          <input className="pl-edit-title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} onBlur={() => f.title !== t.title && save({ title: f.title })} />
          <div className="pl-edit-grid">
            <label>Date<LateInput type="date" value={f.due} onSave={(due) => void save({ due })} /></label>
            <label>Time<LateInput type="time" value={f.due_time} onSave={(due_time) => void save({ due_time })} /></label>
            <label>Repeat<select value={f.repeat ?? ''} onChange={(e) => save({ repeat: e.target.value || null })}>
              {REPEATS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}{f.repeat && !REPEATS.some(([k]) => k === f.repeat) && <option value={f.repeat}>{repeatWord(f.repeat)}</option>}</select></label>
            <label>Priority<select value={f.priority} onChange={(e) => save({ priority: +e.target.value })}>
              {['None', 'Low', 'Medium', 'High'].map((x, i) => <option key={x} value={i}>{x}</option>)}</select></label>
            <label>List<select value={f.list_uid ?? ''} onChange={(e) => save({ list_uid: e.target.value || null })}>
              <option value="">No list</option>{lists.map((x) => <option key={x.uid} value={x.uid}>{x.name}</option>)}</select></label>
          </div>
          <ul className="pl-steps">
            {steps.map((s, i) => (
              <li key={i}><input type="checkbox" checked={s.done} onChange={() => save({ steps: steps.map((x, j) => j === i ? { ...x, done: !x.done } : x) })} />
                <span className={s.done ? 'done' : ''}>{s.text}</span>
                <button className="link" aria-label="Remove step" onClick={() => save({ steps: steps.filter((_, j) => j !== i) })}>✕</button></li>
            ))}
            <li><input placeholder="Add a step" value={step} onChange={(e) => setStep(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && step.trim()) { save({ steps: [...steps, { text: step.trim(), done: false }] }); setStep('') } }} /></li>
          </ul>
          <textarea placeholder="Notes" value={f.notes ?? ''} onChange={(e) => setF({ ...f, notes: e.target.value })} onBlur={() => f.notes !== t.notes && save({ notes: f.notes })} rows={2} />
          {t.reason && <p className="hint">Why: {t.reason}</p>}
          <div className="pl-edit-btns">
            {t.due && t.status === 'open' && <button className="ghost small" onClick={() => save({ due: addDays(t.due! < today ? today : t.due!, 1) })}>Move to {t.due < today ? 'tomorrow' : 'the next day'}</button>}
            <button className="ghost small" onClick={async () => { if (await ask(`Delete "${t.title}"?`)) await run(() => dropTask(settings, t.uid)) }}>Delete</button>
          </div>
        </div>
      )}
    </li>
  )
}

function Groups({ tasks, focus, ...rest }: { tasks: Task[]; lists: TaskList[]; settings: Settings; today: string; onChanged: () => void; group: 'day' | 'flat'; focus?: string }) {
  const [open, setOpen] = useState(focus ?? '')
  useEffect(() => {
    if (!focus) return
    setOpen(focus)
    window.setTimeout(() => document.querySelector('.pl-task.expanded')?.scrollIntoView({ block: 'center', behavior: 'smooth' }), 80)
  }, [focus])
  const groups = useMemo(() => {
    if (rest.group === 'flat') return [['', tasks]] as [string, Task[]][]
    const m = new Map<string, Task[]>()
    for (const t of tasks) {
      const k = t.status === 'done' ? 'Done' : !t.due ? 'Someday' : t.due < rest.today ? 'Overdue' : dayName(t.due, rest.today)
      m.set(k, [...(m.get(k) ?? []), t])
    }
    return [...m.entries()]
  }, [tasks, rest.group, rest.today])
  return (
    <>
      {groups.map(([k, ts]) => (
        <section key={k} className="pl-group">
          {k && <h4 className={k === 'Overdue' ? 'late' : ''}>{k} <small>{ts.length}</small></h4>}
          <ul className="pl-tasks">{ts.map((t) => <TaskRow key={t.uid} t={t} {...rest} open={open === t.uid} setOpen={(o) => setOpen(o ? t.uid : '')} />)}</ul>
        </section>
      ))}
    </>
  )
}

function Month({ tasks, today, settings, onChanged }: { tasks: Task[]; today: string; settings: Settings; onChanged: () => void }) {
  const [at, setAt] = useState(today.slice(0, 7))
  const [over, setOver] = useState('')
  const [err, setErr] = useState('')
  const first = new Date(at + '-01T12:00:00')
  const start = new Date(first); start.setDate(1 - ((first.getDay() + 6) % 7))
  const days = Array.from({ length: 42 }, (_, i) => { const d = new Date(start); d.setDate(start.getDate() + i); return iso(d) })
  const by = new Map<string, Task[]>()
  for (const t of tasks) if (t.due) by.set(t.due, [...(by.get(t.due) ?? []), t])
  const shift = (n: number) => { const d = new Date(first); d.setMonth(d.getMonth() + n); setAt(iso(d).slice(0, 7)) }
  const drop = async (day: string, uid: string) => {
    setOver(''); setErr('')
    try { await changeTask(settings, uid, { due: day }); onChanged() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <div className="pl-month">
      <div className="pl-month-head">
        <button className="ghost small" onClick={() => shift(-1)} aria-label="Previous month">‹</button>
        <h3>{first.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}</h3>
        <button className="ghost small" onClick={() => shift(1)} aria-label="Next month">›</button>
        <button className="link" onClick={() => setAt(today.slice(0, 7))}>This month</button>
        <span className="hint">Drag a task to another day to move it.</span>
      </div>
      {err && <p className="err">{err}</p>}
      <div className="pl-grid">
        {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <b key={d}>{d}</b>)}
        {days.map((d) => (
          <div key={d} className={`pl-day ${d.slice(0, 7) !== at ? 'other' : ''} ${d === today ? 'today' : ''} ${over === d ? 'over' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setOver(d) }} onDragLeave={() => setOver('')}
            onDrop={(e) => { e.preventDefault(); const u = e.dataTransfer.getData('text/task'); if (u) drop(d, u) }}>
            <span className="pl-dnum">{+d.slice(8)}</span>
            {(by.get(d) ?? []).slice(0, 4).map((t) => (
              <span key={t.uid} className={`pl-chip p${t.priority} ${t.status}`} draggable onDragStart={(e) => e.dataTransfer.setData('text/task', t.uid)} title={t.title}>{t.title}</span>
            ))}
            {(by.get(d)?.length ?? 0) > 4 && <span className="hint">+{by.get(d)!.length - 4} more</span>}
          </div>
        ))}
      </div>
    </div>
  )
}

function Suggested({ settings, onChanged }: { settings: Settings; onChanged: () => void }) {
  const [s, setS] = useState<TaskSuggestion[]>([])
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const load = useCallback(() => { getSuggested(settings).then((r) => setS(r.suggestions)).catch(() => {}) }, [settings])
  useEffect(load, [load])
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true); setErr('')
    try { await fn(); load() } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  if (!s.length) return null
  return (
    <section className="pl-suggest">
      <h4>🌱 The farm suggests</h4>
      {err && <p className="err">{err}</p>}
      <ul>
        {s.map((x) => (
          <li key={x.key}>
            <b>{x.title}</b>
            <span className="hint">{x.reason}</span>
            <div className="pl-suggest-btns">
              <button className="solid small" disabled={busy} onClick={() => run(() => takeSuggested(settings, x.key).then(onChanged))}>Add</button>
              <button className="ghost small" disabled={busy} onClick={() => run(() => dismissSuggested(settings, x.key))}>Not now</button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function PlannerPage({ settings, live }: { settings: Settings; live: boolean }) {
  // a task opened from Home arrives as a note: its list shows, with the task open
  const [pending] = useState(() => { const p = sessionStorage.getItem('farmstories.opentask'); sessionStorage.removeItem('farmstories.opentask'); try { return p ? JSON.parse(p) as { uid: string; list: string | null } : null } catch { return null } })
  const [view, setView] = useState<Smart | string>(() => pending ? pending.list || 'all' : localStorage.getItem('farmstories.plannerview') || 'overview')
  useEffect(() => { localStorage.setItem('farmstories.plannerview', view) }, [view])
  const [b, setB] = useState<TaskBoard | null>(null)
  const [bFor, setBFor] = useState<string | null>(null)          // what `b` was asked for: "Nothing due" is only said once it is this one's
  const want = useRef<string | null>(null)
  const [err, setErr] = useState('')
  const [newList, setNewList] = useState('')
  const [chat, setChat] = useState(false)
  // a task opened from elsewhere (the overview's Next up): its list shows with the task open
  const [focus, setFocus] = useState(pending?.uid ?? '')
  const helper = useHelperModel(settings)
  const asks = view === 'done' ? 'done' : SMART.some(([k]) => k === view) ? '' : view       // the tasks due today are in the same answer as all of them
  const load = useCallback(() => {
    want.current = asks
    getTasks(settings, { done: view === 'done', list: SMART.some(([k]) => k === view) ? '' : view }).then((r) => { if (want.current === asks) { setB(r); setBFor(asks); setErr('') } }).catch((e: Error) => { if (want.current === asks) setErr(e.message) })
  }, [settings, view, asks])
  useEffect(() => { if (live) load() }, [live, load])
  const loadNow = useRef(load)             // a save that ends after another list was opened reads that one, not the list it was made in
  useEffect(() => { loadNow.current = load }, [load])
  const changed = useCallback(() => loadNow.current(), [])
  useEffect(() => { if (!focus || bFor !== asks) return; const t = window.setTimeout(() => setFocus(''), 1500); return () => window.clearTimeout(t) }, [focus, bFor, asks])
  if (!live) return <div className="page"><p className="hint">The planner needs the farm file open on this computer.</p></div>
  if (!b) return <div className="page">{err ? <p className="err">{err}</p> : <p className="hint">Opening the planner…</p>}</div>
  const today = b.today, week = addDays(today, 6)
  const open = b.tasks.filter((t) => t.status === 'open')
  const shown = view === 'today' ? open.filter((t) => t.due && t.due <= today)
    : view === 'week' ? open.filter((t) => t.due && t.due <= week)
      : view === 'someday' ? open.filter((t) => !t.due)
        : view === 'done' ? b.tasks.filter((t) => t.status === 'done').sort((x, y) => (y.done_at ?? '').localeCompare(x.done_at ?? ''))
          : open
  const list = b.lists.find((l) => l.uid === view)
  if (!list && !SMART.some(([k]) => k === view)) { setTimeout(() => setView('overview')); return null }  // a list since deleted
  const title = list ? list.name : SMART.find(([k]) => k === view)?.[1] ?? ''
  const nOf: Record<string, number> = { today: b.counts.today + b.counts.overdue, week: b.counts.week + b.counts.overdue, someday: b.counts.someday, all: b.counts.open }
  return (
    <div className="page planner">
      <aside className="pl-rail">
        {SMART.map(([k, l, ic]) => (
          <button key={k} className={view === k ? 'on' : ''} onClick={() => setView(k)}><span aria-hidden>{ic}</span>{l}{nOf[k] ? <small className={k === 'today' && b.counts.overdue ? 'late' : ''}>{nOf[k]}</small> : null}</button>
        ))}
        <p className="eyebrow">Lists</p>
        {b.lists.map((l) => (
          <button key={l.uid} className={view === l.uid ? 'on' : ''} onClick={() => setView(l.uid)}><i style={{ background: l.colour }} />{l.name}{l.open ? <small>{l.open}</small> : null}</button>
        ))}
        <input className="pl-newlist" placeholder="＋ New list" value={newList} onChange={(e) => setNewList(e.target.value)}
          onKeyDown={async (e) => { if (e.key === 'Enter' && newList.trim()) { try { await saveTaskList(settings, { name: newList.trim() }); setNewList(''); setErr(''); changed() } catch (x) { setErr((x as Error).message) } } }} />
      </aside>
      <section className="pl-main">
        <header className="pl-head">
          <h1 className="serif">{title}</h1>
          <button className={`asst-open ${chat ? 'on' : ''}`} onClick={() => { if (!chat) helper.load(); setChat(!chat) }} title={helper.name ? `Answers with ${helper.name}. Change it inside the helper.` : undefined}>
            💬 {chat ? 'Hide the helper' : 'Ask the helper'}{helper.name && <small className="asst-open-model">{helper.name}</small>}</button>
          {view === 'today' && <p className="hint">{new Date(today + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}{b.counts.overdue ? ` · ${b.counts.overdue} overdue` : ''}</p>}
          {list && <button className="link" onClick={async () => { if (await ask(`Delete the list "${list.name}"? Its tasks stay, with no list.`)) { try { await saveTaskList(settings, { uid: list.uid, delete: true }); setErr(''); setView('all') } catch (x) { setErr((x as Error).message) } } }}>Delete list</button>}
        </header>
        {view !== 'done' && <QuickAdd settings={settings} list={list?.uid} defaultDue={view === 'today' ? today : undefined} onAdded={changed} />}
        {err && <p className="err">{err}</p>}
        {view === 'overview' ? <PlannerOverview settings={settings} today={today} onOpen={setView} onOpenTask={(t) => { setFocus(t.uid); setView(t.list_uid || 'all') }} onChanged={changed} stamp={b} />
          : bFor !== asks ? (!err && <p className="hint">Opening…</p>)           // the tasks on hand are another list's
          : view === 'calendar' ? <Month tasks={b.tasks} today={today} settings={settings} onChanged={changed} />
          : shown.length ? <Groups tasks={shown} lists={b.lists} settings={settings} today={today} onChanged={changed} group={view === 'done' ? 'flat' : 'day'} focus={focus} />
            : <div className="pl-empty"><span aria-hidden>{view === 'today' ? '🌤️' : '🌾'}</span><p>{view === 'today' ? 'Nothing due today.' : view === 'done' ? 'Nothing done in the last week yet.' : 'Nothing here yet.'}</p></div>}
      </section>
      <aside className="pl-side">{chat && <AssistantPanel settings={settings} onChanged={changed} onClose={() => setChat(false)} model={helper} />}<SeasonCard settings={settings} /><Suggested settings={settings} onChanged={changed} /></aside>
    </div>
  )
}
