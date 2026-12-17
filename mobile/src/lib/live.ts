// Is the farm's computer within reach (same Wi-Fi, sync running)? A quick knock, kept for everyone to read; a quiet
// sync when it is and something is waiting; and the photos of plant stories, fetched from it and kept for the field.
import { useCallback, useEffect, useState } from 'react'
import { useFocusEffect } from 'expo-router'
import { Directory, File, Paths } from 'expo-file-system'
import { AppState } from 'react-native'
import { diaryPending, getSetting, mapPending, onKept, pendingCount, recordsPending, setSetting, unsentTicks } from '../db'
import { farmPending } from '../farm/phone'
import { since } from './day.ts'
import { t, timeIn } from '../i18n/index.ts'
import { clean, keptFile, syncNow, syncedWhere, type SyncResult } from '../sync'

export type Pairing = { base: string; code: string }

export function pairing(): Pairing | null {
  const a = getSetting('laptop_address'), code = getSetting('pairing_code')     // stored under its old name
  return a && code ? { base: clean(a), code } : null
}

let live = false
let checkedAt = 0
const listeners = new Set<(v: boolean) => void>()
const tell = (v: boolean) => { if (v !== live) { live = v; listeners.forEach((f) => f(v)) } }

/** Knock on the computer's door (1.5 s at most). Asks again only after 20 s unless forced. */
export async function checkLive(force = false): Promise<boolean> {
  const p = pairing()
  if (!p) { tell(false); return false }
  if (!force && since(checkedAt) < 20000) return live
  checkedAt = Date.now()
  const ctrl = new AbortController()
  const t = setTimeout(() => ctrl.abort(), 1500)
  try {
    const r = await fetch(p.base + '/sync/hello', { signal: ctrl.signal })
    // "live" only for this farm's own engine: anything else answering at that address (another device on a new
    // Wi-Fi, another farm) is never sent the pairing code by a quiet sync or a live read
    const b = r.ok ? ((await r.json().catch(() => null)) as { app?: string; farm?: string; farm_id?: string } | null) : null
    const known = getSetting('synced_farm'), id = getSetting('synced_id')
    tell(!!b && b.app === 'Farm Stories' && (!known || b.farm === known) && (!id || !b.farm_id || b.farm_id === id))
  } catch {
    tell(false)
  } finally {
    clearTimeout(t)
  }
  return live
}

export const isLive = () => live

// ---- one sync at a time: the Sync sheet and the quiet one at home share this
let syncing = false
let lastError = ''
export const isSyncing = () => syncing
// the header's sync pill follows these: a sync starting, ending, or failing
const watchers = new Set<() => void>()
const poke = () => watchers.forEach((f) => f())
let running: { address: string; code: string; done: Promise<SyncResult> } | null = null
/** Sync now. One already running with the same farm (the quiet one, say) is waited for: its answer is this one's. */
export async function runSync(address: string, code: string, onStep: (s: string) => void): Promise<SyncResult> {
  if (running) {
    onStep(t('pill_syncing'))
    const same = running.address === address && running.code === code
    if (same) return running.done
    await running.done.catch(() => undefined)
  }
  const done = oneSync(address, code, onStep)
  running = { address, code, done }
  try { return await done } finally { if (running?.done === done) running = null }
}
async function oneSync(address: string, code: string, onStep: (s: string) => void): Promise<SyncResult> {
  syncing = true
  poke()
  try {
    const r = await syncNow(address, code, onStep)
    lastError = ''
    setSetting('last_sync_at', new Date().toISOString())
    synced.forEach((f) => f())
    return r
  } catch (e) {
    lastError = (e as Error).message
    throw e
  } finally { syncing = false; poke() }
}

export type SyncStatus = { syncing: boolean; at: string | null; waiting: number; error: string; paired: boolean; now: number }
/** Where the phone stands with the farm, for the header: kept current as syncs start and end, and each half minute. */
export function useSyncStatus(): SyncStatus {
  const read = (): SyncStatus => ({ syncing, at: getSetting('last_sync_at'), waiting: waiting(), error: lastError, paired: !!pairing(), now: Date.now() })
  const [v, setV] = useState(read)
  useEffect(() => {
    const f = () => setV(read())
    watchers.add(f)
    const off = onKept(f)
    const t = setInterval(f, 30000)
    return () => { watchers.delete(f); off(); clearInterval(t) }
  }, [])
  useFocusEffect(useCallback(() => { setV(read()) }, []))
  return v
}

const NAMES = { place: ['sy_place_one', 'sy_place_many'], moment: ['sy_moment_one', 'sy_moment_many'], record: ['sy_record_one', 'sy_record_many'], diary: ['sy_diary_one', 'sy_diary_many'], media: ['sy_media_one', 'sy_media_many'], tick: ['sy_tick_one', 'sy_tick_many'] } as const
/** "2 moments, 1 photo or video": how many of each, in the farmer's language; nothing about what there is none of. */
export const countWords = (xs: [keyof typeof NAMES, number][]): string =>
  xs.filter(([, n]) => n).map(([k, n]) => t(NAMES[k][n === 1 ? 0 : 1], { n })).join(', ')

