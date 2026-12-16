// Reports you build: a title, a stretch of time and a list of blocks (headings, your words, any chart, number, table
// or gauge, and any of the built-in reports whole). Every card in it follows the report's time. Kept in the farm's
// boards (engine/farmstories/boards.py), so every computer sees the same reports. See docs/DASHBOARD.md.
import { localDay } from './lib/day'
import { useState, type ReactNode } from 'react'
import { saveReport, type Boards, type Card, type FarmReport, type Settings } from './farm'
import { BUILTIN_LABEL, CardBody, CardEditor, PERIOD_LABEL, cardTitle, useGripDrag, useSeriesList } from './Board'
import { ask } from './lib/ask'

export const WHOLE_REPORTS = ['story', 'plants', 'survival', 'nature', 'harvest', 'invoice', 'wages', 'sustain', 'diary'] as const

/** In the desktop app, ask it for the print sheet; in a browser, the page prints itself (as Reports.tsx). */
function printPage() {
  const t = (window as unknown as { __TAURI_INTERNALS__?: { invoke: (cmd: string) => Promise<unknown> } }).__TAURI_INTERNALS__
  if (t) t.invoke('print_page').catch(() => window.print())
  else window.print()
}

const PERIODS = ['this_month', 'last_month', '90d', 'this_year', 'last_year', '12m', '5y', 'all']
const nice = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })

export function newReport(title: string, blocks: Card[] = []): FarmReport {
  return { uid: '', title, period: 'this_year', blocks }
}

