import { useEffect, useState } from 'react'
import type { Basemap, SatPicture } from '../basemaps'
import { niceDay, type Flight } from './drone'
import './drone.css'

/** Plain / Map / Satellite / Drone photo. Satellite is the farm's own newest Sentinel-2 picture (or the one for the
 * chosen day); Drone photo is the farm's own drone flight, newest unless another is chosen. The drone button shows
 * only where the page passes flights (pages that don't, keep the first three). */
export function BasemapPicker({ value, onChange, picture, wait, drone, droneWait, flights, flight, onFlight }: {
  /** why there is no picture to show, when that is not "none kept yet": still being read, or not readable just now */
  wait?: string; droneWait?: string
  value: Basemap; onChange: (b: Basemap) => void; picture: SatPicture | null
  drone?: SatPicture | null; flights?: Flight[]; flight?: Flight | null; onFlight?: (id: string) => void
}) {
  const kinds: Basemap[] = flights ? ['plain', 'map', 'satellite', 'drone'] : ['plain', 'map', 'satellite']
  // A background the farm doesn't have yet isn't greyed out and dead (a disabled button shows no tip on a Mac):
  // pressing it says what's missing and where to get it.
  const [why, setWhy] = useState<Basemap | null>(null)
  useEffect(() => { if (!why) return; const t = window.setTimeout(() => setWhy(null), 9000); return () => window.clearTimeout(t) }, [why])
  useEffect(() => { if ((why === 'satellite' && picture) || (why === 'drone' && drone)) setWhy(null) }, [why, picture, drone])     // it came: nothing is missing now
  const missing = (b: Basemap) => (b === 'satellite' && !picture) || (b === 'drone' && !(flights?.length && drone))
  const title = (b: Basemap) => b === 'satellite'
    ? (picture ? `The farm from the Sentinel-2 satellites, ${picture.date} (10 m a dot)` : wait || 'No satellite pictures kept yet: open Land over time to fetch them')
    : b === 'drone'
      ? (flight ? `Your drone flight of ${niceDay(flight.date)} (${flight.shown_cm} cm a dot on the map)` : droneWait || 'No drone photo maps yet: add one on Land over time')
      : b === 'map' ? 'OpenStreetMap (needs the internet)' : 'No background: works offline'
  return (
    <div className="basemaps" role="radiogroup" aria-label="Map background">
      {kinds.map((b) => (
        <button key={b} role="radio" aria-checked={value === b}
          aria-disabled={missing(b)} className={`${value === b ? 'on' : ''}${missing(b) ? ' bm-missing' : ''}`}
          title={title(b)} onClick={() => { if (missing(b)) setWhy(why === b ? null : b); else { setWhy(null); onChange(b) } }}>
          {b === 'plain' ? 'Plain' : b === 'map' ? 'Map' : b === 'satellite' ? 'Satellite' : flight ? `Drone photo, ${niceDay(flight.date)}` : 'Drone photo'}
        </button>
      ))}
      {why && (
        <p className="bm-why" role="status">
          {(why === 'drone' ? droneWait : wait) ? <>{why === 'drone' ? droneWait : wait}</> : why === 'drone'
            ? <>No drone photo map yet. Fly the farm, stitch the photos in WebODM or OpenDroneMap, export the photo map as a GeoTIFF, then bring it in on <b>Land over time › Drone photo maps</b>. Each flight is kept, so they can be compared over the years.</>
            : <>No satellite pictures kept yet. Open <b>Land over time</b> to fetch them (it needs the internet once).</>}
          <button className="link" onClick={() => setWhy(null)} aria-label="Close">✕</button>
        </p>
      )}
      {value === 'drone' && flights && flights.length > 1 && onFlight && (
        <select className="bm-flight" value={flight?.id ?? ''} onChange={(e) => onFlight(e.target.value)} aria-label="Which drone flight">
          {[...flights].reverse().map((f) => <option key={f.id} value={f.id}>{niceDay(f.date)}</option>)}
        </select>
      )}
    </div>
  )
}
