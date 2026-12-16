import { test } from 'node:test'
import assert from 'node:assert/strict'
import { formBody } from '../src/lib/formBody.ts'

const day = { key: 'day', type: 'date' }, what = { key: 'what' }

test('a record about animals or a compost batch says which ones', () => {
  assert.deepEqual(formBody([day, what], { group_uid: 'g1', _name: 'Pond fish', day: '2026-12-16', what: 'fed' }), { day: '2026-12-16', what: 'fed', group_uid: 'g1' })
  assert.deepEqual(formBody([day, what], { batch_uid: 'b1', _code: 'CB-1', day: '2026-12-16', what: 'turned' }), { day: '2026-12-16', what: 'turned', batch_uid: 'b1' })
})

test('a budget keeps its lines, and what the form only shows stays here', () => {
  assert.deepEqual(formBody([{ key: 'name' }], { name: 'S', spend: { feed: 1 }, earn: {}, have: 4, uid: 'x' }), { name: 'S', spend: { feed: 1 }, earn: {} })
})

test('ticks become yes or no, and extra details go together', () => {
  assert.deepEqual(formBody([{ key: 'paid', type: 'bool' }, { key: 'npk', attr: true }], { paid: 1, npk: 'kg' }), { paid: true, attrs: { npk: 'kg' } })
})
