// Nature's invoice, as a report: what the farm's wild life did this year and what the same work would cost to pay for,
// set beside a farm that has lost them. Each service is priced on its own by the way economists price that kind of work
// (damage avoided, replacement cost, production function) and the figures are never added up, because the ways of
// counting overlap (Sneha Thapliyal's framework for ecosystem services, Dec 2026). Every number says where it
// came from: the farm's records, its bills, what the farmer typed, or a starter guess still to be replaced.
import { useEffect, useMemo, useRef, useState } from 'react'
import { getHelpers, getPeriod, type Settings } from './farm'
import { nice, printPage } from './PlantsReport'
import { CREDIT, STORIES, money, pricedLines, type PricedLine } from './Invoice'
import { METHODS, POLL_CLASS, POLL_CROPS, inr, useFarmCosts, useFarmNumbers, useMoney, useNumbersKnown, NUMBERS_LOST, type FarmNumbers } from './lib/money'
import { localDay, nextDay } from './lib/day'
import type { CostKey, FarmCosts, FarmData, Helpers, Period } from './types'

const pct = (x: number) => `${Math.round(x * 100)}%`

/** Where one of the invoice's numbers came from, in a word or two. */
export function source(c: FarmCosts | null, k: keyof FarmNumbers): { word: string; guess: boolean } {
  const r = c?.records
  if (k === 'acres' && r?.acres) return { word: 'the land records', guess: false }
  if (k === 'seedlings' && r?.seedlings) return { word: 'the plant records', guess: false }
  if (k === 'crop' && r?.crop_name) return { word: 'the harvest book', guess: false }
  const m = c?.costs[k as CostKey]
  if (m) return m.from === 'books' ? { word: `${m.bills} ${m.bills === 1 ? 'bill' : 'bills'}`, guess: false }
    : m.from === 'typed' ? { word: 'typed in', guess: false } : { word: 'a starter guess', guess: true }
  return c?.typed?.includes(k) ? { word: 'typed in', guess: false } : { word: 'a starter guess', guess: true }
}

/** A number on the page, with where it came from beneath it. Starter guesses are marked so they get replaced. */
function N({ c, k, children }: { c: FarmCosts | null; k: keyof FarmNumbers; children: React.ReactNode }) {
  const s = source(c, k)
  return <span className={`ni-n ${s.guess ? 'guess' : ''}`}>{children}<small>{s.word}</small></span>
}

/** How a line was worked out, number by number. */
function How({ id, f, c }: { id: string; f: FarmNumbers; c: FarmCosts | null }) {
  const acres = <N c={c} k="acres">{f.acres} acres</N>
  if (id === 'insects') return <>{acres} × <N c={c} k="skip">{f.skip}</N> of <N c={c} k="sprays">{f.sprays} sprays</N> a season skipped × (<N c={c} k="chem">{inr(f.chem)}</N> spray inputs + <N c={c} k="labour">{inr(f.labour)}</N> labour, an acre a spray)</>
  if (id === 'hunters') return <>{acres} × <N c={c} k="rat">{inr(f.rat)}</N> an acre a year for poison, traps and labour</>
  if (id === 'nectar') {
    const [name, cls] = POLL_CROPS[f.crop] ?? ['the main crop', 'modest']
    const [lo, hi] = POLL_CLASS[cls]
    return <>{acres} × <N c={c} k="harvest">{inr(f.harvest)}</N> of harvest an acre × the {lo === hi ? pct(lo) : `${pct(lo)} to ${pct(hi)}`} of <N c={c} k="crop">{name.toLowerCase()}</N> that depends on animal pollinators (Klein et al. 2007)</>
  }
  if (id === 'fruit') return <><N c={c} k="seedlings">{f.seedlings} young trees</N> come up by themselves × <N c={c} k="sapling">{inr(f.sapling)}</N> to raise and plant one in its first year; each then saves about <N c={c} k="upkeep">{inr(f.upkeep)}</N> of upkeep a year, not added</>
  if (id === 'watch') return <>a naturalist's summer and winter bird surveys, <N c={c} k="survey">{inr(f.survey)}</N> a year</>
  return null
}

/** Who did the work: the busiest few by name, and how many kinds in all. Threatened kinds already come without names. */
const who = (l: PricedLine) => {
  const names = l.members.slice(0, 3).map((m) => m.what)
  return l.members.length ? `${l.members.length} ${l.members.length === 1 ? 'kind' : 'kinds'}${names.length ? `: ${names.join(', ')}${l.members.length > 3 ? ' and more' : ''}` : ''}` : ''
}

