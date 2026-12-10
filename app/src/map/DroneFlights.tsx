// Drone photo maps on Land over time: bring in a flight (the orthophoto GeoTIFF, and its surface model if the drone
// app made one), see the flights kept, and compare two of them with a before-and-after swipe.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { Settings } from '../farm'
import { ask } from '../lib/ask'
import { droneChanged, flightImage, getDrone, importDrone, niceDay, removeFlight, setFlightDate, uploadDrone,
  type DroneState, type Flight, type Uploaded } from './drone'
import './drone.css'

type Pending = { file: File; share: number; got?: Uploaded; problem?: string }
const today = () => new Date().toISOString().slice(0, 10)
const KIND: Record<Uploaded['kind'], string> = { photo: 'Photo map', dsm: 'Surface model (DSM)', dtm: 'Terrain model (DTM)' }
const merc = ([lon, lat]: [number, number]) => [lon * Math.PI / 180, Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360))]

export function DroneFlights({ settings, live }: { settings: Settings; live: boolean }) {
  const [st, setSt] = useState<DroneState | null>(null)
  const [err, setErr] = useState('')
  const [pending, setPending] = useState<Pending[]>([])
  const [day, setDay] = useState('')
  const [editing, setEditing] = useState<string | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const wasBusy = useRef(false)

  const load = useCallback(() => {
    if (!live) return
    getDrone(settings).then((d) => {
      setSt(d)
      if (wasBusy.current && !d.state.busy) {
        wasBusy.current = false
        if (!d.state.problem) setPending([])
        droneChanged()
      }
      if (d.state.busy) wasBusy.current = true
    }).catch((e: Error) => setErr(e.message))
  }, [settings, live])
  useEffect(load, [load])
  useEffect(() => {
    if (!st?.state.busy) return
    const t = setInterval(load, 1500)
    return () => clearInterval(t)
  }, [st?.state.busy, load])

  const choose = async (files: FileList | null) => {
    if (!files?.length) return
    setErr('')
    const list: Pending[] = [...files].map((file) => ({ file, share: 0 }))
    setPending(list)
    for (let k = 0; k < list.length; k++) {
      const set = (p: Partial<Pending>) => setPending((xs) => xs.map((x, i) => (i === k ? { ...x, ...p } : x)))
      try {
        const got = await uploadDrone(settings, list[k].file, (share) => set({ share }))
        list[k].got = got
        set({ got, share: 1 })
      } catch (e) { set({ problem: (e as Error).message }) }
    }
    const photo = list.find((x) => x.got?.kind === 'photo')
    setDay(photo?.got?.date ?? (photo ? new Date(photo.file.lastModified).toISOString().slice(0, 10) : ''))
  }
  const ready = pending.filter((p) => p.got)
  const photos = ready.filter((p) => p.got!.kind === 'photo')
  const uploading = pending.some((p) => !p.got && !p.problem)
  const canImport = photos.length === 1 && !!day && !uploading && !st?.state.busy

  const go = async () => {
    try { setSt(await importDrone(settings, ready.map((p) => p.got!.token), day)); wasBusy.current = true } catch (e) { setErr((e as Error).message) }
  }
  const changeDay = async (f: Flight, d: string) => {
    try { await setFlightDate(settings, f.id, d); setEditing(null); load(); droneChanged() } catch (e) { setErr((e as Error).message) }
  }
  const drop = async (f: Flight) => {
    if (!await ask(`Take the drone flight of ${niceDay(f.date)} off the map? Nothing is erased: its files move to drone/removed in the farm's media folder.`, 'Take it off')) return
    try { await removeFlight(settings, f.id); load(); droneChanged() } catch (e) { setErr((e as Error).message) }
  }

  if (!live) return null
  const flights = st?.flights ?? []
  return (
    <section className="fcard drone-flights">
      <div className="drone-head">
        <div>
          <h3 className="serif">Drone photo maps</h3>
          <p className="hint">Sharp enough to see each tree: a few centimetres a dot, against the satellite's 10 m. Fly the farm, stitch the photos in OpenDroneMap, WebODM or your drone app, and bring the photo map (orthophoto) GeoTIFF here. Add its surface model (DSM) or terrain model (DTM) GeoTIFF too, for 1 m contour lines. Every flight is kept, so you can compare them over the years.</p>
        </div>
        <button className="primary" onClick={() => input.current?.click()} disabled={!!st?.cannot || st?.state.busy || uploading}>Add a drone photo map</button>
        <input ref={input} type="file" accept=".tif,.tiff,image/tiff" multiple hidden onChange={(e) => { choose(e.target.files); e.target.value = '' }} />
      </div>
      {st?.cannot && <p className="banner warn">{st.cannot}</p>}
      {err && <p className="banner warn">{err}</p>}
      {st?.state.problem && !st.state.busy && <p className="banner warn">The last import stopped: {st.state.problem}</p>}

      {pending.length > 0 && (
        <div className="drone-up">
          {pending.map((p, k) => (
            <div key={k} className="file">
              <span>{p.file.name} <span className="hint">({Math.round(p.file.size / 1e6)} MB)</span></span>
              {p.problem ? <span className="bad">{p.problem}</span>
                : p.got ? <span>{KIND[p.got.kind]}, {p.got.gsd_cm} cm a dot, {p.got.covers >= 0.99 ? 'covers the farm' : p.got.covers > 0 ? `covers ${Math.round(p.got.covers * 100)}% of the farm` : <span className="bad">not over the farm</span>}</span>
                  : <progress value={p.share} max={1} />}
            </div>
          ))}
          {!uploading && photos.length !== 1 && <p className="hint">{photos.length ? 'Choose just one photo map per flight.' : 'Include the photo map (the orthophoto GeoTIFF).'}</p>}
          <div className="row">
            <label>Flown on <input type="date" value={day} max={today()} onChange={(e) => setDay(e.target.value)} /></label>
            <button className="primary" disabled={!canImport} onClick={go} aria-busy={st?.state.busy}>{st?.state.busy ? `${st.state.step ?? 'Working'}…` : 'Bring it in'}</button>
            <button className="ghost" disabled={st?.state.busy} onClick={() => setPending([])}>Cancel</button>
          </div>
          <p className="hint">From WebODM: Download assets, then Orthophoto (GeoTIFF) and Surface or Terrain model (GeoTIFF). From OpenDroneMap: odm_orthophoto/odm_orthophoto.tif and odm_dem/dsm.tif or dtm.tif. The photo map is cut to the farm and a 20 m margin and kept in the farm's media folder.</p>
        </div>
      )}

      {flights.length > 0 && (
        <div className="drone-list">
          {[...flights].reverse().map((f) => (
            <div key={f.id} className="drone-chip">
              {editing === f.id
                ? <input type="date" defaultValue={f.date} max={today()} autoFocus onBlur={() => setEditing(null)}
                    onChange={(e) => e.target.value && changeDay(f, e.target.value)} aria-label="The day this flight was flown" />
                : <b>{niceDay(f.date)}</b>}
              <span className="hint">{f.photo.gsd_cm} cm a dot{f.ground ? `, ${f.ground.kind === 'dtm' ? 'terrain' : 'surface'} model` : ''}</span>
              <button className="link" onClick={() => setEditing(f.id)} title="Correct the day it was flown">day</button>
              <button className="link" onClick={() => drop(f)} title="Take this flight off the map (its files are kept)">remove</button>
            </div>
          ))}
        </div>
      )}
      {flights.length === 1 && <p className="hint">One flight so far. Fly again in a season or a year, and compare the two here.</p>}
      {flights.length > 1 && <Compare settings={settings} flights={flights} />}
    </section>
  )
}

