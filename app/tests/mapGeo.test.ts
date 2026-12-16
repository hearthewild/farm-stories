// Areas with holes and areas in several pieces on the farm map. Run: cd app && npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { bounds, cantRedraw, insideArea, join, measure, middle, pieces, type Pieces } from '../src/map/geo.ts'
import type { Geom } from '../src/farm.ts'

const box = (x: number, y: number, w: number): number[][] => [[x, y], [x + w, y], [x + w, y + w], [x, y + w], [x, y]]
const area = (...rings: number[][][]): Geom => ({ type: 'Polygon', coordinates: rings })
const outer = box(76, 10, 0.001), hole = box(76.0004, 10.0004, 0.0002)
const two: Pieces = { type: 'MultiPolygon', coordinates: [[box(76, 10, 0.0005)], [box(76.01, 10, 0.001)]] }

test('a hole is left out of the size, and of what is inside', () => {
  const full = measure(area(outer)).area_m2!, cut = measure(area(hole)).area_m2!
  assert.ok(Math.abs(measure(area(outer, hole)).area_m2! - (full - cut)) < 0.5)
  assert.equal(insideArea([76.0001, 10.0001], area(outer, hole)), true)
  assert.equal(insideArea([76.0005, 10.0005], area(outer, hole)), false)
})

test('every piece of an area counts, and shows', () => {
  assert.equal(pieces(two).length, 2)
  assert.equal(insideArea([76.0001, 10.0001], two) && insideArea([76.0105, 10.0005], two), true)
  assert.ok(Math.abs(measure(two).area_m2! - measure(area(two.coordinates[0][0])).area_m2! - measure(area(two.coordinates[1][0])).area_m2!) < 0.5)
  const [[x0, y0], [x1, y1]] = bounds([two])!
  assert.ok(x0 === 76 && y0 === 10 && Math.abs(x1 - 76.011) < 1e-9 && Math.abs(y1 - 10.001) < 1e-9)
  assert.ok(insideArea(middle(two), area(two.coordinates[1][0])))     // its label is on the biggest piece
})

test('the tools that work on one outer edge say why they refuse', () => {
  assert.equal(cantRedraw(area(outer)), null)
  assert.match(cantRedraw(area(outer, hole))!, /hole/)
  assert.match(cantRedraw(two)!, /2 separate pieces/)
})

test('joining areas keeps their holes', () => {
  const g = join([area(outer, hole), area(box(76.001, 10, 0.001))])
  assert.equal(g?.type === 'Polygon' && g.coordinates.length, 2)
  assert.equal(join([area(outer), area(box(76.1, 10, 0.001))]), null)
})
