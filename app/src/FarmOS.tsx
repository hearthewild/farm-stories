// Settings › Bring in from farmOS: a farm kept in farmOS 3 (hosted or your own) read once into this farm. The engine
// does the work in the background, on the computer or server where the farm lives; this card starts it and shows how
// it is going. The password goes to the engine once, to sign in to farmOS; it is not kept anywhere.
import { useCallback, useEffect, useState } from 'react'
import { getFarmOS, startFarmOS, type FarmOSStatus, type Settings } from './farm'
import { niceDay } from './Register'

export function FarmOSBox({ settings }: { settings: Settings }) {
  const [st, setSt] = useState<FarmOSStatus | null>(null)
  const [url, setUrl] = useState('')
  const [user, setUser] = useState('')
  const [pw, setPw] = useState('')
  const [msg, setMsg] = useState('')
  const [lost, setLost] = useState(false)            // a check while it runs didn't get through: keep trying
  const [starting, setStarting] = useState(false)    // the start was pressed and hasn't been answered yet
  const [tick, setTick] = useState(0)
  const load = useCallback(() => getFarmOS(settings).then((s) => {
    setSt(s); setMsg(''); setLost(false)
    setUrl((u) => u || s.previous.url)
    setUser((u) => u || s.previous.user)
  }).catch((e: Error) => { setLost(true); setMsg(e.message) }).finally(() => setTick((n) => n + 1)), [settings])
  useEffect(() => { void load() }, [load])
  useEffect(() => {                                 // while it runs, look again every two seconds, even after a miss
    if (st?.state !== 'running') return
    const t = window.setTimeout(() => void load(), 2000)
    return () => window.clearTimeout(t)
  }, [st, tick, load])
  const running = st?.state === 'running'
  const busy = running || starting
  const newTotal = st?.report?.new_plants_total ?? st?.report?.new_plants.length ?? 0
  const differTotal = st?.report?.date_differs_total ?? st?.report?.date_differs.length ?? 0
  const start = async () => {
    if (busy) return
    setMsg(''); setStarting(true)
    try { setSt(await startFarmOS(settings, url.trim(), user.trim(), pw)); setPw('') } catch (e) { setMsg((e as Error).message) }
    finally { setStarting(false) }
  }
  return (
    <div className="farmos">
      <p className="hint">Kept your farm in <a href="https://farmos.org" target="_blank" rel="noreferrer">farmOS</a>? Bring its
        history here: plants and fields, plantings, harvests, feeding, work, observations, equipment, photos and documents.
        Nothing changes in farmOS. Your password is used once to sign in, and is not saved.</p>
      {st && !st.time_zone_set && !running && <p className="farmos-warn">Your farm has no time zone yet, so India's clock is
        used. Set it in <b>Location</b> (above) first, so farmOS's times land on the right days.</p>}
      <div className="set-grid three">
        <label>farmOS address<input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://myfarm.farmos.net"
          disabled={busy} spellCheck={false} autoCapitalize="off" /></label>
        <label>Username<input value={user} onChange={(e) => setUser(e.target.value)} disabled={busy}
          spellCheck={false} autoCapitalize="off" autoComplete="off" /></label>
        <label>Password<input type="password" value={pw} onChange={(e) => setPw(e.target.value)} disabled={busy}
          autoComplete="off" onKeyDown={(e) => { if (e.key === 'Enter' && url && user && pw) void start() }} /></label>
      </div>
      <div className="row">
        <button type="button" className="primary" disabled={busy || !url.trim() || !user.trim() || !pw} onClick={() => void start()}>
          {busy ? 'Bringing it in…' : st?.state === 'done' ? 'Bring in what is new' : 'Bring in my farmOS history'}</button>
        {!busy && (!url.trim() || !user.trim() || !pw) && <span className="hint">Fill in all three to start.</span>}
      </div>
      {running && <p className="farmos-step" role="status"><span className="farmos-spin" aria-hidden="true" />{st?.step || 'Working'}…
        <small>{lost ? "Can't see how it is going just now; trying again…"
          : st?.on_server ? 'Photos can take a few minutes. It runs on your farm\'s server: you can close Settings, or the app.'
            : 'Photos can take a few minutes. You can close Settings, but keep Farm Stories open until it is done.'}</small></p>}
      {st?.state === 'failed' && <p className="err" role="alert">{st.error}</p>}
      {msg && !(lost && running) && <p className="err" role="alert">{msg}</p>}
      {st?.state === 'done' && st.report && <div className="farmos-done" role="status">
        <p className="eyebrow">Brought in{st.finished ? ` · ${new Date(st.finished).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}` : ''}</p>
        {st.report.lines.length ? <ul className="farmos-lines">
          {st.report.lines.map(([n, label]) => <li key={label}><b>{n.toLocaleString()}</b>{label}</li>)}
        </ul> : <p className="hint">Nothing in farmOS to bring in.</p>}
        {newTotal > 0 && <p className="hint">New plants are on the map, marked to check they are still
          there: {st.report.new_plants.slice(0, 8).join(', ')}{newTotal > 8 ? ` and ${(newTotal - 8).toLocaleString()} more` : ''}.</p>}
        {differTotal > 0 && <details className="set-more"><summary>
          {differTotal.toLocaleString()} planting date{differTotal === 1 ? '' : 's'} differ from your map (your map's were kept)</summary>
          <ul>{st.report.date_differs.map((d, i) => <li key={i}>{d.plant || d.kind}: {niceDay(d.map)} on your map, {niceDay(d.farmos)} in farmOS</li>)}
            {differTotal > st.report.date_differs.length && <li>and {(differTotal - st.report.date_differs.length).toLocaleString()} more</li>}</ul>
        </details>}
        <p className="hint">Run it again any time: only what is new in farmOS is added.</p>
      </div>}
      <details className="set-more"><summary>What comes in, and where</summary>
        <ul className="hint">
          <li>A <b>seeding</b> or <b>transplanting</b> of a plant is its planting, with date, place and spot. A plant of the same kind
            already on your map, within 12 m, gets the farmOS history instead of a copy.</li>
          <li>A plant's kind is its farmOS plant type ("Tomato"); a type that only says its form ("Tree") leaves the kind to its name.</li>
          <li><b>Harvests</b> become harvest lots (in kg) on their plant; <b>inputs</b> are feeding; <b>maintenance</b>,
            <b> observations</b> and <b>lab tests</b> keep their meaning; an <b>activity</b> is work, or pruning, weeding,
            mulching or watering when its name says so.</li>
          <li>Logs <b>not done yet</b> become to-dos. Fields, beds and buildings become areas; the land of type "property" is the
            whole farm, and its papers stay private. Equipment goes in the machines list.</li>
          <li>Times land on your farm's days in its own time zone (Location, above).</li>
        </ul>
      </details>
      <details className="set-more"><summary>farmOS says apps can't sign in?</summary>
        <p className="hint">A farmOS administrator turns on the modules <b>Default API Consumer</b> and
          <b> OAuth2 password grant</b> (Administration › Extend), then try again. If someone hosts your farmOS for you,
          ask them to.</p>
      </details>
    </div>
  )
}