/** Two flights over each other, with a line to drag between them: the earlier on the left, the later on the right. */
function Compare({ settings, flights }: { settings: Settings; flights: Flight[] }) {
  const [a, setA] = useState(flights[flights.length - 2].id)
  const [b, setB] = useState(flights[flights.length - 1].id)
  const [cut, setCut] = useState(50)
  const [close, setClose] = useState(false)
  const [urls, setUrls] = useState<Record<string, string>>({})
  const fa = flights.find((f) => f.id === a) ?? flights[0]
  const fb = flights.find((f) => f.id === b) ?? flights[flights.length - 1]
  useEffect(() => {
    let on = true
    for (const f of [fa, fb]) flightImage(settings, f).then((u) => on && setUrls((m) => ({ ...m, [f.id]: u }))).catch(() => {})
    return () => { on = false }
  }, [settings, fa, fb])
  // Both pictures are on web mercator, so they line up by their corners.
  const box = useMemo(() => {
    const pts = [fa, fb].flatMap((f) => [merc(f.corners[0]), merc(f.corners[2])])
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
    return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) }
  }, [fa, fb])
  const place = (f: Flight) => {
    const [x0, y1] = merc(f.corners[0]), [x1, y0] = merc(f.corners[2])
    const W = box.x1 - box.x0, H = box.y1 - box.y0
    return { left: `${(x0 - box.x0) / W * 100}%`, top: `${(box.y1 - y1) / H * 100}%`, width: `${(x1 - x0) / W * 100}%`, height: `${(y1 - y0) / H * 100}%` }
  }
  const stage = useRef<HTMLDivElement>(null)
  const drag = (e: React.PointerEvent) => {
    if (!(e.buttons & 1)) return
    const r = (stage.current?.querySelector('.inner') as HTMLElement | null)?.getBoundingClientRect()
    if (r) setCut(Math.max(0, Math.min(100, ((e.clientX - r.left) / r.width) * 100)))
  }
  return (
    <div className="drone-compare">
      <div className="pick">
        <label>Earlier <select value={a} onChange={(e) => setA(e.target.value)}>{flights.map((f) => <option key={f.id} value={f.id}>{niceDay(f.date)}</option>)}</select></label>
        <label>Later <select value={b} onChange={(e) => setB(e.target.value)}>{flights.map((f) => <option key={f.id} value={f.id}>{niceDay(f.date)}</option>)}</select></label>
        <label className="sp-check"><input type="checkbox" checked={close} onChange={(e) => setClose(e.target.checked)} /> Look closer</label>
      </div>
      <div ref={stage} className={`drone-stage${close ? ' close' : ''}`} onPointerDown={drag} onPointerMove={drag}>
        <div className="inner" style={{ aspectRatio: `${box.x1 - box.x0} / ${box.y1 - box.y0}`, ['--cut' as string]: `${cut}%` }}>
          {urls[fa.id] && <img src={urls[fa.id]} alt={`The farm from the drone, ${niceDay(fa.date)}`} style={place(fa)} />}
          {urls[fb.id] && <img className="later" src={urls[fb.id]} alt={`The farm from the drone, ${niceDay(fb.date)}`} style={place(fb)} />}
          <div className="cut" />
        </div>
        <span className="tag l">{niceDay(fa.date)}</span>
        <span className="tag r">{niceDay(fb.date)}</span>
      </div>
      <input type="range" min={0} max={100} value={cut} onChange={(e) => setCut(Number(e.target.value))} aria-label="Where the earlier flight ends and the later begins" />
    </div>
  )
}
