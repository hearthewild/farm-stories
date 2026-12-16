// The farmer cards from Hear The Wild's "My farm" page, fed by the engine (GET /farm/helpers): who works on the
// farm, pest patrol, when they are awake, crop raiders, visitors from far away, new on the farm, the mini forest.
// Same order and words as the website. Threatened species never appear by name.
import { openKind } from './Kind'
import { SpeciesPic } from './SpeciesPic'
import { useEffect, useState } from 'react'
import { getHelpers, type Settings } from './farm'
import type { Helper, Helpers } from './types'

const hourWord = (h: number) => `${((h + 11) % 12) + 1} ${h < 12 ? 'am' : 'pm'}`
const day = (d: string) => new Date(`${d}T12:00:00Z`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const n0 = (v: number) => v.toLocaleString('en-IN')
const JOB_COLOUR: Record<string, string> = {
  insects: '#2e7d4f', hunters: '#8a4b2a', wetland: '#2f78b7', fruit: '#d08a1e', seeds: '#9a7b2f', nectar: '#c4457a', cleanup: '#6b675e',
}

export function useHelpers(settings: Settings, live: boolean, range?: { from: string; to: string; key: string }) {
  const [got, setGot] = useState<{ h: Helpers; from: string; to: string } | null>(null)
  const from = range && range.key !== '30' ? range.from : ''
  const to = range && range.key !== '30' ? range.to : ''
  useEffect(() => {
    if (!live) return
    let on = true
    getHelpers(settings, from, to).then((x) => { if (on) setGot({ h: x, from, to }) }).catch(() => undefined)
    return () => { on = false }
  }, [settings, live, from, to])
  return got && got.from === from && got.to === to ? got.h : null       // other days picked: the ones before go at once
}

function Face({ x }: { x: Helper }) {
  return (
    <li className="hf">
      <button className="hf-open" onClick={() => openKind(x.scientific || x.common)} aria-label={`Open ${x.common}`}>
        <SpeciesPic src={x.photo} credit={x.photo_credit} />
        <span><b>{x.common}</b><small>{n0(x.calls)} calls · {x.days} {x.days === 1 ? 'day' : 'days'}</small></span>
      </button>
    </li>
  )
}

export function WhoWorks({ h }: { h: Helpers }) {
  const [open, setOpen] = useState<string | null>(null)
  if (!h.jobs.length) return null
  return (
    <section className="fcard who-works">
      <div className="cardhead"><h2 className="serif">Who works on your farm</h2><span className="note">{h.days} days to {new Date(h.to + 'T12:00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short' })} · {h.wild_species} wild kinds heard</span></div>
      <div className="jobs">
        {h.jobs.map((j) => (
          <button key={j.job} className={`job ${open === j.job ? 'on' : ''}`} style={{ ['--jc' as string]: JOB_COLOUR[j.job] ?? 'var(--brand)' }}
            onClick={() => setOpen(open === j.job ? null : j.job)} aria-expanded={open === j.job}>
            <span className="job-n">{j.species}</span>
            <span className="job-l">{j.label}<small>{n0(j.calls)} calls</small></span>
            <span className="job-faces">{j.top.slice(0, 3).filter((x) => x.photo).map((x) => <SpeciesPic key={x.scientific} src={x.photo} />)}</span>
          </button>
        ))}
      </div>
      {open && (() => {
        const j = h.jobs.find((x) => x.job === open)!
        return (
          <div className="job-open">
            <p className="hint">{j.top[0]?.job_text}</p>
            <ul className="hfaces">{j.top.map((x) => <Face key={x.scientific} x={x} />)}</ul>
          </div>
        )
      })()}
    </section>
  )
}

export function PestPatrol({ h }: { h: Helpers }) {
  const p = h.pest_patrol
  if (p.share == null) return null
  const word = p.level === 'strong' ? 'Strong' : p.level === 'steady' ? 'Steady' : 'Low'
  return (
    <section className={`fcard pest-patrol lvl-${p.level}`}>
      <p className="eyebrow">Pest patrol · last {h.days} days</p>
      <div className="fb-main"><span className="fb-num">{Math.round(p.share * 100)}%</span>
        <span className="fb-lab">of bird calls come from birds that eat crop pests<br /><small>{p.species} kinds · {n0(p.calls)} of {n0(p.bird_calls)} bird calls</small></span></div>
      <p className="pp-word"><b>{word}.</b> {p.level === 'low' ? 'Fewer insect eaters than usual for a tree farm: sprays, or few insects about?' : 'Insect eaters are busy on the farm: they are its own pest control.'}</p>
    </section>
  )
}

