// Watering and pipes: each time a zone or line is watered and for how long, which gives the water used (minutes ×
// the zone's design flow, or the flow typed in); and the pipelines, valves and zones, planned or built.
import { fmt, useUnits } from './lib/units'
import { Fragment, useEffect, useRef, useState } from 'react'
import { addPipe, dropPipe, setPipe, type BookRow, type MapTable, type Settings, type ShapeRef } from './farm'
import { ask } from './lib/ask'
import { Bars, cap, niceDay, num, RecordForm, removeRecord, Tile, today, usePlaces, useWork, YearPick, type Field } from './Register'

type Run = BookRow & { day: string; start?: string; minutes: number; where: string; source?: string; litres?: number; flow_lph?: number }
type Pipe = { uid: string; name: string; pipe?: string; diameter_mm?: number; length_m: number; state: string; phase?: number; serves?: string; from?: string; to?: string; flow_lph?: number | null; built_on?: string; notes?: string; placeholder?: boolean }
type Zone = { uid: string; parts: string[]; name: string; valve?: string; flow_lph: number | null; state: string; phase?: number; drippers?: number; notes?: string; placeholder?: boolean }
type Irr = { runs: Run[]; sources: string[]; how: string
  pipes: { pipes: Pipe[]; zones: Zone[]; valves: { uid: string; name: string; state: string; bar?: number; placeholder?: boolean }[]; totals: { built_m: number; planned_m: number } }
  totals: { litres: number; m3: number; hours: number; runs: number; pump_kwh: number; no_flow: number }
  by_month: { month: string; litres: number }[]; by_zone: { name: string; litres: number; minutes: number; runs: number }[]; by_source: { source: string; litres: number }[] }

const litres = (l: number) => l >= 10000 ? `${num(l / 1000)} m³` : `${num(l, 0)} L`

type Kind = 'pipe' | 'zone' | 'valve'
const KIND_WORD: Record<Kind, string> = { pipe: 'pipeline', zone: 'zone', valve: 'valve' }

