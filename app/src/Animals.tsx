// Animals: each group kept on the farm (fish in the pond, hens), how many there are, what happened to them (deaths,
// a snake, some given away), what they ate and what they cost, with the photos and videos. And the chain the water
// follows on the farm, since the fish live in it and their pond feeds the manure tank.
import { useState } from 'react'
import { addBookMedia, type BookRow, type RecordMedia, type Settings } from './farm'
import { inr } from './lib/money'
import { cap, MediaStrip, niceDay, noPhoto, num, RecordForm, removeRecord, Tile, today, usePlaces, useWork, type Field } from './Register'

type Event = BookRow & { day: string; what: string; count?: number; qty?: number; unit?: string; cause?: string; to_whom?: string; amount?: number; notes?: string; feed?: string | null; media: RecordMedia[] }
type Group = BookRow & { name: string; kind: string; breed?: string; scientific?: string; started_on?: string; started_count?: number; source?: string; status: string
  home?: string | null; now: number; had: number; came: number; went: number; unrecorded: number; counted_on: string | null; survival_pct: number | null; days: number | null
  losses: { why: string; what: string; count: number; times: number }[]; feed: { name: string; qty: number; unit: string; times: number }[]
  feed_bought: { day: string; what: string; qty: number | null; unit: string | null; amount: number; date_unsure: boolean }[]
  spent: number; earned: number; cost_each: number | null; events: Event[]; media: RecordMedia[] }
type Animals = { groups: Group[]; kinds: string[]; whats: string[]; how: string }
export type Flow = { nodes: { uid: string; name: string; layer: string; rank: number; litres: number | null; animals: string[] }[]
  links: { uid: string; from_uid: string; to_uid: string; from_name: string | null; to_name: string | null; carries?: string; how?: string; notes?: string }[]; carries: string[] }

const WHAT: Record<string, [string, string]> = {
  added: ['➕', 'Added'], born: ['🐣', 'Born'], died: ['✝️', 'Died'], killed: ['🐍', 'Taken by a predator'], given: ['🤝', 'Given away'],
  sold: ['💰', 'Sold'], eaten: ['🍽️', 'Eaten'], counted: ['🔢', 'Counted'], fed: ['🥣', 'Fed'], treated: ['💊', 'Treated'], seen: ['👀', 'Seen'], note: ['📝', 'Note'],
}
const ICON: Record<string, string> = { fish: '🐟', poultry: '🐔', duck: '🦆', cattle: '🐄', goat: '🐐', sheep: '🐑', pig: '🐖', rabbit: '🐇', bees: '🐝', other: '🐾' }
const NODE_ICON: Record<string, string> = { source: '☁️', water: '💧', tank: '🛢️', well: '🕳️', compost: '🪱' }

/** Where the water goes: places in columns, sources on the left, with what each link carries. */
export function WaterChain({ flow, title = 'Where the water goes' }: { flow: Flow; title?: string }) {
  if (!flow.links.length) return null
  const ranks = [...new Set(flow.nodes.map((n) => n.rank))].sort((a, b) => a - b)
  const into = (uid: string) => flow.links.filter((l) => l.to_uid === uid)
  return (
    <section className="fcard water-chain">
      <div className="cardhead"><h2 className="serif">{title}</h2></div>
      <div className="wc-cols">
        {ranks.map((r, i) => (
          <div key={r} className="wc-col">
            {flow.nodes.filter((n) => n.rank === r).map((n) => (
              <div key={n.uid} className={`wc-node l-${n.layer}`}>
                <span className="wc-ic" aria-hidden>{n.name.toLowerCase().includes('rain') ? '🌧️' : NODE_ICON[n.layer] ?? '📍'}</span>
                <b>{n.name}</b>
                {n.litres ? <small>{num(n.litres, 0)} L</small> : null}
                {n.animals.length > 0 && <small className="wc-animals">🐟 {n.animals.join(', ')}</small>}
                {i > 0 && <small className="wc-in">{into(n.uid).map((l) => `${l.carries ?? 'water'} from ${l.from_name}`).join(' · ')}</small>}
              </div>
            ))}
            {i < ranks.length - 1 && <span className="wc-arrow" aria-hidden>→</span>}
          </div>
        ))}
      </div>
    </section>
  )
}

