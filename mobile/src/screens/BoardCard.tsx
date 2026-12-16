// A card the farm put on the phones' Farm screen (arranged on the computer: docs/DASHBOARD.md): a number with the
// change on the stretch before, a small bar or line chart, a table, a gauge, or a note. Its numbers come with the
// glance at each sync, so it shows in the field too.
import { useMemo, useState } from 'react'
import { Pressable, Text, View } from 'react-native'
import { usePalette } from '../theme'
import { appStyles } from '../ui/styles'
import { Bar, Rise } from '../ui/look'
import type { CardData, PhoneCard } from '../lib/glance'

const PERIOD: Record<string, string> = {
  today: 'Today', '7d': 'Last 7 days', '30d': 'Last 30 days', '90d': 'Last 90 days', this_month: 'This month', last_month: 'Last month',
  this_year: 'This year', last_year: 'Last year', '12m': 'Last 12 months', '5y': 'Last 5 years', all: 'Everything',
}
const HOW: Record<string, string> = { sum: 'total', avg: 'average', min: 'lowest', max: 'highest', count: 'how many', last: 'latest', distinct: 'different kinds' }
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function valueText(v: number | null | undefined, unit: string): string {
  if (v == null || Number.isNaN(v)) return '—'
  const a = Math.abs(v)
  const n = v.toLocaleString(undefined, { maximumFractionDigits: a >= 100 ? 0 : a >= 10 ? 1 : 2 })
  if (unit === 'money') return n
  return unit ? (unit === '%' || unit === '°C' ? `${n}${unit}` : `${n} ${unit}`) : n
}
function stepText(label: string, step: string): string {
  if (step === 'hour') return label.slice(11, 16)
  if (step === 'month') return `${MONTHS[Number(label.slice(5, 7)) - 1] ?? ''} ${label.slice(2, 4)}`
  if (step === 'year') return label.slice(0, 4)
  const d = new Date(label.slice(0, 10) + 'T12:00:00')
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

export function BoardCard({ card, data, i, currency }: { card: PhoneCard; data?: CardData; i: number; currency?: string }) {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const [rows, setRows] = useState(false)
  if (card.kind === 'heading') return <Text style={[s.cardTitle, { fontSize: 22, marginTop: 6 }]}>{card.text}</Text>
  if (card.kind === 'note') {
    return (
      <Rise i={i} style={s.card}>
        {card.title ? <Text style={s.cardTitle}>{card.title}</Text> : null}
        {(card.text ?? '').split(/\n{2,}/).map((p, k) => <Text key={k} style={s.body}>{p}</Text>)}
      </Rise>
    )
  }
  const s0 = data?.series[0]
  const unit = (u: string) => (u === 'money' ? currency || '' : u)
  const title = card.title || (data?.series ?? []).map((x) => x.label + (Object.values(x.filters).length ? ` · ${Object.values(x.filters).join(', ')}` : '')).join(', ') || 'A card'
  const when = card.from || card.to ? `${data?.from ?? card.from ?? ''} to ${data?.to ?? card.to ?? ''}` : PERIOD[card.period || (card.kind === 'gauge' ? '7d' : '30d')] ?? ''
  const money = (v: number | null | undefined, u: string) => (u === 'money' && currency ? `${currency} ${valueText(v, u)}` : valueText(v, u))
  return (
    <Rise i={i} style={s.card}>
      <Text style={s.cardTitle}>{title}</Text>
      {!data || !s0 ? <Text style={s.hint}>This card could not be read when the farm was last asked. It is tried again at the next sync.</Text>
        : card.kind === 'number' ? (() => {
          const was = data.before, now = s0.total
          const pct = now != null && was != null && was !== 0 ? Math.round(((now - was) / Math.abs(was)) * 100) : null
          return <>
            <Text style={[s.tileNum, { fontSize: 32 }]}>{money(now, s0.unit)}</Text>
            <Text style={s.hint}>{HOW[s0.how] ?? ''} · {when}</Text>
            {pct != null && <Text style={s.hint}>{pct > 0 ? '▲' : pct < 0 ? '▼' : '='} {Math.abs(pct)}% on the same stretch just before</Text>}
          </>
        })()
        : card.kind === 'gauge' ? <>
            <Text style={[s.tileNum, { fontSize: 32 }]}>{money(s0.total, s0.unit)}</Text>
            <Bar c={c} share={Math.max(0.02, Math.min(1, (s0.total ?? 0) / (card.max || 100)))} colour={c.brand} />
            <Text style={s.hint}>{HOW[s0.how] ?? ''} of {when.toLowerCase()} · out of {money(card.max || 100, s0.unit)}</Text>
          </>
        : card.kind === 'table' || rows ? <>
            {data.series[0].points.slice(-24).map((p, k) => (
              <View key={k} style={[s.rowBetween, { paddingVertical: 3 }]}>
                <Text style={s.body}>{stepText(p[0], data.step)}</Text>
                <Text style={s.body}>{data.series.map((x) => money(x.points[data.series[0].points.length - Math.min(24, data.series[0].points.length) + k]?.[1], x.unit)).join('  ·  ')}</Text>
              </View>
            ))}
            {data.series.some((x) => x.total != null) && <View style={[s.rowBetween, { paddingTop: 6 }]}><Text style={[s.body, { fontWeight: '700' }]}>All</Text><Text style={[s.body, { fontWeight: '700' }]}>{data.series.map((x) => money(x.total, x.unit)).join('  ·  ')}</Text></View>}
            {card.kind !== 'table' && <Pressable onPress={() => setRows(false)}><Text style={s.link}>Show the chart</Text></Pressable>}
          </>
        : <MiniChart data={data} kind={card.chart ?? 'line'} unit={unit(s0.unit)} onRows={() => setRows(true)} when={when} />}
    </Rise>
  )
}

/** Small bars (or a dotted line) for the first series, the highest step named; the table is a tap away. */
function MiniChart({ data, kind, unit, onRows, when }: { data: CardData; kind: string; unit: string; onRows: () => void; when: string }) {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const pts = data.series[0].points.slice(-60)
  const vals = pts.map((p) => p[1] ?? 0)
  const top = Math.max(1e-9, ...vals.map(Math.abs))
  const hi = vals.indexOf(Math.max(...vals))
  return (
    <View style={{ gap: 6 }} accessible accessibilityLabel={`${data.series[0].label}, ${when}: highest ${valueText(vals[hi], unit)} in ${pts[hi] ? stepText(pts[hi][0], data.step) : ''}`}>
      <View style={{ flexDirection: 'row', alignItems: 'flex-end', height: 90, gap: pts.length > 30 ? 1 : 3 }}>
        {pts.map((p, k) => (
          <View key={k} style={{ flex: 1, height: '100%', justifyContent: 'flex-end' }}>
            {kind === 'bar' || kind === 'area'
              ? <View style={{ height: `${Math.max(p[1] ? 3 : 0, (Math.abs(p[1] ?? 0) / top) * 100)}%`, backgroundColor: c.brand, borderTopLeftRadius: 3, borderTopRightRadius: 3, opacity: p[1] == null ? 0.2 : 1 }} />
              : p[1] == null ? null : <View style={{ position: 'absolute', bottom: `${(Math.abs(p[1]) / top) * 100}%`, alignSelf: 'center', width: 6, height: 6, borderRadius: 3, backgroundColor: c.brand }} />}
          </View>
        ))}
      </View>
      <View style={s.rowBetween}>
        <Text style={s.hint}>{pts[0] ? stepText(pts[0][0], data.step) : ''}</Text>
        <Text style={s.hint}>highest {valueText(vals[hi], unit)}</Text>
        <Text style={s.hint}>{pts.length ? stepText(pts[pts.length - 1][0], data.step) : ''}</Text>
      </View>
      {data.series.length > 1 && <Text style={s.hint}>The chart shows {data.series[0].label}; the numbers show all {data.series.length}.</Text>}
      <Pressable onPress={onRows}><Text style={s.link}>Show the numbers</Text></Pressable>
    </View>
  )
}
