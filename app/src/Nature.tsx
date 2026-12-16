// Nature: who shares the farm (seen on iNaturalist, heard by the Hear The Wild
// microphones, written in the journal) and the weather from the farm's own
// station. Threatened species never reach this page: the engine leaves them out.
import { SpeciesPic } from './SpeciesPic'
import { openKind } from './Kind'
import { RangePicker, preset, rangeWords, type Range } from './RangePicker'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { getUnits, inUnits } from './lib/units'
import { getBirds, setBirds, getInat, getInatFeed, getPeriod, getSightings, getSources, setSources, syncSource, type InatFeed, type Settings } from './farm'
import type { BirdSource, Birds, InatStats, Period, Sighting, Sightings, Sources, WeatherDay } from './types'
import { nextDay } from './lib/day'

const SOURCE: Record<Sighting['source'], string> = {
  inaturalist: 'iNaturalist', hearthewild: 'Hear The Wild', journal: 'Journal', log: 'Logged',
}
const HOW: Record<string, string> = { seen: 'Seen', heard: 'Heard', said: 'Said', hunch: 'A hunch, not a fact' }

const short = (day: string) => new Date(day + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

function Weather({ days }: { days: WeatherDay[] }) {
  const last = days.slice(-30)
  if (!last.length) return <p className="hint">No weather yet. Connect Hear The Wild below; your station's daily readings come with it.</p>
  const maxRain = Math.max(5, ...last.map((d) => d.rain_mm ?? 0))
  const lo = Math.min(...last.map((d) => d.t_min ?? 99)), hi = Math.max(...last.map((d) => d.t_max ?? -99))
  const span = Math.max(1, hi - lo)
  const today = last[last.length - 1]
  const measured = last.filter((d) => d.how === 'measured').length
  return (
    <div className="wx">
      <div className="wx-now">
        <p className="eyebrow">{short(today.day)}</p>
        <b className="serif">{today.t_min != null && today.t_max != null ? inUnits(`${Math.round(today.t_min)}–${Math.round(today.t_max)} °C`, getUnits()) : '—'}</b>
        <span>{today.rain_mm ? inUnits(`${today.rain_mm.toFixed(1)} mm rain`, getUnits()) : 'no rain'}{today.humidity != null ? ` · ${Math.round(today.humidity)}% humid` : ''}</span>
        <span className={`tag how-${today.how === 'measured' ? 'measured' : 'hunch'}`}>{today.how === 'measured' ? 'Measured on the farm' : 'Estimated'}</span>
      </div>
      <div className="wx-chart" role="img" aria-label={`Rain and temperature for the last ${last.length} days`}>
        {last.map((d) => (
          <div key={d.day} className={`wx-day ${d.how}`} title={`${short(d.day)}: ${inUnits(`${d.t_min ?? '?'}–${d.t_max ?? '?'} °C, ${d.rain_mm ?? 0} mm`, getUnits())}${d.how === 'estimated' ? ' (estimated)' : ''}`}>
            <i className="t" style={{
              bottom: `${44 + ((d.t_min ?? lo) - lo) / span * 50}%`,
              height: `${Math.max(2, ((d.t_max ?? lo) - (d.t_min ?? lo)) / span * 50)}%`,
            }} />
            <i className="r" style={{ height: `${(d.rain_mm ?? 0) / maxRain * 40}%` }} />
          </div>
        ))}
      </div>
      <p className="hint">
        Bars below are rain; the marks above are each day's low to high. {measured} of {last.length} days were measured by the farm's own
        station{measured < last.length ? '; the paler days are estimates from the nearest weather service' : ''}.
      </p>
    </div>
  )
}

const BIRD_NAMES: Record<BirdSource, string> = { htw: 'Hear The Wild', go: 'BirdNET-Go', pi: 'BirdNET-Pi' }

/** Where the bird sounds come from: one source only, so a recorder that also streams to Hear The Wild is never
 *  counted twice. The farm server reads it by itself (a recorder every 10 minutes, Hear The Wild every hour). */
function BirdSources({ settings, onSynced }: { settings: Settings; onSynced: () => void }) {
  const [b, setB] = useState<Birds | null>(null)
  const filled = useRef(false)
  const [use, setUse] = useState<BirdSource>('htw')
  const [f, setF] = useState({ htw_link: '', go: '', host: '', user: '', key: '' })
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    getBirds(settings).then((r) => {
      setB(r); setMsg('')
      if (filled.current) return            // read again by itself: what is being typed stays
      filled.current = true; setUse(r.use ?? 'htw')
      setF({ htw_link: r.htw_link, go: r.go, host: r.pi.host ?? '', user: r.pi.user ?? '', key: r.pi.key ?? '' })
    }).catch((e: Error) => setMsg(e.message))
  }, [settings])
  const save = async () => {
    setBusy(true); setMsg('')
    try {
      await setBirds(settings, { use, htw_link: f.htw_link, go: f.go, pi: f.host ? { host: f.host, user: f.user || null, key: f.key || null } : {} })
      const r = await syncSource(settings, use === 'htw' ? 'hearthewild' : use === 'go' ? 'birdnet-go' : 'birdnet-pi')
      const hidden = r.threatened ? ` ${r.threatened} threatened ${r.threatened === 1 ? 'species was' : 'species were'} counted but not named.` : ''
      setMsg(`${BIRD_NAMES[use]}: ${r.days} days read.${hidden}`)
      setB(await getBirds(settings)); onSynced()
    } catch (e) { setMsg((e as Error).message) }
    setBusy(false)
  }
  const last = b?.synced[use]
  const ready = use === 'htw' ? f.htw_link.trim() : use === 'go' ? f.go.trim() : f.host.trim()
  return (
    <div className="conn">
      <h3>Bird sounds</h3>
      <p className="hint">Where the farm's recorder is read. Choose one: if your BirdNET-Go already streams to Hear The Wild, take it from Hear The Wild so nothing is counted twice.</p>
      <div className="seg" role="radiogroup" aria-label="Bird sounds come from">
        {(['htw', 'go', 'pi'] as BirdSource[]).map((k) => (
          <button key={k} role="radio" aria-checked={use === k} className={use === k ? 'on' : ''} onClick={() => setUse(k)}>{BIRD_NAMES[k]}</button>
        ))}
      </div>
      {use === 'htw' && <input placeholder="Hear The Wild share link: https://hearthewild.org/share/…" value={f.htw_link} onChange={(e) => setF({ ...f, htw_link: e.target.value })} />}
      {use === 'go' && <input placeholder="BirdNET-Go address, e.g. http://birdnet.local:8080" value={f.go} onChange={(e) => setF({ ...f, go: e.target.value })} />}
      {use === 'pi' && <div className="wx-ssh">
        <input placeholder="BirdNET-Pi computer, e.g. birdnetpi.local" value={f.host} onChange={(e) => setF({ ...f, host: e.target.value })} />
        <input placeholder="User, e.g. pi" value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} />
        <input placeholder="SSH key, e.g. ~/.ssh/id_ed25519" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} />
      </div>}
      <div className="conn-bar">
        <button className="solid" disabled={busy || !ready} onClick={save}>{busy ? 'Reading…' : 'Save and read now'}</button>
        <span className="hint">{last ? `Kept up to date by itself; last read ${new Date(last).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}` : b ? 'Not read yet' : msg ? '' : 'Looking…'}{b?.days ? ` · ${Object.values(b.days).reduce((x, y) => x + y, 0)} days kept` : ''}</span>
      </div>
      {b?.problems[use] && <p className="err">{b.problems[use]}</p>}
      {msg && <p className="note-msg">{msg}</p>}
    </div>
  )
}

