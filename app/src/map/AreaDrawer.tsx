// The drawer under the map: every area held in the one around it with its size, share and plants (and what is not in
// any part yet), totals by kind, and a table of whatever the map shows, saved as a spreadsheet or as GeoJSON.
import { localDay } from '../lib/day'
import { useEffect, useMemo, useState } from 'react'
import { land, useUnits, fmt } from '../lib/units'
import { exportMap, mapAreas, type AreaRow, type AreaTree, type Settings, type ShapeRef } from '../farm'
import type { Feature } from '../types'
import { csv } from './geo'
import type { P } from './look'
import { AREA_KINDS, LINE_KINDS, POINT_KINDS } from './style'

type Tab = 'areas' | 'table'
type What = 'plants' | 'areas' | 'lines' | 'points'
const kindLabel = (k: string) => AREA_KINDS[k]?.label ?? LINE_KINDS[k]?.label ?? POINT_KINDS[k]?.label ?? k.replace(/_/g, ' ')

export function AreaDrawer({ settings, rev, open, setOpen, onPick, onDraw, onPlant, shown: built }: {
  settings: Settings; rev: number; open: boolean; setOpen: (o: boolean) => void
  onPick: (r: ShapeRef) => void; onDraw: (uid: string, layer: string, name: string | null) => void; onPlant: (uid: string) => void
  shown: { visible: Feature[]; areas: Feature[]; lines: Feature[]; points: Feature[] }
}) {
  const u = useUnits()
  const f = fmt(u)
  const [tab, setTab] = useState<Tab>('areas')
  const [tree, setTree] = useState<AreaTree | null>(null)
  const [err, setErr] = useState('')
  const [what, setWhat] = useState<What>('plants')
  const [sort, setSort] = useState<{ col: number; up: boolean }>({ col: 0, up: true })
  const [saved, setSaved] = useState('')

  useEffect(() => {
    if (!open) return
    let live = true
    mapAreas(settings).then((t) => live && (setTree(t), setErr(''))).catch((e: Error) => live && setErr(e.message))
    return () => { live = false }
  }, [settings, rev, open])

  const ordered = useMemo(() => {
    if (!tree) return []
    const places = tree.areas.filter((a) => !a.overlay)
    const ids = new Set(places.map((a) => a.uid))
    const kids: Record<string, AreaRow[]> = {}
    for (const a of places) (kids[a.parent && ids.has(a.parent) ? a.parent : ''] ??= []).push(a)
    const out: [AreaRow, number][] = []
    const walk = (p: string, d: number) => {
      for (const a of (kids[p] ?? []).sort((x, y) => (y.m2 ?? -1) - (x.m2 ?? -1) || (x.name ?? '').localeCompare(y.name ?? ''))) { out.push([a, d]); walk(a.uid, d + 1) }
    }
    walk('', 0)
    return out
  }, [tree])

  const shown = useMemo(() => ({ plants: built.visible, areas: built.areas, lines: built.lines, points: built.points }), [built])
  const rows = useMemo(() => {
    if (!open || tab !== 'table') return { head: [], body: [], refs: [] }       // thousands of rows to sort: only for the open table
    const head: Record<What, string[]> = {
      plants: ['Plant', 'Name', 'Kind', 'Layer', 'Planted', 'Status', `Crown (${u.length})`, 'Needs a look', 'Latitude', 'Longitude'],
      areas: ['Name', 'Kind', `Size (${u.area === 'acre_cent' ? 'acres' : u.area})`, 'Size (m²)', `Edge (${u.length})`, 'Planned'],
      lines: ['Name', 'Kind', `Length (${u.length})`, 'Planned'],
      points: ['Name', 'Kind', 'Latitude', 'Longitude'],
    }
    const lenNum = (m: unknown) => (m == null ? null : u.length === 'ft' ? Math.round(Number(m) * 32.8084) / 10 : Number(m))
    const pt = (x: Feature) => (x.geometry as GeoJSON.Point).coordinates
    const sizeNum = (m2: number) => u.area === 'ha' ? m2 / 10000 : u.area === 'm2' ? m2 : u.area === 'sqft' ? m2 * 10.7639 : m2 / 4046.8564224
    const body: (string | number | null)[][] =
      what === 'plants' ? shown.plants.map((x) => { const p = x.properties as P; return [`${p.label as string}${p.number != null ? ` #${p.number}` : ''}`, (p.nickname as string) ?? '', (p.species as string) ?? '', (p.canopy_layer as string) ?? '', (p.planted_on as string) ?? '', p.status as string, lenNum(p.crown_m), (p.attention as string) ?? '', +pt(x)[1].toFixed(7), +pt(x)[0].toFixed(7)] })
        : what === 'areas' ? shown.areas.map((x) => { const p = x.properties as P; const m2 = Number(p.area_m2 ?? 0); return [(p.name as string) ?? '', kindLabel(String(p.layer)), +sizeNum(m2).toFixed(3), Math.round(m2), Math.round(lenNum(p.perimeter_m ?? 0)!), p.planned ? 'yes' : ''] })
          : what === 'lines' ? shown.lines.map((x) => { const p = x.properties as P; return [(p.name as string) ?? '', kindLabel(String(p.layer)), Math.round(lenNum(p.length_m ?? 0)! * 10) / 10, p.planned ? 'yes' : ''] })
            : shown.points.map((x) => { const p = x.properties as P; return [(p.name as string) ?? '', kindLabel(String(p.layer)), +pt(x)[1].toFixed(7), +pt(x)[0].toFixed(7)] })
    const refs: (ShapeRef | string)[] = what === 'plants' ? shown.plants.map((x) => String((x.properties as P).last_planting_uid))
      : (what === 'areas' ? shown.areas : what === 'lines' ? shown.lines : shown.points).map((x) => ({ table: what === 'points' ? 'spots' : what, uid: String((x.properties as P).uid) }) as ShapeRef)
    const words = new Intl.Collator(undefined, { numeric: true })
    const idx = body.map((_, i) => i).sort((a, b) => {
      const x = body[a][sort.col], y = body[b][sort.col]
      const c = typeof x === 'number' && typeof y === 'number' ? x - y : words.compare(String(x ?? ''), String(y ?? ''))
      return sort.up ? c : -c
    })
    return { head: head[what], body: idx.map((i) => body[i]), refs: idx.map((i) => refs[i]) }
  }, [open, tab, what, shown, sort, u.area, u.length])

  const save = async (ext: 'csv' | 'geojson') => {
    setSaved('')
    try {
      const day = localDay()
      const feats = what === 'plants' ? shown.plants : what === 'areas' ? shown.areas : what === 'lines' ? shown.lines : shown.points
      const text = ext === 'csv' ? csv([rows.head, ...rows.body])
        : JSON.stringify({ type: 'FeatureCollection', features: feats.map((x) => ({ type: 'Feature', geometry: x.geometry, properties: x.properties })) })
      const r = await exportMap(settings, `farm-map-${what}-${day}`, ext, text)
      setSaved(r.saved.replace(/^\/Users\/[^/]+/, '~'))
    } catch (e) { setSaved((e as Error).message) }
  }

  const row = (a: AreaRow, d: number) => (
    <tr key={a.uid} className={a.drawn ? '' : 'ad-undrawn'} onClick={() => onPick({ table: 'areas', uid: a.uid })}>
      <td style={{ paddingLeft: 8 + d * 16 }}><b>{a.name || kindLabel(a.layer)}</b>{a.planned && <em> · planned</em>}</td>
      <td>{kindLabel(a.layer)}</td>
      <td className="num" title={a.m2 ? `${Math.round(a.m2).toLocaleString()} m²` : ''}>{a.m2 ? land(a.m2, u.area) : a.record_m2 ? <span className="hint">papers: {land(a.record_m2, u.area)}</span> : '—'}</td>
      <td className="num">{a.share != null ? `${a.share}%` : ''}</td>
      <td className="num">{a.plants || ''}</td>
      <td className="ad-kinds">{a.kinds.slice(0, 3).map(([k, n]) => `${k} ${n}`).join(', ')}</td>
      <td className="num">{a.free_m2 != null && a.free_m2 > 1 ? land(a.free_m2, u.area) : ''}</td>
      <td>{!a.drawn && <button className="link" onClick={(e) => { e.stopPropagation(); onDraw(a.uid, a.layer, a.name) }}>Draw it</button>}</td>
    </tr>
  )

  return (
    <div className={`ad${open ? ' open' : ''}`}>
      <div className="ad-bar">
        <button className={tab === 'areas' && open ? 'on' : ''} onClick={() => { setTab('areas'); setOpen(!(open && tab === 'areas')) }}>Areas and sizes</button>
        <button className={tab === 'table' && open ? 'on' : ''} onClick={() => { setTab('table'); setOpen(!(open && tab === 'table')) }}>Table</button>
        {tree?.farm.m2 && <span className="ad-farm">The farm: <b>{land(tree.farm.m2, u.area)}</b>{tree.farm.record_m2 ? ` · papers ${land(tree.farm.record_m2, u.area)}` : ''} · {tree.farm.plants} plants</span>}
        <button className="ad-toggle" onClick={() => setOpen(!open)} aria-label={open ? 'Close the drawer' : 'Open the drawer'}>{open ? '▾' : '▴'}</button>
      </div>
      {open && tab === 'areas' && (
        <div className="ad-body">
          {err && <p className="err">{err}</p>}
          {tree && <>
            {!tree.farm.m2 && <p className="hint">Draw the farm's boundary (an area of the kind "The farm's boundary") to see the farm's size and what is left unplanned.{tree.farm.record_m2 ? ` The papers say ${land(tree.farm.record_m2, u.area)}.` : ''}</p>}
            <div className="ad-totals">
              {tree.totals.filter((t) => t.layer !== 'land').map((t) => (
                <span key={t.layer} className="chip"><b>{kindLabel(t.layer)}</b> {t.count}{t.m2 ? ` · ${land(t.m2, u.area)}` : ''}{t.drawn < t.count ? ` · ${t.count - t.drawn} not drawn` : ''}</span>
              ))}
            </div>
            <table className="ad-table">
              <thead><tr><th>Area</th><th>Kind</th><th className="num">Size</th><th className="num">Share</th><th className="num">Plants</th><th>Mostly</th><th className="num" title="Not inside any of its parts yet">Not in a part</th><th /></tr></thead>
              <tbody>
                {ordered.map(([a, d]) => row(a, d))}
                {tree.areas.some((a) => a.overlay) && <tr className="ad-group"><td colSpan={8}>Laid over the rest</td></tr>}
                {tree.areas.filter((a) => a.overlay).sort((x, y) => (x.name ?? '').localeCompare(y.name ?? '')).map((a) => row(a, 0))}
              </tbody>
            </table>
          </>}
        </div>
      )}
      {open && tab === 'table' && (
        <div className="ad-body">
          <div className="ad-tools">
            {(['plants', 'areas', 'lines', 'points'] as What[]).map((w) => (
              <button key={w} className={what === w ? 'chip on' : 'chip'} onClick={() => { setWhat(w); setSort({ col: 0, up: true }) }}>
                {w === 'plants' ? 'Plants' : w === 'areas' ? 'Areas' : w === 'lines' ? 'Lines' : 'Points'} <small>{shown[w].length}</small>
              </button>
            ))}
            <span className="ad-spacer" />
            <button className="ghost" onClick={() => save('csv')}>Save as a spreadsheet</button>
            <button className="ghost" onClick={() => save('geojson')} title="For QGIS or any map program">Save as GeoJSON</button>
          </div>
          {saved && <p className="hint">Saved to {saved}</p>}
          <p className="hint">What the map is showing now (change it with the panel on the left). Click a row to find it on the map.</p>
          <table className="ad-table">
            <thead><tr>{rows.head.map((h, i) => <th key={h} className={typeof rows.body[0]?.[i] === 'number' ? 'num' : ''} onClick={() => setSort({ col: i, up: sort.col === i ? !sort.up : true })}>{h}{sort.col === i ? (sort.up ? ' ▲' : ' ▼') : ''}</th>)}</tr></thead>
            <tbody>
              {rows.body.slice(0, 1000).map((r, i) => (
                <tr key={i} onClick={() => { const ref = rows.refs[i]; if (typeof ref === 'string') onPlant(ref); else onPick(ref) }}>
                  {r.map((v, j) => <td key={j} className={typeof v === 'number' ? 'num' : ''}>{typeof v === 'number' && rows.head[j].startsWith('Size (') && !rows.head[j].includes('m²') ? f.area(0) && land(Number(rows.body[i][3]), u.area) : v ?? ''}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
