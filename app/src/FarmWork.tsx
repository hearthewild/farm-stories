// The day-to-day registers: harvest lots and yield per block, the running stock of inputs, nursery batches until
// they are planted out, and who worked on what (labour, kept apart in the books).
import { ask } from './lib/ask'
import { startTransition, useEffect, useMemo, useState } from 'react'
import { addBookMedia, dropBookMedia, fillFarmDays, plantOut, type BookRow, type RecordMedia, type Settings } from './farm'
import { Avatar, DrawnFace, type Face } from './Avatar'
import { readPhotoFacts, type PhotoFacts } from './lib/photoGps'
import type { FarmData } from './types'
import { inr, useCountUp } from './lib/money'
import { land, useUnits } from './lib/units'
import { Bars, cap, MediaStrip, niceDay, noPhoto, num, PeriodPick, periodOf, RecordForm, removeRecord, said, Tile, today, usePlaces, useWork, YearPick, type Field, type Period } from './Register'

const yearRange = (y: number) => ({ from: `${y}-01-01`, to: `${y}-12-31` })

// ------------------------------------------------------------------ harvests
type Lot = BookRow & { code: string; day: string; crop: string; area_uid?: string; area?: string | null; block_uid?: string | null; weight_kg?: number; count?: number; grade?: string; fate?: string; moisture_pct?: number
  dry_kg?: number | null; dried_on?: string | null; dries?: boolean; plants: { uid: string; name: string }[]; media: RecordMedia[] }
type Drying = { lots: { uid: string; code: string; day: string; crop: string; kg: number }[]; kg: number
  kept: { crop: string; lots: number; fresh_kg: number; dry_kg: number; kept_pct: number | null }[] }
type Harvests = { lots: Lot[]; total_kg: number; total_dry_kg: number; drying: Drying; fates: string[]; how: string
  by_area: { crop: string; area_uid?: string | null; area: string | null; ha: number | null; lots: number; kg: number; kg_per_ha: number | null; plants: number | null; kg_per_plant: number | null; years?: number }[]
  by_crop: { crop: string; kg: number; dry_kg: number | null }[]; by_plant: { uid: string; name: string; crop: string; lots: number; kg: number; count: number; last: string }[] }

