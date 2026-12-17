import Constants from 'expo-constants'
import { t } from './i18n/index.ts'
import { farmLength } from './ui/useLength'
import { farmDb, farmPending, farmVersion, hasFarm, mode, startFarm } from './farm/phone'
import { diaryGoes, exchange, farmSize, isBare, joinOf, whichFarm, type Batch, type Hello, type Join } from './farm/both.ts'
import { baseCurrency, meta } from './farm/store'
import { farmChanged } from './simple/bits'
import { Platform } from 'react-native'
// Send field logs and media to the computer over home Wi-Fi, and fetch the plant
// list for the offline picker. Safe to repeat: the computer merges by uid.
import { File, Paths } from 'expo-file-system'

import { fetchGlance, keepGlance } from './lib/glance'
import { askOwners } from './lib/ownersOk'
import {
  type Plant, cacheDiary, cacheFarmMap, eventRefused, forgetTicks, mediaRefused, cachePlants, dayString, diaryPhotoSent, diarySent, localPlants, localShapes, markMapSynced, deviceUid, diaryRefused, keepDiary, sendAgain,
  markEventsSynced, markMediaSynced, recordPhotoSent, recordRefused, recordSent, rehomeDiary, unsentRecords, unsentTicks, tickSent, unsentDiary, unsentDiaryPhotos, unsyncedEntries, unsyncedMedia,
  type Resent, pendingCount, mapPending, diaryPending, setSetting, getSetting, plantCount,
} from './db'

/** A photo or video kept by this app, found again if iOS moved the app's folder: an update or a reinstall (a free
 * Apple ID's weekly renewal) gives it a new path, and the full path saved with the photo points at the old one. */
export function keptFile(path: string): File {
  const f = new File(path)
  if (f.exists) return f
  const i = path.indexOf('/Documents/')
  if (i >= 0) {
    const g = new File(Paths.document, ...path.slice(i + '/Documents/'.length).split('/').map(decodeURIComponent))
    if (g.exists) return g
  }
  return f
}

