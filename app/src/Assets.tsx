// Machines and buildings: everything the farm owns that lasts (land, the house, the fence, pumps, the solar system,
// tools), with what was paid, the bill, the serial number and the warranty. What was paid goes into the books by
// itself; what it is worth now is worked out from its working life.
import { useState } from 'react'
import { addMoney, addReceipt, changeBook, type BookRow, type Settings } from './farm'
import { inr, useMoney } from './lib/money'
import { cap, DocChips, niceDay, noPhoto, num, RecordForm, removeRecord, Tile, usePlaces, useWork, type Field } from './Register'
import { localDay } from './lib/day'
import { ask } from './lib/ask'

type Asset = BookRow & { name: string; kind: string; status: string; cost?: number; warranty: 'ok' | 'ending' | 'ended' | null; worth_now?: number
  per_year?: number; age_years?: number; sqft?: number | null; worth_how?: string; gain?: number; rates?: Rates; costs_since: number; docs: { uid: string; title: string }[]
  costs_to_buy: { day: string; what: string; amount: number; supplier?: string }[]; total_cost: number; timeline: { day: string; what: string; amount?: number; kind?: string; docs: { uid: string; title: string }[] }[]
  taxes: { paid: { uid: string; day: string; year: string; kind: string; amount: number; what: string; date_unsure: boolean; receipts: { uid: string; title: string }[] }[]
    kinds: { kind: string; label: string; this_year: string; paid_this_year: boolean; missing: string[]; total: number }[] } }
type Assets = { assets: Asset[]; kinds: string[]; totals: { count: number; retired: number; paid: number; costs_to_buy: number; taxes: number; taxes_due: { asset: string; label: string; year: string }[]; paid_active: number; worth_now: number; per_year: number; warranty_ending: string[] }; how: string }

const GROUPS: [string, string, string[]][] = [
  ['land', '🏞️ Land and buildings', ['land', 'house', 'building', 'fence']],
  ['energy', '☀️ Solar and power', ['solar panels', 'inverter', 'battery', 'water heater']],
  ['water', '💧 Pumps and irrigation', ['pump', 'irrigation']],
  ['tools', '🛠️ Machines, tools and sensors', ['machine', 'tool', 'vehicle', 'sensor', 'other']],
]
const TAX: Record<string, string> = { house: 'House tax', land: 'Land tax' }
/** This tax year as receipts write it: house tax April to March ("2026-27"), land revenue by fasli year (July to June). */
function thisTaxYear(kind: string, d = new Date()): string {
  const y = d.getFullYear(), m = d.getMonth() + 1
  if (kind === 'land') return String((m >= 7 ? y : y - 1) - 590)
  const a = m >= 4 ? y : y - 1
  return `${a}-${String((a + 1) % 100).padStart(2, '0')}`
}

/** Tax paid on a house or a plot: one line per tax year, with its receipt. */
type RatePoint = { day: string; rate: number; bought: boolean; change_pct?: number | null; yearly_pct?: number | null }
type Rates = { points: RatePoint[]; overall_yearly_pct: number | null; how: string }
const pct = (v: number | null | undefined) => (v == null ? '' : `${v > 0 ? '+' : ''}${v.toLocaleString(undefined, { maximumFractionDigits: 1 })}%`)

/** The land's rate per sq ft over time: a line through every rate kept, what it was bought at first, with the growth a
 * year between each pair; a rate for any day can be added (older ones are kept) or removed. */
