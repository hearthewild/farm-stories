// Settings › AI: one switch for every AI feature on this farm, and the farmer's own Claude API key.
// The key is kept on the computer where the farm lives (the farmer's own config folder), never in the farm file, its
// backups or on phones; Farm Stories ships without one, so each person brings their own (docs/AI.md).
// Or no key at all: "Use Claude Desktop instead" adds the farm's connector (`farmstories mcp`) to the farmer's own
// Claude Desktop, which then talks with them about the farm through their own Claude account.
import { useEffect, useState } from 'react'
import { forgetAiKey, getAi, getClaudeDesktopSetup, saveAiKey, setAiOn, setReaderModel, testAiKey, type AiSettings, type Settings } from './farm'
import { OfflineAISetup } from './OfflineAI'

const CONSOLE = 'https://console.anthropic.com'
const CLAUDE_DOWNLOAD = 'https://claude.ai/download'

/** Every part of the app that can use AI, and whether it can be chosen each time it's used. */
const USES: { icon: string; what: string; each?: boolean; journal?: boolean }[] = [
  { icon: '📓', what: 'Journal: reading entries', journal: true },
  { icon: '💬', what: "Planner's helper" },
  { icon: '🗺', what: 'Plan my farm', each: true },
  { icon: '📖', what: 'Farm story', each: true },
  { icon: '✅', what: 'Certification ideas', each: true },
  { icon: '📄', what: 'Reading papers (soil tests, certificates)', each: true },
]

