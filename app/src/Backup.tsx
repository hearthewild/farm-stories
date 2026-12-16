// Settings › Backups: an encrypted copy of the farm, made on its own into a folder a cloud app (Google Drive, iCloud
// Drive, Dropbox, OneDrive) keeps in step. Photos, videos, documents and vault papers can each be left out.
import { hasHost, pickFolder } from './lib/farmhost'
import { useCallback, useEffect, useState } from 'react'
import { checkBackup, getBackup, restoreBackup, runBackup, saveBackup, type BackupKind, type BackupSettings, type Settings } from './farm'
import { ask } from './lib/ask'

const mb = (b?: number) => (b == null ? '' : b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(0.1, b / 1e6).toFixed(1)} MB`)
const when = (s?: string | null) => (s ? new Date(s).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' }) : '')
const KINDS: [BackupKind, string, string][] = [
  ['photos', 'Photos', 'Photos of plants, records and bills'],
  ['videos', 'Videos', 'The largest part, usually'],
  ['docs', 'Documents', 'Farm papers, bills as PDFs, soil reports and other attachments'],
  ['vault', 'Vault papers', 'Land papers, already locked with the vault password'],
]
const WORD: Record<string, string> = { farm: 'farm file', photos: 'photos', videos: 'videos', docs: 'documents', vault: 'vault papers' }

/** Where the farm lived when a backup was made, if not on this computer: it may still be in use there. */
type Was = { where: string; name?: string | null; since?: string | null }
const still = (w: Was) => {
  const there = w.where === 'server' ? 'your server' : w.name || 'another computer'
  return `When this backup was made, the farm lived on ${there}. If it is still in use there, keep using it there: it has the newer records, and what you change in the restored farm doesn't reach it. Use the restored farm as your farm only if the one on ${there} is gone.`
}

/** Has the try started at `pressed` (ms) finished? Its last_try is at or after the press (minutes), and it isn't running. */
function tryDone(b: BackupSettings | null, pressed: number): boolean {
  const t = b?.status.last_try ? new Date(b.status.last_try).getTime() : 0
  return !!b && !b.status.running && t >= Math.floor(pressed / 6e4) * 6e4
}

const STAGE: Record<string, string> = { starting: 'Starting', 'checking the drive': 'Checking the drive', 'copying the farm file': 'Copying the farm file',
  'the farm file': 'Packing the farm file', photos: 'Packing photos', videos: 'Packing videos', docs: 'Packing documents', vault: 'Packing vault papers' }

/** Beside the button: the backup being made (how far it is), or how the one just asked for went. */
function BackupNow({ b, pressed }: { b: BackupSettings; pressed: number | null }) {
  const st = b.status
  if (st.running) {
    const p = st.progress ?? {}
    const pct = p.total ? Math.min(100, Math.round(100 * (p.done ?? 0) / p.total)) : 0
    return (
      <div className="bk-now" role="status">
        <span>{STAGE[p.stage ?? ''] ?? 'Backing up'}…{p.total ? ` ${pct}% · ${mb(p.done)} of ${mb(p.total)}` : ''}</span>
        <progress max={100} value={p.total ? pct : undefined} />
        <small className="hint">You can keep working; it carries on by itself.</small>
      </div>)
  }
  if (!pressed) return null
  if (!tryDone(b, pressed)) return <div className="bk-now" role="status"><span>Starting the backup…</span><progress /></div>
  return st.error
    ? <p className="bk-now bad" role="alert">This backup didn't work: {st.error}</p>
    : <p className="bk-now ok" role="status">Backed up just now · {mb(st.bytes)} · {st.file}</p>
}

