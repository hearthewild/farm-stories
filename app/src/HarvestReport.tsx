// Harvests: what shaped them. Each crop's seasons beside what happened in its key windows (the rain, dry spells and
// heat when it flowers or sets fruit, the pollinators and insect-eaters then, the plants' age, their care, what was
// lost), from the engine's harvestwhy.py. The words for "helped" or "against" come from what is known about the crop;
// the page always says how sure it can be, since records show what went together, not proof of cause.
import { useEffect, useState } from 'react'
import { getUnits, inUnits } from './lib/units'
import { getHarvestWhy, type Settings } from './farm'
import { nice, printPage } from './PlantsReport'
import { localDay } from './lib/day'
import type { FarmData, HarvestCropWhy, HarvestFactor, HarvestWhy } from './types'

const EFFECT: Record<HarvestFactor['effect'], [string, string]> = {
  helped: ['✓', 'In its favour'], hurt: ['✗', 'Against it'], mixed: ['~', 'Mixed'], cycle: ['↻', 'The plants\' own cycle'],
  neutral: ['·', 'No clear push'], unknown: ['?', 'Not known yet'],
}
const VERDICT: Record<string, string> = { first: 'First on record', good: 'A good season', poor: 'A poor season', usual: 'About usual' }
/** The headline without the crop and season the heading already gives. */
const lede = (c: HarvestCropWhy) => {
  const t = c.headline.startsWith(`${c.crop}, ${c.focus}: `) ? c.headline.slice(`${c.crop}, ${c.focus}: `.length) : c.headline
  return t.charAt(0).toUpperCase() + t.slice(1)
}
const kg = (x: number) => (x >= 100 ? Math.round(x).toLocaleString('en-IN') : String(Math.round(x * 10) / 10))

/** Kilos picked each season, the season this page is about picked out. One series: no legend, each bar labelled. */
function Seasons({ c }: { c: HarvestCropWhy }) {
  const max = Math.max(...c.seasons.map((s) => s.kg), 0.001)
  return (
    <div className="hw-seasons" role="img" aria-label={`Kilos picked each season: ${c.seasons.map((s) => `${s.label} ${kg(s.kg)} kg`).join(', ')}`}>
      {c.seasons.map((s) => (
        <div key={s.label} className={`hw-season ${s.label === c.focus ? 'on' : ''}`}>
          <span className="hw-bar"><i style={{ height: `${Math.max(4, (s.kg / max) * 100)}%` }} title={`${s.label}: ${kg(s.kg)} kg picked${s.dry_kg ? `, ${kg(s.dry_kg)} kg dry` : ''}`} /></span>
          <b>{kg(s.kg)} kg</b>
          <small>{s.label}</small>
          {s.verdict && <em className={`hw-v v-${s.verdict}`}>{VERDICT[s.verdict]}{s.change_pct != null && s.verdict !== 'first' ? ` (${s.change_pct > 0 ? '+' : ''}${s.change_pct}%)` : ''}</em>}
        </div>
      ))}
    </div>
  )
}

/** Rain in one of the crop's key windows, year by year, with the season this page is about picked out. */
function WindowRain({ c, k }: { c: HarvestCropWhy; k: string }) {
  const w = c.years[k]
  const ys = Object.keys(w?.by_year ?? {}).sort()
  if (ys.length < 2) return null
  const focusYear = String(c.seasons.find((s) => s.label === c.focus)?.year ?? '')
  const max = Math.max(...ys.map((y) => w.by_year[y].rain_mm), 1)
  return (
    <figure className="hw-rain">
      <figcaption>Rain in “{w.label.toLowerCase()}”, each year on record</figcaption>
      <div className="hw-rain-bars">
        {ys.map((y) => (
          <div key={y} className={y === focusYear ? 'on' : ''}>
            <span style={{ width: `${(w.by_year[y].rain_mm / max) * 100}%` }} />
            <b>{y}</b><em>{inUnits(`${Math.round(w.by_year[y].rain_mm)} mm`, getUnits())}</em>
          </div>
        ))}
      </div>
    </figure>
  )
}

