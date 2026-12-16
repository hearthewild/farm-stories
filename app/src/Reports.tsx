// Reports: one period of the farm on an A4 page, made only from the farm file.
// "Save as PDF" uses the system print sheet (choose "Save as PDF" there).
// The farm's real name is left off unless the owner ticks the box, since
// reports often get passed on.
import { SustainReport } from './Sustain'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { getUnits, inUnits } from './lib/units'
import { getBoards, getPeriod, type Boards, type FarmReport, type Settings } from './farm'
import { MyReport, newReport } from './MyReport'
import { DiaryReport } from './Diary'
import { PlantsReport } from './PlantsReport'
import { SurvivalReport } from './SurvivalReport'
import { NatureReport } from './NatureReport'
import { InvoiceReport } from './InvoiceReport'
import { WagesReport } from './WagesReport'
import { HarvestReport } from './HarvestReport'
import { plantsIn, yearsOf } from './years'
import type { FarmData, Period } from './types'
import { localDay } from './lib/day'

const WORK: Record<string, string> = {
  planted: 'planting', mulched: 'mulching', pruned: 'pruning', watered: 'watering', input_applied: 'feeding',
  harvest: 'harvest', pest: 'pest seen', disease: 'disease seen', died: 'plant lost', measured: 'measuring',
}
const HOW: Record<string, string> = { seen: 'seen', heard: 'heard', said: 'written down', hunch: 'a hunch' }

const iso = (d: Date) => localDay(d)
function presets(): [string, string, string][] {
  const n = new Date()
  const y = n.getFullYear(), m = n.getMonth()
  const first = (yy: number, mm: number) => iso(new Date(yy, mm, 1))   // the farm's own calendar (local time)
  return [
    ['This month', first(y, m), first(y, m + 1)],
    ['Last month', first(y, m - 1), first(y, m)],
    ['Last 3 months', first(y, m - 2), first(y, m + 1)],
    [`${y} so far`, `${y}-01-01`, `${y + 1}-01-01`],
    [`${y - 1}`, `${y - 1}-01-01`, `${y}-01-01`],
  ]
}
/** In the desktop app, ask it for the print sheet; in a browser, the page prints itself. */
function printPage() {
  const t = (window as unknown as { __TAURI_INTERNALS__?: { invoke: (cmd: string) => Promise<unknown> } }).__TAURI_INTERNALS__
  if (t) t.invoke('print_page').catch(() => window.print())
  else window.print()
}
const nice = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })
const dayBefore = (d: string) => iso(new Date(new Date(d + 'T12:00:00Z').getTime() - 864e5))

type Kind = 'story' | 'diary' | 'sustain' | 'plants' | 'survival' | 'nature' | 'invoice' | 'harvest' | 'wages'
const KINDS: [Kind, string, string, string][] = [
  ['story', '📖', 'Farm story', 'What happened on the farm over any stretch of time: planting, work, weather and wildlife, on one page.'],
  ['plants', '🌳', 'Plants', 'Every plant by kind: where they grow, how many, how they\'re doing, their heights and harvests. Filter by kind, place and health.'],
  ['survival', '💚', 'Survival and trends', 'How plants have fared over the years: how many of each kind and each year\'s planting are still growing, plants lost each year and why.'],
  ['nature', '🦋', 'Biodiversity and Nature Positive', 'The nature score and its three parts: the biodiversity meter, the web of life, and the road towards nature positive with the pact\'s targets and the evidence.'],
  ['invoice', '🧾', 'Nature\'s invoice', 'What the farm\'s wild life did this year and what the same work would cost to pay for, beside a farm that has lost them: each service priced on its own, with where every number came from, and the stories of places that paid.'],
  ['harvest', '🧺', 'Harvests: what shaped them', 'Each crop\'s seasons beside the rain, dry spells and heat when it flowers, the pollinators and insect-eaters then, the plants\' age and care: what helped, what held it back, and what is just its natural cycle.'],
  ['wages', '👷', 'Wages over time', 'What the farm has paid for its work, month by month and year by year, a day\'s pay as it changed, and each person\'s wage with the day each raise began.'],
  ['sustain', '🌍', 'Sustainability', 'The year\'s water, energy and carbon: water given and kept, solar and fuel, carbon held in the soil and trees.'],
  ['diary', '✍️', 'Yearly diary for the inspector', 'The year\'s work, inputs, planting material and harvests, with the Format-9 checklist and lines for the inspector to sign.'],
]

