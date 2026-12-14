// Lite's plants: written the computer's way, and shared with a computer at sync with their point
// (engine/tests/test_phonefarm.py test_plants_both_ways does the engine's side). Run: node --test tests/
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createFarm } from '../src/farm/store.ts'
import { addNote, addPlant, addPlot, addShape, gone, kindFor, kinds, mapData, notes, plant, plants, plots } from '../src/farm/plants.ts'
import { changedSince, take } from '../src/farm/both.ts'
import { geoToHex, hexToGeo } from '../src/farm/geom.ts'
import { nodeDb } from './nodedb.ts'

const farm = () => { const db = nodeDb(); createFarm(db, { name: 'Test', device: 'phone-test', timezone: 'Asia/Kolkata' }); return db }

test('geometry is the engine’s, both ways', () => {
  // made by engine/farmstories/gpkg.py make_blob(geojson_to_wkb(...))
  const point = '47500001E61000000101000000F6285C8FC2655340713D0AD7A3F02940'
  const poly = '47500001E61000000103000000010000000400000000000000004053400000000000002840666666666646534000000000000028406666666666465340333333333333284000000000004053400000000000002840'
  assert.deepEqual(hexToGeo(point), { type: 'Point', coordinates: [77.59, 12.97] })
  assert.equal(geoToHex({ type: 'Point', coordinates: [77.59, 12.97] }), point)
  assert.equal(geoToHex(hexToGeo(poly)!), poly)
  assert.equal(hexToGeo(null), null)
  assert.equal(hexToGeo('00'), null)
})

test('plants, plots, notes and a death', () => {
  const db = farm()
  const lower = addPlot(db, ' Lower ', 'phone-test')
  assert.equal(addPlot(db, 'lower', 'phone-test'), lower)          // the same plot, any case
  const teak = kindFor(db, 'Teak', 'tree', 'phone-test')
  assert.equal(kindFor(db, 'teak', 'shrub', 'phone-test'), teak)
  const coffee = kindFor(db, 'Coffee', 'shrub', 'phone-test')
  const t1 = addPlant(db, { kind: teak, count: 1, day: '2026-12-14', plot: lower, at: [77.59, 12.97], note: 'by the gate' }, 'phone-test')
  addPlant(db, { kind: coffee, count: 200, day: '2026-12-01', plot: lower }, 'phone-test')
  assert.throws(() => addPlant(db, { kind: teak, count: 0, day: '2026-12-14' }, 'phone-test'))
  assert.deepEqual(plots(db), [{ uid: lower, name: 'Lower' }])
  assert.deepEqual(kinds(db).map((k) => [k.name, k.form, k.alive]), [['Coffee', 'shrub', 200], ['Teak', 'tree', 1]])
  const p = plant(db, t1)!
  assert.equal(p.plot, 'Lower'); assert.equal(p.at, true); assert.equal(p.number, 1)
  addNote(db, t1, 'new leaves', '2026-12-15', 'phone-test')
  assert.deepEqual(notes(db, t1).map((n) => n.text), ['new leaves', 'by the gate'])
  gone(db, t1, '2026-12-20', 'termites', false, 'phone-test')
  assert.equal(plant(db, t1)!.status, 'dead')
  assert.deepEqual(kinds(db).find((k) => k.uid === teak), { uid: teak, name: 'Teak', form: 'tree', alive: 0, gone: 1 })
  assert.equal(plants(db).length, 2)
})

test('Lite map: plant points with their names and form, a dead one grey, the computer\u2019s pipes and valves', () => {
  const db = farm()
  const teak = kindFor(db, 'Teak', 'tree', 'phone-test'), coffee = kindFor(db, 'Coffee', 'shrub', 'phone-test')
  const t1 = addPlant(db, { kind: teak, count: 1, day: '2026-12-14', at: [77.59, 12.97] }, 'phone-test')
  addPlant(db, { kind: coffee, count: 20, day: '2026-12-14', at: [77.591, 12.971] }, 'phone-test')
  addPlant(db, { kind: coffee, count: 5, day: '2026-12-14' }, 'phone-test')            // no spot: not on the map
  const now = '2026-12-14T10:00:00Z'
  db.run(`INSERT INTO spots (uid, layer, name, attrs, geom, created_at, updated_at) VALUES ('v1', 'valve', 'Valve 1', '{}', unhex(?), ?, ?)`, [geoToHex({ type: 'Point', coordinates: [77.592, 12.972] }), now, now])
  db.run(`INSERT INTO lines (uid, layer, name, attrs, geom, created_at, updated_at) VALUES ('l1', 'irrigation_line', 'Main', '{}', unhex(?), ?, ?)`, [geoToHex({ type: 'LineString', coordinates: [[77.59, 12.97], [77.6, 12.98]] }), now, now])
  let m = mapData(db)
  assert.deepEqual(m.spots.map((f) => [f.properties.layer, f.properties.label, f.properties.form ?? null]).sort(),
    [['plant_spot', 'Coffee ×20', 'shrub'], ['plant_spot', 'Teak #1', 'tree'], ['valve', 'Valve 1', null]])
  assert.equal(m.lines[0].geometry.type, 'LineString')
  gone(db, t1, '2026-12-20', 'termites', false, 'phone-test')
  m = mapData(db)
  assert.equal(m.spots.find((f) => f.properties.label === 'Teak #1')!.properties.form, 'dead')
})

