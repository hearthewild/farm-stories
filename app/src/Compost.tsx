// Compost and manure: each batch made on the farm, solid (heaps, pits, vermicompost) or liquid (jeevamrutham, the fish
// pond's water in the manure tank), where it is made and from what, the work done on it, and how much went where.
import { useState } from 'react'
import { getUnits, inUnits } from './lib/units'
import { addBookMedia, type BookRow, type RecordMedia, type Settings } from './farm'
import { WaterChain, type Flow } from './Animals'
import { CompostMeasure } from './CompostMeasure'
import { cap, MediaStrip, niceDay, noPhoto, num, RecordForm, removeRecord, Tile, today, usePlaces, useWork, type Field } from './Register'

type Log = BookRow & { day: string; what: string; qty?: number; unit?: string; temp_c?: number; area?: string | null; notes?: string; media: RecordMedia[] }
type Batch = BookRow & { code: string; name?: string; kind: 'solid' | 'liquid'; method?: string; started_on?: string; ready_on?: string; status: string; volume?: number; unit?: string
  inputs?: { what: string; qty?: number; unit?: string }[]; place?: string | null; place_litres?: number | null; source?: string | null; stock?: string | null; notes?: string
  logs: Log[]; applied: number; age_days: number | null; days_to_ready: number | null; last_turned: string | null; media: RecordMedia[] }
type Compost = { batches: Batch[]; kinds: string[]; methods: string[]; statuses: string[]; log_whats: string[]
  places: { uid: string; name: string; layer: string; litres: number | null }[]
  totals: { making: number; ready: number; liquid_l: number; solid_kg: number; year: number }; how: string }

const STATE: Record<string, string> = { making: 'Making', ready: 'Ready to use', used: 'All used', failed: 'Failed' }
const LOG_IC: Record<string, string> = { added: '➕', turned: '🔄', stirred: '🥄', watered: '💧', checked: '🌡️', measured: '📏', 'topped up': '🪣', drained: '🚰', applied: '🌱' }

