// The Planner's assistant: ask about the farm's work; it answers and proposes to-dos, which change nothing until accepted.
import { useCallback, useEffect, useRef, useState } from 'react'
import { answerProposal, forgetChat, getChat, getJournal, sendChat, setReaderModel, type Settings } from './farm'
import type { AssistantMessage, Journal } from './types'
import { ask } from './lib/ask'

const ICON = { add: '➕', move: '📅', done: '✅' } as const
const VERB = { add: 'Add', move: 'Move', done: 'Tick off' } as const
const nice = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const STARTERS = ['What should I get ready before the rains?', 'What can wait until next month?', 'Plan this week for me']

/** Which model answers: the same choice as the journal's reader (Journal › Who reads it), so it's set in one place. */
export function useHelperModel(settings: Settings) {
  const [j, setJ] = useState<Journal | null>(null)
  const load = useCallback(() => { getJournal(settings).then(setJ).catch(() => setJ(null)) }, [settings])
  useEffect(load, [load])
  const local = j?.model === 'local'
  const name = !j ? '' : local ? (j.local_model ? `This computer (${j.local_model})` : 'This computer (no model installed)')
    : j.models.find((m) => m.id === j.model)?.title.split(' (')[0] ?? 'Claude'
  const set = (v: string) => setReaderModel(settings, v.startsWith('local:') ? { model: 'local', local_model: v.slice(6) } : { model: v }).then(load)
  return { j, name, local, set, load }
}

/** The model picker, as on the Journal page: computer models first (free, private), then Claude (API credits). */
function ModelPick({ m }: { m: ReturnType<typeof useHelperModel> }) {
  const [err, setErr] = useState('')
  const j = m.j
  if (!j) return null
  const computers = [...new Set([...j.local_models, ...(j.local_model ? [j.local_model] : [])])]
  return (
    <div className="asst-modelpick">
      <label>Answers with
        <select value={j.model === 'local' ? `local:${j.local_model}` : j.model} onChange={(e) => { setErr(''); m.set(e.target.value).catch((x: Error) => setErr(x.message)) }}>
          {computers.map((x) => <option key={x} value={`local:${x}`}>This computer: {x} (free, nothing leaves it)</option>)}
          {!computers.length && <option value="local:">This computer (free): install a model first</option>}
          {j.models.filter((x) => x.id !== 'local').map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}
        </select>
      </label>
      <small>{m.local ? 'Free and private: nothing leaves this computer. Small models miss more.' : 'Sent to Claude: your to-dos, the season and the forecast, never the farm\'s name or place. Paid from your Anthropic API credits.'} The journal reads with the same choice.</small>
      {err && <p className="err">{err}</p>}
    </div>
  )
}

export function AssistantPanel({ settings, onChanged, onClose, model }: { settings: Settings; onChanged: () => void; onClose: () => void; model: ReturnType<typeof useHelperModel> }) {
  const [msgs, setMsgs] = useState<AssistantMessage[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { getChat(settings).then((c) => setMsgs(c.messages)).catch((e: Error) => setErr(e.message)) }, [settings])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs, busy])
  const send = async (t: string) => {
    if (!t.trim() || busy) return
    setBusy(true); setErr(''); setText('')
    setMsgs((m) => [...m, { role: 'farmer', text: t, at: new Date().toISOString() }])
    try { setMsgs((await sendChat(settings, t)).messages) }
    catch (e) { setErr((e as Error).message); setText(t); setMsgs((m) => m.slice(0, -1)) }   // not sent: back in the box
    setBusy(false)
  }
  const answer = async (mi: number, pi: number, yes: boolean) => {
    if (busy) return
    const id = msgs[mi].id ?? mi   // its own id: its place in the list can change
    try { setMsgs((await answerProposal(settings, id, pi, yes)).messages); setErr(''); if (yes) onChanged() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <section className="fcard asst">
      <header><h3>💬 Ask about the work</h3>
        <div>{msgs.length > 0 && <button className="link" onClick={async () => { if (await ask('Clear this conversation? Your to-dos stay as they are.', 'Clear')) setMsgs((await forgetChat(settings)).messages) }}>Clear</button>}
          <button className="link" onClick={onClose}>Close</button></div></header>
      <ModelPick m={model} />
      <div className="asst-log">
        {msgs.length === 0 && <p className="hint">Ask what to do next, what to get ready for the rains, or to plan a week. It sees your to-dos, the season, the forecast and open certification steps; never the farm's name or place. It suggests changes; nothing changes until you accept.</p>}
        {msgs.map((m, mi) => (
          <div key={mi} className={`asst-msg ${m.role}`}>
            <p>{m.text}</p>
            {m.proposals?.map((p, pi) => (
              <div key={pi} className={`asst-prop ${p.state}`}>
                <span className="asst-ico">{ICON[p.action]}</span>
                <div><b>{VERB[p.action]}: {p.title}</b>{p.due && <small> · {nice(p.due)}</small>}<small className="asst-why">{p.why}</small></div>
                {p.state === 'proposed' ? <span className="asst-btns"><button className="wc-btn" disabled={busy} onClick={() => answer(mi, pi, true)}>Accept</button>
                  <button className="wc-btn off" disabled={busy} onClick={() => answer(mi, pi, false)}>No</button></span>
                  : <em>{p.state === 'accepted' ? 'Done ✓' : 'Turned down'}</em>}
              </div>
            ))}
            {m.model && <small className="asst-model">{m.model.startsWith('claude-opus') ? 'Claude Opus' : m.model.startsWith('claude-haiku') ? 'Claude Haiku' : m.model.startsWith('claude') ? 'Claude' : `This computer (${m.model})`}</small>}
          </div>
        ))}
        {busy && <div className="asst-msg assistant thinking"><span /><span /><span /></div>}
        <div ref={end} />
      </div>
      {err && <p className="err">{err}</p>}
      {msgs.length === 0 && <div className="asst-starters">{STARTERS.map((s) => <button key={s} className="ghost small" onClick={() => send(s)}>{s}</button>)}</div>}
      <form className="asst-in" onSubmit={(e) => { e.preventDefault(); send(text) }}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about the farm's work…" disabled={busy} />
        <button className="solid" disabled={busy || !text.trim()}>Ask</button>
      </form>
    </section>
  )
}
