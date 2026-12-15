import { test } from 'node:test'
import assert from 'node:assert/strict'
import { isNews } from '../src/lib/news.ts'

const was = { ids: [10, 9], rest: '10|0|0' }

test('nothing changed is no news', () => assert.equal(isNews(was, was, new Set(), false), false))
test('a change from a phone is news', () => assert.equal(isNews(was, { ids: [11, 10], rest: '11|0|0' }, new Set(), false), true))
test("this window's own save is not", () => assert.equal(isNews(was, { ids: [11, 10], rest: '11|0|0' }, new Set([11]), true), false))
test("a phone's change under this window's newer one is news", () => assert.equal(isNews(was, { ids: [12, 11, 10], rest: '12|0|0' }, new Set([12]), true), true))
test('an entry waiting for the OK is news', () => assert.equal(isNews(was, { ids: [10, 9], rest: '10|0|1' }, new Set(), false), true))