function Connections({ settings, onSynced }: { settings: Settings; onSynced: () => void }) {
  const [s, setS] = useState<Sources | null>(null)
  const filled = useRef(false)
  const [form, setForm] = useState({ inat_user: '', inat_project: '', htw_link: '' })
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState('')
  useEffect(() => {
    getSources(settings).then((r) => { setS(r); setMsg(''); if (filled.current) return; filled.current = true; setForm({ inat_user: r.inat_user, inat_project: r.inat_project, htw_link: r.htw_link }) })
      .catch((e: Error) => setMsg(e.message))
  }, [settings])

  const run = async (which: 'inaturalist' | 'hearthewild') => {
    setBusy(which); setMsg('')
    try {
      // only what this form shows: the Hear The Wild link is changed in another card, and ours may be an old one
      const saved = await setSources(settings, { inat_user: form.inat_user, inat_project: form.inat_project })
      setS(saved)
      const r = await syncSource(settings, which)
      const left = (r.threatened ? ` ${r.threatened} threatened ${r.threatened === 1 ? 'species was' : 'species were'} counted but not named.` : '')
      setMsg(which === 'inaturalist'
        ? `iNaturalist: ${r.added} new, ${r.updated} already here. ${r.too_far} too far from the farm, ${r.hidden_place} with a hidden place.${left}${r.neighbours != null ? ` ${r.neighbours} kinds around the farm.` : ''}`
        : `Hear The Wild: ${r.days} days read, ${r.added} new.${left}`)
      setS(await getSources(settings))
      onSynced()
    } catch (e) { setMsg((e as Error).message) } finally { setBusy('') }
  }
  const when = (t: string | null) => (t ? `Last fetched ${new Date(t).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}` : 'Not fetched yet')

  return (
    <section className="connections">
      <h2 className="serif">Connections</h2>
      <BirdSources settings={settings} onSynced={onSynced} />
      <div className="conn">
        <h3>iNaturalist</h3>
        <p className="hint">Your own sightings within 600 m of the farm. Sightings with a hidden place are left out.</p>
        <input placeholder="Your iNaturalist user name" value={form.inat_user} onChange={(e) => setForm({ ...form, inat_user: e.target.value })} />
        <input placeholder="Optional: a project for the area around the farm (its link)" value={form.inat_project} onChange={(e) => setForm({ ...form, inat_project: e.target.value })} />
        <div className="conn-bar">
          <button className="solid" disabled={!!busy || !form.inat_user.trim()} onClick={() => run('inaturalist')}>{busy === 'inaturalist' ? 'Fetching…' : 'Fetch sightings'}</button>
          <span className="hint">{s ? when(s.inat_synced) : msg ? '' : 'Looking…'}</span>
        </div>
      </div>
      {msg && <p className="note-msg">{msg}</p>}
      <p className="hint">Only the farm file asks these services for data; nothing about the farm is sent to them except your user name or link.</p>
    </section>
  )
}

