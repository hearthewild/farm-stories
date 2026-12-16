// The Planner's overview: the farm's work at a glance, not just a list of dates. This week (a ring of what's done),
// the next thing to do (tick it off here), the weeks ahead as a timeline with a lane for each list, each list's
// progress, and how the work has gone lately (done each week, on time, where tasks came from).
// Worked out in the app from the tasks: the open ones and those done in the last 12 weeks.
import { useMemo, useEffect, useState, type PointerEvent as RPointerEvent } from 'react'
import { changeTask, getTasks, tickTask, type Settings } from './farm'
import type { Task, TaskBoard, TaskList } from './types'

const WEEKS_AHEAD = 8, WEEKS_BACK = 12
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const day = (s: string) => new Date(s.slice(0, 10) + 'T12:00:00')
const plus = (s: string, n: number) => { const d = day(s); d.setDate(d.getDate() + n); return iso(d) }
const monday = (s: string) => plus(s, -((day(s).getDay() + 6) % 7))
const short = (s: string) => day(s).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
const NONE = { uid: '', name: 'No list', colour: '#9a8f84' }

export function PlannerOverview({ settings, today, onOpen, onOpenTask, onChanged, stamp }: {
  settings: Settings; today: string; onOpen: (view: string) => void; onOpenTask?: (t: Task) => void; onChanged: () => void; stamp?: unknown
}) {
  const [b, setB] = useState<TaskBoard | null>(null)
  const [err, setErr] = useState('')
  const [tick, setTick] = useState(0)
  useEffect(() => {
    getTasks(settings, { done: true, from: plus(today, -7 * WEEKS_BACK) }).then((r) => { setB(r); setErr('') }).catch((e: Error) => setErr(e.message))
  }, [settings, today, tick, stamp])      // stamp: the page's own list changed

  const o = useMemo(() => {
    if (!b) return null
    const open = b.tasks.filter((t) => t.status === 'open')
    const done = b.tasks.filter((t) => t.status === 'done' && t.done_at)
    const wk0 = monday(today), wkEnd = plus(wk0, 6)
    const overdue = open.filter((t) => t.due && t.due < today)
    const thisWeek = open.filter((t) => t.due && t.due >= today && t.due <= wkEnd)
    const doneWeek = done.filter((t) => t.done_at!.slice(0, 10) >= wk0)
    const next = [...overdue, ...open.filter((t) => t.due && t.due >= today)][0] ?? open.find((t) => !t.due) ?? null
    // the weeks ahead: a column a week, a lane a list
    const weeks = Array.from({ length: WEEKS_AHEAD }, (_, i) => plus(wk0, 7 * i))
    const ahead = open.filter((t) => t.due && t.due <= plus(wk0, 7 * WEEKS_AHEAD - 1))
    const lists = [...b.lists, NONE]
    const lanes = lists.map((l) => ({ l, tasks: ahead.filter((t) => (t.list_uid ?? '') === l.uid) })).filter((x) => x.tasks.length)
    const perWeek = weeks.map((w) => ahead.filter((t) => monday(t.due! < wk0 ? wk0 : t.due!) === w).length)
    // each list: open, done lately, overdue, next
    const byList = lists.map((l) => {
      const o2 = open.filter((t) => (t.list_uid ?? '') === l.uid), d2 = done.filter((t) => (t.list_uid ?? '') === l.uid)
      return { l, open: o2.length, done: d2.length, late: o2.filter((t) => t.due && t.due < today).length,
        next: o2.find((t) => t.due && t.due >= today) ?? o2.find((t) => t.due) ?? o2[0] ?? null }
    }).filter((x) => x.open || x.done)
    // lately: done each week, on time, where the tasks came from
    const back = Array.from({ length: WEEKS_BACK }, (_, i) => plus(wk0, -7 * (WEEKS_BACK - 1 - i)))
    const doneWeeks = back.map((w) => done.filter((t) => monday(t.done_at!.slice(0, 10)) === w).length)
    const dated = done.filter((t) => t.due)
    const onTime = dated.filter((t) => t.done_at!.slice(0, 10) <= t.due!).length
    const src = { user: 0, system: 0, ai: 0 } as Record<Task['source'], number>
    for (const t of [...open, ...done]) src[t.source] = (src[t.source] ?? 0) + 1
    let streak = 0
    for (let i = doneWeeks.length - 1; i >= 0; i--) { if (doneWeeks[i] || (i === doneWeeks.length - 1 && !streak)) { if (doneWeeks[i]) streak++ } else break }
    return { open, overdue, thisWeek, doneWeek, next, weeks, lanes, perWeek, byList, back, doneWeeks, onTime, dated: dated.length, src, streak, someday: open.filter((t) => !t.due).length }
  }, [b, today])

  if (err && !o) return <p className="err">{err}</p>
  if (!o) return <p className="hint">Gathering the work…</p>
  const wantWeek = o.thisWeek.length + o.overdue.length + o.doneWeek.length
  const pct = wantWeek ? o.doneWeek.length / wantWeek : 0
  const hour = new Date().getHours()
  const greet = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const maxDone = Math.max(1, ...o.doneWeeks)
  const done = async (t: Task) => { await tickTask(settings, t.uid); setTick((n) => n + 1); onChanged() }

  return (
    <div className="pov">
      <section className="pov-week">
        <div className="pov-ring" role="img" aria-label={`${o.doneWeek.length} of ${wantWeek} done this week`}>
          <svg viewBox="0 0 120 120">
            <circle cx="60" cy="60" r="50" className="bg" />
            <circle cx="60" cy="60" r="50" className="fg" strokeDasharray={`${pct * 314.2} 314.2`} transform="rotate(-90 60 60)" />
          </svg>
          <span><b>{o.doneWeek.length}</b><small>of {wantWeek || 0} done<br />this week</small></span>
        </div>
        <div className="pov-hello">
          <p className="eyebrow">{greet} · {day(today).toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}</p>
          <h2 className="hand">{o.overdue.length ? `${o.overdue.length} ${o.overdue.length === 1 ? 'task is' : 'tasks are'} waiting from before.`
            : o.thisWeek.length ? `${o.thisWeek.length} ${o.thisWeek.length === 1 ? 'thing' : 'things'} to do this week.` : 'A clear week ahead.'}</h2>
          <div className="pov-pills">
            <button onClick={() => onOpen('today')}><b>{o.open.filter((t) => t.due === today).length}</b> today</button>
            <button className={o.overdue.length ? 'late' : ''} onClick={() => onOpen('today')}><b>{o.overdue.length}</b> overdue</button>
            <button onClick={() => onOpen('week')}><b>{o.thisWeek.length}</b> later this week</button>
            <button onClick={() => onOpen('someday')}><b>{o.someday}</b> someday</button>
          </div>
        </div>
        {o.next && (
          <div className={`pov-next${o.next.due && o.next.due < today ? ' late' : ''}`}>
            <button className="pov-next-open" onClick={() => onOpenTask?.(o.next!)} title="Open this task">
              <span className="eyebrow">Next up</span>
              <b>{o.next.title}</b>
              <small>{o.next.due ? (o.next.due < today ? `was due ${short(o.next.due)}` : o.next.due === today ? 'today' : short(o.next.due)) : 'no date'}{o.next.list_uid ? ` · ${b!.lists.find((l) => l.uid === o.next!.list_uid)?.name ?? ''}` : ''}</small>
            </button>
            <button className="solid small" onClick={() => done(o.next!)}>✓ Done</button>
          </div>
        )}
      </section>

      <Ahead settings={settings} today={today} weeks={o.weeks} lanes={o.lanes} perWeek={o.perWeek} lists={b!.lists}
        onOpen={onOpen} onOpenTask={onOpenTask} onChanged={() => { setTick((n) => n + 1); onChanged() }} />

      <div className="pov-two">
        <section className="fcard pov-lists">
          <h3 className="serif">Each list</h3>
          <ul>
            {o.byList.map(({ l, open, done: d, late, next }) => (
              <li key={l.uid || 'none'}>
                <button onClick={() => l.uid && onOpen(l.uid)}>
                  <span className="pov-l-top"><i style={{ background: l.colour }} /><b>{l.name}</b>
                    <small>{open} open{late ? <em> · {late} overdue</em> : ''}{d ? ` · ${d} done lately` : ''}</small></span>
                  <span className="pov-prog"><i style={{ width: `${(100 * d) / Math.max(1, d + open)}%`, background: l.colour }} /></span>
                  {next && <span className="pov-l-next">Next: {next.title}{next.due ? ` · ${short(next.due)}` : ''}</span>}
                </button>
              </li>
            ))}
          </ul>
        </section>

        <section className="fcard pov-lately">
          <h3 className="serif">How the work has gone</h3>
          <div className="pov-bars" role="img" aria-label={`Done each week, the last ${WEEKS_BACK} weeks: ${o.doneWeeks.join(', ')}`}>
            {o.back.map((w, i) => (
              <div key={w} title={`Week of ${short(w)}: ${o.doneWeeks[i]} done`}>
                <i style={{ height: `${Math.max(o.doneWeeks[i] ? 8 : 2, (100 * o.doneWeeks[i]) / maxDone)}%` }} className={o.doneWeeks[i] ? '' : 'none'} />
              </div>
            ))}
          </div>
          <p className="pov-axis"><span>{short(o.back[0])}</span><span>this week</span></p>
          <ul className="pov-stats">
            <li><b>{o.doneWeeks.reduce((a, n) => a + n, 0)}</b><span>done in {WEEKS_BACK} weeks</span></li>
            <li><b>{o.dated ? `${Math.round((100 * o.onTime) / o.dated)}%` : '—'}</b><span>done on or before the day</span></li>
            <li><b>{o.streak}</b><span>{o.streak === 1 ? 'week' : 'weeks'} in a row with something done</span></li>
          </ul>
          <p className="pov-src">
            <span><i className="s-user" />{o.src.user} yours</span>
            <span><i className="s-system" />{o.src.system} the farm suggested</span>
            <span><i className="s-ai" />{o.src.ai} from the helper</span>
          </p>
        </section>
      </div>
    </div>
  )
}

