// My farm: Hear The Wild's farmer profile, worked out inside Farm Stories from the farm file.
// The Nature Positive scorecard (starting year, months, helpers), the biodiversity pact's targets and what the
// farm has done for nature. Same cards, order and words as the website, so both read alike.
// Wording: "measured progress towards", never a certificate; "evidence towards", never "meets".
import { useEffect, useState } from 'react'
import { getBiodiversity, getNature, getPeriod, getWeb, type BioMeter, type FarmWeb, type Settings } from './farm'
import { WebOfLife } from './WebOfLife'
import { BiodiversityTab, Gauge } from './Biodiversity'
import { RangePicker, preset, rangeWords, type Range } from './RangePicker'
import { FarmInvoice, LongTermBill, Pollinators } from './Invoice'
import { FarmStation } from './Station'
import { Awake, MiniForest, PestPatrol, Raiders, Visitors, WhoWorks, useHelpers } from './Helpers'
import type { NatureOverview, Period, Target, Trend } from './types'
import { localDay, nextDay } from './lib/day'

const monthName = (m: string) => new Date(`${m}-01T00:00:00Z`).toLocaleDateString('en-IN', { month: 'short', year: 'numeric', timeZone: 'UTC' })
const day = (d: string) => new Date(`${d}T12:00:00Z`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
const pct = (r: number | null) => (r == null ? '' : `${Math.round(Math.abs(r - 1) * 100)}%`)

export function trendWords(t: Trend, noun = 'calls') {
  if (!t) return 'not enough listening to compare'
  if (t.change === 'none' || t.direction === 'same') return `no clear change in ${noun}`
  return `${noun} ${t.direction === 'up' ? 'up' : 'down'} ${pct(t.ratio)}${t.change === 'maybe' ? ' (could still be chance)' : ''}`
}

const STATUS: Record<Target['status'], string> = { evidence: 'Evidence on your land', started: 'Started', none: 'Not yet', later: 'Coming soon' }

export function MyFarm({ settings, live, go }: { settings: Settings; live: boolean; go: (v: 'nature' | 'reports' | 'certs' | 'money') => void }) {
  const [n, setN] = useState<NatureOverview | null>(null)
  const [err, setErr] = useState('')
  const [tab, setTab] = useState<'overview' | 'biodiversity' | 'web' | 'invoice' | 'scorecard'>(() => {
    // another page can ask for a tab (Home's nature cards)
    const t = sessionStorage.getItem('farmstories.farmtab'); sessionStorage.removeItem('farmstories.farmtab')
    return t === 'biodiversity' || t === 'web' || t === 'invoice' || t === 'scorecard' ? t : 'overview'
  })
  const [web, setWeb] = useState<FarmWeb | null>(null)
  const [webErr, setWebErr] = useState('')
  const [yr, setYr] = useState<Period | null>(null)
  const [yrErr, setYrErr] = useState('')
  const [bio, setBio] = useState<BioMeter | null>(null)
  const [range, setRange] = useState<Range>(() => preset('30'))
  const h = useHelpers(settings, live, range)
  const year = new Date().getFullYear()
  useEffect(() => {
    if (!live || tab !== 'invoice') return
    const today = localDay()
    getPeriod(settings, `${year}-01-01`, nextDay(today)).then((x) => { setYr(x); setYrErr('') }).catch((e: Error) => setYrErr(e.message))   // today included
  }, [settings, live, tab, year])
  useEffect(() => {
    if (!live) return
    getNature(settings).then((x) => { setN(x); setErr('') }).catch((e: Error) => setErr(e.message))
    const d = new Date(); d.setDate(d.getDate() - 1)
    getBiodiversity(settings, localDay(d), localDay()).then((x) => setBio(x.now)).catch(() => undefined)
    getWeb(settings).then((x) => { setWeb(x); setWebErr('') }).catch((e: Error) => setWebErr(e.message))
  }, [settings, live])
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to see its scorecard.</p></div>
  if (err && !n) return <div className="page"><p className="err">{err}</p></div>
  if (!n) return <div className="page"><p className="hint">Adding it all up…</p></div>
  const t = n.targets
  const got = t.targets.filter((x) => x.status === 'evidence').length
  return (
    <div className="page myfarm">
      <div className="fp-head">
        <p className="eyebrow">My farm</p>
        <h1 className="serif">{tab === 'invoice' ? "Nature's invoice" : tab === 'web' ? 'The web of life' : tab === 'biodiversity' ? 'How rich is the life on the farm' : tab === 'scorecard' ? 'Nature Positive scorecard' : 'Who keeps the farm going'}</h1>
        <p className="hint">{tab === 'web'
          ? "Everything on the farm feeds something else. This web is drawn from the farm's own records of the last 12 months: what the microphone heard, what people saw and planted, the rain, the water and the work."
          : tab === 'biodiversity'
          ? 'One meter from 0 to 100, made of five parts: the birds heard, the jobs they do, how evenly they share the farm, the trees and their layers, and the other wildlife people record.'
          : tab === 'invoice'
          ? "The work wild animals do for the farm, priced with your own numbers: what is worth keeping, and what a lost job would cost. Use it when you plan."
          : tab === 'scorecard'
            ? "Where the farm started, what you have done for nature since and what changed, and the targets of the biodiversity pact."
            : "Worked out on this computer from the farm's own records, the microphone and iNaturalist."}</p>
      </div>
      <nav className="mf-tabs" role="tablist" aria-label="My farm">
        {([['overview', 'Overview'], ['biodiversity', 'Biodiversity'], ['web', 'Web of life'], ['invoice', "Nature's invoice"], ['scorecard', 'Scorecard']] as const).map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>
        ))}
      </nav>
      {tab === 'overview' && <>
        <section className="frow">
          {bio && <button className="fcard fp-big2 bio-tile" onClick={() => setTab('biodiversity')}>
            <p className="eyebrow">Biodiversity</p><Gauge m={bio} size={150} /></button>}
          <Tile eyebrow="Starting year" num={n.scorecard ? `${n.scorecard.starting_year.months_ready}` : '0'}
            lab={`of 12 months recorded`} sub={n.scorecard ? `listening since ${day(n.scorecard.first_day)}` : 'link a microphone to start'} onClick={() => setTab('scorecard')} />
          <Tile eyebrow="Wild kinds found" num={`${n.by_year.years[n.by_year.years.length - 1]?.so_far ?? 0}`} lab="on the farm so far"
            sub="heard, seen and written down" onClick={() => go('nature')} />
          <Tile eyebrow="The biodiversity pact" num={`${got}`} lab={`of ${t.targets.length} targets with evidence`} sub="Kunming-Montreal, 2030" onClick={() => setTab('scorecard')} />
        </section>
        <div className="range-bar"><span className="hint">Who works, pest patrol, raiders and visitors: {rangeWords(range)}</span><RangePicker value={range} onChange={setRange} /></div>
        {h && <WhoWorks h={h} />}
        {h && <div className="frow two-col"><PestPatrol h={h} /><Awake h={h} /></div>}
        <FarmStation settings={settings} live={live} />
        {h && <Raiders h={h} />}
        {h && <Visitors h={h} />}
        {h && <MiniForest h={h} />}
      </>}
      {tab === 'biodiversity' && <BiodiversityTab settings={settings} />}
      {tab === 'web' && (web ? <WebOfLife web={web} /> : <p className={webErr ? 'err' : 'hint'}>{webErr || 'Drawing the web…'}</p>)}
      {tab === 'invoice' && (yr ? <>
        <FarmInvoice p={yr} year={year} settings={settings} />
        <Pollinators p={yr} />
        <p className="fcard inv-books hint">The money on this invoice comes from your bills of the last 12 months, and your farm facts: acres, sprays, main crop. <button className="link" onClick={() => go('money')}>See and change them in Money and bills →</button></p>
        <LongTermBill settings={settings} />
      </> : <p className={yrErr ? 'err' : 'hint'}>{yrErr || 'Adding up the year…'}</p>)}
      {tab === 'scorecard' && <>
        <NatureStart n={n} />
        <LandActions t={t} onCerts={() => go('certs')} />
        <PactTargets t={t} onReport={() => go('reports')} />
      </>}
    </div>
  )
}

