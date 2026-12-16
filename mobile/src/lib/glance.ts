// The farm at a glance: a few of the computer's summaries, trimmed to what the phone's Farm tab shows, kept at each
// sync (to read in the field) and fetched fresh while the computer is in reach.
import { cacheFarmMap, farmMap } from '../db'
import { aroundToday } from './day.ts'
import { rain30 } from './weatherNow.ts'

type Num = number | null | undefined
export type Glance = {
  at: string
  score?: { score: number; band: string; wording?: string; parts: { label: string; score: number; band: string; note?: string }[] }
  weather?: {
    today?: { t_min: Num; t_max: Num; rain_mm: Num; humidity: Num }
    now?: { t_c: Num; rh: Num; symbol?: string; spray_ok?: boolean; rain_next_24h_mm: Num; next_24h?: { t_min: Num; t_max: Num }; age_min?: number }
    week?: { rain_mm: Num; et0_mm: Num; balance_mm: Num }
    rain30?: { mm: Num; usual: Num }
  }
  harvests?: { total_kg: number; by_crop: { crop: string; kg: number }[]; by_plant: { uid: string; name: string; kg: number; count: number }[] }
  labour?: { days: number; people: number; pay: number; unpaid: number; by_person: { name: string; days: number; cost: number }[]; month: string }
  tasks?: { uid: string; title: string; due: string | null; overdue: boolean }[]
  money?: { spent: number; sold: number; currency: string; year: string }
  water?: { kept_pct: Num; rain_mm: Num; normal_mm: Num; stored_l: Num }
  about?: { title: string; text: string; show: boolean }
  // the farm's layout for the phones' Farm screen (arranged on the computer), and each data card's numbers
  board?: PhoneCard[]
  boardOwn?: boolean        // this phone keeps its own order (arranged on the phone)
  role?: 'owner' | 'manager' | 'worker'   // what this phone may see (engine roles.py): a worker's has no money
  series?: Record<string, CardData>
}

export type PhoneCard = {
  uid: string; kind: 'number' | 'chart' | 'table' | 'gauge' | 'note' | 'builtin' | 'heading'; name?: string; title?: string
  text?: string; series?: { key: string; how?: string; filters?: Record<string, string> }[]; period?: string; from?: string; to?: string
  step?: string; chart?: 'line' | 'bar' | 'area'; max?: number
}
export type CardData = {
  from: string; to: string; step: string; before?: number | null
  series: { label: string; unit: string; how: string; filters: Record<string, string>; total: number | null; points: [string, number | null][] }[]
}

/** The question a card asks /series/data: as the desktop's Board.cardSpec. */
function cardSpec(c: PhoneCard) {
  const spec: Record<string, unknown> = { series: c.series ?? [] }
  if (c.from || c.to) { spec.from = c.from; spec.to = c.to } else spec.period = c.period || (c.kind === 'gauge' ? '7d' : '30d')
  if (c.kind === 'number' || c.kind === 'gauge') spec.step = 'all'
  else if (c.step) spec.step = c.step
  return spec
}
const shift = (d: string, n: number) => { const t = new Date(d + 'T12:00:00Z'); t.setUTCDate(t.getUTCDate() + n); return t.toISOString().slice(0, 10) }
const days = (a: string, b: string) => Math.round((Date.parse(b + 'T12:00:00Z') - Date.parse(a + 'T12:00:00Z')) / 864e5) + 1

async function cardData(get: Get, c: PhoneCard): Promise<CardData | null> {
  const ask = (spec: Record<string, unknown>) => get<any>(`/series/data?q=${encodeURIComponent(JSON.stringify(spec))}`)
  const spec = cardSpec(c)
  const d = await ask(spec)
  const out: CardData = { from: d.from, to: d.to, step: d.step, series: (d.series ?? []).map((x: any) => ({
    label: x.label, unit: x.unit, how: x.how, filters: x.filters ?? {}, total: x.total ?? null, points: (x.points ?? []).slice(-400) })) }
  if (c.kind === 'number' && d.period !== 'all') {
    const n = days(d.from, d.to)
    const b = await safe(ask({ ...spec, period: undefined, from: shift(d.from, -n), to: shift(d.from, -1) }))
    out.before = b?.series?.[0]?.total ?? null
  }
  return out
}


type Get = <T>(path: string) => Promise<T>

const safe = async <T,>(p: Promise<T>): Promise<T | null> => { try { return await p } catch { return null } }

