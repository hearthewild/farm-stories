import { useCallback, useEffect, useState } from 'react'
import { deleteModel, getOfflineAI, modelUpdates, pullModel, type Settings } from './farm'
import type { OfflineAI, OfflineModel } from './types'

const gb = (x: number | null) => (x == null ? '?' : `${Math.round(x * 10) / 10} GB`)

/** Offline AI setup (#42): is Ollama here, is a model there, can this computer run one. Downloads only on a yes. */
export function OfflineAISetup({ settings, onModel }: { settings: Settings; onModel: () => void }) {
  const [o, setO] = useState<OfflineAI | null>(null)
  const [err, setErr] = useState('')
  const [ask, setAsk] = useState<OfflineModel | null>(null)
  const [busy, setBusy] = useState(false)
  const [drop, setDrop] = useState<string | null>(null)       // a model the farmer pressed Delete on: asks first
  const [said, setSaid] = useState('')

  const load = useCallback(() => getOfflineAI(settings).then((x) => { setO(x); setErr('') }).catch((x: Error) => setErr(x.message)), [settings])
  useEffect(() => { load() }, [load])
  const pulling = !!o?.pull.running
  useEffect(() => {                                   // while a download runs, show how far it got
    if (!pulling) return
    const t = window.setInterval(() => getOfflineAI(settings).then((x) => {
      setO(x)
      if (!x.pull.running && x.pull.done) onModel()
    }).catch(() => {}), 2000)
    return () => window.clearInterval(t)
  }, [pulling, settings, onModel])

  if (err) return <div className="oai"><p className="err">{err}</p><button className="ghost small" onClick={load}>Check again</button></div>
  if (!o) return <div className="oai"><p className="hint">Checking this computer…</p></div>

  const s = o.system
  const where = o.on_server ? 'the farm’s server' : 'this computer'
  const pct = o.pull.total ? Math.min(100, Math.round((o.pull.completed / o.pull.total) * 100)) : 0
  const start = (m: OfflineModel) => {
    setBusy(true)
    pullModel(settings, m.model).then(() => { setAsk(null); return load() }).catch((x: Error) => setErr(x.message)).finally(() => setBusy(false))
  }

  const here = o.here ?? []
  const up = o.updates
  const update = (name: string) => {
    setBusy(true); setSaid('')
    pullModel(settings, name, true).then(() => load()).catch((x: Error) => setErr(x.message)).finally(() => setBusy(false))
  }
  const remove = (name: string) => {
    setBusy(true); setSaid('')
    deleteModel(settings, name).then(() => { setDrop(null); setSaid(`${name} was deleted.`); onModel(); return load() })
      .catch((x: Error) => setErr(x.message)).finally(() => setBusy(false))
  }
  const updates = (b: { check?: boolean; auto?: boolean }) => {
    setBusy(true); setSaid('')
    modelUpdates(settings, b).then((x) => { setO(x); if (b.check) setSaid(Object.values(x.here ?? []).some((m) => m.newer) ? 'A newer version is out: see Update below.' : 'All up to date.') })
      .catch((x: Error) => setErr(x.message)).finally(() => setBusy(false))
  }
  const others = here.filter((m) => m.name !== drop).map((m) => m.name)

  return (
    <div className="oai">
      <h3>Offline AI</h3>
      <p className="oai-heavy">{o.heavy}</p>
      {o.on_server && <p className="hint">Your farm lives on its server, so the journal is read there: these are the server’s numbers, and a model would be downloaded to it.</p>}
      <p className="oai-sys">
        <b>{o.on_server ? 'The server' : 'This computer'}:</b> {gb(s.ram_gb)} of memory{s.apple_silicon ? ' (Apple silicon: shared with the graphics, which helps)' : ''}
        {s.gpu_gb ? `, a graphics card with ${gb(s.gpu_gb)}` : ''}, {gb(s.disk_free_gb)} free on the disk where models go.
      </p>

      {!o.ollama.installed && (
        <div className="oai-step">
          <p><b>First, install Ollama</b>, the free program that runs models on {where}:</p>
          <ol>{o.install_steps.map((x) => <li key={x}>{x}</li>)}</ol>
          <p><a href="https://ollama.com" target="_blank" rel="noreferrer">ollama.com</a> · <button className="link" onClick={load}>Check again</button></p>
        </div>
      )}
      {o.ollama.installed && !o.ollama.running && (
        <div className="oai-step"><p><b>Ollama is installed but not running.</b> Open it once (it then stays in the background), then <button className="link" onClick={load}>check again</button>.</p></div>
      )}
      {o.ollama.running && (
        <p className="oai-ok">✓ Ollama is running{o.installed.length ? `, with ${o.installed.join(', ')}` : ', with no model yet'}.</p>
      )}

      {here.length > 0 && (
        <div className="oai-here">
          <h4>Installed on {o.on_server ? 'the server' : 'this computer'}</h4>
          <ul>
            {here.map((m) => (
              <li key={m.name}>
                <div>
                  <b>{m.name}</b> <span className="hint">{gb(m.size_gb)}</span>
                  {m.in_use && <span className="oai-tag">In use</span>}
                  <p className="oai-words">{m.newer ? '↑ A newer version is out.' : m.newer === false ? '✓ Up to date.' : 'Not checked for updates yet.'}</p>
                </div>
                <div className="oai-buttons">
                  {m.newer && <button className="solid small" disabled={busy || pulling} onClick={() => update(m.name)}>Update</button>}
                  <button className="ghost small danger" disabled={busy || (pulling && o.pull.model === m.name)} onClick={() => setDrop(m.name)}>Delete…</button>
                </div>
                {drop === m.name && (
                  <div className="oai-ask" role="alertdialog" aria-label={`Delete ${m.name}?`}>
                    <p><b>Delete {m.name}?</b> It frees {gb(m.size_gb)} on {where}. You can download it again later.</p>
                    {m.in_use && <p>The journal and the other AI parts use it now: {others.length ? `they'll use ${others[0]} instead.` : 'with no other model here, they wait until you download one or choose Claude.'}</p>}
                    <div className="oai-buttons">
                      <button className="solid danger" disabled={busy} onClick={() => remove(m.name)}>Yes, delete it</button>
                      <button className="ghost" onClick={() => setDrop(null)}>Keep it</button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
          {up && (
            <div className="oai-updates">
              <p className="hint">{up.checked ? `Looked for updates ${new Date(up.checked).toLocaleString()}.` : 'Updates are looked for once a day.'}{' '}
                <button className="link" disabled={busy} onClick={() => updates({ check: true })}>Check now</button></p>
              {up.error && <p className="err">{up.error}</p>}
              <label className="check">
                <input type="checkbox" checked={up.auto} disabled={busy} onChange={(e) => updates({ auto: e.target.checked })} />
                <span>Update models by themselves <small className="hint">An update can be several GB, so only if {where} is on Wi-Fi or a wired connection, not mobile data. Off, you get an Update button instead.</small></span>
              </label>
            </div>
          )}
          {said && <p className="oai-ok" role="status">{said}</p>}
        </div>
      )}
      {pulling && (
        <div className="oai-pull" role="status">
          <p>Downloading {o.pull.model}: {pct}%{o.pull.status && !o.pull.status.startsWith('pulling') ? ` (${o.pull.status})` : ''}. You can keep using the app; it carries on in the background.</p>
          <progress max={100} value={pct} />
        </div>
      )}
      {o.pull.error && <p className="err">{o.pull.error}</p>}
      {o.pull.done && !pulling && <p className="oai-ok">✓ {o.pull.model} is ready. The journal reads with it from now on.</p>}

      <ul className="oai-models">
        {o.models.map((m) => (
          <li key={m.model} className={`fit-${m.level}`}>
            <div>
              <b>{m.model}</b> <span className="hint">{gb(m.download_gb)} download · {m.about}</span>
              {m.model === o.suggest && !m.installed && <span className="oai-tag">Best for {where}</span>}
              <p className="oai-words">{m.level === 'good' ? '✓ ' : m.level === 'slow' ? '◐ ' : '✕ '}{m.words}</p>
            </div>
            {m.installed ? <span className="oai-ok">Installed</span>
              : o.ollama.running && m.can_download && !pulling && (
                <button className="ghost small" onClick={() => setAsk(m)}>Download…</button>
              )}
          </li>
        ))}
      </ul>
      {!o.suggest && <p className="oai-step">{o.on_server ? 'The server' : 'This computer'} probably can’t run any of these well. Choose Claude under “Who reads it” instead: it reads well and quickly, paid per entry.</p>}

      {ask && (
        <div className="oai-ask" role="alertdialog" aria-label={`Download ${ask.model}?`}>
          <p><b>Download {ask.model} ({gb(ask.download_gb)}) to {where}?</b></p>
          <p>{o.data.replace('{gb}', String(ask.download_gb))}</p>
          {ask.level === 'slow' && <p>{ask.words}</p>}
          <p className="hint">Nothing downloads until you press the button below. Ollama keeps it in {s.models_dir}.</p>
          <div className="oai-buttons">
            <button className="solid" disabled={busy} onClick={() => start(ask)}>Yes, download {gb(ask.download_gb)}</button>
            <button className="ghost" onClick={() => setAsk(null)}>Not now</button>
          </div>
        </div>
      )}
    </div>
  )
}
