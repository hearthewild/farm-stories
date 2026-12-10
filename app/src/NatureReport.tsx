// The Biodiversity and Nature Positive report: the farm's nature on pages to print and pass on (buyers,
// certifiers, funders, a school). Everything comes from the engine as it is shown elsewhere in the app, never
// re-counted here: the nature score and its three parts (web.py), the biodiversity meter and how it moved over the
// last 12 months (biodiversity.py), the wild kinds found each year and the direction (nature.py by_year), the web of
// life, and the pact's targets with the evidence on the land. Wording: measured progress towards nature positive,
// never a claim to be nature positive; threatened species are never named.
import { useEffect, useState } from 'react'
import { getBiodiversity, getNature, getNatureScore, type BioHistory, type NatureScore, type ScoreSub, type Settings } from './farm'
import { nice, printPage } from './PlantsReport'
import { WebOfLife } from './WebOfLife'
import { localDay } from './lib/day'
import type { FarmData, NatureOverview, Target } from './types'

const STATUS: Record<Target['status'], string> = { evidence: 'Evidence on the land', started: 'Started', none: 'Not yet', later: 'Later' }
const GRADE: Record<string, string> = { strong: 'Strong', growing: 'Growing', thin: 'Thin', missing: 'Not found yet' }

export function NatureReport({ data, settings }: { data: FarmData; settings: Settings }) {
  const [s, setS] = useState<NatureScore | null>(null)
  const [n, setN] = useState<NatureOverview | null>(null)
  const [h, setH] = useState<BioHistory | null>(null)
  const [err, setErr] = useState('')
  const [showName, setShowName] = useState(false)
  const today = localDay()
  useEffect(() => {
    const yearAgo = localDay(new Date(Date.now() - 365 * 864e5))
    Promise.all([getNatureScore(settings), getNature(settings), getBiodiversity(settings, yearAgo, today)])
      .then(([a, b, c]) => { setS(a); setN(b); setH(c); setErr('') }).catch((e: Error) => setErr(e.message))
  }, [settings, today])

  const part = (k: string) => s?.parts.find((p) => p.key === k)
  const bio = part('biodiversity'), web = part('web'), pos = part('positive')
  const years = n?.by_year.years ?? []
  const last = years[years.length - 1]

  return (
    <>
      <section className="report-controls no-print rp-opts">
        <div className="custom">
          <label className="check"><input type="checkbox" checked={showName} onChange={(e) => setShowName(e.target.checked)} /> Show the farm's name</label>
          <button className="solid" onClick={printPage}>Save as PDF</button>
        </div>
        <p className="hint">As of today, from the farm's own records: the microphone, iNaturalist and journal sightings on the farm, the plants on the map, the rain and the work. Threatened species and land records are never on a report.</p>
        {err && <p className="err">{err}</p>}
      </section>

      {!s || !n ? (!err && <p className="hint">Adding up the farm's nature…</p>) : (
        <article className="report nature-report">
          <header className="r-head">
            <span className="mark" aria-hidden>❦</span>
            <div>
              <p className="eyebrow">{showName && data.farm ? data.farm : 'Our farm'} · Farm Stories</p>
              <h1 className="serif">Biodiversity and the road to Nature Positive</h1>
              <p className="hint">As of {nice(s.day)}. Wildlife and work from {nice(s.web.from)} to {nice(s.web.to)}.</p>
            </div>
          </header>

          <section className="nr-score">
            <div className="nr-big"><b>{s.score ?? '–'}</b><span>/ 100</span><em>{s.band ?? 'not measured yet'}</em></div>
            <div>
              <h2 className="serif">The nature score</h2>
              <p>The plain average of three parts, each from 0 to 100 and each shown below, so the number can always be taken apart. A part that cannot be measured yet is left out, never counted as zero.</p>
              <ul className="nr-parts">
                {s.parts.map((p) => <li key={p.key}><span>{p.label}</span><b>{p.score == null ? 'not yet' : Math.round(p.score)}</b><small>{p.note}</small></li>)}
              </ul>
            </div>
          </section>

          {bio && (
            <section className="nr-sec">
              <h2 className="serif">1 · Biodiversity: how rich the life is <b className="nr-pill">{bio.score == null ? 'not yet' : `${Math.round(bio.score)} · ${bio.band}`}</b></h2>
              <p className="hint">One meter from 0 to 100, made of five parts, each scored against a stated reference for a small, tree-covered farm.</p>
              <table className="pr-table">
                <thead><tr><th>Part</th><th>Score</th><th>What was measured</th></tr></thead>
                <tbody>
                  {(bio.parts ?? []).map((x) => {
                    const b = x as { key: string; label: string; score: number | null; detail?: string; why?: string; about?: string }
                    return <tr key={b.key}><td>{b.label}</td><td className="num">{b.score == null ? 'not yet' : Math.round(b.score)}</td><td>{b.detail ?? b.why ?? b.about ?? ''}</td></tr>
                  })}
                </tbody>
              </table>
              {h?.change && <p>Over the last 12 months the meter went <b>{h.change.word === 'up' ? 'up' : h.change.word === 'down' ? 'down' : 'neither up nor down'}</b> by {Math.round(Math.abs(h.change.points))} {Math.round(Math.abs(h.change.points)) === 1 ? 'point' : 'points'} ({nice(h.change.from)} to {nice(h.change.to)}), compared only on the parts measured on both days.</p>}
            </section>
          )}

          {years.length > 0 && (
            <section className="nr-sec">
              <h2 className="serif">Wild kinds found on the farm, year by year</h2>
              <table className="pr-table">
                <thead><tr><th>Year</th><th className="num">Kinds</th><th className="num">Heard</th><th className="num">Seen</th><th className="num">Written down</th><th className="num">New to the farm</th><th className="num">Found so far</th><th className="num">Listening days</th></tr></thead>
                <tbody>
                  {years.map((y) => (
                    <tr key={y.year}><td>{y.year}</td><td className="num">{y.kinds}</td><td className="num">{y.heard}</td><td className="num">{y.seen}</td><td className="num">{y.noted}</td><td className="num">{y.new}</td><td className="num">{y.so_far}</td><td className="num">{y.listening_days}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="hint">A kind can be both heard and seen in a year, so heard, seen and written down add up to more than the kinds. Only what was found on the farm counts, never sightings around it. {n.by_year.wording}</p>
            </section>
          )}

          {web && (
            <section className="nr-sec nr-web">
              <h2 className="serif">2 · The web of life: how connected it is <b className="nr-pill">{web.score ?? '–'} / 100</b></h2>
              <p>{s.web.connected.strong} of {s.web.connected.of} links are strong and {s.web.connected.working} have evidence at both ends; {s.web.connected.found} of {s.web.connected.parts} parts were found. A part's depth is what was found against a modest reference; a link is as strong as its weaker end, and the score is the average strength of the links.</p>
              <div className="nr-web-art"><WebOfLife web={s.web} compact /></div>
              <table className="pr-table">
                <thead><tr><th>Part</th><th>Found</th><th className="num">Depth</th></tr></thead>
                <tbody>
                  {s.web.nodes.map((x) => <tr key={x.id}><td>{x.label}</td><td>{x.found ? x.note : 'not found yet'}</td><td className="num">{Math.round(x.depth * 100)}%</td></tr>)}
                </tbody>
              </table>
              {s.web.connected.weakest.length > 0 && <p>Where it is thinnest: {s.web.connected.weakest.map((l) => `${s.web.nodes.find((x) => x.id === l.from)?.label} ${l.verb} ${s.web.nodes.find((x) => x.id === l.to)?.label} (${GRADE[l.grade]?.toLowerCase()})`).join('; ')}.</p>}
              <p className="hint">{s.web.wording}</p>
            </section>
          )}

          {pos && (
            <section className="nr-sec">
              <h2 className="serif">3 · Towards Nature Positive <b className="nr-pill">{pos.word}</b></h2>
              <ul className="nr-parts">
                {((pos.parts ?? []) as ScoreSub[]).map((x) => <li key={x.key}><span>{x.label}</span><b>{x.score == null ? 'later' : x.score}</b><small>{x.note}</small></li>)}
              </ul>
              <p><b>Direction.</b> {n.by_year.direction.text}</p>
              {n.scorecard && <p><b>The starting year.</b> {n.scorecard.starting_year.months_ready} of 12 months have {n.scorecard.starting_year.full_days_needed}+ full days of listening, since {nice(n.scorecard.first_day)}. Year-on-year comparisons start from {n.scorecard.starting_year.year_on_year_from}.</p>}
              <h3 className="serif">The biodiversity pact's targets</h3>
              <p className="hint">{n.targets.pact} {n.targets.wording}</p>
              <table className="pr-table">
                <thead><tr><th>Target</th><th>Where the farm stands</th><th>The evidence</th></tr></thead>
                <tbody>
                  {n.targets.targets.map((t) => (
                    <tr key={t.target}>
                      <td><b>{t.target}</b> · {t.title}</td>
                      <td>{STATUS[t.status]}</td>
                      <td>{t.points.length ? t.points.join(' ') : t.next ?? ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {n.targets.actions.length > 0 && <>
                <h3 className="serif">What was done for nature</h3>
                <ul className="nr-list">{n.targets.actions.map((a, i) => <li key={i}>{a.title}{a.started_on ? `, from ${nice(a.started_on)}` : ''}</li>)}</ul>
              </>}
              {n.targets.certifications.length > 0 && <>
                <h3 className="serif">Certifications</h3>
                <ul className="nr-list">{n.targets.certifications.map((c) => <li key={c.uid}>{c.name}{c.standard ? ` (${c.standard})` : ''}: {c.status.toLowerCase()}</li>)}</ul>
              </>}
            </section>
          )}

          <footer className="nr-foot">
            <p><b>How to read this.</b> {s.wording} {pos?.parts ? 'Progress towards nature positive is measured, never claimed: countries meet the pact\'s targets; each piece of land adds evidence towards them.' : ''}</p>
            <p className="hint">Sound hears birds and some frogs and mammals, not plants, soil or most insects. {last ? `${last.so_far} wild kinds have been found on the farm since records began.` : ''} Made with Farm Stories on {nice(today)}.</p>
          </footer>
        </article>
      )}
    </>
  )
}