/** Where the farm was reached, for people: "farm-office" from http://farm-office.local:8787. */
export function syncedWhere(address: string): string {
  const h = address.trim().replace(/^https?:\/\//i, '').split(/[/:]/)[0] ?? ''
  return h.replace(/\.local$/i, '')
}
export type SyncResult = { farm: string; sent: number; media: number; plants: number; mapped: number; refused: string[]; diary: number; records: number }

const ext = (path: string) => (path.split('?')[0].split('.').pop() || 'jpg').toLowerCase()

export function clean(base: string): string {
  let b = base.trim().replace(/\/+$/, '')
  if (!/^https?:\/\//.test(b)) b = 'http://' + b
  if (!/:\d+$/.test(b)) b += ':8787'
  return b
}

/** The phone's name for the farm's device list. Android often gives only a model code ("CPH2649"), so the maker goes
 * in front of it ("OnePlus CPH2649"); a name the person gave the phone is kept as it is. */
function phoneName(): string {
  const n = Constants.deviceName || ''
  if (Platform.OS !== 'android') return n || 'iPhone'
  const c = (Platform.constants ?? {}) as { Brand?: string; Manufacturer?: string; Model?: string }
  const maker = (c.Brand || c.Manufacturer || '').replace(/^./, (x) => x.toUpperCase())
  const code = n || c.Model || ''
  if (!code) return maker ? `${maker} phone` : 'Android phone'
  return /^[A-Z]{2,4}[-\d]/.test(code) && maker && !code.toLowerCase().includes(maker.toLowerCase()) ? `${maker} ${code}` : code
}

/** Who is syncing, for the desktop's "Where is my farm" list: this phone's id and name, the app's version, and how
 * many changes it still holds. The name is URI-encoded: a header carries only plain ASCII ("Asha’s iPhone"). */
export function who(): Record<string, string> {
  const p = pendingCount()
  const waiting = p.events + p.media + mapPending() + diaryPending() + unsentRecords().length + farmPending()
  return {
    'X-Device': deviceUid(), 'X-Device-Kind': 'phone', 'X-Waiting': String(waiting),
    'X-Device-Name': encodeURIComponent(phoneName()),
    'X-App-Version': String(Constants.expoConfig?.version ?? ''),
  }
}

/** How far this phone's clock is ahead of the farm's, in ms: from the time on the farm's last quick answer. */
let ahead = 0
function farmClock(date: string | null, asked: number): void {
  const t = Date.parse(date ?? ''), here = Date.now()
  if (!isNaN(t) && here >= asked && here - asked < 10000) ahead = Math.round((asked + here) / 2 - (t + 500))
}

/** No answer at all (the computer is off, another Wi-Fi, a wrong address). A browser and React Native throw a TypeError for
 * it; Expo's own fetch throws an Error that starts with "fetch failed" and goes on in Java's or Apple's words. */
export const noAnswer = (e: unknown): boolean => e instanceof TypeError || /^fetch failed/.test((e as Error)?.message ?? '')

/** `wait` is how long to give the computer, in ms: the whole farm map takes longer from a small server far away. */
export async function call<T>(base: string, path: string, code: string | null, init: RequestInit = {}, wait = 15000): Promise<T> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), wait)
  try {
    const headers: Record<string, string> = { ...(init.headers as Record<string, string>) }
    if (code) { headers['X-Farm-Code'] = code; Object.assign(headers, who()) }
    const asked = Date.now()
    const r = await fetch(base + path, { ...init, headers, signal: ctrl.signal })
    farmClock(r.headers.get('date'), asked)
    const text = await r.text()
    let body: any = {}
    try { body = text ? JSON.parse(text) : {} } catch {
      // an answer cut short (a dropped connection) must never be taken for an empty one
      if (r.ok) throw new Error(t('sync_err_cut'))
    }
    if (r.status === 401) throw Object.assign(new Error(t('sync_err_code')), { status: 401 })
    if (!r.ok) throw Object.assign(new Error(body.error || `Computer said ${r.status}`), { status: r.status, home: body.home })
    return body as T
  } catch (e) {
    if (ctrl.signal.aborted || (e as Error).name === 'AbortError') throw new Error(t('sync_err_slow', { s: Math.round(wait / 1000) }))
    if (noAnswer(e)) throw new Error(t('sync_err_reach'))
    throw e
  } finally {
    clearTimeout(timer)
  }
}

/** Send one file. True when the farm has it (or has nothing to put it on any more); a "no" to this one file is said
 * through `refuse` and the rest goes on; no connection, a busy farm or a wrong code stops the sync, to try again. */
async function putFile(file: File, url: string, code: string, refuse: (why: string) => void): Promise<boolean> {
  const r = await file.upload(url, { httpMethod: 'PUT', headers: { 'X-Farm-Code': code, ...who() } })
    .catch(() => { throw new Error(t('sync_err_reach')) })      // what went wrong underneath is in the phone's own words, not the farmer's
  if (r.status < 300) return true
  let body: { error?: string; home?: unknown } = {}
  try { body = JSON.parse(r.body || '{}') } catch { /* no words came with it */ }
  if (r.status === 401) throw new Error(t('sync_err_code'))
  if (later({ status: r.status, home: body.home })) throw new Error(t('sync_err_photo', { n: r.status }))
  refuse(body.error || `the computer said ${r.status}`)
  return false
}
const LOST = 'the photo is no longer on this phone'

/** A whole-farm answer (the map, the plant list) asked for with the tag of the copy the phone has: null when the
 *  farm says nothing changed (304), so nothing is downloaded. A farm on an older engine just answers in full. `keep`
 *  puts the answer away before its tag is kept: a tag without its copy would keep the old map until the farm changed. */