export function Nature({ settings, live }: { settings: Settings; live: boolean }) {
  const [range, setRange] = useState<Range>(() => preset('30'))
  const [job, setJob] = useState<string | null>(null)
  const [p, setP] = useState<Period | null>(null)
  const [pFor, setPFor] = useState<Range | null>(null)       // the days `p` is about: another range may be picked already
  const want = useRef<Range>(range)
  useEffect(() => { want.current = range }, [range])
  const [all, setAll] = useState<Sightings | null>(null)
  const [err, setErr] = useState('')
  const [inat, setInat] = useState<InatStats | null>(null)
  const load = useCallback(() => {
    if (!live) return
    getInat(settings).then(setInat).catch(() => undefined)
    // the picked "to" day is included; the engine's end is the day after (exclusive)
    Promise.all([getPeriod(settings, range.from, nextDay(range.to)), getSightings(settings, range.from, nextDay(range.to))])
      .then(([a, b]) => { if (want.current === range) { setP(a); setPFor(range); setAll(b); setErr('') } })
      .catch((e: Error) => { if (want.current === range) setErr(e.message) })
  }, [settings, live, range])
  useEffect(load, [load])
  const loadNow = useRef(load)            // a sync takes long: at its end the days then picked are read, not those at its start
  useEffect(() => { loadNow.current = load }, [load])

  // birds not yet checked as not protected: named here, on the farm's own screen, and nowhere that leaves the farm
  const species = useMemo(() => p ? [...p.species, ...(p.unchecked ?? [])].sort((a, b) => b.times - a.times) : [], [p])
  const recent = useMemo(() => (all?.sightings ?? []).slice(0, 12), [all])
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to see who shares it.</p></div>

  return (
    <div className="page nature">
      <section className="nature-head">
        <p className="eyebrow">Who shares the farm</p>
        <h1 className="hand">{!p || pFor !== range ? (err ? 'It could not be read just now.' : 'Looking at who lives here…') : (p.kinds ?? species.length) ? `${p.kinds ?? species.length} kinds of life, ${rangeWords(range)}.` : 'Nothing recorded yet.'}</h1>
        <RangePicker value={range} onChange={setRange} />
        {err && <p className="err">{err}</p>}
      </section>

      {inat && (inat.project || inat.years.length > 0) && <InatCard s={inat} settings={settings} />}
      <InatFeedCard settings={settings} />

      <section className="two">
        <div>
          <h2 className="serif">Who does what</h2>
          {p?.jobs && p.jobs.length > 0 && (
            <div className="job-eggs" role="radiogroup" aria-label="Show one job">
              {p.jobs.map((j) => {
                const w = Math.round(26 + 34 * Math.sqrt(j.kinds / Math.max(...p.jobs!.map((x) => x.kinds))))
                return (
                  <button key={j.job} role="radio" aria-checked={job === j.job} className={`job-egg ${job === j.job ? 'on' : ''}`} onClick={() => setJob(job === j.job ? null : j.job)}>
                    <span className="shape" style={{ width: w, height: Math.round(w * 1.27), background: `var(--job-${j.job})` }} />
                    <b>{j.kinds}</b><span>{j.label}</span>
                  </button>
                )
              })}
            </div>
          )}
          {p && species.length === 0 && <p className="hint">Connect Hear The Wild or iNaturalist, or write what you see in the journal.</p>}
          <ul className="kinds">
            {species.filter((k) => !job || k.job?.job === job).slice(0, job ? 200 : 40).map((k) => (
              <li key={k.what} className="kind-row" onClick={() => openKind(k.what)} role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') openKind(k.what) }}>
                <SpeciesPic src={k.photo} credit={k.photo_credit} />
                <div>
                  <b>{k.what}</b>
                  {k.job && <span className="job-tag" title={k.job.text}><i style={{ background: `var(--job-${k.job.job})` }} />{k.job.label}</span>}
                  {k.job?.text && <span className="job-text">{k.job.text}{k.job.by === 'group' ? ' (as its group does)' : ''}</span>}
                  <span className="hint">{k.how.map((h) => HOW[h] ?? h).join(' · ')} · {k.times} {k.times === 1 ? 'record' : 'records'}{k.detections ? ` · heard ${k.detections} times` : ''}</span>
                </div>
              </li>
            ))}
          </ul>

          <h2 className="serif">Weather</h2>
          {p && <Weather days={p.weather.days} />}

          <h2 className="serif">Latest</h2>
          <ul className="feed">
            {recent.map((x) => (
              <li key={x.uid} className={`how-${x.how}`}>
                <span className="tag">{HOW[x.how] ?? x.how}</span>
                <span className="feed-text">{x.what}{x.url ? <> · <a href={x.url} target="_blank" rel="noreferrer">on iNaturalist</a></> : ''}</span>
                <span className="feed-when">{short(x.day)} · {SOURCE[x.source]}</span>
              </li>
            ))}
          </ul>

          {all?.neighbours && all.neighbours.species.length > 0 && (
            <>
              <h2 className="serif">Neighbours</h2>
              <p className="hint">Seen around the farm by the iNaturalist community (project “{all.neighbours.project}”), not on the farm itself.
                {all.neighbours.threatened_left_out ? ` ${all.neighbours.threatened_left_out} threatened kinds are left out.` : ''}</p>
              <ul className="kinds small">
                {all.neighbours.species.slice(0, 24).map((n) => (
                  <li key={n.scientific}>
                    <SpeciesPic src={n.photo} credit={n.photo_credit} />
                    <div><b>{n.what}</b><span className="hint">{n.count} {n.count === 1 ? 'sighting' : 'sightings'}</span></div>
                  </li>
                ))}
              </ul>
              <p className="hint">Photos and records: iNaturalist contributors, under the licence each one chose (hover a photo for its credit).</p>
            </>
          )}
        </div>
        <aside>
          <Connections settings={settings} onSynced={() => loadNow.current()} />
          <div className="legend-card">
            <h3>How we know</h3>
            <p><span className="tag how-seen">Seen</span> someone saw it, or a photo shows it</p>
            <p><span className="tag how-heard">Heard</span> a microphone heard it</p>
            <p><span className="tag how-measured">Measured</span> the farm's own station</p>
            <p><span className="tag how-said">Said</span> written in the journal</p>
          </div>
        </aside>
      </section>
    </div>
  )
}

