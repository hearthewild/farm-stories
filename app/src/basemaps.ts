// Map backgrounds. The farm's own layers are drawn on top of whichever one is
// chosen. "Plain" and "Satellite" work with no internet; "Map" is online.
//
// Licences (checked 2026-12-09):
// - Map: OpenFreeMap, built from OpenStreetMap data (ODbL). Free, no key, any
//   use allowed, credit shown on the map.
// - Satellite: the farm's own Sentinel-2 pictures (EU Copernicus, free for
//   any use, commercial included, with the credit line), read and kept by the
//   engine (engine/farmstories/satellite.py) and shown from the farm folder.
//   A new clear picture about every month, so it stays current; each dot is
//   10 m, so it shows fields, groves and water, not single trees. No key, no
//   account. Esri imagery was dropped on 2026-12-09: years old and needing a
//   key renewed every year.
// - Drone photo: the farm's own drone flights (orthophoto GeoTIFFs from
//   OpenDroneMap, WebODM or any drone-mapping app), imported on Land over time,
//   cut to the farm and kept in the farm folder (engine/farmstories/drone.py).
//   A few centimetres a dot: single trees, beds and paths. The farm's own
//   pictures, so no licence or key; every flight is kept, newest shown.
// - Never Google or Bing tiles: their terms forbid use outside their own apps.
import type * as maplibregl from 'maplibre-gl'
import { useEffect, useState } from 'react'
import { getSatellite, satelliteImage, type Settings } from './farm'
import { DRONE_CHANGED, flightImage, getDrone, niceDay, type Flight } from './map/drone'

export type Basemap = 'plain' | 'map' | 'satellite' | 'drone'

/** How the farm's own layers should look over a background: over either kind of photo they go see-through. */
export const lookOf = (b: Basemap): 'plain' | 'map' | 'satellite' => (b === 'drone' ? 'satellite' : b)

export const PAPER = '#f6f1e7'

const PLAIN: maplibregl.StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#efe8da' } }],
}

const OPENFREEMAP = 'https://tiles.openfreemap.org/styles/liberty'

/** One of the farm's kept satellite pictures, placed on the map by its four corners. */
export type SatPicture = { url: string; date: string; corners: [number, number][]; attribution: string }

export function satelliteStyle(p: SatPicture): maplibregl.StyleSpecification {
  return {
    version: 8,
    sources: {
      sat: { type: 'image', url: p.url, coordinates: p.corners as [[number, number], [number, number], [number, number], [number, number]] },
    },
    layers: [
      { id: 'bg', type: 'background', paint: { 'background-color': '#2b3326' } },
      { id: 'sat', type: 'raster', source: 'sat', paint: { 'raster-resampling': 'linear', 'raster-fade-duration': 0 } },
    ],
  }
}

/** A drone flight's picture: see-through outside the farm and its margin, so the satellite picture (when there is
 * one) shows the land around it. */
export function droneStyle(p: SatPicture, around?: SatPicture | null): maplibregl.StyleSpecification {
  const under = around ? satelliteStyle(around) : { version: 8 as const, sources: {}, layers: [{ id: 'bg', type: 'background' as const, paint: { 'background-color': '#2b3326' } }] }
  return {
    ...under,
    sources: { ...under.sources, drone: { type: 'image', url: p.url, coordinates: p.corners as [[number, number], [number, number], [number, number], [number, number]] } },
    layers: [...under.layers, ...(around ? [{ id: 'sat-dim', type: 'background' as const, paint: { 'background-color': '#000', 'background-opacity': 0.25 } }] : []),
      { id: 'drone', type: 'raster', source: 'drone', paint: { 'raster-resampling': 'linear', 'raster-fade-duration': 0 } }],
  }
}

export function baseStyle(b: Basemap, sat?: SatPicture | null, drone?: SatPicture | null): maplibregl.StyleSpecification | string {
  if (b === 'map') return OPENFREEMAP
  if (b === 'satellite' && sat) return satelliteStyle(sat)
  if (b === 'drone' && drone) return droneStyle(drone, sat)
  return PLAIN
}

const waitWords = (lost: boolean, asking: boolean) => lost ? 'The pictures could not be read just now.' : asking ? 'Getting the pictures…' : ''

export type SatPictures = { list: { date: string; picture: string; cloud: number }[]; corners: [number, number][] | null; attribution: string }

/** Goes up every 15 seconds while `lost`: what could not be read is asked for again by itself. */
export function useAgain(lost: boolean): number {
  const [n, setN] = useState(0)
  useEffect(() => {
    if (!lost) return
    const t = window.setTimeout(() => setN((x) => x + 1), 15_000)
    return () => window.clearTimeout(t)
  }, [lost, n])
  return n
}

