// A new plant on the map, kept the way the QGIS map kept them: its kind (picked from the farm's kinds and the plant
// list, which bring its type, layer and whether it is native), the next number for its kind, the tree a climber goes
// up (the nearest free one is chosen for you), where it came from (and its mother plant, for a cutting), when it was
// planted, how many, its height and look on the day, and a name if it has one. A photo can come with it: if the photo
// knows where it was taken (its GPS), the plant can go there instead of where the map was clicked.
import { useEffect, useMemo, useRef, useState } from 'react'
import { addMoment, plantHere, plantsNear, type KindInfo, type NearPlant, type Settings } from '../farm'
import { metresBetween, photoFacts, type PhotoFacts } from '../lib/photoGps'
import { fullName } from '../lib/plantName'
import { fmt, useUnits } from '../lib/units'
import type { Planting } from '../types'
import { kindLine, KindPicker, useKinds } from './KindPicker'
import { isClimber, SOURCES, SOURCE_WHO, sourceText } from './PlantTools'

const todayISO = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10) }

export function NewPlant({ settings, at, plantings, onCancel, onSaved, onMove }: {
  settings: Settings; at: { lon: number; lat: number }; plantings?: Record<string, Planting>
  onCancel: () => void; onSaved: (r: { planting_uid: string; name: string }) => void
  /** move the new plant to another point (the photo's), so the map shows it there */
  onMove?: (p: { lon: number; lat: number }) => void
}) {
  const u = useUnits()
  const kinds = useKinds(settings)
  const [kind, setKind] = useState('')
  const [info, setInfo] = useState<KindInfo | null>(null)
  const [day, setDay] = useState(todayISO())
  const [count, setCount] = useState('1')
  const [from, setFrom] = useState('')
  const [fromText, setFromText] = useState('')
  const [fromWho, setFromWho] = useState('')
  const [mother, setMother] = useState('')
  const [support, setSupport] = useState('')
  const [near, setNear] = useState<NearPlant[] | null>(null)
  const [nearLost, setNearLost] = useState(false)
  const [height, setHeight] = useState('')
  const [look, setLook] = useState<'' | 'Healthy' | 'Stressed'>('')
  const [name, setName] = useState('')
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [photo, setPhoto] = useState<File | null>(null)
  const [facts, setFacts] = useState<PhotoFacts | null>(null)
  const [clicked, setClicked] = useState(at) // where the map was clicked, to go back to
  const [preview, setPreview] = useState('')
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])
  const pickPhoto = async (f: File | null) => {
    setPhoto(f); setFacts(null)
    setPreview(f ? URL.createObjectURL(f) : '')
    if (f) setFacts(await photoFacts(f))
  }
  const photoAt = facts?.lat != null && facts.lon != null ? { lon: facts.lon, lat: facts.lat } : null
  const away = photoAt ? metresBetween(clicked, photoAt) : null
  const usingPhoto = !!photoAt && metresBetween(at, photoAt) < 0.5
  const takenDay = facts?.taken?.slice(0, 10)
  // a new click on the map (not the photo's point) is the new place to go back to
  useEffect(() => { if (!photoAt || metresBetween(at, photoAt) >= 0.5) setClicked(at) }, [at.lon, at.lat]) // eslint-disable-line react-hooks/exhaustive-deps
  // What was typed, as the farm or the plant list knows it (typing a whole name picks it too).
  const known = info ?? (kinds?.kinds.find((k) => k.name.toLowerCase() === kind.trim().toLowerCase() || k.also.some((a) => a.toLowerCase() === kind.trim().toLowerCase())) ?? null)
  const climber = !!known && isClimber(known.form, known.layer)
  // A climber goes up a tree: the trees near the spot, nearest first, the nearest free one chosen.
  useEffect(() => {
    if (!climber) return
    plantsNear(settings, at.lon, at.lat).then((r) => {
      setNear(r.plants); setNearLost(false)
      const pick = r.plants.find((x) => !x.climbers && x.metres <= 3) ?? r.plants.find((x) => x.metres <= 3)
      setSupport(pick ? pick.uid : '')
    }).catch(() => setNearLost(true))
  }, [climber, at.lon, at.lat, settings])
  // A cutting comes from a plant of the same kind.
  const mothers = useMemo(() => Object.entries(plantings ?? {})
    .filter(([, x]) => x.status === 'alive' && known && (x.common_name ?? x.label) === known.name)
    .map(([uid, x]) => [uid, fullName(x)] as [string, string]).sort((a, b) => a[1].localeCompare(b[1], undefined, { numeric: true })), [plantings, known])

  // the plant's id, the same at every try: adding it again after a failure can't make it twice
  const uid = useRef(crypto.randomUUID().replace(/-/g, ''))
  const save = async () => {
    if (busy) return
    const species = kind.trim()
    if (!species) { setErr('Say what it is.'); return }
    const n = Number(count)
    if (!Number.isInteger(n) || n < 1) { setErr('How many should be a whole number, 1 or more.'); return }
    let height_m: number | undefined
    if (height.trim()) {
      const h = Number(height.replace(',', '.'))
      if (!isFinite(h) || h <= 0) { setErr('Give its height as a number.'); return }
      height_m = u.length === 'ft' ? h / 3.28084 : h
    }
    const source = from === 'other' ? fromText.trim() : sourceText(from, fromWho)
    setBusy(true); setErr('')
    try {
      const body = {
        planting_uid: uid.current, lon: at.lon, lat: at.lat, species, planted_on: day, count: n, how: 'tapped', notes: notes.trim() || undefined,
        source: source || undefined, mother_uid: from === 'cutting' && mother ? mother : undefined,
        ...(climber ? (support ? { support_uid: support } : near ? { support: 'none' as const } : {}) : {}),
        height_m, health: look || undefined, nickname: name.trim() || undefined,
      }
      const r = await plantHere(settings, body)
      const label = r.label ?? species     // saved at an earlier try: the answer is only its id
      if (photo) {
        // the photo goes into its story as its first moment, on the day it was taken
        // (some cameras write a day that doesn't exist, like 0000-00-00: today, then)
        const taken = facts?.taken ? new Date(`${facts.taken}:00`) : null
        const when = taken && !isNaN(taken.getTime()) ? taken : new Date()
        await addMoment(settings, { planting: r.planting_uid, label, kind: 'photo', at: when.toISOString().replace(/\.\d+Z$/, 'Z'),
          notes: usingPhoto ? 'Placed on the map where this photo was taken' : '', photo })
          .catch(() => setErr('The plant is added, but its photo did not save: add it from its story.'))
      }
      onSaved({ planting_uid: r.planting_uid, name: `${name.trim() ? `${name.trim()} (` : ''}${label}${r.number != null ? ` #${r.number}` : ''}${name.trim() ? ')' : ''}` })
    } catch (e) { setErr((e as Error).message); setBusy(false) }
  }

  return (
    <form className="fm-form np" onSubmit={(e) => { e.preventDefault(); save() }}>
      <header className="np-head">
        <span className="np-badge" aria-hidden>🌱</span>
        <div><h3>A new plant here</h3><p>It gets the next number for its kind.</p></div>
      </header>
      <label>What is it
        <KindPicker value={kind} onChange={(x) => { setKind(x); setInfo(null) }} onPick={setInfo} kinds={kinds?.kinds} autoFocus />
      </label>
      {known && (
        <p className="np-kind">
          <span className={`kp-dot l-${(known.layer ?? 'none').toLowerCase().replace(/\s+/g, '-')}`} aria-hidden />
          <span>{[known.sci, kindLine(known)].filter(Boolean).join(' · ')}{!known.on_farm && <b> · new to the farm</b>}</span>
        </p>
      )}
      {known?.note && <p className="np-warn">{known.note}</p>}

      {climber && (
        <label>Climbs on
          <select value={support} onChange={(e) => setSupport(e.target.value)}>
            <option value="">No tree</option>
            {(near ?? []).map((x) => <option key={x.uid} value={x.uid}>{x.nickname ? `${x.nickname} (${x.name})` : x.name} · {fmt(u).len(x.metres)}{x.climbers ? ` · ${x.climbers} on it` : ''}</option>)}
          </select>
          <small className="np-note">{nearLost ? 'The trees nearby could not be read. You can set its tree later.' : near === null ? 'Looking for trees nearby…' : near.length ? 'The nearest free tree is chosen: change it if it went up another.' : `No tree within ${fmt(u).len(15)}: put it next to the tree it climbs.`}</small>
        </label>
      )}

      <div className="np-field np-photo">
        <span>A photo of it</span>
        {!photo ? (
          <label className="np-photo-pick">
            <input type="file" accept="image/*,.heic,.heif" onChange={(e) => pickPhoto(e.target.files?.[0] ?? null)} />
            <span aria-hidden>📷</span> Add a photo <small>optional: if it knows where it was taken, the plant can go there</small>
          </label>
        ) : (
          <div className="np-photo-got">
            {preview && <img src={preview} alt="" />}
            <div>
              <b>{photo.name}</b>
              {facts === null ? <small>Reading where it was taken…</small>
                : photoAt && away != null && away > 2000 ? <small>Taken {away >= 10000 ? `${Math.round(away / 1000)} km` : `${(away / 1000).toFixed(1)} km`} away from here: not on the farm, so the plant stays where you clicked.</small>
                : photoAt ? (
                  <>
                    <small>📍 It knows where it was taken: {away! < 1 ? 'right where you clicked' : `${fmt(u).len(away!)} from where you clicked`}. A phone's GPS is good to about {fmt(u).len(5)}.</small>
                    <span className="np-photo-use" role="radiogroup" aria-label="Where to put the plant">
                      <button type="button" role="radio" aria-checked={usingPhoto} className={usingPhoto ? 'on' : ''} onClick={() => onMove?.(photoAt)}>Where the photo was taken</button>
                      <button type="button" role="radio" aria-checked={!usingPhoto} className={!usingPhoto ? 'on' : ''} onClick={() => onMove?.(clicked)}>Where I clicked</button>
                    </span>
                  </>
                ) : <small>This photo doesn't say where it was taken (location may have been off on the phone): the plant goes where you clicked.</small>}
              {takenDay && takenDay !== day && takenDay <= todayISO() && <button type="button" className="link" onClick={() => setDay(takenDay)}>Taken on {takenDay}: use it as the planted day</button>}
            </div>
            <button type="button" className="x" onClick={() => { pickPhoto(null); if (usingPhoto) onMove?.(clicked) }} aria-label="Leave the photo out" title="Leave the photo out">×</button>
          </div>
        )}
      </div>

      <div className="np-two">
        <label>Planted on<input type="date" value={day} max={todayISO()} onChange={(e) => setDay(e.target.value)} /></label>
        <label>How many here<input inputMode="numeric" value={count} onChange={(e) => setCount(e.target.value)} /></label>
      </div>

      <div className="np-field">
        <span>Came from</span>
        <div className="np-chips" role="radiogroup" aria-label="Came from">
          {SOURCES.map(([k, l]) => <button key={k} type="button" role="radio" aria-checked={from === k} className={from === k ? 'on' : ''} onClick={() => setFrom(from === k ? '' : k)}>{l}</button>)}
        </div>
        {from === 'other' && <input value={fromText} onChange={(e) => setFromText(e.target.value)} placeholder="where it came from" />}
        {SOURCE_WHO[from] && <input value={fromWho} onChange={(e) => setFromWho(e.target.value)} aria-label={SOURCE_WHO[from][0]} placeholder={`${SOURCE_WHO[from][0]}? ${SOURCE_WHO[from][1]}`} />}
        {from === 'cutting' && (
          <select value={mother} onChange={(e) => setMother(e.target.value)} aria-label="Its mother plant">
            <option value="">Which plant? (not known)</option>
            {mothers.map(([uid, n]) => <option key={uid} value={uid}>{n}</option>)}
          </select>
        )}
      </div>

      <div className="np-two">
        <label>Height now<span className="pt-unit"><input inputMode="decimal" value={height} onChange={(e) => setHeight(e.target.value)} placeholder="optional" /><span>{u.length === 'ft' ? 'ft' : 'm'}</span></span></label>
        <label>How it looks<select value={look} onChange={(e) => setLook(e.target.value as typeof look)}>
          <option value="">Not noted</option><option value="Healthy">Healthy</option><option value="Stressed">Stressed</option>
        </select></label>
      </div>
      <label>Its own name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="optional: you can name it later" maxLength={60} /></label>
      <label>Notes<input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="optional" /></label>
      {err && <p className="pt-err" role="alert">{err}</p>}
      <div className="sp-row"><button className="solid" disabled={busy || !kind.trim()}>{busy ? 'Adding…' : 'Add it'}</button><button type="button" className="ghost" onClick={onCancel}>Cancel</button></div>
    </form>
  )
}
