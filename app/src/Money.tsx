import { ask, choose as askFirst } from './lib/ask'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { addMoney, addReceipt, changeMoney, dropMoney, dropReceipt, getMoney, mediaUrl, saveMoneyCsv, type Settings } from './farm'
import { printPage, Ring } from './Certs'
import type { Money, MoneyLine } from './types'
import { inr, plainMoney, reloadFarmCosts, useMoney } from './lib/money'
import { FarmFactsCard } from './Invoice'
import { said, usePlaces } from './Register'
import { dayWords, localDay } from './lib/day'
import { MORE } from './lib/currency'
import { findBills } from './lib/billSearch'

/** Money and bills: what the farm spent and sold, with the bills that prove it. Organic certifiers (PGS-India, NPOP)
 *  ask for the input purchase record and the sales record, so every input bought is a line here, its bill attached,
 *  and checked against the inputs organic standards don't allow (a question, never a verdict). */

const nice = (d: string) => dayWords(d, { day: 'numeric', month: 'short' })
const monthName = (m: string) => dayWords(m + '-01', { month: 'long', year: 'numeric' })
const today = () => localDay()
const ORGANIC: Record<string, string> = { certified: 'Certified organic', allowed: 'Allowed in organic', not_allowed: 'Not allowed', unsure: 'Organic? not checked' }

const TASKS = ['spray', 'rat control', 'weeding', 'planting', 'harvest', 'pollination', 'other']
/** About how tall a line of the list is: only for the scroll bar, until the line has been on screen. */
const ROW_PX = 76
/** The list starts with about this many lines and grows as it is scrolled: a search over every year can find thousands. */
const LINES = 600
/** Up to this many lines the printed list is kept ready; a longer one is made when Print is pressed. */
const PAPER = 3000
type Draft = Partial<MoneyLine> & { amount?: number }
const blank = (kind: 'expense' | 'sale', currency: string): Draft => ({ day: today(), kind, currency, amount: undefined, category: '', organic: kind === 'expense' ? 'unsure' : null })

/** What is typed in the open form and not saved yet (null: nothing), for the page to ask about before it opens another. */
type Held = { d: Draft; file: File | null }

