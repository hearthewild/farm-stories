// The name a saved photo or paper gets in Downloads. Run: cd app && npm test
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fileName } from '../src/lib/saveFile.ts'

test('a saved file has a name any computer takes, and ends as its kind does', () => {
  assert.equal(fileName('Nursery bill', 'image/jpeg'), 'Nursery bill.jpg')
  assert.equal(fileName('IMG_2041.JPEG', 'image/jpeg'), 'IMG_2041.JPEG')
  assert.equal(fileName('scan.png', 'image/webp'), 'scan.webp')          // the picture is WebP, whatever it was called
  assert.equal(fileName('Bill 14/5/2024: plants?', 'image/png'), 'Bill 14 5 2024 plants.png')
  assert.equal(fileName('', 'image/jpeg'), 'Farm picture.jpg')
  assert.equal(fileName('../secret', 'application/pdf'), 'secret.pdf')
  assert.equal(fileName('accounts.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'), 'accounts.xlsx')
  assert.equal(fileName('ಬಿಲ್', 'image/jpeg'), 'ಬಿಲ್.jpg')
  assert.ok(fileName('a'.repeat(300), 'image/jpeg').length < 90)
})