/** Who does what, at a glance: the farm's default AI, what to use when Claude can't be reached, and each part. */
function WhoDoesWhat({ a, settings, reload }: { a: AiSettings; settings: Settings; reload: () => void }) {
  const [err, setErr] = useState('')
  const computers = [...new Set([...(a.local_models ?? []), ...(a.local_model ? [a.local_model] : [])])]
  const local = a.model === 'local'
  const title = (id: string) => (a.models ?? []).find((m) => m.id === id)?.title.replace(/ \(.*\)$/, '') ?? id
  const def = local ? (a.local_model ? `This computer · ${a.local_model}` : 'This computer · no model yet') : title(a.model)
  const back = local ? '' : a.local_model ? `if Claude can't be reached: this computer · ${a.local_model}` : "if Claude can't be reached: waits"
  const set = (m: { model?: string; local_model?: string }) => { setErr(''); setReaderModel(settings, m).then(reload).catch((x: Error) => setErr(x.message)) }
  return (
    <div className="ai-who">
      <div className="ai-default">
        <label>Default AI for this farm
          <select disabled={!a.on} value={local ? `local:${a.local_model}` : a.model} onChange={(e) => { const v = e.target.value; set(v.startsWith('local:') ? { model: 'local', local_model: v.slice(6) } : { model: v }) }}>
            {computers.map((m) => <option key={m} value={`local:${m}`}>This computer: {m} (free, private)</option>)}
            {!computers.length && <option value="local:">This computer (free): download a model below first</option>}
            {(a.models ?? []).filter((m) => m.id !== 'local').map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
          </select>
        </label>
        {!local && <label>If Claude can't be reached
          <select disabled={!a.on} value={a.local_model} onChange={(e) => set({ local_model: e.target.value })}>
            <option value="">Wait until it's back online</option>
            {computers.map((m) => <option key={m} value={m}>Use this computer: {m}</option>)}
          </select>
        </label>}
      </div>
      <table className="ai-uses">
        <thead><tr><th>Part of the app</th><th>Uses now</th></tr></thead>
        <tbody>
          {USES.map((u) => {
            const off = !a.on || (u.journal && !a.journal_ai)
            return (
              <tr key={u.what} className={off ? 'off' : ''}>
                <td><span className="ai-ic" aria-hidden>{u.icon}</span>{u.what}</td>
                <td>{!a.on ? 'Off (AI is off)' : off ? 'Off (turn it on in the Journal’s settings)'
                  : <><b>{def}</b>{back && <small> · {back}</small>}{u.each && <small> · or choose Claude or this computer each time</small>}</>}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {err && <p className="err">{err}</p>}
    </div>
  )
}

export function AiCard({ settings }: { settings: Settings }) {
  const [a, setA] = useState<AiSettings | null>(null)
  const [err, setErr] = useState('')
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState('')
  const [said, setSaid] = useState<{ ok: boolean; words: string } | null>(null)
  const load = () => getAi(settings).then(setA).catch((e: Error) => setErr(e.message))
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

      <h4>Who does what</h4>
      <WhoDoesWhat a={a} settings={settings} reload={load} />

      <h4>Your Claude API key</h4>
      <p className={`ai-key ${a.key.set ? 'on' : ''}`} role="status">
        <i />{a.key.source === 'settings' ? <>A key is saved {where}, ending in <code>…{a.key.last4}</code>.</>
          : a.key.source === 'environment' ? <>Using the key in this computer's <code>ANTHROPIC_API_KEY</code>{a.key.last4 && <>, ending in <code>…{a.key.last4}</code></>}. Save one here to use that instead.</>
          : a.key.source === 'signin' ? <>Using the Claude sign-in made on {a.on_server ? 'the farm server' : 'this computer'} with <code>ant auth login</code> (a Claude Console account, not a key). Save a key here to use that instead.</>
          : <>No key yet. Claude features need your own key; the computer model (offline) doesn't.</>}
        {a.key.source === 'settings' && a.key.signin && <small> It is used instead of the Claude sign-in also on {a.on_server ? 'the server' : 'this computer'}.</small>}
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
          leaks, delete it in the Console (API keys) and make a new one. Prefer no account at all? Use a computer model
          (below): free, and nothing leaves the computer.</p>
      </details>

      <ClaudeDesktop settings={settings} aiOn={a.on} />

      <div className="ai-offline"><OfflineAISetup settings={settings} onModel={load} /></div>
    </div>
  )
}

/** Use Claude Desktop instead: the lines to paste into its config, with where that file is on a Mac and on Windows. */
function ClaudeDesktop({ settings, aiOn }: { settings: Settings; aiOn: boolean }) {
  const [cfg, setCfg] = useState('')
  const [err, setErr] = useState('')
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    getClaudeDesktopSetup(settings).then((r) => setCfg(JSON.stringify(r.config, null, 2))).catch((e: Error) => setErr(e.message))
  }, [settings])
  const copy = async () => {
    try { await navigator.clipboard.writeText(cfg); setCopied(true); setTimeout(() => setCopied(false), 2500) }
    catch { setErr('Copying was refused here: select the lines and copy them yourself.') }
  }
  return (
    <details className="set-more ai-desktop">
      <summary>Use Claude Desktop instead</summary>
      <p className="hint">Already have a Claude account (Free, Pro or Max)? Add Farm Stories to your own Claude Desktop
        and talk with Claude about this farm there, with no API key. Claude Desktop does the talking, through your own
        account; Farm Stories only answers its questions about the farm.</p>
      {!aiOn && <p className="err" role="status">Turn on <b>Use AI on this farm</b> above first: while it's off, the
        farm doesn't answer Claude Desktop.</p>}
      <ol className="set-steps">
        <li>Install <a href={CLAUDE_DOWNLOAD} target="_blank" rel="noreferrer">Claude Desktop ↗</a> and sign in.</li>
        <li>In Claude Desktop, open <b>Settings › Developer › Edit Config</b>. It opens the file
          <code> claude_desktop_config.json</code>:
          <ul>
            <li>Mac: <code>~/Library/Application Support/Claude/claude_desktop_config.json</code></li>
            <li>Windows: <code>%APPDATA%\Claude\claude_desktop_config.json</code></li>
          </ul>
        </li>
        <li>Paste these lines into it. If the file already has <code>"mcpServers"</code>, add only the
          <code> "farm-stories"</code> part inside it.
          {err && <p className="err">{err}</p>}
          {cfg && <div className="ai-config">
            <pre aria-label="Lines for claude_desktop_config.json">{cfg}</pre>
            <button type="button" className="ghost" onClick={copy}>{copied ? 'Copied' : 'Copy'}</button>
          </div>}
        </li>
        <li>Save the file, then <b>quit and restart Claude Desktop</b>. Farm Stories shows up under its tools.</li>
        <li>Keep Farm Stories open while you talk, and ask, for example: "Look at my farm and suggest what to plant
          for birds before the rains."</li>
      </ol>
      <p className="hint">Claude sees the farm in metres from one corner, what grows by layer, the usual weather, your
        open tasks and short bits of recent journal notes: never the farm's map position, its name, land records or
        threatened plants. It can save a plan as a draft in Plan my farm, and nothing more: nothing is planted or
        added to the Planner until you accept lines there. The lines start this computer's Farm Stories; after moving
        or reinstalling the app, copy them again.</p>
    </details>
  )
}
