// The farm assistant: say or type what happened, or ask about the farm. It answers from the farm's records and drafts
// entries (work and wages, expenses, harvests, notes, to-dos done, switches) that are saved only when you say so.
// The same assistant answers on WhatsApp (set up below). docs/studies/VOICE-AND-WHATSAPP.md
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  getTalk, getWhatsApp, saveWhatsApp, talkForget, talkSave, talkSay, talkSettings, talkVoice, whatsAppPerson,
  type Settings, type TalkMessage, type TalkState, type WhatsAppSettings,
} from './farm'

const LANG: Record<string, string> = { 'en-IN': 'English', 'ta-IN': 'Tamil', 'kn-IN': 'Kannada', 'te-IN': 'Telugu', 'ml-IN': 'Malayalam', 'hi-IN': 'Hindi' }
const ICON: Record<string, string> = { note: '📝', expense: '💰', work: '👷', harvest: '🧺', done: '✅', switch: '🎛️' }
const time = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
const TRY = ['Paid Ravi 600 for weeding today', 'Bought two bags of neem cake for 900 rupees', 'How much did we spend on labour this month?', 'Harvested 12 kg of pepper']

const STYLE = `
.tk { max-width: 860px; display: flex; flex-direction: column; gap: 14px; }
.tk-chat { display: flex; flex-direction: column; gap: 10px; }
.tk-msg { max-width: 82%; padding: 10px 14px; border-radius: 16px; line-height: 1.45; }
.tk-msg.person { align-self: flex-end; background: var(--brand); color: var(--on-brand); border-bottom-right-radius: 4px; }
.tk-msg.assistant { align-self: flex-start; background: var(--card); border: 1px solid var(--line); border-bottom-left-radius: 4px; }
.tk-msg small { display: block; opacity: .7; font-size: .75rem; margin-top: 4px; }
.tk-drafts { margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }
.tk-draft { display: flex; gap: 8px; align-items: baseline; padding: 6px 8px; border-radius: 10px; background: var(--paper); }
.tk-draft.saved { background: var(--brand-wash); }
.tk-draft.dropped { opacity: .5; text-decoration: line-through; }
.tk-draft.failed { background: var(--warn-wash); color: var(--warn-ink); }
.tk-draft em { margin-left: auto; font-style: normal; font-size: .8rem; color: var(--muted); white-space: nowrap; }
.tk-row { display: flex; gap: 8px; align-items: center; }
.tk-row input { flex: 1; font-size: 1rem; padding: 10px 12px; }
.tk-mic { width: 52px; height: 52px; border-radius: 50%; border: 0; font-size: 1.4rem; cursor: pointer; background: var(--brand); color: var(--on-brand); flex-shrink: 0; }
.tk-mic.rec { background: var(--vermilion, #c0392b); animation: tk-pulse 1.2s ease-in-out infinite; }
@keyframes tk-pulse { 50% { box-shadow: 0 0 0 10px rgba(192,57,43,.18); } }
@media (prefers-reduced-motion: reduce) { .tk-mic.rec { animation: none; } }
.tk-try { display: flex; flex-wrap: wrap; gap: 6px; }
.tk-set { background: var(--card); border: 1px solid var(--line); border-radius: var(--radius); padding: 14px; }
.tk-set label { display: block; margin: 8px 0; }
.tk-set input, .tk-set select { width: 100%; max-width: 460px; }
.tk-link { padding: 8px 10px; border-radius: 10px; background: var(--brand-wash); margin: 8px 0; }
.tk-link.bad, .tk-probs li { background: var(--warn-wash); color: var(--warn-ink); }
.tk-probs { list-style: none; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.tk-probs li { padding: 8px 10px; border-radius: 10px; }
.tk-probs small { display: block; opacity: .8; }
.tk-people li { display: flex; gap: 10px; align-items: center; padding: 4px 0; }
`

