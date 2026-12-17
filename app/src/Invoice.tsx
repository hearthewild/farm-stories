import { useState } from 'react'
import { SpeciesPic } from './SpeciesPic'
import type { Settings } from './farm'
import type { JobId, Period } from './types'
import type { CostKey, FarmCosts } from './types'
import { FARM_DEFAULTS, METHODS, POLL_CLASS, POLL_CROPS, cropIndex, inr, sprayBill, spraySaving, treePlanting, useCountUp, useFarmCosts, useFarmNumbers, type FarmNumbers, type MethodId, symbol, useMoney, useNumbersKnown, NUMBERS_LOST } from './lib/money'

/** Who the way of valuing comes from: said wherever the invoice is explained. */
export const CREDIT = 'Framework and reading list from Sneha Thapliyal, Associate Professor of Economics and Co-Director of the Commons Cell, National Law School of India University (NLSIU), Bengaluru.'

/** Nature's invoice (ported from Hear The Wild): each job wild animals do on the farm is a line on a bill that nature
 *  charges ₹0 for, next to what the same work would cost if paid for. Only work that can be honestly priced is priced,
 *  with the farmer's own numbers; the rest is listed as free and not counted. Planning uses the same numbers: what is
 *  worth keeping, and what a lost job would cost. */

type Kind = Period['species'][number]
interface Line { id: JobId; service: string; what: string; value: ((f: FarmNumbers) => [number, number] | null) | null; why: string; method?: MethodId }
const LINES: Line[] = [
  { id: 'insects', service: 'Pest control', what: 'caterpillars, beetles, grasshoppers', value: (f) => [spraySaving(f), spraySaving(f)], why: 'Sprays you can skip: the chemical plus the labour.', method: 'damage_avoided' },
  { id: 'hunters', service: 'Rat and snake control', what: 'rats, mice, lizards', value: (f) => [f.acres * f.rat, f.acres * f.rat], why: 'What you would spend on poison, traps and labour.', method: 'replacement_cost' },
  { id: 'nectar', service: 'Pollination', what: 'flowers on fruit and vegetables', value: (f) => {
    const [lo, hi] = POLL_CLASS[POLL_CROPS[f.crop]?.[1] ?? 'modest']; const t = f.acres * f.harvest; return hi > 0 ? [t * lo, t * hi] : null }, why: 'The part of your harvest that needs pollinators: bees, flies, moths and birds together (Klein et al. 2007).', method: 'production_function' },
  { id: 'fruit', service: 'Tree planting', what: 'seeds carried and dropped', value: (f) => (f.seedlings > 0 ? [treePlanting(f), treePlanting(f)] : null), why: 'The young trees that come up by themselves, at what it costs to raise and plant one in its first year (Hougner et al. 2006). Each also saves about the upkeep of a planted tree every later year, shown but not added.', method: 'replacement_cost' },
  { id: 'seeds', service: 'Weed-seed clearing', what: 'weed seeds on the ground', value: null, why: 'Less weeding. Not counted.' },
  { id: 'allround', service: 'All-round help', what: 'insects, seeds, fruit and scraps', value: null, why: 'A bit of every job above. Not counted, so nothing is priced twice.' },
  { id: 'wetland', service: 'Wetland hunting', what: 'frogs, fish and water insects', value: null, why: 'Keeps mosquito larvae and crabs in check around water. Not counted.' },
  { id: 'cleanup', service: 'Clean-up', what: 'carcasses and waste', value: null, why: 'Keeps disease down. When India lost its vultures, stray dogs and rabies increased (Markandya et al. 2008). Not counted.', method: 'replacement_cost' },
]

export type PricedLine = { id: string; service: string; what: string; why: string; method?: MethodId; members: Kind[]; here: boolean; calls: number; v: [number, number] | null }

/** Each job on the farm with what the same work would cost, from the farm's numbers: priced one by one and never added
 *  together, since the ways of counting overlap (Sneha Thapliyal's rule). The birds' watch over the land is
 *  priced as a naturalist's summer and winter surveys would be. */
