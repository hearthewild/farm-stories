// Switches: the farm's valves, motors and lights, switched through Home Assistant (docs/studies/DEVICE-CONTROL.md).
// The farm's engine talks to Home Assistant; this page asks the engine. What a switch shows is what Home Assistant
// reports, not what was asked. Valves and motors are only ever switched on for a number of minutes.
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  controlWatering, getControls, setFills, haEntities, linkControl, saveControlSettings, saveSchedule, switchControl,
  type ControlDevice, type Controls, type HaEntity, type Settings, type Watering,
} from './farm'

const ICON: Record<string, string> = { valve: '🚰', borewell: '⚙️', switch: '💡', sensor: '📟', tank: '🛢️', equipment: '🔧', gate: '🚪' }
const KIND: Record<string, string> = { valve: 'Valve', borewell: 'Motor', switch: 'Light or switch', sensor: 'Sensor', tank: 'Tank', equipment: 'Equipment', gate: 'Gate' }
const MINUTES = [15, 30, 60]
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const left = (until: string, now: number) => {
  const s = Math.max(0, Math.round((new Date(until).getTime() - now) / 1000))
  return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60 ? `${s % 60} s ` : ''}left` : `${s} s left`
}

const STYLE = `
.switches { max-width: 980px; }
.sw-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(270px, 1fr)); gap: 12px; margin: 12px 0 22px; }
.sw-card { background: var(--card); border: 1px solid var(--line); border-radius: var(--radius); padding: 14px; display: flex; flex-direction: column; gap: 10px; }
.sw-card.on { border-color: var(--brand); box-shadow: 0 0 0 1px var(--brand) inset; }
.sw-top { display: flex; gap: 10px; align-items: center; }
.sw-ic { font-size: 1.7rem; width: 44px; height: 44px; display: grid; place-items: center; border-radius: 12px; background: var(--brand-wash); }
.sw-card.on .sw-ic { animation: sw-pulse 2s ease-in-out infinite; }
@keyframes sw-pulse { 50% { transform: scale(1.06); } }
@media (prefers-reduced-motion: reduce) { .sw-card.on .sw-ic { animation: none; } }
.sw-top b { display: block; }
.sw-top small { color: var(--muted); }
.sw-state { margin-left: auto; font-size: .8rem; padding: 3px 10px; border-radius: 99px; background: var(--paper); color: var(--muted); white-space: nowrap; }
.sw-state.on { background: var(--brand); color: var(--on-brand); }
.sw-state.none { background: var(--warn-wash); color: var(--warn-ink); }
.sw-btns { display: flex; flex-wrap: wrap; gap: 6px; }
.sw-time { font-size: .85rem; color: var(--muted); }
.sw-log { list-style: none; padding: 0; margin: 0; font-size: .9rem; }
.sw-log li { padding: 5px 0; border-bottom: 1px solid var(--line); display: flex; gap: 10px; }
.sw-log li.bad { color: var(--warn-ink); }
.sw-log time { color: var(--muted); min-width: 110px; }
.sw-plan { width: 100%; border-collapse: collapse; font-size: .92rem; }
.sw-plan td { padding: 7px 6px; border-bottom: 1px solid var(--line); vertical-align: middle; }
.sw-plan td.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.sw-plan small { color: var(--muted); }
.sw-sched { display: flex; flex-wrap: wrap; gap: 8px; align-items: end; }
.sw-set .sw-sched label { display: flex; flex-direction: column; gap: 3px; font-size: .85rem; color: var(--muted); margin: 0; }
.sw-sched input[type=number] { width: 90px; }
.sw-off { opacity: .55; }
.sw-skip { color: var(--warn-ink); }
.sw-notes { list-style: none; padding: 10px 14px; margin: 10px 0; background: var(--warn-wash); color: var(--warn-ink); border-radius: var(--radius); }
.sw-set { background: var(--card); border: 1px solid var(--line); border-radius: var(--radius); padding: 14px; margin: 10px 0; }
.sw-set label { display: block; margin: 8px 0; }
.sw-set input, .sw-set select { width: 100%; max-width: 460px; }
.sw-link { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.sw-link select { max-width: 280px; }
`

function Card({ d, now, busy, act, tanks, fills }: {
  d: ControlDevice; now: number; busy: boolean; act: (on: boolean, minutes?: number) => void
  tanks: { uid: string; name: string }[]; fills: (tank: string | null) => void
}) {
  const known = d.state != null
  const label = !known ? 'No answer' : d.can_switch ? (d.on ? (d.domain === 'valve' ? 'Open' : 'On') : (d.domain === 'valve' ? 'Closed' : 'Off')) : `${d.state}${d.unit ? ' ' + d.unit : ''}`
  return (
    <div className={`sw-card${d.on ? ' on' : ''}`}>
      <div className="sw-top">
        <span className="sw-ic" aria-hidden>{ICON[d.layer] ?? '🔌'}</span>
        <div><b>{d.name}</b><small>{KIND[d.layer] ?? d.layer} · {d.entity}</small></div>
        <span className={`sw-state${d.on ? ' on' : ''}${known ? '' : ' none'}`}>{label}</span>
      </div>
      {d.timer && d.on && (d.timer as { off_at?: string }).off_at && <div className="sw-time">Told to {d.domain === 'valve' ? 'close' : 'switch off'}; it hasn&apos;t said so yet</div>}
      {d.timer && d.on && !(d.timer as { off_at?: string }).off_at && (
        <div className="sw-time">
          {d.timer.until ? left(d.timer.until, now) : 'Stays on until switched off'} · by {d.timer.by}
        </div>
      )}
      {d.can_switch && (
        <div className="sw-btns">
          {d.on
            ? <button className="solid" disabled={busy} onClick={() => act(false)}>{d.domain === 'valve' ? 'Close now' : 'Turn off'}</button>
            : <>
                {!d.timed && <button className="solid" disabled={busy || !known} onClick={() => act(true)}>Turn on</button>}
                {MINUTES.map((m) => (
                  <button key={m} className={d.timed ? 'solid' : 'ghost'} disabled={busy || !known} onClick={() => act(true, m)}>
                    {d.timed ? (d.domain === 'valve' ? 'Open' : 'Run') : 'On'} {m} min
                  </button>
                ))}
              </>}
        </div>
      )}
      {d.layer === 'borewell' && tanks.length > 0 && (
        <label className="sw-time" title="A motor that fills a tank may run with every valve closed, and stops when the tank's level sensor says it is full.">
          Fills{' '}
          <select value={d.fills?.[0] ?? ''} onChange={(e) => fills(e.target.value || null)}>
            <option value="">the pipes (needs a valve open)</option>
            {tanks.map((t) => <option key={t.uid} value={t.uid}>{t.name} (stops when full)</option>)}
          </select>
        </label>
      )}
    </div>
  )
}

export function Switches({ settings }: { settings: Settings }) {
  const [c, setC] = useState<Controls | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState('')
  const [now, setNow] = useState(() => Date.now())
  const [url, setUrl] = useState('')
  const [token, setToken] = useState('')
  const [user, setUser] = useState('')
  const [via, setVia] = useState<'ha' | 'mqtt' | null>(null)
  const [setup, setSetup] = useState(false)
  const [ents, setEnts] = useState<HaEntity[] | null>(null)
  const [noEnts, setNoEnts] = useState(false)
  const [place, setPlace] = useState('')
  const [entity, setEntity] = useState('')
  const [plan, setPlan] = useState<Watering | null>(null)
  const [sch, setSch] = useState({ spot: '', at: '06:00', minutes: '', every_days: '1', skip_rain: true })

  const filled = useRef(false)      // the address boxes are filled once: emptying one to type another must not bring it back
  const load = useCallback(() => getControls(settings).then((x) => { setC(x); if (!filled.current) { filled.current = true; setUrl(x.url); setUser(x.user || '') } }).catch((e: Error) => setErr(e.message)), [settings])
  useEffect(() => {
    load()
    const a = setInterval(load, 5000)          // what Home Assistant reports, every few seconds while the page is open
    const b = setInterval(() => setNow(Date.now()), 1000)
    return () => { clearInterval(a); clearInterval(b) }
  }, [load])
  useEffect(() => {
    if (c?.on) controlWatering(settings).then(setPlan).catch(() => undefined)
  }, [c?.on, settings])
  useEffect(() => {
    if (c?.on && ents == null) haEntities(settings).then((x) => { setEnts(x.entities); setNoEnts(false) }).catch(() => { setEnts([]); setNoEnts(true) })
  }, [c?.on, ents, settings])

  const act = async (d: ControlDevice, on: boolean, minutes?: number) => {
    setBusy(d.uid); setErr('')
    try { await switchControl(settings, d.uid, on, minutes); await load() } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const save = async () => {
    setBusy('settings'); setErr('')
    try { await saveControlSettings(settings, url.trim(), token.trim(), user.trim()); setToken(''); setSetup(false); setEnts(null); await load() }
    catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const link = async (spot: string, ent: string | null) => {
    setBusy('link'); setErr('')
    try { await linkControl(settings, spot, ent); setPlace(''); setEntity(''); await load() } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }

  const addSchedule = async () => {
    setBusy('sched'); setErr('')
    try {
      await saveSchedule(settings, { spot: sch.spot, at: sch.at, minutes: sch.minutes ? Number(sch.minutes) : null, every_days: Number(sch.every_days) || 1, skip_rain: sch.skip_rain })
      setSch((x) => ({ ...x, spot: '', minutes: '' })); await load()
    } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const editSchedule = async (b: Parameters<typeof saveSchedule>[1]) => {
    setErr('')
    try { await saveSchedule(settings, b); await load() } catch (e) { setErr((e as Error).message) }
  }
  const switchable = (c?.devices ?? []).filter((d) => d.can_switch)
  const schedSpot = switchable.find((d) => d.uid === sch.spot)

  const mode = via ?? (url.startsWith('mqtt') ? 'mqtt' : 'ha')
  const showSetup = setup || (c != null && !c.on)
  return (
    <div className="page switches">
      <style>{STYLE}</style>
      <p className="hint">Valves, motors and lights on the farm, switched through Home Assistant or straight through an MQTT broker. Phones switch them too, through the farm. A valve or a motor is only ever switched on for a number of minutes, and a motor won&apos;t start while every valve is closed unless it fills a tank.</p>
      {err && <p className="err" onClick={() => setErr('')}>{err}</p>}
      {c?.error && <p className="err">{c.error}</p>}

      {c && c.devices.length > 0 && (
        <div className="sw-grid">
          {c.devices.map((d) => <Card key={d.uid} d={d} now={now} busy={busy === d.uid} act={(on, m) => act(d, on, m)}
            tanks={c.tanks ?? []} fills={(t) => setFills(settings, d.uid, t).then(load).catch((e: Error) => setErr(e.message))} />)}
        </div>
      )}
      {(c?.notes ?? []).length > 0 && <ul className="sw-notes">{c!.notes!.map((n) => <li key={n}>{n}</li>)}</ul>}
      {c?.on && c.devices.length === 0 && <p className="hint">Nothing is connected yet: pick a place on the map and its Home Assistant switch below.</p>}

      {c?.on && plan && plan.zones.length > 0 && (
        <section className="sw-set">
          <h3>The watering plan, zone by zone</h3>
          {plan.skip
            ? <p className="hint"><b>Skip today:</b> {plan.why}</p>
            : <p className="hint">How long to open each drip zone at the next watering, for the young plants in it{plan.rain_2d_mm != null ? ` (rain in the last two days: ${plan.rain_2d_mm} mm)` : ''}.</p>}
          <table className="sw-plan"><tbody>
            {plan.zones.map((z) => {
              const dev = c.devices.find((d) => d.uid === z.spot)
              return (
                <tr key={z.uid}>
                  <td><b>{z.name}</b><br /><small>{z.valve ?? 'no valve named'} · {z.plants} young plants · every {z.every_days} day{z.every_days === 1 ? '' : 's'}{z.soil_pct != null ? ` · soil ${z.soil_pct} %` : ''}</small>{z.skip && <><br /><small className="sw-skip">Skip: {z.why}</small></>}</td>
                  <td className="n">{z.litres.toLocaleString()} L</td>
                  <td className="n">{z.minutes} min</td>
                  <td className="n">
                    {!z.linked ? <small>valve not connected</small>
                      : dev?.on ? <small>open now</small>
                      : <button className={z.skip ? 'ghost' : 'solid'} disabled={busy === z.spot || !z.minutes} onClick={() => dev && act(dev, true, z.minutes)}>Water now</button>}
                  </td>
                </tr>
              )
            })}
          </tbody></table>
          <p className="hint" style={{ marginTop: 8 }}>{plan.how}</p>
        </section>
      )}

      {c?.on && switchable.length > 0 && (
        <section className="sw-set">
          <h3>Schedules</h3>
          <p className="hint">Started by the farm's computer at the time on its clock, valves before the motor. Not run if the computer was off for more than two hours past the time, and skipped after 10 mm of rain in two days if you tick it. Each start still goes off when its minutes are up.</p>
          {(c.schedules ?? []).length > 0 && (
            <table className="sw-plan"><tbody>
              {(c.schedules ?? []).map((x) => (
                <tr key={x.uid} className={x.on ? '' : 'sw-off'}>
                  <td><b>{x.at}</b> {x.name}</td>
                  <td>{x.minutes ? `${x.minutes} min` : 'as the plan says, for these days'} · {x.every_days === 1 ? 'every day' : `every ${x.every_days} days`}{x.skip_rain ? ' · not after rain' : ''}</td>
                  <td><small>{x.last ? `last ${new Date(x.last + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}` : 'not run yet'}</small></td>
                  <td className="n">
                    <button className="ghost small" onClick={() => editSchedule({ ...x, on: !x.on })}>{x.on ? 'Pause' : 'Resume'}</button>{' '}
                    <button className="ghost small" onClick={() => editSchedule({ uid: x.uid, delete: true })}>Remove</button>
                  </td>
                </tr>
              ))}
            </tbody></table>
          )}
          <div className="sw-sched" style={{ marginTop: 10 }}>
            <label>What<select value={sch.spot} onChange={(e) => setSch({ ...sch, spot: e.target.value })}>
              <option value="">Pick a switch…</option>
              {switchable.map((d) => <option key={d.uid} value={d.uid}>{ICON[d.layer] ?? ''} {d.name}</option>)}
            </select></label>
            <label>At<input type="time" value={sch.at} onChange={(e) => setSch({ ...sch, at: e.target.value })} /></label>
            <label>Minutes<input type="number" min={1} max={240} value={sch.minutes} placeholder={schedSpot?.layer === 'valve' ? 'as planned' : ''} onChange={(e) => setSch({ ...sch, minutes: e.target.value })} /></label>
            <label>Every<select value={sch.every_days} onChange={(e) => setSch({ ...sch, every_days: e.target.value })}>
              {[1, 2, 3, 4, 7].map((n) => <option key={n} value={n}>{n === 1 ? 'day' : `${n} days`}</option>)}
            </select></label>
            <label style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}><input type="checkbox" checked={sch.skip_rain} onChange={(e) => setSch({ ...sch, skip_rain: e.target.checked })} /> not after rain</label>
            <button className="solid" disabled={!sch.spot || busy === 'sched'} onClick={addSchedule}>Add schedule</button>
          </div>
        </section>
      )}

      {c?.on && (
        <section className="sw-set">
          <h3>Connect a place on the map</h3>
          <p className="hint">Valves, borewells, lights and sensors you drew on the map. Add a “Light or switch” on the map for anything else.</p>
          <div className="sw-link">
            <select value={place} onChange={(e) => setPlace(e.target.value)} aria-label="Place on the map">
              <option value="">Place on the map…</option>
              {c.places.map((p) => <option key={p.uid} value={p.uid}>{ICON[p.layer] ?? ''} {p.name} ({KIND[p.layer] ?? p.layer})</option>)}
            </select>
            <select value={entity} onChange={(e) => setEntity(e.target.value)} aria-label="Home Assistant switch">
              <option value="">{ents == null ? 'Reading the switches…' : noEnts ? 'The switches could not be read' : 'Home Assistant switch…'}</option>
              {(ents ?? []).map((x) => <option key={x.entity} value={x.entity}>{x.name} · {x.entity}</option>)}
            </select>
            <button className="solid" disabled={!place || !entity || busy === 'link'} onClick={() => link(place, entity)}>Connect</button>
          </div>
          {c.devices.length > 0 && (
            <div className="sw-link" style={{ marginTop: 10 }}>
              {c.devices.map((d) => <button key={d.uid} className="ghost small" onClick={() => link(d.uid, null)}>Disconnect {d.name}</button>)}
            </div>
          )}
        </section>
      )}

      {c && c.log.length > 0 && (
        <section>
          <h3>What was switched</h3>
          <ul className="sw-log">
            {c.log.map((l, i) => (
              <li key={i} className={l.ok ? '' : 'bad'}>
                <time>{when(l.at)}</time>
                <span>{l.name} {l.what === 'on' ? 'on' : 'off'}{l.words && l.ok ? ` ${l.words}` : ''} · {l.by}{!l.ok && ` · didn't work: ${l.words}`}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {c && (showSetup ? (
        <section className="sw-set">
          <h3>How the farm reaches its switches</h3>
          <div className="sw-btns" style={{ marginBottom: 8 }}>
            <button className={mode === 'ha' ? 'solid' : 'ghost'} onClick={() => { setVia('ha'); if (url.startsWith('mqtt')) setUrl('') }}>Home Assistant</button>
            <button className={mode === 'mqtt' ? 'solid' : 'ghost'} onClick={() => { setVia('mqtt'); if (!url.startsWith('mqtt')) setUrl('') }}>Straight to the boards (MQTT)</button>
          </div>
          {mode === 'ha' ? <>
            <p className="hint">Home Assistant runs on the farm's network (a Raspberry Pi 4 or 5, a mini PC, or this computer). In Home Assistant, open your profile › Security › Long-lived access tokens › Create token, and paste it here. The token is kept encrypted on the farm's computer and never shown again.</p>
            <label>Address<input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="http://homeassistant.local:8123" /></label>
            <label>Token<input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder={c.has_token ? 'Saved (paste a new one to change it)' : 'Paste the long-lived token'} autoComplete="off" /></label>
          </> : <>
            <p className="hint">Relay and sensor boards flashed with ESPHome or Tasmota talk to an MQTT broker (Mosquitto) on the farm's network; the farm's computer listens to the same broker and finds the boards by themselves. The wiring and the board settings are in the Switches guide. The password is kept encrypted and never shown again.</p>
            <label>Broker address<input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="mqtt://192.168.1.20:1883" /></label>
            <label>User name<input value={user} onChange={(e) => setUser(e.target.value)} placeholder="if the broker asks for one" autoComplete="off" /></label>
            <label>Password<input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder={c.has_token ? 'Saved (type a new one to change it)' : 'if the broker asks for one'} autoComplete="off" /></label>
          </>}
          <div className="sw-btns">
            <button className="solid" disabled={!url.trim() || busy === 'settings'} onClick={save}>{busy === 'settings' ? 'Checking…' : 'Check and save'}</button>
            {c.on && <button className="ghost" onClick={() => setSetup(false)}>Cancel</button>}
          </div>
        </section>
      ) : (
        c.pretend
          ? <p className="hint">These are <b>pretend switches</b>: this demo farm has no Home Assistant, so nothing real is switched. The timers, the safety rules, the log and the watering register work just as they would. The header tank's level falls while valves are open and rises while the pump runs. <button className="link" onClick={() => setSetup(true)}>Use a real Home Assistant</button></p>
          : c.mqtt
            ? <p className="hint">{c.connected ? 'Listening to the MQTT broker at' : 'Not connected yet to the MQTT broker at'} {c.url}{c.broker_error ? ` (${c.broker_error})` : ''}. Boards show up here by themselves once they publish. <button className="link" onClick={() => setSetup(true)}>Change</button></p>
            : <p className="hint">Connected to Home Assistant at {c.url}. <button className="link" onClick={() => setSetup(true)}>Change</button></p>
      ))}
    </div>
  )
}
