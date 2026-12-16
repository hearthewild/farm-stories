// The phone's farm and the computer's when their clocks differ, when the computer came back from a backup, and when the
// farm is big: nothing is lost, nothing goes round and round. Time is made up. Run: node --test tests/
import { test, mock } from 'node:test'
import assert from 'node:assert/strict'
import { createFarm, type FarmDb } from '../src/farm/store.ts'
import { add, addExpense, removeExpense, update } from '../src/farm/records.ts'
import { exchange, unsentRows, watch, type Batch } from '../src/farm/both.ts'
import { nodeDb } from './nodedb.ts'
import { Hub } from './hub.ts'

const MIN = 60000, DAY = 1440 * MIN
const T0 = Date.parse('2026-03-10T10:00:00Z')
mock.timers.enable({ apis: ['Date'], now: T0 })
let real = T0
const setTime = (min: number, off = 0) => { real = T0 + min * MIN; mock.timers.setTime(real + off) }

class Phone {
  db: FarmDb = nodeDb()
  off: number
  kept = new Map<string, string>()
  sent: Batch[] = []
  got = 0
  cut = Infinity
  constructor(off: number, app: 'new' | 'updated' = 'new') {
    this.off = off
    this.at(() => createFarm(this.db, { name: 'Test', device: 'phone', timezone: 'UTC' }))
    if (app === 'new') watch(this.db)
  }
  /** Something done on this phone, by its own clock. */
  at<T>(f: () => T): T { mock.timers.setTime(real + this.off); try { return f() } finally { mock.timers.setTime(real) } }
  async sync(hub: Hub): Promise<void> {
    this.sent = []; this.got = 0
    const by = async <T,>(f: () => Promise<T>) => { mock.timers.setTime(real); try { return await f() } finally { mock.timers.setTime(real + this.off) } }
    mock.timers.setTime(real + this.off)
    try {
      await exchange(this.db, { get: (k) => this.kept.get(k) ?? null, set: (k, v) => { this.kept.set(k, v) } }, {
        push: (b) => by(async () => { if (this.sent.length >= this.cut) throw new Error('no signal'); await hub.push(JSON.parse(JSON.stringify(b))); this.sent.push(b) }),
        pull: (s) => by(async () => { const r = await hub.pull(s); this.got = Object.values(r.tables).reduce((n, t) => n + t.rows.length, 0); return r }),
      }, this.off)
    } finally { mock.timers.setTime(real) }
  }
  rows() { return this.sent.reduce((n, b) => n + Object.values(b.tables).reduce((m, t) => m + t.rows.length, 0), 0) }
}
const money = (db: FarmDb) => db.all<{ what: string }>('SELECT what FROM expenses WHERE deleted_at IS NULL ORDER BY what').map((r) => r.what)
const spend = (db: FarmDb, what: string) => addExpense(db, { day: '2026-03-10', amount: 100, what })

for (const old of [false, true]) for (const [name, off] of [['right', 0], ['5 minutes slow', -5 * MIN], ['5 minutes fast', 5 * MIN], ['a day ahead', DAY], ['a day behind', -DAY]] as const) {
  test(`${old ? 'an older' : 'a new'} engine, a phone whose clock is ${name}`, async () => {
    const hub = new Hub(old), p = new Phone(off), q = new Phone(0)
    setTime(0)
    const a = spend(hub.db, 'computer 0')
    const twice = spend(hub.db, 'entered twice')
    await p.sync(hub); await q.sync(hub)
    setTime(3)
    p.at(() => spend(p.db, 'phone 3')); await p.sync(hub)
    setTime(4)
    spend(hub.db, 'computer 4')
    p.at(() => removeExpense(p.db, twice))          // removed on the phone, seconds after the computer's stamp
    await p.sync(hub); await q.sync(hub)
    setTime(6)
    q.at(() => spend(q.db, 'other phone 6'))        // away: sent much later
    setTime(8)
    removeExpense(hub.db, a)                         // removed on the computer
    const w = p.at(() => add(p.db, 'workers', { name: 'Person one' }).uid)
    await p.sync(hub)
    setTime(9)
    update(hub.db, 'workers', w, { name: 'Person one, put right' })
    await p.sync(hub)
    setTime(30)
    spend(hub.db, 'computer 30')
    await q.sync(hub); await p.sync(hub); await q.sync(hub)
    const all = ['computer 30', 'computer 4', 'other phone 6', 'phone 3']
    for (const [who, db] of [['computer', hub.db], ['phone', p.db], ['other phone', q.db]] as const) {
      assert.deepEqual(money(db), all, who)
      assert.equal(db.get<{ name: string }>('SELECT name FROM workers')?.name, 'Person one, put right', who)
    }
    setTime(40); await p.sync(hub); await q.sync(hub)
    for (let i = 41; i < 44; i++) {                  // quiet: nothing is sent, and no more than the last second comes
      setTime(i); await p.sync(hub); await q.sync(hub)
      assert.equal(p.rows() + q.rows(), 0)
      assert.ok(p.got <= 2 && q.got <= 2, `${p.got} and ${q.got} rows came again`)
    }
  })
}

