// Weather: the farm's own WeeWX station, straight from the source (no Hear The Wild needed).
// Live now: the station's web site when it publishes WeeWX's Belchertown data file, otherwise the newest record copied
// from the station over SSH. Then the farm numbers (Station.tsx), and the station's own web page as it is.
// Any farm can connect its own station here: a web site, an SSH login to the WeeWX computer, or both.
import { useEffect, useState } from 'react'
import { getBoard, getForecastSettings, setForecastSettings, getStation, setStation, syncSource, makeStationKey, type Settings } from './farm'
import { WeatherBoard } from './WeatherBoard'
import { FarmStation } from './Station'
import { RainHistoryCard } from './History'
import { ask } from './lib/ask'
import type { ForecastSettings, StationSettings, WxBoard } from './types'


function Setup({ settings, st, onSaved }: { settings: Settings; st: StationSettings; onSaved: (s: StationSettings) => void }) {
  const [f, setF] = useState({ site: st.site ?? '', host: st.host ?? '', user: st.user ?? '', key: st.key ?? '' })
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const save = async (pull: boolean) => {
    setBusy(true); setMsg('')
    try {
      let s = await setStation(settings, f)
      if (pull && s.host) {
        const r = await syncSource(settings, 'station')
        s = await getStation(settings)
        setMsg(`${(r.added ?? 0).toLocaleString()} new readings copied.`)
      }
      onSaved(s)
    } catch (e) { setMsg((e as Error).message) }
    setBusy(false)
  }
  return (
    <section className="fcard wx-setup">
      <h2 className="serif">Your weather station</h2>
      <p className="hint">Farm Stories reads a WeeWX station directly. Give its web site to see it live, and its computer to keep the full history in the farm file. Either is enough; both is best.</p>
      <label>Station web site<input placeholder="https://your-station.example (WeeWX page)" value={f.site} onChange={(e) => setF({ ...f, site: e.target.value })} /></label>
      <div className="wx-ssh">
        <label>Station computer<input placeholder="weewx.local" value={f.host} onChange={(e) => setF({ ...f, host: e.target.value })} /></label>
        <label>User<input placeholder="weewx" value={f.user} onChange={(e) => setF({ ...f, user: e.target.value })} /></label>
        <label>SSH key<input placeholder="~/.ssh/id_ed25519" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} /></label>
      </div>
      <p className="hint">The computer is reached with an SSH key (set up once with <code>ssh-copy-id</code>); the station's database is only read, never changed.</p>
      <div className="row">
        <button className="solid" disabled={busy} onClick={() => save(true)}>{busy ? 'Working…' : 'Save and copy now'}</button>
        <button className="ghost" disabled={busy} onClick={() => save(false)}>Save</button>
        <span className="faint">{st.records ? `${st.records.toLocaleString()} readings kept, ${st.first} to ${(st.last ?? '').slice(0, 16).replace('T', ' ')}` : 'No readings kept yet'}</span>
      </div>
      {(msg || st.problem) && <p className={st.problem && !msg ? 'err' : 'hint'}>{msg || st.problem}</p>}
    </section>
  )
}

/** The station sends its own readings (scripts/farmstories_station_upload.py on the Pi, every 5 minutes): the way for a
 *  farm on a server, which can't reach the station itself. The key is shown once; only its hash is kept. */
function StationSends({ settings, st, onMade }: { settings: Settings; st: StationSettings; onMade: () => void }) {
  const [key, setKey] = useState('')
  const [msg, setMsg] = useState('')
  const make = async () => {
    if (st.uploads && !(await ask('Make a new key? The station stops sending until it has the new one.', 'Make a new key'))) return
    setMsg('')
    try { setKey((await makeStationKey(settings)).key); onMade() } catch (e) { setMsg((e as Error).message) }
  }
  const sending = st.uploader ? `Sending: last readings came ${(st.synced ?? '').slice(0, 16).replace('T', ' ')} UTC (${st.uploader}).` : ''
  return (
    <section className="fcard wx-setup">
      <h2 className="serif">Let the station send its readings</h2>
      <p className="hint">For a farm that lives on a server, or a station the farm's computer can't reach: a small program on the
        station sends new readings every 5 minutes, and catches up after a power cut. It gets a key of its own, which can send
        weather readings and nothing else.</p>
      <div className="row">
        <button className="solid" onClick={make}>{st.uploads ? 'Make a new key' : 'Make the station’s key'}</button>
        <span className="faint">{sending || (st.uploads ? 'A key was made; nothing sent yet.' : 'No key yet.')}</span>
      </div>
      {msg && <p className="err">{msg}</p>}
      {key && <div className="wx-key">
        <p><b>The station's key, shown only now:</b> <code>{key}</code></p>
        <p className="hint">On the station, as the WeeWX user, copy in <code>scripts/farmstories_station_upload.py</code> from Farm
          Stories, then:</p>
        <pre>{`mkdir -p ~/farmstories && chmod 700 ~/farmstories
printf 'FARMSTORIES_STATION_KEY=%s\n' '${key}' > ~/farmstories/station.env
chmod 600 ~/farmstories/station.env
crontab -e     # then add this line, with your farm's address:
*/5 * * * * set -a; . ~/farmstories/station.env; python3 ~/farmstories/farmstories_station_upload.py --url http://YOUR-FARM:8787 >> ~/farmstories/upload.log 2>&1`}</pre>
        <p className="hint">Your farm's address is the one your phones use (Settings › Your farm). Full steps: docs/SELF-HOSTING.md.</p>
      </div>}
    </section>
  )
}

