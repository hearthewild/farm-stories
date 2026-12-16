// The land over time: Sentinel-2 pictures of the farm and its surroundings since 2016, kept on this computer, played as a
// slideshow with the farm's outline on top, and how green the farm is next to the land around it.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { getSatellite, satelliteImage, updateSatellite, type Satellite, type SatScene, type Settings } from './farm'
import { DroneFlights } from './map/DroneFlights'

type Show = 'dry' | 'after_rains' | 'monthly' | 'all'
const SHOWS: [Show, string][] = [['dry', 'Dry season'], ['after_rains', 'After the rains'], ['monthly', 'Every month'], ['all', 'All']]
const SPEEDS = [2000, 1200, 600]
const nice = (d: string) => new Date(d + 'T00:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

function pick(scenes: SatScene[], show: Show): SatScene[] {
  if (show === 'all') return scenes
  if (show === 'monthly') return scenes.filter((s) => s.monthly)
  return scenes.filter((s) => s.season === show && !s.monthly)
}

export function LandOverTime({ settings, live }: { settings: Settings; live: boolean }) {
  const [sat, setSat] = useState<Satellite | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [show, setShow] = useState<Show>('dry')
  const [layer, setLayer] = useState<'picture' | 'greenness'>('picture')
  const [i, setI] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [urls, setUrls] = useState<Record<string, string>>({})
  const [lost, setLost] = useState<Record<string, boolean>>({})
  const [starting, setStarting] = useState(false)
  const [zoom, setZoom] = useState<0 | 1 | 2>(1)

  const load = useCallback(() => {
    if (!live) return
    getSatellite(settings).then((s) => { setSat(s); setErr(null) }).catch((e) => setErr(String(e.message ?? e)))
  }, [settings, live])
  useEffect(load, [load])
  // While pictures are being fetched, look again every few seconds.
  useEffect(() => {
    if (!sat?.state.busy) return
    const t = setInterval(load, 4000)
    return () => clearInterval(t)
  }, [sat?.state.busy, load])

  const scenes = useMemo(() => pick(sat?.scenes ?? [], show), [sat, show])
  useEffect(() => { setI((n) => Math.min(n, Math.max(0, scenes.length - 1))) }, [scenes.length])
  // If a season has nothing yet, fall back to everything.
  useEffect(() => { if (sat && sat.scenes.length && !pick(sat.scenes, show).length) setShow('all') }, [sat, show])

  // Load every picture of the set up front, so the slideshow does not stutter.
  useEffect(() => {
    let on = true
    for (const s of scenes) {
      const name = s[layer]
      if (urls[name]) continue
      satelliteImage(settings, name).then((u) => on && setUrls((m) => ({ ...m, [name]: u }))).catch(() => on && setLost((m) => ({ ...m, [name]: true })))
    }
    return () => { on = false }
  }, [scenes, layer, settings]) // eslint-disable-line react-hooks/exhaustive-deps

  const timer = useRef<number | null>(null)
  useEffect(() => {
    if (!playing || scenes.length < 2) return
    timer.current = window.setTimeout(() => setI((n) => (n + 1) % scenes.length), SPEEDS[speed])
    return () => { if (timer.current) clearTimeout(timer.current) }
  }, [playing, i, speed, scenes.length])

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === 'INPUT') return
      if (e.key === 'ArrowRight') setI((n) => Math.min(scenes.length - 1, n + 1))
      else if (e.key === 'ArrowLeft') setI((n) => Math.max(0, n - 1))
      else if (e.key === ' ') { e.preventDefault(); setPlaying((p) => !p) }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [scenes.length])

  const start = async () => {
    setStarting(true)
    try { await updateSatellite(settings); load() } catch (e) { setErr(String((e as Error).message ?? e)) } finally { setStarting(false) }
  }

  if (!live) return <div className="land"><p className="hint">Connect to the farm first.</p></div>
  const cur = scenes[i]
  const st = sat?.state
  const w = sat?.window?.w ?? 1, h = sat?.window?.h ?? 1
  // What part of the picture to show: close round the farm, the farm and its neighbours, or the whole 2.4 km window.
  const view = (() => {
    const pts = (sat?.outline ?? []).flat()
    if (!pts.length || zoom === 2) return { x: 0, y: 0, vw: w, vh: h }
    const pad = zoom === 0 ? 12 : 40                       // pixels of 10 m
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2, cy = (Math.min(...ys) + Math.max(...ys)) / 2
    const side = Math.min(Math.max(w, h), Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) + 2 * pad)
    const vw = Math.min(w, side * 1.25), vh = Math.min(h, side)
    return { x: Math.max(0, Math.min(w - vw, cx - vw / 2)), y: Math.max(0, Math.min(h - vh, cy - vh / 2)), vw, vh }
  })()

  return (
    <div className="land">
      <DroneFlights settings={settings} live={live} />
      <div className="land-head">
        <div>
          <p className="hint">The farm and the land around it from the Sentinel-2 satellites, since 2016. Each dot of colour is 10 m: you see fields, groves and how green the land is, not single trees.</p>
        </div>
        {sat && sat.scenes.length > 0 && (
          <button className="btn-quiet" onClick={start} disabled={st?.busy || starting} aria-busy={st?.busy || starting}>Check for new pictures</button>
        )}
      </div>
      {err && <p className="banner warn">{err}</p>}
      {st?.problem && <p className="banner warn">The last check stopped: {st.problem}</p>}
      {st?.busy && <p className="land-busy"><span className="spin" /> {st.step ?? 'Working'}… {sat?.scenes.length ? `${sat.scenes.length} pictures kept so far.` : ''} You can leave this page; it carries on.</p>}

      {sat && sat.scenes.length === 0 && !st?.busy && (
        <section className="fcard land-empty">
          <h3 className="serif">See how your land has changed</h3>
          <p>The farm will look up every clear Sentinel-2 picture of your land since 2016 and keep the clearest one from each dry season (January to March) and each season after the rains (October to December), plus one a month from last year onwards. They are saved on this computer, in the farm's media folder, so you can play them back even without internet or if the service ever stops.</p>
          <p className="hint">The first time reads about 50 pictures, 5 MB each, and takes 20 to 40 minutes. After that it checks once a week by itself.</p>
          <button className="primary" onClick={start} disabled={starting} aria-busy={starting}>Fetch the pictures</button>
        </section>
      )}

      {sat && sat.scenes.length > 0 && (
        <>
          <div className="land-bar">
            <div className="seg" role="radiogroup" aria-label="Which pictures">
              {SHOWS.map(([k, label]) => {
                const n = pick(sat.scenes, k).length
                return <button key={k} role="radio" aria-checked={show === k} className={show === k ? 'on' : ''} disabled={!n}
                  onClick={() => { setShow(k); setI(0) }}>{label} <span className="land-n">{n}</span></button>
              })}
            </div>
            <div className="seg" role="radiogroup" aria-label="How close">
              {(['Close', 'Nearby', 'Wide'] as const).map((label, k) => (
                <button key={label} role="radio" aria-checked={zoom === k} className={zoom === k ? 'on' : ''} onClick={() => setZoom(k as 0 | 1 | 2)}>{label}</button>))}
            </div>
            <div className="seg" role="radiogroup" aria-label="Picture">
              <button role="radio" aria-checked={layer === 'picture'} className={layer === 'picture' ? 'on' : ''} onClick={() => setLayer('picture')}>True colour</button>
              <button role="radio" aria-checked={layer === 'greenness'} className={layer === 'greenness' ? 'on' : ''} onClick={() => setLayer('greenness')}>Greenness</button>
            </div>
          </div>

          <div className="land-stage">
            <div className="land-view" style={{ aspectRatio: `${view.vw} / ${view.vh}` }}>
              {!(cur && urls[cur[layer]]) && <div className="land-wait">{cur && lost[cur[layer]] ? 'This picture could not be loaded.' : <span className="spin" />}</div>}
              <svg viewBox={`${view.x} ${view.y} ${view.vw} ${view.vh}`} preserveAspectRatio="none" role="img" aria-label={cur ? `The farm on ${nice(cur.date)}` : ''}>
                {cur && urls[cur[layer]] && <image href={urls[cur[layer]]} x={0} y={0} width={w} height={h} preserveAspectRatio="none" />}
                {sat.outline.map((r, k) => <polygon key={k} points={r.map(([x, y]) => `${x},${y}`).join(' ')} />)}
              </svg>
              {cur && <div className="land-date"><b>{nice(cur.date)}</b><span>{cur.monthly ? 'monthly picture' : sat.seasons[cur.season ?? ''] ?? ''}</span></div>}
              {layer === 'greenness' && <div className="land-key"><span>bare</span><i /><span>green</span></div>}
            </div>
            <aside className="land-side">
              {cur && (
                <>
                  <div className="land-stat"><span className="hint">Green cover on the farm</span><b>{cur.green ?? '–'}%</b></div>
                  <div className="land-stat"><span className="hint">The land around it (1.2 km)</span><b>{cur.green_around ?? '–'}%</b></div>
                  <div className="land-stat"><span className="hint">Greenness (NDVI)</span><b>{cur.ndvi?.toFixed(2) ?? '–'}</b><span className="hint"> around: {cur.ndvi_around?.toFixed(2) ?? '–'}</span></div>
                  <p className="hint">Cloud over the whole scene: {cur.cloud}%. The farm itself was clear.</p>
                </>
              )}
            </aside>
          </div>

          <div className="land-controls">
            <button onClick={() => setI((n) => Math.max(0, n - 1))} disabled={i === 0} aria-label="Earlier picture">◀</button>
            <button className="primary land-play" onClick={() => { if (i === scenes.length - 1) setI(0); setPlaying((p) => !p) }}
              disabled={scenes.length < 2}>{playing ? 'Pause' : 'Play'}</button>
            <button onClick={() => setI((n) => Math.min(scenes.length - 1, n + 1))} disabled={i >= scenes.length - 1} aria-label="Later picture">▶</button>
            <input type="range" min={0} max={Math.max(0, scenes.length - 1)} value={i} onChange={(e) => { setPlaying(false); setI(+e.target.value) }}
              aria-label="Picture date" />
            <button className="btn-quiet" onClick={() => setSpeed((s) => (s + 1) % SPEEDS.length)} title="Slideshow speed">{['Slow', 'Normal', 'Fast'][speed]}</button>
          </div>
          <div className="land-ticks">{scenes.map((s, k) => (
            <button key={s.key} className={k === i ? 'on' : ''} onClick={() => { setPlaying(false); setI(k) }} title={nice(s.date)}>{s.monthly ? s.date.slice(2, 7) : s.date.slice(0, 4)}</button>
          ))}</div>

          <Trend scenes={scenes} at={i} onPick={(k) => { setPlaying(false); setI(k) }} />
          {sat.findings.length > 0 && (
            <section className="fcard land-find">
              <h3 className="serif">What changed</h3>
              {sat.findings.map((f) => <p key={f.season}>{f.text}</p>)}
            </section>
          )}
          <p className="hint land-foot">
            {sat.scenes.length} pictures kept on this computer (farm media folder › satellite), never replaced or removed. New ones are looked for every week while the farm is open
            {sat.checked ? `; last checked ${new Date(sat.checked).toLocaleDateString()}` : ''}. {sat.attribution}.
          </p>
        </>
      )}
    </div>
  )
}

