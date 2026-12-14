// Settings › Farm location: the farm's GPS coordinates, for the weather, the NASA rain record, nearby sightings and
// the season advice. Without them, the middle of the farm map is used.
import { useEffect, useState } from 'react'
import { getLocation, localZone, saveLocation, type FarmLocation, type Settings } from './farm'

const fmt = (lat: number, lon: number) => `${Math.abs(lat).toFixed(5)}° ${lat < 0 ? 'S' : 'N'}, ${Math.abs(lon).toFixed(5)}° ${lon < 0 ? 'W' : 'E'}`
const osm = (lat: number, lon: number) => `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lon}#map=16/${lat}/${lon}`

const zones = (): string[] => { try { return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf('timeZone') } catch { return [] } }

export function LocationBox({ settings }: { settings: Settings }) {
  const [l, setL] = useState<FarmLocation | null>(null)
  const [text, setText] = useState('')
  const [alt, setAlt] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [tz, setTz] = useState('')
  useEffect(() => {
    getLocation(settings).then((r) => {
      setL(r)
      setTz(r.timezone ?? localZone())
      if (r.typed) { setText(`${r.typed.lat}, ${r.typed.lon}`); setAlt(r.typed.alt_m != null ? String(r.typed.alt_m) : '') }
    }).catch(() => {})
  }, [settings])
  if (!l) return null
  const save = async (body: Record<string, unknown>) => {
    setBusy(true); setMsg('')
    try {
      const r = await saveLocation(settings, body)
      setL(r)
      if (body.clear) { setText(''); setAlt('') } else if (r.typed) setText(`${r.typed.lat}, ${r.typed.lon}`)
      if (body.timezone) setTz(r.timezone ?? '')
      setMsg(r.refetch ? 'Saved. Weather and the long rain record will be fetched again for this place.' : 'Saved.')
    } catch (e) { setMsg((e as Error).message) }
    setBusy(false)
  }
  return (
    <div className="loc-box">
      <p className="hint">Used for the weather, the 45-year NASA rain record, nearby wildlife sightings and the season advice. It stays in the farm file and is never printed on reports; weather services get it rounded to about 1 km.</p>
      <div className={`loc-now ${l.source ?? 'none'}`}>
        <span aria-hidden>📍</span>
        {l.lat != null && l.lon != null ? (
          <div><b>{fmt(l.lat, l.lon)}{l.alt_m != null ? ` · ${l.alt_m} m above sea level` : ''}</b>
            <small>{l.source === 'typed' ? `Typed in${l.typed?.set_on ? ` on ${l.typed.set_on}` : ''}` : 'Worked out from the middle of the farm map: type the real coordinates to be exact'}
              {l.source === 'typed' && l.map_km != null && l.map_km > 1 ? ` · ${l.map_km} km from the middle of the farm map: check it's right` : ''}
              {' · '}<a href={osm(l.lat, l.lon)} target="_blank" rel="noreferrer">See it on OpenStreetMap ↗</a></small></div>
        ) : <div><b>Not set</b><small>Type the farm's coordinates below.</small></div>}
      </div>
      <div className="units-grid">
        <label>GPS coordinates<input value={text} onChange={(e) => setText(e.target.value)} placeholder="10.1234, 76.5678" spellCheck={false} /></label>
        <label>Height above sea level (m, optional)<input type="number" value={alt} onChange={(e) => setAlt(e.target.value)} placeholder="900" /></label>
      </div>
      <p className="hint">Paste it in any of these forms: <code>10.1234, 76.5678</code> · <code>10°07'24"N 76°34'04"E</code> · a map link with the point in it. On a phone, a maps app shows your coordinates when you press and hold where you stand.</p>
      <div className="mail-actions">
        <button type="button" className="solid" disabled={busy || !text.trim()} onClick={() => save({ text, alt_m: alt })}>Save location</button>
        {l.source === 'typed' && <button type="button" className="ghost" disabled={busy} onClick={() => save({ clear: true })}>Use the middle of the farm map instead</button>}
        {l.source === 'map' && l.map && <button type="button" className="ghost" disabled={busy} onClick={() => setText(`${l.map!.lat}, ${l.map!.lon}`)}>Start from the map's middle</button>}
      </div>
      {msg && <p className={msg.startsWith('Saved') ? 'hint' : 'err'}>{msg}</p>}
      <h4 className="loc-tz">The farm's time zone</h4>
      <p className="hint">Every farm day (journal, weather, counts and reports) follows this clock{l.timezone ? `: now ${l.timezone} (${l.offset})` : `. None is set yet, so the farm keeps India's clock (${l.offset})`}. This computer is on <code>{localZone() || 'an unknown zone'}</code>.</p>
      <div className="units-grid">
        <label>Time zone<input list="tz-names" value={tz} onChange={(e) => setTz(e.target.value)} placeholder="Asia/Kolkata" spellCheck={false} /></label>
      </div>
      <datalist id="tz-names">{zones().map((z) => <option key={z} value={z} />)}</datalist>
      <div className="mail-actions">
        <button type="button" className="solid" disabled={busy || !tz.trim() || tz === l.timezone} onClick={() => save({ timezone: tz.trim() })}>Save time zone</button>
        {localZone() && tz !== localZone() && <button type="button" className="ghost" disabled={busy} onClick={() => setTz(localZone())}>Use this computer's</button>}
      </div>
    </div>
  )
}

// Home › "Where is the farm?": shown until the farm's location is typed in (or the map's middle confirmed), because
// the weather, the rain record, the sightings nearby and the season advice all start from it.
export function WhereIsFarm({ settings, live, onMap }: { settings: Settings; live: boolean; onMap: () => void }) {
  const [l, setL] = useState<FarmLocation | null>(null)
  const [text, setText] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (live) getLocation(settings).then(setL).catch(() => {}) }, [settings, live])
  if (!live || !l || l.source === 'typed') return null
  const save = async (body: Record<string, unknown>) => {
    setBusy(true); setMsg('')
    try { setL(await saveLocation(settings, body)) } catch (e) { setMsg((e as Error).message) }
    setBusy(false)
  }
  return (
    <section className="fcard where-farm" aria-label="Where is the farm?">
      <p className="eyebrow">📍 First things first</p>
      <h3>Where is the farm?</h3>
      <p className="hint">The weather, the 45-year rain record, the wildlife seen nearby and the season advice all start from the farm's place. It stays in the farm file; weather services get it rounded to about 1 km.</p>
      {l.source === 'map' && l.map && l.lat != null && l.lon != null && (
        <p>From the middle of the farm map it looks like <b>{fmt(l.lat, l.lon)}</b> (<button type="button" className="link" onClick={onMap}>see the farm map</button>).</p>)}
      <div className="where-row">
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="GPS coordinates, e.g. 12.9716, 77.5946, or a map link" spellCheck={false} aria-label="The farm's GPS coordinates" />
        <button type="button" className="solid" disabled={busy || !text.trim()} onClick={() => save({ text })}>Save</button>
        {l.source === 'map' && l.map && <button type="button" className="ghost" disabled={busy} onClick={() => save({ lat: l.map!.lat, lon: l.map!.lon })}>Yes, the map's middle is right</button>}
      </div>
      <p className="hint">On a phone, a maps app shows the coordinates when you press and hold where you stand; the Farm Stories phone app can also save them from the farm itself.</p>
      {msg && <p className="err">{msg}</p>}
    </section>
  )
}
