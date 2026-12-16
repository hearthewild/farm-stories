// Every word is in all four languages with the same blanks to fill, and the computer's English is said in the farmer's.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { en } from '../src/i18n/en.ts'
import { kn } from '../src/i18n/kn.ts'
import { ta } from '../src/i18n/ta.ts'
import { hi } from '../src/i18n/hi.ts'
import { moneyOf, setLang } from '../src/i18n/index.ts'
import { lineName, momentName } from '../src/i18n/names.ts'

const blanks = (s: string) => [...new Set(s.match(/\{\w+\}/g) ?? [])].sort().join()
for (const [name, words] of Object.entries({ kn, ta, hi }) as [string, Record<string, string>][])
  test(`${name} has every word`, () => {
    assert.deepEqual(Object.keys(words).sort(), Object.keys(en).sort())
    for (const [k, v] of Object.entries(en)) assert.equal(blanks(words[k]), blanks(v), k)
  })

test('wages and plant notes in the farmer’s language', () => {
  const l = { uid: 'x', day: '2026-11-02', kind: 'expense' as const, amount: 1, currency: 'INR', base: 1, category: 'Labour', what: 'A: weeding', supplier: 'A', made: 'work' as const, task: 'weeding' as string | null }
  setLang('kn')
  assert.equal(lineName(l), `A: ${kn.task_weeding}`)
  assert.equal(lineName({ ...l, what: 'A: farm work', task: '' }), `A: ${kn.farm_work}`)
  assert.equal(lineName({ ...l, what: 'typed by hand', task: null }), 'typed by hand')
  assert.equal(momentName({ kind: 'note', text: 'Taken out: too old' }), `${kn.plant_removed}: too old`)
  assert.equal(momentName({ kind: 'note', text: 'Taken out' }), kn.plant_removed)
  assert.equal(momentName({ kind: 'note', text: 'Taken outside' }), 'Taken outside')
  assert.equal(momentName({ kind: 'watered', text: '' }), kn.moment_watered)
  assert.equal(momentName({ kind: 'some_thing', text: '' }), 'some thing')
  setLang('en')
  assert.equal(moneyOf(-100, 'USD'), '−$100')
})