/** The iNaturalist project and the farm's own sightings by year: on the farm, around it, research grade, who looked. */
function InatCard({ s, settings }: { s: InatStats; settings: Settings }) {
  const p = s.project
  const [photos, setPhotos] = useState<InatFeed['items']>([])
  useEffect(() => { getInatFeed(settings, 80).then((f) => setPhotos(f.items.filter((x) => x.photo && x.where === 'farm').slice(0, 16))).catch(() => setPhotos([])) }, [settings])
  const farm = s.years.reduce((n, y) => n + y.farm.observations, 0)
  const around = s.years.reduce((n, y) => n + y.around.observations, 0)
  const people = new Map<string, number>()
  for (const y of s.years) for (const [k, v] of Object.entries(y.farm.observers)) people.set(k, (people.get(k) ?? 0) + v)
  const max = Math.max(1, ...s.years.map((y) => y.farm.observations + y.around.observations))
  const lastFarm = s.years.length ? s.years[s.years.length - 1].farm.kinds_so_far ?? 0 : 0
  return (
    <section className="fcard inat-card">
      <div className="cardhead">
        <h2 className="serif">Seen on iNaturalist</h2>
        {p && <a className="small-link it-project" href={p.url} target="_blank" rel="noreferrer" title={p.title ?? p.project}>{p.title ?? p.project} ↗</a>}
      </div>
      <div className="inat-tiles2">
        <div className="it-hero">
          <span className="it-num">{lastFarm}</span>
          <span className="it-lab">kinds of life seen on the farm</span>
          {photos.length > 0 && <div className="it-mosaic">{photos.map((x) => (
            <a key={x.id} href={x.url} target="_blank" rel="noreferrer" title={x.what ?? ''}><img src={x.photo!} alt={x.what ?? ''} loading="lazy" /></a>))}</div>}
        </div>
        <div className="it-tile">
          <span className="it-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 22s7-6.2 7-12a7 7 0 1 0-14 0c0 5.8 7 12 7 12z" /><circle cx="12" cy="10" r="2.6" /></svg></span>
          <span className="it-num">{farm}</span><span className="it-lab">sightings on the farm</span><small>within {s.radius_m} m of its middle</small>
          <GroupBars groups={sumGroups(s.years.map((y) => y.farm.groups))} />
        </div>
        <div className="it-tile it-quiet">
          <span className="it-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" strokeDasharray="3 3" /><circle cx="12" cy="12" r="3" /></svg></span>
          <span className="it-num">{around}</span><span className="it-lab">around the farm</span><small>kept apart, never counted as the farm's</small>
          <Reach farm={farm} around={around} radius={s.radius_m} />
        </div>
        {p && (() => {
          const pct = p.observations ? Math.round((100 * p.research_grade) / p.observations) : 0
          const fr = s.years.reduce((n, y) => n + y.farm.research_grade, 0)
          const fpct = farm ? Math.round((100 * fr) / farm) : 0
          return (
            <div className="it-tile it-ring">
              <span className="it-lab">research grade</span><small>at least two people agreed on what it is</small>
              <div className="it-rings">
                <Donut pct={fpct} label="on the farm" sub={`${fr} of ${farm}`} />
                <Donut pct={pct} label="the whole project" sub={`${p.research_grade} of ${p.observations}`} quiet />
              </div>
            </div>) })()}
        {p && <div className="it-tile">
          <span className="it-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M5 19c8 0 14-6 14-14-8 0-14 6-14 14z" /><path d="M5 19l7-7" /></svg></span>
          <span className="it-num">{p.species}</span><span className="it-lab">species in the whole project</span><small>the sanctuary and its surroundings</small>
          <GroupBars groups={p.groups} quiet />
        </div>}
      </div>
      <div className="inat-years" role="img" aria-label="Sightings each year, on the farm and around it">
        {s.years.map((y) => (
          <div key={y.year} className="iy" title={`${y.year}: ${y.farm.observations} on the farm (${y.farm.research_grade} research grade, ${y.farm.kinds} kinds, ${y.farm.new_kinds ?? 0} new), ${y.around.observations} around it`}>
            <div className="iy-bar">
              <span className="iy-farm" style={{ height: `${(100 * y.farm.observations) / max}%` }} />
              <span className="iy-around" style={{ height: `${(100 * y.around.observations) / max}%` }} />
            </div>
            <b>{y.farm.kinds}</b>
            <small>{y.year}</small>
          </div>
        ))}
      </div>
      <p className="hint"><i className="sw farm" /> on the farm <i className="sw around" /> around it · the number is kinds seen on the farm that year.</p>
      {(people.size > 0 || (p && p.contributors.length > 0)) && (
        <div className="inat-people">
          <h3>Who looked</h3>
          <ul>
            {(p?.contributors.length ? p.contributors : [...people.entries()].map(([login, observations]) => ({ login, observations, species: 0 }))).map((c) => (
              <li key={c.login}><b>{c.login}</b> · {people.get(c.login) ?? 0} on the farm{p ? `, ${c.observations} in the project` : ''}{c.species ? ` · ${c.species} species` : ''}</li>
            ))}
          </ul>
        </div>
      )}
      <p className="hint">Sightings with a hidden place and threatened species are left out. Research grade means at least two people agreed on what it is.</p>
    </section>
  )
}