export function HarvestPage({ settings, live, data, forPlant, onForPlant, onChanged, onWhy, onOpenPlant }: { settings: Settings; live: boolean; data?: FarmData | null; forPlant?: string | null; onForPlant?: () => void; onChanged?: () => void; onWhy?: () => void; onOpenPlant?: (uid: string) => void }) {
  // a year, or 0 for all of them; remembered
  const [year, setYear] = useState(() => { const v = localStorage.getItem('farmstories.harvestYear'); return v === '0' ? 0 : new Date().getFullYear() })
  useEffect(() => { localStorage.setItem('farmstories.harvestYear', year ? 'one' : '0') }, [year])
  const { data: h, stale, err, load: reload } = useWork<Harvests>(settings, 'harvests', year ? yearRange(year) : {})
  // a lot that names plants is in their stories on the map: refresh the map's data too
  const load = () => { reload(); onChanged?.() }
  const places = usePlaces(settings)
  const units = useUnits()
  const acres = units.area !== 'ha' && units.area !== 'm2'
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  const [file, setFile] = useState<File | null>(null)
  // where each living plant stands, to say which plant a photo was taken beside
  const spots = useMemo(() => {
    const m = new Map<string, [number, number]>()
    for (const f of data?.['spots.geojson'].features ?? []) {
      const u = (f.properties as Record<string, unknown>)?.planting_uid as string | undefined
      if (u && f.geometry?.type === 'Point') m.set(u, (f.geometry as GeoJSON.Point).coordinates as [number, number])
    }
    return m
  }, [data])
  const keepPhoto = async (r: BookRow) => {
    const bad = file ? await addBookMedia(settings, 'harvest_lots', r.uid, file).then(() => '', (e: Error) => e.message) : ''
    if (bad) void ask(`The harvest is saved, but its photo didn't go with it: ${bad}`, 'OK')
  }
  // opened from a plant ("Record a harvest"): the form starts with that plant, its kind and its block
  useEffect(() => {
    if (!forPlant || !places) return
    const p = places.plants?.find((x) => x.uid === forPlant)
    setForm({ day: today(), fate: 'sold', ...(p ? { crop: p.kind, area_uid: p.area_uid } : {}), attrs: { plants: [forPlant] } })
    onForPlant?.()
    window.setTimeout(() => document.querySelector('.reg-form')?.scrollIntoView({ block: 'start', behavior: 'smooth' }), 50)
  }, [forPlant, places, onForPlant])
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep harvests.</p></div>
  if (!h) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const areaName = (u?: string) => places?.areas.find((a) => a.uid === u)?.name ?? ''
  const fields: Field[] = [
    { key: 'day', label: 'Picked on', type: 'date', required: true }, { key: 'crop', label: 'Crop', type: 'crop', required: true },
    { key: 'plants', label: 'From which plants', type: 'plants', attr: true, wide: true, hint: 'One or several. Each plant then shows this harvest in its story, and the page adds up the harvest by plant.' },
    { key: 'area_uid', label: 'From which block', type: 'area' },
    { key: 'weight_kg', label: 'Weight when picked (kg)', type: 'number', hint: 'Fresh, as it came in.' },
    { key: 'dry_kg', label: 'Dry weight (kg)', type: 'number', hint: 'For pepper, coffee, cardamom and anything dried: add it once it is dry. The lot keeps both weights.' },
    { key: 'dried_on', label: 'Dried by', type: 'date' },
    { key: 'count', label: 'Or how many (fruit, bunches)', type: 'number', step: '1' }, { key: 'grade', label: 'Grade or quality', placeholder: 'A, ripe, green' },
    { key: 'moisture_pct', label: 'Moisture % (dried crops)', type: 'number' },
    { key: 'fate', label: 'What happened to it', type: 'select', choices: h.fates.map((f) => [f, cap(f)]) },
    { key: 'code', label: 'Lot code', hint: 'Left empty, the next one is given: H2026-004.' },
    { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  return (
    <div className={`page harvests${stale ? ' reading' : ''}`}>
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Harvests</p><h1 className="serif">Every picking as a lot: what, from where, how much.</h1></div>
        <div className="row no-print"><YearPick year={year} setYear={setYear} all /><button className="primary" onClick={() => setForm({ day: today(), fate: 'sold' })}>Add a harvest</button></div>
      </div>
      {stale && <p className="hint page-reading" role="status">{err || `Reading ${year || 'every year'}…`}</p>}
      <HarvestBand h={h} year={year} />
      {!year && <YearByYear h={h} />}
      {onWhy && h.lots.length > 0 && (
        <button className="fcard hv-why" onClick={onWhy}>
          <span aria-hidden>🔎</span>
          <span><b>What shaped this harvest?</b><small>Each crop's season beside the rain when it flowered, the pollinators and insect-eaters then, the plants' age and care: what helped, what held it back, what is just its natural cycle.</small></span>
          <span aria-hidden className="hv-why-go">→</span>
        </button>
      )}
      {form && <RecordForm settings={settings} kind="harvest_lots" fields={fields} places={places} start={form} title={form.uid ? `Change lot ${String(form.code)}` : 'A harvest'}
        extra={(d, set) => <HarvestPhoto file={file} setFile={setFile} d={d} set={set} plants={places?.plants ?? []} spots={spots} />}
        hasFile={!!file} onMoved={async (r) => { if (r) await keepPhoto(r); setFile(null) }}
        onDone={async (r) => { await keepPhoto(r); setFile(null); setForm(null); load() }}
        onCancel={() => { setForm(null); setFile(null) }} />}
      {h.by_plant.length > 0 && (
        <section className="fcard">
          <div className="cardhead"><h2 className="serif">Harvest by plant</h2></div>
          <ul className="hv-plants">
            {h.by_plant.slice(0, 10).map((g) => {
              const max = Math.max(...h.by_plant.map((x) => x.kg || x.count)) || 1
              return <li key={g.uid}>{onOpenPlant && data?.['plantings.json']?.[g.uid]
                ? <button className="hv-pname link" onClick={() => onOpenPlant(g.uid)} title={`Open ${g.name}'s story on the map`}>🌱 {g.name}</button>
                : <span className="hv-pname">🌱 {g.name}</span>}<span className="hv-bar"><i style={{ width: `${(100 * (g.kg || g.count)) / max}%` }} /></span>
                <b>{g.kg ? `${num(g.kg)} kg` : `${g.count} pcs`}</b><small>{g.lots} {g.lots === 1 ? 'lot' : 'lots'} · last {niceDay(g.last)}</small></li>
            })}
          </ul>
          <p className="hint">Lots that name their plants. A lot from several plants is shared equally between them.{h.by_plant.length > 10 ? ` The top 10 of ${h.by_plant.length}.` : ''}</p>
        </section>
      )}
      {h.by_area.length > 0 && (
        <section className="fcard">
          <div className="cardhead"><h2 className="serif">Yield by crop and block</h2></div>
          <table className="reg-table"><thead><tr><th>Crop</th><th>Block</th>{!year && <th className="n">Years</th>}<th className="n">Lots</th><th className="n">Kg picked</th><th className="n">Plants in the block</th><th className="n">Rate, kg {acres ? 'an acre' : 'a hectare'}{year ? '' : ' a year'}</th><th className="n">Rate, kg a plant{year ? '' : ' a year'}</th></tr></thead>
            <tbody>{h.by_area.map((g, i) => { const per = year ? 1 : Math.max(1, g.years ?? 1)
              return <tr key={i}><td>{g.crop}</td><td>{g.area ?? 'Not said'}{g.ha ? <small> {land(g.ha * 10000, units.area)}</small> : null}</td>{!year && <td className="n">{per}</td>}<td className="n">{g.lots}</td><td className="n"><b>{num(g.kg)}</b></td><td className="n">{g.plants ?? ''}</td><td className="n">{g.kg_per_ha == null ? '' : num((acres ? g.kg_per_ha * 0.40468564 : g.kg_per_ha) / per, 1)}</td><td className="n">{g.kg_per_plant == null ? '' : num(g.kg_per_plant / per, 2)}</td></tr> })}</tbody></table>
          <p className="hint">{h.how}{year ? '' : ' Over all years the rates are a year\'s worth: the kilos shared out over the years each crop was picked in that block.'}</p>
        </section>
      )}
      <section className="fcard">
        <div className="cardhead"><h2 className="serif">Lots</h2></div>
        {h.lots.length === 0 ? <p className="hint">No harvests {year ? `in ${year} ` : ''}yet. Add each picking as you weigh it: the lot code follows it to the buyer.</p> : (
          <table className="reg-table hv-lots"><thead><tr><th>Lot</th><th>Day</th><th>Crop</th><th>Block</th><th>Plants</th><th className="n">Kg picked</th><th className="n">Kg dry</th><th>Grade</th><th>Went</th><th>Photos</th><th /></tr></thead>
            <tbody>{h.lots.map((l) => <tr key={l.uid}><td><b>{l.code}</b></td><td>{niceDay(l.day)}</td><td>{l.crop}</td><td>{l.area ?? areaName(l.area_uid)}</td>
              <td className="hv-pl">{l.plants.length > 3 ? `${l.plants.slice(0, 2).map((p) => p.name).join(', ')} and ${l.plants.length - 2} more` : l.plants.map((p) => p.name).join(', ')}</td>
              <td className="n">{l.weight_kg != null ? num(l.weight_kg) : l.count != null ? `${l.count} pcs` : ''}</td>
              <td className="n">{l.dry_kg != null ? <span title={`${l.weight_kg ? `${Math.round((100 * l.dry_kg) / l.weight_kg)}% of its weight when picked` : ''}${l.dried_on ? `, dry by ${niceDay(l.dried_on)}` : ''}`}>{num(l.dry_kg, 2)}</span>
                : l.dries && l.weight_kg ? <button className="hv-drying no-print" onClick={() => setForm({ ...l, dried_on: today(), attrs: { ...(l.attrs ?? {}), plants: l.plants.map((p) => p.uid) } })} title="Add its dry weight">☀︎ drying</button> : ''}</td>
              <td>{l.grade ?? ''}</td><td>{l.fate ? cap(l.fate) : ''}</td>
              <td className="hv-media"><MediaStrip settings={settings} kind="harvest_lots" uid={l.uid} media={l.media} onChange={load} /></td>
              <td className="ml-act no-print"><button className="ghost small" onClick={() => setForm({ ...l, attrs: { ...(l.attrs ?? {}), plants: l.plants.map((p) => p.uid) } })}>Edit</button><button className="ghost small" onClick={() => removeRecord(settings, 'harvest_lots', l.uid, `lot ${l.code}`, load)}>Delete</button></td></tr>)}</tbody></table>
        )}
      </section>
    </div>
  )
}

/** All years: each crop beside itself, year by year, so a good or poor season stands out. */
function YearByYear({ h }: { h: Harvests }) {
  const kg = (l: Lot) => Number(l.weight_kg) || 0
  const ys = [...new Set(h.lots.map((l) => +l.day.slice(0, 4)))].sort()
  if (ys.length === 0) return null
  const years = Array.from({ length: ys[ys.length - 1] - ys[0] + 1 }, (_, i) => ys[0] + i)
  const crops = h.by_crop.filter((c) => c.kg > 0).map((c) => c.crop)
  const top = crops.slice(0, 8), rest = crops.slice(8)
  const rows = [...top.map((c) => ({ name: c, of: (l: Lot) => l.crop === c })), ...(rest.length ? [{ name: `${rest.length} other crops`, of: (l: Lot) => rest.includes(l.crop) }] : [])]
  const cell = (of: (l: Lot) => boolean, y: number) => {
    const ls = h.lots.filter((l) => of(l) && +l.day.slice(0, 4) === y)
    const dry = ls.filter((l) => l.dry_kg != null)
    return { kg: ls.reduce((a, l) => a + kg(l), 0), lots: ls.length, dry: dry.length ? dry.reduce((a, l) => a + Number(l.dry_kg), 0) : null }
  }
  const change = (a: number, b: number) => (a > 0 && b > 0 ? Math.round((100 * (b - a)) / a) : null)
  const all = years.map((y) => cell(() => true, y))
  return (
    <section className="fcard hv-years">
      <div className="cardhead"><h2 className="serif">Year by year</h2><span className="hint">Kilos picked{h.total_dry_kg > 0 ? ', and once dried' : ''}. The darker bar is each crop's best year.</span></div>
      <div className="hv-years-scroll">
        <table className="reg-table">
          <thead><tr><th>Crop</th>{years.map((y) => <th key={y} className="n">{y}</th>)}</tr></thead>
          <tbody>
            {rows.map((r) => {
              const cs = years.map((y) => cell(r.of, y))
              const max = Math.max(...cs.map((c) => c.kg), 0.0001)
              const bestAt = cs.findIndex((c) => c.kg === max)
              return (
                <tr key={r.name}><td><b>{r.name}</b></td>
                  {cs.map((c, i) => {
                    const ch = i ? change(cs[i - 1].kg, c.kg) : null
                    return (
                      <td key={years[i]} className="n hv-yc" title={c.lots ? `${r.name}, ${years[i]}: ${num(c.kg)} kg in ${c.lots} ${c.lots === 1 ? 'lot' : 'lots'}` : `${r.name}, ${years[i]}: nothing picked`}>
                        {c.lots ? <>
                          <span className="hv-yv">{num(c.kg)} kg{ch != null && <small className={ch >= 0 ? 'up' : 'down'}>{ch >= 0 ? '▲' : '▼'} {Math.abs(ch)}%</small>}</span>
                          {c.dry != null && <small>{num(c.dry, 2)} kg dry</small>}
                          <span className="hv-ybar"><i className={i === bestAt && cs.filter((x) => x.kg > 0).length > 1 ? 'best' : ''} style={{ width: `${(100 * c.kg) / max}%` }} /></span>
                        </> : <span className="hint">—</span>}
                      </td>
                    )
                  })}
                </tr>
              )
            })}
            <tr className="hv-ytotal"><td>All crops</td>{all.map((c, i) => { const ch = i ? change(all[i - 1].kg, c.kg) : null
              return <td key={years[i]} className="n"><b>{num(c.kg)} kg</b>{ch != null && <small className={ch >= 0 ? 'up' : 'down'}> {ch >= 0 ? '▲' : '▼'} {Math.abs(ch)}%</small>}<small>{c.lots} {c.lots === 1 ? 'lot' : 'lots'}</small></td> })}</tr>
          </tbody>
        </table>
      </div>
      <p className="hint">A rise or fall from one year to the next can be the weather, the plants growing up, the care, or a crop's natural cycle: Reports → Harvests: what shaped them looks at each season.</p>
    </section>
  )
}

// The year's harvest at a glance: how much and when, what it was and where it went, and what came from the land.
// The rates (per hectare, per plant) are shown as rates in words, never as a big number that reads as kilos picked.
const SERIES = ['light-dark(#257de0, #338ced)', 'light-dark(#f47230, #e76624)', 'light-dark(#00b894, #00a888)', 'light-dark(#f2a600, #d28e05)',
  'light-dark(#ee7fac, #e24d8b)', 'light-dark(#008a17, #0aac23)']
const FATE: Record<string, [string, string]> = { sold: ['💰', 'Sold'], kept: ['🏠', 'Kept'], processed: ['🫙', 'Processed'], given: ['🎁', 'Given away'], lost: ['🍂', 'Lost'] }
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function HarvestBand({ h, year }: { h: Harvests; year: number }) {
  const u = useUnits()
  const kgOf = (l: Lot) => Number(l.weight_kg) || 0
  const now = new Date()
  // one year: its twelve months. All years: each year from the first picking to this one
  const firstYear = Math.min(...h.lots.map((l) => +l.day.slice(0, 4)), now.getFullYear())
  const cols = year ? MONTHS.map((m, i) => ({ key: i + 1, label: m[0], name: `${m} ${year}`, of: (l: Lot) => +l.day.slice(5, 7) === i + 1 }))
    : Array.from({ length: now.getFullYear() - firstYear + 1 }, (_, i) => firstYear + i).map((y) => ({ key: y, label: `’${String(y).slice(2)}`, name: String(y), of: (l: Lot) => +l.day.slice(0, 4) === y }))
  const months = cols.map((c) => {
    const ls = h.lots.filter(c.of)
    return { kg: ls.reduce((a, l) => a + kgOf(l), 0), lots: ls.length }
  })
  const peak = Math.max(...months.map((m) => m.kg), 0.0001)
  const thisMonth = !year ? cols.length - 1 : now.getFullYear() === year ? now.getMonth() : -1
  const last = h.lots.map((l) => l.day).sort().pop()
  const counted = h.lots.filter((l) => l.weight_kg == null && l.count != null).reduce((a, l) => a + Number(l.count), 0)
  // what it was: the biggest five crops, then the rest together
  const crops = h.by_crop.filter((c) => c.kg > 0)
  const shown = crops.length > 6 ? [...crops.slice(0, 5), { crop: `${crops.length - 5} more`, kg: crops.slice(5).reduce((a, c) => a + c.kg, 0) }] : crops
  const pct = (kg: number) => (h.total_kg ? Math.round((100 * kg) / h.total_kg) : 0)
  const biggest = [...h.lots].filter((l) => l.weight_kg != null).sort((a, b) => kgOf(b) - kgOf(a))[0]
  const plantsNamed = new Set(h.lots.flatMap((l) => l.plants.map((p) => p.uid))).size
  // where it went: a dried lot by its dry weight, the rest as picked (a lot still drying is said apart)
  const fates = Object.entries(h.lots.reduce<Record<string, { kg: number; dry: number; wet: number }>>((a, l) => {
    if (!l.fate) return a
    const f = (a[l.fate] ??= { kg: 0, dry: 0, wet: 0 })
    if (l.dry_kg != null) f.dry += l.dry_kg
    else if (l.dries) f.wet += kgOf(l)
    else f.kg += kgOf(l)
    return a
  }, {})).sort((a, b) => (b[1].kg + b[1].dry + b[1].wet) - (a[1].kg + a[1].dry + a[1].wet))
  // from the land: the block with the best rate for its size, said as what was picked there and from how many plants
  const blocks = h.by_area.filter((b) => b.area && (b.ha || b.plants))
  const yr = (b: (typeof blocks)[number]) => (b.kg_per_ha ?? 0) / (year ? 1 : Math.max(1, b.years ?? 1))
  const best = [...blocks].sort((p, q) => yr(q) - yr(p) || q.kg - p.kg)[0]
  const picked = best ? new Set(h.lots.filter((l) => l.crop === best.crop && (l.block_uid ?? null) === (best.area_uid ?? null)).flatMap((l) => l.plants.map((p) => p.uid))).size : 0
  const inBlock = best?.plants ?? 0
  const top = best ? h.by_plant.filter((p) => p.crop === best.crop && p.kg > 0).sort((a, b) => b.kg - a.kg)[0] : undefined
  const acres = u.area !== 'ha' && u.area !== 'm2'
  const per = year ? 1 : Math.max(1, best?.years ?? 1)        // over all years: a year's worth
  const ha = best?.kg_per_ha != null ? best.kg_per_ha / per : null
  const rate = ha != null ? (acres ? `${num(ha * 0.40468564, ha < 25 ? 1 : 0)} kg an acre` : `${num(ha, ha < 10 ? 1 : 0)} kg a hectare`) + (year ? '' : ' a year') : ''
  const dots = inBlock > 0 && inBlock <= 120
  return (
    <section className="hv-band">
      <article className="fcard hvb hvb-total">
        <span className="eyebrow">{year ? `Harvested in ${year}` : `Harvested, ${firstYear} to ${now.getFullYear()}`}</span>
        <b className="hvb-big">{num(h.total_kg)}<small> kg{h.total_dry_kg > 0 || h.drying.lots.length ? ' picked' : ''}</small></b>
        {(h.total_dry_kg > 0 || h.drying.lots.length > 0) && (
          <p className="hvb-dry">
            {h.total_dry_kg > 0 && <span>☀︎ <b>{num(h.total_dry_kg, 2)} kg</b> once dried</span>}
            {h.drying.lots.length > 0 && <span className="hvb-wet">{h.drying.lots.length} {h.drying.lots.length === 1 ? 'lot' : 'lots'} still drying ({num(h.drying.kg)} kg picked)</span>}
          </p>
        )}
        <p className="hvb-sub">{h.lots.length ? `${h.lots.length} ${h.lots.length === 1 ? 'lot' : 'lots'}${counted ? ` and ${counted} counted by the piece` : ''} · last picked ${niceDay(last!)}` : year ? 'Nothing picked yet this year.' : 'Nothing picked yet.'}</p>
        <div className="hvb-months" style={year ? undefined : { gridTemplateColumns: `repeat(${cols.length}, minmax(0, 1fr))` }}
          role="img" aria-label={`Kilos picked each ${year ? `month of ${year}` : 'year'}: ${months.map((m, i) => `${cols[i].name} ${num(m.kg)}`).join(', ')}`}>
          {months.map((m, i) => (
            <span key={cols[i].key} className={`hvb-m${i === thisMonth ? ' now' : ''}${m.lots ? ' has' : ''}`} title={`${cols[i].name}: ${m.lots ? `${num(m.kg)} kg in ${m.lots} ${m.lots === 1 ? 'lot' : 'lots'}` : 'nothing picked'}`}>
              <i style={{ height: m.kg ? `${Math.max(8, (100 * m.kg) / peak)}%` : undefined }} />
              <em>{cols[i].label}</em>
            </span>
          ))}
        </div>
      </article>

      <article className="fcard hvb hvb-crops">
        <span className="eyebrow">What came in</span>
        {crops.length ? <>
          <b className="hvb-name">{crops[0].crop}</b>
          <p className="hvb-sub">{num(crops[0].kg)} kg picked{crops[0].dry_kg != null ? ` (${num(crops[0].dry_kg, 2)} kg once dried)` : ''} · {crops.length === 1 ? (year ? `all of ${year}’s harvest` : 'all of the harvest') : `${pct(crops[0].kg)}% of the harvest`}</p>
          {shown.length > 1 && (
            <>
              <div className="hvb-share" role="img" aria-label={shown.map((c) => `${c.crop} ${pct(c.kg)}%`).join(', ')}>
                {shown.map((c, i) => <i key={c.crop} style={{ flexGrow: c.kg, background: SERIES[i] }} title={`${c.crop}: ${num(c.kg)} kg, ${pct(c.kg)}%`} />)}
              </div>
              <ul className="hvb-legend">
                {shown.map((c, i) => <li key={c.crop}><i style={{ background: SERIES[i] }} />{c.crop}<b>{num(c.kg)} kg</b><small>{pct(c.kg)}%</small></li>)}
              </ul>
            </>
          )}
          {biggest && (
            <ul className="hvb-facts">
              <li><span>Biggest picking</span><b>{num(biggest.weight_kg)} kg</b><small>{biggest.crop}, {niceDay(biggest.day)}</small></li>
              {plantsNamed > 0 && <li><span>Plants picked</span><b>{plantsNamed}</b><small>named in the harvests</small></li>}
            </ul>
          )}
          {h.drying.kept.length > 0 && (
            <ul className="hvb-facts">
              {h.drying.kept.slice(0, 2).map((k) => (
                <li key={k.crop} title={`${num(k.dry_kg, 2)} kg dry from ${num(k.fresh_kg)} kg picked, in ${k.lots} ${k.lots === 1 ? 'lot' : 'lots'} with both weights`}>
                  <span>{k.crop} dried to</span><b>{k.kept_pct}%</b><small>of its weight, from {k.lots} {k.lots === 1 ? 'lot' : 'lots'}</small>
                </li>
              ))}
            </ul>
          )}
          {fates.length > 0 && (
            <div className="hvb-fates">
              <span className="hvb-k">Where it went</span>
              {fates.map(([f, x]) => (
                <span key={f} className="hvb-fate">{FATE[f]?.[0] ?? '•'} {FATE[f]?.[1] ?? cap(f)}{' '}
                  {[x.kg ? <b key="k">{num(x.kg)} kg</b> : null, x.dry ? <b key="d">{num(x.dry, 2)} kg dry</b> : null,
                    x.wet ? <span key="w" className="hvb-wet">{num(x.wet)} kg drying</span> : null].filter(Boolean).flatMap((n, i) => (i ? [' + ', n] : [n]))}
                </span>
              ))}
            </div>
          )}
        </> : <p className="hvb-sub">Nothing weighed yet. Each harvest you add shows here, by crop.</p>}
      </article>

      <article className="fcard hvb hvb-land">
        <span className="eyebrow">{blocks.length > 1 ? 'Best for its size' : 'From the land'}</span>
        {best ? <>
          <b className="hvb-name">{best.crop} <span>in {best.area}</span></b>
          {inBlock > 0
            ? <p className="hvb-sub"><b>{num(best.kg)} kg</b> picked from <b>{picked || 'some'}</b> of its <b>{inBlock}</b> {best.crop} {inBlock === 1 ? 'plant' : 'plants'}{picked && picked < inBlock ? ' so far' : ''}.</p>
            : <p className="hvb-sub"><b>{num(best.kg)} kg</b> picked there.</p>}
          {dots && (
            <div className="hvb-dots" role="img" aria-label={`${picked} of ${inBlock} plants picked`}>
              {Array.from({ length: inBlock }, (_, i) => <i key={i} className={i < picked ? 'on' : ''} />)}
            </div>
          )}
          {!dots && inBlock > 0 && <div className="hvb-share one"><i style={{ flexGrow: Math.max(picked, 0.5), background: SERIES[3] }} /><i style={{ flexGrow: Math.max(inBlock - picked, 0) }} className="rest" /></div>}
          {top && <p className="hvb-note">🌱 {top.name} gave the most: {num(top.kg)} kg.</p>}
          {rate && (
            <p className="hvb-rate">
              As a rate over the whole block{best.ha ? ` (${land(best.ha * 10000, u.area)})` : ''}: <b>{rate}</b>{best.kg_per_plant != null && inBlock > 1 ? <>, or <b>{num(best.kg_per_plant, 2)} kg a plant</b></> : null}.
              {' '}For comparing blocks and years, not what was picked.
            </p>
          )}
        </> : <p className="hvb-sub">Give a harvest its block and plants, and this shows what the land gave: how many plants were picked, and the rate to compare blocks and years.</p>}
      </article>
    </section>
  )
}

/** A photo of the harvest. If the phone wrote down when and where it was taken, offer that day and the plant it was
 * taken beside (within 25 m, of the crop if one is chosen). Read in the app; nothing leaves the computer. */
function HarvestPhoto({ file, setFile, d, set, plants, spots }: {
  file: File | null; setFile: (f: File | null) => void; d: Record<string, unknown>; set: (p: Record<string, unknown>) => void
  plants: { uid: string; name: string; kind: string; area_uid: string | null }[]; spots: Map<string, [number, number]>
}) {
  const [facts, setFacts] = useState<PhotoFacts>({})
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (!file) { setFacts({}); setUrl(null); return }
    const u = URL.createObjectURL(file); setUrl(u)
    file.arrayBuffer().then((b) => setFacts(readPhotoFacts(new Uint8Array(b)))).catch(() => setFacts({}))
    return () => URL.revokeObjectURL(u)
  }, [file])
  const day = facts.taken?.slice(0, 10)
  const chosen = Array.isArray(d.plants) ? (d.plants as string[]) : []
  const crop = String(d.crop ?? '').trim().toLowerCase()
  const near = useMemo(() => {
    if (facts.lat == null || facts.lon == null) return null
    let best: { p: (typeof plants)[number]; m: number } | null = null
    for (const p of plants) {
      if (crop && p.kind.toLowerCase() !== crop) continue
      const at = spots.get(p.uid); if (!at) continue
      const dx = (at[0] - facts.lon) * 111320 * Math.cos((facts.lat * Math.PI) / 180), dy = (at[1] - facts.lat) * 110540
      const m = Math.hypot(dx, dy)
      if (m <= 25 && (!best || m < best.m)) best = { p, m }
    }
    return best
  }, [facts, plants, spots, crop])
  return (
    <div className="hv-photo">
      <label className="mf-file">A photo of the harvest (optional)
        <input type="file" accept="image/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      {url && <img src={url} alt="" />}
      {file && (day || near) && (
        <div className="hv-hints">
          {day && day !== d.day && <button type="button" className="ghost small" onClick={() => set({ day })}>Picked on the photo's day: {niceDay(day)}</button>}
          {near && !chosen.includes(near.p.uid) && <button type="button" className="ghost small" onClick={() => set({ plants: [...chosen, near.p.uid], ...(d.crop ? {} : { crop: near.p.kind }), ...(d.area_uid ? {} : { area_uid: near.p.area_uid }) })}>
            Taken {Math.round(near.m)} m from {near.p.name}: add it</button>}
        </div>
      )}
      {file && facts.lat == null && <small>The photo doesn't say where it was taken (photos sent through WhatsApp lose it).</small>}
    </div>
  )
}

// ------------------------------------------------------------------ stock
type Item = BookRow & { name: string; unit?: string; category?: string; reorder_at?: number; have: number; bought: number; made: number; used: number; unit_cost: number | null; low: boolean; counted_on: string | null; bills: number
  moves: { uid: string; day: string; qty: number; why: string; notes?: string }[] }
type Stock = { items: Item[]; low: string[]; how: string }

export function StockPage({ settings, live }: { settings: Settings; live: boolean }) {
  const { data: s, err, load } = useWork<Stock>(settings, 'stock')
  const [bump, setBump] = useState(0)
  const places = usePlaces(settings, bump)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  const [move, setMove] = useState<Record<string, unknown> | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep stock.</p></div>
  if (!s) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const itemFields: Field[] = [
    { key: 'name', label: 'Item', required: true, placeholder: 'Neem cake', hint: 'Bills whose "what" names it are counted in by themselves.' },
    { key: 'unit', label: 'Unit', placeholder: 'kg, litres, bags' }, { key: 'category', label: 'Kind', type: 'select', choices: ['Manure and compost', 'Organic sprays', 'Seeds and plants', 'Fertiliser', 'Pest control', 'Animal feed', 'Fuel and power', 'Other'].map((c) => [c, c]) },
    { key: 'organic', label: 'Organic status', type: 'select', choices: [['certified', 'Certified organic'], ['allowed', 'Allowed in organic'], ['unsure', 'Organic? not checked']] },
    { key: 'reorder_at', label: 'Warn me below', type: 'number' }, { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const moveFields: Field[] = [
    { key: 'item_uid', label: 'Item', type: 'stock', required: true }, { key: 'day', label: 'Day', type: 'date', required: true },
    { key: 'why', label: 'What happened', type: 'select', required: true, choices: [['used', 'Used on the farm'], ['made', 'Made on the farm (compost, jeevamrutham)'], ['counted', 'Counted: this is what\'s there now'], ['lost', 'Lost or spoilt'], ['bought', 'Came in without a bill']] },
    { key: 'qty', label: 'How much', type: 'number', required: true, hint: 'In the item\'s own unit.' }, { key: 'area_uid', label: 'On which block', type: 'area' },
    { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  return (
    <div className="page stock">
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Stock</p><h1 className="serif">What's in the store, as it's bought, made and used.</h1></div>
        <div className="row no-print"><button className="primary" onClick={() => setMove({ day: today(), why: 'used' })}>Record use</button><button className="ghost" onClick={() => setForm({})}>Add an item</button></div>
      </div>
      {s.low.length > 0 && <p className="banner warn">Running low: {s.low.join(', ')}.</p>}
      {form && <RecordForm settings={settings} kind="stock_items" fields={itemFields} places={places} start={form} title={form.uid ? `Change ${String(form.name)}` : 'An item kept in stock'}
        onDone={() => { setForm(null); setBump((b) => b + 1); load() }} onCancel={() => setForm(null)} />}
      {move && <RecordForm settings={settings} kind="stock_moves" fields={moveFields} places={places} start={move} title="Stock used, made or counted"
        onDone={() => { setMove(null); load() }} onCancel={() => setMove(null)} />}
      {s.items.length === 0 ? <section className="fcard empty-state"><p className="serif">Nothing kept in stock yet.</p><p className="hint">Add the inputs you keep (neem cake, cow dung, jeevamrutham, seed). What the bills buy is counted in; record what you use and make.</p></section> : (
        <section className="stock-grid">
          {s.items.map((i) => (
            <div key={i.uid} className={`fcard stock-card ${i.low ? 'low' : ''}`}>
              <div className="cardhead"><h3 className="serif">{i.name}</h3><span className="hint">{i.category ?? ''}</span></div>
              <b className="have">{num(i.have)} <small>{i.unit ?? ''}</small></b>
              <small>{num(i.bought)} bought ({i.bills} bill{i.bills === 1 ? '' : 's'}) · {num(i.made)} made · {num(i.used)} used{i.counted_on ? ` · counted ${niceDay(i.counted_on)}` : ''}</small>
              {i.unit_cost != null && <small>{inr(i.unit_cost)} a {i.unit ?? 'unit'} on the bills</small>}
              {i.low && <span className="tag warn">Below {num(i.reorder_at)}</span>}
              <div className="row no-print">
                <button className="ghost small" onClick={() => setMove({ item_uid: i.uid, day: today(), why: 'used' })}>Use</button>
                <button className="ghost small" onClick={() => setMove({ item_uid: i.uid, day: today(), why: 'made' })}>Made</button>
                <button className="ghost small" onClick={() => setMove({ item_uid: i.uid, day: today(), why: 'counted', qty: i.have })}>Count</button>
                <button className="ghost small" onClick={() => setOpen(open === i.uid ? null : i.uid)}>{open === i.uid ? 'Hide' : 'History'}</button>
                <button className="ghost small" onClick={() => setForm({ ...i })}>Edit</button>
              </div>
              {open === i.uid && <ul className="moves">{i.moves.length ? i.moves.map((m) => <li key={m.uid}>{niceDay(m.day)}: {m.why} {num(Math.abs(m.qty))} {i.unit ?? ''}{m.notes ? ` · ${m.notes}` : ''}
                <button className="ghost small" onClick={() => removeRecord(settings, 'stock_moves', m.uid, 'this entry', load)}>×</button></li>) : <li className="hint">Only bills so far.</li>}</ul>}
            </div>
          ))}
        </section>
      )}
      <p className="hint">{s.how}</p>
    </div>
  )
}

// ------------------------------------------------------------------ nursery
type Batch = BookRow & { code: string; crop: string; variety?: string; method?: string; started_on?: string; started_count?: number; alive_count?: number; planted_count: number; status: string; left: number; survival_pct: number | null; ready_on?: string
  plantings: { uid: string; count: number; planted_on: string; area: string | null }[] }
type Nursery = { batches: Batch[]; methods: string[]; statuses: string[]; totals: { batches: number; plants: number; ready: number; planted_out: number } }

export function NurseryPage({ settings, live }: { settings: Settings; live: boolean }) {
  const { data: n, err, load } = useWork<Nursery>(settings, 'nursery')
  const places = usePlaces(settings)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  const [busy, setBusy] = useState(false)
  const [out, setOut] = useState<{ b: Batch; count: number; area_uid: string; day: string } | null>(null)
  const [msg, setMsg] = useState('')
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep the nursery.</p></div>
  if (!n) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const fields: Field[] = [
    { key: 'crop', label: 'What', type: 'crop', required: true }, { key: 'variety', label: 'Variety' },
    { key: 'method', label: 'Raised from', type: 'select', choices: n.methods.map((m) => [m, cap(m)]) },
    { key: 'started_on', label: 'Started on', type: 'date' }, { key: 'started_count', label: 'How many started', type: 'number', step: '1' },
    { key: 'alive_count', label: 'How many alive now', type: 'number', step: '1' }, { key: 'status', label: 'State', type: 'select', choices: n.statuses.map((s) => [s, cap(s)]) },
    { key: 'ready_on', label: 'Ready to plant from', type: 'date' }, { key: 'species_uid', label: 'Species', type: 'species' },
    { key: 'mother_uid', label: 'Mother plant (cuttings, grafts)', type: 'mother' }, { key: 'source', label: 'Seed or material from', placeholder: 'Own tree, neighbour, nursery' },
    { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const t = n.totals
  return (
    <div className="page nursery">
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Nursery</p><h1 className="serif">Seedlings, cuttings and grafts, until they go out to the field.</h1></div>
        <div className="row no-print"><button className="primary" onClick={() => setForm({ started_on: today(), status: 'growing', method: 'seed' })}>Start a batch</button></div>
      </div>
      <section className="money-top">
        <Tile label="Growing" value={num(t.plants, 0)} sub={`in ${t.batches} batch${t.batches === 1 ? '' : 'es'}`} />
        <Tile label="Ready to plant" value={num(t.ready, 0)} tone={t.ready ? 'in' : undefined} />
        <Tile label="Planted out" value={num(t.planted_out, 0)} sub="now plants on the farm" tone="ok" />
      </section>
      {msg && <p className="hint">{msg}</p>}
      {form && <RecordForm settings={settings} kind="nursery_batches" fields={fields} places={places} start={form} title={form.uid ? `Change batch ${String(form.code)}` : 'A nursery batch'}
        onDone={() => { setForm(null); load() }} onCancel={() => setForm(null)} />}
      {out && (
        <form className="fcard money-form" onSubmit={(e) => {
          e.preventDefault()
          if (busy) return          // a second press would plant them out twice
          setBusy(true)
          plantOut(settings, out.b.uid, { count: out.count, area_uid: out.area_uid, day: out.day }).then(() => { setMsg(`${out.count} ${out.b.crop} planted out: they're on the farm now, with the batch as their source.`); setOut(null); load() }).catch((x: Error) => setMsg(x.message)).finally(() => setBusy(false))
        }}>
          <h3 className="serif">Plant out from {out.b.code}: {out.b.crop}</h3>
          <div className="mf-grid">
            <label>How many<input type="number" min={1} max={out.b.left} required value={out.count} onChange={(e) => setOut({ ...out, count: Number(e.target.value) })} /><small>{out.b.left} left in the batch.</small></label>
            <label>Into which block<select required value={out.area_uid} onChange={(e) => setOut({ ...out, area_uid: e.target.value })}><option value="">Pick a block</option>{places?.areas.map((a) => <option key={a.uid} value={a.uid}>{a.name}</option>)}</select></label>
            <label>On<input type="date" required value={out.day} onChange={(e) => setOut({ ...out, day: e.target.value })} /></label>
          </div>
          <div className="mf-actions"><button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Plant them out'}</button><button type="button" className="ghost" onClick={() => setOut(null)}>Cancel</button></div>
        </form>
      )}
      {n.batches.length === 0 ? <section className="fcard empty-state"><p className="serif">No batches yet.</p><p className="hint">Start one when you sow seed or set cuttings. Planting out makes them plants on the farm, keeping where they came from.</p></section> : (
        <section className="stock-grid">
          {n.batches.map((b) => (
            <div key={b.uid} className={`fcard stock-card nb-${b.status}`}>
              <div className="cardhead"><h3 className="serif">{b.crop}{b.variety ? ` · ${b.variety}` : ''}</h3><span className="tag">{b.code}</span></div>
              <b className="have">{b.left} <small>left of {b.started_count ?? '?'}</small></b>
              <small>{cap(b.method ?? 'raised')}, started {niceDay(b.started_on)} · {cap(b.status)}{b.survival_pct != null ? ` · ${b.survival_pct}% alive` : ''}{b.ready_on ? ` · ready ${niceDay(b.ready_on)}` : ''}</small>
              {b.plantings.length > 0 && <small>Out: {b.plantings.map((p) => `${p.count} to ${p.area ?? 'a spot'} (${niceDay(p.planted_on)})`).join('; ')}</small>}
              <div className="row no-print">
                {b.left > 0 && <button className="ghost small" onClick={() => setOut({ b, count: b.left, area_uid: '', day: today() })}>Plant out</button>}
                <button className="ghost small" onClick={() => setForm({ ...b })}>Update</button>
                <button className="ghost small" onClick={() => removeRecord(settings, 'nursery_batches', b.uid, `batch ${b.code}`, load)}>Delete</button>
              </div>
            </div>
          ))}
        </section>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ work and labour
type Day = BookRow & { in?: Record<string, string[]>; day: string; who?: string; days?: number; hours?: number; task?: string; area?: string; areas?: string[]; crop?: string; wage?: number; paid?: number; worker_uid?: string; media?: RecordMedia[] }
type Tally = { name: string; days: number; cost: number; unpaid: number }
type Worker = BookRow & { name: string; role?: string; day_wage?: number; active?: number; gender?: string | null; photo?: Face | null
  year?: { days: number; paid: number; last_day: string | null; photos: number; task: string | null } }
type Labour = { days: Day[]; workers: Worker[]; tasks: string[]; by_gender: Tally[]; day_pay: Record<string, number>
  by_person: Tally[]; by_task: Tally[]; by_area: Tally[]; by_crop: Tally[]; by_month: Tally[]
  totals: { days: number; register: number; other_bills: number; all: number; unpaid: number; people: number }; how: string }

const TASK_ICON: Record<string, string> = { weeding: '🌾', planting: '🌱', harvest: '🧺', pruning: '✂️', spraying: '💦', watering: '💧',
  mulching: '🍂', manure: '🪣', building: '🧱', fencing: '🪵', nursery: '🪴', repairs: '🔧', other: '🛠️' }
const taskIcon = (t?: string | null) => (t ? TASK_ICON[t] ?? '🛠️' : '')
const ROLE_ICON: [RegExp, string][] = [[/tractor|driver/i, '🚜'], [/mason|build|carpent/i, '🧱'], [/cook|kitchen/i, '🍲'], [/garden|nursery/i, '🌿'],
  [/guard|watch/i, '🔦'], [/cow|cattle|dairy|goat|animal|herd/i, '🐄'], [/bee/i, '🐝'], [/hand|labour|worker|helper/i, '🌱']]
const roleIcon = (r?: string) => ROLE_ICON.find(([re]) => re.test(r ?? ''))?.[1] ?? '🧑‍🌾'
const GENDER: Record<string, [string, string]> = { woman: ['♀', 'Woman'], man: ['♂', 'Man'], other: ['⚥', 'Other'] }
const GENDER_GROUP: Record<string, [string, string]> = { Women: ['♀', '#2f7d4f'], Men: ['♂', '#c2702a'], Other: ['⚥', '#3f6fb5'], 'Not said': ['?', '#b9c2bb'] }
const hue = (s: string) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7)

/** The year at a glance: four tiles that count up as they open, each with its own small picture. */
function LabourTiles({ L, year }: { L: Labour; year: number }) {
  const t = L.totals
  const days = useCountUp(t.days), cost = useCountUp(t.all), owed = useCountUp(t.unpaid)
  const byMonth = Array.from({ length: 12 }, (_, i) => L.by_month.find((m) => m.name === `${year}-${String(i + 1).padStart(2, '0')}`)?.days ?? 0)
  const top = Math.max(...byMonth, 0.001)
  const tasks = L.by_task.filter((x) => x.cost > 0).slice(0, 5)
  const taskAll = tasks.reduce((n, x) => n + x.cost, 0) || 1
  const paid = t.register ? Math.max(0, Math.min(1, 1 - t.unpaid / t.register)) : 1
  const R = 22, C = 2 * Math.PI * R
  const g = L.by_gender.filter((x) => x.days > 0)
  const gAll = g.reduce((n, x) => n + x.days, 0) || 1
  const known = g.some((x) => x.name !== 'Not said')
  const tenth = (x: number) => (Math.round(x * 10) / 10).toLocaleString()
  return (
    <section className="lt-row">
      <div className="fcard lt lt-days">
        <span className="lt-ic" aria-hidden>📅</span>
        <span className="eyebrow">Days worked</span>
        <b>{tenth(days)}</b>
        <small>by {t.people} {t.people === 1 ? 'person' : 'people'}</small>
        <div className="lt-months" role="img" aria-label={`Days worked each month: ${byMonth.map((d, i) => `${MONTHS[i]} ${tenth(d)}`).join(', ')}`}>
          {byMonth.map((d, i) => <span key={i} title={`${MONTHS[i]}: ${tenth(d)} days`}><i style={{ height: `${d ? Math.max(8, (d / top) * 100) : 0}%`, animationDelay: `${i * 40}ms` }} /><em>{MONTHS[i][0]}</em></span>)}
        </div>
      </div>
      <div className="fcard lt lt-cost">
        <span className="lt-ic lt-coin" aria-hidden>💰</span>
        <span className="eyebrow">Labour cost</span>
        <b>{inr(cost)}</b>
        <small>{t.other_bills ? `${inr(t.other_bills)} of it from labour bills` : 'all from the work register'}</small>
        {tasks.length > 0 && <>
          <div className="lt-stack" role="img" aria-label={`By work: ${tasks.map((x) => `${x.name} ${inr(x.cost)}`).join(', ')}`}>
            {tasks.map((x, i) => <i key={x.name} title={`${cap(x.name)}: ${inr(x.cost)}`} style={{ flexGrow: x.cost / taskAll, animationDelay: `${i * 90}ms`, background: `hsl(${28 + i * 34} 55% ${52 + i * 4}%)` }} />)}
          </div>
          <span className="lt-keys">{tasks.slice(0, 3).map((x) => <span key={x.name}>{taskIcon(x.name)} {cap(x.name)}</span>)}</span>
        </>}
      </div>
      <div className={`fcard lt lt-owed ${t.unpaid ? 'warn' : 'ok'}`}>
        <span className={`lt-ic ${t.unpaid ? '' : 'lt-pop'}`} aria-hidden>{t.unpaid ? '⏳' : '✅'}</span>
        <span className="eyebrow">Still to pay</span>
        <b>{inr(owed)}</b>
        <small>{t.unpaid ? 'marked not paid yet' : 'everyone is paid'}</small>
        <svg className="lt-ring" viewBox="0 0 56 56" role="img" aria-label={`${Math.round(paid * 100)}% of the register paid`}>
          <circle cx="28" cy="28" r={R} className="lt-ring-bg" />
          <circle cx="28" cy="28" r={R} className="lt-ring-fg" strokeDasharray={C} style={{ strokeDashoffset: C * (1 - paid) }} transform="rotate(-90 28 28)" />
          <text x="28" y="32" textAnchor="middle">{Math.round(paid * 100)}%</text>
        </svg>
      </div>
      <div className="fcard lt lt-who">
        <span className="lt-ic" aria-hidden>👥</span>
        <span className="eyebrow">Who did the work</span>
        {known ? <>
          <div className="lt-gbar" role="img" aria-label={g.map((x) => `${x.name} ${Math.round((x.days / gAll) * 100)}% of the days`).join(', ')}>
            {g.map((x, i) => <i key={x.name} style={{ flexGrow: x.days / gAll, background: GENDER_GROUP[x.name]?.[1], animationDelay: `${i * 90}ms` }} title={`${x.name}: ${tenth(x.days)} days`} />)}
          </div>
          <span className="lt-keys">{g.map((x) => <span key={x.name}><b>{GENDER_GROUP[x.name]?.[0]}</b> {x.name} {Math.round((x.days / gAll) * 100)}%</span>)}</span>
          {Object.keys(L.day_pay).length > 0 && <small>A day's pay: {Object.entries(L.day_pay).map(([k, v]) => `${k.toLowerCase()} ${inr(v)}`).join(' · ')}</small>}
        </> : <small>Add each person's gender (Edit on their card) to see who did the work and what a day's pay was.</small>}
      </div>
    </section>
  )
}

/** The last change of day wage, once there has been one: "Up from ₹400 on 1 Jan 2026". */
function lastRaise(w: Worker) {
  const rates = ((w.attrs?.rates ?? []) as { from: string | null; wage: number }[]).filter((r) => r && r.wage != null)
  const cur = rates[rates.length - 1], prev = rates[rates.length - 2]
  if (!cur?.from || !prev) return null
  return `${cur.wage >= prev.wage ? '⬆ Up' : '⬇ Down'} from ${inr(prev.wage)} on ${niceDay(cur.from)}`
}

/** The people who work here, each with their year: days, pay, last day, usual work and photos. */
function People({ L, year, settings, onEdit, onDay, onPhoto }: { L: Labour; year: string; settings: Settings; onEdit: (w: Worker) => void; onDay: (w: Worker) => void; onPhoto: (w: Worker, f: File) => void }) {
  const most = Math.max(...L.workers.map((w) => w.year?.days ?? 0), 0.001)
  return (
    <section className="fcard"><div className="cardhead"><h2 className="serif">People</h2><span className="hint">{L.workers.filter((w) => w.active).length} working here now</span></div>
      <ul className="lp-people">{L.workers.map((w, i) => {
        const y = w.year, g = w.gender ? GENDER[w.gender] : null
        return (
          <li key={w.uid} className={`lp-card ${w.active ? '' : 'gone'}`} style={{ ['--i' as string]: i, ['--h' as string]: hue(w.name) }}>
            <div className="lp-top">
              <label className="lp-av" title={w.photo ? `Change the photo of ${w.name}` : `Add a photo of ${w.name}, so everyone knows who is who`}>
                <Avatar name={w.name} gender={w.gender} photo={w.photo} settings={settings} />
                {g && <span className="lp-g" title={g[1]}>{g[0]}</span>}
                <span className="lp-cam" aria-hidden>📷</span>
                <input type="file" accept="image/*" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) onPhoto(w, f) }} />
              </label>
              <span className="lp-who"><b>{w.name}</b><small>{roleIcon(w.role)} {w.role || 'Works here'}{g ? ` · ${g[1]}` : ''}</small></span>
              {w.day_wage != null && <span className="lp-wage">{inr(w.day_wage)}<small>a day</small></span>}
            </div>
            {lastRaise(w) && <small className="lp-raise">{lastRaise(w)}</small>}
            <div className="lp-year">
              <span><b>{num(y?.days ?? 0)}</b> {y?.days === 1 ? 'day' : 'days'} in {year}</span>
              <span><b>{inr(y?.paid ?? 0)}</b> paid</span>
              {(y?.photos ?? 0) > 0 && <span>📷 <b>{y!.photos}</b></span>}
            </div>
            <span className="lp-share" aria-hidden><i style={{ width: `${((y?.days ?? 0) / most) * 100}%` }} /></span>
            <small className="lp-last">{y?.last_day ? <>Last worked {niceDay(y.last_day)}{y.task ? <>, mostly {taskIcon(y.task)} {y.task}</> : null}</> : w.active ? `No days in ${year} yet` : 'Not working here now'}</small>
            <div className="lp-act">
              {!!w.active && <button className="ghost small" onClick={() => onDay(w)}>＋ A day</button>}
              <button className="ghost small" onClick={() => onEdit(w)} aria-label={`Edit ${w.name}`}>✎ Edit</button>
            </div>
          </li>
        )
      })}</ul>
    </section>
  )
}

/** Their photo in the person form: the face as it is now, or the photo picked, sent once the person is saved. */
function PersonPhoto({ d, file, setFile, settings }: { d: Record<string, unknown>; file: File | null; setFile: (f: File | null) => void; settings: Settings }) {
  const url = useMemo(() => (file ? URL.createObjectURL(file) : null), [file])
  useEffect(() => () => { if (url) URL.revokeObjectURL(url) }, [url])
  const name = String(d.name ?? '')
  const gender = (d.gender as string | null) ?? (d.attrs as Record<string, unknown> | undefined)?.gender as string | null
  return (
    <div className="wide lp-photo-pick">
      <span className="lp-av big">{url ? <img className="face photo" src={url} alt="" width={72} height={72} />
        : d.uid ? <Avatar name={name} gender={gender} photo={d.photo as Face | null} settings={settings} size={72} /> : <DrawnFace seed={name} gender={gender} size={72} />}</span>
      <span>
        <label className="ghost small lp-ph-add2">📷 {file || d.photo ? 'Choose another photo' : 'Add their photo'}
          <input type="file" accept="image/*" hidden onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = '' }} /></label>
        {file && <button type="button" className="ghost small" onClick={() => setFile(null)}>Keep the face as it is</button>}
        <small>So everyone knows who is who. Without one, a face is drawn for them. The photo stays on this farm's file.</small>
      </span>
    </div>
  )
}

/** Photos of the day's work, picked in the form and sent once the day is saved. */
function WorkPhotos({ files, setFiles }: { files: File[]; setFiles: (f: File[]) => void }) {
  const urls = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files])
  useEffect(() => () => urls.forEach((u) => URL.revokeObjectURL(u)), [urls])
  return (
    <div className="wide lp-photos">
      <span>Photos of the work</span>
      <div className="lp-ph-row">
        {urls.map((u, i) => <span key={u} className="lp-ph">{files[i]?.type.startsWith('video') ? <video src={u} muted /> : <img src={u} alt="" />}
          <button type="button" aria-label="Remove this photo" onClick={() => setFiles(files.filter((_, j) => j !== i))}>×</button></span>)}
        <label className="lp-ph-add">📷 {files.length ? 'Add more' : 'Add photos'}
          <input type="file" accept="image/*,video/*" multiple hidden onChange={(e) => { setFiles([...files, ...Array.from(e.target.files ?? [])]); e.target.value = '' }} /></label>
      </div>
      <small>Kept with the day, and shown in the journal on the farm's day for it.</small>
    </div>
  )
}

const FIRST_DAYS = 200

export function LabourPage({ settings, live, onWages }: { settings: Settings; live: boolean; onWages?: () => void }) {
  const [period, setPeriod] = useState<Period>(() => periodOf(String(new Date().getFullYear())))
  const year = period.year
  const { data: L, stale, err, load } = useWork<Labour>(settings, 'labour', { from: period.from, to: period.to })
  const [bump, setBump] = useState(0)
  const places = usePlaces(settings, bump)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  const [person, setPerson] = useState<Record<string, unknown> | null>(null)
  const [files, setFiles] = useState<File[]>([])
  const [face, setFace] = useState<File | null>(null)
  // a person's new photo replaces the old one: one face each
  const setPhoto = async (uid: string, old: Face | null, f: File) => {
    await addBookMedia(settings, 'workers', uid, f)
    if (old) await dropBookMedia(settings, old.uid).catch(() => {})
  }
  const keepFace = async (r: BookRow, was: Record<string, unknown>) => { if (face) await setPhoto(r.uid, (was.photo as Face | null) ?? null, face).catch(noPhoto) }
  // the day's photos go to the day they were chosen for, whether the form closes or goes on to another day
  const keepPhotos = async (r: BookRow) => {
    const failed: string[] = []
    for (const f of files) await addBookMedia(settings, 'work_days', r.uid, f).catch((e: Error) => failed.push(`${f.name}: ${e.message}`))
    if (failed.length) void ask(`The work day is saved, but ${failed.length === 1 ? 'a photo' : `${failed.length} photos`} didn't go with it:\n${failed.join('\n')}`, 'OK')
    fillFarmDays(settings).catch(() => {})     // the journal's farm day for it, with the photos
  }
  const [by, setBy] = useState<'by_person' | 'by_task' | 'by_area' | 'by_crop' | 'by_gender' | 'by_month'>('by_person')
  // the register opens with its newest days; more are drawn from the first scroll in it, and as its end comes near
  const [rows, setRows] = useState(FIRST_DAYS)
  const [pick, setPick] = useState<string | null>(null)      // a bar clicked: its days in the register, and its breakdown
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep the work register.</p></div>
  if (!L) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const dayFields: Field[] = [
    { key: 'day', label: 'Day', type: 'date', required: true }, { key: 'worker_uid', label: 'Who', type: 'worker' },
    { key: 'person', label: 'Or their name', hint: 'For someone who came once.' },
    { key: 'days', label: 'Days', type: 'number', clears: 'hours', hint: '1 for a full day, 0.5 for half.' }, { key: 'hours', label: 'Or hours', type: 'number', clears: 'days' },
    { key: 'task', label: 'On what', type: 'select', choices: L.tasks.map((x) => [x, cap(x)]) },
    { key: 'crop', label: 'For which crop', type: 'crop' },
    { key: 'areas', label: 'Which blocks', type: 'areas', attr: true, wide: true, hint: 'One or several. The days and the pay are shared equally between them in "Where the labour went".' },
    { key: 'wage', label: 'Paid', type: 'number', hint: 'Left empty, their day wage × the days.' }, { key: 'paid', label: 'Paid already', type: 'bool' },
    { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const personFields: Field[] = [{ key: 'name', label: 'Name', required: true }, { key: 'role', label: 'Work they do', placeholder: 'Farm hand, mason, tractor' },
    { key: 'gender', label: 'Gender', type: 'select', choices: [['woman', 'Woman'], ['man', 'Man'], ['other', 'Other']], attr: true, hint: 'For seeing who does the work, and that a day\'s pay is fair.' },
    { key: 'day_wage', label: 'Day wage', type: 'number', hint: 'Changing it never changes days already saved: each keeps what it paid.' },
    { key: 'rate_from', label: 'New wage from', type: 'date', attr: true, hint: 'Only when the wage changes: the day it began. Left empty, it begins today.' },
    { key: 'active', label: 'Still working here', type: 'bool' }, { key: 'notes', label: 'Notes', type: 'notes' }]
  const tally = L[by]
  return (
    <div className={`page labour${stale ? ' reading' : ''}`}>
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Work and labour</p><h1 className="serif">Who worked, on what, where, and what it cost.</h1></div>
        <div className="row no-print"><PeriodPick p={period} set={(p) => { setPeriod(p); setPick(null); setRows(FIRST_DAYS) }} />
          <button className="primary" onClick={() => setForm({ day: today(), days: 1, paid: 1, task: 'weeding' })}>Add a work day</button>
          <button className="ghost" onClick={() => setPerson({ active: 1 })}>Add a person</button>
          {onWages && <button className="ghost" onClick={onWages}>📈 Wages over time</button>}</div>
      </div>
      {stale && <p className="hint page-reading" role="status">{err || `Reading ${period.label}…`}</p>}
      <LabourTiles L={L} year={year} />
      {person && <RecordForm settings={settings} kind="workers" fields={personFields} places={places} start={person} title={person.uid ? `Change ${String(person.name)}` : 'Someone who works on the farm'}
        extra={(d) => <PersonPhoto d={{ ...person, ...d }} file={face} setFile={setFace} settings={settings} />}
        hasFile={!!face} onMoved={async (r, was) => { if (r) await keepFace(r, was); setFace(null) }}
        onDone={async (r) => { await keepFace(r, person); setFace(null); setPerson(null); setBump((b) => b + 1); load() }}
        onCancel={() => { setFace(null); setPerson(null) }} />}
      {form && <RecordForm settings={settings} kind="work_days" fields={dayFields} places={places} start={form} title={form.uid ? 'Change the work day' : 'A work day'}
        extra={() => <WorkPhotos files={files} setFiles={setFiles} />}
        hasFile={files.length > 0} onMoved={async (r) => { if (r) await keepPhotos(r); setFiles([]) }}
        onDone={async (r) => { await keepPhotos(r); setFiles([]); setForm(null); load() }} onCancel={() => { setFiles([]); setForm(null) }} />}
      {L.workers.length > 0 && <People L={L} year={/^\d{4}$/.test(period.key) ? period.key : period.label} settings={settings} onEdit={(w) => setPerson({ ...w })}
        onPhoto={(w, f) => { setPhoto(w.uid, w.photo ?? null, f).then(load).catch((e: Error) => said(`The photo was not saved: ${e.message}`)) }}
        onDay={(w) => setForm({ day: today(), days: 1, paid: 1, task: w.year?.task ?? 'weeding', worker_uid: w.uid })} />}
      {L.days.length > 0 && (() => {
        // the bar clicked: its days, the share of each day that is its (a day on two blocks is half each), and what
        // it was made of: a person's work, or the people behind a work, block, crop, gender or month
        // which bars a day is in: the engine says so; a farm server on an older engine doesn't, so work it out here
        const sex: Record<string, string> = { woman: 'Women', man: 'Men', other: 'Other' }
        const gOf = (d: Day) => sex[String(L.workers.find((w) => w.uid === d.worker_uid)?.gender ?? '')]
        const inOf = (d: Day, k: string): string[] => d.in?.[k] ?? (() => {
          const v = k === 'by_person' ? d.who : k === 'by_task' ? d.task : k === 'by_area' ? d.areas : k === 'by_crop' ? d.crop : k === 'by_gender' ? gOf(d) : d.day.slice(0, 7)
          return Array.isArray(v) ? (v.filter(Boolean).length ? v.filter(Boolean) : ['Not said']) : [v || 'Not said']
        })()
        const mine = pick ? L.days.filter((d) => inOf(d, by).includes(pick)) : L.days
        const share = (d: Day, k: string) => 1 / Math.max(1, inOf(d, k).length)
        const dayN = (d: Day) => d.days ?? (d.hours ? d.hours / 8 : 0)
        const sub = by === 'by_person' ? 'by_task' : 'by_person'
        const parts = new Map<string, { days: number; cost: number }>()
        if (pick) for (const d of mine) for (const n of inOf(d, sub)) {
          const x = parts.get(n) ?? { days: 0, cost: 0 }, f = share(d, by) * share(d, sub)
          x.days += dayN(d) * f; x.cost += (d.wage ?? 0) * f; parts.set(n, x)
        }
        const tot = mine.reduce((a, d) => ({ days: a.days + dayN(d) * share(d, by), cost: a.cost + (d.wage ?? 0) * share(d, by), unpaid: a.unpaid + (d.paid ? 0 : (d.wage ?? 0) * share(d, by)) }), { days: 0, cost: 0, unpaid: 0 })
        const name = (n: string) => sub === 'by_task' && n !== 'Not said' ? `${taskIcon(n)} ${cap(n)}` : n
        return <>
        <section className="frow">
          <div className="fcard"><div className="cardhead"><h2 className="serif">Where the labour went</h2>
            <div className="seg">{([['by_person', 'Person'], ['by_task', 'Work'], ['by_area', 'Block'], ['by_crop', 'Crop'], ['by_gender', 'Gender'], ['by_month', 'Month']] as const).map(([k, l]) => <button key={k} className={by === k ? 'on' : ''} onClick={() => { setBy(k); setPick(null) }}>{l}</button>)}</div></div>
            <Bars rows={tally} value="cost" label="name" fmt={inr} on={pick} onPick={(n) => setPick((p) => p === n ? null : n)} />
            {pick ? (
              <div className="lw-pick" role="status">
                <p><b>{by === 'by_task' && pick !== 'Not said' ? `${taskIcon(pick)} ${cap(pick)}` : pick}</b>: {num(tot.days)} days · {inr(tot.cost)}{tot.unpaid ? <> · <span className="tag warn">{inr(tot.unpaid)} to pay</span></> : null}
                  <button className="ghost small" onClick={() => setPick(null)}>Show everyone</button></p>
                <ul>{[...parts.entries()].sort((a, b) => b[1].cost - a[1].cost || b[1].days - a[1].days).map(([n, x]) => <li key={n}><span>{name(n)}</span><span>{num(x.days)} days</span><b>{inr(x.cost)}</b></li>)}</ul>
                <p className="hint">Its {mine.length === 1 ? 'one day is' : `${mine.length} days are`} in the register below.</p>
              </div>
            ) : <p className="hint">{tally.map((x) => `${x.name}: ${num(x.days)} days`).join(' · ')}{by === 'by_gender' && Object.keys(L.day_pay).length > 0 ? `. A day's pay: ${Object.entries(L.day_pay).map(([k, v]) => `${k.toLowerCase()} ${inr(v)}`).join(', ')}.` : ''} Click a bar for its breakdown and its days.</p>}</div>
        </section>
        <section className="frow">
          <div className="fcard"><div className="cardhead"><h2 className="serif">The register</h2>
            <p className="hint reg-count">{pick ? <>{mine.length} of {L.days.length} work days: <span className="pp-chip">{pick}<button type="button" aria-label="Show every day" onClick={() => setPick(null)}>×</button></span></> : `${L.days.length} work ${L.days.length === 1 ? 'day' : 'days'}, newest first`}</p></div>
            <div className="reg-scroll" onScroll={(e) => { const x = e.currentTarget
              if (rows < mine.length && (rows === FIRST_DAYS || x.scrollTop + x.clientHeight > x.scrollHeight - 3000)) startTransition(() => setRows(rows + 3000)) }}>
            <table className="reg-table"><thead><tr><th>Day</th><th>Who</th><th className="n">Days</th><th>Work</th><th>Block · crop</th><th className="n">Paid</th><th>Photos</th><th /></tr></thead>
              <tbody>{mine.slice(0, rows).map((d) => <tr key={d.uid}><td>{niceDay(d.day)}</td><td>{d.who}</td><td className="n">{d.days != null ? num(d.days) : `${num(d.hours)} h`}</td><td>{d.task ? <>{taskIcon(d.task)} {cap(d.task)}</> : ''}</td>
                <td>{[d.area, d.crop].filter(Boolean).join(' · ')}</td><td className="n">{d.wage != null ? inr(d.wage) : ''}{d.paid ? '' : <span className="tag warn">to pay</span>}</td>
                <td className="hv-media"><MediaStrip settings={settings} kind="work_days" uid={d.uid} media={d.media ?? []} onChange={() => { load(); fillFarmDays(settings).catch(() => {}) }} /></td>
                <td className="ml-act no-print"><button className="ghost small" onClick={() => setForm({ ...d, attrs: { ...(d.attrs ?? {}), areas: d.attrs?.areas ?? (d.area_uid ? [d.area_uid] : []) } })}>Edit</button><button className="ghost small" onClick={() => removeRecord(settings, 'work_days', d.uid, 'this work day', load)}>Delete</button></td></tr>)}</tbody></table></div></div>
        </section>
        </>
      })()}
      {L.days.length === 0 && <section className="fcard empty-state"><p className="serif">No work days in {/^\d{4}$/.test(period.key) ? year : period.label} yet.</p><p className="hint">Add the people who work here with their day wage, then a line for each day's work. The wage goes into Money and bills as labour, with the block and crop it was for.</p></section>}
      <p className="hint">{L.how}</p>
    </div>
  )
}
