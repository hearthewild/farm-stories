// The map's left panel: what to show, always on screen (no clicking around to find things). Every change applies at
// once; the choice is remembered on this computer, and a set of choices can be kept as a named view.
import { useMemo, useState, type ReactNode } from 'react'
import type { FarmData, Feature } from '../types'
import { AREA_KINDS, AREA_OTHER, LAYER_COLOURS, LINE_KINDS, LINE_OTHER, NO_LAYER, POINT_KINDS, POINT_OTHER } from './style'
import { pieces } from './geo'
import { countBy, kindShown, kindsOf, NO_FILTERS, shown, type ColourBy, type Filters, type P } from './look'

export type SavedView = { name: string; filters: Filters; colourBy: ColourBy }

type Props = {
  data: FarmData; f: Filters; set: (f: Filters) => void; shownPlants: number; allPlants: number
  views: SavedView[]; saveView: (name: string) => void; useView: (v: SavedView) => void; dropView: (name: string) => void
  onClose: () => void
  /** zoom to the plants of a kind and ring them */
  onLocate?: (kind: string) => void
  /** open a plant (one with no spot: to place it) */
  onPlant?: (uid: string) => void
  /** a section another part of the map adds (the drone session's "Land shape": contours on or off) */
  extra?: ReactNode
}

/** The known kinds in their usual order, each with its count (0 when none), then any other kind the farm has. */
function everyKind(known: Record<string, unknown>, have: [string, number][]): [string, number][] {
  const n = new Map(have)
  return [...Object.keys(known).map((k): [string, number] => [k, n.get(k) ?? 0]), ...have.filter(([k]) => !(k in known))]
}

function Tick({ on, label, colour, count, toggle, ring }: { on: boolean; label: string; colour?: string; count?: number; toggle: () => void; ring?: boolean }) {
  return (
    <label className={`mf-row${on ? '' : ' off'}`}>
      <input type="checkbox" checked={on} onChange={toggle} />
      {colour && <i className={ring ? 'ring' : ''} style={ring ? { borderColor: colour } : { background: colour }} />}
      <span>{label}</span>
      {count != null && <small>{count}</small>}
    </label>
  )
}

