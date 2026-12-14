// Backups only the farmer can open (src/farm/sealed.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { isSealed, newPassphrase, open, pack, seal, unpack, tidyPassphrase } from '../src/farm/sealed.ts'

const rnd = (n: number) => new Uint8Array(randomBytes(n))

test('pack, seal, open, unpack', async () => {
  const parts = [{ name: 'farm.gpkg', bytes: rnd(5000) }, { name: 'journal/a.jpg', bytes: rnd(10) }, { name: 'empty', bytes: new Uint8Array() }]
  const pass = newPassphrase(rnd)
  assert.match(pass, /^[A-Z2-9]{4}(-[A-Z2-9]{4}){4}$/)
  const sealed = await seal(pack(parts, { farm: 'Test' }), pass, rnd)
  assert.ok(isSealed(sealed))
  const back = unpack(await open(sealed, pass))
  assert.equal(back.about.farm, 'Test')
  assert.deepEqual(back.parts.map((p) => [p.name, Buffer.from(p.bytes).toString('hex')]), parts.map((p) => [p.name, Buffer.from(p.bytes).toString('hex')]))
  await assert.rejects(open(sealed, pass.replace(/^./, (c) => (c === 'A' ? 'B' : 'A'))), /WRONG_PASSPHRASE/)
  const bad = sealed.slice(); bad[bad.length - 1] ^= 1
  await assert.rejects(open(bad, pass), /WRONG_PASSPHRASE/)
})

test('a passphrase typed loosely is tidied to the form shown', () => {
  assert.equal(tidyPassphrase(' y7he 2suk be9f gfrm jxfb '), 'Y7HE-2SUK-BE9F-GFRM-JXFB')
  assert.equal(tidyPassphrase('Y7HE-2SUK-BE9F-GFRM-JXFB'), 'Y7HE-2SUK-BE9F-GFRM-JXFB')
  assert.equal(tidyPassphrase('y7he2sukbe9fgfrmjxfb'), 'Y7HE-2SUK-BE9F-GFRM-JXFB')
})