export function AnimalsPage({ settings, live }: { settings: Settings; live: boolean }) {
  const { data: A, err, load } = useWork<Animals>(settings, 'animals')
  const { data: flow, load: loadFlow } = useWork<Flow>(settings, 'waterflow')
  const [bump, setBump] = useState(0)
  const places = usePlaces(settings, bump)
  const [group, setGroup] = useState<Record<string, unknown> | null>(null)
  const [ev, setEv] = useState<Record<string, unknown> | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [link, setLink] = useState<Record<string, unknown> | null>(null)
  if (!live) return <div className="page"><p className="hint">Connect to your farm in Settings to keep the animals' records.</p></div>
  if (!A) return <div className="page"><p className="hint">{err || 'Loading…'}</p></div>
  const groupFields: Field[] = [
    { key: 'name', label: 'Name', required: true, placeholder: 'Pond fish' }, { key: 'kind', label: 'Kind', type: 'select', required: true, choices: A.kinds.map((k) => [k, cap(k)]) },
    { key: 'breed', label: 'Breed or kind', placeholder: 'Giant gourami' }, { key: 'scientific', label: 'Scientific name' },
    { key: 'started_on', label: 'Got them on', type: 'date' }, { key: 'started_count', label: 'How many', type: 'number', step: '1' },
    { key: 'source', label: 'From', placeholder: 'Hatchery, neighbour' }, { key: 'cost', label: 'Paid for them', type: 'number', hint: 'Goes into Money and bills.' },
    { key: 'home_area_uid', label: 'Where they live', type: 'water', hint: 'A pond or tank on the farm map.' },
    { key: 'status', label: 'State', type: 'select', choices: [['active', 'On the farm'], ['ended', 'Gone']] }, { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const evFields = (what: string): Field[] => [
    { key: 'day', label: 'Day', type: 'date', required: true },
    { key: 'what', label: 'What happened', type: 'select', required: true, choices: A.whats.map((w) => [w, WHAT[w]?.[1] ?? cap(w)]) },
    ...(['fed', 'treated', 'seen', 'note'].includes(what) ? [] : [{ key: 'count', label: 'How many', type: 'number', step: '1', required: true } as Field]),
    ...(what === 'killed' || what === 'died' ? [{ key: 'cause', label: what === 'killed' ? 'By what' : 'Why, if known', placeholder: what === 'killed' ? 'snake, kingfisher, otter' : '' } as Field] : []),
    ...(what === 'given' || what === 'sold' ? [{ key: 'to_whom', label: 'To whom' } as Field] : []),
    ...(what === 'sold' || what === 'added' ? [{ key: 'amount', label: what === 'sold' ? 'Got for them' : 'Paid', type: 'number', hint: 'Goes into Money and bills.' } as Field] : []),
    ...(what === 'fed' ? [{ key: 'stock_uid', label: 'Feed (from Stock)', type: 'stock' } as Field, { key: 'qty', label: 'How much', type: 'number' } as Field] : []),
    { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const linkFields: Field[] = [
    { key: 'from_uid', label: 'From', type: 'select', required: true, choices: [['rain', 'Rain'], ['borewell', 'Borewell'], ['open well', 'Open well'], ...(places?.waters ?? []).map((w) => [w.uid, `${w.name} (${w.layer})`] as [string, string])] },
    { key: 'to_uid', label: 'To', type: 'water', required: true }, { key: 'carries', label: 'Carries', type: 'select', choices: (flow?.carries ?? ['water']).map((c) => [c, cap(c)]) },
    { key: 'how', label: 'How', placeholder: 'pump, pipe, overflow, by hand' }, { key: 'notes', label: 'Notes', type: 'notes' },
  ]
  const keepFile = async (r: BookRow) => { if (file) await addBookMedia(settings, 'animal_events', r.uid, file).catch(noPhoto) }
  return (
    <div className="page animals">
      <div className="fp-head certs-head">
        <div><p className="eyebrow">Animals</p><h1 className="serif">The animals on the farm, and what happens to them.</h1></div>
        <div className="row no-print">
          <button className="primary" onClick={() => setGroup({ kind: 'fish', status: 'active', started_on: today() })}>Add animals</button>
          <button className="ghost" onClick={() => setLink({ carries: 'water' })}>Add where water goes</button>
        </div>
      </div>
      {group && <RecordForm settings={settings} kind="animal_groups" fields={groupFields} places={places} start={group} title={group.uid ? `Change ${String(group.name)}` : 'Animals kept on the farm'}
        onDone={() => { setGroup(null); setBump((b) => b + 1); load(); loadFlow() }} onCancel={() => setGroup(null)} />}
      {link && <RecordForm settings={settings} kind="water_links" fields={linkFields} places={places} start={link} title="Water goes from one place to another"
        onDone={() => { setLink(null); loadFlow() }} onCancel={() => setLink(null)} />}
      {ev && <RecordForm settings={settings} kind="animal_events" fields={(d) => evFields(String(d.what ?? 'note'))} places={places} start={ev} title={ev.uid ? 'Change the record' : `What happened to ${String(ev._name)}`}
        extra={(d) => d.uid ? null : <label className="mf-file">A photo or video (optional)<input type="file" accept="image/*,video/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>}
        hasFile={!!file} onMoved={async (r) => { if (r) await keepFile(r); setFile(null); load() }}
        onDone={async (r) => { await keepFile(r); setFile(null); setEv(null); load() }} onCancel={() => { setEv(null); setFile(null) }} />}
      {flow && <WaterChain flow={flow} />}
      {A.groups.length === 0 && <section className="fcard empty-state"><p className="serif">No animals yet.</p><p className="hint">Add the fish in the pond, the hens or the cows: how many you got, where from and where they live. Then record what happens: deaths, a snake, some given away, feeding.</p></section>}
      {A.groups.map((g) => (
        <section key={g.uid} className={`fcard animal-group ${g.status}`}>
          <div className="cardhead">
            <h2 className="serif">{ICON[g.kind] ?? '🐾'} {g.name}{g.breed ? <small> · {g.breed}{g.scientific ? <i> ({g.scientific})</i> : null}</small> : null}</h2>
            <div className="row no-print">
              <button className="primary small" onClick={() => setEv({ group_uid: g.uid, _name: g.name, day: today(), what: 'killed', count: 1, cause: 'snake' })}>Record what happened</button>
              <button className="ghost small" onClick={() => setEv({ group_uid: g.uid, _name: g.name, day: today(), what: 'fed' })}>Fed</button>
              <button className="ghost small" onClick={() => setEv({ group_uid: g.uid, _name: g.name, day: today(), what: 'counted', count: g.now })}>Count</button>
              <button className="ghost small" onClick={() => setGroup({ ...g })}>Edit</button>
            </div>
          </div>
          <p className="hint">{[g.started_on ? `${num(g.started_count, 0)} came on ${niceDay(g.started_on)}` : null, g.source ? `from ${g.source}` : null, g.home ? `living in ${g.home}` : null,
            g.days != null ? `${g.days} days on the farm` : null].filter(Boolean).join(' · ')}</p>
          <div className="money-top">
            <Tile label="Here now" value={num(g.now, 0)} sub={g.counted_on ? `counted ${niceDay(g.counted_on)}` : 'worked out from the records: count them to check'} tone="in" />
            <Tile label="Gone" value={num(g.went + g.unrecorded, 0)} sub={[...g.losses.map((l) => `${l.count} ${l.why}`), g.unrecorded ? `${g.unrecorded} not recorded (died or given away)` : ''].filter(Boolean).join(', ') || 'none'} tone={g.went + g.unrecorded ? 'warn' : 'ok'} />
            <Tile label="Feed" value={g.feed_bought.length ? `${num(g.feed_bought.reduce((n, f) => n + (f.qty ?? 0), 0))} kg bought` : g.feed.length ? `${num(g.feed[0].qty)} ${g.feed[0].unit}` : '—'}
              sub={g.feed.length ? g.feed.map((f) => `${num(f.qty)} ${f.unit} ${f.name} fed`).join(', ') : 'record feeding to see what they eat'} />
            <Tile label="Cost so far" value={inr(g.spent)} sub={[g.cost_each ? `${inr(g.cost_each)} for each one here now` : null, g.earned ? `${inr(g.earned)} earned` : null].filter(Boolean).join(' · ') || 'bills marked for them'} tone="out" />
          </div>
          {g.feed_bought.length > 0 && (
            <ul className="feed-bills">{g.feed_bought.map((f, i) => <li key={i}>🧾 {f.date_unsure ? <span className="tag warn">date to check</span> : null} {niceDay(f.day)}: {f.what}{f.qty ? `, ${num(f.qty)} ${f.unit ?? ''}` : ''} <b>{inr(f.amount)}</b></li>)}</ul>
          )}
          <h3 className="serif">What happened</h3>
          {g.events.length === 0 ? <p className="hint">Nothing recorded yet.</p> : (
            <ol className="animal-timeline">
              {g.events.map((e) => (
                <li key={e.uid} className={`ae-${e.what}`}>
                  <span className="ae-ic" aria-hidden>{e.what === 'killed' && e.cause && !/snake/i.test(e.cause) ? '🦅' : WHAT[e.what]?.[0] ?? '•'}</span>
                  <div className="ae-body">
                    <b>{niceDay(e.day)}: {WHAT[e.what]?.[1] ?? cap(e.what)}{e.count ? ` · ${e.count}` : ''}{e.cause ? ` · ${e.cause}` : ''}{e.to_whom ? ` · to ${e.to_whom}` : ''}
                      {e.what === 'fed' && e.qty ? ` · ${num(e.qty)} ${e.unit ?? 'kg'}${e.feed ? ` of ${e.feed}` : ''}` : ''}{e.amount ? ` · ${inr(e.amount)}` : ''}</b>
                    {e.notes && <p>{e.notes}</p>}
                    <MediaStrip settings={settings} kind="animal_events" uid={e.uid} media={e.media} onChange={load} />
                  </div>
                  <span className="ml-act no-print"><button className="ghost small" onClick={() => setEv({ ...e, _name: g.name })}>Edit</button>
                    <button className="ghost small" onClick={() => removeRecord(settings, 'animal_events', e.uid, 'this record', load)}>Delete</button></span>
                </li>
              ))}
            </ol>
          )}
          {g.notes ? <p className="as-notes">{String(g.notes)}</p> : null}
        </section>
      ))}
      <p className="hint">{A.how}</p>
    </div>
  )
}