export function MyReport({ settings, report, onSaved, onGone, whole, startEditing }: {
  settings: Settings; report: FarmReport; onSaved: (b: Boards, uid: string) => void; onGone: (b: Boards | null) => void
  whole: (name: string, year: number) => ReactNode; startEditing?: boolean
}) {
  const list = useSeriesList(settings)
  const [edit, setEdit] = useState(!!startEditing || !report.uid)
  const isNew = !report.uid
  const [r, setR] = useState<FarmReport>(report)
  const [editing, setEditing] = useState<{ card: Card; at: number | null } | null>(null)
  const [err, setErr] = useState('')
  const set = (p: Partial<FarmReport>) => setR((x) => ({ ...x, ...p }))
  const over = { period: r.from || r.to ? undefined : r.period, from: r.from, to: r.to }
  const year = Number((r.to || '').slice(0, 4)) || (r.period === 'last_year' ? new Date().getFullYear() - 1 : new Date().getFullYear())
  const custom = !!(r.from || r.to)

  const save = async () => {
    try {
      const uid = r.uid || crypto.randomUUID().replace(/-/g, '')
      const b = await saveReport(settings, { ...r, uid })
      setR({ ...r, uid }); setEdit(false); setErr(''); onSaved(b, uid)
    } catch (e) { setErr((e as Error).message) }
  }
  const remove = async () => {
    if (isNew) { onGone(null); return }
    if (!(await ask(`Delete the report “${r.title}”? Its blocks go with it; the farm's numbers stay.`))) return
    try { onGone(await saveReport(settings, { uid: r.uid, delete: true })) } catch (e) { setErr((e as Error).message) }
  }
  const move = (i: number, to: number) => {
    if (to < 0 || to >= r.blocks.length) return
    const b = [...r.blocks]; const [x] = b.splice(i, 1); b.splice(to, 0, x); set({ blocks: b })
  }

  const { drag, grip } = useGripDrag((i, to) => move(i, to), '.mr-block')
  const block = (c: Card): ReactNode => {
    if (c.kind === 'heading') return <h2 className="serif mr-heading">{c.text}</h2>
    if (c.kind === 'builtin') return <div className="mr-whole">{whole(c.name ?? '', year)}</div>
    if (c.kind === 'note') return <div className="mr-note">{c.title && <h3 className="bd-title">{c.title}</h3>}<CardBody settings={settings} card={c} list={list} /></div>
    return (
      <section className={`fcard bd-card k-${c.kind}`}>
        <h3 className="bd-title">{cardTitle(c, list)}</h3>
        <CardBody settings={settings} card={c} over={over} list={list} />
      </section>
    )
  }

  return (
    <div className="my-report">
      <section className="report-controls no-print mr-controls">
        {edit ? (
          <div className="mr-form">
            <label>Title <input value={r.title} maxLength={120} onChange={(e) => set({ title: e.target.value })} placeholder="The monsoon on the farm" /></label>
            <label>Over what time <select value={custom ? 'custom' : r.period ?? 'this_year'} onChange={(e) => {
              if (e.target.value === 'custom') set({ period: undefined, from: `${new Date().getFullYear()}-01-01`, to: localDay() })
              else set({ period: e.target.value, from: undefined, to: undefined })
            }}>
              {PERIODS.map((p) => <option key={p} value={p}>{PERIOD_LABEL[p]}</option>)}
              <option value="custom">Between two dates…</option>
            </select></label>
            {custom && <div className="row"><label>From <input type="date" value={r.from ?? ''} onChange={(e) => set({ from: e.target.value })} /></label>
              <label>To <input type="date" value={r.to ?? ''} onChange={(e) => set({ to: e.target.value })} /></label></div>}
          </div>
        ) : null}
        <div className="row mr-actions">
          {edit ? <>
            <button className="primary" disabled={!r.title.trim()} onClick={() => void save()}>Save the report</button>
            <button className="ghost" onClick={() => { if (isNew && !r.uid) onGone(null); else { setR(report); setEdit(false) } }}>Cancel</button>
            {!isNew && <button className="link danger" onClick={() => void remove()}>Delete this report</button>}
          </> : <>
            <button className="primary" onClick={printPage}>Print or save as PDF</button>
            <button className="ghost" onClick={() => setEdit(true)}>✏️ Change this report</button>
          </>}
        </div>
        {err && <p className="err">{err}</p>}
      </section>

      <article className="report-sheet mr-sheet">
        <header className="mr-head">
          <p className="eyebrow">{custom ? `${r.from ? nice(r.from) : '…'} to ${r.to ? nice(r.to) : '…'}` : PERIOD_LABEL[r.period ?? 'this_year']}</p>
          <h1 className="hand">{r.title || 'A new report'}</h1>
        </header>
        {r.blocks.length === 0 && <p className="hint no-print">Add blocks: a heading, your own words, any chart or number, or a whole built-in report.</p>}
        <div className="mr-blocks">
          {r.blocks.map((c, i) => (
            <div key={c.uid || i} data-i={i} className={`mr-block s${c.kind === 'heading' || c.kind === 'builtin' ? 3 : c.size}${drag?.from === i ? ' dragging' : ''}${drag && drag.over === i && drag.from !== i ? (drag.from < i ? ' drop-after' : ' drop-before') : ''}`}>
              {edit && (
                <div className="bd-bar no-print">
                  <span className="bd-grip" {...grip(i)}>⠿</span>
                  <span className="bd-name">{c.kind === 'heading' ? 'Heading' : c.kind === 'builtin' ? BUILTIN_LABEL[c.name ?? ''] : c.kind === 'note' ? 'Your words' : cardTitle(c, list)}</span>
                  <button className="ghost small" aria-label="Move up" onClick={() => move(i, i - 1)} disabled={i === 0}>▲</button>
                  <button className="ghost small" aria-label="Move down" onClick={() => move(i, i + 1)} disabled={i === r.blocks.length - 1}>▼</button>
                  {c.kind !== 'builtin' && <button className="ghost small" onClick={() => setEditing({ card: c, at: i })}>Change</button>}
                  <button className="ghost small" onClick={() => set({ blocks: r.blocks.filter((_, j) => j !== i) })}>Remove</button>
                </div>
              )}
              {block(c)}
            </div>
          ))}
        </div>
        {edit && (
          <div className="row no-print mr-add">
            <button className="ghost" onClick={() => setEditing({ card: { uid: '', kind: 'chart', size: 3, series: [], chart: 'bar' }, at: null })}>+ A chart, number or table</button>
            <button className="ghost" onClick={() => setEditing({ card: { uid: '', kind: 'heading', size: 3, text: '' }, at: null })}>+ A heading</button>
            <button className="ghost" onClick={() => setEditing({ card: { uid: '', kind: 'note', size: 3, text: '' }, at: null })}>+ Your own words</button>
            <select value="" onChange={(e) => { if (e.target.value) set({ blocks: [...r.blocks, { uid: crypto.randomUUID().replace(/-/g, ''), kind: 'builtin', name: e.target.value, size: 3 }] }) }}>
              <option value="">+ A whole built-in report…</option>
              {WHOLE_REPORTS.map((n) => <option key={n} value={n}>{BUILTIN_LABEL[n]}</option>)}
            </select>
          </div>
        )}
      </article>

      {editing && list && (
        <CardEditor settings={settings} list={list} card={editing.card} onClose={() => setEditing(null)}
          kinds={editing.card.kind === 'heading' ? ['heading'] : editing.card.kind === 'note' ? ['note'] : ['chart', 'number', 'table', 'gauge']}
          onSave={(c) => {
            set({ blocks: editing.at == null ? [...r.blocks, c] : r.blocks.map((x, j) => (j === editing.at ? c : x)) })
            setEditing(null)
          }} />
      )}
    </div>
  )
}