/** Free work that is not priced on a farm this size, and the question an economist would ask to price it. */
const UNPRICED: [string, string, string][] = [
  ['🦴', 'Clearing carcasses and waste', 'What would carcass removal cost, and what does disease cost when the scavengers are gone?'],
  ['🌾', 'Clearing weed seeds', 'How many fewer days of weeding does the farm need?'],
  ['💧', 'Feeding the soil and water', 'How much more do the trees near roosts and ponds grow?'],
  ['🪵', 'Making homes for others', 'How many kinds would lose their homes without the woodpeckers and barbets that carve nest holes?'],
  ['🔭', 'Visitors who come to see them', 'What do people spend in time and travel to come and watch? Only a survey of visitors can say.'],
  ['🙂', 'Well-being', 'People who live among more kinds of birds are more satisfied with life (studies across Europe). What income would give the same lift?'],
  ['🌏', 'Knowing they are there', 'What would people pay so their grandchildren can still hear them?'],
]

export function InvoiceReport({ data, settings }: { data: FarmData; settings: Settings }) {
  const thisYear = new Date().getFullYear()
  const january = new Date().getMonth() === 0
  const [year, setYear] = useState(january ? thisYear - 1 : thisYear)      // in January: the year just finished
  const picked = useRef(!january)
  const [showName, setShowName] = useState(false)
  const [p, setP] = useState<Period | null>(null)
  const [h, setH] = useState<Helpers | null>(null)
  const [hErr, setHErr] = useState('')
  const known = useNumbersKnown()
  const [err, setErr] = useState('')
  const shownYear = useRef(year)
  const [f] = useFarmNumbers(settings)
  const c = useFarmCosts(settings)
  useMoney(settings)
  useEffect(() => {
    const from = `${year}-01-01`, to = year === thisYear ? nextDay(localDay()) : `${year + 1}-01-01`
    let on = true
    if (shownYear.current !== year) { setP(null); setH(null); setErr(''); setHErr('') }     // asked again for the same year: what is shown stays
    shownYear.current = year
    getPeriod(settings, from, to).then((x) => {
      if (!on) return
      if (!picked.current && !(x.kinds ?? x.species.length)) { picked.current = true; setYear(thisYear); return }     // nothing recorded last year
      setP(x); setErr('')
    }).catch((e: Error) => on && setErr(e.message))
    getHelpers(settings, from, to).then((x) => { if (on) { setH(x); setHErr('') } }).catch((e: Error) => on && setHErr(e.message))
    return () => { on = false }
  }, [settings, year, thisYear])
  const rows = useMemo(() => (p ? pricedLines(p, f) : []), [p, f])
  const priced = rows.filter((r) => r.v)
  const pests = rows.find((r) => r.id === 'insects')
  const guesses = (['acres', 'sprays', 'skip', 'chem', 'labour', 'rat', 'harvest', 'crop', 'seedlings', 'sapling', 'survey'] as (keyof FarmNumbers)[])
    .filter((k) => source(c, k).guess)
  const hand = f.acres * f.handDays * f.wage
  const pollinators = rows.find((r) => r.id === 'nectar')
  return (
    <>
      <section className="report-controls no-print rp-opts">
        <div className="custom">
          <label>Year <select value={year} onChange={(e) => { picked.current = true; setYear(+e.target.value) }}>{[thisYear, thisYear - 1, thisYear - 2].map((y) => <option key={y} value={y}>{y}</option>)}</select></label>
          <label className="check"><input type="checkbox" checked={showName} onChange={(e) => setShowName(e.target.checked)} /> Show the farm's name</label>
          <button className="solid" onClick={printPage}>Save as PDF</button>
        </div>
        <p className="hint">The work the farm's wild life did in the year, beside what the same work would cost to pay for. The money numbers come from your bills where there are any, the land and plants from the farm's records, and the rest are starter guesses you can change in Money and bills.</p>
        {err && <p className="err">{err}</p>}
      </section>
      {!p || known !== 'yes' ? (!err && <p className="hint">{known === 'no' ? NUMBERS_LOST : 'Adding up the year…'}</p>) : (
        <article className="report invoice-report">
          <header className="r-head">
            <span className="mark" aria-hidden>🧾</span>
            <div>
              <p className="eyebrow">{showName && data.farm ? data.farm : 'Our farm'} · Farm Stories</p>
              <h1 className="serif">Nature's invoice, {year}</h1>
              <p className="hint">{year === thisYear ? `1 January to ${nice(localDay())}` : `The whole of ${year}`}: {p.kinds ?? p.species.length} kinds of wild life recorded, {(p.calls ?? 0).toLocaleString('en-IN')} calls heard on {p.heard_days} listening {p.heard_days === 1 ? 'day' : 'days'}.</p>
            </div>
          </header>

          <section className="ni-hero">
            <div className="ni-stamp" aria-label="Nature charged nothing"><span>Nature charged</span><b>{inr(0)}</b></div>
            <div>
              <p className="eyebrow">The biggest saving: sprays you did not need</p>
              {pests?.v
                ? <p className="ni-big">{inr(pests.v[0])}</p>
                : <p className="ni-big faint">No insect-eaters recorded yet</p>}
              {pests?.v && <p className="ni-how"><How id="insects" f={f} c={c} /></p>}
              {pests?.here && <p className="ni-who">Done by {who(pests)}, with {pests.calls.toLocaleString('en-IN')} calls heard.</p>}
            </div>
          </section>

          <h2 className="serif">A living farm beside one that has lost its wild life</h2>
          <p className="ni-lede">Each line is the same work, done for free here, and what a farm without these animals pays for it every year. The figures are worked out one by one and <b>never added together</b>: the ways of counting overlap, so a total would count some work twice.</p>
          <div className="ni-table" role="table" aria-label="Work done by wild life, and what it would cost">
            <div className="ni-row ni-headrow" role="row"><span>The work</span><span>On this farm</span><span className="r">Without them, a year</span></div>
            {priced.map((r) => (
              <div key={r.id} className="ni-row" role="row">
                <span><b>{r.service}</b>{r.method && <em className="ni-method" title={METHODS[r.method].plain}>{METHODS[r.method].label}</em>}</span>
                <span className="ni-free">Free, by {who(r) || 'the wild life here'}</span>
                <span className="r ni-cost">{money(r.v!)}</span>
                <small className="ni-calc"><How id={r.id} f={f} c={c} /></small>
              </div>
            ))}
            {pollinators?.here && hand > 0 && ['essential', 'great', 'modest'].includes(POLL_CROPS[f.crop]?.[1] ?? '') && (
              <div className="ni-row ni-what-if" role="row">
                <span><b>If the pollinators were gone</b><em className="ni-method" title={METHODS.replacement_cost.plain}>{METHODS.replacement_cost.label}</em></span>
                <span className="ni-free">{pollinators.members.length} pollinator kinds here, bees and others besides</span>
                <span className="r ni-cost">{inr(hand)}</span>
                <small className="ni-calc">{<N c={c} k="acres">{f.acres} acres</N>} × <N c={c} k="handDays">{f.handDays} worker-days</N> an acre × <N c={c} k="wage">{inr(f.wage)}</N> a day to pollinate by hand, flower by flower, as farmers in Sichuan do now. Instead of the pollination line above, not on top of it.</small>
              </div>
            )}
          </div>
          {guesses.length > 0 && <p className="ni-guess">Still starter guesses (marked like <span className="ni-n guess">this<small>a starter guess</small></span>): {guesses.length} of the numbers. Change them in Money and bills, or add bills, and this page uses your own.</p>}

          <h2 className="serif">Free, and not priced here</h2>
          <div className="ni-free-grid">
            {UNPRICED.map(([i, t, q]) => <div key={t} className="ni-card"><b><span aria-hidden>{i}</span> {t}</b><small>{q}</small></div>)}
          </div>

          <h2 className="serif">It has happened before</h2>
          <p className="ni-lede">Where the living helpers were lost, people paid for the work instead, and paid far more.</p>
          <div className="ni-stories">
            {[...STORIES].sort((a, b) => Number(b.id === 'bees') - Number(a.id === 'bees')).map((s) => (
              <div key={s.id} className="ni-story">
                <p className="eyebrow">{s.tab} · {s.years}</p>
                <p><b>The quick win:</b> {s.gainShort}. <b>The bill that followed:</b> {s.billShort}.</p>
                <p className="ni-price">{s.price}</p>
                <p className="ni-more">{s.more}</p>
                <p className="ni-src">{s.src}</p>
              </div>
            ))}
          </div>

          <h2 className="serif">The other side of the ledger</h2>
          {!h ? <p className="ni-lede">{hErr ? `The crop raiders could not be read: ${hErr}` : 'Looking for crop raiders…'}</p> : h.raiders.length > 0 ? <>
            <p className="ni-lede">Some wild life takes a share too. Heard on the farm in {year}:</p>
            <ul className="ni-raiders">
              {h.raiders.map((r) => <li key={r.label}><b>{r.label}</b> on {r.days_heard} {r.days_heard === 1 ? 'day' : 'days'}. {r.harm} <i>What helps:</i> {r.advice}</li>)}
            </ul>
          </> : <p className="ni-lede">No crop raiders were heard in {year}.</p>}
          <p className="ni-lede">Write losses to wild life in the harvest book or the journal, so next year's invoice can set them against the work done. Most wild animals are protected by law: fences, nets and guarding, never poison.</p>

          <footer className="r-foot">
            <p>How this is worked out. Each service is priced the way economists price that kind of work: <b>damage avoided</b> (the crop that would be lost), <b>replacement cost</b> (paying people or machines to do it) or a <b>production function</b> (how much less the farm grows without them). Services are never added up. Pollination is the work of all pollinators together, not birds alone. Wild birds are never priced as food: hunting them is against the law in India (Wildlife (Protection) Act, 1972). The way of valuing follows Sneha Thapliyal's framework for the good things nature provides (Dec 2026); the survey and sapling figures are her estimates. The stories come from the papers and reports named with each. Saying which birds can do a job, from what they eat and their family, is how most studies do it; how many of them live here, and what they achieve, is the hard part. Every figure is a rough estimate from starter numbers you can change.</p>
            <p>{CREDIT}</p>
          </footer>
        </article>
      )}
    </>
  )
}