test('the newer change of one record wins by true time, whichever phone’s clock is wrong', async () => {
  for (const old of [false, true]) {
    const hub = new Hub(old), slow = new Phone(-5 * MIN), fast = new Phone(DAY)
    setTime(0)
    const w = add(hub.db, 'workers', { name: 'first' }).uid
    await slow.sync(hub); await fast.sync(hub)
    const name = (db: FarmDb) => db.get<{ name: string }>('SELECT name FROM workers WHERE uid = ?', [w])?.name
    setTime(1); fast.at(() => update(fast.db, 'workers', w, { name: 'fast, at 1' }))
    setTime(2); slow.at(() => update(slow.db, 'workers', w, { name: 'slow, at 2' }))
    setTime(3); await slow.sync(hub); await fast.sync(hub); await slow.sync(hub); await fast.sync(hub)
    assert.deepEqual([name(hub.db), name(slow.db), name(fast.db)], Array(3).fill('slow, at 2'))
    setTime(4); update(hub.db, 'workers', w, { name: 'computer, at 4' })
    setTime(5); fast.at(() => update(fast.db, 'workers', w, { name: 'fast, at 5' }))
    await fast.sync(hub); await slow.sync(hub); await fast.sync(hub)
    assert.deepEqual([name(hub.db), name(slow.db), name(fast.db)], Array(3).fill('fast, at 5'))
  }
})

test('changed here while it was being sent: the later words still go', async () => {
  const hub = new Hub(), p = new Phone(-5 * MIN)
  setTime(0); const w = p.at(() => add(p.db, 'workers', { name: 'one' }).uid)
  const push = hub.push.bind(hub)
  hub.push = async (b) => { await push(b); hub.push = push; p.at(() => update(p.db, 'workers', w, { name: 'two' })) }
  await p.sync(hub)
  assert.equal(hub.db.get<{ name: string }>('SELECT name FROM workers')?.name, 'two')
  assert.equal(p.db.get<{ name: string }>('SELECT name FROM workers')?.name, 'two')
})

test('the first sync after the app is updated brings back what the clocks had lost, once', async () => {
  for (const old of [false, true]) {
    const hub = new Hub(old), p = new Phone(-5 * MIN, 'updated')
    setTime(0); spend(hub.db, 'computer'); p.at(() => spend(p.db, 'lost on the way'))
    p.kept.set('farm_plants', '2'); p.kept.set('farm_pushed', '2026-03-10T10:00:00Z'); p.kept.set('farm_pulled', '2026-03-11T10:00:00Z')
    setTime(5); await p.sync(hub)
    assert.deepEqual(money(hub.db), ['computer', 'lost on the way'])
    assert.deepEqual(money(p.db), ['computer', 'lost on the way'])
    setTime(6); await p.sync(hub)
    assert.equal(p.rows(), 0)
  }
})

