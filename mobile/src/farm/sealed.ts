// A farm backup that only the farmer can open: the farm file, the diary and its photos in one file, sealed with
// AES-256-GCM under a key made from the farmer's passphrase (scrypt). Without the passphrase nobody can open it, us
// included. Plain TypeScript (noble's audited ciphers), so the tests run it too (mobile/tests/sealed.test.ts).
import { gcm } from '@noble/ciphers/aes.js'
import { scryptAsync } from '@noble/hashes/scrypt.js'

export type Part = { name: string; bytes: Uint8Array }
const MAGIC = 'FARMSTORIES-BACKUP-1\n'
const enc = new TextEncoder(), dec = new TextDecoder()
// The passphrase is random (about 100 bits), so scrypt only has to slow guessing a little; 2^14 keeps a backup quick
// on a cheap phone, whose JavaScript runs without a JIT. Each file says what it used; opening accepts up to 2^16.
const KDF = { N: 2 ** 14, r: 8, p: 1, dkLen: 32 }

/** Parts in one stream: a JSON list of names and sizes, then the bytes one after another. */
export function pack(parts: Part[], about: Record<string, unknown>): Uint8Array {
  const head = enc.encode(JSON.stringify({ about, parts: parts.map((p) => ({ name: p.name, size: p.bytes.length })) }))
  const out = new Uint8Array(4 + head.length + parts.reduce((a, p) => a + p.bytes.length, 0))
  new DataView(out.buffer).setUint32(0, head.length)
  out.set(head, 4)
  let at = 4 + head.length
  for (const p of parts) { out.set(p.bytes, at); at += p.bytes.length }
  return out
}

export function unpack(b: Uint8Array): { about: Record<string, unknown>; parts: Part[] } {
  const n = new DataView(b.buffer, b.byteOffset).getUint32(0)
  const head = JSON.parse(dec.decode(b.subarray(4, 4 + n))) as { about: Record<string, unknown>; parts: { name: string; size: number }[] }
  let at = 4 + n
  const parts = head.parts.map((p) => { const x = { name: p.name, bytes: b.subarray(at, at + p.size) }; at += p.size; return x })
  if (at !== b.length) throw new Error('the backup is not whole')
  return { about: head.about, parts }
}

/** Seal: MAGIC, a JSON line (salt, nonce, kdf), then the sealed bytes. `random` gives fresh random bytes. */
export async function seal(plain: Uint8Array, passphrase: string, random: (n: number) => Uint8Array): Promise<Uint8Array> {
  const salt = random(16), nonce = random(12)
  const key = await scryptAsync(enc.encode(passphrase.normalize('NFKC')), salt, KDF)
  const box = gcm(key, nonce).encrypt(plain)
  const head = enc.encode(MAGIC + JSON.stringify({ kdf: 'scrypt', ...KDF, salt: hex(salt), nonce: hex(nonce), cipher: 'aes-256-gcm' }) + '\n')
  const out = new Uint8Array(head.length + box.length)
  out.set(head); out.set(box, head.length)
  return out
}

export const isSealed = (b: Uint8Array): boolean => dec.decode(b.subarray(0, MAGIC.length)) === MAGIC

export async function open(b: Uint8Array, passphrase: string): Promise<Uint8Array> {
  if (!isSealed(b)) throw new Error('This is not a Farm Stories backup.')
  const nl = b.indexOf(10, MAGIC.length)
  const h = JSON.parse(dec.decode(b.subarray(MAGIC.length, nl))) as { N: number; r: number; p: number; dkLen: number; salt: string; nonce: string }
  if (!(h.N >= 2 ** 10 && h.N <= 2 ** 16 && h.r >= 1 && h.r <= 16 && h.p >= 1 && h.p <= 4 && h.dkLen === 32)) throw new Error('NOT_BACKUP')
  const key = await scryptAsync(enc.encode(passphrase.normalize('NFKC')), unhex(h.salt), { N: h.N, r: h.r, p: h.p, dkLen: h.dkLen })
  try { return gcm(key, unhex(h.nonce)).decrypt(b.subarray(nl + 1)) }
  catch { throw new Error('WRONG_PASSPHRASE') }
}

/** A passphrase to write down: five groups of four letters and digits that can't be mixed up (no 0/O, 1/I/L). */
export function newPassphrase(random: (n: number) => Uint8Array): string {
  const A = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
  const b = random(20)
  return Array.from({ length: 5 }, (_, g) => Array.from(b.subarray(g * 4, g * 4 + 4), (x) => A[x % A.length]).join('')).join('-')
}

/** A passphrase as typed (lower case, spaces, no dashes) in the form it was shown: ABCD-EFGH-JKMN-PQRS-TUVW. */
export function tidyPassphrase(typed: string): string {
  const x = typed.normalize('NFKC').toUpperCase().replace(/[^A-Z0-9]/g, '')
  return x.length === 20 ? x.match(/.{4}/g)!.join('-') : typed.trim().toUpperCase()
}

const hex = (b: Uint8Array) => Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
const unhex = (s: string) => new Uint8Array(s.match(/../g)!.map((x) => parseInt(x, 16)))