export async function callKept<T>(base: string, path: string, code: string, wait: number, keep: (b: T) => void): Promise<T | null> {
  const key = `etag:${path}`
  const tag = getSetting(key)
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), wait)
  try {
    const r = await fetch(base + path, { headers: { 'X-Farm-Code': code, ...who(), ...(tag ? { 'If-None-Match': tag } : {}) }, signal: ctrl.signal })
    if (r.status === 304) return null
    if (r.status === 401) throw new Error(t('sync_err_code'))
    const text = await r.text()
    let body: any
    try { body = JSON.parse(text) } catch { throw new Error(t('sync_err_cut')) }
    if (!r.ok) throw Object.assign(new Error(body.error || `Computer said ${r.status}`), { status: r.status, home: body.home })
    const et = r.headers.get('ETag')
    setSetting(key, '')
    keep(body as T)
    setSetting(key, et ?? '')
    return body as T
  } catch (e) {
    if (ctrl.signal.aborted || (e as Error).name === 'AbortError') throw new Error(t('sync_err_slow', { s: Math.round(wait / 1000) }))
    if (noAnswer(e)) throw new Error(t('sync_err_reach'))
    throw e
  } finally {
    clearTimeout(timer)
  }
}

/** Not a "no" to this record, only "not now": no answer, a busy or failing computer, a wrong code, or a farm that
 * moved (or is moving) between the computer and its server (409 with `home`). The record stays to send next time. */
export function later(e: unknown): boolean {
  const x = e as { status?: number; home?: unknown }
  return !x.status || x.status >= 500 || x.status === 401 || x.status === 408 || x.status === 429 || (x.status === 409 && !!x.home)
}

/** A journal request that tells "not on the computer" (404) and "changed there since this phone saw it" (409) apart
 * from a failure. */