test('a computer restored from a backup gets back what the phone still has', async () => {
  const hub = new Hub(), p = new Phone(0)
  setTime(0); spend(hub.db, 'before'); await p.sync(hub)
  const back = new Hub(false, nodeDb(), 'copy-1')
  await back.push(await hub.pull(''))                // as the backup had it
  for (const i of [60, 120, 180]) { setTime(i); p.at(() => spend(p.db, `after ${i}`)); await p.sync(hub) }
  setTime(DAY / MIN); await p.sync(back)
  assert.deepEqual(money(back.db), ['after 120', 'after 180', 'after 60', 'before'])
  assert.deepEqual(money(p.db), money(back.db))
  setTime(DAY / MIN + 5); await p.sync(back)
  assert.equal(p.rows(), 0)                          // only once
  back.old = true; setTime(DAY / MIN + 6); await p.sync(back)
  assert.equal(p.rows(), 0)                          // a computer that does not say is the same one as before
})

test('a big farm goes in pieces, carries on after a lost signal, and is not sent back', async () => {
  const hub = new Hub(true), p = new Phone(0)
  setTime(0)
  const many = (db: FarmDb, n: number, tag: string) => db.tx(() => {
    for (let i = 0; i < n; i++) db.run(`INSERT INTO plantings (uid, created_at, updated_at, label, notes, count, status) VALUES (?, ?, ?, 'Coffee', ?, 1, 'alive')`,
      [`${tag}-${i}`, '2026-03-10T10:00:00Z', '2026-03-10T10:00:00Z', 'ಕಾಫಿ '.repeat(150)])
  })
  many(p.db, 4000, 'mine')                          // one table, about 10 MB
  p.cut = 2
  await assert.rejects(p.sync(hub), /no signal/)
  const there = () => hub.db.get<{ n: number }>('SELECT COUNT(*) AS n FROM plantings')!.n
  const before = there()
  assert.ok(before > 0 && before < 4000)
  p.cut = Infinity
  setTime(1); await p.sync(hub)
  assert.equal(there(), 4000)
  assert.equal(p.rows(), 4000 - before)             // only what had not gone
  assert.ok(Math.max(...p.sent.map((b) => Buffer.byteLength(JSON.stringify(b)))) < 4 * 1024 * 1024)
  many(hub.db, 1500, 'theirs')
  const q = new Phone(0)
  setTime(2); await q.sync(hub); setTime(3); await q.sync(hub)
  assert.equal(q.db.get<{ n: number }>('SELECT COUNT(*) AS n FROM plantings')!.n, 5500)
  assert.equal(q.rows(), 0)
})

test('an entry counts as waiting until the computer has it; one too big for any computer is not tried for ever', async () => {
  setTime(0)
  const hub = new Hub(), p = new Phone(0)
  await p.sync(hub)
  assert.equal(unsentRows(p.db), 0)
  const uid = spend(p.db, 'diesel')
  assert.equal(unsentRows(p.db), 1)
  setTime(1); await p.sync(hub)
  assert.equal(unsentRows(p.db), 0)
  p.db.run('UPDATE expenses SET notes = ?, updated_at = ? WHERE uid = ?', ['x'.repeat(1_600_000), '2026-03-10T10:01:30Z', uid])
  assert.equal(unsentRows(p.db), 1)
  setTime(2); await p.sync(hub)
  assert.equal(unsentRows(p.db), 0)
  p.db.run('UPDATE expenses SET notes = ?, updated_at = ? WHERE uid = ?', ['short', '2026-03-10T10:02:30Z', uid])
  setTime(3); await p.sync(hub)
  assert.equal(hub.db.get<{ notes: string }>('SELECT notes FROM expenses WHERE uid = ?', [uid])?.notes, 'short')
})

test('changed twice on the computer within one second, with a sync between: the phone ends with the last words', async () => {
  setTime(0)
  const hub = new Hub(), p = new Phone(0)
  const uid = spend(hub.db, 'first')
  await p.sync(hub)
  hub.db.run('UPDATE expenses SET what = ? WHERE uid = ?', ['second', uid])   // the same stamp
  await p.sync(hub)
  assert.deepEqual(money(p.db), ['second'])
})
