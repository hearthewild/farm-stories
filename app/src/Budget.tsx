// Budget and profit: a season's plan by category against what the books say, and what each block and crop cost and
// earned (direct costs, labour, and a share of the farm's shared costs and machines).
import { useState } from 'react'
import type { Settings } from './farm'
import { inr } from './lib/money'
import { niceDay, num, RecordForm, removeRecord, Tile, usePlaces, useWork, YearPick, type Field } from './Register'

type BRow = { category: string; planned: number; actual: number; left: number; used_pct: number | null; pace: number; state: 'none' | 'ok' | 'pace' | 'over' }
type Budget = { budgets: { uid: string; name: string; first: string; last: string }[]; categories: { expense: string[]; sale: string[] }
  budget: null | { uid: string; name: string; first: string; last: string; spend: Record<string, number>; earn: Record<string, number>; notes?: string
    spend_rows: BRow[]; earn_rows: BRow[]; gone_pct: number; over: string[]; pace: string[]; how: string
    totals: { planned_spend: number; spent: number; planned_earn: number; earned: number; planned_net: number; net: number } } }
type PRow = { name: string; income: number; direct: number; labour: number; shared: number; cost: number; profit: number; kg: number; cost_per_kg: number | null; ha?: number | null; profit_per_ha?: number | null }
type Profit = { blocks: PRow[]; crops: PRow[]; shared: number; depreciation: number; capital: number; spread: boolean; level: string | null; how: string }

const season = () => { const d = new Date(); const y = d.getMonth() >= 5 ? d.getFullYear() : d.getFullYear() - 1; return { first: `${y}-06-01`, last: `${y + 1}-05-31`, name: `Season ${y}–${String(y + 1).slice(2)}` } }

function Lines({ rows, kind }: { rows: BRow[]; kind: 'spend' | 'earn' }) {
  return (
    <ul className="budget-rows">{rows.map((r) => (
      <li key={r.category} className={`br-${r.state}`}>
        <span>{r.category}</span>
        <span className="bar two"><span className="plan" style={{ width: '100%' }} /><span className="act" style={{ width: `${Math.min(100, r.planned ? r.actual / r.planned * 100 : r.actual ? 100 : 0)}%` }} /></span>
        <b>{inr(r.actual)}</b><small>{r.planned ? `of ${inr(r.planned)}${r.used_pct != null ? ` · ${r.used_pct}%` : ''}` : 'not planned'}
          {kind === 'spend' && r.state === 'pace' ? ' · going over at this pace' : ''}{r.state === 'over' ? (kind === 'spend' ? ' · over' : ' · above plan') : ''}</small>
      </li>))}</ul>
  )
}