const dayName = (s: string, today: string) => s < today ? `was due ${short(s)}` : s === today ? 'today'
  : day(s).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })

/** The weeks ahead, to play with: a lane a list and a column a week. Drag the slider (or click a week, or use the
 * arrow keys) to see that week's tasks underneath; click a dot to open its task; drag a dot along its lane to move
 * the task to another day (not into the past). */
function Ahead({ settings, today, weeks, lanes, perWeek, lists, onOpen, onOpenTask, onChanged }: {
  settings: Settings; today: string; weeks: string[]; lanes: { l: { uid: string; name: string; colour: string }; tasks: Task[] }[]; perWeek: number[]
  lists: TaskList[]; onOpen: (view: string) => void; onOpenTask?: (t: Task) => void; onChanged: () => void
}) {
  const [sel, setSel] = useState(0)
  const [drag, setDrag] = useState<{ uid: string; x0: number; to: string | null } | null>(null)
  const [sliding, setSliding] = useState(false)
  const [err, setErr] = useState('')
  const wk0 = weeks[0], span = 7 * weeks.length
  const busiest = Math.max(0, ...perWeek)
  const offset = (d: string) => (day(d).getTime() - day(wk0).getTime()) / 864e5
  const xOf = (d: string) => Math.min(span - 0.5, Math.max(0, offset(d) + 0.5)) / span * 100
  const firstDay = Math.max(0, Math.round(offset(today)))
  const frac = (clientX: number, el: HTMLElement) => { const r = el.getBoundingClientRect(); return (clientX - r.left) / r.width }
  const weekAt = (clientX: number, el: HTMLElement) => Math.min(weeks.length - 1, Math.max(0, Math.floor(frac(clientX, el) * weeks.length)))
  const dayAt = (clientX: number, el: HTMLElement) => plus(wk0, Math.min(span - 1, Math.max(firstDay, Math.floor(frac(clientX, el) * span))))
  const listOf = (t: Task) => lists.find((l) => l.uid === t.list_uid)
  const inWeek = lanes.flatMap((x) => x.tasks).filter((t) => monday(t.due! < wk0 ? wk0 : t.due!) === weeks[sel])
    .sort((a, b) => a.due!.localeCompare(b.due!) || b.priority - a.priority)

  const dotMove = (e: RPointerEvent<HTMLSpanElement>) => {
    if (!drag || Math.abs(e.clientX - drag.x0) < 4) return
    setDrag({ ...drag, to: dayAt(e.clientX, e.currentTarget.parentElement as HTMLElement) })
  }
  const dotUp = async (t: Task) => {
    const d = drag
    setDrag(null)
    if (!d) return
    if (!d.to) { onOpenTask?.(t); return }   // it didn't really move: a click opens the task
    if (d.to === t.due) return
    setErr('')
    try { await changeTask(settings, t.uid, { due: d.to }); onChanged() } catch (x) { setErr((x as Error).message) }
  }
  const tick = async (t: Task) => { try { await tickTask(settings, t.uid); onChanged() } catch (x) { setErr((x as Error).message) } }

  return (
    <section className="fcard pov-ahead">
      <div className="row-head"><h3 className="serif">The weeks ahead</h3>{busiest > 0 && <span className="hint">Busiest: the week of {short(weeks[perWeek.indexOf(busiest)])}, {busiest} {busiest === 1 ? 'task' : 'tasks'}</span>}</div>
      {lanes.length === 0 ? <p className="hint">Nothing with a date in the next {weeks.length} weeks.</p> : (
        <div className="pov-tl">
          <div className="pov-tl-head">
            <span />
            <div className="pov-cols">
              {weeks.map((w, i) => (
                <button key={w} className={`${i === 0 ? 'now' : ''}${i === sel ? ' sel' : ''}`} onClick={() => setSel(i)} title={`Week of ${short(w)}: ${perWeek[i]} due`}>
                  <i style={{ height: `${busiest ? (100 * perWeek[i]) / busiest : 0}%` }} />
                  <small>{i === 0 ? 'Now' : short(w)}</small>
                </button>
              ))}
            </div>
          </div>
          <div className="pov-tl-head pov-slide-row">
            <small className="pov-slide-hint">Drag to look</small>
            <div className={`pov-slider${sliding ? ' on' : ''}`} role="slider" tabIndex={0} aria-label="Week to look at" aria-valuemin={0} aria-valuemax={weeks.length - 1}
              aria-valuenow={sel} aria-valuetext={`Week of ${short(weeks[sel])}`}
              onPointerDown={(e) => { setSliding(true); e.currentTarget.setPointerCapture(e.pointerId); setSel(weekAt(e.clientX, e.currentTarget)) }}
              onPointerMove={(e) => { if (sliding) setSel(weekAt(e.clientX, e.currentTarget)) }}
              onPointerUp={() => setSliding(false)} onPointerCancel={() => setSliding(false)}
              onKeyDown={(e) => {
                const k = e.key === 'ArrowRight' || e.key === 'ArrowUp' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowDown' ? -1 : 0
                if (k) { e.preventDefault(); setSel((n) => Math.min(weeks.length - 1, Math.max(0, n + k))) }
                if (e.key === 'Home') setSel(0)
                if (e.key === 'End') setSel(weeks.length - 1)
              }}>
              <span className="pov-knob" style={{ left: `${((sel + 0.5) * 100) / weeks.length}%` }}>‹ {sel === 0 ? 'This week' : short(weeks[sel])} ›</span>
            </div>
          </div>
          {lanes.map(({ l, tasks }) => (
            <div key={l.uid || 'none'} className="pov-lane">
              <button className="pov-lane-name" onClick={() => l.uid && onOpen(l.uid)}><i style={{ background: l.colour }} />{l.name}</button>
              <div className="pov-track" onClick={(e) => setSel(weekAt(e.clientX, e.currentTarget))}>
                {weeks.map((w, i) => <span key={w} className={`pov-grid${i === 0 ? ' now' : ''}`} style={{ left: `${(100 * i) / weeks.length}%`, width: `${100 / weeks.length}%` }} />)}
                <span className="pov-selband" style={{ left: `${(100 * sel) / weeks.length}%`, width: `${100 / weeks.length}%` }} />
                <span className="pov-today" style={{ left: `${xOf(today)}%` }} />
                {tasks.map((t, k) => {
                  const moving = drag?.uid === t.uid && !!drag.to
                  const at = moving ? drag!.to! : t.due! < today ? today : t.due!
                  return (
                    <span key={t.uid} className={`pov-dot p${t.priority}${t.due! < today ? ' late' : ''}${moving ? ' moving' : ''}`}
                      style={{ left: `${xOf(at)}%`, top: `${6 + (k % 3) * 11}px`, background: l.colour }}
                      title={`${t.title} · ${dayName(t.due!, today)}. Click to open it; drag it to move it to another day.`}
                      onPointerDown={(e) => { e.stopPropagation(); e.currentTarget.setPointerCapture(e.pointerId); setDrag({ uid: t.uid, x0: e.clientX, to: null }) }}
                      onPointerMove={dotMove} onPointerUp={() => dotUp(t)} onPointerCancel={() => setDrag(null)}
                      onClick={(e) => e.stopPropagation()}>
                      {moving && <em className="pov-dot-to">{day(at).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}</em>}
                    </span>
                  )
                })}
              </div>
            </div>
          ))}
          <div className="pov-week-list">
            <p className="eyebrow">{sel === 0 ? 'This week' : `The week of ${short(weeks[sel])}`} · {inWeek.length ? `${inWeek.length} ${inWeek.length === 1 ? 'task' : 'tasks'}` : 'nothing due'}</p>
            {inWeek.length > 0 && (
              <ul>
                {inWeek.map((t) => (
                  <li key={t.uid}>
                    <button className="ww-tick" onClick={() => tick(t)} aria-label={`Done: ${t.title}`} title="Done" />
                    <button className="pov-wl-title" onClick={() => onOpenTask?.(t)} title="Open this task">{t.title}</button>
                    <span className={`ww-when${t.due! < today ? ' late' : t.due === today ? ' today' : ''}`}>{dayName(t.due!, today)}</span>
                    {listOf(t) && <span className="ww-list-name"><i style={{ background: listOf(t)!.colour }} />{listOf(t)!.name}</span>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
      {err && <p className="err">{err}</p>}
    </section>
  )
}
