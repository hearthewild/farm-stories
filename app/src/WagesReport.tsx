// Wages over time: what was paid for the farm's work, month by month and year by year, and each person's wage as it
// changed. Built from the work register, where each work day keeps the pay it was saved with, so a raise changes only
// the days after it and this report never rebuilds the past from today's wages.
import { useEffect, useMemo, useState } from 'react'
import { getWork, type Settings } from './farm'
import { nice, printPage } from './PlantsReport'
import { inr } from './lib/money'
import { Avatar, DrawnFace, type Face } from './Avatar'
import type { FarmData } from './types'

type Row = { days: number; paid: number; day_pay: number | null }
type Rate = { from: string | null; wage: number }
type Person = { uid: string | null; name: string; role?: string | null; active?: number; gender?: string | null; day_wage?: number | null; photo?: Face | null
  rates: Rate[]; paid_rates: { from: string; wage: number }[]; first_day: string; last_day: string
  years: (Row & { year: string })[]; months: (Row & { month: string })[]; change_pct: number | null; paid: number; days: number }
type Wages = { people: Person[]; months: (Row & { month: string })[]; years: (Row & { year: string })[]; by_gender: Record<string, (Row & { year: string })[]>; how: string }

const GENDER: Record<string, string> = { woman: '♀ Woman', man: '♂ Man', other: '⚥ Other' }
const monthName = (m: string, long = false) => new Date(+m.slice(0, 4), +m.slice(5, 7) - 1, 15).toLocaleDateString(undefined, { month: long ? 'long' : 'short', ...(long ? { year: 'numeric' } : {}) })
const days = (n: number) => `${(Math.round(n * 10) / 10).toLocaleString()} ${n === 1 ? 'day' : 'days'}`
const pct = (a: number | null | undefined, b: number | null | undefined) => (a && b ? Math.round((100 * (b - a)) / a) : null)
const signed = (n: number | null) => (n == null ? '' : n > 0 ? `+${n}%` : `${n}%`)

/** Every month from the first work day to the last, with the empty ones too, so gaps show as gaps. */
function allMonths(rows: (Row & { month: string })[]) {
  if (!rows.length) return []
  const have = new Map(rows.map((r) => [r.month, r]))
  const out: (Row & { month: string })[] = []
  let [y, m] = rows[0].month.split('-').map(Number)
  const last = rows[rows.length - 1].month
  for (;;) {
    const k = `${y}-${String(m).padStart(2, '0')}`
    out.push(have.get(k) ?? { month: k, days: 0, paid: 0, day_pay: null })
    if (k >= last) break
    m += 1; if (m > 12) { m = 1; y += 1 }
  }
  return out
}

function MonthChart({ rows }: { rows: (Row & { month: string })[] }) {
  const [hover, setHover] = useState<number | null>(null)
  const top = Math.max(...rows.map((r) => r.paid), 1)
  const h = rows[hover ?? -1]
  return (
    <figure className="wg-chart">
      <p className="wg-readout" aria-live="polite">{h ? <><b>{monthName(h.month, true)}</b> {inr(h.paid)} for {days(h.days)}{h.day_pay ? `, ${inr(h.day_pay)} a day` : ''}</> : <span className="hint">Point at a month to see it.</span>}</p>
      <div className="wg-bars" role="img" aria-label={`Labour paid each month: ${rows.filter((r) => r.paid).map((r) => `${monthName(r.month, true)} ${inr(r.paid)}`).join(', ')}`}
        style={{ gridTemplateColumns: `repeat(${rows.length}, minmax(4px, 1fr))` }} onMouseLeave={() => setHover(null)}>
        {rows.map((r, i) => (
          <span key={r.month} className={`wg-col${hover === i ? ' on' : ''}${r.month.endsWith('-01') ? ' jan' : ''}`} onMouseEnter={() => setHover(i)}>
            <i style={{ height: `${r.paid ? Math.max(2, (r.paid / top) * 100) : 0}%`, animationDelay: `${Math.min(i * 18, 900)}ms` }} />
            {(r.month.endsWith('-01') || i === 0) && <em>{r.month.slice(0, 4)}</em>}
          </span>
        ))}
      </div>
      <figcaption className="hint">Largest month: {inr(top)}.</figcaption>
    </figure>
  )
}