async function ask(base: string, path: string, code: string, method: string, body?: unknown, extra: Record<string, string> = {}): Promise<number> {
  const ctrl = new AbortController()
  const timer = setTimeout(() => ctrl.abort(), 20000)
  try {
    const r = await fetch(base + path, {
      method, signal: ctrl.signal,
      headers: { 'X-Farm-Code': code, ...who(), ...extra, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    })
    if (r.status === 401) throw Object.assign(new Error(t('sync_err_code')), { status: 401 })
    if (!r.ok) {
      const b = await r.json().catch(() => ({}))
      // 404/409 on a change or delete is the computer's own answer (deleted there, changed there); on a new entry, or
      // from a farm that moved to or from its server (`home`), it is not taken, and the entry stays to send.
      if (b.home || method === 'POST' || (r.status !== 404 && r.status !== 409))
        throw Object.assign(new Error(t('sync_err_journal', { why: b.error || String(r.status) })), { status: r.status, home: b.home, why: b.error })
    }
    return r.status
  } catch (e) {
    if ((e as Error).name === 'AbortError' || noAnswer(e)) throw new Error(t('sync_err_reach'))
    throw e
  } finally {
    clearTimeout(timer)
  }
}

/** The journal: entries written, changed or deleted here, then their photos, then the computer's recent entries back
 * (the farm's own days included) so the diary can be read offline. Returns how many were sent; one the farm says no to
 * is told in `refused` and stays, and the rest goes on. */
async function syncDiary(base: string, code: string, onStep: (s: string) => void, refused: string[]): Promise<number> {
  const out = unsentDiary()
  let sent = 0
  if (out.length) onStep(t('step_send_journal', { n: out.length }))
  for (const e of out) {
    try { await sendEntry(base, code, e); sent++ } catch (x) {
      if (later(x)) throw x
      const why = (x as { why?: string }).why ?? (x as Error).message
      diaryRefused(e.uid, why)
      refused.push(`A journal entry (${e.day}): ${why}`)
    }
  }
  onStep(t('step_get_journal'))
  const since = new Date()
  since.setDate(since.getDate() - 120)
  const first = dayString(since)
  const got = await call<{ entries: Parameters<typeof cacheDiary>[0] }>(base, `/journal?from=${first}&limit=500`, code)
  for (const path of cacheDiary(got.entries, first)) {
    try { const f = new File(path); if (f.exists) f.delete() } catch { /* already gone */ }
  }
  return sent
}

async function sendEntry(base: string, code: string, e: ReturnType<typeof unsentDiary>[number]): Promise<void> {
    const hasPhotos = e.photos.length > 0
    if (e.pending === 'new') {
      await ask(base, '/journal', code, 'POST', { uid: e.uid, text: e.text, at: e.at, starred: e.starred, photos: hasPhotos })
      diarySent(e.uid, false, e.stamp)
    } else if (e.pending === 'change') {
      const st = await ask(base, `/journal/${e.uid}`, code, 'PUT', { text: e.text, at: e.at, starred: e.starred, base: e.base ?? undefined })
      if (st === 404 || st === 409) {
        // deleted on the computer (404), or changed there too (409), while it was changed here: nothing is overwritten.
        // The words written here are kept as a new entry beside the computer's, to read both and keep what's right.
        const id = e.uid = rehomeDiary(e.uid)
        await ask(base, '/journal', code, 'POST', { uid: id, text: e.text, at: e.at, starred: e.starred, photos: hasPhotos })
        diarySent(id, false, e.stamp)
      } else diarySent(e.uid, false, e.stamp)
    } else if (e.pending === 'delete') {
      const st = await ask(base, `/journal/${e.uid}`, code, 'DELETE', undefined, e.base ? { 'X-Base-Rev': e.base } : {})
      // 409: changed on the computer since this phone saw it, so it is kept there; the newer words come back below
      diarySent(e.uid, st !== 409)
    }
}

/** The journal's photos and videos, for the entries the farm has. */
async function syncDiaryPhotos(base: string, code: string, onStep: (s: string) => void, refused: string[]): Promise<void> {
  const photos = unsentDiaryPhotos()
  for (const [i, m] of photos.entries()) {
    onStep(t('step_journal_photos', { i: i + 1, n: photos.length }))
    const file = keptFile(m.path)
    if (!file.exists) { refused.push(`A journal photo: ${LOST}`); diaryPhotoSent(m.uid); continue }
    const taken = m.taken && /^[0-9T:+-]{10,25}$/.test(m.taken) ? `&taken=${m.taken}` : ''
    await putFile(file, `${base}/journal/${m.entry_uid}/media?name=${m.uid}.${ext(m.path)}${taken}`, code, (why) => refused.push(`A journal photo: ${why}`))
    diaryPhotoSent(m.uid)
  }
}

/** Photos to send once more that this phone no longer has: they went before, and there is nothing to say about them. */
function notLost(list: Resent[]): void {
  for (const m of list) if (!keptFile(m.path).exists) (m.of === 'diary' ? diaryPhotoSent : m.of === 'log' ? markMediaSynced : recordPhotoSent)(m.uid)
}

export async function syncNow(address: string, code: string, onStep: (s: string) => void): Promise<SyncResult> {
  const base = clean(address)
  onStep(t('step_find'))
  const hello = await call<Hello>(base, '/sync/hello', null)
  const which = whichFarm(hello, { id: getSetting('synced_id'), back: getSetting('synced_back'), name: getSetting('synced_farm') })
  // another farm than last time, or an older copy: never keep its tags (the copies on the phone are of the old one)
  if (which !== 'same') { setSetting('etag:/sync/plants', ''); setSetting('etag:/farm/all.json', ''); setSetting('etag:/work/places', '') }
  if (which === 'back') notLost(sendAgain(hello.restored?.made ?? null))

  // New plants go first: a photo or note logged about a plant made on this phone then finds it on the computer.
  // Plants placed and shapes walked on this phone
  const shapes = localShapes(true)
  const newPlants = localPlants(true)
  let mapped = 0
  const refused: string[] = []
  if (shapes.length || newPlants.length) {
    onStep(t('step_map', { n: shapes.length + newPlants.length }))
    const r = await call<{ accepted: string[]; refused: Record<string, string> }>(base, '/sync/shapes', code, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        device_uid: deviceUid(),
        shapes: shapes.map((x) => ({ uid: x.uid, table: x.tbl, layer: x.layer, name: x.name, notes: x.notes, geometry: x.geometry, how: x.how, accuracy_m: x.accuracy_m })),
        plants: newPlants.map((p) => ({ ...p.extra, planting_uid: p.planting_uid, spot_uid: p.spot_uid, species: p.species, variety: p.variety, count: p.count, planted_on: p.planted_on, lat: p.lat, lon: p.lon, accuracy_m: p.accuracy_m, notes: p.notes })),
      }),
    })
    markMapSynced(r.accepted, r.refused, newPlants)
    mapped = r.accepted.length
    refused.push(...Object.values(r.refused))
  }

  const entries = unsyncedEntries()
  let sent = 0
  if (entries.length) {
    onStep(t('step_moments', { n: entries.length }))
    const payload = {
      device_uid: deviceUid(), each: true,   // one the farm can't take comes back in `refused`; the rest are kept
      events: entries.map((e) => ({
        uid: e.uid, at: e.at, kind: e.kind, subject_label: e.subject_label, subject_uid: e.subject_uid ?? undefined, notes: e.notes,
        lat: e.lat, lon: e.lon, accuracy_m: e.accuracy_m, height_m: e.height_m ?? undefined,
        media: e.media.map((m) => ({ uid: m.uid, ext: ext(m.path) })),
      })),
    }
    const res = await call<{ accepted: string[]; need_media: string[]; refused?: Record<string, string> }>(base, '/sync/events', code, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    })
    markEventsSynced(res.accepted)
    for (const [u, why] of Object.entries(res.refused ?? {})) { eventRefused(u, why); refused.push(`A record: ${why}`) }
    sent = res.accepted.length
  }

  // The diary goes with the farm: in Lite, with two farms and nothing chosen (or kept apart), it stays on the phone.
  const join = joinNow(hello)
  const held = mode() === 'simple' && (join === 'apart' || (join === 'ask' && await wouldShare(base, code)))
  setSetting('diary_held', held ? '1' : '')
  // which farm it last went to, kept while the question is open
  const was = getSetting('diary_with') || (getSetting('synced_farm') ? JSON.stringify({ name: getSetting('synced_farm') }) : '')
  if (held) setSetting('diary_with', was)
  else {
    const goes = diaryGoes(hello, was ? JSON.parse(was) : null, join)
    if (goes !== 'same' || which === 'back') notLost(keepDiary(goes !== 'stay'))
    setSetting('diary_with', JSON.stringify({ id: hello.farm_id, name: hello.farm }))
  }
  const back = hello.restored?.id ?? '-'
  setSetting('synced_id', hello.farm_id ?? ''); setSetting('synced_back', back)     // what this farm lacked is marked to go
  const diary = held ? 0 : await syncDiary(base, code, onStep, refused)
  if (diary) farmChanged()      // the automatic backup holds the diary too
  const records = await syncRecords(base, code, onStep, refused)
  await syncFarm(base, code, hello, join, onStep)

  // What waits is asked before the map and kept with it: a plant approved in between is in one or the other, never gone.
  const mine = await askApprovals(base, code)
  await askOwners(base, code).catch(() => null)   // an owner's or manager's phone: what waits for their OK
  onStep(t('step_get_map'))
  const plants = await callKept<{ plants: Plant[] }>(base, '/sync/plants', code, 90000, (b) => cachePlants(b.plants))
  const keepMine = () => { if (mine) { setSetting('approvals_mine', mine.said); setSetting('approvals_at', mine.at) } }
  const all = await callKept<Record<string, unknown>>(base, '/farm/all.json', code, 120000, (b) => {
    if (!b['spots.geojson'] || !b['areas.geojson']) throw new Error(t('sync_err_map'))
    // the map, and every plant's story, to read in the field with no signal
    cacheFarmMap({ areas: b['areas.geojson'], lines: b['lines.geojson'], spots: b['spots.geojson'], plantings: b['plantings.json'] ?? {}, farm: b.farm ?? hello.farm })
    keepMine()
  })
  if (!all) keepMine()
  if (all) farmLength(all.length)
  setSetting('synced_farm', hello.farm)   // the farm this phone syncs with: a quiet sync goes only to it
  // the lists the phone's forms pick from: people, crops, blocks, plants, money kinds
  await callKept<Record<string, unknown>>(base, '/work/places', code, 15000, (places) => cacheFarmMap({ places })).catch(() => null)
  onStep(t('step_glance'))
  const asked = new Date().toISOString()
  const glance = await fetchGlance((path) => call(base, path, code)).catch(() => null)
  if (glance) { keepGlance(glance); if (glance.tasks) forgetTicks(asked) }       // with the old list kept, its ticks stay too, or done tasks would come back
  // Photos and videos last: a long video on a weak network holds back nothing else, and neither does one the farm refuses
  if (!held) await syncDiaryPhotos(base, code, onStep, refused)
  const media = unsyncedMedia()
  let uploaded = 0
  for (const [i, m] of media.entries()) {
    onStep(t('step_media', { i: i + 1, n: media.length }))
    const file = keptFile(m.path)
    const no = (why: string) => { mediaRefused(m.uid, why); refused.push(`A photo: ${why}`) }
    if (!file.exists) { no(LOST); continue }
    if (await putFile(file, `${base}/sync/media/${m.uid}.${ext(m.path)}`, code, no)) { markMediaSynced(m.uid); uploaded++ }
  }
  return { farm: hello.farm, sent, media: uploaded, plants: plants ? plants.plants.length : plantCount(), mapped, refused, diary, records }
}