/** The farm's kept satellite pictures (newest last), and the one to show: the newest clear one (5% cloud or less) on or
 * before `on`, else of all; when none is clear, the newest. Null while loading or when none have been fetched yet (Land over time fetches them). */
export function useSatellite(settings: Settings, on?: string | null): { pics: SatPictures | null; picture: SatPicture | null; wait: string } {
  const [lost, setLost] = useState(false)
  const [pics, setPics] = useState<SatPictures | null>(null)
  const [picture, setPicture] = useState<SatPicture | null>(null)
  const again = useAgain(lost)
  useEffect(() => { setPics(null); setPicture(null); setLost(false) }, [settings.address, settings.code])      // eslint-disable-line react-hooks/set-state-in-effect -- another farm: never the one before's land
  useEffect(() => {
    let live = true
    getSatellite(settings).then((s) => {
      if (!live) return
      const list = s.scenes.filter((x) => x.picture).map((x) => ({ date: x.date, picture: x.picture, cloud: Number(x.cloud ?? 0) }))
      setPics({ list, corners: s.corners ?? null, attribution: s.attribution }); setLost(false)
    }).catch(() => live && setLost(true))
    return () => { live = false }
  }, [settings, again])
  const pick = (() => {
    if (!pics?.list.length || !pics.corners) return null
    const before = on ? pics.list.filter((x) => x.date <= on) : []
    const from = before.length ? before : pics.list
    return [...from].reverse().find((x) => x.cloud <= 5) ?? from[from.length - 1]
  })()
  useEffect(() => {
    if (!pick || !pics?.corners) { setPicture(null); return }
    let live = true
    satelliteImage(settings, pick.picture).then((url) => {
      if (live) { setPicture({ url, date: pick.date, corners: pics.corners!, attribution: 'Satellite: ' + pics.attribution }); setLost(false) }
    }).catch(() => { if (live) { setPicture(null); setLost(true) } })
    return () => { live = false }
  }, [settings, pick?.picture, pics]) // eslint-disable-line react-hooks/exhaustive-deps
  return { pics, picture, wait: waitWords(lost, !pics || (!!pick && !picture)) }
}

const FLIGHT_KEY = 'farmstories.droneflight'

/** The farm's drone flights (oldest first) and the one to show: the one chosen on the map if it is still kept, or
 * with `on` (the map's time slider) the newest flown on or before that day; else the newest. */
/** A number that goes up whenever drone flights or elevation change anywhere in the app. */
export function useDroneTick(): number {
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const f = () => setTick((t) => t + 1)
    window.addEventListener(DRONE_CHANGED, f)
    return () => window.removeEventListener(DRONE_CHANGED, f)
  }, [])
  return tick
}

export function useDrone(settings: Settings, on?: string | null): {
  flights: Flight[]; flight: Flight | null; picture: SatPicture | null; choose: (id: string) => void; wait: string
} {
  const rev = useDroneTick()
  const [flights, setFlights] = useState<Flight[]>([])
  const [state, setState] = useState<'asking' | 'here' | 'lost'>('asking')
  const [chosen, setChosen] = useState<string | null>(() => { try { return localStorage.getItem(FLIGHT_KEY) } catch { return null } })
  const [picture, setPicture] = useState<SatPicture | null>(null)
  const again = useAgain(state === 'lost')
  useEffect(() => { setFlights([]); setPicture(null); setState('asking') }, [settings.address, settings.code])      // eslint-disable-line react-hooks/set-state-in-effect
  useEffect(() => {
    let live = true
    getDrone(settings).then((d) => { if (live) { setFlights(d.flights); setState('here') } }).catch(() => live && setState('lost'))
    return () => { live = false }
  }, [settings, rev, again])
  const flight = (() => {
    if (!flights.length) return null
    if (on) return [...flights].reverse().find((f) => f.date <= on) ?? flights[0]
    return flights.find((f) => f.id === chosen) ?? flights[flights.length - 1]
  })()
  useEffect(() => {
    if (!flight) { setPicture(null); return }
    let live = true
    flightImage(settings, flight).then((url) => {
      if (live) { setPicture({ url, date: flight.date, corners: flight.corners, attribution: `Drone photo: your flight, ${niceDay(flight.date)}` }); setState('here') }
    }).catch(() => { if (live) { setPicture(null); setState('lost') } })
    return () => { live = false }
  }, [settings, flight?.id, flight?.imported, flights]) // eslint-disable-line react-hooks/exhaustive-deps
  const choose = (id: string) => { setChosen(id); try { localStorage.setItem(FLIGHT_KEY, id) } catch { /* private window */ } }
  return { flights, flight, picture, choose, wait: waitWords(state === 'lost', state === 'asking' || (!!flight && !picture)) }
}
