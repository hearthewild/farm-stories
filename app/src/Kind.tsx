import { useEffect, useState, useSyncExternalStore } from 'react'
import { getHtwCard, getKind, type Settings } from './farm'
import { SpeciesPic } from './SpeciesPic'
import type { HtwCard, KindPage } from './types'

/** One kind's own page: its job on the farm, when it calls through the day and through the year, when it was first
 *  and last recorded, and each sighting. Opened from Home, the Nature page and My farm. */
const nice = (d?: string | null) => (d ? new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
const hr = (h: number) => `${((h + 11) % 12) + 1} ${h < 12 ? 'am' : 'pm'}`
const HOW: Record<string, string> = { hearthewild: 'Hear The Wild', 'birdnet-go': 'BirdNET-Go', 'birdnet-pi': 'BirdNET-Pi', inaturalist: 'iNaturalist', journal: 'the journal', log: 'the phone' }

// One bird or other kind open at a time, from anywhere in the app: openKind('Coppersmith Barbet').
let openName: string | null = null
const subs = new Set<() => void>()
export const openKind = (name: string | null) => { openName = name; subs.forEach((f) => f()) }
/** Rendered once in the app: the pop-up for whichever kind was opened. */
export function KindHost({ settings }: { settings: Settings }) {
  const name = useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f) } }, () => openName)
  return name ? <KindSheet key={name} settings={settings} name={name} onClose={() => openKind(null)} /> : null
}