export function Awake({ h }: { h: Helpers }) {
  const max = Math.max(1, ...h.hourly)
  const peak = h.hourly.indexOf(max)
  return (
    <section className="fcard awake">
      <div className="cardhead"><h2 className="serif">When they are awake</h2><span className="note">busiest about {hourWord(peak)}</span></div>
      <div className="aw-bars" role="img" aria-label="Calls by hour of day">
        {h.hourly.map((v, i) => <span key={i} className={i >= 19 || i < 6 ? 'night' : ''} style={{ height: `${Math.max(2, (100 * v) / max)}%` }} title={`${hourWord(i)}: ${n0(v)} calls`} />)}
      </div>
      <div className="aw-axis"><i>12 am</i><i>6 am</i><i>12 pm</i><i>6 pm</i><i>12 am</i></div>
    </section>
  )
}

export function Raiders({ h }: { h: Helpers }) {
  return (
    <section className="fcard crop-raiders">
      <div className="cardhead"><h2 className="serif">Crop raiders heard</h2><span className="note">last {h.days} days</span></div>
      {!h.raiders.length ? <p className="hint">No crop raiders heard in the last {h.days} days.</p> : (
        <ul className="cr-list">
          {h.raiders.map((r) => (
            <li key={r.label} className={r.recent ? 'recent' : ''}>
              <div className="cr-top"><b>{r.label}</b>{r.recent && <span className="chip">heard in the last day</span>}
                <span className="hint">{r.days_heard} of {h.days} days · last {day(r.last_day)}{r.peak_hour != null ? ` · ${r.night_share >= 0.5 ? 'mostly at night' : 'mostly by day'}, busiest about ${hourWord(r.peak_hour)}` : ''}</span></div>
              <div className="cr-text">{r.harm} <b>What helps:</b> {r.advice}</div>
            </li>
          ))}
        </ul>
      )}
      <p className="hint">From what the microphone heard; a few calls can be mistakes, so look for signs on the ground. Most wild animals are protected by law: use fences, nets and guarding, never poison.</p>
    </section>
  )
}

export function Visitors({ h }: { h: Helpers }) {
  return (
    <div className="frow two-col">
      <section className="fcard">
        <div className="cardhead"><h2 className="serif">Visitors from far away</h2><span className="note">{h.visitors.length} heard in the last {h.days} days</span></div>
        <ul className="hfaces">{h.visitors.slice(0, 8).map((x) => <li key={x.scientific} className="hf">
          <SpeciesPic src={x.photo} credit={x.photo_credit} />
          <span><b>{x.common}</b><small>first heard {x.first_heard ? day(x.first_heard) : '?'}{x.movement_text ? ` · ${x.movement_text.toLowerCase()}` : ''}</small></span></li>)}</ul>
      </section>
      <section className="fcard">
        <div className="cardhead"><h2 className="serif">New on your farm</h2><span className="note">first heard in the last 14 days</span></div>
        {!h.newcomers.length ? <p className="hint">Nobody new in the last two weeks.</p> :
          <ul className="hfaces">{h.newcomers.map((x) => <li key={x.scientific} className="hf">
            <SpeciesPic src={x.photo} credit={x.photo_credit} />
            <span><b>{x.common}</b><small>first heard {day(x.first_heard!)}</small></span></li>)}</ul>}
      </section>
    </div>
  )
}

export function MiniForest({ h }: { h: Helpers }) {
  const m = h.mini_forest
  if (!m.plants) return null
  const layers = Object.entries(m.layers).sort((a, b) => b[1] - a[1])
  const max = Math.max(1, ...layers.map(([, v]) => v))
  return (
    <section className="fcard mini-forest">
      <div className="cardhead"><h2 className="serif">Your mini forest</h2><span className="note">from the farm's own plantings</span></div>
      <div className="frow">
        <div><div className="fb-main"><span className="fb-num">{m.kinds}</span><span className="fb-lab">kinds of plant<br /><small>{m.plants} living plants</small></span></div></div>
        <div><div className="fb-main"><span className="fb-num">{m.native_pct ?? '–'}%</span><span className="fb-lab">native<br /><small>{m.native} plants of kinds that belong here</small></span></div></div>
      </div>
      {layers.length > 0 && <div className="mf-layers">{layers.map(([k, v]) => (
        <div key={k}><span>{k}</span><i><b style={{ width: `${(100 * v) / max}%` }} /></i><em>{v}</em></div>
      ))}</div>}
      <p className="hint">More layers (tall canopy, middle trees, shrubs, climbers, ground cover) and more native kinds bring more birds. Plan my farm suggests what to add.</p>
    </section>
  )
}