function LineForm({ m, start, onSave, onCancel, settings, held }: { m: Money; start: Draft; onSave: (d: Draft, file: File | null) => Promise<void>; onCancel: () => void; settings: Settings; held: { current: Held | null } }) {
  const places = usePlaces(settings)
  const [d, setD] = useState<Draft>(start)
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const set = (p: Draft) => setD((x) => ({ ...x, ...p }))
  useEffect(() => { held.current = file || JSON.stringify(d) !== JSON.stringify(start) ? { d, file } : null; return () => { held.current = null } }, [d, file, start, held])
  const kind = d.kind ?? 'expense'
  // a saved bill still waiting for a published rate: the farmer can give one
  const noRate = !!start.uid && start.amount_base == null && d.currency === start.currency && m.money.currencies.includes(d.currency ?? '')
  const formEl = useRef<HTMLFormElement>(null)
  useEffect(() => { formEl.current?.scrollIntoView({ behavior: 'smooth', block: 'center' }) }, [])   // Edit is far down the list
  const input = kind === 'expense' && ['Seeds and plants', 'Manure and compost', 'Organic sprays', 'Fertiliser', 'Pest control', 'Animal feed'].includes(d.category ?? '')
  return (
    <form ref={formEl} className="fcard money-form no-print" onSubmit={(e) => {
      e.preventDefault(); setBusy(true); setErr('')
      onSave(d, file).catch((x: Error) => setErr(x.message)).finally(() => setBusy(false))
    }}>
      {start.made_by && <p className="hint">This bill comes from <b>{start.made_by}</b>: its day, amount and category are changed there.</p>}
      {!start.made_by && <div className="seg" role="radiogroup" aria-label="Money out or in">
        <button type="button" role="radio" aria-checked={kind === 'expense'} className={kind === 'expense' ? 'on' : ''} onClick={() => set({ kind: 'expense', category: '', organic: 'unsure' })}>Spent</button>
        <button type="button" role="radio" aria-checked={kind === 'sale'} className={kind === 'sale' ? 'on' : ''} onClick={() => set({ kind: 'sale', category: '', organic: null })}>Sold</button>
      </div>}
      <div className="mf-grid">
        <label>Date<input type="date" required disabled={!!start.made_by} value={d.day ?? ''} onChange={(e) => set({ day: e.target.value })} /></label>
        <label>Amount<span className="amt-cur">
          <input type="number" required min={0} step="0.01" disabled={!!start.made_by} value={d.amount ?? ''} onChange={(e) => set({ amount: e.target.value === '' ? undefined : +e.target.value })} />
          <select aria-label="Currency" value={d.currency ?? m.money.base} disabled={!!start.made_by} onChange={(e) => set({ currency: e.target.value, rate: null })}>
            {[...new Set([m.money.base, d.currency ?? m.money.base, ...m.money.currencies, ...MORE])].map((c) => <option key={c}>{c}</option>)}
          </select></span>
          {(d.currency ?? m.money.base) !== m.money.base && <small>Turned into {m.money.base} at the rate of the bill's day.</small>}</label>
        {(d.currency ?? m.money.base) !== m.money.base && (noRate || !m.money.currencies.includes(d.currency ?? '')) && (
          <label>1 {d.currency} = how many {m.money.base}?<input type="number" min={0} step="any" required={!noRate} value={d.rate ?? ''} onChange={(e) => set({ rate: e.target.value === '' ? null : +e.target.value })} />
            <small>{noRate ? 'No rate is known for this day yet. You can' : 'The bank doesn\'t publish this one, so'} give the rate from the bill or your bank.</small></label>
        )}
        <label>Category<select required disabled={!!start.made_by} value={d.category ?? ''} onChange={(e) => set({ category: e.target.value })}><option value="" disabled>Choose…</option>{m.categories[kind].map((c) => <option key={c}>{c}</option>)}</select></label>
        <label className="wide">What{kind === 'expense' ? ' was bought' : ' was sold'}<input value={d.what ?? ''} placeholder={kind === 'expense' ? 'Neem cake, 2 bags of 50 kg' : 'Dry black pepper'} onChange={(e) => set({ what: e.target.value })} /></label>
        <label>Quantity<input type="number" min={0} step="any" value={d.quantity ?? ''} onChange={(e) => set({ quantity: e.target.value === '' ? null : +e.target.value })} /></label>
        <label>Unit<input value={d.unit ?? ''} placeholder="kg, bags, litres" onChange={(e) => set({ unit: e.target.value })} /></label>
        <label>{kind === 'expense' ? 'Supplier' : 'Buyer'}<input list="money-suppliers" value={d.supplier ?? ''} onChange={(e) => set({ supplier: e.target.value })} /></label>
        <label>Bill number<input value={d.invoice_no ?? ''} onChange={(e) => set({ invoice_no: e.target.value })} /></label>
        {kind === 'expense' && (
          <label>Organic status<select value={d.organic ?? 'unsure'} onChange={(e) => set({ organic: e.target.value as MoneyLine['organic'] })}>
            {Object.entries(ORGANIC).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            {input && <small>A certifier reads every input line: say if the label or supplier says it is organic.</small>}</label>
        )}
        {kind === 'expense' && (
          <label>What was it for<select value={d.task ?? ''} onChange={(e) => set({ task: e.target.value || null })}>
            <option value="">Not said</option>{TASKS.map((x) => <option key={x} value={x}>{x[0].toUpperCase() + x.slice(1)}</option>)}</select>
            <small>Lets Nature's invoice price the work wild helpers do.</small></label>
        )}
        <label>For which block<select value={d.area_uid ?? ''} onChange={(e) => set({ area_uid: e.target.value || null })}><option value="">The whole farm</option>
          {d.area_uid && !places?.areas.some((a) => a.uid === d.area_uid) && <option value={d.area_uid}>{places ? 'A block no longer on the map' : 'Reading the blocks…'}</option>}
          {places?.areas.map((a) => <option key={a.uid} value={a.uid}>{a.name}</option>)}</select><small>So Budget and profit can tell what each block costs and earns.</small></label>
        <label>For which crop<input list="money-crops" value={d.crop ?? ''} placeholder="Not one crop" onChange={(e) => set({ crop: e.target.value || null })} />
          <datalist id="money-crops">{places?.crops.map((c) => <option key={c} value={c} />)}</datalist></label>
        <label className="wide">Notes<input value={d.notes ?? ''} onChange={(e) => set({ notes: e.target.value })} /></label>
        {!start.uid && <label className="wide file">The bill or a photo of it<input type="file" accept="image/*,.pdf,.heic" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>}
      </div>
      <datalist id="money-suppliers">{m.suppliers.map((x) => <option key={x} value={x} />)}</datalist>
      {err && <p className="err">{err}</p>}
      <div className="mf-actions">
        <button type="submit" className="primary" disabled={busy}>{busy ? 'Saving…' : start.uid ? 'Save changes' : 'Add it'}</button>
        <button type="button" className="ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  )
}

function Receipt({ settings, live, r, onDrop }: { settings: Settings; live: boolean; r: MoneyLine['receipts'][number]; onDrop: () => void }) {
  const [url, setUrl] = useState('')
  const [lost, setLost] = useState(false)
  useEffect(() => { if (r.kind === 'photo') mediaUrl(settings, r.name, live).then(setUrl).catch(() => setLost(true)) }, [settings, live, r])
  // shown here, as Papers shows a paper: the app's window opens no new windows
  const [view, setView] = useState('')
  const open = () => mediaUrl(settings, r.name, live).then(setView).catch((e: Error) => said(`Not opened: ${e.message}`))
  return (
    <span className="rcpt">
      {view && <div className="scrim" onClick={() => setView('')}>
        <article className="sheet doc-viewer" onClick={(e) => e.stopPropagation()}>
          <header><b>{r.caption ?? r.name}</b><button className="kind-x" aria-label="Close" onClick={() => setView('')}>×</button></header>
          {r.kind === 'photo' ? <img src={view} alt={r.caption ?? ''} /> : <iframe title={r.caption ?? r.name} src={view} />}
        </article>
      </div>}
      <button type="button" className="rcpt-open" onClick={open} title={r.caption ?? r.name}>
        {url ? <img src={url} alt="" /> : <span className="rcpt-doc" title={lost ? 'This photo could not be loaded' : undefined}>{r.kind !== 'photo' ? 'PDF' : lost ? '⚠' : '…'}</span>}
      </button>
      <button type="button" className="rcpt-x no-print" aria-label="Remove this bill" onClick={onDrop}>×</button>
    </span>
  )
}

function Bars({ m, on, onPick }: { m: Money; on: string; onPick: (month: string) => void }) {
  // Over many years a month each is too thin to read: then a bar a year.
  const byYear = m.by_month.length > 24
  const rows = byYear
    ? [...m.by_month.reduce((g, x) => { const y = x.month.slice(0, 4), o = g.get(y) ?? { month: y, expense: 0, sale: 0 }; o.expense += x.expense; o.sale += x.sale; return g.set(y, o) }, new Map<string, { month: string; expense: number; sale: number }>()).values()]
    : m.by_month
  const max = Math.max(1, ...rows.flatMap((x) => [x.expense, x.sale]))
  return (
    <div className={`mb-months${on ? ' has-on' : ''}`} role="group" aria-label={byYear ? 'Spent and sold, year by year' : 'Spent and sold, month by month'}>
      {rows.map((x) => (
        <button type="button" key={x.month} className={`mb-month${on === x.month ? ' on' : ''}`} aria-pressed={on === x.month} onClick={() => onPick(x.month)}
          aria-label={`${byYear ? x.month : monthName(x.month)}: spent ${inr(x.expense)}, sold ${inr(x.sale)}`} title={`${byYear ? x.month : monthName(x.month)}: spent ${inr(x.expense)}, sold ${inr(x.sale)}`}>
          <div className="mb-pair">
            <span className="out" style={{ height: `${(x.expense / max) * 100}%` }} />
            <span className="in" style={{ height: `${(x.sale / max) * 100}%` }} />
          </div>
          <small>{byYear ? x.month : new Date(x.month + '-01T12:00:00').toLocaleDateString(undefined, { month: 'short' })}</small>
        </button>
      ))}
    </div>
  )
}

/** The card, bar or month clicked: the list below then holds only its lines. One at a time; a second click lets go. */
type Pick = { by: 'spent' | 'sold' | 'need' | 'inputs' | 'questions' | 'group' | 'category' | 'month'; value: string; label: string }
const picked = (p: Pick, l: MoneyLine) => {
  switch (p.by) {
    case 'spent': return l.kind === 'expense'
    case 'sold': return l.kind === 'sale'
    case 'need': return l.input && l.receipts.length === 0
    case 'inputs': return l.input
    case 'questions': return !!l.flag || (l.input && (l.organic ?? 'unsure') === 'unsure')
    case 'group': return l.kind === 'expense' && l.group === p.value
    case 'category': return l.kind === 'expense' && (l.category || 'Other') === p.value
    case 'month': return l.day.startsWith(p.value)   // a year when the bars are years
  }
}

/** The end of the part of the list drawn so far: the next part comes before it is reached (or at a click). */
function MoreLines({ left, more }: { left: number; more: () => void }) {
  const el = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const io = new IntersectionObserver((xs) => { if (xs.some((x) => x.isIntersecting)) more() }, { root: el.current!.closest('.scroll'), rootMargin: '2000px' })
    io.observe(el.current!)
    return () => io.disconnect()
  }, [more, left])
  return <button ref={el} type="button" className="ghost no-print" onClick={more}>Show earlier lines ({left} more)</button>
}

export function MoneyPage({ settings, live }: { settings: Settings; live: boolean }) {
  const [year, setYear] = useState<number | 'all'>(new Date().getFullYear())
  const [pick, setPick] = useState<Pick | null>(null)
  const listEl = useRef<HTMLDivElement>(null)
  const [m, setM] = useState<Money | null>(null)
  const [mFor, setMFor] = useState(year)         // the year `m` is about: another may be picked already
  const want = useRef(year)
  const [err, setErr] = useState('')
  const [form, setForm] = useState<Draft | null>(null)
  const [show, setShow] = useState<'all' | 'expense' | 'sale' | 'inputs' | 'missing'>('all')
  const [saved, setSaved] = useState('')
  const [told, setTold] = useState('')
  // searching looks through every year, whichever one the page shows
  const [q, setQ] = useState('')
  const [every, setEvery] = useState<MoneyLine[] | null>(null)
  const searching = q.trim().length > 0
  const mo = useMoney(settings)
  const attachFor = useRef<string>('')
  const held = useRef<Held | null>(null)
  const fileEl = useRef<HTMLInputElement>(null)
  const from = year === 'all' ? '' : `${year}-01-01`, to = year === 'all' ? '' : `${year}-12-31`
  const when = year === 'all' ? 'in all' : `in ${year}`
  const load = useCallback(() => getMoney(settings, from, to).then((x) => { if (want.current === year) { setM(x); setMFor(year); setErr('') } })
    .catch((e: Error) => { if (want.current === year) setErr(e.message) }), [settings, from, to, year])
  useEffect(() => { want.current = year; if (live) void load() }, [live, load, year])
  useEffect(() => { if (live && searching) getMoney(settings, '', '').then((x) => setEvery(x.lines)).catch((e: Error) => setErr(e.message)) }, [live, searching, settings, m])   // m: again after a change
  const found = useMemo(() => findBills(every ?? [], q), [every, q])
  const shown = useMemo(() => (searching ? found : m?.lines ?? []).filter((l) => (searching || !pick || picked(pick, l)) && (
    show === 'all' ? true : show === 'inputs' ? l.input : show === 'missing' ? l.receipts.length === 0 : l.kind === show)), [m, show, pick, searching, found])
  const months = useMemo(() => {
    const g = new Map<string, MoneyLine[]>()
    for (const l of shown) { const k = l.day.slice(0, 7), ls = g.get(k); if (ls) ls.push(l); else g.set(k, [l]) }
    return [...g.entries()]
  }, [shown])
  // whole months, so each month's own sums stand over all of its lines
  const [lines, setLines] = useState(LINES)
  const listOf = `${year}|${show}|${q}|${pick?.by ?? ''}|${pick?.value ?? ''}`
  const [linesOf, setLinesOf] = useState(listOf)
  if (linesOf !== listOf) { setLinesOf(listOf); setLines(LINES) }      // another list starts at its top; the same one after a save stays as long
  const drawn = useMemo(() => {
    let n = 0, i = 0
    while (i < months.length && n < lines) n += months[i++][1].length
    return { months: months.slice(0, i), left: shown.length - n }
  }, [months, lines, shown])
  const more = useCallback(() => setLines((n) => n + 2 * LINES), [])
  // what Print puts on paper: every line, however much of the list is drawn
  const onPaper = searching || pick || show !== 'all' ? shown : m?.lines ?? []
  const [paperOf, setPaperOf] = useState<MoneyLine[] | null>(null)
  const paper = onPaper.length <= PAPER || paperOf === onPaper
  const makePaper = useRef(() => {})
  useEffect(() => { makePaper.current = () => { if (!paper) flushSync(() => setPaperOf(onPaper)) } })
  useEffect(() => {
    const f = () => makePaper.current()
    window.addEventListener('beforeprint', f)
    return () => window.removeEventListener('beforeprint', f)
  }, [])
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep its money and bills.</p></div>
  if (err && !m) return <div className="page"><p className="err">{err}</p></div>
  if (!m) return <div className="page"><p className="hint">Opening the books…</p></div>
  const t = m.totals, stale = !searching && mFor !== year
  const save = async (d: Draft, file: File | null) => {
    const line = d.uid ? await changeMoney(settings, d.uid, d) : await addMoney(settings, d)
    // the line is in the books whatever happens to its photo: an error here would leave the form open to add it twice
    const lost = file ? await addReceipt(settings, line.uid, file).then(() => '', (e: Error) => e.message) : ''
    setForm(null); await load(); reloadFarmCosts(settings)
    // a bill of another year isn't on this page: say where it went, or it looks lost
    const y = Number(String(d.day).slice(0, 4))
    setTold(year !== 'all' && y !== year ? `Saved. It is dated ${nice(String(d.day))} ${y}, so it is in the books for ${y}.` : '')
    if (lost) void said(`Saved, but the photo of the bill did not go with it: ${lost}\n\nPress Add bill on its line to try again.`)
  }
  const openForm = async (next: Draft) => {
    const h = held.current
    if (form && form.uid === next.uid && (form.uid || form.kind === next.kind)) return      // it is open already
    if (form && h) {
      const answer = await askFirst(`You changed ${form.uid ? 'the bill you were editing' : form.kind === 'sale' ? 'the new sale' : 'the new bill'} and haven’t saved it. Save it before opening this one?`, 'Save it', 'Don’t save')
      if (answer == null) return
      if (answer === 'yes') try { await save(h.d, h.file) } catch (e) { void said(`Not saved: ${(e as Error).message}`); return }
    }
    setForm(next)
  }
  const isOn = (by: Pick['by'], value = '') => pick?.by === by && pick.value === value
  const choose = (by: Pick['by'], label: string, value = '') => {
    if (isOn(by, value)) return setPick(null)
    setPick({ by, value, label }); setShow('all')
    requestAnimationFrame(() => listEl.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
  }
  const tile = (by: Pick['by'], label: string) => ({ type: 'button' as const, 'aria-pressed': isOn(by), onClick: () => choose(by, label) })
  const on = (by: Pick['by']) => (isOn(by) ? ' on' : '')
  const sums = (['expense', 'sale'] as const).map((k) => [k, shown.filter((l) => l.kind === k)] as const).filter(([, ls]) => ls.length > 0)
    .map(([k, ls]) => <span key={k}> · <b>{inr(ls.reduce((n, l) => n + (l.amount_base ?? 0), 0))}</b> {k === 'expense' ? 'spent' : 'sold'}</span>)
  const noRate = shown.some((l) => l.amount_base == null) && ' (bills with no exchange rate yet are not counted)'
  // what Print puts on paper: the year's books, or only the bills searched or picked out
  const part = searching ? `“${q.trim()}”` : pick ? pick.label : show !== 'all' ? { expense: 'spent', sale: 'sold', inputs: 'inputs for the certifier', missing: 'missing a bill' }[show] : ''
  const allProved = t.inputs_with_receipt === t.inputs
  const catMax = Math.max(1, ...m.by_category.map((c) => c.amount))
  return (
    <div className={`page money${stale ? ' reading' : ''}`}>
      <div className="fp-head certs-head no-print">
        <div>
          <p className="eyebrow">Money and bills</p>
          <h1 className="serif">{stale ? (err || `Opening the books ${year === 'all' ? 'for every year' : `for ${year}`}…`) : t.lines ? `${inr(t.spent)} spent, ${inr(t.sold)} sold ${when}` : year === 'all' ? 'The books' : `The books for ${year}`}</h1>
          <p className="hint">What the farm bought and sold, with the bills. Organic certifiers ask for every input bought and every sale, so each one is kept here with its proof. Totals are in {mo.shownIn}.</p>
        </div>
        <div className="row no-print">
          <label className="year-pick">Show <select value={String(year)} onChange={(e) => { setYear(e.target.value === 'all' ? 'all' : Number(e.target.value)); setPick(null) }}>
            <option value="all">All time</option>
            {[...new Set([new Date().getFullYear(), ...(m.years ?? []), ...(year === 'all' ? [] : [year])])].sort((a, b) => b - a).map((y) => <option key={y} value={y}>{y}</option>)}
          </select></label>
          <button className="primary" onClick={() => void openForm(blank('expense', m.money.base))}>Add a bill</button>
          <button className="ghost" onClick={() => saveMoneyCsv(settings, from, to).then((r) => setSaved(r.saved)).catch((e: Error) => setErr(e.message))}>Save as spreadsheet</button>
          <button className="ghost" onClick={() => { makePaper.current(); printPage() }}>Print</button>
        </div>
      </div>
      {(t.no_rate > 0 || m.money.credit) && <p className="hint no-print">{t.no_rate > 0 ? `${t.no_rate} bill${t.no_rate === 1 ? ' is' : 's are'} not in the totals yet: no exchange rate for ${t.no_rate === 1 ? 'its' : 'their'} day (give one by editing the bill). ` : ''}{m.money.base !== mo.shownIn ? `Kept in ${m.money.base}, shown in ${mo.shownIn} at the rate of ${m.money.rate_day}. ` : ''}{m.money.credit ?? ''}</p>}
      {told && <p className="money-found no-print" role="status">{told} <button type="button" className="ghost small" onClick={() => setTold('')}>Close</button></p>}
      {saved && <p className="hint no-print">Saved: <code>{saved}</code></p>}
      {err && <p className="err">{err}</p>}

      <input type="search" className="money-search no-print" value={q} onChange={(e) => { if (!q) setShow('all'); setQ(e.target.value) }} onKeyDown={(e) => { if (e.key === 'Escape') setQ('') }}
        placeholder="Search every year: a shop, what was bought, a bill number, an amount" aria-label="Search money and bills" />
      {searching && every && <p className="money-found no-print" role="status">{shown.length === 0 ? `No bill matches “${q.trim()}”.` : <>
        <b>{shown.length} {shown.length === 1 ? 'line' : 'lines'}</b>{sums}{noRate}</>}</p>}

      {!searching && <><section className="money-top no-print">
        <button {...tile('spent', 'Spent')} className={`fcard mt-tile out${on('spent')}`}><span className="eyebrow">Spent</span><b>{inr(t.spent)}</b><small>{m.by_category[0] ? `most on ${m.by_category[0].category.toLowerCase()}` : 'nothing yet'}</small></button>
        <button {...tile('sold', 'Sold')} className={`fcard mt-tile in${on('sold')}`}><span className="eyebrow">Sold</span><b>{inr(t.sold)}</b><small>{t.net >= 0 ? `${inr(t.net)} more than spent` : `${inr(-t.net)} less than spent`}</small></button>
        <button {...(allProved ? tile('inputs', 'Inputs') : tile('need', 'Inputs that still need a bill'))} className={`fcard mt-tile ring${on('need')}${on('inputs')}`}><Ring done={t.inputs_with_receipt} total={t.inputs} /><div><span className="eyebrow">Inputs with a bill</span>
          <small>{t.inputs ? (t.inputs_with_receipt === t.inputs ? 'Every input has its proof.' : `${t.inputs - t.inputs_with_receipt} still need a bill or photo.`) : 'Add the seed, manure and sprays you buy.'}</small></div></button>
        <button {...tile('questions', 'Questions to check')} className={`fcard mt-tile ${t.flags ? 'warn' : 'ok'}${on('questions')}`}><span className="eyebrow">Questions</span><b>{t.flags + t.inputs_unsure}</b>
          <small>{t.flags ? `${t.flags} bill${t.flags === 1 ? '' : 's'} name something organic standards don't allow` : t.inputs_unsure ? `${t.inputs_unsure} input${t.inputs_unsure === 1 ? '' : 's'}: organic or not?` : 'Nothing to check.'}</small></button>
      </section>

      {t.lines > 0 && m.groups && (
        <section className="money-split no-print">
          {m.groups.map((g) => (
            <button key={g.key} className={`fcard ms-tile ms-${g.key}${isOn('group', g.key) ? ' on' : ''}`} onClick={() => choose('group', g.label, g.key)} aria-pressed={isOn('group', g.key)}>
              <span className="eyebrow">{g.label}</span><b>{inr(g.spent)}</b>
              <small>{t.spent ? `${g.spent > 0 && (100 * g.spent) / t.spent < 1 ? 'under 1' : Math.round((100 * g.spent) / t.spent)}% of spending · ${g.lines} bill${g.lines === 1 ? '' : 's'}` : 'nothing'}</small>
              {g.key === 'running' && <small className={m.farming.net >= 0 ? 'up' : 'down'}>Farming {m.farming.net >= 0 ? 'profit' : 'loss'}: {inr(Math.abs(m.farming.net))} <span className="hint">(sold {inr(m.farming.sold)} − running costs)</span></small>}
            </button>
          ))}
          <p className="hint ms-how">{m.farming.how} Click any box, month or kind of cost to see only its bills.</p>
        </section>
      )}

      {m.by_month.length > 0 && (
        <section className="frow two-col no-print">
          <div className="fcard"><div className="cardhead"><h2 className="serif">{m.by_month.length > 24 ? 'Year by year' : 'Month by month'}</h2><span className="legend"><i className="out" /> spent <i className="in" /> sold</span></div><Bars m={m} on={pick?.by === 'month' ? pick.value : ''} onPick={(x) => choose('month', x.length === 4 ? x : monthName(x), x)} /></div>
          <div className="fcard"><div className="cardhead"><h2 className="serif">Where the money went</h2></div>
            <ul className={`mb-cats picks${pick?.by === 'category' ? ' has-on' : ''}`}>{m.by_category.map((c) => <li key={c.category} className={isOn('category', c.category) ? 'on' : ''}><button type="button" aria-pressed={isOn('category', c.category)} onClick={() => choose('category', c.category, c.category)}><span>{c.category}</span><span className="bar"><span style={{ width: `${(c.amount / catMax) * 100}%` }} /></span><b>{inr(c.amount)}</b></button></li>)}</ul></div>
        </section>
      )}

      <details className="no-print facts-fold">
        <summary>Farm facts for Nature's invoice: acres, sprays, crop, and the costs your bills give</summary>
        <FarmFactsCard settings={settings} />
      </details></>}

      {form && <LineForm key={form.uid ?? `new-${form.kind}`} m={m} start={form} onSave={save} onCancel={() => setForm(null)} settings={settings} held={held} />}

      <div ref={listEl} className="money-list-top" />
      {pick && !searching && <p className="money-found picked no-print" role="status"><b>{pick.label}</b> · {shown.length} {shown.length === 1 ? 'line' : 'lines'}{sums}{noRate}
        <button type="button" className="ghost small no-print" onClick={() => setPick(null)}>Show everything</button></p>}
      <div className="row no-print money-filter">
        <div className="seg" role="radiogroup" aria-label="Show">
          {([['all', 'Everything'], ['expense', 'Spent'], ['sale', 'Sold'], ['inputs', 'Inputs for the certifier'], ['missing', 'Missing a bill']] as const).map(([k, l]) =>
            <button key={k} role="radio" aria-checked={show === k} className={show === k ? 'on' : ''} onClick={() => setShow(k)}>{l}</button>)}
        </div>
        <button className="ghost" onClick={() => void openForm(blank('sale', m.money.base))}>Add a sale</button>
      </div>
      <input ref={fileEl} type="file" hidden accept="image/*,.pdf,.heic" onChange={(e) => {
        const f = e.target.files?.[0]; e.target.value = ''
        if (f && attachFor.current) addReceipt(settings, attachFor.current, f).then(load).catch((x: Error) => setErr(x.message))
      }} />

      {shown.length === 0 && !searching && !pick && <section className="fcard empty-state no-print"><p className="serif">No lines here yet.</p><p className="hint">Add a bill each time you buy seed, manure or sprays, and each time you sell produce. A photo of the bill is enough.</p></section>}
      {drawn.months.map(([month, ls]) => (
        <section key={month} className="fcard money-month no-print" style={{ containIntrinsicHeight: `auto ${64 + ls.length * ROW_PX}px` }}>
          <div className="cardhead"><h2 className="serif">{monthName(month)}</h2>
            <span className="hint">{inr(ls.filter((l) => l.kind === 'expense').reduce((n, l) => n + (l.amount_base ?? 0), 0))} spent · {inr(ls.filter((l) => l.kind === 'sale').reduce((n, l) => n + (l.amount_base ?? 0), 0))} sold</span></div>
          <ul className="money-lines">
            {ls.map((l) => (
              <li key={l.uid} className={`ml ${l.kind} ${l.flag ? 'flagged' : ''}`}>
                <span className="ml-day">{nice(l.day)}</span>
                <div className="ml-main">
                  <b>{l.what || l.category}</b>
                  <span className="hint">{[l.category, l.quantity != null ? `${l.quantity} ${l.unit ?? ''}`.trim() : null, l.supplier, l.invoice_no ? `bill ${l.invoice_no}` : null].filter(Boolean).join(' · ')}</span>
                  <span className="ml-tags">
                    {l.input && <span className="tag input">Input</span>}
                    {l.organic && <span className={`tag org-${l.organic}`}>{ORGANIC[l.organic]}</span>}
                    {l.flag && <span className="tag warn" title="Organic standards don't allow this. If the bill is right, talk to your group or certifier.">“{l.flag.word}”: {l.flag.what}?</span>}
                  </span>
                </div>
                <div className="ml-rcpts">
                  {l.receipts.map((r) => <Receipt key={r.uid} settings={settings} live={live} r={r} onDrop={async () => { if (await ask('Remove this bill? It stays in the farm file, marked removed.')) dropReceipt(settings, r.uid).then(load).catch((e: Error) => said(`Not removed: ${e.message}`)) }} />)}
                  <button type="button" className={`rcpt-add no-print ${l.receipts.length ? '' : 'need'}`} onClick={() => { attachFor.current = l.uid; fileEl.current?.click() }}>{l.receipts.length ? '+' : 'Add bill'}</button>
                </div>
                <span className={`ml-amt ${l.kind}`}>{l.kind === 'sale' ? '+' : '−'}{plainMoney(l.amount, l.currency, true)}
                  {l.currency !== mo.shownIn && <small>{l.amount_base == null ? 'rate not known yet' : `= ${inr(l.amount_base)}`}</small>}</span>
                <span className="ml-act no-print">
                  <button className="ghost small" onClick={() => void openForm({ ...l })}>Edit</button>
                  {!l.made_by && <button className="ghost small" onClick={async () => { if (await ask(`Delete "${l.what || l.category}"? It stays in the farm file, marked deleted.`)) dropMoney(settings, l.uid).then(load).then(() => reloadFarmCosts(settings)).catch((e: Error) => said(`Not deleted: ${e.message}`)) }}>Delete</button>}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {drawn.left > 0 && <MoreLines left={drawn.left} more={more} />}

      {paper && <article className="report cert-sheet print-only">
        <header className="r-head"><p className="eyebrow">Farm records</p><h1 className="serif">{part ? `Bills: ${part}` : 'Inputs bought and produce sold'}, {searching || year === 'all' ? 'all years' : year}</h1>
          <p>Printed {new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}. Bills are kept with the farm's records.</p></header>
        {(['expense', 'sale'] as const).map((k) => (
          <section key={k}>
            <h2>{k === 'expense' ? 'Bought' : 'Sold'}</h2>
            <table><thead><tr><th>Date</th><th>What</th><th>Quantity</th><th>{k === 'expense' ? 'Supplier' : 'Buyer'}</th><th>Bill no.</th>{k === 'expense' && <th>Organic status</th>}<th>Amount</th><th>Bill kept</th></tr></thead>
              <tbody>{[...onPaper].reverse().filter((l) => l.kind === k).map((l) => (
                <tr key={l.uid}><td>{l.day}</td><td>{l.what || l.category}{l.flag ? ` (check: ${l.flag.word})` : ''}</td><td>{l.quantity != null ? `${l.quantity} ${l.unit ?? ''}` : ''}</td><td>{l.supplier}</td><td>{l.invoice_no}</td>
                  {k === 'expense' && <td>{l.organic ? ORGANIC[l.organic] : ''}</td>}<td>{plainMoney(l.amount, l.currency, true)}{l.currency !== m.money.base && l.amount_base != null ? ` (${plainMoney(l.amount_base, m.money.base)})` : ''}</td><td>{l.receipts.length ? 'yes' : 'no'}</td></tr>))}</tbody></table>
          </section>
        ))}
      </article>}
    </div>
  )
}