/** Green cover on the farm and around it, one dot per picture shown. */
function Trend({ scenes, at, onPick }: { scenes: SatScene[]; at: number; onPick: (k: number) => void }) {
  const pts = scenes.filter((s) => s.green != null)
  if (pts.length < 2) return null
  const W = 720, H = 170, L = 36, B = 22
  const t0 = +new Date(pts[0].date), t1 = +new Date(pts[pts.length - 1].date)
  const x = (d: string) => L + ((+new Date(d) - t0) / Math.max(1, t1 - t0)) * (W - L - 12)
  const y = (v: number) => 8 + (1 - v / 100) * (H - B - 8)
  const line = (k: 'green' | 'green_around') => pts.map((s, n) => `${n ? 'L' : 'M'}${x(s.date).toFixed(1)},${y(s[k] ?? 0).toFixed(1)}`).join('')
  const years = [...new Set(pts.map((s) => s.date.slice(0, 4)))]
  return (
    <section className="fcard land-trend">
      <h3 className="serif">Green cover <span className="land-lg"><i className="lg-farm" />your farm <i className="lg-around" />the land around it</span></h3>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Green cover on the farm and around it over the years">
        {[0, 50, 100].map((v) => <g key={v}><line x1={L} x2={W - 12} y1={y(v)} y2={y(v)} className="lt-grid" /><text x={L - 6} y={y(v) + 4} textAnchor="end">{v}%</text></g>)}
        {years.map((yr) => <text key={yr} x={x(yr + '-01-01') < L ? L : x(yr + '-01-01')} y={H - 4} textAnchor="middle">{yr}</text>)}
        <path d={line('green_around')} className="lt-around" />
        <path d={line('green')} className="lt-farm" />
        {pts.map((s) => {
          const k = scenes.indexOf(s)
          return <circle key={s.key} cx={x(s.date)} cy={y(s.green ?? 0)} r={k === at ? 6 : 3.5} className={k === at ? 'lt-dot on' : 'lt-dot'}
            onClick={() => onPick(k)}><title>{nice(s.date)}: {s.green}% green (around: {s.green_around}%)</title></circle>
        })}
      </svg>
    </section>
  )
}
