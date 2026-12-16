// What a worker sent, in full, before the owner says yes: every detail entered, the photos, and for a plant where it
// stands on the farm's map (asked for on 16 Dec: the line alone did not say where, or what else was typed).
import { useEffect, useMemo, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
import { baseStyle, useSatellite, type Basemap } from './basemaps'
import { withFarm } from './farmLayers'
import { heldPhoto, plantsNear, type HeldEntry, type NearPlant, type Settings } from './farm'
import { fmt, said as inUnits, useUnits, type Units } from './lib/units'
import { fullName } from './lib/plantName'
import { BasemapPicker } from './map/Basemaps'
import type { FarmData } from './types'

type LL = [number, number]
const day = (d: unknown) => /^\d{4}-\d\d-\d\d/.test(String(d))
  ? new Date(String(d).slice(0, 10) + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : String(d)

const num = (x: unknown): x is number => typeof x === 'number' && isFinite(x)
const pointOf = (b: Record<string, unknown>): LL | null => (num(b.lon) && num(b.lat) ? [b.lon, b.lat] : null)

/** The plant this entry is about, when the farm has it, and where it stands now. */
function plantOf(e: HeldEntry, data: FarmData | null): { name: string; at: LL | null } | null {
  const uid = String(e.body.planting ?? '')
  const p = data?.['plantings.json'][uid]
  if (!p) return null
  const spot = data?.['spots.geojson'].features.find((f) => (f.properties as { uid?: string } | null)?.uid === p.spot_uid)
  return { name: fullName(p), at: spot?.geometry?.type === 'Point' ? (spot.geometry.coordinates as LL) : null }
}

/** Where the entry puts the plant, and where it was before (a move). */
export function placeOf(e: HeldEntry, data: FarmData | null): { at: LL | null; was: LL | null; acc: number | null; how: string | null } {
  if (e.what === 'plant') return { at: pointOf(e.body), was: null, acc: num(e.body.accuracy_m) ? e.body.accuracy_m : null, how: (e.body.how as string) ?? null }
  if (e.what !== 'plant_edit') return { at: null, was: null, acc: null, how: null }
  const now = plantOf(e, data)?.at ?? null
  const move = (e.body.set as Record<string, unknown> | undefined)?.move as Record<string, unknown> | undefined
  const to = move ? pointOf(move) : null
  return to ? { at: to, was: now, acc: num(move!.accuracy_m) ? move!.accuracy_m : null, how: (move!.how as string) ?? null } : { at: now, was: null, acc: null, how: null }
}

const WORDS: Record<string, string> = {
  species: 'What it is', kind: 'What it is', variety: 'Variety', nickname: 'Its own name', count: 'How many', planted_on: 'Planted on', source: 'Came from',
  mother_uid: 'A cutting from', support_uid: 'Climbs on', height_m: 'Height', health: 'How it looks', status: 'How it is doing', ended_on: 'Ended on', end_reason: 'Why',
  day: 'Day', amount: 'Amount', category: 'Kind', what: 'What', quantity: 'Quantity', unit: 'Unit', supplier: 'Shop or person', buyer: 'Buyer',
  invoice_no: 'Bill number', person: 'Who', task: 'What they did', days: 'Days', hours: 'Hours', wage: 'Wage', paid: 'Paid', crop: 'Crop', weight_kg: 'Weight',
  grade: 'Grade', fate: 'Where it went', price: 'Price', area_uid: 'Where', area_uids: 'Where', areas: 'Where', plants: 'From these plants', plantings: 'From these plants',
  notes: 'Note', label: 'Number',
}
const SKIP = new Set(['uid', 'planting_uid', 'spot_uid', 'lat', 'lon', 'accuracy_m', 'how', 'moments', 'place', 'planting', 'name', 'set', 'changes', 'currency', 'edit_uid', 'move', 'kind_uid'])

/** Every detail entered, in words; an id becomes the name of what it points at. */
export function detailRows(e: HeldEntry, data: FarmData | null, u: Units): { k: string; v: string; was?: string }[] {
  const ps = data?.['plantings.json'] ?? {}
  const areas = new Map((data?.['areas.geojson'].features ?? []).map((f) => [String((f.properties as { uid?: string } | null)?.uid), String((f.properties as { name?: string } | null)?.name ?? '')]))
  const said = (k: string, v: unknown): string => {
    if (Array.isArray(v)) return v.map((x) => said(k, x)).filter(Boolean).join(', ')
    if (v && typeof v === 'object') { const o = v as Record<string, unknown>; return said(k, o.name ?? o.label ?? o.uid ?? '') }
    if (v === null || v === undefined || v === '') return ''
    if (typeof v === 'boolean') return v ? 'Yes' : 'No'
    if (k === 'height_m') return fmt(u).len(Number(v))
    if (k === 'weight_kg') return `${v} kg`
    if (k === 'amount' || k === 'wage' || k === 'price') return `${Number(v).toLocaleString()}${e.body.currency ? ` ${String(e.body.currency)}` : ''}`
    if (/(_on|^day)$/.test(k)) return day(v)
    const s = String(v)
    return ps[s] ? fullName(ps[s]) : areas.get(s) || s
  }
  const word = (k: string) => WORDS[k] ?? (k[0].toUpperCase() + k.slice(1)).replace(/_/g, ' ')
  if (e.what === 'plant_edit') {
    const ch = (e.body.changes ?? {}) as Record<string, [unknown, unknown]>
    return Object.entries(ch).map(([k, [was, now]]) => k === 'place' ? { k: 'Its place', v: inUnits(String(now), u) } : { k: word(k), v: said(k, now) || 'taken away', was: said(k, was) || undefined })
  }
  const body = e.what === 'draft' && e.body.fields && typeof e.body.fields === 'object' ? (e.body.fields as Record<string, unknown>) : e.body
  return Object.entries(body).filter(([k]) => !SKIP.has(k)).map(([k, v]) => ({ k: k === 'kind' && e.what !== 'plant' ? 'Kind' : word(k), v: said(k, v) })).filter((r) => r.v)
}

/** The area a point stands in, the smallest one that holds it. */
function areaAt([x, y]: LL, data: FarmData | null): string | null {
  let best: { name: string; size: number } | null = null
  for (const f of data?.['areas.geojson'].features ?? []) {
    const g = f.geometry, name = (f.properties as { name?: string } | null)?.name
    if (!g || !name) continue
    const polys = g.type === 'Polygon' ? [g.coordinates] : g.type === 'MultiPolygon' ? g.coordinates : []
    for (const poly of polys as number[][][][]) {
      const ring = poly[0]
      let inside = false, size = 0
      for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const [xi, yi] = ring[i], [xj, yj] = ring[j]
        if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
        size += xj * yi - xi * yj
      }
      if (inside && (!best || Math.abs(size) < best.size)) best = { name, size: Math.abs(size) }
    }
  }
  return best?.name ?? null
}

function Photo({ settings, uid, name }: { settings: Settings; uid: string; name: string }) {
  const [url, setUrl] = useState('')
  const [bad, setBad] = useState(false)
  const [big, setBig] = useState(false)
  useEffect(() => {
    let made = ''
    heldPhoto(settings, uid, name).then((b) => { made = URL.createObjectURL(b); setUrl(made) }).catch(() => setBad(true))
    return () => { if (made) URL.revokeObjectURL(made) }
  }, [settings, uid, name])
  if (bad) return <span className="hint">A photo that can’t be shown here</span>
  if (!url) return <span className="hint">Getting the photo…</span>
  if (/\.(mp4|mov|webm|3gp)$/i.test(name)) return <video src={url} controls />
  if (/\.pdf$/i.test(name)) return <iframe title={name} src={url} />
  return <>
    <button type="button" className="held-pic" onClick={() => setBig(true)} aria-label="See the photo large"><img src={url} alt="Sent with this entry" onError={() => setBad(true)} /></button>
    {big && <div className="scrim" onClick={() => setBig(false)}><article className="sheet doc-viewer" onClick={(x) => x.stopPropagation()}>
      <header><b>Sent with this entry</b><button type="button" className="kind-x" aria-label="Close" onClick={() => setBig(false)}>×</button></header>
      <img src={url} alt="Sent with this entry" />
    </article></div>}
  </>
}

function HeldMap({ settings, data, at, was }: { settings: Settings; data: FarmData; at: LL; was: LL | null }) {
  const el = useRef<HTMLDivElement>(null)
  const [map, setMap] = useState<maplibregl.Map | null>(null)
  const [bm, setBm] = useState<Basemap>(() => (localStorage.getItem('farmstories.basemap') as Basemap) || 'plain')
  const { picture, wait } = useSatellite(settings)
  const key = `${at.join()}|${was?.join() ?? ''}`
  useEffect(() => {
    if (!el.current) return
    const m = new maplibregl.Map({ container: el.current, style: { version: 8, sources: {}, layers: [] }, center: at, zoom: 18.5, attributionControl: { compact: true } })
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    new maplibregl.Marker({ color: '#c0602f' }).setLngLat(at).addTo(m)
    if (was) {
      new maplibregl.Marker({ color: '#8a8a8a' }).setLngLat(was).addTo(m)
      m.fitBounds(new maplibregl.LngLatBounds(at, at).extend(was), { padding: 70, maxZoom: 18.5, duration: 0 })
    }
    setMap(m)
    return () => { m.remove(); setMap(null) }
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    map?.setStyle(baseStyle(bm, picture), { transformStyle: (_p, next) => withFarm(next as maplibregl.StyleSpecification, data, bm) })
  }, [map, bm, picture, data])
  return <div className="held-map"><div ref={el} /><BasemapPicker value={bm} onChange={setBm} picture={picture} wait={wait} /></div>
}

export function HeldDetails({ settings, e, data }: { settings: Settings; e: HeldEntry; data: FarmData | null }) {
  const u = useUnits(), f = fmt(u)
  const rows = useMemo(() => detailRows(e, data, u), [e, data, u])
  const { at, was, acc, how } = useMemo(() => placeOf(e, data), [e, data])
  const [near, setNear] = useState<NearPlant[]>([])
  const lon = at?.[0], lat = at?.[1], self = String(e.body.planting ?? '')
  useEffect(() => {
    if (lon == null || lat == null) return
    plantsNear(settings, lon, lat, true).then((r) => setNear(r.plants.filter((x) => x.uid !== self).slice(0, 3))).catch(() => setNear([]))
  }, [settings, lon, lat, self])
  const area = at ? areaAt(at, data) : null
  const about = e.what === 'plant_edit' ? plantOf(e, data)?.name ?? String(e.body.name ?? '') : ''
  const moments = (Array.isArray(e.body.moments) ? e.body.moments : []) as { kind?: string; notes?: string; height_m?: number }[]
  const told = moments.map((m) => [m.notes, m.height_m ? `${f.len(m.height_m)} tall` : ''].filter(Boolean).join(' · ')).filter(Boolean)
  return (
    <div className="held">
      <dl>
        {about && <div><dt>The plant</dt><dd>{about}</dd></div>}
        {rows.map((r) => <div key={r.k}><dt>{r.k}</dt><dd>{r.v}{r.was && <small> was {r.was}</small>}</dd></div>)}
        {told.map((m, i) => <div key={i}><dt>Also logged</dt><dd>{m}</dd></div>)}
        {at && <div><dt>{was ? 'Moved to' : 'Where'}</dt><dd>{area ? `In ${area}` : 'Outside the areas drawn on the map'}
          {near.length > 0 && <small> near {near.map((x) => `${x.nickname || x.name} (${f.len(x.metres)})`).join(', ')}</small>}</dd></div>}
        {at && how && <div><dt>How it was placed</dt><dd>{how === 'gps' ? `By the phone’s GPS${acc ? `, good to about ${f.len(acc)}` : ''}` : 'Tapped on the phone’s map'}</dd></div>}
      </dl>
      {e.media.length > 0 && <div className="held-pics">{e.media.map((m) => <Photo key={m.name} settings={settings} uid={e.uid} name={m.name} />)}</div>}
      {e.what === 'plant' && e.media.length === 0 && <p className="hint">No photo was sent with it.</p>}
      {at && data && <>
        <HeldMap settings={settings} data={data} at={at} was={was} />
        {was && <p className="hint">Grey: where it is now. Orange: where the worker says it stands.</p>}
      </>}
    </div>
  )
}