const GROUP_ICON: Record<string, string> = { Aves: '🐦', Plantae: '🌿', Insecta: '🦋', Reptilia: '🦎', Amphibia: '🐸', Mammalia: '🐒', Fungi: '🍄',
  Arachnida: '🕷️', Mollusca: '🐌', Actinopterygii: '🐟', Animalia: '🐾', Chromista: '🟤', Protozoa: '🔬' }
const GROUP_MANY: Record<string, string> = { Aves: 'Birds', Plantae: 'Plants', Insecta: 'Insects', Reptilia: 'Reptiles', Amphibia: 'Frogs and toads',
  Mammalia: 'Mammals', Fungi: 'Fungi', Arachnida: 'Spiders', Mollusca: 'Snails', Actinopterygii: 'Fish', Animalia: 'Other animals' }
const sumGroups = (gs: Record<string, number>[]) => {
  const out: Record<string, number> = {}
  for (const g of gs) for (const [k, v] of Object.entries(g ?? {})) out[k] = (out[k] ?? 0) + v
  return out
}

/** The kinds of life behind a number: birds, insects, plants… each with its picture and a bar. */
function GroupBars({ groups, quiet }: { groups: Record<string, number> | null | undefined; quiet?: boolean }) {
  const rows = Object.entries(groups ?? {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1])
  if (!rows.length) return null
  const top = rows.slice(0, 5), rest = rows.slice(5).reduce((n, [, v]) => n + v, 0), max = top[0][1]
  return (
    <ul className={`it-groups${quiet ? ' quiet' : ''}`}>
      {top.map(([g, n]) => (
        <li key={g}><span className="ig-ic" aria-hidden>{GROUP_ICON[g] ?? '🐾'}</span><span className="ig-name">{GROUP_MANY[g] ?? g}</span>
          <i style={{ width: `${(100 * n) / max}%` }} /><small>{n}</small></li>
      ))}
      {rest > 0 && <li className="ig-rest"><span className="ig-ic" aria-hidden>＋</span><span className="ig-name">Others</span><i style={{ width: `${(100 * rest) / max}%` }} /><small>{rest}</small></li>}
    </ul>
  )
}