function Bubble({ m, i, busy, act }: { m: TalkMessage; i: number; busy: boolean; act: (i: number, drop: boolean) => void }) {
  const open = (m.drafts ?? []).some((d) => d.state === 'draft')
  return (
    <div className={`tk-msg ${m.role}`}>
      {m.heard && <span aria-label="Voice note">🎙️ </span>}{m.text}
      {m.drafts && m.drafts.length > 0 && (
        <div className="tk-drafts">
          {m.drafts.map((d, j) => (
            <div key={j} className={`tk-draft ${d.state}`}>
              <span aria-hidden>{ICON[d.kind]}</span><span>{d.line}</span>
              <em>{d.state === 'draft' ? 'not saved yet' : d.state === 'saved' ? 'saved' : d.state === 'held' ? 'sent for the owner’s OK' : d.state === 'dropped' ? 'not saved' : `didn't save: ${d.error ?? ''}`}</em>
            </div>
          ))}
          {open && (
            <div className="tk-row">
              <button className="solid" disabled={busy} onClick={() => act(i, false)}>Save {m.drafts.filter((d) => d.state === 'draft').length > 1 ? 'all' : ''}</button>
              <button className="ghost" disabled={busy} onClick={() => act(i, true)}>Don't save</button>
            </div>
          )}
        </div>
      )}
      <small>{time(m.at)}{m.by ? ` · ${m.by}` : ''}{m.heard?.lang ? ` · heard in ${LANG[m.heard.lang] ?? m.heard.lang}` : ''}{m.model && m.model !== 'stand-in' ? ` · ${m.model}` : ''}</small>
    </div>
  )
}

function WhatsAppSetup({ settings }: { settings: Settings }) {
  const [w, setW] = useState<WhatsAppSettings | null>(null)
  const [f, setF] = useState({ phone_id: '', token: '', secret: '', verify: '', waba_id: '' })
  const [p, setP] = useState({ number: '', name: '', can: 'work' })
  const [err, setErr] = useState('')
  useEffect(() => { getWhatsApp(settings).then((x) => { setW(x); setF((o) => ({ ...o, phone_id: x.phone_id, verify: x.verify })) }).catch((e: Error) => setErr(e.message)) }, [settings])
  const [busy, setBusy] = useState(false)
  const run = (fn: () => Promise<WhatsAppSettings>) => { setErr(''); setBusy(true); fn().then((x) => { setW(x); setF((o) => ({ ...o, token: '', secret: '', waba_id: '' })) }).catch((e: Error) => setErr(e.message)).finally(() => setBusy(false)) }
  if (!w) return err ? <p className="err">{err}</p> : null
  return (
    <section className="tk-set">
      <h3>WhatsApp</h3>
      <p className="hint">People send the farm a message or a voice note on WhatsApp; the assistant answers there, with Save and Don't save buttons. It uses Meta's WhatsApp Business Platform with your own Meta app and a number used only for this. In Meta's App Dashboard, set the webhook to <code>https://&lt;your farm's public address&gt;/whatsapp/webhook</code> with the verify token below. Messages go between you, Meta and the services you chose.</p>
      {err && <p className="err" onClick={() => setErr('')}>{err}</p>}
      <label>Phone number id<input value={f.phone_id} onChange={(e) => setF({ ...f, phone_id: e.target.value })} placeholder="From Meta's API Setup page" /></label>
      <label>Access token<input type="password" autoComplete="off" value={f.token} onChange={(e) => setF({ ...f, token: e.target.value })} placeholder={w.has_token ? 'Saved (paste a new one to change it)' : 'From Meta'} /></label>
      <label>App secret<input type="password" autoComplete="off" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} placeholder={w.has_secret ? 'Saved (paste a new one to change it)' : 'App settings › Basic › App secret'} /></label>
      <label>Verify token (you choose it)<input value={f.verify} onChange={(e) => setF({ ...f, verify: e.target.value })} placeholder="any 8+ letters and numbers" /></label>
      <label>Messaging account id (only if Farm Stories can't find it)<input value={f.waba_id} onChange={(e) => setF({ ...f, waba_id: e.target.value })} placeholder={w.has_waba ? 'Saved (paste another to change it)' : "API Setup › WhatsApp Business account id"} /></label>
      <div className="tk-row">
        <button className="solid" disabled={busy} onClick={() => run(() => saveWhatsApp(settings, { phone_id: f.phone_id, verify: f.verify, ...(f.token ? { token: f.token } : {}), ...(f.secret ? { secret: f.secret } : {}), ...(f.waba_id ? { waba_id: f.waba_id } : {}) }))}>Save</button>
        <label style={{ margin: 0 }}><input type="checkbox" style={{ width: 'auto' }} checked={w.on} disabled={busy || !w.has_token || !w.has_secret} onChange={(e) => run(() => saveWhatsApp(settings, { on: e.target.checked }))} /> Answer WhatsApp messages</label>
        {busy && <span className="hint">Checking with Meta…</span>}
      </div>
      {w.link && (
        <p className={`tk-link${w.link.ok ? '' : ' bad'}`} role="status">{w.link.ok ? '✅ ' : '⚠️ '}{w.link.text}{w.link.hint ? <><br /><small>{w.link.hint}</small></> : null}
          <small className="hint"> · checked {new Date(w.link.at).toLocaleString()}</small></p>
      )}
      {w.problems.length > 0 && (
        <>
          <h4>What went wrong lately</h4>
          <ul className="tk-probs">
            {w.problems.map((x, i) => (
              <li key={i}><b>{x.title}</b>{typeof x.code === 'number' ? ` (Meta's error ${x.code})` : ''}
                <small>{new Date(x.at).toLocaleString()}</small>{x.hint && <small>{x.hint}</small>}</li>
            ))}
          </ul>
          <button className="link" onClick={() => run(() => saveWhatsApp(settings, { forget_problems: true }))}>Clear this list</button>
        </>
      )}
      <h4>Who may message the farm</h4>
      <ul className="tk-people">
        {w.people.map((x) => (
          <li key={x.number}><b>{x.name}</b><span>{x.number}</span><span className="hint">{x.can === 'all' ? 'can ask anything and switch' : 'tells what happened'}</span>
            {x.can === 'work' && <label className="hint" style={{ margin: 0 }} title="When workers' entries wait for your OK (Who may see what), a trusted worker's are saved straight away">
              <input type="checkbox" style={{ width: 'auto' }} checked={!!x.trusted}
                onChange={(e) => run(() => whatsAppPerson(settings, { number: x.number, name: x.name, can: x.can, trusted: e.target.checked }))} /> trusted</label>}
            <button className="ghost small" onClick={() => run(() => whatsAppPerson(settings, { number: x.number, remove: true }))}>Remove</button></li>
        ))}
      </ul>
      <div className="tk-row">
        <input placeholder="+91 98765 43210" value={p.number} onChange={(e) => setP({ ...p, number: e.target.value })} />
        <input placeholder="Name" value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} />
        <select value={p.can} onChange={(e) => setP({ ...p, can: e.target.value })} style={{ width: 'auto' }}>
          <option value="work">Worker: tells what happened</option><option value="all">Owner or partner: anything</option>
        </select>
        <button className="solid" disabled={!p.number || !p.name} onClick={() => run(() => whatsAppPerson(settings, p).then((x) => { setP({ number: '', name: '', can: 'work' }); return x }))}>Add</button>
      </div>
    </section>
  )
}