test('plants travel to a computer and back with their point; Lite\u2019s drawn shapes go too', () => {
  const phone = farm(), pc = farm()
  const lower = addPlot(phone, 'Lower', 'phone-test')
  const t1 = addPlant(phone, { kind: kindFor(phone, 'Teak', 'tree', 'phone-test'), count: 1, day: '2026-12-14', plot: lower, at: [77.59, 12.97] }, 'phone-test')
  const sent = changedSince(phone, '')
  const spots = sent.tables.spots
  assert.deepEqual(spots.rows[0][spots.cols.indexOf('geom')], { type: 'Point', coordinates: [77.59, 12.97] })
  JSON.stringify(sent)
  take(pc, JSON.parse(JSON.stringify(sent)))
  assert.equal(plant(pc, t1)!.plot, 'Lower')
  assert.equal(pc.get<{ g: string }>("SELECT hex(geom) AS g FROM spots")!.g, '47500001E61000000101000000F6285C8FC2655340713D0AD7A3F02940')
  // the computer's own valve and weather day are not for the phone
  pc.run("INSERT INTO spots (uid, layer, attrs, created_at, updated_at) VALUES ('valve-1', 'valve', '{}', '2026-12-14T10:00:00Z', '2026-12-14T10:00:00Z')")
  pc.run("INSERT INTO events (uid, at, kind, subject_type, attrs, created_at, updated_at) VALUES ('wx-2026-12-14', '2026-12-14', 'weather', 'farm', '{}', '2026-12-14T10:00:00Z', '2026-12-14T10:00:00Z')")
  // Lite draws on its map too: a boundary it walked and a tank go to the computer with their shapes; a weather day never
  const edge = addShape(phone, { tbl: 'areas', layer: 'land', name: 'Edge', geometry: { type: 'Polygon', coordinates: [[[77.59, 12.97], [77.6, 12.97], [77.6, 12.98], [77.59, 12.97]]] }, how: 'walked', accuracy_m: 4 }, 'phone-test')
  addShape(phone, { tbl: 'spots', layer: 'tank', name: 'Sump', geometry: { type: 'Point', coordinates: [77.595, 12.975] }, how: 'gps' }, 'phone-test')
  assert.throws(() => addShape(phone, { tbl: 'lines', layer: 'fence', geometry: { type: 'Point', coordinates: [1, 2] } }, 'phone-test'))
  const back = changedSince(phone, '')
  assert.ok(!JSON.stringify(back).includes('wx-2026-12-14'))
  take(pc, JSON.parse(JSON.stringify(back)))
  assert.equal(pc.get<{ a: string }>(`SELECT attrs AS a FROM areas WHERE uid = ?`, [edge])!.a, '{"how":"walked","accuracy_m":4}')
  assert.equal(mapData(pc).areas.find((f) => f.properties.uid === edge)!.geometry.type, 'Polygon')
  assert.equal(mapData(pc).spots.filter((f) => f.properties.layer === 'tank').length, 1)
  // the computer's valve and pipe come to the phone for its map
  const fresh = farm()
  take(fresh, JSON.parse(JSON.stringify({ since: '', stamp: '', tables: { spots: { cols: ['uid', 'layer', 'attrs', 'created_at', 'updated_at'], rows: [['v-2', 'valve', '{}', 'x', 'x']] } } })))
  assert.equal(fresh.get<{ n: number }>("SELECT count(*) AS n FROM spots WHERE uid = 'v-2'")!.n, 1)
})