export function WagesReport({ data, settings }: { data: FarmData; settings: Settings }) {
  const [w, setW] = useState<Wages | null>(null)
  const [err, setErr] = useState('')
  const [names, setNames] = useState(true)
  const [open, setOpen] = useState<string | null>(null)
  const [showName, setShowName] = useState(false)
  useEffect(() => { getWork<Wages>(settings, 'wages').then(setW).catch((e: Error) => setErr(e.message)) }, [settings])
  const months = useMemo(() => allMonths(w?.months ?? []), [w])
  if (err) return <p className="err">{err}</p>
  if (!w) return <p className="hint">Adding up the wages…</p>
  const ys = w.years
  const total = ys.reduce((n, y) => n + y.paid, 0), allDays = ys.reduce((n, y) => n + y.days, 0)
  const first = ys.find((y) => y.day_pay), last = [...ys].reverse().find((y) => y.day_pay)
  const thisYear = String(new Date().getFullYear()), lastYear = String(+thisYear - 1)
  const now = ys.find((y) => y.year === thisYear), before = ys.find((y) => y.year === lastYear)
  const topPay = Math.max(...ys.map((y) => y.day_pay ?? 0), 1)
  const genders = Object.keys(w.by_gender)
  const who = (p: Person, i: number) => (names || p.uid === null ? p.name : `Person ${i + 1}`)
  return (
    <>
      <section className="report-controls no-print rp-opts">
        <div className="custom">
          <label className="check"><input type="checkbox" checked={names} onChange={(e) => setNames(e.target.checked)} /> Show people's names</label>
          <label className="check"><input type="checkbox" checked={showName} onChange={(e) => setShowName(e.target.checked)} /> Show the farm's name</label>
          <button className="solid" onClick={printPage}>Save as PDF</button>
        </div>
        <p className="hint">What the farm has paid for its work over the years, and each person's wage as it changed. Every work day keeps the pay it was saved with, so a raise changes only the days after it: these numbers are what was really paid.</p>
      </section>
      {!ys.length ? <p className="hint">No work days yet. Add them in Work and labour and this report fills in.</p> : (
        <article className="report wages-report">
          <header className="r-head">
            <span className="mark" aria-hidden>👷</span>
            <div>
              <p className="eyebrow">{showName && data.farm ? data.farm : 'Our farm'} · Farm Stories</p>
              <h1 className="serif">Wages over time</h1>
              <p className="hint">From {monthName(w.months[0].month, true)} to {monthName(w.months[w.months.length - 1].month, true)}: {days(allDays)} of work by {w.people.length} {w.people.length === 1 ? 'person' : 'people'}.</p>
            </div>
          </header>

          <section className="wg-hero">
            <div><span className="eyebrow">Paid in all</span><b>{inr(total)}</b><small>for {days(allDays)}</small></div>
            <div><span className="eyebrow">A day's pay, {last?.year}</span><b>{last?.day_pay != null ? inr(last.day_pay) : '—'}</b>
              <small>{first && last && first !== last ? `${inr(first.day_pay!)} in ${first.year}: ${signed(pct(first.day_pay, last.day_pay))}` : 'over the days that have a pay'}</small></div>
            <div><span className="eyebrow">{thisYear} so far</span><b>{inr(now?.paid ?? 0)}</b>
              <small>{before ? `${inr(before.paid)} in all of ${lastYear}` : `for ${days(now?.days ?? 0)}`}</small></div>
          </section>

          <section className="r-sec">
            <h2 className="serif">What labour cost, month by month</h2>
            <MonthChart rows={months} />
          </section>

          <section className="r-sec">
            <h2 className="serif">A day's pay, year by year</h2>
            <p className="hint">The pay for the year divided by the days worked, over the days that have a pay.{genders.length ? ' Beside it, the same for women and men, where each person\'s gender is set.' : ''}</p>
            <table className="wg-years">
              <thead><tr><th>Year</th><th className="n">Days</th><th className="n">Paid</th><th>A day's pay</th><th className="n">Change</th>{genders.map((g) => <th key={g} className="n">{g}</th>)}</tr></thead>
              <tbody>{ys.map((y, i) => (
                <tr key={y.year}><td>{y.year}</td><td className="n">{(Math.round(y.days * 10) / 10).toLocaleString()}</td><td className="n">{inr(y.paid)}</td>
                  <td><span className="wg-pay"><i style={{ width: `${((y.day_pay ?? 0) / topPay) * 100}%` }} /><b>{y.day_pay != null ? inr(y.day_pay) : '—'}</b></span></td>
                  <td className="n">{i ? signed(pct(ys[i - 1].day_pay, y.day_pay)) : ''}</td>
                  {genders.map((g) => { const r = w.by_gender[g].find((x) => x.year === y.year); return <td key={g} className="n">{r?.day_pay != null ? inr(r.day_pay) : ''}</td> })}</tr>
              ))}</tbody>
            </table>
          </section>

          <section className="r-sec">
            <h2 className="serif">Each person</h2>
            <p className="hint">The wage agreed, with the day each one began, and what was really paid a day each year. Open a person to see their months.</p>
            <ul className="wg-people">{w.people.map((p, i) => {
              const key = p.uid ?? 'once', isOpen = open === key
              return (
                <li key={key} className={isOpen ? 'open' : ''}>
                  <button className="wg-person" onClick={() => setOpen(isOpen ? null : key)} aria-expanded={isOpen}>
                    <span className="wg-face">{!p.uid ? <DrawnFace seed="once" size={34} /> : names ? <Avatar name={p.name} gender={p.gender} photo={p.photo} settings={settings} size={34} /> : <DrawnFace seed={`Person ${i + 1}`} gender={p.gender} size={34} />}</span>
                    <span className="wg-name"><b>{who(p, i)}</b><small>{[p.role, p.gender ? GENDER[p.gender] : null, p.uid && !p.active ? 'not working here now' : null].filter(Boolean).join(' · ')}</small></span>
                    <span className="wg-rates">{p.rates.length ? p.rates.map((r, j) => <span key={j}>{j ? '→ ' : ''}<b>{inr(r.wage)}</b>{r.from ? <small> from {nice(r.from)}</small> : null}</span>)
                      : p.day_wage != null ? <span><b>{inr(p.day_wage)}</b> <small>a day</small></span> : <small>no day wage set</small>}</span>
                    <span className="wg-years-chips">{p.years.map((y) => <span key={y.year}><small>{y.year}</small> {y.day_pay != null ? inr(y.day_pay) : '—'}</span>)}</span>
                    <span className="n"><b>{inr(p.paid)}</b><small>{days(p.days)}{p.change_pct != null ? ` · ${signed(p.change_pct)}` : ''}</small></span>
                  </button>
                  {isOpen && (
                    <div className="wg-detail">
                      {p.paid_rates.length > 1 && <p className="hint">Paid a day: {p.paid_rates.map((r) => `${inr(r.wage)} from ${nice(r.from)}`).join(', then ')}.</p>}
                      <table className="reg-table"><thead><tr><th>Month</th><th className="n">Days</th><th className="n">Paid</th><th className="n">A day</th></tr></thead>
                        <tbody>{[...p.months].reverse().map((m) => <tr key={m.month}><td>{monthName(m.month, true)}</td><td className="n">{(Math.round(m.days * 10) / 10).toLocaleString()}</td><td className="n">{inr(m.paid)}</td><td className="n">{m.day_pay != null ? inr(m.day_pay) : ''}</td></tr>)}</tbody></table>
                    </div>
                  )}
                </li>
              )
            })}</ul>
          </section>

          <footer className="r-foot hint">{w.how}</footer>
        </article>
      )}
    </>
  )
}