/** Nothing to price with yet is "not counted", never "worth 0". */
const priced = (v: [number, number] | null) => (v && v[1] > 0 ? v : null)
export function pricedLines(p: Period, f: FarmNumbers): PricedLine[] {
  const wild = p.species
  const rows: PricedLine[] = LINES.map((l) => {
    const members = wild.filter((k) => k.job?.job === l.id).sort((a, b) => b.detections - a.detections || b.times - a.times)
    const here = members.length > 0
    return { id: l.id, service: l.service, what: l.what, why: l.why, method: l.method, members, here,
      calls: members.reduce((n, k) => n + k.detections, 0), v: priced(here && l.value ? l.value(f) : null) }
  })
  const birds = wild.filter((k) => (k.group ?? '').toLowerCase() === 'aves')
  rows.push({ id: 'watch', service: 'Watching over the land', what: 'a daily health check of the farm', members: birds.slice().sort((a, b) => b.detections - a.detections),
    here: birds.length > 0, calls: birds.reduce((n, k) => n + k.detections, 0), method: 'replacement_cost',
    v: birds.length > 0 && f.survey > 0 ? [f.survey, f.survey] : null,
    why: `Birds react fast to pesticides, pollution and lost habitat, so hearing them is a free health check of the land. A naturalist's summer and winter bird surveys cost about this a year (an environmental economist's estimate); the microphone listened on ${p.heard_days} ${p.heard_days === 1 ? 'day' : 'days'} this year.` })
  return rows
}
export const money = (v: [number, number]) => (v[1] > v[0] + 1 ? `${inr(v[0])} to ${inr(v[1])}` : inr(v[0]))

function Jar({ fill, coins, sym }: { fill: number; coins: boolean; sym: string }) {
  const h = 118 * Math.min(1, Math.max(.06, fill))
  return (
    <svg viewBox="0 0 150 190" className="jar" role="img" aria-label={`Money jar ${Math.round(fill * 100)}% full of the season's spray budget`}>
      <defs><clipPath id="jar-in"><path d="M32 52h86v18c10 8 14 20 14 34v46c0 12-8 18-18 18H36c-10 0-18-6-18-18v-46c0-14 4-26 14-34z" /></clipPath></defs>
      <g clipPath="url(#jar-in)">
        <rect x="10" y={172 - h} width="130" height={h + 4} fill="#f4c542" className="jar-fill" />
        {Array.from({ length: Math.round(h / 12) }, (_, i) => <ellipse key={i} cx={34 + ((i * 37) % 80)} cy={166 - i * 11} rx="14" ry="5" fill={i % 2 ? '#e0a82e' : '#f9d56e'} stroke="#b7791f" strokeWidth="1" />)}
      </g>
      <path d="M32 52h86v18c10 8 14 20 14 34v46c0 12-8 18-18 18H36c-10 0-18-6-18-18v-46c0-14 4-26 14-34z" fill="rgba(255,255,255,.35)" stroke="#6b7a70" strokeWidth="3" />
      <rect x="28" y="38" width="94" height="16" rx="6" fill="#8a6a46" /><rect x="28" y="38" width="94" height="6" rx="3" fill="#a98558" />
      <rect x="36" y="74" width="7" height="86" rx="3.5" fill="#fff" opacity=".35" />
      {coins && [0, 1, 2].map((i) => <g key={i} transform={`translate(${58 + i * 17} 22)`}><g className="jar-coin" style={{ animationDelay: `${i * 1.1}s` }}><circle r="10" fill="#f9d56e" stroke="#b7791f" strokeWidth="2" /><text textAnchor="middle" y="4" fontSize="11" fontWeight="700" fill="#8a5a00">{sym}</text></g></g>)}
    </svg>
  )
}

function Num({ label, k, f, set, step = 1, min = 0, hint }: { label: string; k: keyof FarmNumbers; f: FarmNumbers; set: (p: Partial<FarmNumbers>) => void; step?: number; min?: number; hint?: string }) {
  // what is being typed stays as typed ("", "0."): a 0 put back at once made it impossible to type 0.5
  const [typed, setTyped] = useState<string | null>(null)
  return (
    <label className="fnum"><span>{label}</span>
      <input type="number" min={min} step={step === 1 ? 'any' : step} value={typed ?? f[k]} onBlur={() => setTyped(null)}
        onChange={(e) => { setTyped(e.target.value); if (e.target.value !== '') set({ [k]: Math.max(min, +e.target.value || 0) }) }} />
      {hint && <small>{hint}</small>}
    </label>
  )
}