function Tile({ eyebrow, num, lab, sub, onClick }: { eyebrow: string; num: string; lab: string; sub: string; onClick?: () => void }) {
  const body = <>
    <p className="eyebrow">{eyebrow}</p>
    <div className="fb-main"><span className="fb-num">{num}</span><span className="fb-lab">{lab}<br /><small>{sub}</small></span></div>
  </>
  return onClick ? <button className="fcard fp-big2" onClick={onClick}>{body}</button> : <div className="fcard fp-big2">{body}</div>
}

/** Where the farm stands: the starting-year meter and the monthly scorecard (ported from Hear The Wild). */
function NatureStart({ n }: { n: NatureOverview }) {
  const [open, setOpen] = useState(false)
  const sc = n.scorecard
  if (!sc || !sc.months.length) {
    return (
      <section className="fcard nature-start">
        <h2 className="serif">The starting point</h2>
        <p className="hint">The monthly scorecard needs a microphone. Link Hear The Wild (or BirdNET-Go) on the Nature page.</p>
      </section>
    )
  }
  const sy = sc.starting_year
  const months = sc.months.slice(-6)
  const c = sc.compare
  return (
    <section className="fcard nature-start">
      <div className="cardhead"><h2 className="serif">The starting point</h2><span className="note">recording since {day(sc.first_day)}</span></div>
      <div className="ns-meter" role="img" aria-label={`${sy.months_ready} of ${sy.of} months fully recorded`}>
        {Array.from({ length: sy.of }, (_, i) => <span key={i} className={i < sy.months_ready ? 'on' : ''} />)}
      </div>
      <p className="ns-lead"><b>{sy.months_ready} of {sy.of} months</b> of the starting year are fully recorded ({sy.full_days_needed}+ full days each).
        The same month can be compared with last year from {monthName(sy.year_on_year_from)}.</p>
      <div className="ns-table-wrap">
        <table className="ns-table">
          <thead><tr><th scope="col">Each month</th>{months.map((m) => <th key={m.month} scope="col">{monthName(m.month)}{m.effort.full_days < 20 ? <small> part</small> : null}</th>)}</tr></thead>
          <tbody>
            <tr><th scope="row">Wild species heard</th>{months.map((m) => <td key={m.month}><b>{m.wild_species}</b> <small>of ~{Math.round(m.chao2)}</small></td>)}</tr>
            {months[0].guilds.map((g, gi) => (
              <tr key={g.guild}><th scope="row">{g.label}<small>{g.signal}</small></th>{months.map((m) => <td key={m.month}>{m.guilds[gi].species}</td>)}</tr>
            ))}
            <tr><th scope="row">Visitors from far away</th>{months.map((m) => <td key={m.month}>{m.migrants}</td>)}</tr>
            <tr><th scope="row">Threatened species<small>counted, never named</small></th>{months.map((m) => <td key={m.month}>{m.threatened}</td>)}</tr>
            <tr className="ns-effort"><th scope="row">Full listening days</th>{months.map((m) => <td key={m.month}>{m.effort.full_days}</td>)}</tr>
          </tbody>
        </table>
      </div>
      {c && (
        <div className="ns-compare">
          <h3>{monthName(c.month)} compared with {monthName(c.before)}</h3>
          <ul>
            {c.guilds.filter((g) => g.trend && g.trend.change !== 'none').map((g) => <li key={g.guild}><b>{g.label}</b>: {trendWords(g.trend)} per hour of listening</li>)}
            {!c.guilds.some((g) => g.trend && g.trend.change !== 'none') && <li>No clear change in any group of helpers.</li>}
          </ul>
          <p className="hint">{c.note}</p>
        </div>
      )}
      <button type="button" className="link ns-how" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? 'Hide' : 'How this is measured'}</button>
      {open && <p className="hint">{sc.wording} “Of ~N” is the Chao2 estimate of how many species there are to hear at this listening effort.
        Each group counts species heard with sure or likely calls; a change is only called clear when it is unlikely to be chance
        (a test that allows for birds calling in bursts). {sc.effort_note}</p>}
    </section>
  )
}

