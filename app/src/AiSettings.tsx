// Settings › AI: one switch for every AI feature on this farm, and the farmer's own Claude API key.
// The key is kept on the computer where the farm lives (the farmer's own config folder), never in the farm file, its
// backups or on phones; Farm Stories ships without one, so each person brings their own (docs/AI.md).
import { useEffect, useState } from 'react'
import { forgetAiKey, getAi, saveAiKey, setAiOn, testAiKey, type AiSettings, type Settings } from './farm'

const CONSOLE = 'https://console.anthropic.com'

export function AiCard({ settings }: { settings: Settings }) {
  const [a, setA] = useState<AiSettings | null>(null)
  const [err, setErr] = useState('')
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState('')
  const [said, setSaid] = useState<{ ok: boolean; words: string } | null>(null)
  useEffect(() => { getAi(settings).then(setA).catch((e: Error) => setErr(e.message)) }, [settings])
  const run = async (what: string, f: () => Promise<AiSettings>, ok?: string) => {
    setBusy(what); setErr(''); setSaid(null)
    try { setA(await f()); if (ok) setSaid({ ok: true, words: ok }) } catch (e) { setErr((e as Error).message) }
    setBusy('')
  }
  const test = async () => {
    setBusy('test'); setSaid(null)
    try { setSaid(await testAiKey(settings)) } catch (e) { setSaid({ ok: false, words: (e as Error).message }) }
    setBusy('')
  }
  if (!a) return err ? <p className="err">{err}</p> : <p className="hint">Opening…</p>
  const where = a.on_server ? 'on your farm server' : 'on this computer'
  return (
    <div className="ai-set">
      <label className="ai-switch">
        <input type="checkbox" checked={a.on} disabled={!!busy} onChange={(e) => run('on', () => setAiOn(settings, e.target.checked)).then(() => window.dispatchEvent(new Event('farmstories:ai')))} />
        <span><b>Use AI on this farm</b> — the planner, the farm story, certification ideas, reading papers, the
          Planner's helper and the journal reader. Off, nothing is sent to Claude or to the computer model, and those
          features say to turn AI on first.</span>
      </label>

      <h4>Your Claude API key</h4>
      <p className={`ai-key ${a.key.set ? 'on' : ''}`} role="status">
        <i />{a.key.source === 'settings' ? <>A key is saved {where}, ending in <code>…{a.key.last4}</code>.</>
          : a.key.source === 'environment' ? <>Using the key in this computer's <code>ANTHROPIC_API_KEY</code>{a.key.last4 && <>, ending in <code>…{a.key.last4}</code></>}. Save one here to use that instead.</>
          : <>No key yet. Claude features need your own key; the computer model (offline) doesn't.</>}
      </p>
      <form className="ai-keyform" onSubmit={(e) => { e.preventDefault(); if (key.trim()) run('save', () => saveAiKey(settings, key), 'Saved. Press Test to check it.').then(() => setKey('')) }}>
        <input type="password" autoComplete="off" spellCheck={false} placeholder="sk-ant-…" value={key} onChange={(e) => setKey(e.target.value)} aria-label="Claude API key" />
        <button className="solid" disabled={!!busy || !key.trim()} aria-busy={busy === 'save'}>{a.key.source === 'settings' ? 'Replace' : 'Save'}</button>
        <button type="button" className="ghost" disabled={!!busy || !a.key.set} aria-busy={busy === 'test'} onClick={test}>Test</button>
        {a.key.source === 'settings' && <button type="button" className="ghost danger" disabled={!!busy} onClick={() => run('forget', () => forgetAiKey(settings), 'Key removed.')}>Remove</button>}
      </form>
      {said && <p className={said.ok ? 'ok' : 'err'} role="status">{said.words}</p>}
      {err && <p className="err">{err}</p>}
      <p className="hint">Kept only {where}, in your own private settings folder: never in the farm file, its backups,
        copies or phones. Farm Stories comes without a key, so everyone who uses it brings their own, and Anthropic
        bills them directly.</p>

      <details className="set-more" open={!a.key.set}>
        <summary>How to get your own key (about 5 minutes)</summary>
        <ol className="set-steps">
          <li>Open the <a href={CONSOLE} target="_blank" rel="noreferrer">Claude Console ↗</a> and sign in, or make an
            account. It is separate from a Claude.ai chat subscription: a Pro or Max plan doesn't include API use.</li>
          <li>Under <b>Billing</b>, add a card and buy a little credit (US$5 is plenty to start). You pay only for
            what you use; the Console shows each day's cost.</li>
          <li>Optional but wise: under <b>Limits</b>, set a monthly spend limit, so a bill can never surprise you.</li>
          <li>Under <b>API keys</b>, press <b>Create key</b>, name it "Farm Stories", and copy it. It starts with
            <code> sk-ant-</code> and is shown only once.</li>
          <li>Paste it above, press <b>Save</b>, then <b>Test</b>.</li>
        </ol>
        <p className="hint">Treat the key like a password: don't email it or put it in a shared document. If it ever
          leaks, delete it in the Console (API keys) and make a new one. Prefer no account at all? Set up the computer
          model under Offline AI in the Journal's settings: free, and nothing leaves the computer.</p>
      </details>
    </div>
  )
}