export function IrrigationPage({ settings, live, onChanged, onShowShape }: { settings: Settings; live: boolean; onChanged?: () => void; onShowShape?: (r: ShapeRef) => void }) {
  const u = useUnits()
  const [year, setYear] = useState(new Date().getFullYear())
  const { data: w, stale, err, load } = useWork<Irr>(settings, 'irrigation', { from: `${year}-01-01`, to: `${year}-12-31` })
  const places = usePlaces(settings)
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  const [msg, setMsg] = useState('')
  const [edit, setEdit] = useState<{ kind: 'pipe' | 'zone'; d: Record<string, unknown> } | null>(null)
  const [adding, setAdding] = useState<Kind | null>(null)
  const [placed, setPlaced] = useState<{ kind: Kind; name: string; ref: ShapeRef } | null>(null)
  const toDraw = (table: MapTable, uid: string) => onShowShape && <button className="tag warn" onClick={() => onShowShape({ table, uid })} title="A placeholder in the middle of the farm map: draw it where it really is">✎ draw it on the map</button>
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep the watering record.</p></div>
  if (!w) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const t = w.totals
  const fields: Field[] = [
    { key: 'day', label: 'Day', type: 'date', required: true }, { key: 'start', label: 'Started at', type: 'time' },
    { key: 'minutes', label: 'For how many minutes', type: 'number', required: true },
    { key: 'zone_uid', label: 'Which zone', type: 'zone' }, { key: 'line_uid', label: 'Or which pipe line', type: 'line' },
    { key: 'source', label: 'Water from', type: 'select', choices: w.sources.map((s) => [s, cap(s)]) },
    { key: 'pump_uid', label: 'Pump', type: 'pump' },
    { key: 'flow_lph', label: 'Flow (litres an hour)', type: 'number', hint: 'Leave empty to use the zone\'s design flow.' },
    { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const P = w.pipes
  const toggle = (uid: string, state: string) => setPipe(settings, uid, { state: state === 'built' ? 'planned' : 'built', built_on: state === 'built' ? null : today() })
    .then(() => { setMsg(''); load() }).catch((e: Error) => setMsg(e.message))
  const drop = async (uid: string, what: string) => {
    if (await ask(`Delete ${what}? It comes off the farm map too; waterings that named it keep their water. It stays in the farm file, marked deleted.`))
      dropPipe(settings, uid).then(() => { setMsg(''); load() }).catch((e: Error) => setMsg(e.message))
  }
  return (
    <div className={`page irrigation${stale ? ' reading' : ''}`}>
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Watering and pipes</p><h1 className="serif">When each zone was watered, how long, and the water it took.</h1></div>
        <div className="row no-print"><YearPick year={year} setYear={setYear} /><button className="primary" onClick={() => setForm({ day: today(), minutes: 60 })}>Add a watering</button></div>
      </div>
      {stale && <p className="hint page-reading" role="status">{err || `Reading ${year}…`}</p>}
      <section className="money-top">
        <Tile label={`Water given in ${year}`} value={litres(t.litres)} sub={`${t.runs} watering${t.runs === 1 ? '' : 's'}, ${num(t.hours)} hours`} tone="in" />
        <Tile label="Pump energy" value={`${num(t.pump_kwh)} kWh`} sub="from the pumps' power and hours" />
        <Tile label="Pipes" value={`${fmt(u).len(P.totals.built_m)} built`} sub={`${fmt(u).len(P.totals.planned_m)} planned`} />
        {t.no_flow > 0 && <Tile label="No flow known" value={t.no_flow} sub="give these a zone or a flow to count their water" tone="warn" />}
      </section>
      {form && <RecordForm settings={settings} kind="irrigation_runs" fields={fields} places={places} start={form} title={form.uid ? 'Change the watering' : 'A watering'}
        onDone={() => { setForm(null); load() }} onCancel={() => setForm(null)} />}
      {w.runs.length > 0 && (
        <section className="frow two-col">
          <div className="fcard"><div className="cardhead"><h2 className="serif">By zone</h2></div><Bars rows={w.by_zone} value="litres" label="name" fmt={litres} /></div>
          <div className="fcard"><div className="cardhead"><h2 className="serif">By month</h2></div><Bars rows={w.by_month} value="litres" label="month" fmt={litres} />
            <p className="hint">{w.by_source.map((s) => `${cap(s.source)}: ${litres(s.litres)}`).join(' · ')}</p></div>
        </section>
      )}
      <section className="fcard">
        <div className="cardhead"><h2 className="serif">Waterings</h2></div>
        {w.runs.length === 0 ? <p className="hint">Nothing in {year} yet. Add each time a zone is opened: the minutes and the zone's flow give the water used.</p> : (
          <table className="reg-table"><thead><tr><th>Day</th><th>Where</th><th className="n">Minutes</th><th>From</th><th className="n">Water</th><th /></tr></thead>
            <tbody>{w.runs.map((r) => <tr key={r.uid}><td>{niceDay(r.day)}{r.start ? ` ${r.start}` : ''}</td><td>{r.where}</td><td className="n">{num(r.minutes, 0)}</td><td>{r.source ? cap(r.source) : ''}</td>
              <td className="n">{r.litres != null ? litres(r.litres) : <span className="tag warn">flow not known</span>}</td>
              <td className="ml-act no-print"><button className="ghost small" onClick={() => setForm({ ...r })}>Edit</button><button className="ghost small" onClick={() => removeRecord(settings, 'irrigation_runs', r.uid, 'this watering', load)}>Delete</button></td></tr>)}</tbody></table>
        )}
        <p className="hint">{w.how}</p>
      </section>
      <section className="fcard">
        <div className="cardhead"><h2 className="serif">Pipelines</h2>
          <div className="row no-print"><button className="ghost small" onClick={() => setAdding('pipe')}>Add a pipeline</button><button className="ghost small" onClick={() => setAdding('zone')}>Add a zone</button><button className="ghost small" onClick={() => setAdding('valve')}>Add a valve</button></div></div>
        {msg && <p className="err">{msg}</p>}
        {placed && (
          <div className="placed-note" role="status">
            <p><b>{cap(KIND_WORD[placed.kind])} “{placed.name}” added.</b> A placeholder has been put in the middle of the farm map, so you can go and draw it where it really is{placed.kind === 'valve' ? ': drag the point to its place.' : placed.kind === 'pipe' ? ': open it and reshape the short line along the pipe.' : ': open it and reshape the small square to the zone.'}</p>
            <div className="row">{onShowShape && <button className="primary" onClick={() => { onShowShape(placed.ref); setPlaced(null) }}>Draw it on the map now</button>}<button className="ghost" onClick={() => setPlaced(null)}>Later</button></div>
          </div>
        )}
        {adding && <AddForm key={adding} settings={settings} kind={adding} onCancel={() => setAdding(null)}
          onDone={(r, name) => { setPlaced({ kind: adding, name, ref: r }); setAdding(null); load(); onChanged?.() }} />}
        <table className="reg-table"><thead><tr><th>Line</th><th>Pipe</th><th className="n">Length</th><th>Serves</th><th>State</th><th /></tr></thead>
          <tbody>{P.pipes.map((p) => <Fragment key={p.uid}><tr className={edit?.d.uid === p.uid ? 'editing' : ''}><td>{p.name}{p.from ? <small> {p.from} → {p.to}</small> : null} {p.placeholder && toDraw('lines', p.uid)}</td><td>{[p.pipe, p.diameter_mm ? `${p.diameter_mm} mm` : null].filter(Boolean).join(', ')}</td>
            <td className="n">{p.length_m == null ? '' : fmt(u).len(p.length_m)}</td><td>{p.serves ?? ''}{p.phase ? <small> phase {p.phase}</small> : null}</td>
            <td><button className={`tag state-${p.state}`} onClick={() => toggle(p.uid, p.state)} title="Change">{p.state === 'built' ? 'Built' : 'Planned'}</button></td>
            <td className="ml-act no-print"><button className="ghost small" onClick={() => setEdit({ kind: 'pipe', d: { ...p } })}>Edit</button><button className="ghost small" onClick={() => drop(p.uid, p.name)}>Delete</button></td></tr>
            {edit?.kind === 'pipe' && edit.d.uid === p.uid && <tr className="edit-row"><td colSpan={6}>
              <PipeForm key={p.uid} settings={settings} edit={edit} onDone={() => { setEdit(null); load() }} onCancel={() => setEdit(null)} /></td></tr>}</Fragment>)}</tbody></table>
      </section>
      {(P.zones.length > 0 || P.valves.length > 0) && (
        <section className="fcard">
          <div className="cardhead"><h2 className="serif">Zones and valves</h2></div>
          <table className="reg-table"><thead><tr><th>Zone</th><th>Valve</th><th className="n">Design flow</th><th className="n">Drippers</th><th>State</th><th /></tr></thead>
            <tbody>{P.zones.map((z) => <Fragment key={z.uid}><tr className={edit?.d.uid === z.uid ? 'editing' : ''}><td>{z.name}{z.parts.length > 1 ? <small> {z.parts.length} parts on the map</small> : null}{z.notes ? <small> {z.notes}</small> : null} {z.placeholder && toDraw('areas', z.uid)}</td><td>{z.valve ?? ''}</td><td className="n">{z.flow_lph ? `${num(z.flow_lph, 0)} L/h` : ''}</td><td className="n">{z.drippers ?? ''}</td>
              <td><button className={`tag state-${z.state}`} onClick={() => toggle(z.uid, z.state)}>{z.state === 'built' ? 'Built' : 'Planned'}</button></td>
              <td className="ml-act no-print"><button className="ghost small" onClick={() => setEdit({ kind: 'zone', d: { ...z } })}>Edit</button><button className="ghost small" onClick={() => drop(z.uid, z.parts.length > 1 ? `${z.name} (all ${z.parts.length} parts)` : z.name)}>Delete</button></td></tr>
              {edit?.kind === 'zone' && edit.d.uid === z.uid && <tr className="edit-row"><td colSpan={6}>
                <PipeForm key={z.uid} settings={settings} edit={edit} onDone={() => { setEdit(null); load() }} onCancel={() => setEdit(null)} /></td></tr>}</Fragment>)}</tbody></table>
          <p className="hint">{P.valves.filter((v) => v.state === 'built').length} of {P.valves.length} valves and drip fittings built.</p>
          {P.valves.some((v) => v.placeholder) && <p className="hint">Still to draw: {P.valves.filter((v) => v.placeholder).map((v) => <Fragment key={v.uid}>{v.name} {toDraw('spots', v.uid)} </Fragment>)}</p>}
        </section>
      )}
    </div>
  )
}

const PIPE_FIELDS: [string, string, 'text' | 'number' | 'date'][] = [['name', 'Name', 'text'], ['pipe', 'Pipe', 'text'], ['diameter_mm', 'Diameter (mm)', 'number'],
  ['from', 'From', 'text'], ['to', 'To', 'text'], ['serves', 'Serves', 'text'], ['phase', 'Phase', 'number'], ['flow_lph', 'Flow (litres an hour)', 'number'], ['built_on', 'Built on', 'date'], ['notes', 'Notes', 'text']]
const ZONE_FIELDS: [string, string, 'text' | 'number' | 'date'][] = [['name', 'Zone', 'text'], ['valve', 'Valve', 'text'], ['flow_lph', 'Design flow (litres an hour)', 'number'],
  ['drippers', 'Drippers', 'number'], ['phase', 'Phase', 'number'], ['built_on', 'Built on', 'date'], ['notes', 'Notes', 'text']]

/** Change a pipeline or a zone: every field, its state, and notes. A zone drawn as several shapes changes in all of them. */
function PipeForm({ settings, edit, onDone, onCancel }: { settings: Settings; edit: { kind: 'pipe' | 'zone'; d: Record<string, unknown> }; onDone: () => void; onCancel: () => void }) {
  const fields = edit.kind === 'pipe' ? PIPE_FIELDS : ZONE_FIELDS
  const [d, setD] = useState<Record<string, unknown>>(() => ({ ...edit.d }))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const here = useRef<HTMLFormElement>(null)
  useEffect(() => { here.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); here.current?.querySelector('input')?.focus({ preventScroll: true }) }, [])
  return (
    <form ref={here} className="fcard money-form reg-form" onSubmit={(e) => {
      e.preventDefault(); setBusy(true); setErr('')
      const body: Record<string, unknown> = { state: d.state }
      for (const [k] of fields) body[k] = d[k] === undefined || d[k] === '' ? null : d[k]
      setPipe(settings, String(edit.d.uid), body).then(onDone).catch((x: Error) => { setErr(x.message); setBusy(false) })
    }}>
      <p className="eyebrow">{edit.kind === 'pipe' ? 'Change the pipeline' : 'Change the zone'}</p>
      <div className="units-grid">
        {fields.map(([k, label, type]) => <label key={k}>{label}
          <input type={type} value={d[k] == null ? '' : String(d[k])} required={k === 'name'} min={type === 'number' ? 0 : undefined} step="any"
            onChange={(e) => setD({ ...d, [k]: e.target.value })} /></label>)}
        <label>State<select value={String(d.state ?? 'planned')} onChange={(e) => setD({ ...d, state: e.target.value })}>
          <option value="planned">Planned</option><option value="built">Built</option><option value="removed">Taken out</option></select></label>
      </div>
      {edit.kind === 'pipe' && <p className="hint">The length comes from the line drawn on the farm map; move its ends there to change it.</p>}
      {err && <p className="err">{err}</p>}
      <div className="row"><button className="primary" disabled={busy}>Save</button><button type="button" className="ghost" onClick={onCancel}>Cancel</button></div>
    </form>
  )
}

