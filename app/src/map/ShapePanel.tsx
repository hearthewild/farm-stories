// The right-hand panel for an area, line or point on the map: its size in every unit, its details and the owner's own
// fields, what is inside it, warnings, and its history (every earlier outline, with "Put back").
import { useEffect, useMemo, useRef, useState } from 'react'
import { ask } from '../lib/ask'
import { fmt, land, LAND_UNITS, setUnits, useUnits } from '../lib/units'
import { getFields, removeShape, revertShape, saveShape, setFields, shapeInfo, type FieldDef, type Kinds, type Settings, type ShapeInfo, type ShapeRef } from '../farm'
import { AREA_KINDS, LINE_KINDS, POINT_KINDS } from './style'

export type ShapeActions = {
  reshape: (r: ShapeRef) => void; split: (uid: string) => void; join: (uid: string) => void
  drawFor: (uid: string, layer: string, name: string | null) => void
  showKind: (kind: string, insideArea: string) => void; openPlant: (uid: string) => void
}

const WHY: Record<string, string> = {
  reshaped: 'Outline changed', details: 'Details changed', split: 'Split in two', merged: 'Joined with others', removed: 'Taken off the map',
  'before putting back': 'Before a put-back',
}
const when = (d: string) => new Date(d).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' })
const HIDE = new Set(['area_m2', 'perimeter_m', 'length_m', 'fields', 'planned', 'height_m', 'made_on', 'how', 'accuracy_m', 'split_from', 'merged_into'])

