import { test } from 'node:test'
import assert from 'node:assert/strict'
import { firstTry, secondTry } from '../src/lib/speech.ts'

test('on the phone itself only with the exact language', () => {
  assert.deepEqual(firstTry('en-IN', ['en-US']), { lang: 'en-IN', onPhone: false })
  assert.deepEqual(firstTry('kn-IN', ['en-US', 'kn_IN']), { lang: 'kn-IN', onPhone: true })
  assert.deepEqual(firstTry('hi-IN', []), { lang: 'hi-IN', onPhone: false })
})

test('then another kind of the same language, never another language', () => {
  assert.deepEqual(secondTry('en-IN', ['hi-IN', 'en-US']), { lang: 'en-US', onPhone: true })
  assert.equal(secondTry('kn-IN', ['en-US']), null)
  assert.equal(secondTry('kn-IN', ['kn-IN', 'kok-IN']), null)
})