/** On the farm and around it: the farm's circle (its radius) inside the wider ring, each sized by its sightings. */
function Reach({ farm, around, radius }: { farm: number; around: number; radius: number }) {
  const all = Math.max(1, farm + around)
  const rf = 18 + 30 * Math.sqrt(farm / all), ra = 18 + 52 * Math.sqrt(1)
  return (
    <div className="it-reach">
      <svg viewBox="0 0 160 160" role="img" aria-label={`${farm} sightings on the farm, ${around} around it`}>
        <circle cx="80" cy="80" r={ra} className="r-around" />
        <circle cx="80" cy="80" r={rf} className="r-farm" />
        <text x="80" y="84" className="r-in">{farm}</text>
        <text x="80" y={80 - ra + 14} className="r-out">{around} around</text>
      </svg>
      <p>{farm + around ? `${Math.round((100 * farm) / all)}% of the sightings nearby are on the farm itself (within ${radius} m).` : 'No sightings yet.'}</p>
    </div>
  )
}

function Donut({ pct, label, sub, quiet }: { pct: number; label: string; sub: string; quiet?: boolean }) {
  return (
    <div className={`it-donut${quiet ? ' quiet' : ''}`}>
      <svg viewBox="0 0 64 64" className="it-ringsvg" role="img" aria-label={`${pct}% research grade ${label}`}>
        <circle cx="32" cy="32" r="26" className="bg" />
        <circle cx="32" cy="32" r="26" className="fg" strokeDasharray={`${(pct / 100) * 163.4} 163.4`} transform="rotate(-90 32 32)" />
        <text x="32" y="37">{pct}%</text>
      </svg>
      <b>{label}</b><small>{sub}</small>
    </div>
  )
}

