import { saveAndSay } from './lib/PictureMenu'
import { ask } from './lib/ask'
import { useCallback, useEffect, useRef, useState, type InputHTMLAttributes } from 'react'
import { acceptDoc, changeDoc, docBlob, dropDoc, getDocs, getLand, getSoil, getToCheck, getVault, readDoc, throwDoc, uploadDoc, vaultDo, type Settings } from './farm'
import type { DocList, FarmDoc, LandParcels, SoilTest, VaultState } from './types'

/** The farm's papers in one place: certificates, survey and contour maps, soil reports, manuals. Land and community
 *  papers go in the encrypted vault (coming next), never in plain files. */
const VAULT = ['land_paper', 'community']
const nice = (d?: string | null) => (d ? new Date(d.slice(0, 10) + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '')
const size = (n?: number | null) => (n == null ? '' : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`)
const READABLE = ['soil_report', 'certificate', 'land_paper', 'contour_map', 'survey_map', 'site']
type Reader = 'auto' | 'claude' | 'local'
const reader = (): Reader => (localStorage.getItem('fs-reader') as Reader) || 'auto'
const ICON: Record<string, string> = { site: '🌦️', building: '🏠', bill: '🧾', data: '📈', certificate: '🏅', cert_record: '📋', survey_map: '🗺️', contour_map: '⛰️', soil_report: '🧪', land_paper: '🔒', community: '🔒', photo: '📷', manual: '📘', other: '📄' }
const daysTo = (d: string) => Math.round((new Date(d + 'T12:00:00').getTime() - Date.now()) / 864e5)

/** Choose files and keep them, with a kind (or let the names decide) and, from Certifications, the certification. */
export function DocUpload({ settings, kinds, certUid, kind: fixed, onDone, label = 'Add papers' }: {
  settings: Settings; kinds: Record<string, string>; certUid?: string; kind?: string; onDone: () => void; label?: string
}) {
  const input = useRef<HTMLInputElement>(null)
  const [kind, setKind] = useState(fixed ?? '')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const go = async (files: FileList | null) => {
    if (!files?.length) return
    setErr('')
    const out: string[] = []
    for (const [i, f] of [...files].entries()) {
      setBusy(`Keeping ${i + 1} of ${files.length}: ${f.name}`)
      try {
        const d = await uploadDoc(settings, f, { kind: kind || undefined, cert_uid: certUid })
        if (d.duplicate) out.push(`${f.name} was already kept`)
      } catch (e) { out.push(`${f.name}: ${(e as Error).message}`) }
    }
    setBusy(''); setErr(out.join(' · ')); if (input.current) input.current.value = ''
    onDone()
  }
  return (
    <div className="doc-upload">
      {!fixed && (
        <select aria-label="Kind of paper" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">Kind: guess from the file name</option>
          {Object.entries(kinds).filter(([k]) => !VAULT.includes(k)).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      )}
      <button className="solid" disabled={!!busy} onClick={() => input.current?.click()}>{busy ? 'Keeping…' : label}</button>
      <input ref={input} type="file" multiple hidden onChange={(e) => go(e.target.files)} />
      {busy && <span className="hint">{busy}</span>}
      {err && <span className="hint">{err}</span>}
    </div>
  )
}

const KEEPS = /\.(pdf|jpe?g|png|heic|webp|tiff?|csv|txt|xlsx?|docx?|kml|kmz|geojson|gpkg|qgz|dxf|mp4|mov|m4a|mp3)$/i

/** Bring in a whole folder (for example one downloaded from Google Drive and unzipped). Each file's kind is guessed
 *  from its name and its folders, which are also kept as tags. Land and community papers go into the vault, so the
 *  vault must be open; anything already kept is skipped, so importing the same folder again is safe. */
export function FolderImport({ settings, onDone }: { settings: Settings; onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [prog, setProg] = useState<{ done: number; total: number; name: string } | null>(null)
  const [report, setReport] = useState<{ kept: number; vault: number; dup: number; waiting: string[]; skipped: string[]; failed: string[] } | null>(null)
  const go = async (list: FileList | null) => {
    if (!list?.length) return
    const files = [...list].filter((f) => !f.name.startsWith('.') && f.name !== 'desktop.ini' && f.size > 0)
    const r = { kept: 0, vault: 0, dup: 0, waiting: [] as string[], skipped: [] as string[], failed: [] as string[] }
    let i = 0
    for (const f of files) {
      i++
      const rel = (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name
      setProg({ done: i, total: files.length, name: rel })
      if (!KEEPS.test(f.name)) { r.skipped.push(rel); continue }
      const parts = rel.split('/').slice(0, -1)
      try {
        const d = await uploadDoc(settings, f, { folder: parts.join('/'), tags: parts, source: 'folder:' + parts[0] })
        if (d.duplicate) r.dup++
        else if (d.vault) r.vault++
        else r.kept++
      } catch (e) {
        const m = (e as Error).message
        if (/vault/i.test(m)) r.waiting.push(rel)
        else r.failed.push(`${rel}: ${m}`)
      }
    }
    setProg(null); setReport(r); if (input.current) input.current.value = ''
    onDone()
  }
  return (
    <div className="folder-import">
      <button className="ghost" disabled={!!prog} onClick={() => input.current?.click()}>Import a folder…</button>
      <input ref={input} type="file" multiple hidden {...({ webkitdirectory: '', directory: '' } as Record<string, string>)} onChange={(e) => go(e.target.files)} />
      {prog && (
        <div className="fi-prog"><div className="plan-progress"><span style={{ width: `${(prog.done / prog.total) * 100}%` }} /></div>
          <span className="hint">{prog.done} of {prog.total}: {prog.name}</span></div>
      )}
      {report && (
        <div className="fi-report">
          <p><b>{report.kept}</b> papers kept · <b>{report.vault}</b> locked in the vault · {report.dup} already kept{report.skipped.length ? ` · ${report.skipped.length} skipped` : ''}</p>
          {report.waiting.length > 0 && <p className="hint">🔒 {report.waiting.length} land or community papers waited because the vault was locked. Open the vault and import the folder again: what's already kept is skipped.</p>}
          {report.skipped.length > 0 && <details><summary>Skipped (kinds of file not kept)</summary><ul>{report.skipped.slice(0, 50).map((x) => <li key={x}>{x}</li>)}</ul></details>}
          {report.failed.length > 0 && <details open><summary>Couldn't keep {report.failed.length}</summary><ul>{report.failed.slice(0, 50).map((x) => <li key={x}>{x}</li>)}</ul></details>}
          <button className="link" onClick={() => setReport(null)}>Close</button>
        </div>
      )}
    </div>
  )
}

/** One paper: open it here, change what it is, its dates and certification, or delete it. */
export function DocRow({ d, settings, kinds, certs, onChanged, open }: {
  d: FarmDoc; settings: Settings; kinds: Record<string, string>; certs?: { uid: string; title: string }[]; onChanged: () => void; open: (d: FarmDoc) => void
}) {
  const [edit, setEdit] = useState(false)
  const [reading, setReading] = useState(false)
  const [f, setF] = useState({ title: d.title, kind: d.kind, day: d.day ?? '', expires_on: d.expires_on ?? '', cert_uid: d.cert_uid ?? '' })
  const [err, setErr] = useState('')
  // filled from the paper as it is now: it may have been locked, or read and filed, since this row first showed
  const change = () => { setF({ title: d.title, kind: d.kind, day: d.day ?? '', expires_on: d.expires_on ?? '', cert_uid: d.cert_uid ?? '' }); setErr(''); setEdit(true) }
  useEffect(() => { if (d.locked) setEdit(false) }, [d.locked])   // the vault closed: the form's title would be "Locked: …"
  const del = async () => {
    if (!await ask(`Delete "${d.title}"? It is marked deleted in the farm file; the file itself stays until the farm file is cleaned.`)) return
    setErr('')
    try { await dropDoc(settings, d.uid); onChanged() } catch (e) { setErr((e as Error).message) }
  }
  const save = async () => {
    setErr('')
    try { await changeDoc(settings, d.uid, { ...f, day: f.day || null, expires_on: f.expires_on || null, cert_uid: f.cert_uid || null }); setEdit(false); onChanged() }
    catch (e) { setErr((e as Error).message) }
  }
  const left = d.expires_on ? daysTo(d.expires_on) : null
  return (
    <li className="doc-row">
      <span className="doc-ico" aria-hidden>{ICON[d.kind] ?? '📄'}</span>
      <div className="doc-main">
        <button className="link doc-title" onClick={() => open(d)} disabled={!!d.locked} title={d.locked ? 'Open the vault to see this paper' : ''}>{d.title}</button>
        <span className="hint">{[d.kind_label, d.day && nice(d.day), size(d.size), d.name].filter(Boolean).join(' · ')}</span>
        {d.expires_on && <span className={`doc-exp ${left! < 60 ? 'soon' : ''}`}>Renew by {nice(d.expires_on)}{left! >= 0 ? ` (in ${left} ${left === 1 ? 'day' : 'days'})` : ' (passed)'}</span>}
        {edit && (
          <div className="doc-edit">
            <label className="wide">Title<input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
            <label>Kind<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              {Object.entries(kinds).map(([k, v]) => <option key={k} value={k}>{VAULT.includes(k) ? '🔒 ' : ''}{v}</option>)}</select></label>
            {VAULT.includes(f.kind) !== d.vault && <p className="hint wide">{d.vault ? 'This takes the paper out of the vault and keeps it unencrypted.' : 'This moves the paper into the vault: it is encrypted and the plain copy is removed. The vault must be open.'}</p>}
            <label>Date on the paper<input type="date" value={f.day} onChange={(e) => setF({ ...f, day: e.target.value })} /></label>
            <label>Renew by<input type="date" value={f.expires_on} onChange={(e) => setF({ ...f, expires_on: e.target.value })} /></label>
            {certs && <label>Certification<select value={f.cert_uid} onChange={(e) => setF({ ...f, cert_uid: e.target.value })}>
              <option value="">None</option>{certs.map((c) => <option key={c.uid} value={c.uid}>{c.title}</option>)}</select></label>}
            <div className="doc-edit-btns"><button className="solid" onClick={save}>Save</button><button className="ghost" onClick={() => setEdit(false)}>Cancel</button></div>
          </div>
        )}
        {err && <p className="err">{err}</p>}
      </div>
      <div className="doc-btns">
        {READABLE.includes(d.kind) && !d.locked && d.status !== 'read' && (
          <button className="ghost small" disabled={reading} title="Read this paper into data; you check it before it's filed"
            onClick={async () => { setReading(true); setErr(''); try { await readDoc(settings, d.uid, reader()); onChanged() } catch (e) { setErr((e as Error).message) } setReading(false) }}>
            {reading ? 'Reading…' : d.status === 'checked' ? 'Read again' : 'Read into data'}</button>
        )}
        {d.status === 'read' && <span className="pill on">To check</span>}
        {d.status === 'checked' && <span className="pill">✓ Filed</span>}
        {!edit && !d.locked && <button className="ghost small" onClick={change}>Change</button>}
        <button className="ghost small" onClick={del}>Delete</button>
      </div>
    </li>
  )
}

/** A box that keeps what is typed as it is typed and hands it on when you leave it (or press Enter): turned into a
 *  number or a list at every key, "6." became 6 and then "6.5" became 65, and a comma never stayed. */
function Typed({ text, done, ...rest }: { text: string; done: (t: string) => void } & Omit<InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange' | 'onBlur'>) {
  const [t, setT] = useState<string | null>(null)
  return <input {...rest} value={t ?? text} onChange={(e) => setT(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }}
    onBlur={() => { if (t != null && t !== text) done(t); setT(null) }} />
}

/** One value in a reading, editable. Arrays of rows become small tables; lists of words, comma text. */
function Field({ k, v, set }: { k: string; v: unknown; set: (v: unknown) => void }) {
  const label = k.replace(/_/g, ' ').replace(/\bpct\b/, '%').replace(/\bm\b/, '(m)')
  if (Array.isArray(v) && v.length && typeof v[0] === 'object' && v[0] !== null) {
    const cols = Object.keys(v[0] as object)
    type NV = { name: string; value: string | null }
    const asText = (x: unknown) => Array.isArray(x) ? (x as NV[]).map((o) => typeof o === 'object' ? `${o.name} = ${o.value ?? ''}` : String(o)).join('; ') : x == null ? '' : String(x)
    const fromText = (t: string): NV[] => t.split(';').map((p) => p.trim()).filter(Boolean).map((p) => { const [a, ...b] = p.split('='); return { name: a.trim(), value: b.join('=').trim() || null } })
    return (
      <div className="rd-table wide"><p className="eyebrow">{label}</p>
        <table><thead><tr>{cols.map((c) => <th key={c}>{c.replace(/_/g, ' ')}</th>)}<th /></tr></thead><tbody>
          {(v as Record<string, unknown>[]).map((row, i) => (
            <tr key={i}>{cols.map((c) => (
              <td key={c} className={Array.isArray(row[c]) ? 'rd-others' : ''}><Typed text={asText(row[c])} title={Array.isArray(row[c]) ? 'name = value; name = value' : ''} done={(t) => {
                const n = [...v] as Record<string, unknown>[]
                n[i] = { ...row, [c]: Array.isArray(row[c]) ? fromText(t) : t === '' ? null : /^-?\d+(\.\d+)?$/.test(t.trim()) && c !== 'survey_no' && c !== 'sample' ? Number(t) : t }; set(n)
              }} /></td>))}
              <td><button className="link" aria-label="Remove row" onClick={() => set((v as unknown[]).filter((_, j) => j !== i))}>✕</button></td></tr>
          ))}</tbody></table>
        {(v as Record<string, unknown>[]).some((r) => Object.values(r).some(Array.isArray)) && <p className="hint">Other values: write them as “name = value; name = value”.</p>}
      </div>
    )
  }
  if (Array.isArray(v)) return <label className="wide">{label}<Typed text={v.join(', ')} done={(t) => set(t.split(',').map((x) => x.trim()).filter(Boolean))} /></label>
  if (typeof v === 'boolean') return <label>{label}<select value={String(v)} onChange={(e) => set(e.target.value === 'true')}><option value="true">yes</option><option value="false">no</option></select></label>
  return <label className={k === 'summary' || k === 'notes' ? 'wide' : ''}>{label}<Typed text={v == null ? '' : String(v)} type={typeof v === 'number' ? 'number' : 'text'} step="any"
    done={(t) => set(t === '' ? null : typeof v === 'number' ? Number(t) : t)} /></label>
}

const FILES_TO: Record<string, string> = { soil_report: 'soil tests', certificate: "the certificate's dates", land_paper: 'land parcels, encrypted', contour_map: 'the map', survey_map: 'the map', site: 'site facts' }

/** Readings waiting for the farmer: nothing is filed until it is checked here. */
function ToCheck({ settings, onChange, tick }: { settings: Settings; onChange: () => void; tick: number }) {
  const [got, setGot] = useState<FarmDoc[] | null>(null)      // null: not asked yet, which is not "nothing waiting"
  const list = got ?? []
  const [edits, setEdits] = useState<Record<string, Record<string, unknown>>>({})
  const [err, setErr] = useState('')
  const [use, setUse] = useState<Reader>(reader())
  const load = useCallback(() => { getToCheck(settings).then((r) => { setGot(r.papers); setErr('') }).catch((e: Error) => setErr(e.message)) }, [settings])
  useEffect(load, [load, tick])
  const done = async (p: Promise<unknown>) => { setErr(''); try { await p; load(); onChange() } catch (e) { setErr((e as Error).message) } }
  return (
    <section className="fcard to-check">
      <div className="tc-head">
        <div><h3>Papers to check {list.length > 0 && <small className="pill on">{list.length}</small>}</h3>
          <p className="hint">“Read into data” on a soil report, certificate, land paper, map or site analysis reads it. You check each reading here before anything is filed. Community papers are never read.</p></div>
        <label className="tc-reader">Read with<select value={use} onChange={(e) => { const u = e.target.value as Reader; setUse(u); localStorage.setItem('fs-reader', u) }}>
          <option value="auto">Claude, else this computer</option><option value="claude">Claude only (uses API credits)</option><option value="local">This computer only (text, not scans)</option></select></label>
      </div>
      {err && <p className="err">{err}</p>}
      {list.map((d) => {
        if (!d.reading) return <div key={d.uid} className="tc-item"><b>{d.title}</b> <span className="hint">Open the vault to check this reading.</span></div>
        const data = edits[d.uid] ?? d.reading.data
        const set = (k: string, v: unknown) => setEdits({ ...edits, [d.uid]: { ...data, [k]: v } })
        return (
          <div key={d.uid} className="tc-item">
            <div className="tc-title"><span aria-hidden>{ICON[d.kind]}</span><b>{d.title}</b>
              <span className="hint">read by {d.reading.by.startsWith('local:') ? 'the computer model' : 'Claude'} · files to {FILES_TO[d.kind]}</span></div>
            <div className="doc-edit">{Object.entries(data).map(([k, v]) => <Field key={k} k={k} v={v} set={(x) => set(k, x)} />)}</div>
            <div className="doc-edit-btns">
              <button className="solid" onClick={() => done(acceptDoc(settings, d.uid, data))}>Looks right: file it</button>
              <button className="ghost" onClick={() => done(throwDoc(settings, d.uid))}>Throw this reading away</button>
            </div>
          </div>
        )
      })}
      {!list.length && !(err && !got) && <p className="hint">{got ? 'Nothing waiting.' : 'Looking…'}</p>}
    </section>
  )
}

/** What the papers have become: soil tests, and the land's extent (details only while the vault is open). */
function Filed({ settings, tick }: { settings: Settings; tick: number }) {
  const [soil, setSoil] = useState<SoilTest[]>([])
  const [land, setLand] = useState<LandParcels | null>(null)
  useEffect(() => { getSoil(settings).then((r) => setSoil(r.tests)).catch(() => {}); getLand(settings).then(setLand).catch(() => {}) }, [settings, tick])
  if (!soil.length && !land?.parcels.length) return null
  return (
    <section className="filed-grid">
      {soil.length > 0 && (
        <div className="fcard"><h3>🧪 Soil tests</h3>
          <p className="hint">{soil.length} soil test{soil.length > 1 ? 's' : ''} read from these papers. They are kept, with every value and its normal range, under Soil and water › Soil tests, where new reports can be added.</p>
        </div>
      )}
      {land && land.parcels.length > 0 && (
        <div className="fcard"><h3>🔒 Land</h3>
          <p className="big-num">{land.total_ha.toFixed(2)} ha <small>({(land.total_ha * 2.4711).toFixed(2)} acres) on {land.parcels.length} survey number{land.parcels.length > 1 ? 's' : ''}</small></p>
          {land.locked ? <p className="hint">Open the vault to see survey numbers and places.</p>
            : <ul className="due">{land.parcels.map((p) => <li key={p.uid}><b>{p.survey_no ?? '–'}</b><span>{p.village ?? ''} · {p.extent_ha ?? '–'} ha</span></li>)}</ul>}
        </div>
      )}
    </section>
  )
}

/** A paper opened inside the app: PDFs and pictures shown, other files saved. */
export function useDocViewer(settings: Settings) {
  const [view, setView] = useState<{ d: FarmDoc; url: string; type: string } | null>(null)
  const [err, setErr] = useState('')
  const open = useCallback(async (d: FarmDoc) => {
    setErr('')
    try {
      const b = await docBlob(settings, d.uid)
      const url = URL.createObjectURL(b)
      if (b.type === 'application/pdf' || b.type.startsWith('image/')) setView({ d, url, type: b.type })
      else { URL.revokeObjectURL(url); await saveAndSay(b, d.name || d.title) }
    } catch (e) { setErr((e as Error).message) }
  }, [settings])
  const close = () => { if (view) URL.revokeObjectURL(view.url); setView(null) }
  const sheet = view && (
    <div className="scrim" onClick={close}>
      <article className="sheet doc-viewer" onClick={(e) => e.stopPropagation()}>
        <header><b>{view.d.title}</b><button className="kind-x" aria-label="Close" onClick={close}>×</button></header>
        {view.type === 'application/pdf' ? <iframe title={view.d.title} src={view.url} /> : <img src={view.url} alt={view.d.title} />}
      </article>
    </div>
  )
  return { open, sheet, err }
}

const pwField = (v: string, set: (v: string) => void, label: string, auto: string) => (
  <label>{label}<input type="password" autoComplete={auto} value={v} onChange={(e) => set(e.target.value)} /></label>
)

/** The locked vault: set up, opened and locked by the farmer, with their own password. Passwords are typed here,
 *  sent only to the farm server on this computer, and kept by neither. */
function VaultCard({ settings, kinds, onChange }: { settings: Settings; kinds: Record<string, string>; onChange: () => void }) {
  const [v, setV] = useState<VaultState | null>(null)
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [rec, setRec] = useState('')
  const [shownKey, setShownKey] = useState('')
  const [mode, setMode] = useState<'' | 'forgot' | 'change'>('')
  const [kind, setKind] = useState('land_paper')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [tick, setTick] = useState(0)
  const load = useCallback(() => { getVault(settings).then(setV).catch((e: Error) => setErr(e.message)) }, [settings])
  useEffect(load, [load])
  useEffect(() => { const t = window.setInterval(() => setTick((n) => n + 1), 30000); return () => window.clearInterval(t) }, [])
  useEffect(() => { if (tick) load() }, [tick, load])
  const act = async (a: 'setup' | 'open' | 'lock' | 'recover' | 'password', b: object = {}) => {
    setBusy(true); setErr('')
    try {
      const out = await vaultDo(settings, a, b)
      if (out.recovery_key) setShownKey(out.recovery_key)
      setV(out); setPw(''); setPw2(''); setRec(''); setMode('')
      onChange()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const same = pw.length >= 10 && pw === pw2
  if (!v) return <section className="fcard vault">{err ? <p className="err">{err}</p> : <p className="hint">Checking the vault…</p>}</section>
  return (
    <section className={`fcard vault ${v.open ? 'is-open' : ''}`}>
      <div className="vault-head"><h3>🔒 The vault</h3>
        {v.set_up && <span className={`pill ${v.open ? 'on' : ''}`}>{v.open ? `Open · locks in ${Math.max(1, Math.ceil(v.seconds_left / 60))} min` : 'Locked'}</span>}</div>
      {shownKey ? (
        <div className="vault-key">
          <p><b>Your recovery key.</b> Write it on paper, or print this, and keep it somewhere safe away from this computer. If the password is ever forgotten, only this key opens the vault. It is shown once and never again.</p>
          <code>{shownKey}</code>
          <div className="vault-btns"><button className="ghost" onClick={() => window.print()}>Print it</button>
            <button className="solid" onClick={() => setShownKey('')}>I've written it down</button></div>
        </div>
      ) : !v.set_up ? (
        <>
          <p className="hint">Patta, chitta, FMB, EC, sale deeds, tax receipts and community lists are kept only encrypted (AES-256), behind a password you choose. Their titles and file names are encrypted too. Nothing in the vault ever leaves this computer: phones can't open it.</p>
          <p className="hint"><b>There is no way round a forgotten password</b> except the recovery key you'll be shown next. Lose both and the papers stay locked for ever.</p>
          <div className="vault-form">
            {pwField(pw, setPw, 'Choose a vault password (10 characters or more)', 'new-password')}
            {pwField(pw2, setPw2, 'Type it again', 'new-password')}
            <button className="solid" disabled={busy || !same} onClick={() => act('setup', { password: pw })}>{busy ? 'Setting up…' : 'Set up the vault'}</button>
          </div>
          {pw2 && pw !== pw2 && <p className="hint">The two passwords differ.</p>}
        </>
      ) : !v.open ? (
        mode === 'forgot' ? (
          <div className="vault-form">
            <label>Recovery key<input value={rec} autoComplete="off" spellCheck={false} onChange={(e) => setRec(e.target.value)} placeholder="ABCD-EFGH-…" /></label>
            {pwField(pw, setPw, 'New vault password', 'new-password')}
            {pwField(pw2, setPw2, 'Type it again', 'new-password')}
            <button className="solid" disabled={busy || !same || !rec} onClick={() => act('recover', { recovery_key: rec, password: pw })}>Set the new password</button>
            <button className="link" onClick={() => setMode('')}>Back</button>
          </div>
        ) : (
          <>
            <p className="hint">{v.papers} {v.papers === 1 ? 'paper' : 'papers'} locked inside. Open the vault to see their names, open them or add more. It locks itself after 15 minutes without use.</p>
            <form className="vault-form" onSubmit={(e) => { e.preventDefault(); act('open', { password: pw }) }}>
              {pwField(pw, setPw, 'Vault password', 'current-password')}
              <button className="solid" disabled={busy || !pw}>{busy ? 'Opening…' : 'Open the vault'}</button>
              <button type="button" className="link" onClick={() => setMode('forgot')}>Forgot the password?</button>
            </form>
          </>
        )
      ) : (
        <>
          <p className="hint">Open on this computer. Papers added now are encrypted before they are saved.</p>
          <div className="vault-add">
            <select aria-label="Kind of paper" value={kind} onChange={(e) => setKind(e.target.value)}>
              {VAULT.map((k) => <option key={k} value={k}>{kinds[k] ?? k}</option>)}</select>
            <DocUpload settings={settings} kinds={kinds} kind={kind} label="Add to the vault" onDone={() => { load(); onChange() }} />
          </div>
          {mode === 'change' ? (
            <div className="vault-form">
              {pwField(rec, setRec, 'Current password', 'current-password')}
              {pwField(pw, setPw, 'New password', 'new-password')}
              {pwField(pw2, setPw2, 'Type it again', 'new-password')}
              <button className="solid" disabled={busy || !same || !rec} onClick={() => act('password', { old: rec, password: pw })}>Change it</button>
              <button className="link" onClick={() => setMode('')}>Cancel</button>
            </div>
          ) : (
            <div className="vault-btns"><button className="solid" onClick={() => act('lock')}>Lock now</button>
              <button className="link" onClick={() => setMode('change')}>Change the password</button></div>
          )}
        </>
      )}
      {err && <p className="err">{err}</p>}
    </section>
  )
}

export function PapersPage({ settings, live, certs }: { settings: Settings; live: boolean; certs?: { uid: string; title: string }[] }) {
  const [d, setD] = useState<DocList | null>(null)
  const [kind, setKind] = useState('')
  const [q, setQ] = useState('')
  const [err, setErr] = useState('')
  const viewer = useDocViewer(settings)
  const load = useCallback(() => { getDocs(settings).then(setD).catch((e: Error) => setErr(e.message)) }, [settings])
  useEffect(() => { if (live) load() }, [live, load])
  if (!live) return <div className="page"><p className="hint">The farm's papers need the farm file open on this computer.</p></div>
  if (!d) return <div className="page">{err ? <p className="err">{err}</p> : <p className="hint">Opening the papers…</p>}</div>
  const shown = d.docs.filter((x) => (!kind || x.kind === kind) && (!q || `${x.title} ${x.name} ${x.tags.join(' ')}`.toLowerCase().includes(q.toLowerCase())))
  const renew = d.docs.filter((x) => x.expires_on && daysTo(x.expires_on) < 90).sort((a, b) => a.expires_on!.localeCompare(b.expires_on!))
  return (
    <div className="page papers">
      <section className="fp-head">
        <p className="eyebrow">Farm papers</p>
        <h1 className="serif">{d.docs.length ? `${d.docs.length} ${d.docs.length === 1 ? 'paper' : 'papers'}, kept in one place.` : 'Keep every farm paper in one place.'}</h1>
        <p className="lede">Certificates, survey and contour maps, soil reports and manuals live beside the farm file, so they travel with it. Land papers and community lists go in the locked vault.</p>
        <div className="papers-add">
          <DocUpload settings={settings} kinds={d.kinds} onDone={load} />
          <FolderImport settings={settings} onDone={load} />
        </div>
        <p className="hint">To bring in a Google Drive folder: in Drive, right-click the folder → Download, unzip it, then “Import a folder…”. Open the vault first so land papers go straight in.</p>
      </section>

      {renew.length > 0 && (
        <section className="fcard">
          <h3>To renew soon</h3>
          <ul className="due">{renew.map((x) => <li key={x.uid}><b>{x.title}</b><span className={daysTo(x.expires_on!) < 60 ? 'soon' : ''}>{nice(x.expires_on)}</span></li>)}</ul>
        </section>
      )}

      <VaultCard settings={settings} kinds={d.kinds} onChange={load} />
      <ToCheck settings={settings} onChange={load} tick={d.docs.filter((x) => x.status === 'read').length} />
      <Filed settings={settings} tick={d.docs.filter((x) => x.status === 'checked').length} />

      <div className="papers-tools">
        <div className="chips" role="radiogroup" aria-label="Show one kind">
          <button role="radio" aria-checked={!kind} className={`chip ${!kind ? 'on' : ''}`} onClick={() => setKind('')}>All <small>{d.docs.length}</small></button>
          {Object.entries(d.counts).map(([k, n]) => (
            <button key={k} role="radio" aria-checked={kind === k} className={`chip ${kind === k ? 'on' : ''}`} onClick={() => setKind(kind === k ? '' : k)}>{ICON[k]} {d.kinds[k] ?? k} <small>{n}</small></button>
          ))}
        </div>
        <input type="search" placeholder="Find a paper" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a paper" />
      </div>
      {viewer.err && <p className="err">{viewer.err}</p>}
      {shown.length ? <ul className="doc-list fcard">{shown.map((x) => <DocRow key={x.uid} d={x} settings={settings} kinds={d.kinds} certs={certs} onChanged={load} open={viewer.open} />)}</ul>
        : <section className="fcard empty-state"><p className="serif">No papers here yet.</p><p className="hint">Add a certificate, a survey map or a soil report: a PDF or a photo of it is enough.</p></section>}
      {viewer.sheet}
    </div>
  )
}