/** What Hear The Wild's page says about the bird, shown here with a link to the page. */
function HtwPart({ settings, bid }: { settings: Settings; bid: string }) {
  const [c, setC] = useState<HtwCard | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getHtwCard(settings, bid).then(setC).catch((e: Error) => setErr(e.message)) }, [settings, bid])
  if (err) return <p className="hint htw-off">From Hear The Wild: {err}</p>
  if (!c) return <p className="hint">Asking Hear The Wild…</p>
  const days = Object.entries(c.last_7_days)
  const dmax = Math.max(1, ...days.map(([, n]) => n))
  const pic = c.photo ?? c.art
  return (
    <section className="htw-part">
      <div className="htw-headrow"><span className="eyebrow">From Hear The Wild</span>
        <a className="kind-link htw" href={c.page} target="_blank" rel="noreferrer">Open the full page ↗</a></div>
      {pic && <figure className="htw-pic"><img src={pic.url} alt={c.common ?? ''} loading="lazy" />
        <figcaption>{pic.credit ? `${pic.credit}` : ''}{pic.license ? ` · ${pic.license}` : ''}</figcaption></figure>}
      {c.about && <p className="htw-about">{c.about} {c.wikipedia && <a href={c.wikipedia} target="_blank" rel="noreferrer">Wikipedia ↗</a>}</p>}
      <ul className="kind-traits">
        {c.traits.status_text && <li><b>Status</b> <span className={`st st-${c.traits.status_level ?? 'ok'}`}>{c.traits.status_text}</span></li>}
        {c.traits.watch_out && <li><b>Watch out</b> {c.traits.watch_out}</li>}
        {c.traits.mass_g && <li><b>Weighs</b> about {c.traits.mass_g} g</li>}
      </ul>
      {days.length > 0 && <>
        <h3>The last 7 days on Hear The Wild</h3>
        <div className="htw-days">{days.map(([d, n]) => (
          <div key={d} title={`${d}: ${n} calls`}><span style={{ height: `${Math.max(4, (n / dmax) * 100)}%` }} /><small>{new Date(d + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short' })}</small><em>{n}</em></div>
        ))}</div>
      </>}
      {c.ebird && <p className="hint"><a href={c.ebird} target="_blank" rel="noreferrer">This bird on eBird ↗</a></p>}
    </section>
  )
}

export function KindSheet({ settings, name, onClose }: { settings: Settings; name: string; onClose: () => void }) {
  const [k, setK] = useState<KindPage | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { getKind(settings, name).then(setK).catch((e: Error) => setErr(e.message)) }, [settings, name])
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [onClose])
  const hmax = Math.max(1, ...(k?.hourly ?? [0]))
  const mmax = Math.max(1, ...(k?.months ?? []).map((m) => m.calls))
  return (
    <div className="scrim" onClick={onClose}>
      <article className="sheet kind-sheet" onClick={(e) => e.stopPropagation()} aria-label={name}>
        <button className="kind-x" aria-label="Close" onClick={onClose}>×</button>
        {err && <p className="err">{err}</p>}
        {!k && !err && <p className="hint">Opening {name}…</p>}
        {k && <>
          <header className="kind-head">
            <SpeciesPic src={k.photo} credit={k.photo_credit} className="kind-pic" />
            <div>
              <p className="eyebrow">{k.group === 'Aves' ? 'Bird' : k.group ?? 'Wild life'}{k.traits.family ? ` · ${k.traits.family}` : ''}</p>
              <h2 className="serif">{k.what}</h2>
              {k.scientific && <p className="sci">{k.scientific}</p>}
              {k.job && <p className="kind-job"><span className="job-tag"><i style={{ background: `var(--job-${k.job.job})` }} />{k.job.label}</span> {k.job.text}</p>}
            </div>
          </header>
          <div className="kind-facts">
            <div><b>{k.days_heard || k.seen_times}</b><span>{k.days_heard ? 'days heard' : 'times seen'}</span></div>
            {k.calls > 0 && <div><b>{k.calls.toLocaleString('en-IN')}</b><span>calls</span></div>}
            <div><b>{nice(k.first)}</b><span>first recorded</span></div>
            <div><b>{nice(k.last)}</b><span>last recorded</span></div>
            {k.peak_hour != null && <div><b>{hr(k.peak_hour)}</b><span>busiest hour</span></div>}
          </div>
          {(k.traits.eats || k.traits.habitat || k.traits.movement_text) && (
            <ul className="kind-traits">
              {k.traits.eats && <li><b>Eats</b> {k.traits.eats}</li>}
              {k.traits.habitat && <li><b>Lives in</b> {k.traits.habitat}</li>}
              {k.traits.movement_text && <li><b>Moves</b> {k.traits.movement_text}</li>}
              {k.traits.crop_note && <li><b>Why it matters</b> {k.traits.crop_note}</li>}
            </ul>
          )}
          {k.calls > 0 && <>
            <h3>When it calls, through the day</h3>
            <div className="kind-hours" role="img" aria-label={`Calls by hour, busiest at ${k.peak_hour != null ? hr(k.peak_hour) : '—'}`}>
              {k.hourly.map((n, h) => <span key={h} title={`${hr(h)}: ${n} calls`} className={h < 6 || h >= 19 ? 'night' : ''} style={{ height: `${Math.max(2, (n / hmax) * 100)}%` }} />)}
            </div>
            <div className="kind-hours-axis"><span>midnight</span><span>6 am</span><span>noon</span><span>6 pm</span><span /></div>
            <h3>Through the year</h3>
            <div className="kind-months">
              {k.months.map((m) => (
                <div key={m.month} title={`${m.month}: ${m.calls} calls`}>
                  <span style={{ height: `${Math.max(3, (m.calls / mmax) * 100)}%` }} />
                  <small>{new Date(m.month + '-01T12:00:00').toLocaleDateString(undefined, { month: 'short' })}{m.month.endsWith('-01') ? ` ${m.month.slice(2, 4)}` : ''}</small>
                </div>
              ))}
            </div>
          </>}
          {k.bid && <HtwPart settings={settings} bid={k.bid} />}
          {k.links.some((l) => l.name !== 'Hear The Wild') && (
            <div className="kind-links">
              {k.links.filter((l) => l.name !== 'Hear The Wild').map((l) => <a key={l.url} className="kind-link" href={l.url} target="_blank" rel="noreferrer">{l.text} ↗</a>)}
            </div>
          )}
          <h3>Records</h3>
          <p className="hint">From {k.sources.map((x) => HOW[x] ?? x).join(', ') || 'the farm\'s records'}. {k.seen_times} {k.seen_times === 1 ? 'record' : 'records'} in all.</p>
          <ul className="kind-records">
            {k.sightings.slice(0, 30).map((x) => (
              <li key={x.uid}>
                <span className="when">{nice(x.day)}</span>
                <span className={`tag how-${x.how === 'heard' ? 'heard' : 'seen'}`}>{x.how === 'heard' ? 'Heard' : 'Seen'}</span>
                <span>{HOW[x.source] ?? x.source}{x.detections ? ` · ${x.detections} calls` : ''}{x.quality ? ` · ${x.quality.replace('_', ' ')}` : ''}{x.observer ? ` · ${x.observer}` : ''}</span>
                {x.url && <a href={x.url} target="_blank" rel="noreferrer">open</a>}
              </li>
            ))}
          </ul>
        </>}
      </article>
    </div>
  )
}
