// Settings › Email alerts: the farmer's own email account sends the farm's alerts. The password is typed here by the
// farmer, kept encrypted, and never shown again.
import { useEffect, useState } from 'react'
import { getMail, saveMail, testMail, type MailSettings, type Settings } from './farm'

export function MailSettingsBox({ settings }: { settings: Settings }) {
  const [m, setM] = useState<MailSettings | null>(null)
  const [pw, setPw] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { getMail(settings).then(setM).catch(() => {}) }, [settings])
  if (!m) return null
  const save = async (extra: Record<string, unknown> = {}) => {
    setBusy(true); setMsg('')
    try { setM(await saveMail(settings, { ...m, ...(pw ? { password: pw } : {}), ...extra })); setPw(''); setMsg('Saved.') } catch (e) { setMsg((e as Error).message) }
    setBusy(false)
  }
  return (
    <div className="mail-box">
      <p className="hint">Alerts come from your own email account. For Gmail, turn on 2-step verification and make an
        app password (Google Account › Security › App passwords); use smtp.gmail.com, port 465. They're sent only while the farm is running on this computer.</p>
      <label className="mail-on"><input type="checkbox" checked={m.on} onChange={(e) => setM({ ...m, on: e.target.checked })} /> Send email alerts</label>
      <div className="units-grid">
        <label>Mail server<input value={m.host} onChange={(e) => setM({ ...m, host: e.target.value })} placeholder="smtp.gmail.com" /></label>
        <label>Port<input type="number" value={m.port} onChange={(e) => setM({ ...m, port: Number(e.target.value) })} /></label>
        <label>Security<select value={m.security} onChange={(e) => setM({ ...m, security: e.target.value as 'ssl' | 'starttls', port: e.target.value === 'ssl' ? 465 : 587 })}>
          <option value="ssl">SSL (465)</option><option value="starttls">STARTTLS (587)</option></select></label>
        <label>Sign in as<input value={m.user} onChange={(e) => setM({ ...m, user: e.target.value })} placeholder="you@gmail.com" autoComplete="off" /></label>
        <label>Password {m.has_password && <small>(saved; type to change)</small>}<input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" placeholder={m.has_password ? '••••••••' : 'app password'} /></label>
        <label>Send to<input value={m.to.join(', ')} onChange={(e) => setM({ ...m, to: e.target.value.split(',').map((x) => x.trim()) })} placeholder="you@gmail.com" /></label>
        <label>Morning email at<select value={m.hour} onChange={(e) => setM({ ...m, hour: Number(e.target.value) })}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, '0')}:00</option>)}</select></label>
      </div>
      <div className="mail-kinds">
        {Object.entries(m.kind_labels).map(([k, l]) => (
          <label key={k} className={`mail-kind ${m.kinds[k] ? 'on' : ''}`}><input type="checkbox" checked={!!m.kinds[k]} onChange={(e) => setM({ ...m, kinds: { ...m.kinds, [k]: e.target.checked } })} />{l}</label>
        ))}
      </div>
      <div className="cp-btns">
        <button type="button" className="ghost" disabled={busy} onClick={() => save()}>Save email settings</button>
        <button type="button" className="ghost" disabled={busy || !(m.has_password || pw)} onClick={async () => { setBusy(true); setMsg(''); try { setM(await saveMail(settings, { ...m, ...(pw ? { password: pw } : {}) })); setPw(''); await testMail(settings);  // what is on the screen, not what was saved before
          setMsg(`Test sent to ${m.to.join(', ')}.`) } catch (e) { setMsg((e as Error).message) } setBusy(false) }}>Send a test</button>
        {m.has_password && <button type="button" className="link" onClick={() => save({ forget_password: true })}>Forget the password</button>}
      </div>
      {msg && <p className="hint">{msg}</p>}
      {m.last && <p className="hint">Last sent {m.last.at.replace('T', ' ')}: {m.last.subject}</p>}
    </div>
  )
}