const VALVE_FIELDS: [string, string, 'text' | 'number' | 'date'][] = [['name', 'Valve', 'text'], ['phase', 'Phase', 'number'], ['built_on', 'Built on', 'date'], ['notes', 'Notes', 'text']]

/** A new pipeline, zone or valve. It has no place yet: the farm puts a placeholder on the map, to be drawn there. */
function AddForm({ settings, kind, onDone, onCancel }: { settings: Settings; kind: Kind; onDone: (r: ShapeRef, name: string) => void; onCancel: () => void }) {
  const fields = kind === 'pipe' ? PIPE_FIELDS : kind === 'zone' ? ZONE_FIELDS : VALVE_FIELDS
  const [d, setD] = useState<Record<string, unknown>>({ state: 'planned' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const here = useRef<HTMLFormElement>(null)
  useEffect(() => { here.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); here.current?.querySelector('input')?.focus({ preventScroll: true }) }, [])
  return (
    <form ref={here} className="fcard money-form reg-form" onSubmit={(e) => {
      e.preventDefault(); setBusy(true); setErr('')
      const body: Record<string, unknown> = { kind, state: d.state }
      for (const [k] of fields) if (d[k] !== undefined && d[k] !== '') body[k] = d[k]
      addPipe(settings, body).then((r) => onDone({ table: r.table, uid: r.added }, String(d.name))).catch((x: Error) => { setErr(x.message); setBusy(false) })
    }}>
      <p className="eyebrow">A new {KIND_WORD[kind]}</p>
      <div className="units-grid">
        {fields.map(([k, label, type]) => <label key={k}>{label}
          <input type={type} value={d[k] == null ? '' : String(d[k])} required={k === 'name'} min={type === 'number' ? 0 : undefined} step="any"
            onChange={(e) => setD({ ...d, [k]: e.target.value })} /></label>)}
        <label>State<select value={String(d.state)} onChange={(e) => setD({ ...d, state: e.target.value })}>
          <option value="planned">Planned</option><option value="built">Built</option></select></label>
      </div>
      <p className="hint">It goes on the farm map as a placeholder in the middle of the farm, for you to draw where it really is.</p>
      {err && <p className="err">{err}</p>}
      <div className="row"><button className="primary" disabled={busy}>Add the {KIND_WORD[kind]}</button><button type="button" className="ghost" onClick={onCancel}>Cancel</button></div>
    </form>
  )
}