function LandRates({ settings, x, onChange }: { settings: Settings; x: Asset; onChange: () => void }) {
  const [day, setDay] = useState(localDay())
  const [rate, setRate] = useState('')
  const [err, setErr] = useState('')
  const pts = x.rates?.points ?? []
  // The farm's own currency (Settings › Money), not always rupees; rates are still kept a square foot.
  const sym = useMoney(settings).sym
  if (x.kind !== 'land') return null
  const typed = ((x.attrs as { rates?: { day: string; rate: number }[] } | undefined)?.rates) ?? []
  const save = (body: Record<string, unknown>) => changeBook(settings, 'assets', x.uid, { attrs: body }).then(() => { setRate(''); setErr(''); onChange() }).catch((e: Error) => setErr(e.message))
  const W = 520, H = 150, P = 34
  const t = (d: string) => new Date(d + 'T12:00:00').getTime()
  const t0 = pts.length ? t(pts[0].day) : 0, t1 = pts.length ? t(pts[pts.length - 1].day) : 1
  const max = Math.max(1, ...pts.map((p) => p.rate)) * 1.1
  const X = (d: string) => P + ((W - 2 * P) * (t(d) - t0)) / Math.max(1, t1 - t0)
  const sameYear = pts.length > 1 && pts[0].day.slice(0, 4) === pts[pts.length - 1].day.slice(0, 4)
  const tick = (d: string) => (sameYear ? new Date(d + 'T12:00:00').toLocaleDateString(undefined, { month: 'short', year: '2-digit' }) : d.slice(0, 4))
  const Y = (r: number) => H - 22 - ((H - 40) * r) / max
  return (
    <div className="land-rates">
      <div className="lr-head"><b>Land rate over time</b>{x.rates?.overall_yearly_pct != null && <span className="tag">{pct(x.rates.overall_yearly_pct)} a year since {niceDay(pts[0].day)}</span>}</div>
      {pts.length > 1 && (
        <svg viewBox={`0 0 ${W} ${H}`} className="lr-chart" role="img" aria-label="Rate per square foot over time">
          {[0, 0.5, 1].map((f) => <g key={f}><line x1={P} x2={W - P} y1={Y(max * f / 1.1)} y2={Y(max * f / 1.1)} className="grid" /><text x={P - 4} y={Y(max * f / 1.1) + 4} textAnchor="end">{sym}{Math.round(max * f / 1.1)}</text></g>)}
          <polyline points={pts.map((p) => `${X(p.day)},${Y(p.rate)}`).join(' ')} className="line" />
          {pts.map((p, i) => <g key={i}><circle cx={X(p.day)} cy={Y(p.rate)} r={4} className={p.bought ? 'bought' : 'dot'} />
            <text x={X(p.day)} y={H - 6} textAnchor={i === 0 ? 'start' : i === pts.length - 1 ? 'end' : 'middle'}>{tick(p.day)}</text>
            {i > 0 && p.yearly_pct != null && <text x={(X(p.day) + X(pts[i - 1].day)) / 2} y={(Y(p.rate) + Y(pts[i - 1].rate)) / 2 - 8} textAnchor="middle" className="g">{pct(p.yearly_pct)}/yr</text>}</g>)}
        </svg>
      )}
      {pts.length > 0 && <table className="lr-table"><thead><tr><th>Date</th><th className="n">{sym} a sq ft</th><th className="n">Change</th><th className="n">Per year</th><th /></tr></thead>
        <tbody>{pts.map((p, i) => <tr key={i}><td>{niceDay(p.day)}{p.bought ? <span className="hint"> · bought (all paid ÷ area)</span> : ''}</td>
          <td className="n"><b>{p.rate.toLocaleString(undefined, { maximumFractionDigits: 2 })}</b></td><td className="n">{pct(p.change_pct)}</td><td className="n">{pct(p.yearly_pct)}</td>
          <td className="no-print">{!p.bought && <button className="ghost small" onClick={async () => { if (await ask(`Remove the rate of ${niceDay(p.day)}?`, 'Remove')) void save({ rates: typed.filter((r) => r.day !== p.day), rate_sqft: null, rate_on: null }) }}>Remove</button>}</td></tr>)}</tbody></table>}
      <div className="row lr-add no-print">
        <label>Rate on <input type="date" value={day} onChange={(e) => setDay(e.target.value)} /></label>
        <label>{sym} a sq ft <input type="number" step="any" min="0" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="220" /></label>
        <button className="ghost small" disabled={!rate || !x.sqft} onClick={() => void save({ rate_sqft: Number(rate), rate_on: day })}>Add this rate</button>
        {!x.sqft && <span className="hint">Give the land's area first (Edit).</span>}
      </div>
      {err && <p className="err">{err}</p>}
      <p className="hint">Each rate is kept with its date; the latest gives today's worth. {x.rates?.how}</p>
    </div>
  )
}

function Taxes({ settings, x, onChange }: { settings: Settings; x: Asset; onChange: () => void }) {
  const [form, setForm] = useState<{ kind: string; year: string; day: string; amount: string; file: File | null } | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const kindFor = x.kind === 'land' ? 'land' : 'house'
  const save = async () => {
    if (!form || busy) return
    setBusy(true); setErr('')
    try {
      const line = await addMoney(settings, { day: form.day, kind: 'expense', amount: Number(form.amount), category: 'Taxes',
        what: `${TAX[form.kind]} ${form.kind === 'land' ? 'fasli ' : ''}${form.year} (${x.name})`,
        attrs: { tax_of: x.uid, tax_year: form.year, tax_kind: form.kind } } as never)
      if (form.file) await addReceipt(settings, line.uid, form.file).catch(noPhoto)
      setForm(null); onChange()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const t = x.taxes
  if (!['land', 'house'].includes(x.kind) && !t.paid.length) return null
  return (
    <div className="as-taxes">
      {t.kinds.map((k) => (
        <p key={k.kind} className="tax-head">
          <b>🧾 {k.label}</b> · {inr(k.total)} paid so far ·{' '}
          {k.paid_this_year ? <span className="tag w-ok">{k.this_year} paid</span> : <span className="tag w-ending">{k.this_year} not paid yet</span>}
          {k.missing.length > 0 && <span className="tag warn">no receipt for {k.missing.join(', ')}</span>}
        </p>
      ))}
      {t.paid.length > 0 && <ul className="tax-lines">{t.paid.map((p) => (
        <li key={p.uid}><span><b>{p.kind === 'land' ? `Fasli ${p.year}` : p.year}</b> · {inr(p.amount)} · paid {p.date_unsure ? `around ${niceDay(p.day)}` : niceDay(p.day)}</span>
          {p.receipts.length > 0 && <DocChips settings={settings} docs={p.receipts} />}</li>))}</ul>}
      {form ? (
        <div className="tax-form no-print">
          <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value, year: thisTaxYear(e.target.value) })}>
            <option value="house">House tax</option><option value="land">Land tax</option></select>
          <label>{form.kind === 'land' ? 'Fasli year' : 'Tax year'}<input value={form.year} onChange={(e) => setForm({ ...form, year: e.target.value })} /></label>
          <label>Paid on<input type="date" value={form.day} onChange={(e) => setForm({ ...form, day: e.target.value })} /></label>
          <label>Amount<input type="number" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></label>
          <label>Receipt<input type="file" accept="image/*,application/pdf" onChange={(e) => setForm({ ...form, file: e.target.files?.[0] ?? null })} /></label>
          <button className="primary small" disabled={busy || !form.amount || !form.year || !form.day} onClick={save}>{busy ? 'Saving…' : 'Save'}</button>
          <button className="ghost small" onClick={() => setForm(null)}>Cancel</button>
          {err && <span className="err">{err}</span>}
        </div>
      ) : <button className="ghost small no-print" onClick={() => setForm({ kind: kindFor, year: thisTaxYear(kindFor), day: localDay(), amount: '', file: null })}>Record tax paid</button>}
    </div>
  )
}