function PactTargets({ t, onReport }: { t: NatureOverview['targets']; onReport: () => void }) {
  const [open, setOpen] = useState<number | null>(null)
  const n = t.targets.filter((x) => x.status === 'evidence').length
  return (
    <section className="fcard pact-targets">
      <div className="cardhead"><h2 className="serif">The biodiversity pact</h2><span className="note">evidence towards {n} of {t.targets.length} targets</span></div>
      <p className="hint pt-lead">In 2022 nearly every country agreed to halt and reverse nature loss by 2030, in 23 targets.
        Here is what the farm is already showing towards the ones it can help with.</p>
      <ol className="pt-list">
        {t.targets.map((x) => {
          const isOpen = open === x.target
          return (
            <li key={x.target} className={`pt-item st-${x.status}`}>
              <button type="button" className="pt-head" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : x.target)}>
                <span className="pt-num" aria-hidden="true">{x.target}</span>
                <span className="pt-title"><small>Target {x.target}</small>{x.title}</span>
                <span className={`pt-status st-${x.status}`}>{STATUS[x.status]}</span>
              </button>
              {(isOpen || x.status === 'evidence') && (
                <div className="pt-body">
                  <p className="hint">{x.plain}</p>
                  {x.points.length > 0 && <ul>{x.points.map((p) => <li key={p}>{p}</li>)}</ul>}
                  {x.next && <p className="pt-next"><b>Next:</b> {x.next}</p>}
                  <a className="small-link" href={x.url} target="_blank" rel="noreferrer">Read Target {x.target} (cbd.int)</a>
                </div>
              )}
            </li>
          )
        })}
      </ol>
      <p className="hint">{t.wording} {t.pact} Titles checked against cbd.int on {day(t.checked)}.{' '}
        <button className="link" onClick={onReport}>Make a report</button></p>
    </section>
  )
}

function LandActions({ t, onCerts }: { t: NatureOverview['targets']; onCerts: () => void }) {
  return (
    <section className="fcard">
      <div className="cardhead"><h2 className="serif">What the farm has done for nature</h2><span className="note">from the farm's own records</span></div>
      {t.actions.length === 0 && <p className="hint">Nothing yet. Plantings, mulching and water on the map show up here.</p>}
      <ul className="la-list">
        {t.actions.map((a) => (
          <li key={a.title} className="la-item">
            <div className="la-top"><b className="la-title">{a.title}</b>
              {a.started_on && <span className="hint la-when">{a.before_listening ? 'before listening began' : `from ${day(a.started_on)}`}</span>}</div>
            {a.before_listening && <p className="la-wait">Part of the starting point: the scorecard measures what changes from here.</p>}
          </li>
        ))}
      </ul>
      {t.certifications.length > 0 && (
        <p className="hint" style={{ marginTop: 14 }}>Certifications: {t.certifications.map((c) => `${c.name} (${c.status.toLowerCase()})`).join(', ')}.{' '}
          <button className="link" onClick={onCerts}>Open certifications</button></p>
      )}
    </section>
  )
}