/** What this phone sent that waits for the owner's OK, or was sent back with a reason (engine approvals.py), and when it
 * was asked: for the Today screen and the map. Entries the worker has cleared ("Got it") are forgotten on the farm. Old
 * farms say 404: none. No answer: null, and what the phone knew stands. */
async function askApprovals(base: string, code: string): Promise<{ said: string; at: string } | null> {
  const list = (): string[] => JSON.parse(getSetting('approvals_gone') || '[]')
  for (const u of list()) {
    try { await call(base, `/approvals/${u}/forget`, code, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }) } catch (e) { if (later(e)) continue }
    // forgotten on the farm: gone from the phone's copy too, so the card doesn't come back if this sync is cut short
    try {
      const m = JSON.parse(getSetting('approvals_mine') || '{}') as { sent_back?: { uid: string }[] }
      setSetting('approvals_mine', JSON.stringify({ ...m, sent_back: (m.sent_back ?? []).filter((x) => x.uid !== u) }))
    } catch { /* nothing kept */ }
    setSetting('approvals_gone', JSON.stringify(list().filter((x) => x !== u)))
  }
  const at = new Date().toISOString()
  try {
    const mine = await call<Record<string, unknown>>(base, '/approvals/mine', code)
    return { said: JSON.stringify(mine), at }
  } catch (e) {
    const st = (e as { status?: number }).status
    return st === 404 || st === 403 ? { said: '{}', at } : null
  }
}