/** A money number Nature's invoice prices with: from the bills when there are any (read-only, with how many), else
 *  typed or the starter value, which the farmer can change until bills replace it. */
function Cost({ label, k, f, set, step, c, tag }: { label: string; k: CostKey; f: FarmNumbers; set: (p: Partial<FarmNumbers>) => void; step: number; c: FarmCosts | null; tag: string }) {
  const src = c?.costs[k]
  if (src?.from === 'books') return (
    <div className="fnum from-books"><span>{label}</span><b>{inr(src.value)}</b>
      <small><span className="tag how-measured">From {src.bills} bill{src.bills === 1 ? '' : 's'}</span> {src.how}</small></div>
  )
  return <Num label={label} k={k} f={f} set={set} step={step} hint={f[k] ? `${src?.from === 'typed' ? 'Your own figure' : 'A starter value'} until there are bills ${tag}.` : `Type your own, until there are bills ${tag}.`} />
}

/** A fact the farm's records give (the land, young trees come up by themselves): shown with where it came from. */
function Fact({ label, k, f, set, step, rec, hint }: { label: string; k: keyof FarmNumbers; f: FarmNumbers; set: (p: Partial<FarmNumbers>) => void; step?: number; rec?: { how: string }; hint?: string }) {
  if (rec) return (
    <div className="fnum from-books"><span>{label}</span><b>{f[k]}</b>
      <small><span className="tag how-measured">From the records</span> {rec.how}</small></div>
  )
  return <Num label={label} k={k} f={f} set={set} step={step} hint={hint} />
}