export function Talk({ settings }: { settings: Settings }) {
  const [t, setT] = useState<TalkState | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [pending, setPending] = useState('')
  const [err, setErr] = useState('')
  const [rec, setRec] = useState<MediaRecorder | null>(null)
  const [key, setKey] = useState('')
  const [setup, setSetup] = useState(false)
  const end = useRef<HTMLDivElement>(null)

  const load = useCallback(() => getTalk(settings).then(setT).catch((e: Error) => setErr(e.message)), [settings])
  useEffect(() => { load() }, [load])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [t?.messages.length])

  const go = async (fn: () => Promise<{ messages: TalkMessage[] }>, said = '') => {
    setBusy(true); setErr(''); setPending(said)
    try { const r = await fn(); setT((o) => (o ? { ...o, messages: r.messages } : o)); return true } catch (e) { setErr((e as Error).message); return false } finally { setBusy(false); setPending('') }
  }
  const send = async (words: string) => {
    if (!words.trim()) return
    setText('')
    if (!await go(() => talkSay(settings, words.trim()), words.trim())) setText(words)   // not sent: nothing typed is lost
  }
  const mic = async () => {
    if (rec) { rec.stop(); return }
    setErr('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const type = ['audio/mp4', 'audio/webm;codecs=opus', 'audio/webm', 'audio/ogg'].find((x) => MediaRecorder.isTypeSupported(x)) ?? ''
      const r = new MediaRecorder(stream, type ? { mimeType: type } : undefined)
      const parts: Blob[] = []
      r.ondataavailable = (e) => { if (e.data.size) parts.push(e.data) }
      r.onstop = () => {
        stream.getTracks().forEach((x) => x.stop())
        setRec(null)
        const blob = new Blob(parts, { type: (r.mimeType || type || 'audio/mp4').split(';')[0] })
        if (blob.size > 0) go(() => talkVoice(settings, blob), '🎙️ …')
      }
      r.start()
      setRec(r)
    } catch {
      setErr("The microphone can't be used: allow Farm Stories to use it in System Settings › Privacy & Security › Microphone.")
    }
  }
  const settingsDo = async (body: Parameters<typeof talkSettings>[1]) => {
    setErr('')
    try { setT(await talkSettings(settings, body)); setKey('') } catch (e) { setErr((e as Error).message) }
  }

  if (!t) return <div className="page tk">{err ? <p className="err">{err}</p> : <p className="hint">Loading…</p>}</div>
  const sp = t.speech
  return (
    <div className="page tk">
      <style>{STYLE}</style>
      {err && <p className="err" onClick={() => setErr('')}>{err}</p>}
      {!t.on ? (
        <section className="tk-set">
          <h3>Talk to your farm</h3>
          <p>Say or type what happened ("paid Ravi 600 for weeding today") or ask ("how much did we spend on labour this month?"). The assistant drafts the entries and answers from your records; nothing is saved until you press Save.</p>
          <p className="hint">To do that, what you say, with names and amounts, and a summary of your farm's records go to the AI you chose in Settings › AI (Claude, or the model on this computer), and voice notes to the speech service you choose below. Your farm's name and place are never sent. It's your choice and between you and those services.</p>
          <button className="solid" onClick={() => settingsDo({ on: true })}>Turn on the farm assistant</button>
        </section>
      ) : (
        <>
          <div className="tk-chat" aria-live="polite">
            {t.messages.length === 0 && !busy && <p className="hint">Try one of these, or press the microphone and speak in English, Tamil or Kannada:</p>}
            {t.messages.map((m, i) => <Bubble key={i} m={m} i={i} busy={busy} act={(i, drop) => go(() => talkSave(settings, m.id ?? i, drop))} />)}
            {pending && <div className="tk-msg person">{pending}</div>}
            {busy && <div className="tk-msg assistant">Thinking…</div>}
            <div ref={end} />
          </div>
          {t.messages.length === 0 && !busy && <div className="tk-try">{TRY.map((x) => <button key={x} className="ghost small" onClick={() => send(x)}>{x}</button>)}</div>}
          <div className="tk-row">
            <button className={`tk-mic${rec ? ' rec' : ''}`} onClick={mic} disabled={busy || (!sp.uses && !rec)} aria-label={rec ? 'Stop and send' : 'Speak'}
              title={sp.uses ? (rec ? 'Stop and send' : 'Speak') : 'Add a Sarvam key below to use voice'}>{rec ? '■' : '🎙️'}</button>
            <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') send(text) }} placeholder={rec ? 'Listening… press ■ to send' : 'Type what happened, or ask'} disabled={busy} />
            <button className="solid" disabled={busy || !text.trim()} onClick={() => send(text)}>Send</button>
          </div>
          <p className="hint">
            {rec ? 'Recording: press ■ when you are done.' : sp.uses ? `Voice notes are heard by ${sp.uses === 'sarvam' ? 'Sarvam' : 'Whisper on this computer'}.` : 'Add a Sarvam key below to use voice notes.'}
            {' '}<button className="link" onClick={() => setSetup(!setup)}>{setup ? 'Hide settings' : 'Settings'}</button>
            {t.messages.length > 0 && <> · <button className="link" onClick={() => go(() => talkForget(settings))}>Start afresh</button></>}
          </p>
        </>
      )}
      {(setup || (t.on && !sp.uses)) && (
        <section className="tk-set">
          <h3>Voice notes</h3>
          <p className="hint">Sarvam (sarvam.ai, in India) hears English, Tamil, Kannada and mixed speech well; bring your own key from dashboard.sarvam.ai (about ₹30 an hour of audio). It's kept on this computer only. Or Whisper on this computer: nothing leaves it, good in English, weaker in Tamil and Kannada.</p>
          <label>Sarvam API key<input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={sp.sarvam ? `Saved (…${sp.last4})` : 'Paste your Sarvam key'} /></label>
          <div className="tk-row">
            <button className="solid" disabled={!key.trim()} onClick={() => settingsDo({ sarvam_key: key.trim() })}>Save key</button>
            {sp.sarvam && <button className="ghost" onClick={() => settingsDo({ forget_sarvam: true })}>Remove key</button>}
            <select value={sp.chosen} onChange={(e) => settingsDo({ speech: e.target.value })} style={{ width: 'auto' }} aria-label="How voice notes are heard">
              <option value="auto">Sarvam if there's a key, else this computer</option>
              <option value="sarvam">Always Sarvam</option>
              <option value="local" disabled={!sp.local}>Only this computer (Whisper){sp.local ? '' : ' (not installed)'}</option>
            </select>
          </div>
          {t.on && <p><button className="link" onClick={() => settingsDo({ on: false })}>Turn the farm assistant off</button></p>}
        </section>
      )}
      {setup && <WhatsAppSetup settings={settings} />}
    </div>
  )
}
