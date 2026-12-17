// Home: the living farm. Everything on it is worked out from the farm file;
// nothing is made up. The tree rings are the centrepiece.
import { WaitingForOk } from './Approvals'
import { WhereIsFarm } from './Location'
import { SpeciesPic } from './SpeciesPic'
import { Fragment, useEffect, useMemo, useState, type ReactNode } from 'react'
import { BUILTIN_LABEL, Board } from './Board'
import { getUnits, inUnits } from './lib/units'
import { getBoards, getJournal, getNature, getNatureScore, getPeriod, getTasks, saveLayout, tickTask, workYear, type BioPart, type Boards, type NatureScore, type ScoreSub, type Settings } from './farm'
import { openKind } from './Kind'
import { Gauge } from './Biodiversity'
import { WebOfLife } from './WebOfLife'
import { BioRings, Rings } from './Rings'
import { FarmStation } from './Station'
import { kindKey, plantsIn, whatWentIn, yearsOf } from './years'
import type { BioYear, FarmData, JournalEntry, JournalItem, NatureOverview, Period, Task, TaskBoard } from './types'
import { daysBefore, localDay, nextDay } from './lib/day'
import { STORIES, money, pricedLines } from './Invoice'
import { POLL_CLASS, POLL_CROPS, inr, useCountUp, useFarmNumbers, useMoney, useNumbersKnown } from './lib/money'
import { BrandIcon } from './brand/BrandIcon'

// The farm works its heavy answers out one beside the other, and each then takes as long as all of them. So the one the
// page opens with, the nature score, is asked first; the rest waits for it, and is not asked at all once the page is left.
let scoreAsked: Promise<unknown> = Promise.resolve()
function afterScore(ask: () => void): () => void {
  let left = false
  void Promise.resolve().then(() => scoreAsked).then(() => { if (!left) ask() })      // a step later: the cards ask in the order they stand in
  return () => { left = true }
}

const HOW: Record<JournalItem['kind'], [string, string]> = {
  sighting: ['Seen', 'seen'], weather: ['Weather', 'said'], planted: ['Planted', 'said'],
  work: ['Work done', 'said'], hunch: ['A hunch, not a fact', 'hunch'], note: ['Note', 'said'],
}

