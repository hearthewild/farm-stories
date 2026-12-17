import { serveCommand } from './lib/paths'
import { ask, AskHost } from './lib/ask'
import { startMoney, useMoney } from './lib/money'
import { SettingsPanel } from './Settings'
import { FarmSwitch } from './FarmSwitch'
import { WhereFarm } from './WhereFarm'
import { CopyBand, SendHome, ServerConnect } from './ServerHome'
import { NewFarm } from './NewFarm'
import { hasHost, hostDemo, hostPick, hostStart, hostStatus, SERVER, type FarmHost } from './lib/farmhost'
import { AssetsPage } from './Assets'
import { HarvestPage, LabourPage, NurseryPage, StockPage } from './FarmWork'
import { IrrigationPage } from './Irrigation'
import { BudgetPage } from './Budget'
import { AnimalsPage } from './Animals'
import { CompostPage } from './Compost'
import { SoilPage } from './Soil'
import { PapersPage } from './Papers'
import { KindHost } from './Kind'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as maplibregl from 'maplibre-gl'
// MapLibre 6 runs map work in a separate worker file. Bundle it explicitly so
// the packaged desktop app (no dev server, no internet) can load it.
import mapWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { RecentChanges, UndoHost } from './Changes'
import { isNews, type Stamp } from './lib/news'
import { getUnits, said, unitsChosen } from './lib/units'
import { answerItem, editPlant, farmStamp, getLocation, giveNames, loadFarm, loadSettings, localZone, nameIdeas, NotSaved, saveLocation, saveSettings, shareLength, type Settings, type ShapeRef } from './farm'
import { Home } from './Home'
import { JournalView } from './Journal'
import { Nature } from './Nature'
import { MyFarm } from './MyFarm'
import { Reports } from './Reports'
import { PageGuard } from './lib/PageGuard'
import { Photo } from './Photo'
import { KIND_LABEL, describe } from '../../shared/storyWords'
import { AddMoment, Growth, JOBS, latestHealth, PlantEdit, removable, takeOut } from './plant/PlantTools'
import { fullName, tagOf } from './lib/plantName'
import { BirdFriendlyCard } from './plant/BirdFriendly'
import { PlanPage } from './Plan'
import { WeatherPage } from './Weather'
import { CertsPage } from './Certs'
import { MoneyPage } from './Money'
import { StoryPage } from './Story'
import { ORDER, Sidebar, TITLES, Toolbar, type View } from './Sidebar'
import './shell.css'
import { PlannerPage } from './Planner'
import { WaterPage } from './Water'
import { LandOverTime } from './LandOverTime'
import { Solar } from './Solar'
import { Switches } from './Switches'
import { Talk } from './Talk'
import { FarmMap, type PlantAct } from './map/FarmMap'
import type { Look } from './Sidebar'
import { setTextSize, stepTextSize } from './lib/textsize'
import type { FarmData, JournalItem, NameIdea, Planting, Theme } from './types'
import { kindKey, plantsIn } from './years'

type Pick = { item: string; summary: string; kind: string; count: number; area: string | null; candidates: string[]; chosen: string[] }

maplibregl.setWorkerUrl(mapWorkerUrl)

const byWords = new Intl.Collator(undefined, { numeric: true })

function niceDate(d: string): string {
  const t = new Date(d.length === 10 ? d + 'T00:00:00' : d)
  return isNaN(t.getTime()) ? d : t.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

/** How long it has lived here, as a big figure and a caption. */
/** How long it has been on the farm; for a plant that died or was taken out, how long it lived here. */
function age(planted: string | null, ended?: string | null): { big: string; small: string } | null {
  if (!planted) return null
  const p = new Date(planted.slice(0, 10) + 'T00:00:00')
  if (isNaN(p.getTime())) return null
  const end = ended ? new Date(ended.slice(0, 10) + 'T00:00:00') : null
  const now = end && !isNaN(end.getTime()) ? end : new Date()
  const was = !!end && !isNaN(end.getTime())
  const months = Math.max(0, (now.getFullYear() - p.getFullYear()) * 12 + now.getMonth() - p.getMonth())
  if (months < 1) return was ? { big: '<1', small: 'month on the farm' } : { big: 'New', small: 'planted this month' }
  const on = was ? 'it had on the farm' : 'on the farm'
  if (months < 12) return { big: String(months), small: `${months === 1 ? 'month' : 'months'} ${on}` }
  const y = Math.floor(months / 12)
  const half = months % 12 >= 6
  return { big: half ? `${y}½` : String(y), small: `${y === 1 && !half ? 'year' : 'years'} ${on}` }
}

function NamePicker({ uid, p, support, settings, onNamed }: {
  uid: string; p: Planting; support: Planting | null; settings: Settings; onNamed: () => void
}) {
  const [themes, setThemes] = useState<Theme[]>([])
  const [theme, setTheme] = useState('')
  const [shuffle, setShuffle] = useState(0)
  const [ideas, setIdeas] = useState<NameIdea[]>([])
  const [own, setOwn] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let on = true
    nameIdeas(settings, uid, theme, shuffle)
      .then((r) => { if (on) { setIdeas(r.ideas); setThemes(r.themes); setErr('') } })
      .catch((e: Error) => on && setErr(e.message))
    return () => { on = false }
  }, [uid, theme, shuffle, settings])

  const save = async (name: string, pairWith?: string) => {
    if (!name.trim()) return
    setBusy(true)
    try {
      const list = [{ planting: uid, label: tagOf(p), name: name.trim() }]
      if (pairWith && p.support_uid && support && !support.nickname)
        list.push({ planting: p.support_uid, label: tagOf(support), name: pairWith })
      await giveNames(settings, list)
      setOwn('')
      onNamed()
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="naming">
      <h3>{p.nickname ? 'A new name?' : `Give ${tagOf(p)} a name`}</h3>
      <div className="themes" role="radiogroup" aria-label="Name theme">
        {[{ id: '', title: 'Surprise me' }, ...themes].map((t) => (
          <button key={t.id} role="radio" aria-checked={theme === t.id}
            className={theme === t.id ? 'chip on' : 'chip'} onClick={() => { setTheme(t.id); setShuffle(0) }}>
            {t.title}
          </button>
        ))}
      </div>
      <div className="ideas">
        {ideas.map((i) => (
          <button key={i.name} className="idea" disabled={busy} onClick={() => save(i.name, i.pair_with)}>
            <span className="idea-name">{i.name}</span>
            {i.pair_with && support && !support.nickname && <span className="idea-pair">and its tree, {i.pair_with}</span>}
            {i.pair_with && support?.nickname && <span className="idea-pair">to go with {support.nickname}</span>}
            <span className="idea-means">{i.means}</span>
          </button>
        ))}
      </div>
      <div className="naming-row">
        <button className="ghost" onClick={() => setShuffle((n) => n + 1)} disabled={busy}>More ideas</button>
        <form onSubmit={(e) => { e.preventDefault(); save(own) }}>
          <input value={own} onChange={(e) => setOwn(e.target.value)} placeholder="Or your own name" maxLength={40} aria-label="Your own name" />
          <button className="solid" disabled={busy || !own.trim()}>Name it</button>
        </form>
      </div>
      {err && <p className="err">{err}</p>}
    </section>
  )
}

