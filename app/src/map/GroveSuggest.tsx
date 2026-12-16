// "Suggest groves": groves worked out from the plants standing together (or the land cut into upper, middle and
// lower blocks by height), shown on the map for the farmer to pick, rename and add in one step (one Undo takes them
// all back). With "Start again", the groves chosen from the ones already drawn are removed in that same step.
import { useEffect, useMemo, useState } from 'react'
import type * as maplibregl from 'maplibre-gl'
import { removeShape, saveShape, suggestGroves, type GroveSuggestion, type Settings } from '../farm'
import { land, useUnits } from '../lib/units'
import { bounds } from './geo'

type Op = { table: 'areas'; uid: string; kind: 'created' | 'removed' }

export function GroveSuggest({ settings, map, onDone, onCancel }: {
  settings: Settings; map: maplibregl.Map | null
  onDone: (label: string, ops: Op[]) => void; onCancel: () => void
}) {
  const u = useUnits()
  const [by, setBy] = useState<'plants' | 'land'>('plants')
  const [redo, setRedo] = useState(false)
  const [replace, setReplace] = useState<string[] | null>(null)     // null: not chosen yet (the grove-like ones)
  const [s, setS] = useState<GroveSuggestion | null>(null)
  const [sKey, setSKey] = useState('')         // what `s` was worked out for: adding waits for the choice now ticked
  const [off, setOff] = useState<Set<number>>(new Set())
  const [names, setNames] = useState<Record<number, string>>({})
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [hover, setHover] = useState<number | null>(null)

  const sending = redo ? (replace ?? []) : []
  const key = `${by}|${sending.join(',')}`
  // the other way of grouping: the groves of the one before must not stand (or be added) under its name
  const group = (b: typeof by) => { if (b !== by) { setS(null); setErr(''); setBy(b) } }
  useEffect(() => {
    let live = true
    suggestGroves(settings, by, sending).then((r) => {
      if (!live) return
      setS(r); setSKey(key); setOff(new Set()); setNames({}); setErr('')
    }).catch((e: Error) => {
      // a farm server on an older engine has no grove suggestions yet: say so, not "not found"
      if (live) setErr(/^not found$|said 404/i.test(e.message)
        ? 'Your farm server runs an older Farm Stories, which can’t suggest groves yet. It will once the server is updated.'
        : e.message)
    })
    return () => { live = false }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings, key])

  const groves = useMemo(() => s?.groves ?? [], [s])
  // on the map: the ones ticked, or just the one under the pointer in the list
  useEffect(() => {
    const src = map?.getSource('draft') as maplibregl.GeoJSONSource | undefined
    const show = groves.map((g, i) => [g, i] as const).filter(([, i]) => hover == null ? !off.has(i) : i === hover)
    src?.setData({ type: 'FeatureCollection', features: show.map(([g]) => ({ type: 'Feature', geometry: g.geometry, properties: {} })) })
  }, [map, groves, off, hover])
  useEffect(() => () => { (map?.getSource('draft') as maplibregl.GeoJSONSource | undefined)?.setData({ type: 'FeatureCollection', features: [] }) }, [map])
  useEffect(() => {
    const b = bounds(groves.map((g) => g.geometry))
    if (b && map) map.fitBounds(b, { padding: { top: 80, bottom: 60, left: 60, right: 380 }, maxZoom: 19, duration: 600 })
  }, [map, groves])

  const chosen = groves.map((g, i) => [g, i] as const).filter(([, i]) => !off.has(i))
  const removing = redo ? (s?.old_groves ?? []).filter((o) => (replace ?? []).includes(o.uid)) : []
  const add = async () => {
    setBusy(true); setErr('')
    const ops: Op[] = []
    try {
      for (const o of removing) { await removeShape(settings, { table: 'areas', uid: o.uid }); ops.push({ table: 'areas', uid: o.uid, kind: 'removed' }) }
      for (const [g, i] of chosen) {
        const r = await saveShape(settings, { table: 'areas', layer: 'grove', geometry: g.geometry, name: (names[i] ?? g.name).trim() || g.name, notes: g.notes, how: 'suggested' })
        ops.push({ table: 'areas', uid: r.uid, kind: 'created' })
      }
      onDone(`${chosen.length === 1 ? 'A grove' : `${chosen.length} groves`} added${removing.length ? `, ${removing.length} old one${removing.length === 1 ? '' : 's'} removed` : ''}`, ops)
    } catch (e) {
      setErr(`${(e as Error).message}${ops.length ? ' (what was done so far can be undone with Undo)' : ''}`)
      if (ops.length) onDone('Groves partly added', ops)
    } finally { setBusy(false) }
  }

  return (
    <div className="fm-form fm-groves">
      <h3>Suggested groves</h3>
      <div className="seg" role="group" aria-label="Group by">
        <button className={by === 'plants' ? 'on' : ''} onClick={() => group('plants')}>By the plants</button>
        <button className={by === 'land' ? 'on' : ''} onClick={() => group('land')} disabled={!!s && !s.can_by_land} title={s && !s.can_by_land ? 'Needs the farm’s outline (or its plots) and its elevation' : 'Upper, middle and lower blocks, by height'}>By the lie of the land</button>
      </div>
      {!s && !err && <p className="hint">Working them out…</p>}
      {s?.why && <p className="hint">{s.why}</p>}
      {s && s.old_groves.length > 0 && (
        <label className="sp-check"><input type="checkbox" checked={redo} onChange={(e) => {
            // ticking it offers the old groves called a grove; the rest (a road, a pond zone) only if ticked too
            setRedo(e.target.checked); setReplace(e.target.checked ? s.old_groves.filter((o) => o.grove_like).map((o) => o.uid) : null)
          }} />
          Start again: redo groves already drawn</label>
      )}
      {redo && s && (
        <div className="fm-outlines">
          <p className="hint">Ticked ones are removed when the new ones are added (Undo brings them back). Plots stay.</p>
          {s.old_groves.map((o) => (
            <label key={o.uid} className="sp-check"><input type="checkbox" checked={(replace ?? []).includes(o.uid)}
              onChange={(e) => setReplace((r) => e.target.checked ? [...(r ?? []), o.uid] : (r ?? []).filter((x) => x !== o.uid))} />
              {o.name || 'A grove with no name'}{!o.grove_like && <span className="hint"> (not called a grove)</span>}</label>
          ))}
        </div>
      )}
      {groves.length > 0 && (
        <div className="fm-outlines" onMouseLeave={() => setHover(null)}>
          {groves.map((g, i) => (
            <div key={i} className="fm-grove" onMouseEnter={() => setHover(i)}>
              <input type="checkbox" checked={!off.has(i)} aria-label={`Add ${names[i] ?? g.name}`}
                onChange={(e) => setOff((o) => { const n = new Set(o); if (e.target.checked) n.delete(i); else n.add(i); return n })} />
              <div>
                <input value={names[i] ?? g.name} onChange={(e) => setNames((n) => ({ ...n, [i]: e.target.value }))} aria-label="Its name" maxLength={120} />
                <span className="hint">{g.count ? `${g.count} plants · ` : ''}{land(g.m2, u.area)}{g.low_m != null ? ` · ${Math.round(g.low_m)}–${Math.round(g.high_m ?? g.low_m)} m up` : ''}{g.slope_pct != null ? ` · ${g.slope_pct < 2 ? 'level' : `${Math.round(g.slope_pct)}% slope`}` : ''}</span>
              </div>
            </div>
          ))}
        </div>
      )}
      {s && <p className="hint">{s.terrain ? `Heights from ${s.terrain === 'drone' ? 'your drone survey' : s.terrain === 'glo30' ? 'Copernicus GLO-30 (30 m)' : 'public elevation tiles (about 30 m)'}.` : 'No elevation on this computer, so not cut by height.'} Each grove’s note says why it was drawn; reshape or rename any later.</p>}
      {err && <p className="fm-err-inline" role="alert">{err}</p>}
      <div className="sp-row">
        <button className="solid" disabled={busy || !chosen.length || sKey !== key} aria-busy={busy} onClick={() => void add()}>
          {busy ? 'Adding…' : `Add ${chosen.length === 1 ? 'this grove' : `${chosen.length} groves`}${removing.length ? `, remove ${removing.length}` : ''}`}</button>
        <button className="ghost" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  )
}