/** The farm's facts, and the money numbers Nature's invoice uses: worked out from Money and bills where it can. */
export function FarmFactsCard({ settings }: { settings: Settings }) {
  const [f, set] = useFarmNumbers(settings)
  const c = useFarmCosts(settings)
  const { sym, base } = useMoney(settings)
  const known = useNumbersKnown()
  if (known !== 'yes') return <section className="fcard fnums-card"><p className="hint">{known === 'no' ? NUMBERS_LOST : 'Reading your bills and records…'}</p></section>
  const fromBooks = c ? Object.values(c.costs).filter((x) => x.from === 'books').length : 0
  return (
    <section className="fcard fnums-card">
      <div className="cardhead"><h2 className="serif">Farm facts for Nature's invoice</h2>
        <span className="hint">{fromBooks} of 6 money numbers come from your bills of the last 12 months{c?.records ? `; ${['acres', 'seedlings', 'crop_name'].filter((k) => c.records?.[k as 'acres']).length} facts from the farm's own records` : ''}; in {base}, kept in the farm file</span></div>
      <div className="fn-cols">
        <div>
          <h3 className="fn-h">About the farm</h3>
          <div className="fnum-grid">
            <Fact label="Acres" k="acres" f={f} set={set} step={0.5} rec={c?.records?.acres} />
            <Num label="Sprays a season, on a farm like this" k="sprays" f={f} set={set}
              hint={c?.records?.sprays_done ? `Your own records: ${c.records.sprays_done.value} ${c.records.sprays_done.value === 1 ? 'spray' : 'sprays'} in the last 12 months. This is what a farm like yours would usually spray.` : undefined} />
            <label className="fnum"><span>Sprays wild helpers let you skip: <b>{f.skip}</b></span><input type="range" min={0} max={f.sprays} value={f.skip} onChange={(e) => set({ skip: +e.target.value })} /></label>
            {c?.records?.crop_name && cropIndex(c.records.crop_name.value) != null
              ? <div className="fnum from-books"><span>Main crop</span><b>{POLL_CROPS[f.crop]?.[0]}</b><small><span className="tag how-measured">From the records</span> {c.records.crop_name.how}</small></div>
              : <label className="fnum"><span>Main crop</span>
                  <select value={f.crop} onChange={(e) => set({ crop: +e.target.value })}>{POLL_CROPS.map(([n], i) => <option key={n} value={i}>{n}</option>)}</select></label>}
            <Num label="Worker-days per acre to pollinate by hand" k="handDays" f={f} set={set} hint="Ask anyone who has done it." />
            <Fact label="Young trees that come up by themselves, a year" k="seedlings" f={f} set={set} rec={c?.records?.seedlings}
              hint="A guess until you count them: add each one in My plants with “came up by itself” as where it came from, and this fills in." />
            <Num label={`A naturalist's summer and winter bird surveys, a year (${sym})`} k="survey" f={f} set={set} hint="What the birds' daily health check of the land would cost to pay for. Sneha Thapliyal's estimate; change it to a local quote." />
          </div>
          <h3 className="fn-h">From the books</h3>
          <div className="fnum-grid">
            <Cost label={`Chemical per acre, per spray (${sym})`} k="chem" f={f} set={set} step={50} c={c} tag="for sprays or pest control" />
            <Cost label={`Labour per acre, per spray (${sym})`} k="labour" f={f} set={set} step={50} c={c} tag="for labour marked 'spray'" />
            <Cost label={`Rat control per acre, a season (${sym})`} k="rat" f={f} set={set} step={50} c={c} tag="for traps, bait or rat control" />
            <Cost label={`Harvest value per acre, a season (${sym})`} k="harvest" f={f} set={set} step={1000} c={c} tag="for produce sold" />
            <Cost label={`A worker's wage for a day (${sym})`} k="wage" f={f} set={set} step={50} c={c} tag="for labour counted in days" />
            <Cost label={`Cost to raise and plant one sapling (${sym})`} k="sapling" f={f} set={set} step={10} c={c} tag="for saplings, with how many" />
          </div>
          <button type="button" className="ghost" onClick={() => set({ ...FARM_DEFAULTS })}>Reset typed values to starters</button>
        </div>
        <div className="fn-studies">
          <div className="eyebrow">What studies have measured</div>
          <ul className="hint">
            <li>Birds eating coffee-berry borers on Costa Rican farms were worth about US$75 to 310 (about ₹6,600 to 27,300) per hectare a year (Karp et al. 2013, Ecology Letters).</li>
            <li>Insect-eating bats save US farmers an estimated US$3.7 to 53 billion a year in pest control (Boyles et al. 2011, Science).</li>
            <li>Animal pollination was valued at about €153 billion (about ₹15 lakh crore) a year worldwide (Gallai et al. 2009, Ecological Economics).</li>
          </ul>
          <p className="hint" style={{ fontSize: '.875rem', margin: '6px 0 0' }}>Rupee figures are rough conversions (about ₹88 to the US dollar and ₹100 to the euro), not adjusted for inflation.</p>
          <p className="hint inv-credit" style={{ fontSize: '.875rem', margin: '6px 0 0' }}>{CREDIT}</p>
        </div>
      </div>
    </section>
  )
}

