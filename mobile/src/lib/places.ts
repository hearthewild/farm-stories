// Find a village, town or landmark by name for the map, from OpenStreetMap's place search (Nominatim), straight from
// the phone over its own internet: in the field the computer is often out of reach. The same rules as the desktop's
// engine/farmstories/placesearch.py: only the words typed are sent, only when the farmer presses search (never per
// letter), at most one request a second, and answers are kept. © OpenStreetMap contributors, ODbL.
export type Place = { name: string; lat: number; lon: number; bbox?: [number, number, number, number] }

const URL = 'https://nominatim.openstreetmap.org/search'
const UA = 'FarmStories/0.9 (farm records app; https://github.com/hearthewild/farm-stories)'
const GAP_MS = 1100
const kept = new Map<string, Place[]>()
let last = 0

export async function searchPlaces(words: string): Promise<Place[]> {
  const q = words.split(/\s+/).filter(Boolean).join(' ')
  if (q.length < 2) throw new Error('Type at least two letters of a place’s name.')
  if (q.length > 200) throw new Error('That is too long for a place’s name.')
  const key = q.toLowerCase()
  const had = kept.get(key)
  if (had) return had
  const wait = Math.min(GAP_MS, last + GAP_MS - Date.now())
  if (wait > 0) await new Promise((r) => setTimeout(r, wait))
  last = Date.now()
  let r: Response
  try {
    const ctl = new AbortController()
    const t = setTimeout(() => ctl.abort(), 12000)
    r = await fetch(`${URL}?${new URLSearchParams({ q, format: 'jsonv2', limit: '6' }).toString()}`,
      { headers: { 'User-Agent': UA, 'Accept-Language': 'en' }, signal: ctl.signal }).finally(() => clearTimeout(t))
  } catch {
    throw new Error('Could not reach the place search. It needs the internet.')
  }
  if (r.status === 429) throw new Error('The place search is busy. Try again in a minute.')
  if (!r.ok) throw new Error(`The place search could not answer (${r.status}).`)
  const got: unknown = await r.json().catch(() => [])
  const places: Place[] = []
  for (const x of Array.isArray(got) ? got : []) {
    const lat = Number(x?.lat), lon = Number(x?.lon)
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue
    const p: Place = { name: String(x.display_name ?? x.name ?? '').slice(0, 300), lat, lon }
    const bb = Array.isArray(x.boundingbox) ? x.boundingbox.map(Number) : []
    if (bb.length === 4 && bb.every(Number.isFinite)) p.bbox = [bb[2], bb[0], bb[3], bb[1]]   // south,north,west,east → w,s,e,n
    places.push(p)
  }
  kept.set(key, places)
  if (kept.size > 100) kept.delete(kept.keys().next().value as string)
  return places
}