export function BudgetPage({ settings, live }: { settings: Settings; live: boolean }) {
  const [uid, setUid] = useState<string | undefined>()
  const { data: b, err, load } = useWork<Budget>(settings, 'budget', { uid })
  const [year, setYear] = useState(new Date().getFullYear())
  const [spread, setSpread] = useState(true)
  const [by, setBy] = useState<'blocks' | 'crops'>('blocks')
  const { data: p, stale, err: pErr } = useWork<Profit>(settings, 'profit', { from: `${year}-01-01`, to: `${year}-12-31`, spread: spread ? 1 : 0 })
  const places = usePlaces(settings)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to plan the season's money.</p></div>
  if (!b) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const B = b.budget
  const fields: Field[] = [{ key: 'name', label: 'Name', required: true }, { key: 'first', label: 'From', type: 'date', required: true }, { key: 'last', label: 'To', type: 'date', required: true }, { key: 'notes', label: 'Notes', type: 'notes' }]
  const running = b.categories.expense.filter((c) => !['Machinery and buildings', 'Land'].includes(c))
  const grid = (d: Record<string, unknown>, set: (p: Record<string, unknown>) => void) => {
    const sp = (d.spend ?? {}) as Record<string, number>, ea = (d.earn ?? {}) as Record<string, number>
    return (
      <div className="budget-grid">
        <div><h4>Plan to spend</h4>{running.map((c) => <label key={c}>{c}<input type="number" min={0} value={sp[c] ?? ''} onChange={(e) => set({ spend: { ...sp, [c]: e.target.value === '' ? undefined : Number(e.target.value) } })} /></label>)}</div>
        <div><h4>Plan to earn</h4>{b.categories.sale.map((c) => <label key={c}>{c}<input type="number" min={0} value={ea[c] ?? ''} onChange={(e) => set({ earn: { ...ea, [c]: e.target.value === '' ? undefined : Number(e.target.value) } })} /></label>)}</div>
      </div>
    )
  }
  const rows = p ? p[by] : []
  return (
    <div className="page budget">
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Budget and profit</p><h1 className="serif">The season's plan, what it's costing, and what each block earns.</h1></div>
        <div className="row no-print">
          {b.budgets.length > 0 && <select value={B?.uid ?? ''} onChange={(e) => setUid(e.target.value)}>{b.budgets.map((x) => <option key={x.uid} value={x.uid}>{x.name}</option>)}</select>}
          <button className="primary" onClick={() => setForm({ ...season(), spend: {}, earn: {} })}>New budget</button>
          {B && <button className="ghost" onClick={() => setForm({ ...B })}>Change it</button>}
        </div>
      </div>
      {form && <RecordForm settings={settings} kind="budgets" fields={fields} places={places} start={form} title={form.uid ? `Change ${String(form.name)}` : 'A season\'s budget'} extra={grid}
        onDone={(r) => { setForm(null); setUid(r.uid); load() }} onCancel={() => setForm(null)} />}
      {!B && !form && <section className="fcard empty-state"><p className="serif">No budget yet.</p><p className="hint">Make one for the season (June to May follows the monsoon): what you plan to spend on labour, manure, sprays and the rest, and what you hope to sell. The books fill in the actual as bills come in.</p></section>}
      {B && (
        <>
          <section className="money-top">
            <Tile label="Spent so far" value={inr(B.totals.spent)} sub={`of ${inr(B.totals.planned_spend)} planned · ${B.gone_pct}% of the season gone`} tone={B.over.length ? 'warn' : 'out'} />
            <Tile label="Earned so far" value={inr(B.totals.earned)} sub={`of ${inr(B.totals.planned_earn)} hoped for`} tone="in" />
            <Tile label="So far" value={inr(B.totals.net)} sub={`plan: ${inr(B.totals.planned_net)} for the season`} tone={B.totals.net >= 0 ? 'ok' : 'warn'} />
            <Tile label="To watch" value={B.over.length + B.pace.length || 'Nothing'} sub={[...B.over.map((c) => `${c} over`), ...B.pace.map((c) => `${c} on pace to go over`)].join(', ') || 'every category within plan'} tone={B.over.length ? 'warn' : 'ok'} />
          </section>
          <section className="frow two-col">
            <div className="fcard"><div className="cardhead"><h2 className="serif">Spending</h2><span className="hint">{niceDay(B.first)} to {niceDay(B.last)}</span></div><Lines rows={B.spend_rows} kind="spend" /></div>
            <div className="fcard"><div className="cardhead"><h2 className="serif">Earning</h2></div><Lines rows={B.earn_rows} kind="earn" />
              <p className="hint">{B.how}</p>
              <button className="ghost small no-print" onClick={() => removeRecord(settings, 'budgets', B.uid, `the budget "${B.name}"`, () => { setUid(undefined); load() })}>Delete this budget</button></div>
          </section>
        </>
      )}
      <section className="fcard">
        <div className="cardhead"><h2 className="serif">Cost and profit by {by === 'blocks' ? 'block' : 'crop'}</h2>
          <div className="row no-print"><YearPick year={year} setYear={setYear} />
            <div className="seg"><button className={by === 'blocks' ? 'on' : ''} onClick={() => setBy('blocks')}>Blocks</button><button className={by === 'crops' ? 'on' : ''} onClick={() => setBy('crops')}>Crops</button></div>
            <label className="check"><input type="checkbox" checked={spread} onChange={(e) => setSpread(e.target.checked)} /> Share out the farm's common costs</label></div></div>
        {!p || stale ? <p className="hint">{pErr || 'Loading…'}</p> : rows.length === 0 ? <p className="hint">Nothing for {year} yet. Give bills, work days and harvests a block or crop and they add up here.</p> : (
          <table className="reg-table"><thead><tr><th>{by === 'blocks' ? 'Block' : 'Crop'}</th><th className="n">Sold</th><th className="n">Direct costs</th><th className="n">Labour</th><th className="n">Shared</th><th className="n">Profit</th><th className="n">Kg</th><th className="n">Cost / kg</th>{by === 'blocks' && <th className="n">Profit / ha</th>}</tr></thead>
            <tbody>{rows.map((r, i) => <tr key={i}><td>{r.name}</td><td className="n">{inr(r.income)}</td><td className="n">{inr(r.direct)}</td><td className="n">{inr(r.labour)}</td><td className="n">{inr(r.shared)}</td>
              <td className={`n ${r.profit >= 0 ? 'pos' : 'neg'}`}><b>{inr(r.profit)}</b></td><td className="n">{num(r.kg)}</td><td className="n">{r.cost_per_kg != null ? inr(r.cost_per_kg) : ''}</td>
              {by === 'blocks' && <td className="n">{r.profit_per_ha != null ? inr(r.profit_per_ha) : ''}</td>}</tr>)}</tbody></table>
        )}
        {p && <p className="hint">Common costs in {year}: {inr(p.shared)} of bills naming no block or crop, and {inr(p.depreciation)} as the machines' and buildings' share of the year{p.level && spread ? `, shared out over the farm's ${p.level}s by their area` : ''}. {inr(p.capital)} put into land, buildings and machines is left out. {p.how}</p>}
      </section>
    </div>
  )
}