const GROUP_WORD: Record<string, string> = { Aves: 'Bird', Plantae: 'Plant', Insecta: 'Insect', Reptilia: 'Reptile', Amphibia: 'Frog or toad',
  Mammalia: 'Mammal', Fungi: 'Fungus', Arachnida: 'Spider', Mollusca: 'Snail', Animalia: 'Animal' }
const ago = (iso: string | null) => {
  if (!iso) return 'never'
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  return m < 1 ? 'just now' : m < 60 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`
}

/** The newest iNaturalist sightings on the farm and around it, fetched by themselves every 30 minutes. */
function InatFeedCard({ settings }: { settings: Settings }) {
  const [f, setF] = useState<InatFeed | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const load = useCallback(() => { getInatFeed(settings).then(setF).catch(() => undefined) }, [settings])
  useEffect(() => { load(); const t = window.setInterval(load, 5 * 60 * 1000); return () => window.clearInterval(t) }, [load])
  if (!f || (!f.user && !f.project)) return null
  return (
    <section className="fcard inat-feed">
      <div className="cardhead">
        <h2 className="serif">Latest on iNaturalist</h2>
        <span className="row inat-links">{f.links.map((l) => <a key={l.url} className="small-link" href={l.url} target="_blank" rel="noreferrer">{l.label} ↗</a>)}</span>
      </div>
      <p className="hint">Checked {ago(f.checked)}; new sightings come in by themselves every {f.every_min} minutes while the farm server runs.{' '}
        <button className="link" disabled={busy} onClick={() => { setBusy(true); setMsg(''); syncSource(settings, 'inaturalist').then(() => load()).catch((e: Error) => setMsg(e.message)).finally(() => setBusy(false)) }}>{busy ? 'Checking…' : 'Check now'}</button>
        {msg && <span className="err"> {msg}</span>}</p>
      {f.items.length === 0 ? <p className="hint">Nothing yet.</p> : (
        <ul className="inat-feed-list">{f.items.map((x) => (
          <li key={x.id}>
            <a href={x.url} target="_blank" rel="noreferrer" title="Open on iNaturalist">
              {x.photo ? <img src={x.photo} alt={x.what ?? ''} loading="lazy" /> : <span className="if-nopic">{GROUP_WORD[x.group ?? ''] ?? '?'}</span>}
              <span className="if-body">
                <b>{x.what ?? 'Not named yet'}</b>
                {x.scientific && x.scientific !== x.what && <i>{x.scientific}</i>}
                <small>{[GROUP_WORD[x.group ?? ''], x.observer, new Date(x.at).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })].filter(Boolean).join(' · ')}</small>
                <span className="if-tags">
                  <span className={`tag ${x.where === 'farm' ? 'ok' : ''}`}>{x.where === 'farm' ? 'On the farm' : 'Around the farm'}</span>
                  {x.quality === 'research' && <span className="tag">Research grade</span>}
                  {Date.now() - new Date(x.added).getTime() < 36 * 3600 * 1000 && <span className="tag warn">New</span>}
                </span>
              </span>
            </a>
          </li>))}</ul>
      )}
      <p className="hint">{f.note}{f.items.some((x) => x.photo_credit) ? ' Photos belong to their observers; open one to see its licence.' : ''}</p>
    </section>
  )
}