export function CompostPage({ settings, live }: { settings: Settings; live: boolean }) {
  const { data: C, err, load } = useWork<Compost>(settings, 'compost')
  const { data: flow } = useWork<Flow>(settings, 'waterflow')
  const places = usePlaces(settings)
  const [show, setShow] = useState<'all' | 'solid' | 'liquid'>('all')
  const [form, setForm] = useState<Record<string, unknown> | null>(null)
  const [log, setLog] = useState<Record<string, unknown> | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [measure, setMeasure] = useState<{ uid: string; code: string } | null>(null)
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep the compost records.</p></div>
  if (!C) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const t = C.totals
  const placeChoices: [string, string][] = C.places.map((p) => [p.uid, `${p.name}${p.litres ? ` (${num(p.litres, 0)} L)` : ''}`])
  const batchFields: Field[] = [
    { key: 'kind', label: 'Solid or liquid', type: 'select', required: true, choices: [['solid', 'Solid (heap, pit, vermicompost)'], ['liquid', 'Liquid (jeevamrutham, pond water)']] },
    { key: 'method', label: 'How it is made', type: 'select', choices: C.methods.map((m) => [m, cap(m)]) },
    { key: 'name', label: 'Name (optional)', placeholder: 'Monsoon heap' },
    { key: 'started_on', label: 'Started on', type: 'date' }, { key: 'ready_on', label: 'Ready on (or expected)', type: 'date' },
    { key: 'spot_uid', label: 'Made in', type: 'select', choices: placeChoices, hint: 'Compost places and tanks from the farm map.' },
    { key: 'source_group_uid', label: 'From the animals', type: 'group', hint: 'The fish pond, the cow shed.' },
    { key: 'volume', label: 'How much it made', type: 'number' }, { key: 'unit', label: 'Unit', placeholder: 'kg, L' },
    { key: 'status', label: 'State', type: 'select', choices: C.statuses.map((s) => [s, STATE[s] ?? cap(s)]) },
    { key: 'stock_uid', label: 'Count it into Stock as', type: 'stock', hint: 'When ready, the amount is added to this stock item; applying it takes it out.' },
    { key: 'notes', label: 'What went in, and notes', type: 'notes' },
  ]
  const logFields: Field[] = [
    { key: 'day', label: 'Day', type: 'date', required: true }, { key: 'what', label: 'What was done', type: 'select', required: true, choices: C.log_whats.map((w) => [w, cap(w)]) },
    { key: 'qty', label: 'How much', type: 'number' }, { key: 'unit', label: 'Unit', placeholder: 'L, kg, buckets' },
    { key: 'temp_c', label: 'Heat inside (°C)', type: 'number' }, { key: 'area_uid', label: 'Applied on which block', type: 'area' },
    { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const keepFile = async (r: BookRow) => { if (file) await addBookMedia(settings, 'compost_logs', r.uid, file).catch(noPhoto) }
  const shown = C.batches.filter((b) => show === 'all' || b.kind === show)
  return (
    <div className="page compost">
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Compost and manure</p><h1 className="serif">What the farm makes to feed its soil.</h1></div>
        <div className="row no-print">
          <div className="seg">{(['all', 'solid', 'liquid'] as const).map((k) => <button key={k} className={show === k ? 'on' : ''} onClick={() => setShow(k)}>{k === 'all' ? 'All' : cap(k)}</button>)}</div>
          <button className="primary" onClick={() => setForm({ kind: 'solid', method: 'heap', started_on: today(), status: 'making' })}>Start a batch</button>
        </div>
      </div>
      <section className="money-top">
        <Tile label="Being made" value={t.making} sub={`${t.ready} ready to use`} />
        <Tile label={`Liquid made in ${t.year}`} value={`${num(t.liquid_l, 0)} L`} tone="in" />
        <Tile label={`Solid made in ${t.year}`} value={`${num(t.solid_kg, 0)} kg`} tone="in" />
      </section>
      {form && <RecordForm settings={settings} kind="compost_batches" fields={batchFields} places={places} start={form} title={form.uid ? `Change batch ${String(form.code)}` : 'A batch of compost or manure'}
        onDone={() => { setForm(null); load() }} onCancel={() => setForm(null)} />}
      {log && <RecordForm settings={settings} kind="compost_logs" fields={logFields} places={places} start={log} title={`Work on ${String(log._code)}`}
        extra={(d) => d.uid ? null : <label className="mf-file">A photo (optional)<input type="file" accept="image/*,video/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>}
        hasFile={!!file} onMoved={async (r) => { if (r) await keepFile(r); setFile(null); load() }}
        onDone={async (r) => { await keepFile(r); setFile(null); setLog(null); load() }} onCancel={() => { setLog(null); setFile(null) }} />}
      {measure && <CompostMeasure settings={settings} batch={measure} onDone={() => { setMeasure(null); load() }} onCancel={() => setMeasure(null)} />}
      {flow && flow.links.some((l) => l.carries === 'manure water') && <WaterChain flow={flow} title="Where the liquid manure comes from" />}
      {shown.length === 0 && <section className="fcard empty-state"><p className="serif">No batches yet.</p><p className="hint">Start one for each heap, pit or drum: what went in, where it is, and when it should be ready. Turning, stirring and using it go in as work on the batch.</p></section>}
      <section className="stock-grid compost-grid">
        {shown.map((b) => (
          <div key={b.uid} className={`fcard stock-card cb-${b.kind} nb-${b.status}`}>
            <div className="cardhead"><h3 className="serif">{b.kind === 'liquid' ? '🫙' : '🪱'} {b.name || cap(b.method ?? b.kind)}</h3><span className="tag">{b.code}</span></div>
            <span className="ml-tags"><span className={`tag k-${b.kind}`}>{cap(b.kind)}</span><span className="tag">{STATE[b.status] ?? b.status}</span>
              {b.days_to_ready != null && <span className="tag">{b.days_to_ready > 0 ? `ready in ${b.days_to_ready} days` : 'should be ready'}</span>}</span>
            {b.volume ? <b className="have">{num(b.volume, 0)} <small>{b.unit}{b.applied ? `, ${num(b.applied, 0)} used` : ''}</small></b> : null}
            <small>{[b.place ? `in ${b.place}${b.place_litres ? ` (${num(b.place_litres, 0)} L)` : ''}` : null, b.source ? `from ${b.source}` : null,
              b.started_on ? `started ${niceDay(b.started_on)}` : null, b.age_days != null ? `${b.age_days} days old` : null,
              b.last_turned ? `last turned ${niceDay(b.last_turned)}` : null, b.stock ? `counted into Stock as ${b.stock}` : null].filter(Boolean).join(' · ')}</small>
            {b.notes && <p className="as-notes">{b.notes}</p>}
            <MediaStrip settings={settings} kind="compost_batches" uid={b.uid} media={b.media} onChange={load} />
            {b.logs.length > 0 && <ul className="moves">{b.logs.map((l) => <li key={l.uid}><span>{LOG_IC[l.what] ?? '•'} {niceDay(l.day)}: {l.what}{l.qty ? ` ${num(l.qty)} ${l.unit ?? b.unit ?? ''}` : ''}{l.temp_c != null ? ` · ${inUnits(`${num(l.temp_c, 0)} °C`, getUnits())}` : ''}{l.area ? ` on ${l.area}` : ''}{l.notes ? ` · ${l.notes}` : ''}</span>
              <MediaStrip settings={settings} kind="compost_logs" uid={l.uid} media={l.media} onChange={load} add={false} />
              <button className="ghost small no-print" onClick={() => removeRecord(settings, 'compost_logs', l.uid, 'this entry', load)}>×</button></li>)}</ul>}
            <div className="row no-print">
              <button className="ghost small" onClick={() => setLog({ batch_uid: b.uid, _code: b.code, day: today(), what: b.kind === 'liquid' ? 'stirred' : 'turned' })}>{b.kind === 'liquid' ? 'Stirred' : 'Turned'}</button>
              <button className="ghost small" onClick={() => setLog({ batch_uid: b.uid, _code: b.code, day: today(), what: 'applied', unit: b.unit })}>Used on a block</button>
              {b.kind === 'solid' && <button className="ghost small" onClick={() => setMeasure({ uid: b.uid, code: b.code })}>Measure</button>}
              <button className="ghost small" onClick={() => setLog({ batch_uid: b.uid, _code: b.code, day: today(), what: 'checked' })}>Other work</button>
              <button className="ghost small" onClick={() => setForm({ ...b })}>Update</button>
              <button className="ghost small" onClick={() => removeRecord(settings, 'compost_batches', b.uid, `batch ${b.code}`, load)}>Delete</button>
            </div>
          </div>
        ))}
      </section>
      <p className="hint">{C.how}</p>
    </div>
  )
}
