// Lite with a farm of its own, and a computer with another: the diary waits for the owner's choice like the rest (17 Dec).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { Farm, phoneDb as d, sync } from './phone.ts'

const { startFarm, farmDb } = await import('../src/farm/phone.ts')
const { addExpense } = await import('../src/farm/records.ts')
const { addMine, chooseAgain, keepApart } = await import('../src/simple/farmChoice.ts')
d.setSetting('mode', 'simple')
startFarm('Hilltop'); addExpense(farmDb(), { day: '2026-12-14', amount: 600, what: 'Weeding' })
d.setSetting('laptop_address', 'http://farm:8787'); d.setSetting('pairing_code', 'CODE')
const write = (text: string) => d.writeDiary({ at: '2026-12-16T08:00:00', text, starred: false, photos: [] })
const pc = new Farm('Sunbird Hollow', 'a1')
const said = (f: Farm) => [...f.diary.values()].map((e) => e.text)
const asked = () => d.getSetting('farm_shared')

test('nothing of the diary goes before the owner chooses, or when kept apart', async () => {
  write('mine alone')
  await sync(pc)
  assert.equal(asked(), 'ask')
  assert.deepEqual(said(pc), [])
  assert.equal(d.diaryPending(), 0)
  keepApart(); await sync(pc)
  assert.equal(asked(), 'apart')
  assert.deepEqual(said(pc), [])
})
test('one farm from now on: the diary goes too', async () => {
  chooseAgain(); await sync(pc); addMine(); await sync(pc)
  assert.equal(asked(), 'yes')
  assert.deepEqual(said(pc), ['mine alone'])
})
test('a farm of the same name on another computer is asked about', async () => {
  const twin = new Farm('Sunbird Hollow', 'b2')
  await sync(twin)
  assert.equal(asked(), 'ask')
  assert.deepEqual(said(twin), [])
  assert.equal(d.unsentDiary().length, 0)
  addMine(); await sync(twin)
  assert.equal(asked(), 'yes')
  assert.deepEqual(said(twin), ['mine alone'])
})
test('a computer that shares no farm with this phone still takes its diary', async () => {
  const boss = new Farm('Riverbend', 'c3'); boss.shares = false
  write('from a worker')
  await sync(boss)
  assert.equal(asked(), 'worker')
  assert.deepEqual(said(boss), ['from a worker'])
})
