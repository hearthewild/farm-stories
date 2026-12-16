// Drone photo maps and contour lines, from the engine (engine/farmstories/drone.py, contours.py, landroutes.py).
// A small copy of farm.ts's call(): that file is shared with other work, and this one needs an upload with progress.
import type { Settings } from '../farm'

export type Flight = {
  id: string; date: string; imported: string
  photo: { from: string; gsd_cm: number; covers: number }
  picture: string; corners: [number, number][]; px: [number, number]; shown_cm: number
  surface: { from: string; kind: 'dsm' | 'dtm'; gsd_cm: number } | null
  ground: { kind: 'dsm' | 'dtm'; cell_m: number } | null
}
export type Job = { busy: boolean; step: string | null; problem: string | null; last?: unknown }
export type DroneState = { flights: Flight[]; cannot: string | null; state: Job }
export type Uploaded = {
  token: string; name: string; kind: 'photo' | 'dsm' | 'dtm'; gsd_cm: number; date: string | null; covers: number
  width: number; height: number; bands: number; dtype: string
}
export type ContourSet = {
  source: 'drone' | 'glo30' | null
  lines: GeoJSON.FeatureCollection | null; labels: GeoJSON.FeatureCollection | null
  every_m?: number; auto_every_m?: number; choices?: number[]; datum?: 'survey' | 'sea'
  date?: string; flight?: string; about?: string; attribution?: string; no_liability?: string
  elevation: { glo30: boolean; busy: boolean; step: string | null; problem: string | null }
}

function base(s: Settings): string {
  let a = s.address.trim().replace(/\/+$/, '')
  if (!/^https?:\/\//.test(a)) a = 'http://' + a
  if (!/:\d+$/.test(a)) a += ':8787'
  return a
}

async function call<T>(s: Settings, path: string, init: RequestInit = {}): Promise<T> {
  let r: Response
  try {
    r = await fetch(base(s) + path, { ...init, headers: { ...init.headers, 'X-Farm-Code': s.code } })
  } catch {
    throw new Error('Cannot reach the farm. Is `farmstories serve` running on this computer?')
  }
  if (r.status === 401) throw new Error('The pairing code is not right. Copy it from the serve window.')
  const text = await r.text()
  let body: unknown = {}
  try { body = text ? JSON.parse(text) : {} } catch { if (r.ok) throw new Error('The farm’s answer could not be read. Try again.') }
  if (!r.ok) throw new Error((body as { error?: string }).error || `The farm said ${r.status}`)
  return body as T
}

const post = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const getDrone = (s: Settings) => call<DroneState>(s, '/map/drone')
export const importDrone = (s: Settings, files: string[], date: string) => call<DroneState>(s, '/map/drone/import', post({ files, date }))
export const setFlightDate = (s: Settings, id: string, date: string) => call<Flight>(s, `/map/drone/${id}`, post({ date }))
export const removeFlight = (s: Settings, id: string) => call<{ removed: string }>(s, `/map/drone/${id}/remove`, post({}))
export const getContours = (s: Settings, every?: number | null) => call<ContourSet>(s, '/map/contours' + (every ? `?every=${every}` : ''))
export const fetchElevation = (s: Settings) => call<ContourSet['elevation']>(s, '/map/elevation/fetch', { method: 'POST' })

const pics = new Map<string, Promise<string>>()

/** A flight's map picture, as a blob URL (the engine wants the pairing code, which an <img> or the map can't send). */
export function flightImage(s: Settings, f: Flight): Promise<string> {
  const key = `${s.address}|${f.id}|${f.imported}`
  let p = pics.get(key)
  if (!p) {
    p = fetch(`${base(s)}/map/drone/${f.id}/photo.webp`, { headers: { 'X-Farm-Code': s.code } })
      .then((r) => { if (!r.ok) throw new Error(`The farm said ${r.status}`); return r.blob() })
      .then((b) => URL.createObjectURL(b))
    p.catch(() => pics.delete(key))
    pics.set(key, p)
  }
  return p
}

/** Sends a GeoTIFF to the farm computer (it can be hundreds of MB), reporting how much has gone. */
export function uploadDrone(s: Settings, file: File, onProgress: (share: number) => void): Promise<Uploaded> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest()
    x.open('POST', `${base(s)}/map/drone/upload?name=${encodeURIComponent(file.name)}`)
    x.setRequestHeader('X-Farm-Code', s.code)
    x.setRequestHeader('Content-Type', 'application/octet-stream')
    x.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded / e.total) }
    x.onerror = () => reject(new Error('Cannot reach the farm. Is `farmstories serve` running on this computer?'))
    x.onload = () => {
      let body: { error?: string } = {}
      try { body = JSON.parse(x.responseText) } catch { /* not JSON */ }
      if (x.status === 401) reject(new Error('The pairing code is not right. Copy it from the serve window.'))
      else if (x.status >= 400) reject(new Error(body.error || `The farm said ${x.status}`))
      else resolve(body as Uploaded)
    }
    x.send(file)
  })
}

/** Tell every map on screen that flights or elevation changed (the farm map stays loaded while other pages show). */
export const DRONE_CHANGED = 'farmstories-drone'
export const droneChanged = () => window.dispatchEvent(new Event(DRONE_CHANGED))

export const niceDay = (d: string) => new Date(d + 'T00:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