/** Where the forecast comes from: the free default, Open-Meteo, or the farmer's own forecaster (an address that
 *  answers JSON, with {lat} {lon} and optionally {key} in it), plus a link to its own page. */
function Forecaster({ settings, onSaved }: { settings: Settings; onSaved: () => void }) {
  const [f, setF] = useState<ForecastSettings | null>(null)
  const [key, setKey] = useState('')
  const [msg, setMsg] = useState('')
  useEffect(() => { getForecastSettings(settings).then(setF).catch((e: Error) => setMsg(e.message)) }, [settings])
  if (!f) return msg ? <p className="err">{msg}</p> : null
  const save = async () => {
    setMsg('')
    try {
      const r = await setForecastSettings(settings, { provider: f.provider, url: f.url, format: f.format, name: f.name, link: f.link, key: key || undefined })
      setF(r); setKey(''); setMsg('Saved.'); onSaved()
    } catch (e) { setMsg((e as Error).message) }
  }
  return (
    <div className="wx-setup-part">
      <h3>Forecast</h3>
      <p className="hint">Free by default. Choose another, or bring your own forecaster with its address and key.</p>
      <div className="seg" role="radiogroup" aria-label="Forecaster">
        {f.providers.map((p) => <button key={p.id} role="radio" aria-checked={f.provider === p.id} className={f.provider === p.id ? 'on' : ''} onClick={() => setF({ ...f, provider: p.id as ForecastSettings['provider'] })}>{p.name}</button>)}
      </div>
      {f.provider === 'custom' && <>
        <input placeholder="Name, e.g. My forecaster" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <input placeholder="Address: https://…?lat={lat}&lon={lon}&key={key}" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
        <div className="wx-ssh">
          <select value={f.format} onChange={(e) => setF({ ...f, format: e.target.value as ForecastSettings['format'] })}>
            <option value="open-meteo">Answers like Open-Meteo</option><option value="met">Answers like MET Norway</option>
          </select>
          <input type="password" autoComplete="off" placeholder={f.has_key ? 'Key saved (type to replace, “-” to remove)' : 'API key, if it needs one'} value={key} onChange={(e) => setKey(e.target.value)} />
        </div>
      </>}
      <input placeholder="Link to the forecaster's own page (optional)" value={f.link} onChange={(e) => setF({ ...f, link: e.target.value })} />
      <div className="conn-bar"><button className="solid" onClick={save}>Save forecaster</button>{msg && <span className="hint">{msg}</span>}</div>
    </div>
  )
}

export function WeatherPage({ settings, live }: { settings: Settings; live: boolean }) {
  const [b, setB] = useState<WxBoard | null>(null)
  const [st, setSt] = useState<StationSettings | null>(null)
  const [setup, setSetup] = useState(false)
  const [site, setSite] = useState(false)
  const [err, setErr] = useState('')
  const load = () => getBoard(settings).then((x) => { setB(x); setErr('') }).catch((e: Error) => setErr(e.message))
  useEffect(() => {
    if (!live) return
    getStation(settings).then(setSt).catch(() => {})
    load()
    const t = window.setInterval(load, 5 * 60_000)
    return () => window.clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings, live])
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to see its weather.</p></div>
  return (
    <div className="page weather">
      <header className="wx-top">
        <div><p className="eyebrow">Weather on the farm</p>
          <h1 className="hand">{b?.advice[0]?.what ?? 'Reading the sky…'}</h1></div>
        <div className="wx-top-bar">
          {st?.site && <button className="ghost" onClick={() => setSite(!site)}>{site ? 'Close the station’s page' : 'Open the station’s own page'}</button>}
          <button className="ghost" onClick={() => setSetup(!setup)}>{setup ? 'Done' : 'Station and forecast'}</button>
        </div>
      </header>
      {err && <p className="err">{err}</p>}
      {setup && st && (
        <section className="fcard wx-setup-wrap">
          <Setup settings={settings} st={st} onSaved={(s) => { setSt(s); load() }} />
          <StationSends settings={settings} st={st} onMade={() => getStation(settings).then(setSt).catch(() => {})} />
          <Forecaster settings={settings} onSaved={load} />
        </section>
      )}
      {site && st?.site && (
        <section className="wx-site fcard">
          <header><h2 className="serif">The station's own page</h2><a className="faint" href={st.site} target="_blank" rel="noreferrer">{st.site.replace(/^https?:\/\//, '')} ↗</a></header>
          <iframe src={st.site} title="The weather station's web page" sandbox="allow-scripts allow-same-origin allow-popups" referrerPolicy="no-referrer" loading="lazy" />
        </section>
      )}
      {b ? <WeatherBoard b={b} /> : !err && <p className="hint">Reading the station and the forecast…</p>}
      <RainHistoryCard settings={settings} />
      <FarmStation settings={settings} live={live} />
      {b && <p className="wx-credits">{b.credits.join(' · ')}{b.errors.length ? ` · Not reached: ${b.errors.join('; ')}` : ''}</p>}
    </div>
  )
}
