import { ask } from './lib/ask'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { forgetStory, getStory, mediaUrl, pickStory, writeStory, type Settings } from './farm'
import { useCountUp } from './lib/money'
import { SpeciesPic } from './SpeciesPic'
import type { FarmStory, StoryYear } from './types'

/** The farm's story, told mostly in pictures: each chapter's own farm photos, the faces of the wild kinds first
 *  recorded then, its numbers as icons that count up, and only a little text (the rest one tap away). Every version
 *  written is kept, so writing it again never loses one, and an earlier one comes back without being written again. */

type Use = 'claude' | 'local' | 'plain'
const USES: [Use, string][] = [['claude', 'Claude'], ['local', 'This computer'], ['plain', 'Just the facts']]
const WORK_ICON: Record<string, string> = { mulched: '🍂', pruned: '✂️', watered: '💧', 'inputs applied': '🧴', harvested: '🧺', 'pests seen': '🐛', 'disease seen': '🍄', 'plants lost': '🥀', measured: '📏', planted: '🌱' }

function printPage() {
  const t = (window as unknown as { __TAURI_INTERNALS__?: { invoke: (cmd: string) => Promise<unknown> } }).__TAURI_INTERNALS__
  if (t) t.invoke('print_page').catch(() => window.print())
  else window.print()
}

function span(years: string): number[] {
  const m = years.match(/(\d{4})(?:\s*[–-]\s*(\d{4}))?/)
  if (!m) return []
  const a = +m[1], b = m[2] ? +m[2] : a
  return Array.from({ length: Math.max(0, b - a) + 1 }, (_, i) => a + i)
}

/** True once the element has scrolled into view (then stays true). */
function useSeen<T extends Element>(): [React.RefObject<T | null>, boolean] {
  const ref = useRef<T>(null)
  const [seen, setSeen] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el || seen) return
    if (!('IntersectionObserver' in window)) { setSeen(true); return }
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { setSeen(true); io.disconnect() } }, { threshold: 0.15 })
    io.observe(el)
    return () => io.disconnect()
  }, [seen])
  return [ref, seen]
}

function Count({ n, on }: { n: number; on: boolean }) {
  const v = useCountUp(on ? n : 0, 1200)
  const reduced = typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  return <>{Math.round(reduced ? n : v).toLocaleString('en-IN')}</>
}

function Photo({ settings, path, className, alt = '' }: { settings: Settings; path: string; className?: string; alt?: string }) {
  const [src, setSrc] = useState('')
  useEffect(() => { let on = true; mediaUrl(settings, path, true).then((u) => on && setSrc(u)).catch(() => {}); return () => { on = false } }, [settings, path])
  return <div className={`sv-photo ${className ?? ''} ${src ? 'ready' : ''}`}>{src && <img src={src} alt={alt} loading="lazy" />}</div>
}

function Chip({ icon, n, label, on }: { icon: string; n: number; label: string; on: boolean }) {
  if (!n) return null
  return <span className="sv-chip"><i aria-hidden>{icon}</i><b><Count n={n} on={on} /></b> {label}</span>
}

