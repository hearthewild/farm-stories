// A backup file the phone didn't make is never written over or deleted (src/simple/backupName.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { AUTO_NAME, freeName, isKept, keepAs, ownCopies } from '../src/simple/backupName.ts'

test('a found backup gets a name nothing has', () => {
  const there = [AUTO_NAME]
  for (const want of ['FarmStories-before.farmbackup', 'FarmStories-before-2.farmbackup', 'FarmStories-before-3.farmbackup']) {
    const n = keepAs(there)
    assert.equal(n, want); assert.ok(isKept(n)); there.push(n)
  }
  assert.ok(!isKept(AUTO_NAME)); assert.ok(!isKept(AUTO_NAME + '.new'))
  assert.equal(freeName(AUTO_NAME, there), 'FarmStories-auto-2.farmbackup')
})
test('in the farmer’s folder only this phone’s own copy is replaced', () => {
  const there = ['photo.jpg', AUTO_NAME, 'FarmStories-auto-2.farmbackup']
  assert.deepEqual(ownCopies(there, null, false), [])                                            // a new phone, the old one's folder
  assert.deepEqual(ownCopies(there, 'FarmStories-auto-2.farmbackup', true), ['FarmStories-auto-2.farmbackup'])
  assert.deepEqual(ownCopies(there, null, true), there.slice(1))                                  // from before names were remembered
})
