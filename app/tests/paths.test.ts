// Paths as the farm server hands them over from a Mac and from Windows. Run: cd app && npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { baseName, farmLabel, keyOf, osOf, pathParts, serveCommand, shortPath } from '../src/lib/paths.ts'

const MAC = '/Users/asha/Documents/Farm Stories/farm.gpkg'
const WIN = 'C:\\Users\\Asha\\Documents\\Farm Stories\\farm.gpkg'

test('the file name and farm name from either kind of path', () => {
  assert.equal(baseName(MAC), 'farm.gpkg')
  assert.equal(baseName(WIN), 'farm.gpkg')
  assert.equal(baseName('farm.media/a1b2.jpg'), 'a1b2.jpg')
  assert.equal(baseName('a1b2.jpg'), 'a1b2.jpg')
  assert.deepEqual(pathParts('\\\\nas\\farms\\farm.gpkg'), ['nas', 'farms', 'farm.gpkg'])
  assert.equal(farmLabel(MAC), 'Farm Stories')
  assert.equal(farmLabel(WIN), 'Farm Stories')
  assert.equal(farmLabel('D:\\Hill farm.gpkg'), 'Hill farm')
  assert.equal(farmLabel('E:\\farm.gpkg'), 'farm')            // a drive is not a farm's name
  assert.equal(farmLabel('/Volumes/Stick/Riverside.GPKG'), 'Riverside')
})

test('paths are shortened the way each computer would', () => {
  assert.equal(shortPath(MAC), '~/Documents/Farm Stories/farm.gpkg')
  assert.equal(shortPath('/home/asha/farm.gpkg'), '~/farm.gpkg')
  assert.equal(shortPath(WIN), 'Documents\\Farm Stories\\farm.gpkg')
  assert.equal(shortPath('c:\\users\\asha\\OneDrive\\farm.gpkg'), 'OneDrive\\farm.gpkg')
  assert.equal(shortPath('D:\\Farms\\farm.gpkg'), 'D:\\Farms\\farm.gpkg')
  assert.equal(shortPath('/Volumes/Stick/farm.gpkg'), '/Volumes/Stick/farm.gpkg')
})

test('which computer, and the keys and commands shown for it', () => {
  assert.equal(osOf('MacIntel'), 'mac')
  assert.equal(osOf('Win32', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Edg/131.0'), 'windows')
  assert.equal(osOf('', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'), 'windows')
  assert.equal(osOf('Linux x86_64'), 'other')
  assert.equal(keyOf('mac').mod, '⌘')
  assert.equal(keyOf('windows').mod, 'Ctrl+')
  assert.equal(keyOf('windows').shiftMod, 'Ctrl+Shift+')
  assert.equal(serveCommand(undefined, 'mac'), 'python3 -m farmstories serve ~/"Documents/Farm Stories/farm.gpkg"')
  assert.equal(serveCommand('my farm.gpkg', 'windows'), 'py -X utf8 -m farmstories serve "my farm.gpkg"')
  assert.match(serveCommand(undefined, 'windows'), /"\$HOME\\Documents\\Farm Stories\\farm\.gpkg"$/)
})