function Chapter({ c, ys, settings, i }: { c: { years: string; heading: string; text: string }; ys: StoryYear[]; settings: Settings; i: number }) {
  const [ref, on] = useSeen<HTMLLIElement>()
  const [more, setMore] = useState(false)
  const sum = (f: (y: StoryYear) => number) => ys.reduce((n, y) => n + (f(y) || 0), 0)
  const photos = ys.flatMap((y) => y.photos ?? []).slice(0, 5)
  const faces = ys.flatMap((y) => y.faces ?? []).slice(0, 8)
  const work: Record<string, number> = {}
  for (const y of ys) for (const [k, v] of Object.entries(y.work ?? {})) work[k] = (work[k] ?? 0) + v
  const kinds = [...new Set(ys.flatMap((y) => y.planted_kinds ?? []))].slice(0, 5)
  const paras = c.text.split(/\n+/).filter(Boolean)
  const lead = paras[0] ?? ''
  const short = lead.length > 260 ? lead.slice(0, lead.lastIndexOf(' ', 240)) + '…' : lead
  const rain = Math.max(0, ...ys.map((y) => y.rain_mm ?? 0))
  return (
    <li ref={ref} className={`sv-ch ${on ? 'in' : ''} ${i % 2 ? 'flip' : ''} ${photos.length ? '' : 'no-photos'}`}>
      <div className="sv-yr" aria-hidden><span>{c.years}</span></div>
      {photos.length > 0 && (
        <div className={`sv-mosaic n${Math.min(photos.length, 5)}`}>
          {photos.map((p, k) => <Photo key={p.path} settings={settings} path={p.path} className={`m${k}`} alt={p.caption ?? ''} />)}
          {ys.reduce((n, y) => n + (y.photo_count ?? 0), 0) > photos.length && (
            <span className="sv-more-photos">📷 {ys.reduce((n, y) => n + (y.photo_count ?? 0), 0)} photos that year</span>
          )}
        </div>
      )}
      <div className="sv-text">
        <p className="eyebrow">{c.years}</p>
        <h2 className="serif">{c.heading}</h2>
        <div className="sv-chips">
          <Chip icon="🌱" n={sum((y) => y.planted)} label="planted" on={on} />
          <Chip icon="🌳" n={sum((y) => y.still_growing)} label="still growing" on={on} />
          <Chip icon="🦋" n={sum((y) => y.first_recorded_count)} label="new wild kinds" on={on} />
          <Chip icon="🐦" n={Math.max(0, ...ys.map((y) => y.birds_heard_kinds))} label="birds heard" on={on} />
          <Chip icon="🌧️" n={rain} label="mm of rain" on={on} />
        </div>
        {kinds.length > 0 && <p className="sv-kinds">{kinds.map((k) => <span key={k}>🌿 {k}</span>)}</p>}
        {faces.length > 0 && (
          <ul className="sv-faces" aria-label="First recorded">
            {faces.map((f, k) => (
              <li key={f.what} style={{ transitionDelay: `${0.25 + k * 0.07}s` }} title={f.credit ?? ''}>
                <SpeciesPic src={f.photo} credit={f.credit} /><small>{f.what}</small>
              </li>
            ))}
          </ul>
        )}
        {Object.keys(work).length > 0 && (
          <p className="sv-work">{Object.entries(work).sort((a, b) => b[1] - a[1]).slice(0, 5).map(([k, v]) => <span key={k}>{WORK_ICON[k] ?? '•'} {k} {v}</span>)}</p>
        )}
        <div className="sv-words">
          {more ? paras.map((p, j) => <p key={j}>{p}</p>) : <p>{short}</p>}
          {(paras.length > 1 || short !== lead) && <button className="link" onClick={() => setMore(!more)}>{more ? 'Less' : 'Read the whole chapter'}</button>}
        </div>
      </div>
    </li>
  )
}

function Hero({ d, settings, children }: { d: FarmStory; settings: Settings; children: ReactNode }) {
  // One photo from each year, newest first, for the opening picture wall.
  const picks = [...d.facts.years].reverse().map((y) => y.photos?.[Math.floor((y.photos.length - 1) / 2)]).filter(Boolean).slice(0, 5) as { path: string }[]
  return (
    <header className={`sv-hero n${picks.length}`}>
      <div className="sv-wall">{picks.map((p, k) => <Photo key={p.path} settings={settings} path={p.path} className={`w${k}`} />)}</div>
      <div className="sv-hero-text">{children}</div>
    </header>
  )
}

function NowStrip({ d }: { d: FarmStory }) {
  const [ref, on] = useSeen<HTMLDivElement>()
  const n = d.facts.now
  const years = d.facts.years.length
  return (
    <div ref={ref} className={`sv-now ${on ? 'in' : ''}`}>
      <div><i>🌳</i><b><Count n={n.living_plants} on={on} /></b><span>plants growing now</span></div>
      <div><i>🌿</i><b><Count n={n.kinds} on={on} /></b><span>kinds of plant</span></div>
      <div><i>🐦</i><b><Count n={n.bird_kinds_heard_last_90_days} on={on} /></b><span>birds heard, last 90 days</span></div>
      <div><i>📖</i><b><Count n={years} on={on} /></b><span>years of records</span></div>
    </div>
  )
}

