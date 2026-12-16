// The owner's (or a manager's) side of "Waiting for your OK" on the phone: the list as the farm last told it, and the
// decisions. A decision goes only while the farm answers and is never queued: the worker may change the entry, or the
// computer decide it, meanwhile. A worker's phone is told nothing here (the farm answers 403), so it keeps nothing.
import { useSyncExternalStore } from 'react'
import { getSetting, setSetting } from '../db'
import { call, who } from '../sync'
import { pairing } from './live'
import { outcome, sameEntry, type Approvals, type HeldEntry, type Verdict } from './approvals'

const KEY = 'approvals_all'
let now: Approvals | null | undefined   // undefined: not read yet
let saidAt = 0                          // when the newest answer kept was asked for
const listeners = new Set<() => void>()
const pair = () => `${getSetting('laptop_address') ?? ''}|${getSetting('pairing_code') ?? ''}`

/** Keep the farm's answer, unless a newer one is kept: a sync that asked before a decision answers after it. */
export function keepApprovals(a: Approvals | null, asked: number): void {
  if (asked < saidAt) return
  saidAt = asked
  now = a && Array.isArray(a.waiting) && Array.isArray(a.decided) ? a : null
  setSetting(KEY, now ? JSON.stringify({ pair: pair(), a: now }) : '')
  listeners.forEach((f) => f())
}
function read(): Approvals | null {
  if (now === undefined) {
    try { const k = JSON.parse(getSetting(KEY) || 'null') as { pair: string; a: Approvals } | null; now = k && k.pair === pair() ? k.a : null } catch { now = null }
  }
  return now && pairing() ? now : null
}
export const useApprovals = (): Approvals | null => useSyncExternalStore((f) => { listeners.add(f); return () => { listeners.delete(f) } }, read)

/** Ask the farm what waits. 403 and 404: a worker's phone, or an older farm, so nothing is kept. */
export async function askOwners(base: string, code: string): Promise<Approvals | null> {
  const asked = Date.now()
  try {
    const a = await call<Approvals>(base, '/approvals', code)
    keepApprovals(a, asked)
    return a
  } catch (e) {
    const st = (e as { status?: number }).status
    if (st === 403 || st === 404) keepApprovals(null, asked)
    throw e
  }
}

export type Decided = { ok: true } | { ok: false; why: 'changed' | 'gone' | 'old' | Verdict | { said: string } }
const PATH: Record<Verdict, string> = { approved: 'approve', declined: 'decline', sent_back: 'send-back' }
export async function decide(e: HeldEntry, as: Verdict, reason = ''): Promise<Decided> {
  const p = pairing()
  if (!p) return { ok: false, why: 'gone' }
  try {
    if (as === 'approved') {   // what is approved is what was read: look once more just before
      const here = (await askOwners(p.base, p.code))?.waiting.find((x) => x.uid === e.uid)
      if (here && !sameEntry(here, e)) return { ok: false, why: 'changed' }
    }
    const a = await call<Approvals>(p.base, `/approvals/${encodeURIComponent(e.uid)}/${PATH[as]}`, p.code,
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(as === 'approved' ? {} : { reason }) }, 30000)
    keepApprovals(a, Date.now())
    return { ok: true }
  } catch (x) {
    const said = { said: (x as Error).message }
    const a = await askOwners(p.base, p.code).catch(() => null)
    if (!a) return { ok: false, why: said }
    const is = outcome(a, e.uid, as)
    if (is === 'done') return { ok: true }
    if (is === 'waits') return { ok: false, why: (x as { status?: number }).status === 404 ? 'old' : said }
    return { ok: false, why: is }
  }
}

/** A photo sent with an entry, straight from the farm: it is not a record yet, so it isn't kept on the phone. */
export function heldPhoto(uid: string, name: string): { uri: string; headers: Record<string, string> } | null {
  const p = pairing()
  return p && { uri: `${p.base}/approvals/${encodeURIComponent(uid)}/photo/${encodeURIComponent(name)}`, headers: { 'X-Farm-Code': p.code, ...who() } }
}