/** The report opens under the list of them, often below the window: bring it into view once it is chosen. */
const toReport = () => window.setTimeout(() => document.querySelector('.rp-mine')?.scrollIntoView({ block: 'start', behavior: 'smooth' }), 60)

export function Reports({ data, settings, live }: { data: FarmData; settings: Settings; live: boolean }) {
  // Another page can open a report here (Certifications › "the diary to sign" leaves "diary:<year>").
  const [kind, setKind] = useState<Kind>(() => { const r = localStorage.getItem('farmstories.report') ?? ''; return r.startsWith('diary') ? 'diary' : r.startsWith('sustain') ? 'sustain' : r.startsWith('plants') ? 'plants' : r.startsWith('survival') ? 'survival' : r.startsWith('nature') ? 'nature' : r.startsWith('harvest') ? 'harvest' : r.startsWith('invoice') ? 'invoice' : r.startsWith('wages') ? 'wages' : 'story' })
  const [year, setYear] = useState<number>(() => Number((localStorage.getItem('farmstories.report') ?? '').split(':')[1]) || new Date().getFullYear())
  useEffect(() => { localStorage.setItem('farmstories.report', kind === 'story' || kind === 'plants' || kind === 'survival' || kind === 'nature' || kind === 'harvest' || kind === 'invoice' || kind === 'wages' ? kind : `${kind}:${year}`) }, [kind, year])
  // reports you build: kept in the farm, so every computer sees them
  const [boards, setBoards] = useState<Boards | null>(null)
  const [noBoards, setNoBoards] = useState(false)
  const [mine, setMine] = useState<FarmReport | null>(null)
  useEffect(() => { if (live) getBoards(settings).then((b) => { setBoards(b); setNoBoards(false) }).catch(() => setNoBoards(true)) }, [settings, live])
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to make a report.</p></div>
  const whole = (k: string, y: number): ReactNode => {
    const yy = y, sy = () => {}
    return k === 'story' ? <StoryReport data={data} settings={settings} /> : k === 'plants' ? <PlantsReport data={data} settings={settings} /> : k === 'survival' ? <SurvivalReport data={data} settings={settings} /> : k === 'nature' ? <NatureReport data={data} settings={settings} /> : k === 'harvest' ? <HarvestReport data={data} settings={settings} /> : k === 'invoice' ? <InvoiceReport data={data} settings={settings} /> : k === 'wages' ? <WagesReport data={data} settings={settings} /> : k === 'sustain' ? <SustainReport settings={settings} year={yy} setYear={sy} /> : k === 'diary' ? <DiaryReport data={data} settings={settings} year={yy} setYear={sy} /> : null
  }
  const label = KINDS.find((x) => x[0] === kind)?.[2] ?? 'report'
  return (
    <div className="page reports">
      <section className="report-controls no-print">
        <p className="eyebrow">Reports</p>
        <h1 className="hand">Pages to print, keep and pass on.</h1>
        <div className="rp-kinds" role="radiogroup" aria-label="Report">
          {KINDS.map(([k, ic, t, about]) => (
            <button key={k} role="radio" aria-checked={!mine && kind === k} className={`rp-kind k-${k}${!mine && kind === k ? ' on' : ''}`} onClick={() => { setMine(null); setKind(k); toReport() }}>
              <span className="rp-ic" aria-hidden>{ic}</span><b>{t}</b><small>{about}</small>
            </button>
          ))}
        </div>
        <div className="rp-mine">
          <p className="eyebrow">Your reports</p>
          <div className="row">
            {!boards && <span className="hint">{noBoards ? 'They could not be read just now.' : 'Reading them…'}</span>}
            {(boards?.reports ?? []).map((r) => (
              <button key={r.uid} className={`chip${mine?.uid === r.uid ? ' on' : ''}`} aria-pressed={mine?.uid === r.uid} onClick={() => { setMine(r); toReport() }}>📑 {r.title}</button>
            ))}
            <button className="ghost small" onClick={() => { setMine(newReport('')); toReport() }}>+ New report</button>
            {!mine && <button className="ghost small" title="A report of your own that starts as this one, to add charts, numbers and words around it"
              onClick={() => { setMine(newReport(`My ${label.toLowerCase()}`, [{ uid: crypto.randomUUID().replace(/-/g, ''), kind: 'builtin', name: kind, size: 3 }])); toReport() }}>Copy and change “{label}”</button>}
          </div>
        </div>
      </section>
      {mine ? (
        <MyReport key={mine.uid || 'new'} settings={settings} report={mine} whole={whole}
          onSaved={(b, uid) => { setBoards(b); setMine(b.reports.find((x) => x.uid === uid) ?? null) }}
          onGone={(b) => { if (b) setBoards(b); setMine(null) }} />
      ) : kind === 'story' ? <StoryReport data={data} settings={settings} /> : kind === 'plants' ? <PlantsReport data={data} settings={settings} /> : kind === 'survival' ? <SurvivalReport data={data} settings={settings} /> : kind === 'nature' ? <NatureReport data={data} settings={settings} /> : kind === 'harvest' ? <HarvestReport data={data} settings={settings} /> : kind === 'invoice' ? <InvoiceReport data={data} settings={settings} /> : kind === 'wages' ? <WagesReport data={data} settings={settings} /> : kind === 'sustain' ? <SustainReport settings={settings} year={year} setYear={setYear} /> : <DiaryReport data={data} settings={settings} year={year} setYear={setYear} />}
    </div>
  )
}

