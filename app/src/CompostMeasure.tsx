// How much is in a compost cage, pit or heap: its size and depth give the volume; what is in it (or a weighed bucket)
// gives the weight. Saved on the batch as a "measured" entry, so the heap's growth can be followed over time.
import { useEffect, useMemo, useRef, useState } from 'react'
import { addBook, type Settings } from './farm'
import { num, today } from './Register'

type Shape = 'box' | 'round'
type Unit = 'ft' | 'm'
// Loose bulk density, kg per cubic metre: rough ranges for what farm heaps hold.
const MIXES: { key: string; label: string; lo: number; hi: number }[] = [
  { key: 'greens', label: 'Mostly fresh weeds and grass', lo: 150, hi: 300 },
  { key: 'mixed', label: 'Weeds, grass and cow dung, partly broken down', lo: 350, hi: 500 },
  { key: 'done', label: 'Finished vermicompost (dark, crumbly)', lo: 500, hi: 650 },
]
const FT3_PER_M3 = 35.3147
const M_PER_FT = 0.3048

type Saved = { shape: Shape; unit: Unit; len: string; wid: string; dia: string; tall: string; mix: string; bucketL: string; bucketKg: string }
const KEY = (uid: string) => `fs-measure-${uid}`

export function CompostMeasure({ settings, batch, onDone, onCancel }: {
  settings: Settings; batch: { uid: string; code: string }; onDone: () => void; onCancel: () => void
}) {
  const saved: Partial<Saved> = (() => { try { return JSON.parse(localStorage.getItem(KEY(batch.uid)) || '{}') } catch { return {} } })()
  const [shape, setShape] = useState<Shape>(saved.shape ?? 'box')
  const [unit, setUnit] = useState<Unit>(saved.unit ?? 'ft')
  const [len, setLen] = useState(saved.len ?? '')
  const [wid, setWid] = useState(saved.wid ?? '')
  const [dia, setDia] = useState(saved.dia ?? '')
  const [tall, setTall] = useState(saved.tall ?? '')
  const [depths, setDepths] = useState('')
  const [mix, setMix] = useState(saved.mix ?? 'greens')
  const [bucketL, setBucketL] = useState(saved.bucketL ?? '20')
  const [bucketKg, setBucketKg] = useState(saved.bucketKg ?? '')
  const [day, setDay] = useState(today())
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const box = useRef<HTMLElement>(null)
  useEffect(() => { box.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }, [batch.uid])

  const n = (s: string) => { const v = parseFloat(s.replace(',', '.')); return isFinite(v) && v > 0 ? v : null }
  const r = useMemo(() => {
    // Depth of the material: the average of the depths measured (in several places, as a heap is never flat).
    const ds = depths.split(/[\s,;]+/).map(n).filter((v): v is number => v != null)
    const depth = ds.length ? ds.reduce((a, b) => a + b, 0) / ds.length : null
    const toM = (v: number | null) => (v == null ? null : unit === 'ft' ? v * M_PER_FT : v)
    const area = shape === 'box' ? (n(len) && n(wid) ? toM(n(len))! * toM(n(wid))! : null)
      : (n(dia) ? Math.PI * (toM(n(dia))! / 2) ** 2 : null)
    if (area == null || depth == null) return null
    const m3 = area * toM(depth)!
    const full = n(tall) ? Math.min(100, Math.round((depth / n(tall)!) * 100)) : null
    const perL = n(bucketKg) && n(bucketL) ? n(bucketKg)! / n(bucketL)! : null
    const m = MIXES.find((x) => x.key === mix) ?? MIXES[0]
    const kg = perL ? { lo: m3 * 1000 * perL, hi: m3 * 1000 * perL, how: `${num(n(bucketKg)!, 1)} kg in a ${num(n(bucketL)!, 0)} L bucket` }
      : { lo: m3 * m.lo, hi: m3 * m.hi, how: m.label.toLowerCase() }
    return { m3, ft3: m3 * FT3_PER_M3, litres: m3 * 1000, depth, nDepths: ds.length, full, kg }
  }, [shape, unit, len, wid, dia, tall, depths, mix, bucketL, bucketKg])

  const kgText = (k: { lo: number; hi: number }) => {
    const f = (v: number) => (v >= 1000 ? `${num(v / 1000, 1)} t` : `${num(Math.round(v / 10) * 10, 0)} kg`)
    return Math.abs(k.hi - k.lo) < 1 ? `about ${f(k.lo)}` : `${f(k.lo)} to ${f(k.hi)}`
  }

  const save = async () => {
    if (!r) return
    setBusy(true); setErr(null)
    try {
      const size = shape === 'box' ? `${len} × ${wid} ${unit}` : `${dia} ${unit} across`
      const note = `${size}, filled ${num(r.depth, 1)} ${unit} deep${r.nDepths > 1 ? ` (average of ${r.nDepths} places)` : ''}`
        + `${r.full != null ? `, ${r.full}% full` : ''}: ${num(r.m3, 2)} m³ (${num(r.ft3, 0)} cu ft). Weight ${kgText(r.kg)} (${r.kg.how}).`
      await addBook(settings, 'compost_logs', { batch_uid: batch.uid, day, what: 'measured', qty: Math.round(r.m3 * 100) / 100, unit: 'm³', notes: note })
      localStorage.setItem(KEY(batch.uid), JSON.stringify({ shape, unit, len, wid, dia, tall, mix, bucketL, bucketKg }))
      onDone()
    } catch (e) { setErr(String((e as Error).message ?? e)) } finally { setBusy(false) }
  }

  return (
    <section className="fcard cm" ref={box}>
      <div className="cardhead"><h3 className="serif">How much is in {batch.code}?</h3></div>
      <div className="cm-row">
        <div className="seg">{(['box', 'round'] as const).map((k) => <button key={k} className={shape === k ? 'on' : ''} onClick={() => setShape(k)}>{k === 'box' ? 'Cage, bed or box' : 'Round pit or ring'}</button>)}</div>
        <div className="seg">{(['ft', 'm'] as const).map((k) => <button key={k} className={unit === k ? 'on' : ''} onClick={() => setUnit(k)}>{k === 'ft' ? 'Feet' : 'Metres'}</button>)}</div>
      </div>
      <div className="cm-grid">
        {shape === 'box' ? <>
          <label>Length ({unit})<input inputMode="decimal" value={len} onChange={(e) => setLen(e.target.value)} placeholder="10" /></label>
          <label>Width ({unit})<input inputMode="decimal" value={wid} onChange={(e) => setWid(e.target.value)} placeholder="5" /></label>
        </> : <label>Across ({unit})<input inputMode="decimal" value={dia} onChange={(e) => setDia(e.target.value)} placeholder="4" /></label>}
        <label>Height of the cage ({unit}, optional)<input inputMode="decimal" value={tall} onChange={(e) => setTall(e.target.value)} placeholder="4" /></label>
        <label className="cm-wide">How deep it is filled ({unit})<input value={depths} onChange={(e) => setDepths(e.target.value)} placeholder="2  or several: 1.8, 2.2, 2, 1.9" />
          <small className="hint">Push a stick down in 3 or 4 places and measure each: a heap is never flat. They are averaged.</small></label>
      </div>
      <fieldset className="cm-mix">
        <legend>What is in it</legend>
        {MIXES.map((m) => <label key={m.key}><input type="radio" name={`mix-${batch.uid}`} checked={mix === m.key && !n(bucketKg)} onChange={() => { setMix(m.key); setBucketKg('') }} /> {m.label} <small className="hint">{m.lo}–{m.hi} kg a m³</small></label>)}
        <div className="cm-bucket">Or weigh a bucketful: <input inputMode="decimal" value={bucketKg} onChange={(e) => setBucketKg(e.target.value)} placeholder="kg" /> kg in a <input inputMode="decimal" value={bucketL} onChange={(e) => setBucketL(e.target.value)} /> litre bucket, filled level and not pressed down.</div>
      </fieldset>
      {r ? (
        <div className="cm-out">
          <div><b>{num(r.m3, 2)} m³</b><span>{num(r.ft3, 0)} cu ft · {num(Math.round(r.litres / 10) * 10, 0)} litres{r.full != null ? ` · ${r.full}% full` : ''}</span></div>
          <div><b>{kgText(r.kg)}</b><span>{n(bucketKg) ? 'from your bucket' : 'a rough range for that mix; a weighed bucket makes it exact'}</span></div>
        </div>
      ) : <p className="hint">Fill in the size and how deep it is filled.</p>}
      {err && <p className="banner warn">{err}</p>}
      <div className="row">
        <label className="cm-day">On<input type="date" value={day} onChange={(e) => setDay(e.target.value)} /></label>
        <button className="primary" onClick={save} disabled={!r || busy} aria-busy={busy}>Save on the batch</button>
        <button className="ghost" onClick={onCancel}>Cancel</button>
      </div>
    </section>
  )
}