export default function App() {
  // The map itself lives in map/FarmMap.tsx; this keeps a handle on it to show the trees to pick from.
  const mapRef = useRef<maplibregl.Map | null>(null)
  const [settings, setSettings] = useState<Settings>(loadSettings)
  const [data, setData] = useState<FarmData | null>(null)
  const [live, setLive] = useState(false)
  // a farm with no time zone yet takes this computer's, once (Settings › Location changes it): its days then follow
  // the farmer's clock, not India's. Only in the desktop app, where the farm lives with the farmer.
  useEffect(() => {
    if (!live || !hasHost()) return
    getLocation(settings).then((l) => { const z = localZone(); if (!l.timezone && z) return saveLocation(settings, { timezone: z }) }).catch(() => {})
    startMoney(settings, localZone()).catch(() => {})
  }, [live, settings])
  // a change the farm didn't take, on a page that has no words for it: say so here, never leave it looking saved
  useEffect(() => {
    const on = (e: PromiseRejectionEvent) => {
      if (!(e.reason instanceof NotSaved)) return
      e.preventDefault(); void ask(`That was not saved. ${e.reason.message}`, 'OK')
    }
    window.addEventListener('unhandledrejection', on)
    return () => window.removeEventListener('unhandledrejection', on)
  }, [])
  const [host, setHost] = useState<FarmHost | null>(null)
  const [opening, setOpening] = useState('')
  const [hostTick, setHostTick] = useState(0)
  // The desktop app hasn't heard yet whether its farm is running: show "Opening your farm…" rather than an error
  // from trying to load a farm that hasn't started (that error used to flash on every opening).
  const [hostKnown, setHostKnown] = useState(!hasHost())
  const [loading, setLoading] = useState(false)
  // The desktop app runs the farm itself: start the last farm on opening, and connect to it with its own code.
  const useHost = useCallback((h: FarmHost) => {
    setHost(h); setHostKnown(true); setOpening(''); setHostTick((n) => n + 1)
    if (h.running && h.code) setSettings((old) => {
      if (old.address === h.address && old.code === h.code) return old
      const s = { ...old, address: h.address, code: h.code! }; saveSettings(s); return s
    })
  }, [])
  const openFarm = useCallback((path?: string) => {
    if (!hasHost()) return
    setOpening(path ?? 'last')
    hostStart(path).then(useHost).catch((e: Error) => { setOpening(''); setLoadErr(e.message) })
  }, [useHost])
  // The made-up demo farm (nothing in it is real): made the first time, then opened like any farm file.
  const openDemo = useCallback(() => {
    if (!hasHost()) return
    setOpening('demo')
    hostDemo().then(useHost).catch((e: Error) => { setOpening(''); setLoadErr(e.message) })
  }, [useHost])
  useEffect(() => {
    if (!hasHost()) return
    hostStatus().then((h) => { setHostKnown(true); if (h.running) useHost(h); else openFarm() }).catch(() => setHostKnown(true))
  }, [useHost, openFarm])
  const [loadErr, setLoadErr] = useState('')
  const [showSettings, setShowSettings] = useState(false)
  const [settingsAt, setSettingsAt] = useState<string | undefined>()
  useEffect(() => {   // any page can open Settings at a section (openSettings('ai'))
    const f = (e: Event) => { setSettingsAt(String((e as CustomEvent).detail || '')); setShowSettings(true) }
    window.addEventListener('farmstories:settings', f); return () => window.removeEventListener('farmstories:settings', f)
  }, [])
  // the farm on the server (docs/SELF-HOSTING.md): connecting to it, and sending a farm here back to it
  const [serverSheet, setServerSheet] = useState<'' | 'connect' | 'send' | 'new'>('')
  // undo for the whole app: Recent changes, and a page re-read after an undo so it shows what was put back
  const [showChanges, setShowChanges] = useState(false)
  const [pageTick, setPageTick] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [searching, setSearching] = useState(false)   // the box has the cursor: its matches show
  const [renaming, setRenaming] = useState(false)
  // the plant panel's open form: change its details, add to its story, or add a height
  const [plantMode, setPlantMode] = useState<null | 'edit' | 'add' | 'height'>(null)
  // a plant only farmOS knew of, ticked off after a look on the ground
  const [checking, setChecking] = useState<'' | 'here' | 'gone'>('')
  const [checkErr, setCheckErr] = useState('')
  // a right-click on the map can open a plant straight into a form: it waits here until the plant is chosen
  const pendingMode = useRef<null | 'edit' | 'add' | 'height'>(null)
  useEffect(() => { setPlantMode(pendingMode.current); pendingMode.current = null; setCheckErr('') }, [selected])
  // plants opened lately, newest first, kept between visits
  const [recent, setRecent] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem('farmstories.recentplants') ?? '[]') } catch { return [] } })
  useEffect(() => {
    if (!selected) return
    setRecent((r) => { const n = [selected, ...r.filter((u) => u !== selected)].slice(0, 8); localStorage.setItem('farmstories.recentplants', JSON.stringify(n)); return n })
  }, [selected])
  // "Record a harvest" for a plant: the Harvests page opens its form with the plant filled in
  const [harvestFor, setHarvestFor] = useState<string | null>(null)
  const plantAct = useCallback((uid: string, act: PlantAct) => {
    if (act === 'harvest') { setHarvestFor(uid); setView('harvest'); return }
    if (act === 'name') { setSelected(uid); setRenaming(true); setView('map'); return }
    if (uid === selected) { setPlantMode(act); return }
    pendingMode.current = act
    setSelected(uid); setRenaming(false); setView('map')
  }, [selected])
  const [view, setView] = useState<View>('home')
  // Answering "which trees?" by tapping them on the map.
  const [pick, setPick] = useState<Pick | null>(null)
  const pickRef = useRef<Pick | null>(null)
  useEffect(() => { pickRef.current = pick }, [pick])
  const [pickErr, setPickErr] = useState('')
  // An area, line or point chosen on the map (its panel replaces the plant's story).
  const [shape, setShape] = useState<ShapeRef | null>(null)
  useEffect(() => { if (selected) setShape(null) }, [selected])
  const pickTap = useCallback((u: string) => {
    const pk = pickRef.current
    if (!pk) return
    if (!pk.candidates.includes(u)) { setPickErr(`That one isn't a free ${pk.kind.toLowerCase()}. Tap one with a green ring.`); return }
    setPickErr('')
    setPick({ ...pk, chosen: pk.chosen.includes(u) ? pk.chosen.filter((x) => x !== u) : [...pk.chosen, u] })
  }, [])
  const choosePlant = useCallback((uid: string | null) => { setSelected(uid); setRenaming(false) }, [])
  const [journalKey, setJournalKey] = useState(0)
  // Light, dark, or auto (follows the computer's setting). Remembered on this computer. The CSS still calls the two
  // looks "farm" (light paper) and "forest" (dark green).
  const [look, setLook] = useState<Look>(() => {
    const v = localStorage.getItem('farmstories.look')
    return v === 'forest' || v === 'dark' ? 'dark' : v === 'farm' || v === 'light' ? 'light' : 'auto'
  })
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => { document.documentElement.dataset.look = (look === 'auto' ? mq.matches : look === 'dark') ? 'forest' : 'farm' }
    apply(); localStorage.setItem('farmstories.look', look)
    if (look !== 'auto') return
    mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [look])
  const searchRef = useRef<HTMLInputElement>(null)
  // Keyboard, like a Mac app: Cmd-1..9 pages, Cmd-F find a plant, Cmd-, settings.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey)) return
      // Cmd-plus / Cmd-minus / Cmd-0: bigger, smaller or standard text (Settings › Text size)
      if (e.key === '=' || e.key === '+') { e.preventDefault(); stepTextSize(1); return }
      if (e.key === '-') { e.preventDefault(); stepTextSize(-1); return }
      if (e.key === '0') { e.preventDefault(); setTextSize(1); return }
      const n = Number(e.key)
      if (n >= 1 && n <= ORDER.length) { e.preventDefault(); setView(ORDER[n - 1]) }
      else if (e.key === 'f') { e.preventDefault(); searchRef.current?.focus() }
      else if (e.key === ',') { e.preventDefault(); setShowSettings(true) }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])

  // Another farm: nothing of the one before may stay, above all on the map, which is kept open behind the other pages.
  // Its Undo went to the new farm's changes, and a drawing begun on one farm was saved into the other.
  const farmKey = `${settings.address}|${settings.code}`
  const [farmOnShow, setFarmOnShow] = useState(farmKey)
  const newestFarm = useRef(farmKey)
  useEffect(() => { newestFarm.current = farmKey }, [farmKey])
  // The map is made when it is first opened (building it behind Home held every opening up), and then kept.
  const [mapFor, setMapFor] = useState('')
  const mapKey = `${farmKey}|${hostTick}`      // a farm opened again too: a backup put back has the same code, and the Undo of the file before must not reach it
  if (view === 'map' ? mapFor !== mapKey : mapFor && !data) setMapFor(view === 'map' ? mapKey : '')
  if (farmOnShow !== farmKey) { setFarmOnShow(farmKey); setData(null); setPick(null); setPickErr(''); setSelected(null); setShape(null) }

  // The desktop app loads its farm only once it has started it; before that a try finds nothing there.
  const hostUp = !hasHost() || !!host?.running
  const shownFarm = useRef('')
  const touched = useRef(false)                  // has anyone used the open page (below)
  const [news, setNews] = useState(false)
  // The open page is to ask again with the farm's news: in the same moment the farm's data comes. Home reads the farm at
  // a new data and at new settings, so one after the other had the farm work out every one of its cards twice.
  const askWithData = useRef(false)
  const [askAgain, setAskAgain] = useState(0)
  const refresh = useCallback(() => {
    if (!hostUp) return
    const key = JSON.stringify([settings, hostTick])
    const tellPage = () => {
      if (!askWithData.current) return
      askWithData.current = false
      if (touched.current) setNews(true); else setAskAgain((n) => n + 1)      // used while the farm was being read
    }
    setLoading(true)
    loadFarm(settings)
      .then((r) => {
        if (newestFarm.current !== `${settings.address}|${settings.code}`) return      // another farm was opened meanwhile
        setData(r.data); setLive(r.live); setLoadErr(''); shownFarm.current = key; tellPage()
      })
      // out of reach for a moment (a server over a weak line): the farm on the screen stays, with a word about it
      .catch((e: Error) => {
        if (newestFarm.current !== `${settings.address}|${settings.code}`) return
        if (shownFarm.current !== key) setData(null); setLoadErr(e.message); tellPage()
      })
      .finally(() => setLoading(false))
  }, [settings, hostTick, hostUp])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(refresh, [refresh])
  // Feet or metres, chosen here, is told to the farm for its phones: on a change, and once for a choice made before 16 Dec
  const farmLength = data?.length
  useEffect(() => {
    if (!live) return
    let told = farmLength
    const tell = () => { const l = getUnits().length; if (l !== told) { told = l; shareLength(settings, l).catch(() => { told = undefined }) } }
    if (!farmLength && unitsChosen()) tell()
    window.addEventListener('units', tell)
    return () => window.removeEventListener('units', tell)
  }, [live, settings, farmLength])
  // News from elsewhere (the copy's, a phone's sync, another computer) reloads the open page only while nobody has used
  // it. One that was clicked, typed in or scrolled stays as it is, with a button to load the news: a reload builds the
  // page afresh, and closed "Arrange" (and would lose a half-filled form or a report's choices) (15 Dec).
  useMoney(settings, hostUp)       // asked for at once: every page shows its amounts in the farm's own money
  const reload = useCallback(() => { touched.current = false; setNews(false); setPageTick((t) => t + 1) }, [])
  // A page nobody has used keeps what it shows while it asks again: its settings are new to it, so every page's own
  // loading runs once more, and the numbers stay until the new ones are here (16 Dec: Home went blank at each news).
  const pageSettings = useMemo(() => ({ ...settings }), [settings, askAgain])   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { touched.current = false; askWithData.current = false; setNews(false) }, [view, farmKey])   // eslint-disable-line react-hooks/set-state-in-effect
  useEffect(() => {
    const touch = (e: Event) => { if (e.target instanceof Element && e.target.closest('.content') && !e.target.closest('.farm-news')) touched.current = true }
    const kinds = ['pointerdown', 'click', 'keydown', 'input', 'wheel', 'touchmove'] as const
    for (const k of kinds) document.addEventListener(k, touch, { capture: true, passive: true })
    return () => { for (const k of kinds) document.removeEventListener(k, touch, { capture: true }) }
  }, [])
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ news?: boolean; asked?: boolean }>).detail
      const tell = d?.news && view !== 'map'   // the map redraws from the data
      if (tell && !touched.current) askWithData.current = true
      refresh()
      if (tell && touched.current) { if (d.asked) reload(); else setNews(true) }
    }
    window.addEventListener('farmstories-copied', on)
    return () => window.removeEventListener('farmstories-copied', on)
  }, [refresh, reload, view])
  // Changes made elsewhere show without restarting: every 15 s, and when the window comes back to the front, the newest
  // changes are asked. This window's own saves are known by their number (the engine's X-Change), not by timing.
  const seen = useRef<Stamp | null>(null)
  useEffect(() => {
    if (!live) return
    let stop = false, saved = false, busy = false
    const own = new Set<number>()
    const look = async () => {
      if (busy) return
      busy = true
      try {
        let now = await farmStamp(settings)
        if (seen.current && isNews(seen.current, now, own, saved)) {
          // a save of our own may be on the farm before its answer is here: look once more before calling it news
          await new Promise((ok) => setTimeout(ok, 1500))
          now = await farmStamp(settings)
          if (!stop && isNews(seen.current, now, own, saved)) window.dispatchEvent(new CustomEvent('farmstories-copied', { detail: { news: true } }))
        }
        if (!stop) { seen.current = now; saved = false }
      } catch { /* the farm is out of reach: the next look asks again */ } finally { busy = false }
    }
    const mine = (e: Event) => { own.add((e as CustomEvent<{ id: number }>).detail.id); saved = true }
    const tick = () => { if (document.visibilityState === 'visible') void look() }
    void look()
    const t = window.setInterval(tick, 15000)
    window.addEventListener('focus', tick)
    window.addEventListener('farmstories-change', mine)
    return () => { stop = true; window.clearInterval(t); window.removeEventListener('focus', tick); window.removeEventListener('farmstories-change', mine) }
  }, [live, settings])
  // the map draws itself again from the data; starting it afresh would lose the place and the zoom
  const afterUndo = useCallback(() => { refresh(); if (view !== 'map') setPageTick((t) => t + 1) }, [refresh, view])
  const checkPlant = async (how: 'here' | 'gone') => {
    if (!selected) return
    setChecking(how); setCheckErr('')
    try { await editPlant(settings, selected, { checked: how }); refresh() }
    catch (e) { setCheckErr((e as Error).message) } finally { setChecking('') }
  }

  const plantings = useMemo(() => data?.['plantings.json'] ?? {}, [data])

  const byName = useMemo(() => {
    const m: Record<string, string> = {}
    for (const [uid, p] of Object.entries(plantings)) {
      if (p.status !== 'alive') continue
      if (p.label) m[tagOf(p)] = uid
      if (p.nickname) m[fullName(p)] = uid
    }
    return m
  }, [plantings])

  const spotOf = useMemo(() => {
    const m: Record<string, [number, number]> = {}
    for (const f of data?.['spots.geojson'].features ?? []) {
      const uid = f.properties.planting_uid
      if (uid && f.geometry.type === 'Point') m[String(uid)] = f.geometry.coordinates.slice(0, 2) as [number, number]
    }
    return m
  }, [data])


  const startPick = (it: JournalItem) => {
    if (!it.pick) return
    const kind = it.pick.kind.toLowerCase()
    const busy = new Set(Object.values(plantings).filter((x) => x.support_uid && (x.status === 'alive' || x.status === 'planned')).map((x) => x.support_uid!))
    const candidates = Object.entries(plantings)
      .filter(([u, x]) => x.status === 'alive' && (x.common_name ?? '').toLowerCase() === kind && !busy.has(u) && spotOf[u])
      .map(([u]) => u)
    setSelected(null); setPickErr('')
    setPick({ item: it.uid, summary: it.summary, kind: it.pick.kind, count: it.pick.count, area: it.pick.area, candidates, chosen: [] })
    setView('map')
    if (candidates.length) {
      const b = new maplibregl.LngLatBounds()
      for (const u of candidates) b.extend(spotOf[u])
      // After the map has its size (it was hidden, or not made yet), show all the free trees.
      setTimeout(() => { const map = mapRef.current; map?.resize(); map?.fitBounds(b, { padding: { top: 170, bottom: 60, left: 60, right: 60 }, maxZoom: 19, duration: 0 }) }, 60)
    }
  }

  const finishPick = async () => {
    if (!pick) return
    try {
      await answerItem(settings, pick.item, 'pick', pick.chosen)
      setPick(null); setPickErr(''); refresh(); setJournalKey((k) => k + 1); setView('journal')
    } catch (e) { setPickErr((e as Error).message) }
  }


  const openPlant = (uid: string) => { setSelected(uid); setRenaming(false); setView('map') }
  /** Open the map on one shape (a pipeline, zone or valve from the Watering page), chosen and in view. */
  const [fitTo, setFitTo] = useState<ShapeRef | null>(null)
  const fitTries = useRef(0)
  const showShape = (r: ShapeRef) => { setSelected(null); setShape(r); setView('map'); setFitTo(r) }
  useEffect(() => {     // fly to it once the map's data has it (a shape just added shows after the next load)
    if (!fitTo) return
    const f = data?.[`${fitTo.table}.geojson` as 'areas.geojson']?.features.find((x) => x.properties?.uid === fitTo.uid)
    if (!f) { if (fitTries.current++ < 2) refresh(); else setFitTo(null); return }
    fitTries.current = 0
    const xs: number[] = [], ys: number[] = []
    const walk = (c: unknown): void => { if (Array.isArray(c) && typeof c[0] === 'number') { xs.push(c[0] as number); ys.push(c[1] as number) } else if (Array.isArray(c)) c.forEach(walk) }
    walk((f.geometry as { coordinates: unknown }).coordinates)
    setFitTo(null)
    if (xs.length) setTimeout(() => mapRef.current?.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: 160, maxZoom: 20, duration: 700 }), 150)
  }, [fitTo, data])   // eslint-disable-line react-hooks/exhaustive-deps

  // Every plant whose name, kind or number has the words typed, best first (a name that starts with them).
  const allHits = useMemo(() => {
    const t = query.trim().toLowerCase()
    if (!t) return []
    const words = t.split(/\s+/)
    // plants that died or were taken out come last, and say so: their story is still there to read (16 Dec)
    const ended = Object.entries(plantings).filter(([, p]) => p.status !== 'alive' && (p.label || p.nickname)).map(([uid, p]): [string, string, string] =>
      [p.nickname ? fullName(p) : tagOf(p), uid, [p.status === 'dead' ? 'died' : p.status === 'removed' ? 'taken out' : String(p.status), p.status === 'planned' ? '' : String(p.ended_on ?? '').slice(0, 4)].filter(Boolean).join(' ')])
    return [...Object.entries(byName).map(([n, uid]): [string, string, string] => [n, uid, '']), ...ended].filter(([n]) => words.every((w) => n.toLowerCase().includes(w)))
      .map((x) => [x, Number(!!x[2]), Number(!x[0].toLowerCase().startsWith(t))] as const)
      .sort(([a, end1, off1], [b, end2, off2]) => end1 - end2 || off1 - off2 || byWords.compare(a[0], b[0])).map(([x]) => x)
  }, [query, byName, plantings])
  const hits = allHits.slice(0, 8)
  const hitsMore = allHits.length - hits.length
  const pickHit = (uid: string) => { setQuery(''); openPlant(uid) }

  // typing only lists what matches: "Pepper #1" is also the start of "Pepper #14" (Enter or a click opens one)
  const search = setQuery


  const stats = useMemo(() => {
    // the one rule for every page: a row of several plants counts each; one kind per scientific name
    const alive = Object.values(plantings).filter((x) => x.status === 'alive')
    const sum = (xs: typeof alive) => xs.reduce((n, x) => n + plantsIn(x), 0)
    return {
      alive: sum(alive),
      species: new Set(alive.map(kindKey)).size,
      named: alive.filter((x) => x.nickname).length,
      unnamed: sum(alive.filter((x) => !x.nickname)),
      climbing: sum(alive.filter((x) => x.support_uid)),
    }
  }, [plantings])

  const serverSheets = serverSheet === 'connect'
    ? <ServerConnect host={host} onClose={() => setServerSheet('')} onDone={(h) => { setServerSheet(''); useHost(h) }} />
    : serverSheet === 'send' && host?.path
      ? <SendHome settings={settings} path={host.path} onClose={() => setServerSheet('')} onDone={(h) => { setServerSheet(''); useHost(h) }} />
      : serverSheet === 'new'
        ? <NewFarm onClose={() => setServerSheet('')} onDone={(h) => { setServerSheet(''); setShowSettings(false); useHost(h) }} />
        : null
  const settingsSheet = showSettings && (
    <SettingsPanel settings={settings} reached={!!data && !loadErr} host={host} onOpenFarm={openFarm} onNewFarm={() => setServerSheet('new')} onClose={() => { setShowSettings(false); setSettingsAt(undefined) }} start={settingsAt}
      onSave={(s) => { saveSettings(s); setSettings(s) }} />
  )

  if (!data)
    return (
      <div className="welcome">
        <span className="mark" aria-hidden>❦</span>
        <h1>Farm Stories</h1>
        <p className="lede">Every plant on your farm has a story. Let's open yours.</p>
        {hasHost() ? <>
          {opening || !hostKnown || (loading && !loadErr) ? <p className="hint welcome-wait"><span className="spin" aria-hidden /> {opening === 'demo' ? 'Opening the demo farm (the first time it is made, which takes a few seconds)…' : 'Opening your farm…'}</p>
            : host?.error ? <p className="err">{host.error}</p>
            : !host?.path ? <p className="hint">Choose your farm file (a <code>.gpkg</code>) to begin.</p>
            : loadErr ? <p className="err">{loadErr}</p> : null}
          <div className="set-actions">
            <button className="solid big" disabled={!!opening} onClick={async () => { const p = await hostPick(); if (p) openFarm(p) }}>Open a farm file…</button>
            <button className="ghost big" disabled={!!opening} onClick={() => setServerSheet('new')} title="An empty farm, to draw on the map">Start a new farm…</button>
            {host?.path && !opening && <button className="ghost big" onClick={() => openFarm(host.path!)}>Try again</button>}
            <button className="ghost big" disabled={!!opening} onClick={() => host?.server ? openFarm(SERVER) : setServerSheet('connect')}
              title="Your farm's home is a server of your own">{host?.server ? 'Open the farm on my server' : 'Use the farm on my server…'}</button>
            <button className="ghost big" disabled={!!opening} onClick={openDemo}
              title="A made-up farm to look around: nothing in it is real">Try a demo farm</button>
            <button className="ghost big" onClick={() => setShowSettings(true)}>Settings</button>
          </div>
        </> : settings.code && loading ? <p className="hint welcome-wait"><span className="spin" aria-hidden /> Opening your farm…</p> : <>
          <ol>
            <li>Start your farm on this computer:<br /><code>{serveCommand('your-farm.gpkg')}</code></li>
            <li>Open <b>Settings</b> and paste the pairing code it shows.</li>
          </ol>
          {settings.code && loadErr && <p className="err">{loadErr}</p>}
          <button className="solid" onClick={() => setShowSettings(true)}>Settings</button>
        </>}
        {settingsSheet}
        {serverSheets}
      </div>
    )

  const farmName = data.farm || 'Your farm'
  const p = selected ? plantings[selected] : null
  const support = p?.support_uid ? plantings[p.support_uid] ?? null : null
  const mother = p?.mother_uid ? plantings[p.mother_uid] ?? null : null
  const climbers = selected ? Object.entries(plantings).filter(([, x]) => x.support_uid === selected && x.status === 'alive') : []
  // its latest look (QGIS's health_status, a height added since, or "Stressed" chosen as its status)
  const health = p ? latestHealth(p) : null
  const stressed = p?.status === 'alive' && health?.health === 'Stressed'
  const roles = p ? [p.shade_tree && 'shade tree for Bird Friendly', ...(p.functions ?? []).map((f) => JOBS[f]?.toLowerCase() ?? f.replace(/_/g, ' '))].filter(Boolean) : []
  // how many of its kind there are, for "#14 of 61"
  const ofKind = p ? Object.values(plantings).filter((x) => x.label === p.label && x.status !== 'dead' && x.status !== 'removed').length : 0
  const photos = p ? p.events.reduce((n, e) => n + e.media.length, 0) : 0
  const a = p ? age(p.planted_on, p.status === 'dead' || p.status === 'removed' ? p.ended_on : null) : null
  const title = (x: Planting | null) => (x ? x.nickname ?? tagOf(x) : '')
  // the plants of its kind in number order, to step to the one before or after without going back to the map
  const sameKind = p ? Object.entries(plantings).filter(([, x]) => x.label === p.label && x.status !== 'dead' && x.status !== 'removed')
    .sort(([, a1], [, b1]) => (a1.number ?? 1e9) - (b1.number ?? 1e9)).map(([u]) => u) : []
  const at = selected ? sameKind.indexOf(selected) : -1
  const prevOf = at > 0 ? sameKind[at - 1] : null, nextOf = at >= 0 && at < sameKind.length - 1 ? sameKind[at + 1] : null

  return (
    <div className={`shell app view-${view}`}>
      {live && <KindHost settings={settings} />}
      <AskHost />
      <Sidebar view={view} go={setView} farmName={farmName} live={live} look={look} setLook={setLook} onSettings={() => setShowSettings(true)}
        onChanges={live ? () => setShowChanges(true) : undefined}
        switcher={<>
          {hasHost() ? <FarmSwitch host={host} farmName={opening ? 'Opening the farm…' : farmName} onOpen={openFarm} onDemo={openDemo} onNew={() => setServerSheet('new')}
            onServer={() => setServerSheet('connect')} onSend={() => setServerSheet('send')} /> : <small>{farmName}</small>}
          <WhereFarm settings={settings} live={live} onServerCopy={hasHost() && host?.path === SERVER && !!host.running}
            onSendBack={hasHost() && host?.path && host.path !== SERVER ? () => setServerSheet('send') : undefined}
            away={host?.error?.startsWith('This farm is on your server') ? 'Choose "Use the farm on my server" in the farm switcher.' : null} />
          {hasHost() && host?.path === SERVER && host.running && <CopyBand settings={settings} onOpen={(p) => openFarm(p)} />}
          {hasHost() && host?.path && host.path !== SERVER && host.running && live && <LocalSync />}
        </>}
        search={<>
          <input ref={searchRef} placeholder="Find a plant" value={query} onChange={(e) => search(e.target.value)} aria-label="Find a plant"
            onFocus={() => setSearching(true)} onBlur={() => setSearching(false)}
            role="combobox" aria-expanded={searching && hits.length > 0} aria-controls="plant-hits"
            onKeyDown={(e) => {
              if (e.key === 'Enter' && hits[0]) { e.preventDefault(); pickHit(hits[0][1]) }
              if (e.key === 'Escape') setQuery('')
            }} />
          {searching && hits.length > 0 && <ul id="plant-hits" className="plant-hits" role="listbox" aria-label="Plants that match">
            {hits.map(([name, uid, ended]) => <li key={uid} role="option" aria-selected={false}>
              <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => pickHit(uid)}>{name}{ended && <small> · {ended}</small>}</button></li>)}
            {hitsMore > 0 && <li className="faint">and {hitsMore} more: type more of the name</li>}
          </ul>}
          {searching && live && query.trim().length > 1 && hits.length === 0 && <ul className="plant-hits"><li className="faint" role="status">No plant matches “{query.trim()}”</li></ul>}
        </>} />
      <div className="content">
      {loadErr && <button type="button" className="farm-news" onClick={refresh} title={loadErr}>The farm can’t be reached just now: what you see may be old · <b>Try again</b></button>}
      {news && <button type="button" className="farm-news" onClick={reload} title="Loads this page again with what changed. Finish what you are doing here first.">The farm has news · <b>Show</b></button>}
      <Toolbar title={TITLES[view]}>
        {view === 'map' && (
          <div className="figures" aria-label="Farm in numbers">
            <span><b>{stats.alive}</b> living plants</span>
            <span><b>{stats.species}</b> kinds</span>
            <span className="named"><b>{stats.named}</b> with a name</span>
          </div>
        )}
      </Toolbar>
      <PageGuard key={`page|${view}|${farmKey}|${pageTick}`}>{/* never the map's key below, or the map was made afresh at each visit; another farm starts every page afresh; news only reads it again */}
      {view === 'home' && (
        <main className="scroll"><Home data={data} settings={pageSettings} live={live} onOpenPlant={openPlant} go={setView} /></main>
      )}
      {view === 'journal' && (
        <main className="scroll"><JournalView key={journalKey} settings={pageSettings} live={live} labels={Object.keys(byName).sort()} onFiled={refresh} onPick={startPick} /></main>
      )}
      {view === 'nature' && (
        <main className="scroll"><Nature settings={pageSettings} live={live} /></main>
      )}
      {view === 'farm' && (
        <main className="scroll"><MyFarm settings={pageSettings} live={live} go={setView} /></main>
      )}
      {view === 'weather' && (
        <main className="scroll"><WeatherPage settings={pageSettings} live={live} /></main>
      )}
      {view === 'talk' && (
        <main className="scroll"><Talk settings={pageSettings} /></main>
      )}
      {view === 'switches' && (
        <main className="scroll"><Switches settings={pageSettings} /></main>
      )}
      {view === 'solar' && (
        <main className="scroll"><Solar settings={pageSettings} /></main>
      )}
      {view === 'land' && (
        <main className="scroll"><LandOverTime settings={pageSettings} live={live} /></main>
      )}
      {view === 'water' && (
        <main className="scroll"><WaterPage settings={pageSettings} live={live} data={data} /></main>
      )}
      {view === 'plan' && (
        <main className="scroll"><PlanPage settings={pageSettings} live={live} data={data} onChanged={refresh} go={setView} /></main>
      )}
      {view === 'planner' && (
        <main className="scroll"><PlannerPage settings={pageSettings} live={live} /></main>
      )}
      {view === 'story' && (
        <main className="scroll"><StoryPage settings={pageSettings} live={live} /></main>
      )}
      {view === 'certs' && (
        <main className="scroll"><CertsPage settings={pageSettings} live={live} onDiary={(y) => { localStorage.setItem('farmstories.report', `diary:${y}`); setView('reports') }} /></main>
      )}
      {view === 'papers' && (
        <main className="scroll"><PapersPage settings={pageSettings} live={live} /></main>
      )}
      {view === 'money' && (
        <main className="scroll"><MoneyPage settings={pageSettings} live={live} /></main>
      )}
      {view === 'harvest' && <main className="scroll"><HarvestPage settings={pageSettings} live={live} data={data} forPlant={harvestFor} onForPlant={() => setHarvestFor(null)} onChanged={refresh} onOpenPlant={openPlant}
        onWhy={() => { localStorage.setItem('farmstories.report', 'harvest'); setView('reports') }} /></main>}
      {view === 'labour' && <main className="scroll"><LabourPage settings={pageSettings} live={live} onWages={() => { localStorage.setItem('farmstories.report', 'wages'); setView('reports') }} /></main>}
      {view === 'stock' && <main className="scroll"><StockPage settings={pageSettings} live={live} /></main>}
      {view === 'nursery' && <main className="scroll"><NurseryPage settings={pageSettings} live={live} /></main>}
      {view === 'irrigation' && <main className="scroll"><IrrigationPage settings={pageSettings} live={live} onChanged={refresh} onShowShape={showShape} /></main>}
      {view === 'assets' && <main className="scroll"><AssetsPage settings={pageSettings} live={live} /></main>}
      {view === 'animals' && <main className="scroll"><AnimalsPage settings={pageSettings} live={live} /></main>}
      {view === 'soil' && <main className="scroll"><SoilPage settings={pageSettings} live={live} /></main>}
      {view === 'compost' && <main className="scroll"><CompostPage settings={pageSettings} live={live} /></main>}
      {view === 'budget' && <main className="scroll"><BudgetPage settings={pageSettings} live={live} /></main>}
      {view === 'reports' && (
        <main className="scroll"><Reports data={data} settings={pageSettings} live={live} /></main>
      )}
      </PageGuard>
      <PageGuard key={`map|${mapKey}`} quiet={view !== 'map'}>
      {mapFor === mapKey && (
        <FarmMap data={data} settings={settings} live={live} visible={view === 'map'}
          selected={selected} onPlant={choosePlant} shape={shape} onShape={setShape}
          pick={pick} onPickTap={pickTap} onChanged={refresh} onMap={(m) => { mapRef.current = m }} onPlantAct={plantAct} recent={recent}
          pickBar={pick && (
              <div className="pickbar" role="status">
                <p><b>Tap the {pick.count ? `${pick.count} ` : ''}{pick.kind.toLowerCase()} {pick.count === 1 ? 'tree' : 'trees'} they went on.</b> {pick.summary}</p>
                <p className="hint">Green rings are {pick.kind.toLowerCase()} trees with nothing climbing yet{pick.area ? ` (the entry said ${pick.area})` : ''}. {pick.chosen.length}{pick.count ? ` of ${pick.count}` : ''} chosen.</p>
                {pickErr && <p className="err">{pickErr}</p>}
                {pick.candidates.length === 0 && <p className="err">There are no free {pick.kind.toLowerCase()} on the map. Go back and choose another answer.</p>}
                <div className="pick-actions">
                  <button className="solid" disabled={!pick.chosen.length || (pick.count > 0 && pick.chosen.length !== pick.count)} onClick={finishPick}>Save these</button>
                  <button className="ghost" onClick={() => { setPick(null); setPickErr(''); setView('journal') }}>Cancel</button>
                </div>
              </div>
          )}
          storyPanel={
          <aside className="story-panel">
            {!p && (
              <div className="empty">
                <p className="quote">Click a tree or vine on the map to read its story.</p>
                <p className="hint">{stats.unnamed === 1 ? '1 plant is' : `${stats.unnamed} plants are`} still waiting for a name.</p>
              </div>
            )}
            {p && selected && (
              <article>
                <div className="sp-bar">
                  {sameKind.length > 1 && at >= 0 && <>
                    <button className="sp-step" disabled={!prevOf} onClick={() => prevOf && choosePlant(prevOf)} title={prevOf ? `${title(plantings[prevOf])} (←)` : ''} aria-label="The one before">‹</button>
                    <span className="sp-of">{at + 1} of {sameKind.length}</span>
                    <button className="sp-step" disabled={!nextOf} onClick={() => nextOf && choosePlant(nextOf)} title={nextOf ? `${title(plantings[nextOf])} (→)` : ''} aria-label="The one after">›</button>
                  </>}
                  <button className="mf-x sp-close" onClick={() => choosePlant(null)} title="Close (Esc)" aria-label="Close and go back to the map">×</button>
                </div>
                <p className="eyebrow">{[p.common_name, p.area].filter(Boolean).join(' · ')}</p>
                <h2 className="hand">{p.nickname ?? p.label ?? 'A plant'}{!p.nickname && p.number != null && <span className="pt-no">#{p.number}</span>}</h2>
                <p className="sub">
                  {p.nickname && <span>{tagOf(p)}</span>}
                  {p.scientific_name && <i>{p.scientific_name}</i>}
                  {p.nickname && live && !renaming && <button className="link" onClick={() => setRenaming(true)}>rename</button>}
                </p>

                <div className="numbers">
                  <div className="n-age"><i aria-hidden>🌳</i><b>{a?.big ?? '—'}</b><span>{a?.small ?? 'planting date unknown'}</span></div>
                  <div className="n-story"><i aria-hidden>📖</i><b>{p.events.length}</b><span>{p.events.length === 1 ? 'moment' : 'moments'} in its story</span></div>
                  <div className="n-photo"><i aria-hidden>📷</i><b>{photos}</b><span>{photos === 1 ? 'photo' : 'photos'}</span></div>
                </div>

                {live && p.status === 'alive' && (p.nickname ? renaming : true) && (
                  renaming ? (
                    <div className="naming-open">
                      <NamePicker uid={selected} p={p} support={support} settings={settings}
                        onNamed={() => { setRenaming(false); refresh() }} />
                      <button className="link naming-close" onClick={() => setRenaming(false)}>Not now</button>
                    </div>
                  ) : (
                    <div className="name-it">
                      <button className="name-it-btn" onClick={() => setRenaming(true)}><span aria-hidden>🏷️</span> Give it a name</button>
                      <p>A name turns “{tagOf(p)}” into someone you know. Named plants are easier to talk about, to find on
                        the map and in the journal, and to remember: people notice how they're doing and look after them better.</p>
                    </div>
                  )
                )}
                {!live && !p.nickname && <p className="hint">Connect to your farm in Settings to give this plant a name.</p>}

                {p.to_check && p.status === 'alive' && (
                  <div className="pt-check">
                    <p><strong>Is it still there?</strong> It came from farmOS and wasn't on your map before. Have a look on the ground.</p>
                    {live ? (
                      <div className="pt-row">
                        <button className="solid" disabled={!!checking} onClick={() => checkPlant('here')}>{checking === 'here' ? 'Saving…' : 'It’s here'}</button>
                        <button className="ghost" disabled={!!checking} onClick={() => checkPlant('gone')}>{checking === 'gone' ? 'Saving…' : 'It’s gone'}</button>
                      </div>
                    ) : <p className="hint">Connect to your farm in Settings to tick it off.</p>}
                    {checkErr && <p className="pt-err" role="alert">{checkErr}</p>}
                  </div>
                )}
                <dl className="facts">
                  <dt>Status</dt><dd className={`status ${stressed ? 'stressed' : p.status}`}>
                    {stressed ? 'Stressed' : p.status === 'alive' ? 'Growing well' : p.status === 'removed' ? 'Taken out' : p.status === 'dead' ? 'Died' : p.status}
                    {health && p.status === 'alive' && <span className="faint"> · looked {health.health.toLowerCase()} on {niceDate(health.at.slice(0, 10))}</span>}
                  </dd>
                  {p.number != null && <><dt>Number</dt><dd>#{p.number}{ofKind > 1 && <span className="faint"> of {ofKind} {(p.label ?? '').toLowerCase()}s</span>}</dd></>}
                  {p.planted_on && <><dt>Planted</dt><dd>{niceDate(p.planted_on)}</dd></>}
                  {p.source && <><dt>Came from</dt><dd>{p.source}</dd></>}
                  {(p.count ?? 1) > 1 && <><dt>How many</dt><dd>{p.count} at this spot</dd></>}
                  {(p.canopy_layer || p.native_status || p.growth_form) && (
                    <><dt>Layer</dt><dd>{[[p.canopy_layer, p.growth_form?.replace('Climber/Vine', 'climber').replace('Bamboo/Grass', 'bamboo').toLowerCase()]
                      .filter((x, i, all) => x && (i === 0 || x.toLowerCase() !== all[0]?.toLowerCase())).join(' '),
                      p.native_status === 'Native' ? 'native to India' : p.native_status === 'Non-native' ? 'not native' : p.native_status === 'Verify' ? 'native? not sure' : null].filter(Boolean).join(' · ')}</dd></>
                  )}
                  {roles.length > 0 && <><dt>On the farm</dt><dd>{roles.join(', ')}</dd></>}
                  {p.support && (
                    <><dt>Climbs on</dt><dd><button className="link" onClick={() => p.support_uid && setSelected(p.support_uid)}>{support?.nickname ? `${support.nickname} (${p.support})` : p.support}</button></dd></>
                  )}
                  {climbers.length > 0 && (
                    <><dt>Holds up</dt><dd>{climbers.map(([u, c], i) => (
                      <span key={u}>{i > 0 && ', '}<button className="link" onClick={() => setSelected(u)}>{title(c)}</button></span>
                    ))}</dd></>
                  )}
                  {p.mother && (
                    <><dt>Cutting from</dt><dd><button className="link" onClick={() => p.mother_uid && setSelected(p.mother_uid)}>{mother?.nickname ? `${mother.nickname} (${p.mother})` : p.mother}</button></dd></>
                  )}
                </dl>
                <BirdFriendlyCard p={p} all={plantings} heightM={(() => { const h = [...p.events].sort((a, b) => a.at.localeCompare(b.at)).reverse().map((e) => Number(e.attrs?.height_m)).find((x) => isFinite(x) && x > 0); return h ?? null })()} />
                {p.notes && <p className="notes">{p.notes}</p>}

                {live && !plantMode && (
                  <div className="pt-actions">
                    <button className="ghost" onClick={() => setPlantMode('add')}>Add to its story</button>
                    <button className="ghost" onClick={() => setPlantMode('edit')}>Change details</button>
                    {p.status === 'alive' && <button className="ghost" onClick={() => plantAct(selected, 'harvest')}>🧺 Record a harvest</button>}
                  </div>
                )}
                {live && plantMode === 'edit' && (
                  <PlantEdit key={selected} settings={settings} uid={selected} p={p} plantings={plantings} at={spotOf[selected] ?? null}
                    onDone={(saved) => { setPlantMode(null); if (saved) refresh() }}
                    onDeleted={() => { setPlantMode(null); setSelected(null); refresh() }} />
                )}
                {live && (plantMode === 'add' || plantMode === 'height') && (
                  <AddMoment key={selected + plantMode} settings={settings} uid={selected} label={tagOf(p)} first={plantMode === 'height' ? 'measured' : 'note'}
                    onDone={(saved) => { setPlantMode(null); if (saved) refresh() }} />
                )}

                <Growth settings={settings} uid={selected} p={p} live={live} onChanged={refresh} onAddHeight={() => setPlantMode('height')} />

                <h3>Its story</h3>
                <ol className="story">
                  {[...p.events].reverse().map((e, i) => (
                    <li key={i} className={`k-${e.kind}`}>
                      <div className="when">{niceDate(e.at)}{e.origin === 'import' ? ' · from QGIS' : ''}</div>
                      <div className="what">{KIND_LABEL[e.kind] ?? e.kind} <span>{said(describe(e), getUnits())}</span></div>
                      {e.notes && <div className="note">{e.notes}</div>}
                      {e.media.map((m) => <Photo key={m} path={m} settings={settings} live={live} />)}
                      {live && removable(e) && <button className="link pt-out" onClick={() => takeOut(settings, selected, e, refresh)}>take out</button>}
                    </li>
                  ))}
                </ol>
              </article>
            )}
          </aside>
          } />
      )}
      </PageGuard>
      </div>
      {settingsSheet}
      {serverSheets}
      {live && <UndoHost settings={settings} live={live} skipKeys={view === 'map' || showSettings || showChanges} onChanged={afterUndo} />}
      {showChanges && <RecentChanges settings={settings} onChanged={afterUndo} onClose={() => setShowChanges(false)}
        onOpen={(g) => g.open === 'plant' ? openPlant(g.uid) : g.open === 'shape' ? showShape({ table: g.table, uid: g.uid })
          : (ORDER as readonly string[]).includes(g.page) || g.page in TITLES ? setView(g.page as View) : undefined} />}
    </div>
  )
}

/** Sync now while this computer is the farm's home: phones send here on their own; this shows what they sent now
 *  (the open page reads the farm again). */
function LocalSync() {
  const [busy, setBusy] = useState(false)
  return <button type="button" className="copy-sync" disabled={busy} title="Show what the phones have sent, now"
    onClick={() => { setBusy(true); window.dispatchEvent(new CustomEvent('farmstories-copied', { detail: { news: true, asked: true } })); window.setTimeout(() => setBusy(false), 1500) }}>
    {busy ? 'Syncing…' : 'Sync now'}</button>
}