export function MapFilters({ data, f, set, shownPlants, allPlants, views, saveView, useView, dropView, onClose, extra, onLocate, onPlant }: Props) {
  // living plants the farm file has (as on Home) less those standing on a spot of the map
  const offMap = Math.max(0, Object.values(data['plantings.json']).filter((p) => p.status === 'alive').reduce((n, p) => n + Math.max(1, Number(p.count) || 1), 0) - allPlants)
  const [q, setQ] = useState('')
  const [viewName, setViewName] = useState('')
  const kinds = useMemo(() => kindsOf(data), [data])
  // every kind the farm can have, with 0 beside those it has none of (so a kind emptied stays in the list)
  const areaKinds = useMemo(() => everyKind(AREA_KINDS, countBy(data['areas.geojson'].features.filter((x) => pieces(x.geometry).length > 0))), [data])
  const lineKinds = useMemo(() => everyKind(LINE_KINDS, countBy(data['lines.geojson'].features)), [data])
  const pointKinds = useMemo(() => everyKind(POINT_KINDS, countBy(data['spots.geojson'].features.filter((x) => !(x.properties as P).last_planting_uid))), [data])
  const plants = useMemo(() => data['spots.geojson'].features.filter((x) => (x.properties as P).last_planting_uid), [data])
  const toCheck = useMemo(() => plants.filter((x) => (x.properties as P).to_check).length, [plants])
  const layerCount = useMemo(() => {
    const c: Record<string, number> = {}
    for (const x of plants) { const l = String((x.properties as P).canopy_layer ?? ''); if (!['gone', 'dead'].includes(String((x.properties as P).status))) c[l] = (c[l] ?? 0) + 1 }
    return c
  }, [plants])
  const yearsRange = useMemo(() => {
    const ys = plants.map((x) => Number((x.properties as P).planted_year)).filter((y) => y > 1900)
    return ys.length ? [Math.min(...ys), Math.max(...ys)] : null
  }, [plants])
  const areas = useMemo(() => data['areas.geojson'].features.filter((x) => pieces(x.geometry).length > 0 && (x.properties as P).name)
    .sort((a, b) => String((a.properties as P).name).localeCompare(String((b.properties as P).name))), [data])
  /** a kinds list that shows no kind ("none") */
  const NO_KIND = '\u0000none'
  const flip = (k: 'areas' | 'lines' | 'points' | 'layers', key: string) => set({ ...f, [k]: { ...f[k], [key]: !shown(f[k], key) } })
  const allOf = (k: 'areas' | 'lines' | 'points', list: [string, number][], on: boolean) =>
    set({ ...f, [k]: Object.fromEntries(list.map(([x]) => [x, on])) })
  const kindsShown = kinds.filter(([k]) => !q || k.toLowerCase().includes(q.trim().toLowerCase()))
  // living plants with no place on the map yet (often from farmOS): found by the search too, to open and place
  const unplaced = useMemo(() => Object.entries(data['plantings.json'])
    .filter(([, p]) => p.status === 'alive' && !p.spot_uid && !p.support_uid)
    .map(([uid, p]) => ({ uid, kind: String(p.common_name || p.scientific_name || p.label || 'Plant'), name: String(p.nickname || `${p.label ?? p.common_name ?? 'Plant'}${p.number ? ` #${p.number}` : ''}`) })), [data])
  const unplacedShown = q.trim() ? unplaced.filter((x) => `${x.kind} ${x.name}`.toLowerCase().includes(q.trim().toLowerCase())) : []
  // plants that died or were taken out, also when their kind has no living plant left (so isn't in the list): 16 Dec
  const ended = useMemo(() => Object.entries(data['plantings.json']).filter(([, p]) => p.status !== 'alive' && p.status !== 'planned')
    .map(([uid, p]) => ({ uid, kind: String(p.common_name || p.scientific_name || p.label || 'Plant'), name: String(p.nickname || `${p.label ?? p.common_name ?? 'Plant'}${p.number ? ` #${p.number}` : ''}`),
      how: `${p.status === 'dead' ? 'died' : 'taken out'}${p.ended_on ? ` ${String(p.ended_on).slice(0, 4)}` : ''}` })), [data])
  // living plants on the map by their own name or their number: "Old Raja", "pepper 14" (the kinds above find only kinds)
  const want = q.trim().toLowerCase().replace(/#/g, '').split(/\s+/)
  const livingShown = useMemo(() => !q.trim() ? [] : Object.entries(data['plantings.json'])
    .filter(([, p]) => p.status === 'alive' && (p.spot_uid || p.support_uid))
    .map(([uid, p]) => ({ uid, nick: String(p.nickname ?? '').toLowerCase(), tag: `${p.label ?? p.common_name ?? 'Plant'}`.toLowerCase(), number: String(p.number ?? ''), name: `${p.nickname ? `${p.nickname} · ` : ''}${p.label ?? p.common_name ?? 'Plant'}${p.number ? ` #${p.number}` : ''}` }))
    .filter((x) => (x.nick && want.every((w) => `${x.nick} ${x.tag} ${x.number}`.includes(w)) && want.some((w) => x.nick.includes(w)))
      || (want.includes(x.number) && want.every((w) => w === x.number || x.tag.includes(w)))), [data, q]) // eslint-disable-line react-hooks/exhaustive-deps
  const endedShown = q.trim() ? ended.filter((x) => `${x.kind} ${x.name}`.toLowerCase().includes(q.trim().toLowerCase())) : []
  // A ticked kind is shown. Every kind shown is kept as no list at all (so a kind added later shows too); "none" keeps
  // a list with nothing on it. (Before 15 Dec a box was ticked only when chosen, so "show all" untick every box.)
  const kindOn = (k: string) => kindShown(f, k)
  const known = kinds.map(([k]) => k)   // a kind the farm gets after this choice still shows (a worker's Texas sage stayed hidden, 16 Dec)
  const flipKind = (k: string) => {
    const on = kindOn(k)
    const now = on ? kinds.map(([x]) => x).filter((x) => x !== k && kindOn(x)) : [...kinds.map(([x]) => x).filter((x) => kindOn(x)), k]
    const every = kinds.every(([x]) => now.includes(x))
    set({ ...f, kinds: every ? [] : now.length ? now : [NO_KIND], known: every ? undefined : known })
    if (!on) window.setTimeout(() => onLocate?.(k), 50)   // and show where they are
  }
  const label = (fs: Feature[]) => fs.length
  void label

  return (
    <aside className="mf" aria-label="What the map shows">
      <div className="mf-head">
        <b>Show on the map</b>
        <button className="mf-x" onClick={onClose} aria-label="Hide this panel" title="Hide this panel">‹</button>
      </div>
      <p className="mf-count">{f.plants ? <>Showing <b>{shownPlants}</b> of {allPlants} living plants{offMap > 0 ? ` · ${offMap} more have no spot on the map` : ''}</> : 'Plants hidden'}</p>
      {f.plants && f.kinds.length > 0 && <p className="mf-some">Only {kinds.filter(([k]) => kindOn(k)).length} of {kinds.length} kinds are ticked. <button className="link" onClick={() => set({ ...f, kinds: [], known: undefined })}>Show every kind</button></p>}

      <section>
        <h4>Plants <label className="mf-all"><input type="checkbox" checked={f.plants} onChange={() => set({ ...f, plants: !f.plants })} /> show</label></h4>
        {f.plants && <>
          <div className="mf-chips">
            {(['alive', 'planned', 'dead', 'gone'] as const).map((s) => {
              const on = f[s]
              return <button key={s} className={on ? 'chip on' : 'chip'} onClick={() => set({ ...f, [s]: !on })}
                title={s === 'dead' ? 'Plants that died: a grey stump stays where each stood until it is taken out' : s === 'gone' ? 'Plants taken out' : undefined}>
                {s === 'alive' ? 'Living' : s === 'planned' ? 'Planned' : s === 'dead' ? 'Died (stumps)' : 'Taken out'}</button>
            })}
          </div>
          <div className="mf-sub">By layer</div>
          {[...LAYER_COLOURS, ['', NO_LAYER] as [string, string]].map(([k, c]) => (
            <Tick key={k || 'none'} on={shown(f.layers, k)} label={k || 'Layer not set'} colour={c} count={layerCount[k] ?? 0} toggle={() => flip('layers', k)} />
          ))}
          <div className="mf-sub">By kind <span className="mf-allnone"><button className="link" onClick={() => set({ ...f, kinds: [], known: undefined })}>all</button> · <button className="link" onClick={() => set({ ...f, kinds: [NO_KIND], known })}>none</button></span></div>
          <input className="mf-search" placeholder={`Find among ${kinds.length} kinds`} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a kind" />
          <div className="mf-kinds">
            {kindsShown.map(([k, n]) => (
              <label key={k} className={`mf-row${kindOn(k) ? '' : ' off'}`}>
                <input type="checkbox" checked={kindOn(k)} onChange={() => flipKind(k)} />
                <span>{k}</span><small>{n}</small>
                {onLocate && <button type="button" className="mf-locate" title={`Show where the ${k} plants are`} aria-label={`Show where the ${k} plants are`}
                  onClick={(e) => { e.preventDefault(); onLocate(k) }}>⌖</button>}
              </label>
            ))}
          </div>
          {livingShown.length > 0 && <div className="mf-unplaced">
            {livingShown.slice(0, 8).map((x) => <button key={x.uid} type="button" className="link" onClick={() => onPlant?.(x.uid)}>{x.name}</button>)}
            {livingShown.length > 8 && <p className="hint">and {livingShown.length - 8} more: type more of the name</p>}
          </div>}
          {unplacedShown.length > 0 && <div className="mf-unplaced">
            <p className="hint">Not on the map yet{kindsShown.length || livingShown.length ? '' : ` (so not in the list above)`}: open one to place it.</p>
            {unplacedShown.slice(0, 8).map((x) => <button key={x.uid} type="button" className="link" onClick={() => onPlant?.(x.uid)}>{x.name}</button>)}
          </div>}
          {endedShown.length > 0 && <div className="mf-unplaced">
            <p className="hint">Died or taken out: open one to see it on the map.</p>
            {endedShown.slice(0, 8).map((x) => <button key={x.uid} type="button" className="link" onClick={() => onPlant?.(x.uid)}>{x.name} · {x.how}</button>)}
            {endedShown.length > 8 && <p className="hint">and {endedShown.length - 8} more: type more of the name</p>}
          </div>}
          {q.trim() && !kindsShown.length && !unplacedShown.length && !endedShown.length && !livingShown.length && <p className="hint" role="status">No plant matches “{q.trim()}”.</p>}
          <p className="hint mf-hint">{f.kinds.length === 0 ? 'Untick a kind to hide it, or “none” then tick the few you want.' : `Showing ${kinds.filter(([k]) => kindOn(k)).length} of ${kinds.length} kinds.`}</p>
          {yearsRange && <>
            <div className="mf-sub">Planted</div>
            <div className="mf-years">
              <select value={f.yearFrom ?? ''} onChange={(e) => set({ ...f, yearFrom: e.target.value ? Number(e.target.value) : null })} aria-label="Planted from">
                <option value="">any year</option>
                {Array.from({ length: yearsRange[1] - yearsRange[0] + 1 }, (_, i) => yearsRange[0] + i).map((y) => <option key={y} value={y}>from {y}</option>)}
              </select>
              <select value={f.yearTo ?? ''} onChange={(e) => set({ ...f, yearTo: e.target.value ? Number(e.target.value) : null })} aria-label="Planted until">
                <option value="">to now</option>
                {Array.from({ length: yearsRange[1] - yearsRange[0] + 1 }, (_, i) => yearsRange[0] + i).map((y) => <option key={y} value={y}>to {y}</option>)}
              </select>
            </div>
          </>}
          <Tick on={f.named} label="Only those with a name" toggle={() => set({ ...f, named: !f.named })} />
          <Tick on={f.attention} label="Only those that need a look" toggle={() => set({ ...f, attention: !f.attention })} />
          {toCheck > 0 && <Tick on={f.toCheck} label="Only those to check on the ground (from farmOS)" count={toCheck} toggle={() => set({ ...f, toCheck: !f.toCheck })} />}
          <div className="mf-sub">Inside</div>
          <select className="mf-search" value={f.insideArea ?? ''} onChange={(e) => set({ ...f, insideArea: e.target.value || null })} aria-label="Only plants inside">
            <option value="">anywhere on the farm</option>
            {areas.map((a) => <option key={String((a.properties as P).uid)} value={String((a.properties as P).uid)}>{String((a.properties as P).name)}</option>)}
          </select>
        </>}
      </section>

      <section>
        <h4>Areas <span className="mf-allnone"><button className="link" onClick={() => allOf('areas', areaKinds, true)}>all</button> · <button className="link" onClick={() => allOf('areas', areaKinds, false)}>none</button></span></h4>
        {areaKinds.map(([k, n]) => {
          const s = AREA_KINDS[k] ?? AREA_OTHER
          return <Tick key={k} on={shown(f.areas, k)} label={AREA_KINDS[k]?.label ?? k.replace(/_/g, ' ')} colour={k === 'land' || k === 'irrigation_zone' ? s.line : s.fill} ring={k === 'land' || k === 'irrigation_zone'} count={n} toggle={() => flip('areas', k)} />
        })}
      </section>

      {<section>
        <h4>Lines</h4>
        {lineKinds.map(([k, n]) => <Tick key={k} on={shown(f.lines, k)} label={LINE_KINDS[k]?.label ?? k.replace(/_/g, ' ')} colour={(LINE_KINDS[k] ?? LINE_OTHER).colour} count={n} toggle={() => flip('lines', k)} />)}
      </section>}

      {<section>
        <h4>Points</h4>
        {pointKinds.map(([k, n]) => <Tick key={k} on={shown(f.points, k)} label={POINT_KINDS[k]?.label ?? (k === 'plant_spot' ? 'Empty plant spots' : k.replace(/_/g, ' '))} colour={(POINT_KINDS[k] ?? POINT_OTHER).colour} count={n} toggle={() => flip('points', k)} />)}
      </section>}

      {extra}

      <section>
        <h4>Labels</h4>
        <Tick on={f.labelAreas} label="Names of areas" toggle={() => set({ ...f, labelAreas: !f.labelAreas })} />
        <Tick on={f.labelSizes} label="Their sizes" toggle={() => set({ ...f, labelSizes: !f.labelSizes })} />
        <Tick on={f.labelPlants} label="Plants' names (zoom in to see them)" toggle={() => set({ ...f, labelPlants: !f.labelPlants })} />
      </section>

      <section>
        <h4>Views</h4>
        <div className="mf-chips">
          {views.map((v) => (
            <span key={v.name} className="chip mf-view">
              <button className="link" onClick={() => useView(v)}>{v.name}</button>
              <button className="mf-drop" onClick={() => dropView(v.name)} aria-label={`Forget the view ${v.name}`}>×</button>
            </span>
          ))}
          <button className="chip" onClick={() => set(NO_FILTERS)}>Everything</button>
        </div>
        <form className="mf-save" onSubmit={(e) => { e.preventDefault(); if (viewName.trim()) { saveView(viewName.trim()); setViewName('') } }}>
          <input value={viewName} onChange={(e) => setViewName(e.target.value)} placeholder="Keep this view as…" maxLength={40} aria-label="Name for this view" />
          <button className="ghost" disabled={!viewName.trim()}>Keep</button>
        </form>
      </section>
    </aside>
  )
}
