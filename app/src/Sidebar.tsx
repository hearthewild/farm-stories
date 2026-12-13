// The app's frame: a sidebar like a Mac app (Notes, Music), with the window's buttons over it. Pages in groups with
// icons, the farm's search, the look switch and whether the farm is connected. Narrow windows fold it to icons.
import { KEY } from './lib/paths'
import type * as React from 'react'
import type { ReactNode } from 'react'

export type View = 'home' | 'planner' | 'water' | 'farm' | 'weather' | 'journal' | 'map' | 'land' | 'solar' | 'nature' | 'plan' | 'certs' | 'papers' | 'money' | 'story' | 'reports'
  | 'switches' | 'talk' | 'harvest' | 'labour' | 'stock' | 'nursery' | 'irrigation' | 'assets' | 'budget' | 'animals' | 'compost' | 'soil'

const I = (d: ReactNode) => (
  <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{d}</svg>
)
export const ICONS: Record<View, ReactNode> = {
  weather: I(<><path d="M7 17h10a4 4 0 0 0 .5-8 6 6 0 0 0-11.4 1.6A3.3 3.3 0 0 0 7 17z" /><path d="M9 20l-1 2M13 20l-1 2M17 20l-1 2" /></>),
  home: I(<><path d="M4 11l8-7 8 7" /><path d="M6 10v10h12V10" /><path d="M10 20v-5h4v5" /></>),
  farm: I(<><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="5" /><circle cx="12" cy="12" r="1.6" /></>),
  journal: I(<><path d="M6 3h11a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6z" /><path d="M6 3v18" /><path d="M10 8h5M10 12h5" /></>),
  map: I(<><path d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2z" /><path d="M9 4v14M15 6v14" /></>),
  talk: I(<><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></>),
  switches: I(<><rect x="3" y="8" width="18" height="8" rx="4" /><circle cx="16" cy="12" r="2.4" /></>),
  solar: I(<><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>),
  land: I(<><rect x="3" y="4" width="18" height="14" rx="2" /><path d="M3 15l5-5 4 4 3-3 6 6" /><circle cx="16" cy="8" r="1.5" /></>),
  nature: I(<><path d="M5 19c0-8 5-13 14-14-1 9-6 14-14 14z" /><path d="M5 19l7-7" /></>),
  plan: I(<><path d="M12 21v-7" /><path d="M12 14c-4 0-6-3-6-7 4 0 6 3 6 7z" /><path d="M12 12c0-4 2-7 6-7 0 4-2 7-6 7z" /><path d="M7 21h10" /></>),
  certs: I(<><circle cx="12" cy="9" r="5.5" /><path d="M9.5 13.8L8 21l4-2 4 2-1.5-7.2" /><path d="M10 9l1.5 1.5L14.5 7.5" /></>),
  water: I(<><path d="M12 3c3.5 4.2 6 7.6 6 10.7A6 6 0 0 1 6 13.7C6 10.6 8.5 7.2 12 3z" /><path d="M9.5 14.5a2.6 2.6 0 0 0 2.5 2.4" /></>),
  planner: I(<><rect x="4" y="5" width="16" height="15" rx="2" /><path d="M8 3v4M16 3v4M4 10h16" /><path d="m9 15 2 2 4-4" /></>),
  papers: I(<><path d="M6 3h9l3 3v15H6z" /><path d="M9 9h6M9 13h6M9 17h4" /></>),
  money: I(<><rect x="3" y="6" width="18" height="13" rx="2" /><path d="M3 10h18" /><path d="M7 15h4" /></>),
  story: I(<><path d="M4 5c3-1 6-1 8 1 2-2 5-2 8-1v14c-3-1-6-1-8 1-2-2-5-2-8-1z" /><path d="M12 6v14" /></>),
  harvest: I(<><path d="M5 10h14l-1.5 9a2 2 0 0 1-2 1.7h-7a2 2 0 0 1-2-1.7z" /><path d="M9 10V7a3 3 0 0 1 6 0v3" /></>),
  labour: I(<><circle cx="9" cy="7" r="3" /><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" /><path d="M16 4l4 4-6 6" /></>),
  stock: I(<><path d="M4 8l8-4 8 4v10l-8 4-8-4z" /><path d="M4 8l8 4 8-4M12 12v10" /></>),
  nursery: I(<><path d="M7 14h10l-1.5 7h-7z" /><path d="M12 14V8" /><path d="M12 10c-3 0-4.5-2-4.5-5 3 0 4.5 2 4.5 5zM12 9c0-3 1.5-5 4.5-5 0 3-1.5 5-4.5 5z" /></>),
  irrigation: I(<><path d="M3 7h12a3 3 0 0 1 3 3v2" /><path d="M18 15c1.2 1.5 2 2.6 2 3.6a2 2 0 0 1-4 0c0-1 .8-2.1 2-3.6z" /><path d="M7 7v-3M11 7v-3" /></>),
  assets: I(<><path d="M3 21h18" /><path d="M5 21V10l7-5 7 5v11" /><rect x="9" y="13" width="6" height="8" /></>),
  animals: I(<><path d="M3 12c3-5 9-6 14-2l4-3v10l-4-3c-5 4-11 3-14-2z" /><circle cx="8" cy="11" r=".8" /></>),
  compost: I(<><path d="M4 20h16" /><path d="M6 20c0-5 2.5-9 6-9s6 4 6 9" /><path d="M9 15c1 .7 2 .7 3 0s2-.7 3 0" /><path d="M12 11V5M10 7l2-2 2 2" /></>),
  soil: I(<><path d="M3 15h18" /><path d="M3 19h18" /><path d="M12 15V8" /><path d="M12 10c-2.5 0-4-1.5-4-4 2.5 0 4 1.5 4 4zM12 9c2 0 3.5-1.3 3.5-3.5-2 0-3.5 1.3-3.5 3.5z" /></>),
  budget: I(<><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></>),
  reports: I(<><path d="M7 3h7l4 4v14H7z" /><path d="M14 3v4h4" /><path d="M10 13h5M10 17h5" /></>),
}
/** Each page's own colour, for its icon: [light look, dark look]. */
export const TINTS: Record<View, [string, string]> = {
  home: ['#c97a1a', '#f0b25a'], planner: ['#6a55c8', '#a99bf0'], farm: ['#2f8a4f', '#7fd497'], water: ['#1f7fc4', '#6cc0f2'],
  solar: ['#d99a00', '#ffd056'], switches: ['#2a7d6b', '#6ed3bb'], talk: ['#8a4fc0', '#c79bf2'], weather: ['#3a8fd0', '#8cc8f5'], journal: ['#9a5d32', '#e0a777'], map: ['#138a83', '#5fd1c8'],
  land: ['#8a6d2e', '#d3b56c'], harvest: ['#d9622b', '#f59a6b'], labour: ['#b2453a', '#f08d80'], irrigation: ['#0f8fa8', '#5bd0e6'],
  stock: ['#7b5ca8', '#bfa2e8'], nursery: ['#5f9a1a', '#a8dc5e'], animals: ['#b0603a', '#e8a27d'], compost: ['#7d5a32', '#caa074'],
  nature: ['#2e9a5c', '#78dba0'], plan: ['#4f8f2a', '#9ad46a'], soil: ['#8d5a2b', '#d79c66'], certs: ['#b8860b', '#f2c94c'],
  papers: ['#5a6f86', '#a6bad0'], money: ['#1f8a6f', '#66d1b3'], budget: ['#4a5fc0', '#97a8f2'], assets: ['#6f6a5e', '#bdb7a8'],
  story: ['#c2457a', '#f291bb'], reports: ['#3f6fb0', '#8fb5ec'],
}
export const GROUPS: { title: string; items: [View, string][] }[] = [
  { title: 'Farm', items: [['home', 'Home'], ['talk', 'Farm assistant'], ['planner', 'Planner'], ['farm', 'My farm'], ['water', 'Water'], ['switches', 'Switches'], ['solar', 'Solar power'], ['weather', 'Weather'], ['journal', 'Journal'], ['map', 'Farm map'], ['land', 'Land over time']] },
  { title: 'Work', items: [['harvest', 'Harvests'], ['labour', 'Work and labour'], ['irrigation', 'Watering and pipes'], ['stock', 'Stock'], ['nursery', 'Nursery'], ['animals', 'Animals'], ['compost', 'Compost and manure']] },
  { title: 'Grow', items: [['nature', 'Nature'], ['plan', 'Plan my farm'], ['soil', 'Soil and water'], ['certs', 'Certifications'], ['papers', 'Farm papers'], ['money', 'Money and bills'], ['budget', 'Budget and profit'], ['assets', 'Machines and buildings']] },
  { title: 'Tell', items: [['story', 'The farm\'s story'], ['reports', 'Reports']] },
]
export const ORDER: View[] = GROUPS.flatMap((g) => g.items.map(([v]) => v))
export const TITLES = Object.fromEntries(GROUPS.flatMap((g) => g.items)) as Record<View, string>

export type Look = 'light' | 'dark' | 'auto'

export function Sidebar({ view, go, farmName, live, look, setLook, onSettings, onChanges, search, switcher }: {
  view: View; go: (v: View) => void; farmName: string; live: boolean; switcher?: ReactNode
  look: Look; setLook: (l: Look) => void; onSettings: () => void; onChanges?: () => void; search: ReactNode
}) {
  return (
    <aside className="sidebar">
      <div className="sb-drag" data-tauri-drag-region />
      <div className="sb-brand" data-tauri-drag-region>
        <span className="mark" aria-hidden>❦</span>
        <div><b>Farm Stories</b>{switcher ?? <small>{farmName}</small>}</div>
      </div>
      <div className="sb-search">{search}</div>
      <nav aria-label="Pages">
        {GROUPS.map((g) => (
          <div key={g.title} className="sb-group">
            <p className="sb-title">{g.title}</p>
            {g.items.map(([v, t], i) => (
              <button key={v} className={view === v ? 'sb-item on' : 'sb-item'} aria-current={view === v ? 'page' : undefined}
                onClick={() => go(v)} title={`${t}  ${KEY.mod}${ORDER.indexOf(v) + 1}`}>
                <i className="sb-ic" style={{ '--ic': TINTS[v][0], '--ic-dark': TINTS[v][1] } as React.CSSProperties}>{ICONS[v]}</i><span>{t}</span>{i === -1 && null}
              </button>
            ))}
          </div>
        ))}
      </nav>
      <div className="sb-foot">
        <div className="sb-look" role="radiogroup" aria-label="Look">
          {([['light', '☀', 'Light', 'Light'], ['dark', '☾', 'Dark', 'Dark'], ['auto', '◐', 'Auto', 'Follows your computer\'s light or dark setting']] as const).map(([k, ic, t, tip]) => (
            <button key={k} role="radio" aria-checked={look === k} className={look === k ? 'on' : ''} onClick={() => setLook(k)} title={tip}>{ic}<span>{t}</span></button>
          ))}
        </div>
        {onChanges && (
          <button className="sb-item" onClick={onChanges} title={`Everything saved, with Undo  (${KEY.mod}Z undoes the latest)`}>
            {I(<><path d="M9 14 4 9l5-5" /><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" /></>)}
            <span>Recent changes</span>
          </button>
        )}
        <button className="sb-item" onClick={onSettings} title={`Settings  ${KEY.mod},`}>
          {I(<><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1" /></>)}
          <span>Settings</span>
        </button>
        <p className={live ? 'sb-status live' : 'sb-status'}><i />{live ? 'Farm connected' : 'Offline copy'}</p>
      </div>
    </aside>
  )
}

/** The bar at the top of each page: its title and the page's own buttons. The window can be dragged by it. */
export function Toolbar({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="toolbar" data-tauri-drag-region>
      <h1 data-tauri-drag-region>{title}</h1>
      <div className="tb-actions">{children}</div>
    </div>
  )
}