export function StoryPage({ settings, live }: { settings: Settings; live: boolean }) {
  const [d, setD] = useState<FarmStory | null>(null)
  const [use, setUse] = useState<Use>('claude')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => { if (live) getStory(settings).then(setD).catch((e: Error) => setErr(e.message)) }, [settings, live])
  const run = async (p: Promise<FarmStory>) => {
    setBusy(true); setErr('')
    try { setD(await p) } catch (e) { setErr((e as Error).message) }
    setBusy(false)
  }
  const write = async () => {
    if (use === 'claude' && !(await ask('Claude writes a new version using your API credits. The story you have now is kept: you can switch back to it any time, free.', 'Use Claude'))) return
    run(writeStory(settings, use))
  }
  if (!live) return <div className="page"><p className="hint">The story needs the farm file open on this computer.</p></div>
  if (!d && !busy) return <div className="page"><p className={err ? 'err' : 'hint'}>{err || 'Opening the story…'}</p></div>
  const s = d?.story?.story
  const byYear = new Map((d?.facts.years ?? []).map((y) => [y.year, y]))
  const day = (at: string) => new Date(at).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
  const who = (by?: string | null) => by === 'plain' ? 'facts only' : by?.startsWith('local:') ? 'computer model' : by === 'test' ? 'test' : 'Claude'
  const versions = d?.versions ?? []
  return (
    <div className="page story sv">
      <div className="st-bar no-print">
        {versions.length > 0 && (
          <label className="sv-ver">Version
            <select value={d?.story?.at ?? ''} disabled={busy} onChange={(e) => run(pickStory(settings, e.target.value))}>
              {[...versions].reverse().map((v, k) => <option key={v.at} value={v.at}>{day(v.at)} · {who(v.by)}{k === 0 ? ' · newest' : ''}</option>)}
            </select>
          </label>
        )}
        <div className="seg" role="radiogroup" aria-label="Who writes it">
          {USES.map(([k, l]) => <button key={k} role="radio" aria-checked={use === k} className={use === k ? 'on' : ''} onClick={() => setUse(k)}>{l}</button>)}
        </div>
        <button className="solid" disabled={busy} onClick={write}>{busy ? 'Writing…' : s ? 'Write a new version' : 'Write the story'}</button>
        {s && <button className="ghost" onClick={printPage}>Print</button>}
        {s && versions.length > 1 && <button className="ghost" disabled={busy} onClick={async () => { if (await ask('Delete this version? The others stay.')) run(forgetStory(settings, d!.story!.at)) }}>Delete this version</button>}
        {err && <p className="err">{err}</p>}
      </div>
      {!s && !busy && (
        <section className="st-empty fcard">
          <h1 className="hand">Every farm has a story.</h1>
          <p className="lede">Told from the farm's own records and photos: what was planted and still grows, the wild life first seen and heard, the work and the weather. People's names, the farm's name and threatened species stay out.</p>
        </section>
      )}
      {busy && !s && <p className="hint">Reading the records and writing… this takes about a minute.</p>}
      {s && d && (
        <article className={`sv-book ${busy ? 'busy' : ''}`}>
          <Hero d={d} settings={settings}>
            <p className="eyebrow">The farm's story</p>
            <h1 className="hand">{s.title}</h1>
            <p className="sv-open">{s.opening}</p>
          </Hero>
          <NowStrip d={d} />
          <ol className="sv-chapters">
            {s.chapters.map((c, i) => <Chapter key={i} i={i} c={c} settings={settings}
              ys={span(c.years).map((y) => byYear.get(y)).filter((y): y is StoryYear => !!y)} />)}
          </ol>
          <section className="sv-ahead">
            <div className="sv-ahead-icon" aria-hidden>🧭</div>
            <div><p className="eyebrow">Where the farm is heading</p>{s.ahead.split(/\n+/).map((p, j) => <p key={j}>{p}</p>)}</div>
          </section>
          <p className="st-credit">Written by {who(d.story?.by)} on {day(d.story!.at)}, from the farm's records only.</p>
        </article>
      )}
    </div>
  )
}