const NAMES: Record<string, string> = { harvest_lots: 'harvest', work_days: 'work day', expenses: 'expense', plant_edit: 'change to a plant' }

/** Harvests, work days and expenses made on the phone: each to its register on the computer, then its photo. A record
 * the computer says no to is kept on the phone with the reason; a lost connection stops here and the next sync goes on. */
async function syncRecords(base: string, code: string, onStep: (s: string) => void, refused: string[]): Promise<number> {
  const list = unsentRecords()
  let n = 0
  for (const [i, r] of list.entries()) {
    onStep(t('step_books', { i: i + 1, n: list.length }))
    if (!r.synced) {
      try {
        if (r.kind === 'plant_edit') {
          const said = await call<{ moves?: boolean }>(base, `/plants/${String(r.body.planting)}`, code, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ made_at: new Date(Date.parse(r.at) - ahead).toISOString().slice(0, 19) + 'Z', ...(r.body.set as object), edit_uid: r.uid }),
          })
          // an older Farm Stories takes the rest and leaves the new place out without a word
          if ('move' in (r.body.set as object) && !said.moves) {
            const why = 'the plant was not moved: the farm’s computer needs a newer Farm Stories'
            recordRefused(r.uid, why); refused.push(`A ${NAMES[r.kind]} (${String(r.body.name ?? '')}): ${why}`)
            continue
          }
        } else await call(base, r.kind === 'expenses' ? '/expenses' : `/book/${r.kind}`, code, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(r.body),
        })
      } catch (e) {
        const status = (e as { status?: number }).status
        if (status && status >= 400 && status < 500 && !later(e)) {
          recordRefused(r.uid, (e as Error).message)
          refused.push(`A ${NAMES[r.kind]} (${String(r.body.day ?? r.body.name ?? '')}): ${(e as Error).message}`)
          continue
        }
        throw e
      }
      recordSent(r.uid)
      n++
    }
    if (r.photo) {
      const file = keptFile(r.photo)
      const name = encodeURIComponent(`phone.${ext(r.photo)}`)
      const no = (why: string) => refused.push(`The photo of a ${NAMES[r.kind]} (${String(r.body.day ?? r.body.name ?? '')}): ${why}`)
      if (file.exists) await putFile(file, r.kind === 'expenses' ? `${base}/expenses/${r.uid}/receipt?name=${name}` : `${base}/book/${r.kind}/${r.uid}/media?name=${name}`, code, no)
      else no(LOST)
      recordPhotoSent(r.uid)
    }
  }
  // tasks ticked done in the Farm tab
  for (const { uid: t, at } of unsentTicks()) {
    try {
      // the day it was done, by the farm's clock: a tick may wait days for the signal
      const made_at = new Date(Date.parse(at) - ahead).toISOString().slice(0, 19) + 'Z'
      await call(base, `/tasks/${t}/done`, code, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ made_at }) })
    } catch (e) {
      if (later(e)) throw e        // otherwise gone or already done on the computer: fine
    }
    tickSent(t)
  }
  return n
}