export function Home({ data, settings, live, onOpenPlant, go }: {
  data: FarmData; settings: Settings; live: boolean; onOpenPlant: (uid: string) => void; go: (v: 'journal' | 'map' | 'nature' | 'farm' | 'planner' | 'reports') => void
}) {
  const plantings = data['plantings.json']
  const years = useMemo(() => yearsOf(plantings), [plantings])
  const thisYear = new Date().getFullYear()
  const [year, setYear] = useState<number | null>(null)
  const [job, setJob] = useState<string | null>(null)
  const shown = year ?? years[years.length - 1]?.year ?? null
  const [entries, setEntries] = useState<JournalEntry[] | null>(null)     // null: not read yet, which is not an empty journal
  const [lost, setLost] = useState<{ journal?: boolean; month?: boolean }>({})
  useEffect(() => {
    if (!live) return
    getJournal(settings).then((j) => { setEntries(j.entries); setLost((x) => ({ ...x, journal: false })) }).catch(() => setLost((x) => ({ ...x, journal: true })))
  }, [settings, live, data])
  const [boards, setBoards] = useState<Boards | null>(null)
  const [noBoards, setNoBoards] = useState(false)
  const laidOut = !!boards || noBoards          // the cards are there, and the score is asked
  const [month, setMonth] = useState<Period | null>(null)
  useEffect(() => {
    if (!live || !laidOut) return
    // the last 30 days, today included (the engine's end is exclusive: tomorrow)
    const today = localDay()
    return afterScore(() => void getPeriod(settings, daysBefore(today, 29), nextDay(today)).then((m) => { setMonth(m); setLost((x) => ({ ...x, month: false })) }).catch(() => setLost((x) => ({ ...x, month: true }))))
  }, [settings, live, data, laidOut])

  const [screen, setScreen] = useState<'home' | 'phone'>('home')
  const [arr, setArr] = useState(false)   // still arranging after switching screens
  const pick = (
    <select className="small" aria-label="Which screen to arrange" value={screen} onChange={(e) => { setArr(true); setScreen(e.target.value as 'home' | 'phone') }}>
      <option value="home">Arranging: Home on computers</option><option value="phone">Arranging: the phones’ Farm screen</option>
    </select>
  )
  useEffect(() => {
    if (!live) return
    getBoards(settings).then(setBoards).catch(() => setNoBoards(true))   // a missed look keeps the page as it is
  }, [settings, live, data])

  const [nature, setNature] = useState<NatureOverview | null>(null)
  useEffect(() => {
    if (!live || !laidOut) return
    return afterScore(() => void getNature(settings).then(setNature).catch(() => undefined))   // the last one stays
  }, [settings, live, data, laidOut])
  const bio = useMemo(() => fillYears(nature?.by_year.years ?? []), [nature])
  const [bioYear, setBioYear] = useState<number | null>(null)
  const bioShown = bio.find((y) => y.year === (bioYear ?? bio[bio.length - 1]?.year))

  const f = useMemo(() => {
    const all = Object.entries(plantings)
    const alive = all.filter(([, p]) => p.status === 'alive')
    const named = alive.filter(([, p]) => p.nickname)
    return {
      alive: alive.reduce((n, [, p]) => n + (p.count ?? 1), 0),  // a row of several plants counts each, as everywhere
      kinds: new Set(alive.map(([, p]) => kindKey(p))).size,          // one kind per scientific name
      climbing: alive.filter(([, p]) => p.support_uid).reduce((n, [, p]) => n + plantsIn(p), 0),
      named,
    }
  }, [plantings])

  const now = years.find((y) => y.year === thisYear)
  const busiest = Math.max(0, ...years.map((y) => y.n))
  const headline = !now || now.n === 0
    ? 'A quiet year for planting so far.'
    : now.n >= busiest && years.length > 1
      ? `The ${thisYear} ring is the thickest yet.`
      : `${now.n} new plants went in this year.`
  const sel = years.find((y) => y.year === shown)
  const selNamed = sel ? sel.uids.filter((u) => plantings[u]?.nickname).slice(0, 6) : []
  const items = (entries ?? []).flatMap((e) => e.items.filter((i) => i.status !== 'skipped').map((i) => ({ i, e }))).slice(0, 5)
  const kinds = useMemo(() => (month ? [...month.species, ...(month.unchecked ?? [])].sort((a, b) => b.times - a.times) : []), [month])
  const jobs = month?.jobs ?? []
  const kindsShown = job ? kinds.filter((k) => k.job?.job === job) : kinds
  const wx = month?.weather
  const lastWx = wx?.days[wx.days.length - 1]

  const builtins: Record<string, ReactNode | null> = {
    nature_band: <NatureBand settings={settings} live={live} farm={data.farm} go={go} />,
    nature_saved: live ? <NatureSaved settings={settings} onOpen={() => { localStorage.setItem('farmstories.report', 'invoice'); go('reports') }} /> : null,
    vitals: <Vitals plantings={plantings} years={years} shown={shown} onYear={setYear} onOpenPlant={onOpenPlant} go={go} />,
    week_work: live ? <WeekWork settings={settings} go={go} /> : null,
    rings: (
      <section className="rings-row wood-row">
        <div className="rings-art wood-art">
          <Rings years={years} selected={shown} onSelect={setYear} size={460} living={f.alive} />
        </div>
        <div className="rings-story wood-story">
          <p className="eyebrow">The farm's tree rings</p>
          <h2 className="hand wood-head">{headline}</h2>
          <p className="wood-lede">{f.alive} {f.alive === 1 ? 'plant is' : `plants of ${f.kinds} ${f.kinds === 1 ? 'kind' : 'kinds'} are`} growing here. {f.climbing === 1 ? '1 vine climbs a living tree' : `${f.climbing} vines climb living trees`}{f.named.length ? `, and ${f.named.length} ${f.named.length === 1 ? 'plant has' : 'plants have'} a name` : ''}.</p>
          <p className="wood-year hand">{shown ?? ''}</p>
          {sel && (
            <p className="big-story">
              {sel.planted.length
                ? <>In {sel.year}, {whatWentIn(sel.planted)} went in.</>
                : <>Nothing new was planted in {sel.year}; the farm grew on what was already there.</>}
            </p>
          )}
          {selNamed.length > 0 && (
            <p className="wood-named">Planted that year: {selNamed.map((u, i) => (
              <span key={u}>{i > 0 && ', '}<button className="link" onClick={() => onOpenPlant(u)}>{plantings[u].nickname}</button></span>
            ))}</p>
          )}
          <div className="years" role="radiogroup" aria-label="Choose a year">
            {years.map((y) => (
              <button key={y.year} role="radio" aria-checked={y.year === shown} className={y.year === shown ? 'chip on' : 'chip'} onClick={() => setYear(y.year)}>{y.year}</button>
            ))}
          </div>
          <p className="hint">One ring for each year since the first planting: the more that went in, the wider and richer its colour. The bark thickens as the farm holds more living plants. Click a ring or a year.</p>
        </div>
      </section>
    ),
    wildlife_years: bio.length > 0 && nature ? (
      <section className="rings-row bio-row">
          <div className="rings-story">
            <p className="eyebrow">Who lives here, year by year</p>
            <h2 className="hand">{bioShown ? `${bioShown.kinds} wild kinds in ${bioShown.year}` : ''}</h2>
            {bioShown && (
              <p className="big-story">
                {bioShown.kinds === 0 ? <>Nothing was recorded in {bioShown.year}.</> : <>
                  {[bioShown.heard && `${bioShown.heard} heard by the microphone`, bioShown.seen && `${bioShown.seen} seen and photographed`,
                    bioShown.noted && `${bioShown.noted} written down`].filter(Boolean).join(', ')}.{' '}
                  {bioShown.new > 0 && <>{bioShown.new} of them were new to the farm.</>}
                </>}
              </p>
            )}
            <div className="years" role="radiogroup" aria-label="Choose a year">
              {bio.map((y) => (
                <button key={y.year} role="radio" aria-checked={y.year === bioShown?.year} className={y.year === bioShown?.year ? 'chip on' : 'chip'} onClick={() => setBioYear(y.year)}>{y.year}</button>
              ))}
            </div>
            <Towards years={bio} text={nature.by_year.direction.text} status={nature.by_year.direction.status} />
            <p className="hint">Each ring is a year: the more wild kinds found that year, the wider and greener it is. The bark thickens with every kind ever found on the farm ({bio[bio.length - 1]?.so_far ?? 0} so far). Only what was found on the farm counts, never sightings around it. {nature.by_year.wording} <button className="link" onClick={() => go('farm')}>See the scorecard</button></p>
          </div>
          <div className="rings-art">
            <BioRings years={bio} selected={bioShown?.year ?? null} onSelect={setBioYear} size={460} total={bio[bio.length - 1]?.so_far ?? 0} />
          </div>
        </section>
    ) : null,
    station: <FarmStation settings={settings} live={live} />,
    journal: (
        <div className="fcard life-journal">
          <div className="row-head">
            <h2 className="serif">The living journal</h2>
            {items.length > 0 && <button className="link" onClick={() => go('journal')}>Write in it →</button>}
          </div>
          {live && !entries ? <p className="hint">{lost.journal ? 'The journal could not be read just now.' : 'Opening the journal…'}</p> : items.length === 0 ? (
            <div className="journal-empty">
              <span className="je-art" aria-hidden>✍️</span>
              <p className="je-big hand">Today's page is empty.</p>
              <p>{live ? 'Write a line about what you did or saw. The journal files it for you: plantings, work, wildlife, weather.' : 'Connect to your farm to see the journal.'}</p>
              {live && <>
                <div className="je-ideas">{JOURNAL_IDEAS.map((t) => <span key={t}>“{t}”</span>)}</div>
                <button className="solid" onClick={() => go('journal')}>Write the first line</button>
              </>}
            </div>
          ) : (
            <ol className="timeline">
              {items.map(({ i, e }) => (
                <li key={i.uid} className={`tl-${HOW[i.kind][1]}`}>
                  <span className="tl-dot" aria-hidden>{ICON[i.kind]}</span>
                  <div>
                    <p className="tl-text">{i.summary}</p>
                    <p className="tl-meta"><span className={`tag how-${HOW[i.kind][1]}`}>{HOW[i.kind][0]}</span>
                      {new Date(e.at).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}{i.status === 'question' ? ' · needs an answer' : ''}</p>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
    ),
    who_shares: (
        <div className="fcard life-wild">
          <div className="row-head">
            <h2 className="serif">Who shares the farm</h2>
            <button className="link" onClick={() => go('nature')}>See everything →</button>
          </div>
          {kinds.length === 0
            ? <p className="hint">{!live ? 'Connect to your farm to see who shares it.' : !month ? (lost.month ? 'The last 30 days could not be read just now.' : 'Reading the last 30 days…') : 'Nothing recorded in the last 30 days. Connect Hear The Wild and iNaturalist on the Nature page, or write what you see in the journal.'}</p>
            : (
              <div className="wild-head">
                <div className="wild-count"><b>{month?.kinds ?? kinds.length}</b><span>kinds in the last 30 days</span>
                  <small>{kinds.filter((k) => k.how.includes('heard')).length} heard · {kinds.filter((k) => !k.how.includes('heard')).length} seen or written down{month?.unnamed ? ` · ${month.unnamed} not named (threatened)` : ''}</small></div>
                {jobs.length > 0 && (
                  <div className="wild-jobs">
                    <div className="job-bar" role="img" aria-label={`What they do: ${jobs.map((j) => `${j.label} ${j.kinds}`).join(', ')}`}>
                      {jobs.map((j) => (
                        <button key={j.job} className={job === j.job ? 'on' : ''} style={{ flexGrow: j.kinds, background: `var(--job-${j.job})` }}
                          title={`${j.label}: ${j.kinds} kinds`} onClick={() => setJob(job === j.job ? null : j.job)} aria-label={`Only ${j.label}`} />
                      ))}
                    </div>
                    <div className="home-jobs" role="radiogroup" aria-label="Show one job">
                      <button role="radio" aria-checked={!job} className={`chip ${!job ? 'on' : ''}`} onClick={() => setJob(null)}>Everyone</button>
                      {jobs.map((j) => (
                        <button key={j.job} role="radio" aria-checked={job === j.job} className={`chip ${job === j.job ? 'on' : ''}`} onClick={() => setJob(job === j.job ? null : j.job)}>
                          <i style={{ background: `var(--job-${j.job})` }} />{j.label} <small>{j.kinds}</small>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          <ul className="wild-tiles">
            {kindsShown.slice(0, 6).map((k) => (
              <li key={k.what}>
                <button className="tile-open" onClick={() => openKind(k.what)} aria-label={`Open ${k.what}`}>
                  <SpeciesPic src={k.photo} credit={k.photo_credit} />
                  <span className="wt-cap">
                    <b>{k.what}</b>
                    <span className="tile-tags">
                      <span className={`tag how-${k.how.includes('heard') ? 'heard' : 'seen'}`}>{k.how.includes('heard') ? 'Heard' : 'Seen'}</span>
                      {k.job && <span className="job-tag" title={k.job.text}><i style={{ background: `var(--job-${k.job.job})` }} />{k.job.label}</span>}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {job && kindsShown.length > 6 && <button className="link" onClick={() => go('nature')}>{kindsShown.length - 6} more {jobs.find((j) => j.job === job)?.label.toLowerCase()}s on the Nature page →</button>}
          <div className="how-key">
            <span className="how-key-lab">How we know</span>
            <span className="tag how-seen" title="Someone saw it, or a photo shows it">Seen</span>
            <span className="tag how-heard" title="A microphone heard it">Heard</span>
            <span className="tag how-measured" title="A reading or a measurement">Measured</span>
            <span className="tag how-said" title="Written in the journal">Said</span>
            <span className="tag how-hunch" title="A guess worth checking">A hunch</span>
            {lastWx && <span className="how-key-wx">Last 30 days: {inUnits(`${wx!.rain_mm ?? 0} mm of rain`, getUnits())}{wx!.rain_days ? ` on ${wx!.rain_days} days` : ''}, {wx!.low != null && wx!.high != null ? inUnits(`${Math.round(wx!.low)}–${Math.round(wx!.high)} °C`, getUnits()) : '—'} ({lastWx.how === 'measured' ? 'measured' : 'estimated'})</span>}
          </div>
        </div>
    ),
  }

  return (
    <div className="page home">
      <WaitingForOk settings={settings} live={live} data={data} />
      <WhereIsFarm settings={settings} live={live} onMap={() => go('map')} />
      {live && boards
        ? (screen === 'phone'
          ? <Board key="phone" settings={settings} cards={boards.phone.cards} own={false} farmSet={boards.phone.farm_set} noOwn startEdit
              builtins={PHONE_CARDS} stamp={data} extraTools={pick} onDone={() => { setArr(false); setScreen('home') }}
              note="This is the Farm screen on every paired phone: the cards show there in this order, one under another, and are read at each sync for the field. Phone cards are drawn here as their names."
              onSave={(cards) => saveLayout(settings, 'phone', cards, false).then(setBoards)} />
          : <Board key="home" settings={settings} cards={boards.home.cards} own={boards.home.own} farmSet={boards.home.farm_set} builtins={builtins} startEdit={arr} onDone={() => setArr(false)}
              about={boards.about} onAbout={(about) => setBoards({ ...boards, about })} stamp={data} extraTools={pick}
              onSave={(cards, own) => saveLayout(settings, 'home', cards, own).then(setBoards)} />)
        : live && !noBoards ? <p className="hint">Opening your farm…</p>      /* not the usual cards meanwhile: they would start over when the farm's own layout comes */
        : HOME_ORDER.map((n) => <Fragment key={n}>{builtins[n]}</Fragment>)}
    </div>
  )
}

// The phone's own cards, drawn on the computer as their names while arranging the phones' Farm screen.
const PHONE_NAMES = ['score', 'about', 'talk', 'switches', 'score_parts', 'weather', 'tasks', 'harvests', 'work', 'money', 'water']
const PHONE_CARDS: Record<string, ReactNode> = Object.fromEntries(PHONE_NAMES.map((n) => [n,
  <section key={n} className="fcard bd-card bd-phone-card"><p className="eyebrow">📱 Phone card</p><h3 className="bd-title">{BUILTIN_LABEL[n]}</h3></section>]))

// Today's order, while the farm's own layout loads (or when it can't be reached): engine/farmstories/boards.py HOME.
const HOME_ORDER = ['nature_band', 'nature_saved', 'vitals', 'week_work', 'rings', 'wildlife_years', 'station', 'journal', 'who_shares']

const ICON: Record<JournalItem['kind'], string> = { sighting: '👁', weather: '☁️', planted: '🌱', work: '🛠', hunch: '💭', note: '📝' }
const JOURNAL_IDEAS = ['Planted 5 pepper cuttings by the silver oaks', 'Heard a hornbill near the pond this morning', 'Mulched the upper plot, 2 hours']
const LAYERS: [string, string][] = [['Canopy', '#1f6f4a'], ['Sub-canopy', '#5f8a14'], ['Understory', '#b9700b'], ['Climber', '#c4552b'], ['Ground cover', '#2f8f8a']]

/** Four cards under the rings, each a small picture rather than a bare number: the plants by layer, the commonest
 *  kinds, the plants with names, and how much went in each year (a bar per ring). */
function Vitals({ plantings, years, shown, onYear, onOpenPlant, go }: {
  plantings: FarmData['plantings.json']; years: ReturnType<typeof yearsOf>; shown: number | null; onYear: (y: number) => void
  onOpenPlant: (uid: string) => void; go: (v: 'journal' | 'map' | 'nature' | 'farm') => void
}) {
  const v = useMemo(() => {
    const alive = Object.entries(plantings).filter(([, p]) => p.status === 'alive')
    const n = (p: (typeof alive)[number][1]) => p.count ?? 1
    const total = alive.reduce((a, [, p]) => a + n(p), 0)
    const layer = new Map<string, number>()
    const kind = new Map<string, number>()
    const named = new Map<string, string>()       // one kind per scientific name, shown by its common name
    for (const [, p] of alive) {
      const l = LAYERS.some(([k]) => k === p.canopy_layer) ? p.canopy_layer! : 'Other'
      layer.set(l, (layer.get(l) ?? 0) + n(p))
      const k = kindKey(p)
      if (!named.has(k)) named.set(k, p.common_name ?? p.label ?? 'Plant')
      kind.set(k, (kind.get(k) ?? 0) + n(p))
    }
    const kinds = [...kind.entries()].map(([k, c]) => [named.get(k)!, c] as [string, number]).sort((a, b) => b[1] - a[1])
    return { total, layer, kinds, named: alive.filter(([, p]) => p.nickname) }
  }, [plantings])
  const topKind = v.kinds[0]?.[1] ?? 1
  const most = Math.max(1, ...years.map((y) => y.n))
  return (
    <section className="vitals">
      <div className="vital v-plants">
        <span className="v-ic" aria-hidden>🌳</span>
        <b>{v.total}</b><span className="v-lab">living plants</span>
        <div className="v-stack" role="img" aria-label={`By layer: ${[...v.layer.entries()].map(([k, n]) => `${k} ${n}`).join(', ')}`}>
          {[...LAYERS, ['Other', '#9a8f84'] as [string, string]].filter(([k]) => v.layer.get(k)).map(([k, c]) => (
            <i key={k} style={{ flexGrow: v.layer.get(k), background: c }} title={`${k}: ${v.layer.get(k)}`} />
          ))}
        </div>
        <ul className="v-legend">
          {[...LAYERS, ['Other', '#9a8f84'] as [string, string]].filter(([k]) => v.layer.get(k)).map(([k, c]) => (
            <li key={k}><i style={{ background: c }} />{k} <small>{v.layer.get(k)}</small></li>
          ))}
        </ul>
      </div>
      <div className="vital v-kinds">
        <span className="v-ic" aria-hidden>🌿</span>
        <b>{v.kinds.length}</b><span className="v-lab">kinds of plant</span>
        <ul className="v-bars">
          {v.kinds.slice(0, 5).map(([k, n]) => (
            <li key={k}><span>{k}</span><i style={{ width: `${(100 * n) / topKind}%` }} /><small>{n}</small></li>
          ))}
        </ul>
      </div>
      <div className="vital v-named">
        <span className="v-ic" aria-hidden>🏷️</span>
        <b>{v.named.length}</b><span className="v-lab">{v.named.length === 1 ? 'plant with a name' : 'plants with names'}</span>
        <div className="v-names">
          {v.named.slice(0, 6).map(([u, p]) => <button key={u} className="hand" onClick={() => onOpenPlant(u)} title={`${p.label ?? ''}${p.number != null ? ` #${p.number}` : ''}`}>{p.nickname}</button>)}
          {!v.named.length && <button className="link" onClick={() => go('map')}>Name a plant from the map</button>}
        </div>
      </div>
      <div className="vital v-years">
        <span className="v-ic" aria-hidden>🪵</span>
        <b>{years.length}</b><span className="v-lab">{years.length === 1 ? 'ring' : 'rings'}, one for each year</span>
        <div className="v-cols" role="img" aria-label={`Planted each year: ${years.map((y) => `${y.year} ${y.n}`).join(', ')}`}>
          {years.map((y) => (
            <button key={y.year} className={y.year === shown ? 'on' : ''} onClick={() => onYear(y.year)} title={`${y.year}: ${y.n} planted`}>
              <i style={{ height: `${Math.max(4, (100 * y.n) / most)}%` }} />
              <small>’{String(y.year).slice(2)}</small>
            </button>
          ))}
        </div>
      </div>
    </section>
  )
}

/** Every year from the first record to now, quiet years included. */
function fillYears(ys: BioYear[]): BioYear[] {
  if (!ys.length) return []
  const by = new Map(ys.map((y) => [y.year, y]))
  const out: BioYear[] = []
  let soFar = 0
  for (let y = ys[0].year; y <= Math.max(new Date().getFullYear(), ys[ys.length - 1].year); y++) {
    const r = by.get(y)
    if (r) soFar = r.so_far
    out.push(r ?? { year: y, kinds: 0, new: 0, so_far: soFar, heard: 0, seen: 0, noted: 0, research_grade: 0, observations: 0, listening_days: 0, full_days: 0, groups: {} })
  }
  return out
}

const WORD: Record<string, string> = { up: 'Heading up', down: 'Heading down', steady: 'Holding steady', starting: 'The starting point', too_early: 'Too early to call' }

/** Towards nature positive: wild kinds found so far each year (a growing list), with 2030 marked. */
function Towards({ years, text, status }: { years: BioYear[]; text: string; status: string }) {
  const last = Math.max(2030, years[years.length - 1].year)
  const first = years[0].year
  const max = Math.max(1, ...years.map((y) => y.so_far))
  const W = 460, H = 120, x = (y: number) => 10 + ((y - first) / Math.max(1, last - first)) * (W - 20), yv = (v: number) => H - 22 - (v / max) * (H - 40)
  const pts = years.map((y) => `${x(y.year).toFixed(1)},${yv(y.so_far).toFixed(1)}`).join(' ')
  return (
    <div className="towards">
      <p className="eyebrow">Towards nature positive · <b className={`dir dir-${status}`}>{WORD[status] ?? status}</b></p>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Wild kinds found on the farm so far, by year, up to 2030">
        <line x1={x(2030)} x2={x(2030)} y1={8} y2={H - 22} className="t2030" />
        <text x={x(2030)} y={14} textAnchor="end" className="tlabel">2030 ›</text>
        <polyline points={pts} className="tline" />
        {years.map((y) => <circle key={y.year} cx={x(y.year)} cy={yv(y.so_far)} r={y.kinds ? 3.5 : 2} className={y.kinds ? 'tdot' : 'tdot quiet'}><title>{`${y.year}: ${y.so_far} kinds found so far`}</title></circle>)}
        {[first, years[years.length - 1].year].map((y, i) => <text key={y} x={x(y)} y={H - 6} textAnchor={i === 0 ? 'start' : 'middle'} className="tlabel">{y}</text>)}
        <text x={x(years[years.length - 1].year) - 6} y={yv(years[years.length - 1].so_far) - 8} textAnchor="end" className="tlabel strong">{years[years.length - 1].so_far} kinds so far</text>
      </svg>
      <p className="hint">{text}</p>
    </div>
  )
}

/** This week's work, ticked off from Home: what's overdue, today's and the rest of the week (up to six), with the
 * Planner a click away. A tick strikes it through, then it goes. */
function WeekWork({ settings, go }: { settings: Settings; go: (v: 'planner') => void }) {
  const [b, setB] = useState<TaskBoard | null>(null)
  const [gone, setGone] = useState<Record<string, boolean>>({})
  const [err, setErr] = useState('')
  const load = () => getTasks(settings).then(setB).catch((e: Error) => setErr(e.message))
  useEffect(() => { load() }, [settings]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!b) return err ? null : null
  const today = b.today
  const end = (() => { const d = new Date(today + 'T12:00:00'); d.setDate(d.getDate() + 6); return localDay(d) })()
  const due = b.tasks.filter((t) => t.status === 'open' && t.due && t.due <= end)
  const shown = due.slice(0, 6)
  const list = (t: Task) => b.lists.find((l) => l.uid === t.list_uid)
  const when = (t: Task) => t.due! < today ? 'overdue' : t.due === today ? 'today'
    : new Date(t.due! + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
  const tick = async (t: Task) => {
    setGone((g) => ({ ...g, [t.uid]: true }))
    try { await tickTask(settings, t.uid) } catch (e) { setGone((g) => ({ ...g, [t.uid]: false })); setErr((e as Error).message); return }
    window.setTimeout(load, 700)
  }
  return (
    <section className="fcard week-work">
      <div className="ww-head">
        <h2 className="serif">This week's work</h2>
        <span className="ww-count">{due.length ? `${due.length} to do${b.counts.overdue ? `, ${b.counts.overdue} overdue` : ''}` : 'Nothing due this week'}</span>
        <button className="link" onClick={() => go('planner')}>Open the Planner →</button>
      </div>
      {shown.length > 0 ? (
        <ul className="ww-list">
          {shown.map((t) => (
            <li key={t.uid} className={gone[t.uid] ? 'done' : ''}>
              <button className="ww-tick" onClick={() => !gone[t.uid] && tick(t)} aria-label={`Done: ${t.title}`} title="Done">{gone[t.uid] ? '✓' : ''}</button>
              <button className="ww-title" title={`Open: ${t.title}`} onClick={() => { sessionStorage.setItem('farmstories.opentask', JSON.stringify({ uid: t.uid, list: t.list_uid })); go('planner') }}>{t.title}</button>
              <span className={`ww-when${t.due! < today ? ' late' : t.due === today ? ' today' : ''}`}>{when(t)}</span>
              {list(t) && <span className="ww-list-name"><i style={{ background: list(t)!.colour }} />{list(t)!.name}</span>}
            </li>
          ))}
        </ul>
      ) : <p className="hint">A clear week. The Planner has what comes after it.</p>}
      {due.length > shown.length && <button className="link ww-more" onClick={() => go('planner')}>{due.length - shown.length} more this week</button>}
      {err && <p className="err">{err}</p>}
    </section>
  )
}

const PART_COLOR: Record<string, string> = { biodiversity: '#3fae6a', web: '#e0a42a', positive: '#4f9fd8' }
const PART_TAB: Record<string, string> = { biodiversity: 'biodiversity', web: 'web', positive: 'scorecard' }

/** Three rings, one inside the other, for the three parts; the nature score in the middle. */
function ScoreRings({ n, size = 230 }: { n: NatureScore; size?: number }) {
  const R = [92, 72, 52]
  return (
    <svg viewBox="0 0 220 220" width={size} height={size} className="nb-rings" role="img"
      aria-label={`Nature score ${n.score ?? 'not measured yet'} out of 100${n.band ? `, ${n.band}` : ''}: ${n.parts.map((p) => `${p.label} ${p.score == null ? 'not measured yet' : Math.round(p.score)}`).join(', ')}`}>
      {n.parts.map((p, i) => {
        const r = R[i], c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, p.score ?? 0)) / 100
        return (
          <g key={p.key} transform="rotate(-90 110 110)">
            <circle cx="110" cy="110" r={r} className="nb-ring-bg" style={{ stroke: PART_COLOR[p.key] }} />
            <circle cx="110" cy="110" r={r} className="nb-ring" style={{ stroke: PART_COLOR[p.key], strokeDasharray: `${v * c} ${c}` }} />
          </g>
        )
      })}
      <text x="110" y="112" className="nb-ring-num" textAnchor="middle">{n.score ?? '–'}</text>
      <text x="110" y="136" className="nb-ring-word" textAnchor="middle">{n.band ?? 'not measured yet'}</text>
    </svg>
  )
}

/** The first thing on Home: how the farm's nature is doing, in one number made of three parts, each a card that
 * opens its page: the biodiversity meter, the web of life, and the road towards nature positive. */
function NatureBand({ settings, live, farm, go }: { settings: Settings; live: boolean; farm?: string | null; go: (v: 'journal' | 'map' | 'farm') => void }) {
  const [n, setN] = useState<NatureScore | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    if (!live) return
    const asked = getNatureScore(settings)
    scoreAsked = Promise.race([asked.catch(() => undefined), new Promise((go) => setTimeout(go, 15_000))])      // a line that hangs holds nothing else up
    asked.then((x) => { setN(x); setErr('') }).catch((e: Error) => setErr(e.message))
  }, [settings, live])
  const open = (key: string) => { sessionStorage.setItem('farmstories.farmtab', PART_TAB[key] ?? 'overview'); go('farm') }
  const card = (key: string) => ({ role: 'link', tabIndex: 0, onClick: () => open(key),
    onKeyDown: (e: React.KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(key) } } })
  const part = (k: string) => n?.parts.find((p) => p.key === k)
  const bio = part('biodiversity'), web = part('web'), pos = part('positive')
  const word = !live ? 'Not connected to the farm.' : !n ? (err ? 'Its nature could not be read just now.' : 'Looking at its nature…') : n.score == null ? 'Its nature is still being measured.' : n.score >= 80 ? 'Full of life, and well connected.'
    : n.score >= 60 ? 'In good shape, with room to grow.' : n.score >= 40 ? 'Fair, with room to grow.' : 'At the start of the road.'
  return (
    <section className="nature-band">
      <div className="nb-head">
        <div>
          <p className="eyebrow light">{farm ? farm : 'Your farm'} · {new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}</p>
          <h1 className="hand">{word}</h1>
        </div>
        <div className="hero-actions">
          <button className="solid big" onClick={() => go('journal')}>Write in the journal</button>
          <button className="ghost light" onClick={() => go('map')}>Open the farm map</button>
        </div>
      </div>
      {!live ? <p className="hint light">Connect to the farm to see how its nature is doing.</p>
        : !n ? <p className="hint light">{err || 'Adding up the farm\'s nature…'}</p> : (
        <div className="nb-grid">
          <div className="nb-score" {...card('biodiversity')} aria-label="The nature score: open the biodiversity meter">
            <p className="eyebrow">Nature score</p>
            <ScoreRings n={n} />
            <ul className="nb-legend">
              {n.parts.map((p) => (
                <li key={p.key}><i style={{ background: PART_COLOR[p.key] }} /><span>{p.label}</span><b>{p.score == null ? '–' : Math.round(p.score)}</b></li>
              ))}
            </ul>
            <p className="nb-small">The plain average of its three parts, from the farm's own records.</p>
          </div>
          {bio && (
            <div className="nb-card nb-bio" {...card('biodiversity')} aria-label="Biodiversity: open the meter">
              <BrandIcon name="nature" className="nb-ico" /><p className="eyebrow"><i style={{ background: PART_COLOR.biodiversity }} />Biodiversity</p>
              <h2 className="nb-title">How rich the life is</h2>
              <Gauge m={{ day: n.day, index: bio.score, band: bio.band ?? null, measured: (bio.parts ?? []).filter((x) => x.score != null).length, parts: (bio.parts ?? []) as BioPart[] }} size={210} />
              <p className="nb-note">{(bio.parts ?? []).filter((x) => x.score != null).map((x) => `${x.label} ${Math.round(x.score!)}`).join(' · ')}</p>
            </div>
          )}
          {web && (
            <div className="nb-card nb-web" {...card('web')} aria-label="The web of life: open it">
              <BrandIcon name="web" className="nb-ico" /><p className="eyebrow"><i style={{ background: PART_COLOR.web }} />Web of life</p>
              <h2 className="nb-title">How connected it is <b>{web.score ?? '–'}</b></h2>
              <div className="nb-web-art"><WebOfLife web={n.web} compact /></div>
              <p className="nb-note">{n.web.connected.strong} of {n.web.connected.of} links strong · {n.web.connected.found} of {n.web.connected.parts} parts found{n.web.connected.weakest[0] ? ` · thinnest link: ${n.web.nodes.find((x) => x.id === n.web.connected.weakest[0].from)?.label} → ${n.web.nodes.find((x) => x.id === n.web.connected.weakest[0].to)?.label}` : ''}</p>
            </div>
          )}
          {pos && (
            <div className="nb-card nb-pos" {...card('positive')} aria-label="Towards nature positive: open the scorecard">
              <BrandIcon name="plants" className="nb-ico" /><p className="eyebrow"><i style={{ background: PART_COLOR.positive }} />Towards</p>
              <h2 className="nb-np">Nature Positive</h2>
              <p className={`nb-status s-${pos.status}`}>{pos.word}</p>
              <div className="nb-bar"><i style={{ width: `${pos.score ?? 0}%`, background: PART_COLOR.positive }} /><span>{pos.score ?? '–'} / 100</span></div>
              <ul className="nb-steps">
                {((pos.parts ?? []) as ScoreSub[]).map((x) => (
                  <li key={x.key}>
                    <span>{x.label}</span>
                    <b>{x.score == null ? 'later' : x.score}</b>
                    <small>{x.key === 'direction' && x.score == null ? 'Shows once two full years can be compared.' : x.note}</small>
                  </li>
                ))}
              </ul>
              <p className="nb-small">Measured progress towards nature positive, never a claim to be it.</p>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

const SAVED_ICON: Record<string, string> = { hunters: '🦉', nectar: '🌺', fruit: '🌱', watch: '📈' }

/** What nature saved the farm this year, up front: the sprays the wild pest patrol made unnecessary, then each other
 *  priced job on its own (never added up: the ways of counting overlap), and a story of a place that lost its helpers
 *  and paid. From the year's records and the farm's own numbers; the full working is in the Nature's invoice report. */
function NatureSaved({ settings, onOpen }: { settings: Settings; onOpen: () => void }) {
  const [year, setYear] = useState(() => new Date().getFullYear())
  const [p, setP] = useState<Period | null>(null)
  const [f] = useFarmNumbers(settings)
  const known = useNumbersKnown()
  useMoney(settings)
  const [story, setStory] = useState(0)
  useEffect(() => afterScore(() => void workYear(settings).then((x) => { setYear(x.year); setP(x.period) }).catch(() => undefined)), [settings])
  const rows = useMemo(() => (p ? pricedLines(p, f) : []), [p, f])
  const pests = rows.find((r) => r.id === 'insects')
  const shown = useCountUp(pests?.v?.[0] ?? 0)
  if (!p || known !== 'yes' || !rows.some((r) => r.v)) return null      // never priced with the starter numbers as if they were the farm's
  const others = rows.filter((r) => r.v && r.id !== 'insects')
  const needsPollinators = ['essential', 'great', 'modest'].includes(POLL_CROPS[f.crop]?.[1] ?? '')
  const hand = f.acres * f.handDays * f.wage
  const order = [...STORIES].sort((a, b) => Number(b.id === 'bees') - Number(a.id === 'bees'))
  const st = order[story % order.length]
  const [lo] = POLL_CLASS[POLL_CROPS[f.crop]?.[1] ?? 'modest']
  return (
    <section className="fcard saved-card">
      <div className="ns-main">
        <p className="eyebrow">What nature saved you in {year}</p>
        {pests?.v ? <>
          <h2 className="ns-big"><span>{inr(shown)}</span> of sprays you did not need</h2>
          <p className="ns-lede">{pests.members.length} kinds of insect-eaters kept the pests down, so {f.skip} of {f.sprays} sprays a season could be skipped on {f.acres} acres. Nature sent no bill.</p>
        </> : <h2 className="ns-big">The wild life here works for free</h2>}
        <ul className="ns-lines">
          {others.map((r) => (
            <li key={r.id}><span aria-hidden>{SAVED_ICON[r.id] ?? '•'}</span><b>{money(r.v!)}</b><small>{r.service.toLowerCase()}{r.id === 'nectar' && lo === 0 ? ' (your main crop needs them little)' : ''}</small></li>
          ))}
          {needsPollinators && hand > 0 && <li className="ns-if"><span aria-hidden>🖌️</span><b>{inr(hand)}</b><small>a year to pollinate by hand, if the pollinators went</small></li>}
        </ul>
        <p className="ns-note">Each worked out on its own from your farm's numbers, and never added up: the ways of counting overlap.</p>
        <button className="solid ns-open" onClick={onOpen}>See Nature's invoice →</button>
      </div>
      <aside className="ns-story" aria-live="polite">
        <p className="eyebrow">It has happened before · {st.tab}</p>
        <p className="ns-story-head">{st.gainShort} → {st.billShort}.</p>
        <p className="ns-price">{st.price}</p>
        <p className="ns-more">{st.more}</p>
        <p className="ns-src">{st.src}</p>
        <button className="link" onClick={() => setStory((i) => i + 1)}>Another story →</button>
      </aside>
    </section>
  )
}
