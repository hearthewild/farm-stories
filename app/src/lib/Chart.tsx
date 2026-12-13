// One chart for any series the farm keeps (engine/farmstories/series.py): line, bar or area, one axis. Series with
// different units are drawn as separate charts one above the other, sharing the time line (never two axes).
// Colours follow the categorical order in index.css (--s1…--s6), checked for colour-blind readers on the app's own
// card colours; a legend names every series when there is more than one, and "Show the numbers" gives a table.
import { useMemo, useState } from 'react'
import type { SeriesData, SeriesOut } from '../farm'
import { inr } from './money'

export const SLOTS = 6

/** A value in its unit: money as money, the rest with its unit. */
export function valueText(v: number | null | undefined, unit: string): string {
  if (v == null || !isFinite(v)) return '–'
  if (unit === 'money') return inr(v)
  const n = Math.abs(v) >= 1000 ? Math.round(v).toLocaleString() : Math.abs(v) >= 10 ? v.toLocaleString(undefined, { maximumFractionDigits: 1 })
    : v.toLocaleString(undefined, { maximumFractionDigits: 2 })
  return unit ? (unit === '%' || unit === '°C' ? `${n}${unit}` : `${n} ${unit}`) : n
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
/** A step's label: "14:00", "3 Dec", "Dec 2026", "2026". */
export function stepText(label: string, step: string, long = false): string {
  const [d, t] = label.split('T')
  const [y, m, day] = d.split('-').map(Number)
  if (step === 'hour') return long ? `${day} ${MONTHS[m - 1]} ${t}` : t
  if (step === 'year') return String(y)
  if (step === 'month') return long ? `${MONTHS[m - 1]} ${y}` : `${MONTHS[m - 1]}${m === 1 ? ` ${y}` : ''}`
  if (step === 'week') return `${long ? 'Week of ' : ''}${day} ${MONTHS[m - 1]}${long ? ` ${y}` : ''}`
  return `${day} ${MONTHS[m - 1]}${long ? ` ${y}` : ''}`
}

function niceTop(v: number): number {
  if (v <= 0) return 1
  const p = Math.pow(10, Math.floor(Math.log10(v)))
  for (const k of [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (k * p >= v) return k * p
  return 10 * p
}

const ZERO_HOWS = new Set(['sum', 'count', 'distinct'])

export function Chart({ data, kind = 'line', height = 170, compact = false }: {
  data: SeriesData; kind?: 'line' | 'bar' | 'area'; height?: number; compact?: boolean
}) {
  const groups = useMemo(() => {
    const by = new Map<string, { s: SeriesOut; i: number }[]>()
    data.series.forEach((s, i) => { const k = s.unit || '·'; by.set(k, [...(by.get(k) ?? []), { s, i }]) })
    return [...by.values()]
  }, [data])
  const [table, setTable] = useState(false)
  const many = data.series.length > 1
  return (
    <div className={`fs-chart${compact ? ' compact' : ''}${many ? '' : ' one'}`}>
      {groups.map((g, gi) => <Plot key={gi} items={g} step={data.step} kind={kind} height={height} last={gi === groups.length - 1} />)}
      {(many || !compact) && (
        <div className="fs-legend">
          {many && data.series.map((s, i) => (
            <span key={i}><i className={`sw s${(i % SLOTS) + 1}`} aria-hidden />{seriesName(s)}</span>
          ))}
          {!compact && <button className="link no-print" onClick={() => setTable(!table)}>{table ? 'Hide the numbers' : 'Show the numbers'}</button>}
        </div>
      )}
      {table && <NumbersTable data={data} />}
    </div>
  )
}

/** "Spent · Labour": a series' name with the filters it was asked with. */
export function seriesName(s: SeriesOut, names?: Record<string, string>): string {
  const f = Object.values(s.filters ?? {}).map((v) => names?.[v] ?? v)
  return f.length ? `${s.label} · ${f.join(', ')}` : s.label
}

function Plot({ items, step, kind, height, last }: { items: { s: SeriesOut; i: number }[]; step: string; kind: 'line' | 'bar' | 'area'; height: number; last: boolean }) {
  const [hover, setHover] = useState<number | null>(null)
  const unit = items[0].s.unit
  const labels = items[0].s.points.map((p) => p[0])
  const n = labels.length
  const W = 560, L = 56, R = 12, T = unit && unit !== 'money' ? 24 : 10, B = last ? 24 : 8
  const H = height
  const vals = items.flatMap(({ s }) => s.points.map((p) => p[1]).filter((v): v is number => v != null))
  const zero = kind !== 'line' || items.every(({ s }) => ZERO_HOWS.has(s.how)) || (vals.length > 0 && Math.min(...vals) >= 0 && Math.min(...vals) < Math.max(...vals) * 0.35)
  let lo = vals.length ? Math.min(...vals) : 0
  let hi = vals.length ? Math.max(...vals) : 1
  if (zero) { lo = Math.min(0, lo); hi = Math.max(hi, 0) }
  if (hi === lo) { hi = lo + 1 }
  const span = hi - lo
  const top = zero && lo >= 0 ? niceTop(hi * 1.05) : hi + span * 0.08
  const bot = zero && lo >= 0 ? 0 : lo - span * 0.08
  const x = (i: number) => (n <= 1 ? (L + W - R) / 2 : L + (i * (W - L - R)) / (n - 1))
  const band = (W - L - R) / Math.max(1, n)
  const xb = (i: number) => L + band * i
  const y = (v: number) => T + (1 - (v - bot) / (top - bot)) * (H - T - B)
  const ticks = [bot, (bot + top) / 2, top]
  const every = Math.max(1, Math.ceil(n / 7))
  const hv = hover
  const tipX = hv == null ? 0 : kind === 'bar' ? xb(hv) + band / 2 : x(hv)
  return (
    <div className="fs-plot">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={items.map(({ s }) => `${s.label}: ${valueText(s.total, unit)} in all`).join('; ')}
        onMouseLeave={() => setHover(null)}>
        {ticks.map((v, k) => (
          <g key={k}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" />
            <text x={L - 6} y={y(v) + 4} textAnchor="end" className="axis">{valueText(v, unit === 'money' ? 'money' : '')}</text>
          </g>
        ))}
        {unit && unit !== 'money' && <text x={L - 6} y={T - 12} textAnchor="end" className="axis unit">{unit}</text>}
        {last && labels.map((lab, i) => (i % every === 0 || i === n - 1) && (n < 3 || i !== n - 1 || (n - 1) % every >= every / 2) ? (
          <text key={i} x={kind === 'bar' ? xb(i) + band / 2 : x(i)} y={H - 6} textAnchor={kind !== 'bar' && i === 0 ? 'start' : kind !== 'bar' && i === n - 1 ? 'end' : 'middle'} className="axis">{stepText(lab, step)}</text>
        ) : null)}
        {kind === 'bar' ? items.map(({ s, i: si }, k) => {
          const w = Math.max(1, (band - 4) / items.length - (items.length > 1 ? 2 : 0))
          return s.points.map((p, i) => p[1] == null ? null : (
            <rect key={`${k}-${i}`} className={`bar s${(si % SLOTS) + 1}`} x={xb(i) + 2 + k * (w + 2)} width={w}
              y={Math.min(y(p[1]), y(Math.max(bot, 0)))} height={Math.max(p[1] === 0 ? 0 : 1, Math.abs(y(p[1]) - y(Math.max(bot, 0))))} rx={Math.min(4, w / 2)} />
          ))
        }) : items.map(({ s, i: si }, k) => {
          const segs: string[] = []
          let cur = ''
          s.points.forEach((p, i) => {
            if (p[1] == null) { if (cur) segs.push(cur); cur = ''; return }
            cur += `${cur ? 'L' : 'M'}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`
          })
          if (cur) segs.push(cur)
          const lone = s.points.filter((p) => p[1] != null).length === 1 || n === 1
          return (
            <g key={k} className={`s${(si % SLOTS) + 1}`}>
              {kind === 'area' && segs.map((d, j) => {
                const xs = [...d.matchAll(/[ML]([\d.]+),/g)].map((m) => m[1])
                return <path key={'a' + j} className="area" d={`${d}L${xs[xs.length - 1]},${y(Math.max(bot, 0))}L${xs[0]},${y(Math.max(bot, 0))}Z`} />
              })}
              {segs.map((d, j) => <path key={j} className="line" d={d} />)}
              {lone && s.points.map((p, i) => p[1] == null ? null : <circle key={'d' + i} className="dot" cx={x(i)} cy={y(p[1])} r={4} />)}
            </g>
          )
        })}
        {hv != null && <line className="cross" x1={tipX} x2={tipX} y1={T} y2={H - B} />}
        {hv != null && kind !== 'bar' && items.map(({ s, i: si }, k) => s.points[hv]?.[1] == null ? null : (
          <circle key={'h' + k} className={`dot on s${(si % SLOTS) + 1}`} cx={x(hv)} cy={y(s.points[hv][1] as number)} r={5} />
        ))}
        {labels.map((_, i) => (
          <rect key={'hit' + i} className="hit" x={kind === 'bar' ? xb(i) : x(i) - band / 2} width={band} y={T} height={H - T - B}
            onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} tabIndex={-1} />
        ))}
      </svg>
      {hv != null && (
        <div className="fs-tip" style={{ left: `${(tipX / W) * 100}%` }}>
          <b>{stepText(labels[hv], step, true)}</b>
          {items.map(({ s, i: si }, k) => (
            <span key={k}>{items.length > 1 && <i className={`sw s${(si % SLOTS) + 1}`} aria-hidden />}{valueText(s.points[hv]?.[1], unit)}{items.length > 1 ? ` ${seriesName(s)}` : ''}</span>
          ))}
        </div>
      )}
    </div>
  )
}

export function NumbersTable({ data }: { data: SeriesData }) {
  const rows = data.series[0]?.points.map((p) => p[0]) ?? []
  return (
    <div className="fs-table">
      <table>
        <thead><tr><th>{data.step === 'hour' ? 'Hour' : data.step === 'all' ? '' : 'From'}</th>{data.series.map((s, i) => <th key={i} className="n">{seriesName(s)}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, j) => <tr key={r}><td>{stepText(r, data.step, true)}</td>{data.series.map((s, i) => <td key={i} className="n">{valueText(s.points[j]?.[1], s.unit)}</td>)}</tr>)}
          {data.series.some((s) => s.total != null) && <tr className="total"><td>All</td>{data.series.map((s, i) => <td key={i} className="n">{valueText(s.total, s.unit)}</td>)}</tr>}
        </tbody>
      </table>
    </div>
  )
}