/** The farm's place (farm_meta "farm_location") is kept apart from the records, so it never came with them: a phone
 * paired with a computer that knew the place still asked "Where is your farm?" (beta feedback). A phone with no place
 * of its own takes the computer's: the one typed in Settings, else the middle of its map. The phone's own stays. */
async function takePlace(base: string, code: string, db: ReturnType<typeof farmDb>): Promise<void> {
  if (meta(db, 'farm_location')) return
  const r = await call<{ lat: number | null; lon: number | null; alt_m?: number | null; source: string | null; typed?: { set_on?: string } | null }>(base, '/farm/location', code, {}, 8000).catch(() => null)
  if (!r || r.lat == null || r.lon == null) return
  const v = JSON.stringify({ lat: r.lat, lon: r.lon, alt_m: r.alt_m ?? null, set_on: r.typed?.set_on ?? new Date().toISOString().slice(0, 10), from: r.source === 'typed' ? 'computer' : 'computer map' })
  db.run('INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)', ['farm_location', v])
}

/** The computer's currency is the farm's: amounts typed in Lite are in it. */
async function takeMoney(base: string, code: string, db: ReturnType<typeof farmDb>): Promise<void> {
  const r = await call<{ base?: string }>(base, '/money', code, {}, 8000).catch(() => null)
  if (r?.base && r.base !== baseCurrency(db))
    db.run('INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)', ['money', JSON.stringify({ base: r.base, display: r.base })])
}