export function FarmInvoice({ p, year, settings }: { p: Period; year: number; settings: Settings }) {
  const [f] = useFarmNumbers(settings)
  const { shownIn } = useMoney(settings)
  const known = useNumbersKnown()
  const wild = p.species
  const rows = pricedLines(p, f)
  const pests = rows.find((r) => r.id === 'insects')
  const shown = useCountUp(pests?.v?.[0] ?? 0)
  const bill = sprayBill(f)
  const fill = bill ? spraySaving(f) / bill : 0
  const calls = p.calls ?? wild.reduce((n, k) => n + k.detections, 0)   // every kind's calls, threatened ones too
  if (known !== 'yes') return <section className="fcard invoice"><p className="hint">{known === 'no' ? NUMBERS_LOST : "Reading your farm's numbers…"}</p></section>
  return (
    <section className="fcard invoice">
      <div className="inv-year">
        <b>{year}</b>{year === new Date().getFullYear() ? ' so far' : ', the whole year'}: <b>{p.kinds ?? wild.length}</b> kinds of wild life recorded, <b>{calls.toLocaleString('en-IN')}</b> calls heard, on <b>{p.heard_days}</b> listening day{p.heard_days === 1 ? '' : 's'}{year === new Date().getFullYear() ? ' since 1 January' : ''}.
      </div>
      <div className="inv-top">
        <Jar fill={fill} coins={!!pests?.v} sym={symbol(shownIn)} />
        <div className="inv-total">
          <div className="eyebrow">{pests?.v ? 'Sprays the wild pest patrol saved you this season' : 'Pest control'}</div>
          <div className="inv-big">{pests?.v ? inr(shown) : <span className="faint">no insect-eaters recorded yet</span>}</div>
          {pests?.v && <div className="inv-sub">{f.skip} of {f.sprays} sprays a season skipped on {f.acres} acres: {Math.round(fill * 100)}% of a {inr(bill)} spray budget
            <span className="inv-bar"><span style={{ width: `${Math.round(fill * 100)}%` }} /></span></div>}
          <div className="eyebrow" style={{ marginTop: 12 }}>The rest of the work, each priced on its own</div>
          <ul className="inv-parts">
            {rows.filter((r) => r.v && r.id !== 'insects').map((r) => (
              <li key={r.id}><span>{r.service}</span><b>{money(r.v!)}</b>
                {r.method && <small className="method-line">{METHODS[r.method].label}</small>}
              </li>
            ))}
          </ul>
          <div className="inv-sub">Never added together: the ways of counting overlap, so a total would count some work twice. Pollination is the work of all pollinators together.</div>
        </div>
        <div className="inv-zero" aria-label="Nature charged nothing"><span>Nature charged</span><b>{inr(0)}</b><small>for all of it, every year</small></div>
      </div>
      <div className="inv-table" role="table" aria-label="Services nature provided">
        <div className="inv-row inv-head" role="row"><span>Service</span><span>Done by</span><span className="r">Calls in {year}</span><span className="r">Nature charged</span><span className="r">You would pay</span></div>
        {rows.map(({ id, service, what, why, method, members, here, v, calls: c }) => (
          <div key={id} className={`inv-row ${here ? '' : 'idle'}`} role="row">
            <span><b>{service}</b><small>{here ? what : 'Nobody recorded on this job yet.'}</small></span>
            <span className="inv-who">
              {members.slice(0, 5).map((m: Kind) => <span key={m.what} className="inv-av" title={m.what}><SpeciesPic src={m.photo} credit={m.photo_credit} /></span>)}
              {members.length > 5 && <span className="faint">+{members.length - 5}</span>}
              {members.length === 0 && <span className="faint">–</span>}
              {members.length > 0 && <small className="inv-cnt">{members.length} kinds</small>}
            </span>
            <span className="r">{c.toLocaleString('en-IN')}</span>
            <span className="r free">{inr(0)}</span>
            <span className="r">{v ? money(v) : <span className="faint">not counted</span>}</span>
            <small className="inv-why">{method && <span className="method-chip" title={METHODS[method].plain}>{METHODS[method].label}</span>} {why}</small>
          </div>
        ))}
      </div>
      <div className="living-tree">
        <p>A felled tree has a price at the timber yard. A living one has none, though it works for you every year:</p>
        <ul>
          <li>Its fallen leaves feed the soil, like free manure.</li>
          <li>It shades the ground, so the soil holds its moisture through the dry months.</li>
          <li>It is home to the birds and other wildlife that keep your pests down.</li>
        </ul>
        <p>Markets only see nature once it is dead. This is what the living kind can be worth to you.</p>
      </div>
    </section>
  )
}

const CROPS = ['Mango', 'Cashew', 'Coconut', 'Avocado', 'Jackfruit', 'Cucumber and gourds', 'Pumpkin', 'Coffee', 'Cardamom', 'Sapota']
const HELP = [
  ['Spray late, if at all', 'Bees forage from mid-morning; spraying in the evening, away from open flowers, spares most of them.'],
  ['Keep something in flower', 'Flowering hedges, margins and trees such as drumstick, coral tree and silk-cotton feed pollinators between crops.'],
  ['Give them water and homes', 'A shallow dish with stones, dead stems for solitary bees, and bee boxes for Indian honey bees.'],
]

