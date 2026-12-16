// Three phones and a computer working on one farm for a long while: entries, changes, removals, undo and redo, phone
// clocks that are wrong and jump, requests and answers that get lost. Now and then, and at the end, every record and
// every total must be the same on all of them, and nothing made may be gone. Not part of `npm test` (it takes minutes).
//   farmstories new --name Sim --timezone Asia/Kolkata /tmp/sim.gpkg
//   farmstories serve /tmp/sim.gpkg --port 8811 --host 127.0.0.1
//   cd mobile && node tests/many-phones.mjs 1 240 8811 /tmp/sim.gpkg      (seed, rounds, port, farm)
// Only on a farm made for it. For power cuts, stop the engine with kill -9 and start it again while this runs.
import { DatabaseSync } from 'node:sqlite'
const R = new URL('../', import.meta.url).href
const { exchange, watch, unsentRows } = await import(R + 'src/farm/both.ts')
const { createFarm } = await import(R + 'src/farm/store.ts')
const rec = await import(R + 'src/farm/records.ts'), pl = await import(R + 'src/farm/plants.ts'), tot = await import(R + 'src/farm/totals.ts')
const { nodeDb } = await import(R + 'tests/nodedb.ts')
const [seed, rounds, port, farm] = [Number(process.argv[2]), Number(process.argv[3]), process.argv[4], process.argv[5]]
let s = seed * 7919 + 1; const rnd = () => (s = (s * 1103515245 + 12345) % 2147483648) / 2147483648
const pick = (a) => a[Math.floor(rnd() * a.length)], chance = (p) => rnd() < p, n = (a, b) => a + Math.floor(rnd() * (b - a + 1))
const Real = Date; let off = 0
globalThis.Date = class extends Real { constructor(...a) { a.length ? super(...a) : super(Real.now() + off) } static now() { return Real.now() + off } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const http0 = async (m, p, b, dev = 'desktop-sim', kind = 'computer') => {
  const r = await fetch(`http://127.0.0.1:${port}${p}`, { method: m, headers: { 'X-Farm-Code': code, 'X-Device': dev, 'X-Device-Kind': kind, ...(b ? { 'Content-Type': 'application/json' } : {}) }, body: b ? JSON.stringify(b) : undefined })
  const t = await r.text(); return { s: r.status, b: t ? JSON.parse(t) : null, date: r.headers.get('date') } }
let dead = 0
const http = async (m, p, b, dev, kind = 'computer') => { for (let k = 0; ; k++) { try { return await http0(m, p, b, dev, kind) } catch (e) { if (!/fetch failed|terminated|other side|JSON/.test(e.message)) throw e; dead++
  await sleep(250); if (m !== 'GET' && kind === 'phone') throw new Error('lost power'); if (m !== 'GET') return null; if (k > 200) throw e } } }
const G = () => new DatabaseSync(farm)
let g = G(); const code = g.prepare("select value from farm_meta where key='sync_code'").get().value; g.close()
const log = []; const say = (x) => log.push(x)
const day = () => `2026-${String(n(1, 12)).padStart(2, '0')}-${String(n(1, 28)).padStart(2, '0')}`
class Phone { constructor(i, o) { this.i = i; this.o = o; this.k = new Map(); this.db = nodeDb(); this.dev = 'phone-sim-' + i; this.me(() => createFarm(this.db, { name: 'Sim', device: this.dev, timezone: 'Asia/Kolkata' })) ; watch(this.db) }
  me(f) { off = this.o; try { return f() } finally { off = 0 } }
  async sync(cut = 0) { // cut: answers lost with this chance
    const call = async (m, p, b) => { const o = off; off = 0; if (chance(cut / 2)) throw new Error('lost before'); const r = await http(m, p, b, this.dev, 'phone'); off = o; if (r.s !== 200) throw new Error(p + ' ' + r.s + JSON.stringify(r.b)); if (chance(cut / 2)) throw new Error('lost after'); return r.b }
    const h = await http('GET', '/sync/hello'); const ahead = Real.now() + this.o - (Real.parse(h.date) + 500)
    off = this.o
    try { await exchange(this.db, { get: (k) => this.k.get(k) ?? null, set: (k, v) => this.k.set(k, v) }, { pull: (x) => call('GET', '/phone/farm?since=' + encodeURIComponent(x)), push: (b) => call('POST', '/phone/farm', b) }, ahead); return true }
    catch (e) { if (!/^lost/.test(e.message)) throw e; return false } finally { off = 0 } }
}
const ids = (db, t) => db.all(`select uid from ${t} where deleted_at is null`).map((r) => r.uid)
const made = []
function phoneOp(p) { p.me(() => { const db = p.db, op = n(0, 13)
  try {
    if (op <= 2) { const u = rec.addExpense(db, { day: day(), amount: n(1, 99999) / 10, category: pick(rec.EXPENSE_CATEGORIES), kind: pick(['expense', 'expense', 'sale']), what: 'p' + p.i, currency: chance(0.1) ? 'USD' : undefined }); made.push(['expenses', u]) }
    else if (op <= 4) { const w = ids(db, 'workers'); const r = rec.add(db, 'work_days', { day: day(), days: pick([0.5, 1, 2]), wage: n(100, 900), task: 'weeding', paid: chance(0.6), ...(w.length ? { worker_uid: pick(w) } : { person: 'Ravi' }) }, p.dev); made.push(['work_days', r.uid]) }
    else if (op === 5) { const r = rec.add(db, 'workers', { name: 'W' + n(1, 9999), day_wage: n(300, 900) }, p.dev); made.push(['workers', r.uid]) }
    else if (op === 6) { const r = rec.add(db, 'harvest_lots', { day: day(), crop: pick(['Pepper', 'Coffee', 'Banana']), weight_kg: n(1, 500) / 10 }, p.dev); made.push(['harvest_lots', r.uid]) }
    else if (op === 7) { const w = ids(db, 'work_days'); if (w.length) rec.update(db, 'work_days', pick(w), { wage: n(100, 900), paid: chance(0.5) }) }
    else if (op === 8) { const w = ids(db, 'workers'); if (w.length) rec.update(db, 'workers', pick(w), { day_wage: n(300, 900) }) }
    else if (op === 9) { const k = pick(['work_days', 'harvest_lots']); const w = ids(db, k); if (w.length) { const u = pick(w); rec.remove(db, k, u) } }
    else if (op === 10) { const w = db.all("select uid from expenses where deleted_at is null and coalesce(attrs,'') not like '%work_uid%'"); if (w.length) { const u = pick(w).uid; chance(0.5) ? rec.removeExpense(db, u) : rec.updateExpense(db, u, { amount: n(1, 5000) }) } }
    else if (op === 11) { const k = pl.kindFor(db, pick(['Mango', 'Pepper', 'Teak', 'Banana']), 'tree', p.dev); const u = pl.addPlant(db, { kind: k, count: n(1, 200), day: day(), at: chance(0.5) ? [75.8 + rnd() / 100, 12.9 + rnd() / 100] : null, note: chance(0.3) ? 'n' : null }, p.dev); made.push(['plantings', u]) }
    else if (op === 12) { const w = pl.plants(db).filter((x) => x.status === 'alive'); if (w.length) pl.gone(db, pick(w).uid, day(), 'dry', chance(0.5), p.dev) }
    else { const w = ids(db, 'plantings'); if (w.length) pl.addNote(db, pick(w), 'note ' + n(1, 99), day(), p.dev) }
  } catch (e) { if (!/no longer|removed/.test(e.message)) throw e }
}) }
async function pcOp() { const op = n(0, 8); g = G(); const L = (t, x = '') => g.prepare(`select uid from ${t} where deleted_at is null ${x}`).all().map((r) => r.uid); let r
  const W = L('workers'), D = L('work_days'), H = L('harvest_lots'), E = L('expenses', "and coalesce(attrs,'') not like '%work_uid%'"); g.close()
  if (op <= 1) r = await http('POST', '/expenses', { day: day(), amount: n(1, 9999), category: 'Other', what: 'pc', kind: 'expense' })
  else if (op === 2 && W.length) r = await http('POST', '/book/work_days', { day: day(), days: 1, wage: n(100, 900), worker_uid: pick(W), task: 'pruning', paid: chance(0.5) })
  else if (op === 3 && D.length) r = await http('PUT', '/book/work_days/' + pick(D), { wage: n(100, 900), paid: chance(0.5) })
  else if (op === 4 && H.length) r = await http('DELETE', '/book/harvest_lots/' + pick(H))
  else if (op === 5 && E.length) r = await http('PUT', '/expenses/' + pick(E), { amount: n(1, 9999) })
  else if (op === 6 && E.length) r = await http('DELETE', '/expenses/' + pick(E))
  else if (op === 7) r = await http('POST', '/changes/undo', {})
  else if (op === 8) r = await http('POST', '/changes/redo', {})
  if (r) { st[op + ':' + r.s] = (st[op + ':' + r.s] ?? 0) + 1; if (r.s >= 500) throw new Error('pc ' + op + JSON.stringify(r)) } }
const st = {}
const T = ['workers', 'work_days', 'harvest_lots', 'expenses', 'species', 'spots', 'plantings', 'areas', 'lines']
let bad = 0; const fail = (...x) => { if (bad++ < 12) console.log('FAIL seed', seed, ...x) }
const norm = (v) => v instanceof Uint8Array ? Buffer.from(v).toString('hex').slice(-32) : typeof v === 'number' ? Math.round(v * 1e6) / 1e6 : typeof v === 'string' && v.startsWith('{') ? JSON.stringify(Object.entries(JSON.parse(v)).sort()) : v ?? null
async function settle(tag) { for (let k = 0; k < 2; k++) { await sleep(1100); for (const p of ps) { while (!await p.sync(0)); } } await sleep(1100); for (const p of ps) await p.sync(0)
  g = G()
  for (const t of T) { const pc = new Map(g.prepare(`select * from ${t}`).all().map((r) => [r.uid, r]))
    for (const p of ps) { const ph = new Map(p.db.all(`select * from ${t}`).map((r) => [r.uid, r])); if (tag === 'x') continue
      for (const [u, r] of pc) { const q = ph.get(u); if (!q) { if (!r.deleted_at) fail(tag, t, 'phone', p.i, 'lacks', u.slice(0, 8)); continue }
        for (const c of Object.keys(q)) if (c !== 'fid' && c in r && norm(r[c]) !== norm(q[c])) { fail(tag, t, u.slice(0, 8), 'phone', p.i, c, 'pc', String(norm(r[c])).slice(0, 80), 'ph', String(norm(q[c])).slice(0, 80), r.updated_at, q.updated_at); break } }
      for (const u of ph.keys()) if (!pc.has(u)) fail(tag, t, 'pc lacks', u.slice(0, 8), 'of phone', p.i) } }
  for (const [t, u] of made) if (!g.prepare(`select 1 from ${t} where uid=?`).get(u)) fail(tag, 'made entry lost', t, u)
  g.close()
  const ex = (await http('GET', '/expenses')).b, la = (await http('GET', '/work/labour')).b, ha = (await http('GET', '/work/harvests')).b
  for (const p of ps) { const x = tot.simpleTotals(p.db); if (unsentRows(p.db)) fail('unsent', unsentRows(p.db)); const c = { lines: ex.lines.length, days: la.days?.length ?? la.days }; globalThis.last = { x, ex, la, ha }
    const cmp = (k, a, b) => { if (Math.abs(a - b) > 0.011) fail(tag, 'total', k, 'phone', p.i, a, 'pc', b) }
    const T2 = ex.totals ?? ex
    cmp('spent', x.money.spent, T2.spent ?? T2.expense); cmp('sold', x.money.sold, T2.sold ?? T2.sale); cmp('lines', x.money.lines, ex.lines.length)
    cmp('pay', x.work.pay, la.totals.register); cmp('unpaid', x.work.unpaid, la.totals.unpaid); cmp('kg', x.harvest.kg, ha.total_kg) } }
const ps = [new Phone(1, 0), new Phone(2, -47 * 60000), new Phone(3, 3 * 3600000)]
for (const p of ps) await p.sync(0)
if (process.env.SHOW) { await settle('0'); const { ex, la, ha } = last; console.log(Object.keys(ex), Object.keys(la), Object.keys(ha), ex.totals, la.totals, ha.totals) }
for (let i = 1; i <= rounds; i++) { for (let k = n(1, 5); k--;) chance(0.6) ? phoneOp(pick(ps)) : await pcOp(); if (chance(0.15)) { const p = pick(ps); p.o += pick([-3600000, 600000, 86400000, -600000]) } if (chance(0.5)) { await sleep(1050); await pick(ps).sync(0.35) } if (i % 30 === 0) await settle('r' + i) }
await settle('end'); console.log('cut off', dead); console.log('seed', seed, 'done, made', made.length, 'failures', bad, JSON.stringify(st))
