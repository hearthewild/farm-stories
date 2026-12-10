import { useState } from 'react'
import { localDay } from './lib/day'

/** A span of days: presets (7, 30, 90 days, this season, this year, last year) or any two dates. */
export type Range = { from: string; to: string; label: string; key: string }

const iso = (d: Date) => localDay(d)
const ago = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n + 1); return iso(d) }
const nice = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

/** South India's seasons: the south-west monsoon (Jun–Sep), the north-east monsoon and winter (Oct–Jan), summer (Feb–May). */
function season(): Range {
  const t = new Date(), y = t.getFullYear(), m = t.getMonth() + 1
  if (m >= 6 && m <= 9) return { from: `${y}-06-01`, to: iso(t), label: 'This monsoon (since June)', key: 'season' }
  if (m >= 10) return { from: `${y}-10-01`, to: iso(t), label: 'This season (since October)', key: 'season' }
  if (m === 1) return { from: `${y - 1}-10-01`, to: iso(t), label: 'This season (since October)', key: 'season' }
  return { from: `${y}-02-01`, to: iso(t), label: 'This summer (since February)', key: 'season' }
}

export function preset(key: string): Range {
  const y = new Date().getFullYear()
  switch (key) {
    case '7': return { from: ago(7), to: ago(1), label: 'Last 7 days', key }
    case '90': return { from: ago(90), to: ago(1), label: 'Last 90 days', key }
    case 'season': return season()
    case 'year': return { from: `${y}-01-01`, to: ago(1), label: `This year (${y})`, key }
    case 'last-year': return { from: `${y - 1}-01-01`, to: `${y - 1}-12-31`, label: `Last year (${y - 1})`, key }
    default: return { from: ago(30), to: ago(1), label: 'Last 30 days', key: '30' }
  }
}
const PRESETS = ['7', '30', '90', 'season', 'year', 'last-year']

export function RangePicker({ value, onChange }: { value: Range; onChange: (r: Range) => void }) {
  const [custom, setCustom] = useState(value.key === 'custom')
  const [from, setFrom] = useState(value.from)
  const [to, setTo] = useState(value.to)
  return (
    <div className="range-picker" role="group" aria-label="Which days">
      <div className="seg">
        {PRESETS.map((k) => {
          const r = preset(k)
          return <button key={k} className={value.key === k && !custom ? 'on' : ''} onClick={() => { setCustom(false); onChange(r) }}>
            {k === '7' ? '7 days' : k === '30' ? '30 days' : k === '90' ? '90 days' : k === 'season' ? 'Season' : k === 'year' ? 'This year' : 'Last year'}</button>
        })}
        <button className={custom ? 'on' : ''} onClick={() => setCustom(true)}>Pick dates</button>
      </div>
      {custom && (
        <form className="range-custom" onSubmit={(e) => { e.preventDefault(); if (from && to) onChange({ from: from < to ? from : to, to: from < to ? to : from, label: '', key: 'custom' }) }}>
          <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} aria-label="From" />
          <span>to</span>
          <input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} aria-label="To" />
          <button type="submit" className="solid small">Show</button>
        </form>
      )}
    </div>
  )
}

/** "Last 30 days", or "3 Feb 2026 to 9 Mar 2026" for picked dates. */
export const rangeWords = (r: Range) => r.label ? r.label.charAt(0).toLowerCase() + r.label.slice(1) : `${nice(r.from)} to ${nice(r.to)}`