export function Pollinators({ p, year }: { p: Period; year: number }) {
  const kinds = p.species.filter((k) => k.job?.job === 'nectar').sort((a, b) => b.detections - a.detections || b.times - a.times)
  return (
    <section className="fcard pollinators">
      <div className="cardhead"><h2 className="serif">Pollinators</h2><span className="hint">the flower workers</span></div>
      <div className="poll-top">
        <svg viewBox="0 0 120 110" className="poll-art" aria-hidden="true">
          <path d="M60 108 C60 86 58 70 62 52" stroke="#4d7c0f" strokeWidth="4" fill="none" />
          <path d="M61 82 c-12 -2 -20 -10 -22 -18 c10 0 18 6 22 18z" fill="#65a30d" />
          {[0, 60, 120, 180, 240, 300].map((r) => <ellipse key={r} cx="62" cy="40" rx="9" ry="18" transform={`rotate(${r} 62 40) translate(0 -14)`} fill="#f472b6" />)}
          <circle cx="62" cy="40" r="8" fill="#fbbf24" />
          <path d="M92 18 c-8 -2 -14 2 -16 8 l-10 4 10 0 c2 8 10 12 18 8 c6 -2 10 -8 8 -14z" fill="#7c3aed" /><path d="M96 22 l14 -6 -8 12z" fill="#4c1d95" /><circle cx="84" cy="24" r="1.6" fill="#fff" />
        </svg>
        <div>
          <div><span className="poll-n">{kinds.length}</span> <span className="hint">kinds of pollinator recorded in {year}: sunbirds, bees and butterflies the farm has seen or heard</span></div>
          <p className="hint">Bees, flies, moths, beetles and bats do most of the work on crops. A microphone can't hear most of them, so iNaturalist photos and journal notes count too.</p>
        </div>
      </div>
      {kinds.length > 0 ? (
        <div className="poll-kinds">{kinds.slice(0, 10).map((k) => <span key={k.what} className="poll-kind" title={k.job?.text}><SpeciesPic src={k.photo} credit={k.photo_credit} /><span>{k.what}</span></span>)}</div>
      ) : <p className="hint">No pollinators recorded in {year}. They come to flowering trees and hedges.</p>}
      <div className="eyebrow" style={{ margin: '14px 0 6px' }}>Crops that yield more with pollinators</div>
      <div className="poll-crops">{CROPS.map((c) => <span key={c} className="chip">{c}</span>)}</div>
      <div className="poll-help">{HELP.map(([t, b]) => <div key={t}><b>{t}</b><span className="hint">{b}</span></div>)}</div>
      <p className="credit">About three-quarters of the world's leading food crops do better with animal pollination (Klein et al. 2007, Proc. R. Soc. B).</p>
    </section>
  )
}

const YEARS = 10
const W = 640, H = 250, PADL = 52, PADB = 30, PADT = 14
export const STORIES = [
  { id: 'vulture', years: '1990s–2006', gainShort: 'Cheap painkiller for cattle', billShort: 'Vultures fell over 95%; carcasses rotted, rabies rose', tab: 'Vultures',
    price: 'About ₹6 lakh crore (US$69 billion) a year', more: 'Three Indian vulture species fell by more than 95%. With no clean-up crew, carcasses rotted, feral dogs multiplied and rabies rose. One study links the collapse to over 500,000 extra human deaths in five years.',
    src: 'Oaks et al. 2004, Nature; Frank and Sudarshan 2024, American Economic Review; Markandya et al. 2008, Ecological Economics' },
  { id: 'bees', years: '1980s–today', gainShort: 'Spraying killed the orchard pests', billShort: 'Bees died; people now pollinate by hand', tab: 'Pollinators',
    price: 'About 8 times the cost of bees', more: 'In Maoxian, Sichuan, farmers pollinate apple and pear blossoms by hand with feather brushes, flower by flower. Researchers found it about eight times dearer than using bees.',
    src: 'Partap and Ya 2012, Mountain Research and Development' },
  { id: 'rice', years: '1970s–1986', gainShort: 'Spray to protect new rice', billShort: 'Pest enemies died; planthoppers grew 100×', tab: 'Rice, Indonesia',
    price: 'Half the spray, 10% more rice', more: 'Spraying killed the spiders and wasps that kept the brown planthopper down, and Indonesia lost over a million tonnes of rice in 1977. After farmers were taught to leave natural enemies alone, pesticide use fell by about half while rice rose by about 10%.',
    src: 'Kenmore et al., FAO Intercountry IPM Programme; Pincus 1991' },
  { id: 'endosulfan', years: '1980s–2011', gainShort: 'Aerial spraying on cashew', billShort: 'Children born with deformities; banned in 2011', tab: 'Endosulfan, Kerala',
    price: '₹500 crore, for over 5,000 victims', more: 'Villages in Kasaragod reported children born with deformities. The Supreme Court banned the chemical across India in 2011 and later ordered Kerala to pay ₹500 crore to over 5,000 victims.',
    src: 'Down To Earth; Supreme Court of India orders of 13 May 2011 and 2017' },
]