const STATUS: Record<string, string> = { active: 'In use', retired: 'Retired', broken: 'Broken', sold: 'Sold' }

export function AssetsPage({ settings, live }: { settings: Settings; live: boolean }) {
  const { data: a, err, load } = useWork<Assets>(settings, 'assets')
  const places = usePlaces(settings)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  const [showRetired, setShowRetired] = useState(true)
  const sym = useMoney(settings).sym
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to see its machines and buildings.</p></div>
  if (!a) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const t = a.totals
  const fields: Field[] = [
    { key: 'name', label: 'Name', required: true, wide: true, placeholder: 'Borewell pump, 3 HP' },
    { key: 'kind', label: 'Kind', type: 'select', required: true, choices: a.kinds.map((k) => [k, cap(k)]) },
    { key: 'status', label: 'State', type: 'select', required: true, choices: Object.entries(STATUS) },
    { key: 'make', label: 'Make' }, { key: 'model', label: 'Model' }, { key: 'serial', label: 'Serial number(s)' },
    { key: 'bought_on', label: 'Bought on', type: 'date' }, { key: 'installed_on', label: 'Installed or in use from', type: 'date' },
    { key: 'cost', label: 'What was paid', type: 'number', hint: 'Goes into Money and bills on the day it was bought.' },
    { key: 'supplier', label: 'Bought from' }, { key: 'invoice_no', label: 'Bill number' },
    { key: 'warranty_until', label: 'Warranty until', type: 'date' }, { key: 'warranty_ref', label: 'Warranty registration' },
    { key: 'life_years', label: 'Working life (years)', type: 'number', hint: 'For what it is worth now and what it costs a year.' },
    { key: 'retired_on', label: 'Retired on', type: 'date' },
    { key: 'acres', label: 'Land: area (acres)', type: 'number', attr: true },
    { key: 'rate_sqft', label: `Land: today's rate (${sym} a sq ft)`, type: 'number', attr: true, hint: 'What land here sells for now. Its worth = area × rate.' },
    { key: 'rate_on', label: 'Land: rate as of', type: 'date', attr: true, hint: 'A new date adds to the rate history; older rates are kept.' },
    { key: 'hp', label: 'Pump power (HP)', type: 'number', attr: true }, { key: 'kwp', label: 'Solar size (kWp, all panels)', type: 'number', attr: true },
    { key: 'kwh', label: 'Battery size (kWh each)', type: 'number', attr: true }, { key: 'units', label: 'How many', type: 'number', attr: true },
    { key: 'area_uid', label: 'Where on the farm', type: 'area' },
    { key: 'no_books', label: 'Already paid inside another bill (don\'t add to the books)', type: 'bool', attr: true },
    { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const shown = a.assets.filter((x) => showRetired || x.status === 'active')
  const ended = a.assets.filter((x) => x.status === 'active' && x.warranty === 'ended').length
  return (
    <div className="page assets">
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Machines and buildings</p><h1 className="serif">What the farm owns, and the papers for it.</h1></div>
        <div className="row no-print">
          <button className="primary" onClick={() => setForm({ kind: 'pump', status: 'active' })}>Add something</button>
          <label className="check"><input type="checkbox" checked={showRetired} onChange={(e) => setShowRetired(e.target.checked)} /> Show retired</label>
        </div>
      </div>
      <section className="money-top">
        <Tile label="Paid for all of it" value={inr(t.paid)} sub={`${t.count} in use, ${t.retired} retired${t.costs_to_buy ? `; ${inr(t.costs_to_buy)} of it on top of the prices: stamp duty, fees, maintenance charges` : ''}`} />
        <Tile label="Worth now" value={inr(t.worth_now)} sub="land at today's rate (or what was paid), the rest less wear" tone="in" />
        <Tile label="Costs a year" value={inr(t.per_year)} sub="its share of each year of working life" tone="out" />
        <Tile label="Warranties" value={t.warranty_ending.length ? `${t.warranty_ending.length} ending` : 'None ending'}
          sub={t.warranty_ending.length ? t.warranty_ending.join(', ') : ended ? `${ended} already over` : 'in the next three months'} tone={t.warranty_ending.length ? 'warn' : 'ok'} />
        <Tile label="Taxes" value={t.taxes_due.length ? `${t.taxes_due.length} to pay` : 'All paid'}
          sub={t.taxes_due.length ? t.taxes_due.map((d) => `${d.label.split(' (')[0]} ${d.year}, ${d.asset}`).join('; ') : `${inr(t.taxes)} paid so far`} tone={t.taxes_due.length ? 'warn' : 'ok'} />
      </section>
      {form && <RecordForm settings={settings} kind="assets" fields={fields} places={places} start={form} title={form.uid ? `Change ${String(form.name)}` : 'Something the farm owns'}
        onDone={() => { setForm(null); load() }} onCancel={() => setForm(null)} />}
      {GROUPS.map(([key, title, kinds]) => {
        const xs = shown.filter((x) => kinds.includes(x.kind))
        if (!xs.length) return null
        return (
          <section key={key} className="fcard asset-group">
            <div className="cardhead"><h2 className="serif">{title}</h2><span className="hint">{inr(xs.reduce((n, x) => n + (x.total_cost ?? x.cost ?? 0), 0))} paid</span></div>
            <ul className="asset-list">
              {xs.map((x) => (
                <li key={x.uid} className={`asset ${x.status}`}>
                  <div className="as-main">
                    <b>{x.name}</b>
                    <span className="hint">{[x.make, x.model].filter(Boolean).join(' · ')}{x.serial ? ` · serial ${x.serial}` : ''}</span>
                    <span className="hint">{[x.bought_on ? `bought ${niceDay(x.bought_on)}` : x.installed_on ? `from ${niceDay(x.installed_on)}` : null,
                      x.supplier ? `from ${x.supplier}` : null, x.invoice_no ? `bill ${x.invoice_no}` : null].filter(Boolean).join(' · ')}</span>
                    <span className="ml-tags">
                      {x.status !== 'active' && <span className="tag">{STATUS[x.status]}{x.retired_on ? ` ${niceDay(x.retired_on)}` : ''}</span>}
                      {x.warranty && <span className={`tag w-${x.warranty}`}>{x.warranty === 'ended' ? 'Warranty over' : x.warranty === 'ending' ? 'Warranty ending' : 'Under warranty'} {niceDay(x.warranty_until)}</span>}
                      {x.warranty_ref ? <span className="tag">{String(x.warranty_ref)}</span> : null}
                      {(x.attrs as { no_books?: boolean } | undefined)?.no_books && <span className="tag">Paid inside another bill</span>}
                      {x.costs_since > 0 && <span className="tag">{inr(x.costs_since)} on repairs and parts since</span>}
                    </span>
                    {x.timeline.length > 0 && <ol className="as-timeline">{x.timeline.map((e, i) => <li key={i} className={e.kind ? `tl-${e.kind}` : ''}>
                      <span>{e.kind === 'patta' ? '📜 ' : ''}<b>{e.day ? niceDay(e.day) : 'Date to find'}</b> {e.what}{e.amount && !e.what.includes('₹') ? `: ${inr(e.amount)}` : ''}</span>
                      {e.docs.length > 0 && <DocChips settings={settings} docs={e.docs} />}</li>)}</ol>}
                    {x.costs_to_buy.length > 0 && <ul className="as-extra">{x.costs_to_buy.map((c, i) => <li key={i}>{c.what}: <b>{inr(c.amount)}</b> <span className="hint">{niceDay(c.day)}</span></li>)}</ul>}
                    {x.notes ? <p className="as-notes">{String(x.notes)}</p> : null}
                    <LandRates settings={settings} x={x} onChange={load} />
                    <Taxes settings={settings} x={x} onChange={load} />
                    <DocChips settings={settings} docs={x.docs} />
                  </div>
                  <div className="as-money">
                    {x.cost != null && <b>{inr(x.total_cost)}</b>}
                    {x.total_cost !== (x.cost ?? 0) && <small>{inr(x.cost ?? 0)} + {inr(x.total_cost - (x.cost ?? 0))} to buy it</small>}
                    {x.worth_now != null && x.status === 'active' && x.kind !== 'land' && <small>worth {inr(x.worth_now)} now{x.age_years != null ? ` · ${num(x.age_years)} yrs old` : ''}</small>}
                    {x.per_year != null && <small>{inr(x.per_year)} a year</small>}
                    {x.worth_how && <small className="land-worth">worth <b>{inr(x.worth_now ?? 0)}</b> today<br />{x.worth_how}
                      {x.gain != null && <><br /><span className={x.gain >= 0 ? 'up' : 'down'}>{x.gain >= 0 ? '+' : '−'}{inr(Math.abs(x.gain))} on what it cost</span></>}</small>}
                    {x.kind === 'land' && !x.worth_how && <button className="ghost small no-print" onClick={() => setForm({ ...x })}>Add today's rate</button>}
                  </div>
                  <span className="ml-act no-print">
                    <button className="ghost small" onClick={() => setForm({ ...x })}>Edit</button>
                    {x.status === 'active' && x.kind !== 'land' && <button className="ghost small" onClick={() => setForm({ ...x, status: 'retired', retired_on: localDay() })}>Retire</button>}
                    <button className="ghost small" onClick={() => removeRecord(settings, 'assets', x.uid, `"${x.name}"`, load)}>Delete</button>
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )
      })}
      <p className="hint">{a.how}</p>
    </div>
  )
}