export function ShapePanel({ settings, sel, kinds, rev, onChanged, onClose, act }: {
  settings: Settings; sel: ShapeRef; kinds: Kinds | null; rev: number; onChanged: (why: string, undo?: { table: ShapeRef['table']; uid: string; kind: 'changed' | 'created' | 'removed' }[]) => void
  onClose: () => void; act: ShapeActions
}) {
  const u = useUnits()
  const f = fmt(u), ft = u.length === 'ft'
  const [info, setInfo] = useState<ShapeInfo | null>(null)
  const [err, setErr] = useState('')
  const [form, setForm] = useState<{ name: string; layer: string; notes: string; parent: string; planned: boolean; height: string; made: string; fields: Record<string, string | number | boolean> }>({ name: '', layer: '', notes: '', parent: '', planned: false, height: '', made: '', fields: {} })
  const [dirty, setDirtyS] = useState(false)
  const typed = useRef<string | null>(null)      // the shape whose details are being typed: a sync or an undo doesn't wipe them
  const setDirty = (on: boolean) => { typed.current = on ? `${sel.table}/${sel.uid}` : null; setDirtyS(on) }
  const [busy, setBusy] = useState(false)
  const [newField, setNewField] = useState<{ label: string; type: FieldDef['type']; choices: string } | null>(null)

  useEffect(() => {
    let live = true
    setErr('')
    shapeInfo(settings, sel).then((i) => {
      if (!live) return
      setInfo(i)
      if (typed.current === `${sel.table}/${sel.uid}`) return
      const s = i.shape
      setForm({
        name: s.name ?? '', layer: s.layer, notes: s.notes ?? '', parent: sel.table === 'areas' ? (s.parent_uid ?? '') : '',
        planned: !!s.attrs.planned, height: s.attrs.height_m != null ? String(ft ? Math.round(Number(s.attrs.height_m) * 32.8084) / 10 : s.attrs.height_m) : '', made: s.attrs.made_on ?? '',
        fields: { ...(s.attrs.fields ?? {}) },
      })
      setDirty(false)
    }).catch((e: Error) => live && setErr(e.message))
    return () => { live = false }
  }, [settings, sel.table, sel.uid, rev]) // eslint-disable-line react-hooks/exhaustive-deps

  const kindList = useMemo(() => {
    const ks = kinds?.[sel.table] ?? []
    const have = ks.some((k) => k.value === form.layer)
    return have || !form.layer ? ks : [...ks, { value: form.layer, label: form.layer.replace(/_/g, ' ') }]
  }, [kinds, sel.table, form.layer])

  const here = info?.shape.uid === sel.uid       // else it is still the shape clicked before
  if (err && !here) return <aside className="story-panel shape-panel"><p className="err">{err}</p><button className="ghost" onClick={onClose}>Close</button></aside>
  if (!info || !here) return <aside className="story-panel shape-panel"><p className="hint">Loading…</p></aside>
  const s = info.shape
  const m2 = info.size.area_m2
  const label = (AREA_KINDS[s.layer]?.label ?? LINE_KINDS[s.layer]?.label ?? POINT_KINDS[s.layer]?.label ?? s.layer.replace(/_/g, ' '))
  const change = (k: Partial<typeof form>) => { setForm({ ...form, ...k }); setDirty(true) }
  const other = Object.entries(s.attrs).filter(([k, v]) => !HIDE.has(k) && v != null && v !== '' && typeof v !== 'object')

  const save = async () => {
    setBusy(true); setErr('')
    try {
      await saveShape(settings, {
        table: sel.table, uid: sel.uid, name: form.name.trim() || null, layer: form.layer.trim(), notes: form.notes.trim() || null,
        ...(sel.table === 'areas' ? { parent_uid: form.parent || null } : {}),
        planned: form.planned, height_m: form.height ? (ft ? Math.round((Number(form.height) / 3.28084) * 100) / 100 : Number(form.height)) : null, made_on: form.made || null, fields: form.fields,
      })
      setDirty(false)
      onChanged('Details saved', [{ table: sel.table, uid: sel.uid, kind: 'changed' }])
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!(await ask(`Take ${s.name ? `"${s.name}"` : 'this ' + label.toLowerCase()} off the map?\n\nIt is kept in the farm file's history, so it can be put back with Undo.`, 'Take it off'))) return
    try {
      await removeShape(settings, sel)
      onChanged('Taken off the map', [{ table: sel.table, uid: sel.uid, kind: 'removed' }])
      onClose()
    } catch (e) { setErr((e as Error).message) }
  }
  const putBack = async (v: string, at: string) => {
    if (!(await ask(`Put this back as it was on ${when(at)}?\n\nHow it is now is kept too, so this can be undone.`, 'Put it back'))) return
    try {
      await revertShape(settings, sel, v)
      onChanged('Put back', [{ table: sel.table, uid: sel.uid, kind: 'changed' }])
    } catch (e) { setErr((e as Error).message) }
  }
  const addField = async () => {
    if (!newField?.label.trim()) return
    try {
      const fields = [...info.fields, { key: '', label: newField.label.trim(), type: newField.type, choices: newField.choices.split(',').map((x) => x.trim()).filter(Boolean) }]
      const r = await setFields(settings, s.layer, fields as FieldDef[], sel.table === 'areas' ? 'area' : sel.table === 'lines' ? 'line' : 'point')
      setInfo({ ...info, fields: r.fields }); setNewField(null)
    } catch (e) { setErr((e as Error).message) }
  }
  const dropField = async (key: string) => {
    if (!(await ask(`Stop asking "${info.fields.find((x) => x.key === key)?.label}" for every ${label.toLowerCase()}?\n\nValues already filled in stay in the farm file.`, 'Remove the field'))) return
    const r = await setFields(settings, s.layer, info.fields.filter((x) => x.key !== key), 'area').catch((e: Error) => { setErr(e.message); return null })
    if (r) setInfo({ ...info, fields: r.fields })
  }
  void getFields

  return (
    <aside className="story-panel shape-panel">
      <article>
        <div className="sp-top">
          <p className="eyebrow">{label}{form.planned ? ' · planned' : ''}</p>
          <button className="mf-x" onClick={onClose} aria-label="Close">×</button>
        </div>
        <h2 className="hand">{s.name || `A ${label.toLowerCase().replace(/s$/, '')}`}</h2>

        {s.geometry ? (
          <div className="sp-size">
            {m2 != null && <>
              <div className="sp-big" title={LAND_UNITS.map((x) => land(m2, x.key)).join('\n')}>{land(m2, u.area)}</div>
              <div className="sp-units">
                {LAND_UNITS.filter((x) => x.key !== u.area).map((x) => (
                  <button key={x.key} className="link" title={`Show sizes in ${x.label}`} onClick={() => setUnits({ ...u, area: x.key })}>{land(m2, x.key)}</button>
                ))}
              </div>
              {info.size.perimeter_m != null && <p className="hint">{f.len(info.size.perimeter_m)} around the edge</p>}
              {info.record_m2 != null && <p className="hint">The papers say {land(info.record_m2, u.area)} ({Math.round(((m2 - info.record_m2) / info.record_m2) * 1000) / 10 >= 0 ? '+' : ''}{Math.round(((m2 - info.record_m2) / info.record_m2) * 1000) / 10}% drawn)</p>}
            </>}
            {info.size.length_m != null && <div className="sp-big">{f.len(info.size.length_m)}</div>}
            {s.geometry.type === 'Point' && <p className="hint">{s.geometry.coordinates[1].toFixed(6)}, {s.geometry.coordinates[0].toFixed(6)}</p>}
          </div>
        ) : (
          <div className="sp-undrawn">
            <p>Not on the map yet{info.record_m2 ? `: the papers say ${land(info.record_m2, u.area)}` : ''}.</p>
            <button className="solid" onClick={() => act.drawFor(s.uid, s.layer, s.name)}>Draw its outline</button>
          </div>
        )}

        {info.warnings.map((w) => <p key={w} className="sp-warn">{w}</p>)}

        {s.geometry && (
          <div className="sp-actions">
            <button className="ghost" onClick={() => act.reshape(sel)}>{s.geometry.type === 'Point' ? 'Move it' : 'Change the outline'}</button>
            {sel.table === 'areas' && <button className="ghost" onClick={() => act.split(s.uid)}>Split with a line</button>}
            {sel.table === 'areas' && <button className="ghost" onClick={() => act.join(s.uid)}>Join with…</button>}
            <button className="ghost danger" onClick={remove}>Take off the map</button>
          </div>
        )}

        {info.inside && (
          <section className="sp-inside">
            <h3>Inside it</h3>
            {info.inside.plants + info.inside.planned === 0 ? <p className="hint">No plants recorded inside.</p> : <>
              <p><b>{info.inside.plants}</b> living plants{info.inside.planned ? `, ${info.inside.planned} planned` : ''}, {info.inside.kinds.length} kinds</p>
              <div className="mf-chips">
                {info.inside.kinds.map(([k, n]) => <button key={k} className="chip" title="Show only these on the map" onClick={() => act.showKind(k, s.uid)}>{k} <small>{n}</small></button>)}
              </div>
              <details>
                <summary>Every plant</summary>
                <ul className="sp-plants">
                  {info.inside.list.map((p) => <li key={p.uid}><button className="link" onClick={() => act.openPlant(p.uid)}>{p.nickname ? `${p.nickname} (${p.label})` : p.label}</button>{p.status === 'planned' ? ' · planned' : ''}</li>)}
                </ul>
              </details>
            </>}
          </section>
        )}

        <section className="sp-form">
          <h3>Details</h3>
          <label>Name<input value={form.name} onChange={(e) => change({ name: e.target.value })} maxLength={120} /></label>
          <label>What it is
            <select value={form.layer} onChange={(e) => change({ layer: e.target.value })}>
              {kindList.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
            </select>
          </label>
          {sel.table === 'areas' && (
            <label>Part of
              <select value={form.parent} onChange={(e) => change({ parent: e.target.value })}>
                <option value="">{info.parent ? `Worked out: ${info.part_of.find((x) => x.uid === info.parent)?.name ?? 'the area around it'}` : 'Nothing (worked out from the map)'}</option>
                {info.part_of.map((p) => <option key={p.uid} value={p.uid}>{p.name || p.layer}</option>)}
              </select>
            </label>
          )}
          <label className="sp-check"><input type="checkbox" checked={form.planned} onChange={(e) => change({ planned: e.target.checked })} /> Planned, not there yet</label>
          {(s.layer === 'building' || sel.table === 'spots') && <label>Height ({ft ? 'ft' : 'm'})<input type="number" min={0} step={0.1} value={form.height} onChange={(e) => change({ height: e.target.value })} /></label>}
          <label>Made on<input type="date" value={form.made} onChange={(e) => change({ made: e.target.value })} /></label>
          {info.fields.map((fd) => (
            <div key={fd.key} className="sp-field">
              <label>{fd.label}{fd.unit ? ` (${fd.unit})` : ''}
                {fd.type === 'yesno' ? <select value={form.fields[fd.key] === true ? 'yes' : form.fields[fd.key] === false ? 'no' : ''} onChange={(e) => change({ fields: { ...form.fields, [fd.key]: e.target.value === 'yes' ? true : e.target.value === 'no' ? false : '' } })}>
                  <option value="">—</option><option value="yes">Yes</option><option value="no">No</option></select>
                  : fd.type === 'choice' ? <select value={String(form.fields[fd.key] ?? '')} onChange={(e) => change({ fields: { ...form.fields, [fd.key]: e.target.value } })}>
                    <option value="">—</option>{(fd.choices ?? []).map((c) => <option key={c} value={c}>{c}</option>)}</select>
                    : <input type={fd.type === 'number' ? 'number' : fd.type === 'date' ? 'date' : 'text'} value={String(form.fields[fd.key] ?? '')}
                      onChange={(e) => change({ fields: { ...form.fields, [fd.key]: fd.type === 'number' && e.target.value !== '' ? Number(e.target.value) : e.target.value } })} />}
              </label>
              <button className="mf-drop" title="Stop asking this for every one of this kind" onClick={() => dropField(fd.key)}>×</button>
            </div>
          ))}
          {newField ? (
            <div className="sp-newfield">
              <input autoFocus placeholder="Field name, e.g. Soil" value={newField.label} onChange={(e) => setNewField({ ...newField, label: e.target.value })} maxLength={60} />
              <select value={newField.type} onChange={(e) => setNewField({ ...newField, type: e.target.value as FieldDef['type'] })}>
                <option value="text">Words</option><option value="number">A number</option><option value="choice">One of a list</option><option value="date">A date</option><option value="yesno">Yes or no</option>
              </select>
              {newField.type === 'choice' && <input placeholder="Choices, with commas" value={newField.choices} onChange={(e) => setNewField({ ...newField, choices: e.target.value })} />}
              <div className="sp-row"><button className="solid" onClick={addField}>Add for every {label.toLowerCase().replace(/s$/, '')}</button><button className="ghost" onClick={() => setNewField(null)}>Cancel</button></div>
            </div>
          ) : <button className="link sp-addfield" onClick={() => setNewField({ label: '', type: 'text', choices: '' })}>+ Add a field for every {label.toLowerCase().replace(/s$/, '')}</button>}
          <label>Notes<textarea rows={3} value={form.notes} onChange={(e) => change({ notes: e.target.value })} /></label>
          <div className="sp-row"><button className="solid" disabled={!dirty || busy} onClick={save}>{busy ? 'Saving…' : 'Save changes'}</button>{dirty && <span className="hint">Not saved yet</span>}</div>
        </section>

        {other.length > 0 && (
          <details className="sp-other">
            <summary>Other details it came with</summary>
            <dl className="facts">{other.map(([k, v]) => <div key={k} className="sp-kv"><dt>{k.replace(/_/g, ' ')}</dt><dd>{String(v)}</dd></div>)}</dl>
          </details>
        )}

        <section className="sp-history">
          <h3>History</h3>
          {info.history.length === 0 ? <p className="hint">No changes since it was drawn.</p> : (
            <ol className="story">
              {info.history.map((v) => (
                <li key={v.uid}>
                  <div className="when">{when(v.at)}</div>
                  <div className="what">{WHY[v.why] ?? (v.why.startsWith('merged into') ? 'Joined into another area' : v.why)}
                    <span>{v.area_m2 != null ? ` · was ${land(v.area_m2, u.area)}` : v.length_m != null ? ` · was ${f.len(v.length_m)}` : ''}{v.name && v.name !== s.name ? ` · named ${v.name}` : ''}</span></div>
                  {!v.was_removed && <button className="link" onClick={() => putBack(v.uid, v.at)}>Put back</button>}
                </li>
              ))}
            </ol>
          )}
        </section>
        {err && <p className="err">{err}</p>}
      </article>
    </aside>
  )
}