/** What this sync does with the phone's farm and this computer's (farm/both.ts joinOf). */
function joinNow(hello: Hello): Join {
  const own = hasFarm() ? farmDb() : null
  // phones that shared before this check came: the computer's farm they synced with is the one they share
  if (own && !getSetting('farm_with') && getSetting('farm_shared') === 'yes' && getSetting('synced_farm') === hello.farm) setSetting('farm_with', hello.farm)
  return joinOf({ hasFarm: !!own, bare: own ? isBare(farmSize(own)) : true, computer: hello.farm, joined: getSetting('farm_with'), apart: getSetting('farm_apart'),
    id: hello.farm_id, joinedId: getSetting('farm_id') })
}

/** Would this computer share its farm with this phone? Not with a worker's (403), nor an older computer (404). */
async function wouldShare(base: string, code: string): Promise<boolean> {
  try { await call(base, '/phone/farm?since=9999', code, {}, 30000); return true } catch (e) {
    const st = (e as { status?: number }).status
    if (st === 403 || st === 404) return false
    throw e
  }
}

/** The Simple records both ways (engine phonefarm.py): this phone's changes go to the computer, the computer's come
 * here. The phone keeps every one of them, so it carries on with the farm if the computer is switched off for good.
 * A phone with no farm of its own yet starts one with the computer's name and takes all of them. Old engines say 404. */
async function syncFarm(base: string, code: string, hello: Hello, j: Join, onStep: (s: string) => void): Promise<void> {
  const farmName = hello.farm, shared = getSetting('farm_shared')
  onStep(t('step_share'))
  const was = hasFarm() ? farmVersion() : ''
  const pull = (since: string) => call<Batch & { plants?: number }>(base, `/phone/farm?since=${encodeURIComponent(since)}`, code, {}, 60000)
  try {
    // Two farms (a farm made in Lite, then a computer with another): nothing moves until the owner chooses.
    const own = hasFarm() ? farmDb() : null
    if (j === 'apart') { setSetting('farm_shared', 'apart'); if (shared !== 'apart') farmChanged(); return }
    if (j === 'ask' || j === 'join') {
      // Would this computer share at all? A worker's phone (403) or an older computer (404) is told so below.
      await call(base, '/phone/farm?since=9999', code, {}, 30000)
      if (j === 'ask') { setSetting('farm_ask', farmName); setSetting('farm_ask_id', hello.farm_id ?? ''); setSetting('farm_shared', 'ask'); farmChanged(); return }
      // a farm with only a name: it becomes the computer's, name and all
      own!.run("UPDATE farm_meta SET value = ? WHERE key = 'farm_name'", [farmName])
      for (const k of ['farm_pushed', 'farm_pulled', 'farm_plants', 'farm_copy']) setSetting(k, '')    // of a farm it shared before
    }
    // A phone with no farm yet asks first, so an older computer or a worker's phone never gets an empty farm.
    const first = j === 'start' ? await pull('') : null
    if (first) startFarm(farmName || 'My farm')
    setSetting('farm_with', farmName); setSetting('farm_id', hello.farm_id ?? '')
    const db = farmDb()
    await exchange(db, { get: getSetting, set: setSetting }, {
      pull, push: (b) => call(base, '/phone/farm', code, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) }, 60000),
    }, ahead, first)
    setSetting('farm_shared', 'yes')
    await takePlace(base, code, db)
    await takeMoney(base, code, db)
    // nothing new: the pages are not all drawn again every two minutes, and the farm is not sealed into a new backup
    if (farmVersion() !== was || shared !== 'yes') farmChanged()
  } catch (e) {
    const st = (e as { status?: number }).status
    // An older computer (404), or a worker's phone (403): nothing to share. Lite says which, not "start a farm".
    if (st === 404 || st === 403) { const now = st === 403 ? 'worker' : 'old'; setSetting('farm_shared', now); if (shared !== now) farmChanged(); return }
    throw e
  }
}