/** Ask the computer for each summary; one that fails is left out (its card says so). */
export async function fetchGlance(get: Get): Promise<Glance> {
  const now = new Date()
  const y = String(now.getFullYear())
  const { day, month: m, week } = aroundToday(now)
  const [score, weather, harv, lab, tasks, exp, water, about, boards, role] = await Promise.all([
    safe(get<any>('/farm/score')), safe(get<any>('/farm/weather')),
    safe(get<any>(`/work/harvests?from=${y}-01-01&to=${y}-12-31`)), safe(get<any>(`/work/labour?from=${m}-01&to=${m}-31`)),
    safe(get<any>('/tasks')), safe(get<any>(`/expenses?from=${y}-01-01&to=${y}-12-31`)), safe(get<any>('/water')), safe(get<any>('/farm/about')), safe(get<any>('/boards')), safe(get<any>('/sync/role')),
  ])
  // no answer at all is a lost connection, not a farm with nothing to show: what was kept stays
  if ([score, weather, harv, lab, tasks, exp, water, about, boards, role].every((x) => x == null)) throw new Error('no answer')
  const g: Glance = { at: now.toISOString() }
  if (role?.role) g.role = role.role
  if (about && typeof about.text === 'string') g.about = { title: about.title ?? '', text: about.text, show: about.show !== false }
  if (score?.parts) g.score = { score: score.score, band: score.band, wording: score.wording, parts: score.parts.map((p: any) => ({ label: p.label, score: p.score, band: p.band, note: p.note })) }
  if (weather) g.weather = {
    today: weather.today_summary, now: weather.now ? { t_c: weather.now.t_c, rh: weather.now.rh, symbol: weather.now.symbol, spray_ok: weather.now.spray_ok, rain_next_24h_mm: weather.now.rain_next_24h_mm, next_24h: weather.now.next_24h, age_min: weather.now.age_min } : undefined,
    week: weather.water_7d ? { rain_mm: weather.water_7d.rain_mm, et0_mm: weather.water_7d.et0_mm, balance_mm: weather.water_7d.balance_mm } : undefined,
    rain30: rain30(weather.rain_30d, weather.rain_30d_usual_mm),
  }
  if (harv) g.harvests = {
    total_kg: harv.total_kg ?? 0, by_crop: (harv.by_crop ?? []).map((x: any) => ({ crop: x.crop, kg: x.kg ?? 0 })),
    by_plant: (harv.by_plant ?? []).slice(0, 8).map((x: any) => ({ uid: x.uid, name: x.name, kg: x.kg ?? 0, count: x.count ?? 0 })),
  }
  if (lab?.totals) g.labour = {
    month: m, days: lab.totals.days ?? 0, people: lab.totals.people ?? 0, pay: lab.totals.register ?? 0, unpaid: lab.totals.unpaid ?? 0,
    by_person: (lab.by_person ?? []).slice(0, 8).map((x: any) => ({ name: x.name, days: x.days, cost: x.cost })),
  }
  if (tasks?.tasks) g.tasks = tasks.tasks
    .filter((t: any) => t.status === 'open' && t.due && t.due <= week)
    .sort((a: any, b: any) => String(a.due).localeCompare(String(b.due)))
    .slice(0, 12).map((t: any) => ({ uid: t.uid, title: t.title, due: t.due, overdue: t.due < day }))
  if (exp?.farming) g.money = { spent: exp.farming.spent ?? 0, sold: exp.farming.sold ?? 0, currency: exp.money?.display || exp.money?.base || '', year: y }
  if (water?.land) g.water = { kept_pct: water.land.kept_pct, rain_mm: water.land.rain_mm, normal_mm: water.land.normal_mm, stored_l: water.storage?.built_l }
  if (Array.isArray(boards?.phone?.cards)) {
    g.board = boards.phone.cards
    g.boardOwn = !!boards.phone.own
    const data = g.board!.filter((c) => ['number', 'chart', 'table', 'gauge'].includes(c.kind) && c.series?.length)
    const got = await Promise.all(data.map((c) => safe(cardData(get, c))))
    g.series = Object.fromEntries(data.map((c, i) => [c.uid, got[i]]).filter(([, v]) => v)) as Record<string, CardData>
  }
  return g
}

export const keptGlance = (): Glance | null => farmMap<Glance>('glance')
export const keepGlance = (g: Glance) => cacheFarmMap({ glance: g })
