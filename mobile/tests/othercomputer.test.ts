// The phone's diary and notes when the computer is another one, or the farm came back from a backup (17 Dec).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { Farm, phoneDb as d, sync } from './phone.ts'

const at = new Date(Date.now() - 3600000).toISOString().slice(0, 19)
const write = (text: string, uid?: string) => d.writeDiary({ uid, at, text, starred: false, photos: [] })
const texts = () => d.diaryDump('/Documents/').journal.map((e) => e.text).sort()
d.setSetting('mode', 'advanced'); d.setSetting('laptop_address', 'http://farm:8787'); d.setSetting('pairing_code', 'CODE')

const one = new Farm('Sunbird Hollow', 'a1')
test('a refused page holds nothing else back', async () => {
  one.no = 'bad'
  write('a bad day'); write('first rain')
  const r = await sync(one)
  assert.equal(r.diary, 1)
  assert.match(r.refused.join(), /not a day/)
  assert.deepEqual([...one.diary.values()].map((e) => e.text), ['first rain'])
  assert.equal(d.diaryPending(), 0)                      // it doesn't start a sync every few seconds
  assert.deepEqual(texts(), ['a bad day', 'first rain'])
  one.no = ''
  await sync(one)                                        // tried again by itself
  assert.equal(one.diary.size, 2)
})
test('the same farm on a new computer gets the diary', async () => {
  const fresh = new Farm('Sunbird Hollow', 'b2')
  await sync(fresh)
  assert.equal(fresh.diary.size, 2)
  assert.deepEqual(texts(), ['a bad day', 'first rain'])
  await sync(one)                                        // and back: nothing doubled
  assert.equal(one.diary.size, 2)
})
test('a page deleted on the computer goes from the phone', async () => {
  one.diary.delete([...one.diary.values()].find((e) => e.text === 'a bad day')!.uid)
  await sync(one)
  assert.deepEqual(texts(), ['first rain'])
})
test('another farm: the pages stay on the phone and don’t go there', async () => {
  const other = new Farm('Hilltop', 'c3')
  await sync(other); await sync(other)
  assert.equal(other.diary.size, 0)
  assert.deepEqual(texts(), ['first rain'])
  await sync(one)
  assert.deepEqual(texts(), ['first rain'])
})
test('a farm back from a backup gets again what came after it', async () => {
  d.savePlantEdit('p1', 'Mango', { notes: 'old' } as never)
  await sync(one)
  const edits = () => one.took.filter((x) => x.path.startsWith('/plants/')).length
  assert.equal(edits(), 1)
  one.diary.clear()
  one.restored = { id: 'r1', made: new Date(Date.now() + 60000).toISOString() }
  one.took = []
  await sync(one)
  assert.deepEqual([...one.diary.values()].map((e) => e.text), ['first rain'])
  assert.equal(edits(), 0)                               // in the backup already: it could undo a later change
  one.restored = { id: 'r2', made: new Date(Date.now() - 60000).toISOString() }
  await sync(one)
  assert.equal(edits(), 1)
  await sync(one)
  assert.equal(edits(), 1)                               // once
})
test('a page deleted on the computer while it was open here is kept as a new one', () => {
  const id = write('typed meanwhile', 'gone-already')
  assert.notEqual(id, 'gone-already')
  assert.ok(texts().includes('typed meanwhile'))
})
test('a tick says when it was done', async () => {
  d.tickTask('t1')
  await sync(one)
  const tick = one.took.find((x) => x.path === '/tasks/t1/done')!
  assert.ok(Math.abs(Date.parse(String(tick.body.made_at)) - Date.now()) < 5000)
})