function Crop({ c }: { c: HarvestCropWhy }) {
  const focus = c.seasons.find((s) => s.label === c.focus)
  const rainKeys = Object.keys(c.years)
  return (
    <section className="hw-crop">
      <h2 className="serif">{c.crop} <span>{c.focus}</span></h2>
      <p className="hw-lede">{lede(c)}</p>
      <div className="hw-top">
        <Seasons c={c} />
        {focus && (
          <ul className="hw-facts">
            <li><b>{focus.lots}</b> {focus.lots === 1 ? 'picking' : 'pickings'}, {nice(focus.first)}{focus.last !== focus.first ? ` to ${nice(focus.last)}` : ''}</li>
            {focus.dry_kg != null && <li><b>{kg(focus.dry_kg)} kg</b> once dried</li>}
            {focus.plants > 0 && <li><b>{focus.plants}</b> {c.crop.toLowerCase()} plants{focus.bearing != null ? `, ${focus.bearing} of bearing age` : ''}</li>}
            {focus.per_plant != null && <li><b>{kg(focus.per_plant)} kg</b> a {focus.bearing ? 'bearing ' : ''}plant</li>}
          </ul>
        )}
      </div>
      <h3>What the season was like</h3>
      <div className="hw-factors">
        {c.factors.map((f) => (
          <article key={f.key} className={`hw-f e-${f.effect}`}>
            <header><i aria-hidden>{f.icon}</i><b>{f.title}</b><span className="hw-e"><span aria-hidden>{EFFECT[f.effect][0]}</span> {EFFECT[f.effect][1]}</span></header>
            <p>{f.value}</p>
            {f.compare && <p className="hw-cmp">{f.compare}</p>}
            {f.why && <p className="hw-why"><b>What's known:</b> {f.why}</p>}
          </article>
        ))}
      </div>
      {rainKeys.map((k) => <WindowRain key={k} c={c} k={k} />)}
      {c.cycle && <p className="hw-cycle"><b>↻ A natural cycle?</b> {c.cycle}</p>}
      <div className="hw-two">
        <div>
          <h3>How sure</h3>
          <p>{c.sure}</p>
          {(c.about.pollinated || c.about.bearing || c.about.alternate) && <>
            <h3>About {c.crop.toLowerCase()}</h3>
            <ul>{[c.about.pollinated, c.about.bearing, c.about.alternate].filter(Boolean).map((t) => <li key={t}>{t}</li>)}</ul>
            {c.about.source && <p className="hw-src">From {c.about.source}.</p>}
          </>}
        </div>
        <div>
          <h3>To learn more next season, write down</h3>
          <ul className="hw-learn">{c.learn.map((t) => <li key={t}>☐ {t}</li>)}</ul>
        </div>
      </div>
    </section>
  )
}

export function HarvestReport({ data, settings }: { data: FarmData; settings: Settings }) {
  const [h, setH] = useState<HarvestWhy | null>(null)
  const [err, setErr] = useState('')
  const [showName, setShowName] = useState(false)
  useEffect(() => { getHarvestWhy(settings).then((x) => { setH(x); setErr('') }).catch((e: Error) => setErr(e.message)) }, [settings])
  return (
    <>
      <section className="report-controls no-print rp-opts">
        <div className="custom">
          <label className="check"><input type="checkbox" checked={showName} onChange={(e) => setShowName(e.target.checked)} /> Show the farm's name</label>
          <button className="solid" onClick={printPage}>Save as PDF</button>
        </div>
        <p className="hint">Every crop in the harvest book, its latest season first, beside the weather station, the microphone, iNaturalist, the plants' ages and the care written down. The more seasons are recorded, the more this can tell.</p>
        {err && <p className="err">{err}</p>}
      </section>
      {!h ? (!err && <p className="hint">Looking through the seasons…</p>) : (
        <article className="report harvest-report">
          <header className="r-head">
            <span className="mark" aria-hidden>🧺</span>
            <div>
              <p className="eyebrow">{showName && data.farm ? data.farm : 'Our farm'} · Farm Stories</p>
              <h1 className="serif">What shaped the harvest</h1>
              <p className="hint">As of {nice(localDay())}. Weather on record: {h.weather_years.length ? `${h.weather_years[0]} to ${h.weather_years[h.weather_years.length - 1]}` : 'none yet'}.</p>
            </div>
          </header>
          {h.crops.length === 0
            ? <p className="hw-lede">Nothing in the harvest book yet. Weigh each picking in Harvests and this page will set it beside the season's weather, wildlife and care.</p>
            : h.crops.map((c) => <Crop key={c.key} c={c} />)}
          <footer className="r-foot"><p>{h.how}</p></footer>
        </article>
      )}
    </>
  )
}