export function LongTermBill({ settings }: { settings: Settings }) {
  const known = useNumbersKnown()
  const [f] = useFarmNumbers(settings)
  useMoney(settings)
  const [rise, setRise] = useState(10)
  const [fail, setFail] = useState(6)
  const [plant, setPlant] = useState(5000)
  const [tab, setTab] = useState(0)
  if (known !== 'yes') return <section className="fcard ltb"><h2 className="serif">Cheap now, costly later</h2><p className="hint">{known ? NUMBERS_LOST : "Reading your farm's numbers…"}</p></section>
  const spray = sprayBill(f)
  const handBill = f.acres * f.handDays * f.wage
  const sprayYear = (y: number) => spray * Math.pow(1 + rise / 100, y - 1) + (y >= fail ? handBill : 0)
  const birdYear = (y: number) => (spray - spray * f.skip / Math.max(1, f.sprays)) * Math.pow(1 + rise / 100 / 4, y - 1) + (y === 1 ? plant * f.acres : 0)
  const cum = (fn: (y: number) => number) => { let t = 0; return Array.from({ length: YEARS }, (_, i) => (t += fn(i + 1))) }
  const A = cum(sprayYear), B = cum(birdYear)
  const max = Math.max(A[YEARS - 1], B[YEARS - 1]) * 1.05 || 1
  const X = (y: number) => PADL + ((y - 1) / (YEARS - 1)) * (W - PADL - 12), Y = (v: number) => H - PADB - (v / max) * (H - PADB - PADT)
  const line = (s: number[]) => s.map((v, i) => `${i ? 'L' : 'M'}${X(i + 1).toFixed(1)} ${Y(v).toFixed(1)}`).join(' ')
  const cross = A.findIndex((a, i) => a > B[i])
  const gap = A[YEARS - 1] - B[YEARS - 1]
  const st = STORIES[tab]
  const arrow = <svg width="34" height="18" viewBox="0 0 34 18"><path d="M2 9h26M22 3l7 6-7 6" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
  return (
    <section className="fcard ltb">
      <div className="cardhead"><h2 className="serif">Cheap now, costly later</h2><span className="hint">an illustration, not a forecast</span></div>
      <p className="hint" style={{ margin: '0 0 12px', maxWidth: 760 }}>Killing every bug looks cheaper in the first years. Then pests come back harder, and the birds and bees that worked for free are gone. Move the sliders and see where the two roads cross for your farm.</p>
      <div className="ltb-grid">
        <div>
          <svg viewBox={`0 0 ${W} ${H}`} className="ltb-chart" role="img" aria-label={`Total cost over ${YEARS} years: spraying alone ${inr(A[YEARS - 1])}, protecting birds ${inr(B[YEARS - 1])}.`}>
            {[0, .25, .5, .75, 1].map((t) => <g key={t}><line x1={PADL} x2={W - 12} y1={Y(max * t)} y2={Y(max * t)} stroke="var(--line)" /><text x={PADL - 8} y={Y(max * t) + 4} textAnchor="end" fontSize="11" fill="var(--faint)">{t ? inr(max * t) : '0'}</text></g>)}
            {Array.from({ length: YEARS }, (_, i) => <text key={i} x={X(i + 1)} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--faint)">{i + 1}</text>)}
            {fail <= YEARS && <g><line x1={X(fail)} x2={X(fail)} y1={PADT} y2={H - PADB} stroke="#c2410c" strokeDasharray="4 4" /><text x={X(fail) + 6} y={PADT + 12} fontSize="11" fill="#c2410c" fontWeight="700">pollinators gone: hand labour starts</text></g>}
            {cross > 0 && <g><circle cx={X(cross + 1)} cy={Y(A[cross])} r="7" fill="#fff" stroke="#c2410c" strokeWidth="3" /><text x={X(cross + 1) + 4} y={Y(A[cross]) + 34} fontSize="12" fontWeight="700" fill="#c2410c">year {cross + 1}: spraying costs more in total</text></g>}
            <path className="ltb-line" d={line(A)} fill="none" stroke="#c2410c" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
            <path className="ltb-line" d={line(B)} fill="none" stroke="#1f6f4a" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
            <text x={X(YEARS) - 4} y={Y(A[YEARS - 1]) - 10} textAnchor="end" fontSize="12" fontWeight="700" fill="#c2410c">Spray everything</text>
            <text x={X(YEARS) - 4} y={Y(B[YEARS - 1]) + 28} textAnchor="end" fontSize="12" fontWeight="700" fill="#1f6f4a">Protect birds and trees</text>
          </svg>
          <div className="hint" style={{ fontSize: '.8438rem', textAlign: 'center' }}>Total spent, from year 1 to year {YEARS}, on {f.acres} acres</div>
        </div>
        <div className="ltb-ctl">
          <div className="ltb-gap">{gap > 0 ? <><b>{inr(gap)}</b> more over {YEARS} years if you only spray</> : <>Over {YEARS} years the two roads cost about the same</>}</div>
          <label>Spray budget grows each year: <b>{rise}%</b><input type="range" min={0} max={20} value={rise} onChange={(e) => setRise(+e.target.value)} /><small>Pests grow resistant and rebound when their hunters are gone.</small></label>
          <label>Pollinators give out in year: <b>{fail > YEARS ? 'never' : fail}</b><input type="range" min={2} max={YEARS + 1} value={fail} onChange={(e) => setFail(+e.target.value)} /><small>Then {f.handDays} worker-days per acre at {inr(f.wage)} a day to pollinate by hand ({inr(handBill)} a year).</small></label>
          <label>Planting trees and hedges for wildlife, per acre: <b>{inr(plant)}</b><input type="range" min={0} max={20000} step={500} value={plant} onChange={(e) => setPlant(+e.target.value)} /><small>One time, in year 1.</small></label>
        </div>
      </div>
      <div className="eyebrow" style={{ margin: '18px 0 8px' }}>It has happened before</div>
      <div className="seg" role="tablist">{STORIES.map((s, i) => <button key={s.id} role="tab" aria-selected={i === tab} className={i === tab ? 'on' : ''} onClick={() => setTab(i)}>{s.tab}</button>)}</div>
      <div className="ltb-strip" key={st.id}>
        <div className="ltb-panel win"><span className="eyebrow">The quick win</span><b>{st.gainShort}</b></div>
        <div className="ltb-arrow" aria-hidden="true">{arrow}<small>{st.years}</small></div>
        <div className="ltb-panel bill"><span className="eyebrow">The bill that followed</span><b>{st.billShort}</b></div>
        <div className="ltb-arrow" aria-hidden="true">{arrow}</div>
        <div className="ltb-panel cost"><span className="eyebrow">What it cost people</span><b className="ltb-big">{st.price}</b></div>
      </div>
      <p className="hint" style={{ maxWidth: 820 }}>{st.more}</p>
      <p className="credit">{st.src}. The numbers on the chart are your own starting guesses, not measured results.</p>
    </section>
  )
}