/** Keeps what a sync did as facts, so it is told in the language chosen when it is read. */
export function keepLast(r: SyncResult, address: string): void {
  const { farm, mapped, sent, records, diary, media, refused } = r
  setSetting('last_sync', JSON.stringify({ farm, mapped, sent, records, diary, media, refused, where: syncedWhere(address), at: new Date().toISOString() }))
}
/** The last sync in a farmer's words: what went, and nothing about what didn't. Null before the first. */
export function lastWords(): string | null {
  const kept = getSetting('last_sync')
  if (!kept?.startsWith('{')) return kept || null      // kept as a sentence by an older version
  const r = JSON.parse(kept) as SyncResult & { where: string; at: string }
  const went = countWords([['place', r.mapped], ['moment', r.sent], ['record', r.records], ['diary', r.diary], ['media', r.media]])
  return [t('sync_up_to_date', { farm: r.farm, where: r.where, time: timeIn(r.at) }), went ? t('sync_sent', { what: went }) : t('sync_nothing_new'),
    ...(r.refused.length ? [t('sync_not_taken', { what: r.refused.join('; ') })] : [])].join(' ')
}

/** Sync now from anywhere (the header's pill): the farm's news comes in and what waits goes out. */
export async function syncFromHeader(): Promise<void> {
  const a = getSetting('laptop_address'), p = pairing()
  if (!a || !p) return
  lastAuto = Date.now()
  try {
    const r = await runSync(a, p.code, () => {})
    keepLast(r, a)
  } catch { /* shown on the pill */ }
}
// pages showing synced data (the map) redraw after any sync, the quiet one at home included
const synced = new Set<() => void>()
export function onSynced(f: () => void): () => void { synced.add(f); return () => { synced.delete(f) } }

export const waiting = () => { const p = pendingCount(); return p.events + p.media + mapPending() + diaryPending() + recordsPending() + farmPending() + unsentTicks().length }

let lastAuto = 0
const SEND_AFTER = 10000      // something kept on the phone goes to the farm about this long after, by itself
const AGAIN_AFTER = 30000     // a sync cut short (signal lost on the way) is tried again about this long after
const LOOK_EVERY = 2 * 60000  // and the farm's news comes in this often (only what changed travels: the farm says 304)
/** The farm in reach: send what is waiting and bring in what changed, without being asked and without anyone
 *  waiting for it (the screens show the phone's own copy at once). */
async function quietSync() {
  const p = pairing()
  if (!p || syncing) return
  if (since(lastAuto) < (lastError ? AGAIN_AFTER : waiting() > 0 ? SEND_AFTER : LOOK_EVERY)) return
  lastAuto = Date.now()
  try {
    const r = await runSync(getSetting('laptop_address')!, p.code, () => {})
    keepLast(r, getSetting('laptop_address') ?? '')
  } catch { /* tried again later */ }
}

/** Knock now and then while the app is open (every minute, and on coming back to it) and sync quietly when the farm
 *  answers; something newly kept on the phone is looked for every few seconds and sent within about ten. */
export function startLiveWatch(): () => void {
  const knock = () => { checkLive(true).then((v) => { if (v) quietSync() }) }
  knock()
  const t = setInterval(() => { if (AppState.currentState === 'active') knock() }, 60000)
  const soon = setInterval(() => {
    if (AppState.currentState === 'active' && !syncing && (lastError ? since(lastAuto) >= AGAIN_AFTER : waiting() > 0 && since(lastAuto) >= SEND_AFTER)) knock()
  }, 5000)
  const sub = AppState.addEventListener('change', (st) => { if (st === 'active') { lastAuto = 0; knock() } })
  return () => { clearInterval(t); clearInterval(soon); sub.remove() }
}

/** True while the computer answers; checks when the screen using it opens. */
export function useLive(): boolean {
  const [v, setV] = useState(live)
  useEffect(() => {
    listeners.add(setV)
    checkLive().then(setV)
    return () => { listeners.delete(setV) }
  }, [])
  return v
}

const photoDir = new Directory(Paths.cache, 'farm-photos')
const base = (path: string) => path.split('/').pop() ?? path

/** A photo of a plant's story: the copy kept on the phone, else fetched (smaller) from the computer when in reach. */
export async function photoUri(path: string): Promise<string | null> {
  if (path.includes('/Documents/') || path.startsWith('file:')) { const f = keptFile(path); return f.exists ? f.uri : null }   // taken on this phone
  const name = base(path)
  if (!/^[A-Za-z0-9_-]{1,80}\.[A-Za-z0-9]{2,5}$/.test(name)) return null
  const kept = new File(photoDir, name)
  if (kept.exists) return kept.uri
  const p = pairing()
  if (!p || !(await checkLive())) return null
  try {
    if (!photoDir.exists) photoDir.create({ intermediates: true })
    const f = await File.downloadFileAsync(`${p.base}/farm/media/${encodeURIComponent(name)}?w=480`, kept, { headers: { 'X-Farm-Code': p.code } })
    return f.uri
  } catch {
    return null
  }
}

/** A number that goes up each time the screen comes into view, after any sync and when something is kept here: the tab stays open in the
 *  background, so a sync made meanwhile (from Today, the Sync sheet or the quiet one at home) shows without a restart. */
export function useRefresh(): number {
  const [n, setN] = useState(0)
  useFocusEffect(useCallback(() => { setN((x) => x + 1) }, []))
  useEffect(() => onSynced(() => setN((x) => x + 1)), [])
  useEffect(() => onKept(() => setN((x) => x + 1)), [])
  return n
}
