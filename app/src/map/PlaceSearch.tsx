// "Go to a place": find a village, town or landmark by name and move the map there, so a new farm can be drawn
// without panning across the country. The engine asks OpenStreetMap's place search (engine/farmstories/placesearch.py);
// only the words typed leave this computer, and only when Search is pressed (Nominatim's rules: no search per letter).
import { useEffect, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import { searchPlaces, type Place, type Settings } from '../farm'

export function PlaceSearch({ map, settings }: { map: maplibregl.Map | null; settings: Settings }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [places, setPlaces] = useState<Place[] | null>(null)
  const [err, setErr] = useState('')
  const pin = useRef<maplibregl.Marker | null>(null)
  const box = useRef<HTMLInputElement>(null)

  useEffect(() => { if (open) box.current?.focus() }, [open])
  useEffect(() => () => { pin.current?.remove() }, [])

  const find = async () => {
    if (q.trim().length < 2 || busy) return
    setBusy(true); setErr(''); setPlaces(null)
    try {
      const got = await searchPlaces(settings, q.trim())
      setPlaces(got)
      if (got.length === 1) go(got[0])
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const go = (p: Place) => {
    if (!map) return
    pin.current?.remove()
    pin.current = new maplibregl.Marker({ color: '#c0392b' }).setLngLat([p.lon, p.lat]).addTo(map)
    const [w, s, e, n] = p.bbox ?? [0, 0, 0, 0]
    // a town's own outline when it has a sensible one, else close in on the point; never so far in that nothing shows
    if (p.bbox && e - w < 3 && n - s < 3 && (e - w > 0.0005 || n - s > 0.0005)) map.fitBounds([[w, s], [e, n]], { padding: 60, maxZoom: 17, duration: 900 })
    else map.flyTo({ center: [p.lon, p.lat], zoom: 15, duration: 900 })
    setPlaces(null)
  }

  const close = () => { setOpen(false); setPlaces(null); setErr(''); pin.current?.remove(); pin.current = null }

  if (!open) return (
    <button className="fm-place-open" onClick={() => setOpen(true)} title="Find a village, town or landmark and go there">
      <svg viewBox="0 0 24 24" aria-hidden><path d="M11 18a7 7 0 110-14 7 7 0 010 14zM16 16l5 5" /></svg> Go to a place
    </button>
  )
  return (
    <div className="fm-place" role="search">
      <form onSubmit={(e) => { e.preventDefault(); find() }}>
        <input ref={box} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Village, town or landmark"
          aria-label="Place to go to" onKeyDown={(e) => { if (e.key === 'Escape') close() }} />
        <button type="submit" className="solid" disabled={busy || q.trim().length < 2}>{busy ? 'Finding…' : 'Search'}</button>
        <button type="button" className="ghost" onClick={close} aria-label="Close the place search">✕</button>
      </form>
      {err && <p className="fm-place-msg" role="alert">{err}</p>}
      {places && !places.length && <p className="fm-place-msg">Nothing found. Try the nearest town, with its district or state.</p>}
      {places && places.length > 0 && (
        <ul className="fm-place-list">
          {places.map((p, i) => (
            <li key={i}><button onClick={() => go(p)}><b>{p.name.split(',')[0]}</b><small>{p.name.split(',').slice(1).join(',').trim()}</small></button></li>
          ))}
        </ul>
      )}
      <p className="fm-place-note">Only the words you type go to OpenStreetMap's place search. Places © OpenStreetMap contributors.</p>
    </div>
  )
}