function StoryReport({ data, settings }: { data: FarmData; settings: Settings }) {
  const ps = useMemo(() => presets(), [])
  const [range, setRange] = useState<[string, string]>([ps[0][1], ps[0][2]])
  const [p, setP] = useState<Period | null>(null)
  const [err, setErr] = useState('')
  const [showName, setShowName] = useState(false)
  useEffect(() => {
    getPeriod(settings, range[0], range[1]).then((r) => { setP(r); setErr('') }).catch((e: Error) => setErr(e.message))
  }, [settings, range])

  const plantings = data['plantings.json']
  // a row of several plants counts each, as on Home and in the header
  const alive = Object.values(plantings).filter((x) => x.status === 'alive').reduce((n, x) => n + plantsIn(x), 0)
  const wild = p ? p.kinds ?? p.species.length : 0     // every kind, threatened ones counted but not named
  const today = localDay()
  const lastDay = p ? [p.last ?? dayBefore(p.until), today].sort()[0] : today  // "This month": up to today, not the month's end
  const rings = yearsOf(plantings).length
  const planted = p ? Object.entries(p.planted) : []
  const plantedN = planted.reduce((a, [, n]) => a + n, 0)
  const work = p ? Object.entries(p.work).filter(([k]) => k !== 'planted' && k !== 'measured') : []
  const wx = p?.weather
  const heard = p ? p.species.filter((s) => s.how.includes('heard')).length : 0
  const seen = p ? p.species.filter((s) => s.how.some((h) => h !== 'heard')).length : 0
  const health = p?.health
  const checked = health ? health.healthy + health.not_healthy : 0

  return (
    <>
      <section className="report-controls no-print rp-opts">
        <div className="years" role="radiogroup" aria-label="Period">
          {ps.map(([t, a, b]) => (
            <button key={t} role="radio" aria-checked={range[0] === a && range[1] === b} className={range[0] === a && range[1] === b ? 'chip on' : 'chip'}
              onClick={() => setRange([a, b])}>{t}</button>
          ))}
        </div>
        <div className="custom">
          <label>From <input type="date" value={range[0]} onChange={(e) => e.target.value && setRange([e.target.value, range[1]])} /></label>
          <label>Up to <input type="date" value={dayBefore(range[1])} onChange={(e) => e.target.value && setRange([range[0], iso(new Date(new Date(e.target.value + 'T12:00:00Z').getTime() + 864e5))])} /></label>
          <label className="check"><input type="checkbox" checked={showName} onChange={(e) => setShowName(e.target.checked)} /> Show the farm's name</label>
          <button className="solid" onClick={printPage}>Save as PDF</button>
        </div>
        <p className="hint">“Save as PDF” opens the print sheet: choose <b>Save as PDF</b> there. Threatened species and land records are never on a report.</p>
        {err && <p className="err">{err}</p>}
      </section>

      {p && (
        <article className="report">
          <header className="r-head">
            <span className="mark" aria-hidden>❦</span>
            <div>
              <p className="eyebrow">{showName && data.farm ? data.farm : 'Our farm'} · Farm Stories</p>
              <h1 className="serif">{nice(p.since)} – {nice(lastDay)}</h1>
            </div>
          </header>

          <section className="r-numbers">
            <div className="t-green"><i aria-hidden>🌳</i><b>{alive}</b><span>living plants today</span></div>
            <div className="t-lime"><i aria-hidden>🌱</i><b>{plantedN}</b><span>planted in this period</span></div>
            <div className="t-amber"><i aria-hidden>🐦</i><b>{wild}</b><span>kinds of wildlife recorded</span></div>
            <div className="t-blue"><i aria-hidden>🌧</i><b>{wx?.rain_mm != null ? inUnits(`${wx.rain_mm} mm`, getUnits()) : '—'}</b><span>rain{wx?.rain_days ? `, ${wx.rain_days} ${wx.rain_days === 1 ? 'day' : 'days'} over 1 mm` : ''}</span></div>
          </section>

          <section className="r-two">
            <div>
              <h2 className="serif">What we did</h2>
              {planted.length > 0
                ? <p>Planted {planted.map(([n, c]) => `${c} ${n.toLowerCase()}`).join(', ')}.</p>
                : <p>Nothing new was planted.</p>}
              {work.length > 0 && <p>Work recorded: {work.map(([k, n]) => `${WORK[k] ?? k} ×${n}`).join(', ')}.</p>}
              <p>{p.journal_entries} journal {p.journal_entries === 1 ? 'entry' : 'entries'} written. The farm has {rings} {rings === 1 ? 'ring' : 'rings'}: one for each year since the first planting.</p>

              <h2 className="serif">Plant health</h2>
              {checked
                ? <p>At their latest check: {Object.entries(health!.by_status).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${n} ${k.toLowerCase()}`).join(', ')}.
                    {health!.unknown ? ` ${health!.unknown} living plants have no check yet.` : ' Every living plant has been checked.'}</p>
                : <p>No health checks recorded yet.</p>}

              <h2 className="serif">Weather</h2>
              {wx && wx.days.length
                ? <p>Lows of {wx.low != null ? inUnits(`${Math.round(wx.low)} °C`, getUnits()) : '—'} and highs of {wx.high != null ? inUnits(`${Math.round(wx.high)} °C`, getUnits()) : '—'}; {inUnits(`${wx.rain_mm ?? 0} mm of rain`, getUnits())}{wx.rain_days ? `, with ${wx.rain_days} ${wx.rain_days === 1 ? 'day' : 'days'} over 1 mm` : wx.rain_mm ? ', and no day over 1 mm' : ''}.
                    {' '}{wx.measured_days} of {wx.days.length} days were measured by the farm's own station{wx.measured_days < wx.days.length ? ', the rest estimated' : ''}.</p>
                : <p>No weather recorded for this period.</p>}

              {p.hunches.length > 0 && (
                <>
                  <h2 className="serif">Hunches worth checking</h2>
                  <ul>{p.hunches.map((h, i) => <li key={i}>{h}</li>)}</ul>
                  <p className="hint">These are guesses written in the journal, not facts.</p>
                </>
              )}
            </div>
            <div>
              <h2 className="serif">Who shared the farm</h2>
              <p>{wild
                ? `${wild} kinds: ${heard} heard by the microphones${p.heard_days ? ` on ${p.heard_days} days` : ''}, ${seen} seen or written down${p.unnamed ? `, and ${p.unnamed} threatened ${p.unnamed === 1 ? 'kind' : 'kinds'} not named` : ''}${p.unchecked?.length ? `, and ${p.unchecked.length} not named until checked as not threatened` : ''}.`
                : 'No wildlife recorded in this period.'}</p>
              <ol className="r-species">
                {p.species.slice(0, 18).map((s) => (
                  <li key={s.what}><b>{s.what}</b> <span>{s.how.map((h) => HOW[h] ?? h).join(', ')}</span></li>
                ))}
              </ol>
              {p.species.length > 18 && <p className="hint">and {p.species.length - 18} more.</p>}
            </div>
          </section>

          <footer className="r-foot">
            <p><b>How we know.</b> Seen: someone saw it, or a photo shows it (iNaturalist sightings within 600 m of the farm). Heard: the Hear The Wild microphones.
              Measured: the farm's own weather station. Written down: the farm journal. Threatened species are never named.</p>
            <p>Made with Farm Stories on {nice(iso(new Date()))}.</p>
          </footer>
        </article>
      )}
    </>
  )
}