export function BackupBox({ settings }: { settings: Settings }) {
  const [b, setB] = useState<BackupSettings | null>(null)
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState<{ file: string; pw: string } | null>(null)
  // "Back up now" pressed: when (to tell this try's result from an older one), until its result is shown
  const [pressed, setPressed] = useState<number | null>(null)
  const load = useCallback(() => getBackup(settings).then(setB).catch((e: Error) => setMsg(e.message)), [settings])
  useEffect(() => { void load() }, [load])
  useEffect(() => {                                  // while a backup is being made, look again every second
    if (!b?.status.running && !(pressed && Date.now() - pressed < 15e3 && !tryDone(b, pressed))) return
    const t = window.setTimeout(() => void load(), 1000)
    return () => window.clearTimeout(t)
  }, [b, load, pressed])
  if (!b) return msg ? <p className="err">{msg}</p> : null
  const save = async (patch: Partial<BackupSettings> & { password?: string }, said = 'Saved.') => {
    setBusy('save'); setMsg('')
    try { setB(await saveBackup(settings, patch)); setMsg(said) } catch (e) { setMsg((e as Error).message) }
    setBusy('')
  }
  const total = (['farm', ...KINDS.filter(([k]) => b[k]).map(([k]) => k)] as ('farm' | BackupKind)[]).reduce((n, k) => n + (b.sizes[k]?.bytes ?? 0), 0)
  const st = b.status
  const back = (b as BackupSettings & { restored?: { at: string; made: string | null; was: Was } }).restored
  return (
    <div className="backup-box">
      {back && <div className="bk-status" role="alert">
        <span className="tag warn">This farm was restored from a backup on {when(back.at)}. {still(back.was)}</span>
        <button type="button" className="ghost small" disabled={busy !== ''} onClick={() => void save({ restored_seen: true } as Partial<BackupSettings>, '')}>OK</button>
      </div>}
      <p className="hint">Your farm is kept in a few things side by side: the <b>farm file</b> (<code>.gpkg</code>, a GeoPackage, the
        same kind of SQLite database QGIS opens) holding every record, a <b>.media</b> folder with photos, videos and documents,
        and the <b>.vault</b> folder with the locked land papers. A backup packs them into one file, locked with a backup
        password, and puts it in a folder your cloud app syncs.</p>

      <div className="bk-status">
        {st.running ? <span className="tag">Making a backup now…</span>
          : st.error ? <span className="tag warn">{st.last_ok ? `Last backup ${when(st.last_ok)}. ` : 'No backup made yet. '}The try at {when(st.last_try)} didn't work: {st.error}</span>
          : st.last_ok ? <span className="tag ok">Last backup {when(st.last_ok)} · {mb(st.bytes)} · {(st.has ?? []).map((k) => WORD[k]).join(', ')}</span>
          : <span className="tag">No backup yet</span>}
        {b.next && !st.running && <span className="hint">Next: {b.next === 'now' ? 'within 20 minutes' : when(b.next)}</span>}
      </div>

      <label className="wide">Back up into this folder
        <input value={b.folder ?? ''} onChange={(e) => setB({ ...b, folder: e.target.value })} onBlur={() => void save({ folder: b.folder })} placeholder="A folder your cloud app syncs" /></label>
      {b.suggested.length > 0 && <div className="row bk-suggest">{b.suggested.map((f) => (
        <button key={f.path} type="button" className={`ghost small ${b.folder === f.path ? 'on' : ''}`} onClick={() => void save({ folder: f.path }, `Backups will go to ${f.name}.`)}>{f.name}</button>))}
        <span className="hint">Found on this computer: cloud folders (their app uploads what lands there) and plugged-in drives.</span></div>}
      {hasHost() && <div className="row bk-suggest">
        <button type="button" className="ghost small" onClick={async () => {
          const f = await pickFolder('Choose where the farm backups go: any drive or folder')
          if (f) void save({ folder: f.endsWith('Farm Stories backups') ? f : f + '/Farm Stories backups' }, `Backups will go to ${f}.`)
        }}>Choose a drive or folder…</button>
        <span className="hint">Any folder or drive on this computer. A folder "Farm Stories backups" is made inside it. A drive must be plugged in when the backup runs; if it is not, the backup waits and tries again.</span></div>}

      <div className="units-grid">
        <label>How often<select value={b.every} onChange={(e) => void save({ every: e.target.value as BackupSettings['every'] })}>
          <option value="daily">Every day</option><option value="weekly">Every week</option><option value="off">Only when I press Back up now</option></select></label>
        <label>Keep the last<select value={b.keep} onChange={(e) => void save({ keep: Number(e.target.value) })}>
          {[3, 5, 7, 10, 14, 30].map((n) => <option key={n} value={n}>{n} backups</option>)}</select></label>
      </div>

      <p className="eyebrow">What goes in</p>
      <ul className="bk-kinds">
        <li><label><input type="checkbox" checked disabled /> <b>The farm file</b> <small>every record: always in · {mb(b.sizes.farm.bytes)}</small></label></li>
        {KINDS.map(([k, label, about]) => (
          <li key={k}><label><input type="checkbox" checked={b[k]} onChange={(e) => void save({ [k]: e.target.checked })} /> <b>{label}</b>
            <small>{about} · {b.sizes[k].files} file{b.sizes[k].files === 1 ? '' : 's'}, {mb(b.sizes[k].bytes)}</small></label></li>
        ))}
      </ul>
      <p className="hint">Each backup is about {mb(total)}. Anything left out is not in the backup: keep another copy of it somewhere.</p>

      <p className="eyebrow">Backup password</p>
      <p className="hint">{b.password_set ? 'Set. Type a new one to change it: backups from now on use the new password; older ones still need the old one.'
        : 'Choose one before the first backup. Without it a backup can never be opened, so write it down and keep it safe, away from this computer.'}</p>
      <div className="units-grid">
        <label>Password<input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" placeholder="at least 10 characters" /></label>
        <label>Again<input type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" /></label>
      </div>
      <div className="row">
        <button type="button" className="ghost" disabled={!pw || pw !== pw2 || busy !== ''} onClick={() => void save({ password: pw }, 'Backup password saved.').then(() => { setPw(''); setPw2('') })}>
          {pw && pw2 && pw !== pw2 ? "The two don't match" : 'Save the password'}</button>
        <button type="button" className="primary" disabled={!b.folder || !b.password_set || !!st.running}
          onClick={() => { setMsg(''); setPressed(Date.now()); void runBackup(settings).then(() => load()).catch((e: Error) => { setPressed(null); setMsg(e.message) }) }}>
          {st.running ? 'Backing up…' : 'Back up now'}</button>
      </div>
      <BackupNow b={b} pressed={pressed} />
      {msg && <p className="hint">{msg}</p>}

      {b.backups.length > 0 && <>
        <p className="eyebrow">Backups in the folder</p>
        <ul className="bk-list">{b.backups.map((x) => (
          <li key={x.file}>
            <span><b>{when(x.made) || x.file}</b> <small>{mb(x.bytes)} · {(x.has ?? []).map((k) => WORD[k]).join(', ')}</small></span>
            <span className="row">
              <button type="button" className="ghost small" disabled={busy !== ''} onClick={async () => {
                setBusy(x.file); setMsg('')
                try { const r = await checkBackup(settings, x.file, open?.file === x.file ? open.pw : undefined); setMsg(`${when(r.made)}: opens with the password and nothing is damaged (${mb(r.bytes)} inside).`) }
                catch (e) { setMsg((e as Error).message); setOpen({ file: x.file, pw: '' }) }
                setBusy('')
              }}>{busy === x.file ? 'Checking…' : 'Check it'}</button>
              <button type="button" className="ghost small" disabled={busy !== ''} onClick={async () => {
                if (!(await ask('Unpack this backup into a new folder beside the farm? Nothing is overwritten: open the restored farm file to look at it, and use it only if it is right.'))) return
                setBusy(x.file); setMsg('')
                try { const r = await restoreBackup(settings, x.file, open?.file === x.file ? open.pw : undefined); const was = (r as { was?: Was | null }).was; setMsg(`Restored ${r.files} files into: ${r.folder}${was ? `. ${still(was)}` : ''}`) }
                catch (e) { setMsg((e as Error).message); setOpen({ file: x.file, pw: '' }) }
                setBusy('')
              }}>Restore</button>
            </span>
            {open?.file === x.file && <label className="bk-pw">Password for this backup (if it was made with an older one)
              <input type="password" value={open.pw} onChange={(e) => setOpen({ file: x.file, pw: e.target.value })} autoComplete="off" /></label>}
          </li>))}</ul>
      </>}
    </div>
  )
}
