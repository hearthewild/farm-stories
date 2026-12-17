// Talking to the farm. The farm file lives on this computer; the engine
// (`python3 -m farmstories serve FARM.gpkg`) reads and writes it and this app
// talks to it over http://127.0.0.1:8787 with the pairing code it prints.
// Settings live only on this computer (localStorage), never in the farm file.
import type { Stamp } from './lib/news'
import type { WaterSummary, WaterTerrain, WaterWork, Catchment } from './waterTypes'
import { localDay, nextDay } from './lib/day'
import { baseName } from './lib/paths'
import type { FarmData, Journal, JournalEntry, JournalMedia, NameIdea, FarmWeather, Helpers, InatStats, NatureOverview, Period, Sightings, Sources, Theme, Plans, Designer, StationSettings, LiveWeather, Birds, Cert, Certs, FarmStory, WxBoard, ForecastSettings, Money, MoneyLine, MoneyReceipt, MoneySettings, KindPage, FarmCosts, HtwCard, DocList, FarmDoc, VaultState, SoilTest, LandParcels, TaskBoard, Task, TaskList, TaskSuggestion, TaskParse, CertPlan, HarvestWhy, OfflineAI } from './types'

export type Settings = { address: string; code: string }

const KEY = 'farmstories.settings'

export function loadSettings(): Settings {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) || '{}') as Partial<Settings> & { esriKey?: string }
    const out = { address: s.address ?? 'http://127.0.0.1:8787', code: s.code ?? '' }
    // Satellite pictures used to come from Esri with a key kept here; they are the farm's own now, so the key goes.
    if ('esriKey' in s) localStorage.setItem(KEY, JSON.stringify(out))
    return out
  } catch {
    return { address: 'http://127.0.0.1:8787', code: '' }
  }
}

export function saveSettings(s: Settings): void {
  localStorage.setItem(KEY, JSON.stringify(s))
}

function base(s: Settings): string {
  let a = s.address.trim().replace(/\/+$/, '')
  if (!/^https?:\/\//.test(a)) a = 'http://' + a
  if (!/:\d+$/.test(a)) a += ':8787'
  return a
}

/** A save the farm didn't take. When no page says so itself, App shows it on a card: a change never fails in silence. */
export class NotSaved extends Error {}

async function call<T>(s: Settings, path: string, init: RequestInit = {}): Promise<T> {
  if (!init.method || init.method.toUpperCase() === 'GET') return callOnce<T>(s, path, init)
  try { return await callOnce<T>(s, path, init) } catch (e) { throw new NotSaved((e as Error).message) }
}

async function callOnce<T>(s: Settings, path: string, init: RequestInit): Promise<T> {
  let r: Response | null = null
  // A read that can't reach the farm is asked again for a few seconds: the engine may be starting or restarting (as when
  // the app opens), and a page that gave up at once would stay empty. Saves are never sent twice.
  const read = !init.method || init.method.toUpperCase() === 'GET'
  for (const wait of read ? [500, 1000, 2000, 3000, 4000, 0] : [0]) {
    try {
      r = await fetch(base(s) + path, { ...init, headers: { ...init.headers, 'X-Farm-Code': s.code } })
      break
    } catch {
      if (!wait) throw new Error('Cannot reach the farm. Is `farmstories serve` running on this computer?')
      await new Promise((ok) => setTimeout(ok, wait))
    }
  }
  if (!r) throw new Error('Cannot reach the farm. Is `farmstories serve` running on this computer?')
  if (r.status === 401) throw new Error('The pairing code is not right. Copy it from the serve window.')
  const text = await r.text()
  let body: unknown = {}
  try { body = text ? JSON.parse(text) : {} } catch { if (r.ok) throw new Error('The farm’s answer could not be read. Try again.') }
  if (!r.ok) throw new Error((body as { error?: string }).error || `The farm said ${r.status}`)
  // the engine says which change a save became, so the app can offer "Undo" (see Changes.tsx)
  const cid = r.headers.get('X-Change')
  if (cid) window.dispatchEvent(new CustomEvent<ChangeNote>('farmstories-change', {
    detail: { id: Number(cid), label: decodeURIComponent(r.headers.get('X-Change-Label') || ''), path },
  }))
  return body as T
}

// ---------------------------------------------------------------- where the farm is, and who has synced
export type FarmDevice = {
  uid: string; name: string | null; kind: string | null; app_version: string | null; first_seen: string; last_seen: string
  where: 'computer' | 'server' | null; waiting: number | null; last_sync: string | null
}
export type FarmStatus = {
  where: 'computer' | 'server'; server_url: string | null; handed_at: string | null; back_at: string | null
  backup: { at: string; ok: boolean; error: string | null; stores: string[] | null; failed: string[] | null } | null
  devices: FarmDevice[]; now: string
  // who may see what (engine/farmstories/roles.py): each device's role, the role of one not given any, and the asker's
  waiting_ok?: number
  unsettled?: boolean      // the farm was sent to the server, whose last answer never came
  roles?: { new: 'owner' | 'worker'; devices: Record<string, Role> }; my_role?: Role
}
export type Role = 'owner' | 'manager' | 'worker'
export const farmStatus = (s: Settings) => call<FarmStatus>(s, '/sync/status')
export const renameDevice = (s: Settings, uid: string, name: string) =>
  call<{ ok: boolean }>(s, `/sync/devices/${encodeURIComponent(uid)}/name`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) })
export const setDeviceRole = (s: Settings, uid: string, role: Role) =>
  call<{ new: string; devices: Record<string, Role> }>(s, `/sync/devices/${encodeURIComponent(uid)}/role`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role }) })
export const setNewRole = (s: Settings, role: 'owner' | 'worker') =>
  call<{ new: string; devices: Record<string, Role> }>(s, '/sync/roles/new', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role }) })
// ---------------------------------------------------------------- workers' entries waiting for the owner's OK (docs/ROLES.md)
export type HeldEntry = { uid: string; what: string; line: string; by: string | null; device: string | null; at: string;
  state: 'waiting' | 'approved' | 'sent_back'; reason: string | null; decided_at: string | null; decided_by: string | null;
  media: { name: string; caption?: string | null; taken?: string | null }[]
  /** what the worker entered, as it was sent */
  body: Record<string, unknown> }
export type Approvals = { on: boolean; trusted: string[]; waiting: HeldEntry[]; decided: HeldEntry[] }
/** A photo of an entry that waits, as a blob: it isn't in the farm's media until the entry is approved. */
export const heldPhoto = (s: Settings, uid: string, name: string) =>
  fetch(`${base(s)}/approvals/${encodeURIComponent(uid)}/photo/${encodeURIComponent(name)}`, { headers: { 'X-Farm-Code': s.code } })
    .then((r) => (r.ok ? r.blob() : Promise.reject(new Error('missing'))))
export const getApprovals = (s: Settings) => call<Approvals>(s, '/approvals')
const postOk = <T,>(s: Settings, path: string, body: unknown) =>
  call<T>(s, path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const setApprovals = (s: Settings, body: { on?: boolean; device?: string; trusted?: boolean }) => postOk<Approvals>(s, '/approvals/settings', body)
export const approveEntry = (s: Settings, uid: string) => postOk<Approvals>(s, `/approvals/${encodeURIComponent(uid)}/approve`, {})
/** Discard it: the worker's phone says it was declined, and there is nothing to do again. */
export const declineEntry = (s: Settings, uid: string, reason: string) => postOk<Approvals>(s, `/approvals/${encodeURIComponent(uid)}/decline`, { reason })
export const sendBackEntry = (s: Settings, uid: string, reason: string) =>
  postOk<Approvals>(s, `/approvals/${encodeURIComponent(uid)}/send-back`, { reason })

export const forgetDevice = (s: Settings, uid: string) =>
  call<{ ok: boolean }>(s, `/sync/devices/${encodeURIComponent(uid)}/forget`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })

// ---------------------------------------------------------------- the farm on the server (docs/SELF-HOSTING.md)
export type OutboxItem = { id: string; at: string; method: string; path: string; state: 'waiting' | 'failed'; error: string | null; label: string | null }
export type FarmHome = { where: 'server' | 'computer'; device?: string; name?: string; since?: string; number: number; from?: string }
export type CopyState = {
  mode: 'server'; server: string; online: boolean; copied_at: string | null; server_seen_at: string | null
  busy: string | null; progress: { stage?: string; done?: number; total?: number; files?: number }; error: string | null
  has_copy: boolean; outbox: OutboxItem[]; waiting: number; home: FarmHome | null; computer: string
  moved: { farm: string; how: 'moved' | 'took over'; home: FarmHome } | null
  /** where this computer keeps its copy; the farm's codes, read from the copy (phones use the pairing code) */
  folder?: string; file?: string; computer_code?: string; pairing_code?: string; code_refused?: boolean
  /** changes are made on this computer's copy at once and sent behind the scenes (the server makes the same ids) */
  local_first?: boolean; failed?: number; news_at?: string | null
}
/** The farm's computer code (this computer's own screen only): another computer types it to use the farm on a server. */
export const computerCode = (s: Settings) => call<{ computer_code: string }>(s, '/sync/computer-code')
export const copyState = (s: Settings) => call<CopyState>(s, '/sync/copy/state')
export const copyRefresh = (s: Settings) => call<{ ok: boolean }>(s, '/sync/copy/refresh', { method: 'POST' })
export const outboxDrop = (s: Settings, id: string) => call<{ items: OutboxItem[] }>(s, `/sync/copy/outbox/${id}/drop`, { method: 'POST' })
/** Make this computer the farm's home: the server lets go if it answers, else this copy takes over. */
export const homeTake = (s: Settings, folder: string) =>
  call<{ farm: string; how: 'moved' | 'took over'; home: FarmHome; failed?: number }>(s, '/sync/home/take', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ folder }) })
/** On the computer that is the home: send the farm to the server, which becomes the home again. */
/** The server's last answer never came and it doesn't come back: this computer stays the farm's home. */
export const homeKeep = (s: Settings) => call<{ home: FarmHome }>(s, '/sync/home/keep', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
export const homeSend = (s: Settings) => call<{ home: FarmHome; farm: string }>(s, '/sync/home/send', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })

// ---------------------------------------------------------------- undo for the whole app
export type ChangeNote = { id: number; label: string; path: string }
/** What a change is about, so Recent changes can open it (engine changes.target). */
export type ChangeGo = { open: 'plant'; uid: string } | { open: 'shape'; table: MapTable; uid: string } | { open: 'page'; page: string; uid: string }
export type Change = {
  id: number; at: string; label: string; device: string | null; rows: number; route: string
  state: 'done' | 'undone' | 'redone'; since: string | null; can: 'undo' | 'redo'
  /** the device's name, when the farm knows it ("Ravi's phone") */
  who?: string | null
  go?: ChangeGo | null
}
/** Recent changes, newest first, and what Cmd-Z / Shift-Cmd-Z would do now. */
/** A short mark that moves when a person changes the farm anywhere (a phone's sync, another computer, an undo) or an
 * entry comes in for the owner's OK; not when the weather or a sensor writes. */
export async function farmStamp(s: Settings): Promise<Stamp> {
  const [c, a] = await Promise.all([
    call<{ changes: { id: number }[]; undo: { id: number } | null; redo: { id: number } | null }>(s, '/changes?limit=30'),
    call<{ waiting: unknown[] }>(s, '/approvals').catch(() => ({ waiting: [] })),
  ])
  return { ids: c.changes.map((x) => x.id), rest: [c.undo?.id ?? 0, c.redo?.id ?? 0, a.waiting.length].join('|') }
}
export const listChanges = (s: Settings, limit = 80) =>
  call<{ changes: Change[]; undo: { id: number; label: string } | null; redo: { id: number; label: string } | null }>(s, `/changes?limit=${limit}`)
/** Undo or redo one change from the list, or (id null) the latest. A refusal says why (a later change is in the way). */
export const undoChange = (s: Settings, id: number | null, want: 'undo' | 'redo') =>
  call<{ label: string; kind: 'undo' | 'redo' }>(s, id == null ? `/changes/${want}` : `/changes/${id}/${want}`, { method: 'POST' })

/** The whole farm, live from the engine. Falls back to files in public/farm/ (dev). */
export async function loadFarm(s: Settings): Promise<{ data: FarmData; live: boolean }> {
  if (s.code) return { data: await call<FarmData>(s, '/farm/all.json'), live: true }
  const names = ['areas.geojson', 'lines.geojson', 'spots.geojson', 'plantings.json'] as const
  const parts = await Promise.all(names.map((n) => fetch('/farm/' + n).then((r) => (r.ok ? r.json() : null)).catch(() => null)))
  if (!parts[2]) throw new Error('not connected')
  const data = Object.fromEntries(names.map((n, i) => [n, parts[i]])) as unknown as FarmData
  return { data, live: false }
}

const blobs = new Map<string, Promise<string>>()

/** A photo from the farm's media folder, as a blob URL (needs the code header). */
export function mediaUrl(s: Settings, path: string, live: boolean): Promise<string> {
  if (!live) return Promise.resolve('/farm/' + path)
  const name = baseName(path)
  let p = blobs.get(name)
  if (!p) {
    p = fetch(base(s) + '/farm/media/' + encodeURIComponent(name), { headers: { 'X-Farm-Code': s.code } })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error('missing'))))
      .then((b) => URL.createObjectURL(b))
    blobs.set(name, p)
    p.catch(() => blobs.delete(name))
  }
  return p
}

export async function nameIdeas(s: Settings, planting: string, theme: string, shuffle: number) {
  const q = new URLSearchParams({ planting, shuffle: String(shuffle) })
  if (theme) q.set('theme', theme)
  return call<{ ideas: NameIdea[]; themes: Theme[] }>(s, '/sync/names?' + q.toString())
}

function deviceUid(): string {
  let d = localStorage.getItem('farmstories.device')
  if (!d) {
    d = 'desktop-' + crypto.randomUUID()
    localStorage.setItem('farmstories.device', d)
  }
  return d
}

/** Name one or more plants. Each becomes a "named" moment in that plant's story. */
export async function giveNames(s: Settings, names: { planting: string; label: string | null; name: string }[]) {
  const at = new Date().toISOString().replace(/\.\d+Z$/, 'Z')
  const events = names.map((n) => ({
    uid: crypto.randomUUID(), at, kind: 'named', subject_uid: n.planting, subject_label: n.label, name: n.name,
  }))
  return call(s, '/sync/events', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ device_uid: deviceUid(), events }),
  })
}

// ---------------------------------------------------------------- journal
const json = (body: unknown): RequestInit => ({
  method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Device': deviceUid() }, body: JSON.stringify(body),
})

export const dropEntry = (s: Settings, uid: string) => call<{ events: number; plantings: number; revived: number }>(s, `/journal/${encodeURIComponent(uid)}`, { method: 'DELETE' })
export const getVault = (s: Settings) => call<VaultState>(s, '/vault')
/** The vault's actions. Passwords go only to the farm server on this computer, which keeps none of them. */
export const vaultDo = (s: Settings, act: 'setup' | 'open' | 'lock' | 'recover' | 'password', b: object = {}) =>
  call<VaultState & { recovery_key?: string }>(s, `/vault/${act}`, { method: 'POST', ...json(b) })
export const getDocs = (s: Settings, kind = '', cert = '') => call<DocList>(s, `/docs?kind=${kind}&cert=${cert}`)
export const uploadDoc = (s: Settings, f: File, meta: { kind?: string; title?: string; day?: string; cert_uid?: string; folder?: string; tags?: string[]; source?: string } = {}) => {
  const q = new URLSearchParams({ name: f.name })
  for (const [k, v] of Object.entries(meta)) if (v) q.set(k, Array.isArray(v) ? v.join(',') : v)
  return call<FarmDoc & { duplicate?: boolean }>(s, `/docs/upload?${q}`, { method: 'PUT', body: f })
}
export const readDoc = (s: Settings, uid: string, use: 'auto' | 'claude' | 'local') => call<FarmDoc>(s, `/docs/${uid}/read`, { method: 'POST', ...json({ use }) })
export const acceptDoc = (s: Settings, uid: string, data: unknown) => call<FarmDoc>(s, `/docs/${uid}/accept`, { method: 'POST', ...json({ data }) })
export const throwDoc = (s: Settings, uid: string) => call<FarmDoc>(s, `/docs/${uid}/throw`, { method: 'POST', ...json({}) })
export const getToCheck = (s: Settings) => call<{ papers: FarmDoc[] }>(s, '/docs/to-check')
export const getSoil = (s: Settings) => call<{ tests: SoilTest[] }>(s, '/soil')
export const getLand = (s: Settings) => call<LandParcels>(s, '/land')
export const changeDoc = (s: Settings, uid: string, b: Partial<FarmDoc>) => call<FarmDoc>(s, `/docs/${uid}`, { ...json(b), method: 'PUT' })
export const dropDoc = (s: Settings, uid: string) => call<{ ok: boolean }>(s, `/docs/${uid}`, { method: 'DELETE' })
/** A paper's file, for viewing on this computer. */
export async function docBlob(s: Settings, uid: string): Promise<Blob> {
  const r = await fetch(base(s) + `/docs/${uid}/file`, { headers: { 'X-Farm-Code': s.code } })
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error ?? `The farm said ${r.status}`)
  return r.blob()
}
export type JournalQuery = { from?: string; to?: string; q?: string; starred?: boolean; kind?: '' | 'written' | 'farm'; limit?: number; before?: string; month?: string }
export const getJournal = (s: Settings, f: JournalQuery = {}) =>
  call<Journal>(s, `/journal${qs({ ...f, starred: f.starred ? '1' : undefined })}`)

/** A time on the farm's own clock, with its offset ("2026-12-09T07:30:00+05:30"), so its day never slips to UTC's. */
export function localStamp(d = new Date()): string {
  const off = -d.getTimezoneOffset(), p = (n: number) => String(Math.trunc(Math.abs(n))).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}${off >= 0 ? '+' : '-'}${p(off / 60)}:${p(off % 60)}`
}

/** Saved at once, exactly as written; the farm reads it when it can (unless no AI reads the journal). `at` may be
 * any day and time; `photos` says photos follow, so an entry may be photos alone. */
export const saveEntry = (s: Settings, text: string, o: { uid?: string; at?: string; photos?: boolean; starred?: boolean } = {}) =>
  call<JournalEntry>(s, '/journal', json({ uid: o.uid ?? crypto.randomUUID(), text, at: o.at ?? localStamp(), photos: !!o.photos, starred: !!o.starred }))
/** Change an entry's words, day or star. The earlier words are kept. */
export const changeEntry = (s: Settings, uid: string, b: { text?: string; at?: string; starred?: boolean }) =>
  call<JournalEntry>(s, `/journal/${encodeURIComponent(uid)}`, { ...json(b), method: 'PUT' })
export const entryVersions = (s: Settings, uid: string) =>
  call<{ versions: { text: string; at: string; until: string }[] }>(s, `/journal/${encodeURIComponent(uid)}/versions`)
/** A photo or video in an entry (the file itself as the body). */
export function addEntryMedia(s: Settings, uid: string, f: File, caption = '', taken = ''): Promise<JournalMedia> {
  const q = `name=${encodeURIComponent(f.name || 'photo.jpg')}${caption ? `&caption=${encodeURIComponent(caption)}` : ''}${/^[0-9T:-]{10,19}$/.test(taken) ? `&taken=${taken}` : ''}`
  return call<JournalMedia>(s, `/journal/${encodeURIComponent(uid)}/media?${q}`, { method: 'PUT', body: f, headers: { 'Content-Type': 'application/octet-stream' } })
}
export const readEntryNow = (s: Settings, uid: string) => call<JournalEntry>(s, `/journal/${encodeURIComponent(uid)}/read`, { method: 'POST', ...json({}) })
export const setFarmDays = (s: Settings, b: { on?: boolean; parts?: string[] }) =>
  call<Journal['auto']>(s, '/journal/auto', { ...json(b), method: 'PUT' })
export const fillFarmDays = (s: Settings) => call<{ made: number; changed: number }>(s, '/journal/fill', { method: 'POST', ...json({}) })

export const answerItem = (s: Settings, item: string, option: string, plants?: string[]) =>
  call<JournalEntry>(s, '/journal/answer', json({ item, option, plants }))

export const readWaiting = (s: Settings) => call<{ waiting: number }>(s, '/journal/read', { method: 'POST' })

// ---------------------------------------------------------------- Settings › AI: the farm's switch and the farmer's own key
export type AiKey = { set: boolean; source: 'settings' | 'environment' | 'signin' | 'none'; last4: string; signin?: boolean }
export type AiSettings = {
  on: boolean; key: AiKey; model: string; local_model: string; journal_ai: boolean; on_server?: boolean
  local_models?: string[]; claude_model?: string; models?: { id: string; title: string }[]
}
export const getAi = (s: Settings) => call<AiSettings>(s, '/ai')
export const setAiOn = (s: Settings, on: boolean) => call<AiSettings>(s, '/ai', { ...json({ on }), method: 'PUT' })
export const saveAiKey = (s: Settings, key: string) => call<AiSettings>(s, '/ai/key', { ...json({ key }), method: 'PUT' })
export const forgetAiKey = (s: Settings) => call<AiSettings>(s, '/ai/key', { method: 'DELETE' })
export const testAiKey = (s: Settings) => call<{ ok: boolean; words: string }>(s, '/ai/key/test', json({}))
/** The lines for Claude Desktop's claude_desktop_config.json that start this computer's farm connector (docs/AI.md). */
export const getClaudeDesktopSetup = (s: Settings) => call<{ config: Record<string, unknown> }>(s, '/claude/setup')
/** Open Settings at a section (e.g. 'ai'), from anywhere in the app. */
export const openSettings = (section: string) => window.dispatchEvent(new CustomEvent('farmstories:settings', { detail: section }))

export const setReaderModel = (s: Settings, m: { model?: string; local_model?: string; ai?: boolean }) =>
  call<{ model: string; local_model: string; ai: boolean }>(s, '/journal/model', { ...json(m), method: 'PUT' })

// ---------------------------------------------------------------- who shares the farm, weather, reports
export const getSources = (s: Settings) => call<Sources>(s, '/sources')
export const setSources = (s: Settings, b: Partial<Sources>) => call<Sources>(s, '/sources', { ...json(b), method: 'PUT' })
export const syncSource = (s: Settings, which: 'inaturalist' | 'hearthewild' | 'station' | 'birdnet-go' | 'birdnet-pi') =>
  call<Record<string, number>>(s, `/sources/${which}/sync`, { method: 'POST' })
export const getSightings = (s: Settings, from = '', to = '') =>
  call<Sightings>(s, `/farm/sightings?from=${from}&to=${to || '9999'}`)
export const getKind = (s: Settings, name: string) => call<KindPage>(s, `/farm/kind?name=${encodeURIComponent(name)}`)
export const getHtwCard = (s: Settings, bid: string) => call<HtwCard>(s, `/farm/kind/htw?bid=${encodeURIComponent(bid)}`)
export const getHelpers = (s: Settings, from = '', to = '') => call<Helpers>(s, `/farm/helpers?from=${from}&to=${to}`)
export const getWeather = (s: Settings) => call<FarmWeather>(s, '/farm/weather')
export const getBirds = (s: Settings) => call<Birds>(s, '/birds')
export const setBirds = (s: Settings, b: Partial<Birds>) => call<Birds>(s, '/birds', { ...json(b), method: 'PUT' })
export const getCerts = (s: Settings) => call<Certs>(s, '/certs')
export const markCert = (s: Settings, b: { cert: string; key: string; status: string; evidence?: string; notes?: string }) =>
  call<Certs>(s, '/certs/item', { ...json(b), method: 'PUT' })
export const setCert = (s: Settings, b: Partial<Cert> & { uid: string }) => call<Certs>(s, '/certs/cert', { ...json(b), method: 'PUT' })
export const getStory = (s: Settings) => call<FarmStory>(s, '/story')
export const pickStory = (s: Settings, at: string) => call<FarmStory>(s, '/story/pick', { ...json({ at }), method: 'POST' })
export const forgetStory = (s: Settings, at: string) => call<FarmStory>(s, '/story/forget', { ...json({ at }), method: 'POST' })
export const writeStory = (s: Settings, use: 'auto' | 'claude' | 'local' | 'plain') => call<FarmStory>(s, '/story/write', { ...json({ use }), method: 'POST' })
export const getBoard = (s: Settings) => call<WxBoard>(s, '/weather/board')
export const getForecastSettings = (s: Settings) => call<ForecastSettings>(s, '/forecast')
export const setForecastSettings = (s: Settings, b: Partial<ForecastSettings> & { key?: string }) => call<ForecastSettings>(s, '/forecast', { ...json(b), method: 'PUT' })
export const getMoney = (s: Settings, from = '', to = '') => call<Money>(s, `/expenses?from=${from}&to=${to}`)
export const addMoney = (s: Settings, b: Partial<MoneyLine>) => call<MoneyLine>(s, '/expenses', json(b))
export const changeMoney = (s: Settings, uid: string, b: Partial<MoneyLine>) => call<MoneyLine>(s, `/expenses/${uid}`, { ...json(b), method: 'PUT' })
export const dropMoney = (s: Settings, uid: string) => call<{ deleted: string }>(s, `/expenses/${uid}`, { method: 'DELETE' })
export const addReceipt = (s: Settings, uid: string, f: File) =>
  call<MoneyReceipt>(s, `/expenses/${uid}/receipt?name=${encodeURIComponent(f.name)}`, { method: 'PUT', body: f })
export const dropReceipt = (s: Settings, muid: string) => call<{ deleted: string }>(s, `/expenses/receipt/${muid}`, { method: 'DELETE' })
/** The spreadsheet for a certifier or an accountant, saved by the farm beside the farm file. */
export const saveMoneyCsv = (s: Settings, from = '', to = '') => call<{ saved: string }>(s, `/expenses/export?from=${from}&to=${to}`, { method: 'POST' })
/** The same spreadsheet as a file in the browser. */
export async function moneyCsv(s: Settings, from = '', to = ''): Promise<Blob> {
  const r = await fetch(base(s) + `/expenses.csv?from=${from}&to=${to}`, { headers: { 'X-Farm-Code': s.code } })
  if (!r.ok) throw new Error(`The farm said ${r.status}`)
  return r.blob()
}
export const getMoneySettings = (s: Settings) => call<MoneySettings>(s, '/money')
export const setMoneySettings = (s: Settings, b: { base?: string; display?: string }) => call<MoneySettings>(s, '/money', { ...json(b), method: 'PUT' })
export const getFarmCosts = (s: Settings) => call<FarmCosts>(s, '/farm/costs')
export const getFarmNumbers = (s: Settings) => call<Record<string, number>>(s, '/farm/numbers')
export const setFarmNumbers = (s: Settings, b: object) => call<Record<string, number>>(s, '/farm/numbers', { ...json(b), method: 'PUT' })
export const getStation = (s: Settings) => call<StationSettings>(s, '/station')
export const setStation = (s: Settings, b: Partial<StationSettings>) => call<StationSettings>(s, '/station', { ...json(b), method: 'PUT' })
export const makeStationKey = (s: Settings) => call<{ key: string }>(s, '/station/upload-key', { ...json({}), method: 'POST' })
export const getLive = (s: Settings) => call<LiveWeather>(s, '/station/live')
export const getPlans = (s: Settings) => call<Plans>(s, '/plan')
export const getHarvestWhy = (s: Settings) => call<HarvestWhy>(s, '/harvest/insights')
export const draftPlan = (s: Settings, goals: string[], note: string, use: 'auto' | 'claude' | 'local') =>
  call<Plans>(s, '/plan/draft', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ goals, note, use }) })
export const decidePlan = (s: Settings, uid: string, status: 'accepted' | 'declined' | 'draft') =>
  call<Plans>(s, `/plan/item/${uid}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }) })
export const renamePlan = (s: Settings, uid: string, name: string) => call<Plans>(s, `/plan/${uid}`, { ...json({ name }), method: 'PUT' })
export const copyPlan = (s: Settings, uid: string, name = '') => call<Plans & { made: string }>(s, `/plan/${uid}/copy`, json({ name }))
/** Talk a plan over: the planner answers, or changes the plan's open lines (one step back with undoPlanTalk). */
export const talkPlan = (s: Settings, uid: string, text: string, use: 'auto' | 'claude' | 'local') => call<Plans>(s, `/plan/${uid}/talk`, json({ text, use }))
export const undoPlanTalk = (s: Settings, uid: string) => call<Plans>(s, `/plan/${uid}/talk/undo`, json({}))
export const dropPlan = (s: Settings, uid: string) => call<Plans>(s, `/plan/${uid}`, { method: 'DELETE' })
/** The plan's lines (all not left out, or the ones named) become Planner tasks, due when their season starts. */
export const planToPlanner = (s: Settings, uid: string, items?: string[]) =>
  call<Plans & { added: number; list: string | null }>(s, `/plan/${uid}/planner`, json(items ? { items } : {}))
export const setDesigner = (s: Settings, d: Designer) =>
  call<Designer>(s, '/designer', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) })
export const getNature = (s: Settings) => call<NatureOverview>(s, '/farm/nature')
export const getInat = (s: Settings) => call<InatStats>(s, '/farm/inaturalist')
export type InatFeedItem = { id: string; at: string; added: string; what: string | null; scientific: string | null; group: string | null
  where: 'farm' | 'around'; quality: string | null; observer: string | null; url: string; photo: string | null; photo_credit: string | null }
export type InatFeed = { items: InatFeedItem[]; links: { label: string; url: string }[]; user: string; project: string; checked: string | null; every_min: number; note: string }
export const getInatFeed = (s: Settings, limit = 24) => call<InatFeed>(s, `/farm/inaturalist/feed?limit=${limit}`)
export const getPeriod = (s: Settings, from: string, to: string) => call<Period>(s, `/farm/period?from=${from}&to=${to}`)

/** The year to show the wild life's work for, with its records. This year so far; but in January a year of a few days
 *  says nothing, so the year just finished is shown, when anything was recorded in it. */
export async function workYear(s: Settings, now = new Date()): Promise<{ year: number; period: Period }> {
  const y = now.getFullYear()
  if (now.getMonth() === 0) {
    const last = await getPeriod(s, `${y - 1}-01-01`, `${y}-01-01`)
    if (last.kinds ?? last.species.length) return { year: y - 1, period: last }
  }
  return { year: y, period: await getPeriod(s, `${y}-01-01`, nextDay(localDay(now))) }
}

// ---------------------------------------------------------------- one plant
export type PlantChange = {
  kind?: string; nickname?: string; number?: number; count?: number; variety?: string; planted_on?: string
  /** alive, stressed (alive and looking stressed), planned, dead or removed */
  status?: string; health?: 'Healthy' | 'Stressed'; ended_on?: string; end_reason?: string; source?: string; notes?: string
  shade_tree?: boolean; functions?: string[]; support?: string; mother?: string
  /** for every plant of its kind: its layer, whether it is native, its type (Tree, Shrub, Climber/Vine…) */
  layer?: string; native?: string; form?: string
  checked?: 'here' | 'gone'
}
/** One plant on the plants report. */
export type RegisterPlant = {
  uid: string; kind: string; label: string | null; number: number | null; nickname: string | null; area: string | null
  count: number; status: string; stressed: boolean; health: string | null; health_on: string | null
  planted_on: string | null; ended_on: string | null; variety: string | null; source: string | null; layer: string | null
  to_check: boolean; height_m: number | null; height_on: string | null; last_noted: string | null
  harvests: number; harvest_kg: number; harvest_kg_year: number; harvest_count: number
}
export type PlantRegister = { year: number; plants: RegisterPlant[]; harvest_by_kind: Record<string, { kg: number; count: number; lots: number; kg_year: number }> }
/** A kind to pick as a name is typed: the farm's own (with how many grow) or the plant list's. */
export type KindInfo = { name: string; sci: string | null; form: string | null; layer: string | null; native: string | null; also: string[]; jobs: string[]; note: string | null; growing: number; on_farm: boolean }
export type KindList = { kinds: KindInfo[]; layers: string[]; forms: string[]; native: string[]; jobs: string[] }
export const plantKindList = (s: Settings) => call<KindList>(s, '/plants/kinds')
/** A living plant near a point: a tree for a climber to go up, or the plant a cutting came from. */
export type NearPlant = { uid: string; name: string; nickname: string | null; metres: number; climbers: number }
export const plantsNear = (s: Settings, lon: number, lat: number, any = false) =>
  call<{ plants: NearPlant[] }>(s, `/plants/near?lon=${lon}&lat=${lat}${any ? '&all=1' : ''}`)
/** Take a plant added by mistake off the farm (an undo brings it back). */
export const deletePlant = (s: Settings, uid: string) =>
  call<{ deleted: string; name: string }>(s, `/plants/${encodeURIComponent(uid)}`, { method: 'DELETE' })
/** Every plant, one row each, for the plants report. */
export const plantRegister = (s: Settings, year?: number) =>
  call<PlantRegister>(s, `/plants/register${year ? `?year=${year}` : ''}`)
/** How a group of plants has fared: planted, still growing, died, taken out (or not found), and survival in %. */
export type SurvivalGroup = {
  name?: string; planted: number; growing: number; died: number; taken_out: number; survival: number | null
  first_year: number | null; lost_after_years: number | null; lost_last_year: number
}
/** Survival and trends: plants that died or were taken out still count. */
export type Survival = {
  today: string; kind: string | null; area: string | null; kinds: string[]; areas: string[]
  totals: SurvivalGroup & { not_found: number; undated: number }
  years: { year: number; planted: number; died: number; taken_out: number; growing: number }[]
  cohorts: ({ year: number; planted: number; growing: number; survival: number | null } & Record<string, number | null>)[]
  milestones: number[]
  by_kind: SurvivalGroup[]; by_area: SurvivalGroup[]; by_source: SurvivalGroup[]; by_layer: SurvivalGroup[]
  reasons: { how: 'died' | 'taken out' | 'not found'; reason: string; count: number }[]
  died_by_month: number[]
}
export const plantSurvival = (s: Settings, kind?: string, area?: string) => {
  const q = new URLSearchParams()
  if (kind) q.set('kind', kind)
  if (area) q.set('area', area)
  return call<Survival>(s, `/plants/survival${q.size ? `?${q}` : ''}`)
}
/** Change a plant's details; its story keeps a "changed" moment with each field before and after. */
export const editPlant = (s: Settings, uid: string, b: PlantChange) =>
  call<{ uid: string; changed: string[]; label: string; number: number | null }>(s, `/plants/${encodeURIComponent(uid)}`, { ...json(b), method: 'PUT' })
/** Take a moment added by hand back out of a plant's story (it stays in the file, marked deleted). */
export const removeMoment = (s: Settings, planting: string, event: string) =>
  call<{ removed: string }>(s, `/plants/${encodeURIComponent(planting)}/moments/${encodeURIComponent(event)}`, { method: 'DELETE' })
/** Add a moment to one plant's story: a note, something done or seen, a height (metres), with a photo if given. */
export async function addMoment(s: Settings, m: { planting: string; label: string | null; kind: string; at: string; notes?: string; height_m?: number; health?: 'Healthy' | 'Stressed'; photo?: File | null }) {
  const ext = m.photo ? (m.photo.name.split('.').pop() || 'jpg').toLowerCase().replace('jpeg', 'jpg') : ''
  const media = m.photo ? [{ uid: crypto.randomUUID(), ext }] : []
  const ev = { uid: crypto.randomUUID(), at: m.at, kind: m.kind, subject_uid: m.planting, subject_label: m.label, notes: m.notes || null,
    ...(m.height_m != null ? { height_m: m.height_m } : {}), ...(m.health ? { health: m.health } : {}), media }
  const r = await call<{ accepted: string[]; need_media: string[] }>(s, '/sync/events', json({ device_uid: deviceUid(), events: [ev] }))
  if (m.photo && media.length && r.need_media.includes(`${media[0].uid}.${ext}`))
    await call(s, `/sync/media/${media[0].uid}.${ext}`, { method: 'PUT', body: m.photo })
  return r
}

/** A direct entry, without the journal: the same kind of moment the phone logs. */
export async function logMoment(s: Settings, m: { kind: string; label: string; notes: string; at: string }) {
  const events = [{ uid: crypto.randomUUID(), at: m.at, kind: m.kind, subject_label: m.label || null, notes: m.notes || null }]
  return call(s, '/sync/events', json({ device_uid: deviceUid(), events }))
}

// The planner
export const getTasks = (s: Settings, q: { from?: string; to?: string; list?: string; done?: boolean } = {}) =>
  call<TaskBoard>(s, `/tasks?from=${q.from ?? ''}&to=${q.to ?? ''}&list=${q.list ?? ''}&done=${q.done ? 1 : 0}`)
export const addTask = (s: Settings, b: Partial<Task> & { text?: string; steps?: { text: string; done: boolean }[] }) => call<Task>(s, '/tasks', { method: 'POST', ...json(b) })
export const changeTask = (s: Settings, uid: string, b: Partial<Task> & { steps?: { text: string; done: boolean }[] }) => call<Task>(s, `/tasks/${uid}`, { ...json(b), method: 'PUT' })
export const tickTask = (s: Settings, uid: string, undo = false) => call<{ task: Task; next: Task | null }>(s, `/tasks/${uid}/${undo ? 'undo' : 'done'}`, { method: 'POST', ...json({}) })
export const dropTask = (s: Settings, uid: string) => call<{ ok: boolean }>(s, `/tasks/${uid}`, { method: 'DELETE' })
export const saveTaskList = (s: Settings, b: Partial<TaskList> & { delete?: boolean }) => call<{ lists: TaskList[] }>(s, '/tasks/lists', { method: 'POST', ...json(b) })
export const getSuggested = (s: Settings) => call<{ suggestions: TaskSuggestion[] }>(s, '/tasks/suggested')
export const takeSuggested = (s: Settings, key: string) => call<Task>(s, '/tasks/suggested/take', { method: 'POST', ...json({ key }) })
export const dismissSuggested = (s: Settings, key: string) => call<{ ok: boolean }>(s, '/tasks/suggested/dismiss', { method: 'POST', ...json({ key }) })
export const parseTask = (s: Settings, text: string) => call<TaskParse>(s, `/tasks/parse?text=${encodeURIComponent(text)}`)

// ------------------------------------------------------------------ water
export const getWater = (s: Settings) => call<WaterSummary>(s, '/water')
export const getTerrain = (s: Settings, every = 2) => call<WaterTerrain>(s, `/water/terrain?every=${every}`)
export const levelLine = (s: Settings, lon: number, lat: number, length: number) =>
  call<{ type: 'LineString'; coordinates: [number, number][]; elev_m: number; terrain?: unknown }>(s, `/water/level?lon=${lon}&lat=${lat}&length=${length}`)
export const catchmentAt = (s: Settings, lon: number, lat: number) => call<Catchment>(s, `/water/catchment?lon=${lon}&lat=${lat}`)
export const saveWork = (s: Settings, w: Record<string, unknown>) =>
  w.uid ? call<WaterWork>(s, `/water/works/${w.uid}`, { ...json(w), method: 'PUT' }) : call<WaterWork>(s, '/water/works', json(w))
export const dropWork = (s: Settings, uid: string) => call<{ ok: boolean }>(s, `/water/works/${uid}`, { method: 'DELETE' })
export const addWaterReading = (s: Settings, uid: string, r: { metric: string; value: number; at?: string }) => call<unknown>(s, `/water/works/${uid}/reading`, json(r))
export const saveWaterSettings = (s: Settings, b: Record<string, unknown>) => call<unknown>(s, '/water/settings', { ...json(b), method: 'PUT' })
export const getContourFiles = (s: Settings) => call<{ contours: { doc_uid: string; title: string; lines: number; low: number; high: number; unit: string; interval: number | null }[]; files: { uid: string; title: string; name: string; contours?: boolean | null; lines?: number; low?: number; high?: number; unit?: string; same_as?: string | null }[] }>(s, '/water/contours')
export const drawContours = (s: Settings, uid: string) => call<unknown>(s, `/water/contours/${uid}`, { method: 'POST' })
export const dropContours = (s: Settings, uid: string) => call<unknown>(s, `/water/contours/${uid}`, { method: 'DELETE' })
export const getContourGeo = (s: Settings, uid: string) => call<GeoJSON.FeatureCollection>(s, `/water/contours/${uid}`)

// ------------------------------------------------------------------ certification plans
export const getCertPlan = (s: Settings, cert: string, key: string) => call<CertPlan>(s, `/certs/plan?cert=${encodeURIComponent(cert)}&key=${encodeURIComponent(key)}`)
export const adoptCertPlan = (s: Settings, cert: string, key: string, options: string[]) => call<CertPlan>(s, '/certs/plan/adopt', json({ cert, key, options }))
export const certPlanIdeas = (s: Settings, cert: string, key: string) => call<CertPlan>(s, '/certs/plan/ideas', json({ cert, key }))
export const forgetCertIdea = (s: Settings, cert: string, key: string, option: string) => call<CertPlan>(s, '/certs/plan/forget', json({ cert, key, option }))

// ------------------------------------------------------------------ the long view of the weather
export const getRainHistory = (s: Settings) => call<import('./types').RainHistory>(s, '/weather/history')
export const setUseOnline = (s: Settings, online: boolean) => call<{ online: boolean }>(s, '/weather/online', { ...json({ online }), method: 'PUT' })
export const getSeasons = (s: Settings) => call<import('./types').SeasonInsight>(s, '/seasons')

// ------------------------------------------------------------------ the Planner's assistant
type Chat = { messages: import('./types').AssistantMessage[] }
export const getChat = (s: Settings) => call<Chat>(s, '/assistant')
export const sendChat = (s: Settings, text: string) => call<Chat>(s, '/assistant', json({ text }))
export const answerProposal = (s: Settings, msg: number, idx: number, accept: boolean) => call<Chat>(s, '/assistant/apply', json({ msg, idx, accept }))
export const forgetChat = (s: Settings) => call<Chat>(s, '/assistant/forget', json({}))

// ------------------------------------------------------------------ email alerts
export type MailSettings = { host: string; port: number; security: 'ssl' | 'starttls'; user: string; sender: string; to: string[]; hour: number
  kinds: Record<string, boolean>; kind_labels: Record<string, string>; on: boolean; has_password: boolean; last: { at: string; subject: string } | null }
export const getMail = (s: Settings) => call<MailSettings>(s, '/mail')
export const saveMail = (s: Settings, b: Partial<MailSettings> & { password?: string; forget_password?: boolean }) => call<MailSettings>(s, '/mail', { ...json(b), method: 'PUT' })
export const testMail = (s: Settings) => call<{ sent: boolean }>(s, '/mail/test', json({}))

// ------------------------------------------------------------------ the guideline watcher
export type GuideChange = { i: number; std: string; title: string; url: string; seen_on: string; state: 'new' | 'seen'; added: number; gone: number; sample_added: string[]; sample_gone: string[]; section?: string; subjects?: string[]; summary?: string }
export type GuideStatus = { checked_on: string | null; sources: { std: string; title: string; url: string; checked_on: string | null; since: string | null; error: string | null; sections?: { key: string; title: string; since?: string; lines?: number }[] }[]; changes: GuideChange[] }
export const getGuides = (s: Settings) => call<GuideStatus>(s, '/certs/guidelines')
export const checkGuides = (s: Settings) => call<GuideStatus>(s, '/certs/guidelines/check', json({}))
export const seenGuide = (s: Settings, i: number) => call<GuideStatus>(s, '/certs/guidelines/seen', json({ i }))

// ------------------------------------------------------------------ the yearly inspection (PGS-India Format-9)
export type InspState = 'ok' | 'check' | 'fault'
export type InspItem = { key: string; what: string; advice: string; level: 'major' | 'minor'; auto: boolean; state: InspState | null; evidence: string | null; marked: boolean; cleared: boolean }
export type InspSubject = { n: number; key: string; title: string; state: InspState; level: 'major' | 'minor'; worst: 'major' | 'minor' | null; items: InspItem[];
  mark: { status?: string | null; other?: string | null; notes?: string | null; by?: string; on?: string }; plan: { uid: string; title: string; due: string | null; status: string; done_at: string | null }[] }
export type InspSigned = { inspector: string; org: string | null; on: string; result: 'pass' | 'minor' | 'major' | null; notes: string | null }
export type InspAlert = { i: number; year: number; subject: string; n: number; title: string; faults: string[]; level: 'major' | 'minor'; seen_on: string; state: 'new' | 'seen' }
export type Inspection = { year: number; form: string; subjects: InspSubject[]; counts: Record<InspState, number>; verdict: 'ready' | 'confirm' | 'minor' | 'major';
  signed: InspSigned | null; years: number[]; area_ha: number | null; rule: string; alerts?: InspAlert[] }
export type DiaryEntry = { on: string; kind: string; what: string; notes: string; where: string | null; qty: string | null; sold?: string | null }
export type Diary = { year: number; made_on: string; cert: { name: string; body: string | null; number: string | null; status: string | null; certified_on: string | null; expires_on: string | null; scope: string | null } | null;
  area_ha: number | null; area_from?: string | null; harvest_kg?: number; alive: number; kinds: number; months: { month: string; entries: DiaryEntry[] }[]; entries: number; inputs: DiaryEntry[];
  bought: { on: string; what: string; category: string; supplier: string | null; qty: string | null; organic: number | null }[]; material: { what: string; n: number }[];
  harvests: DiaryEntry[]; sold: { on: string; what: string; qty: string | null }[]; checklist: Inspection; flags: { at: string; word: string; what: string; words: string }[] }
export const getInspection = (s: Settings, year?: number) => call<Inspection>(s, '/inspection' + (year ? `?year=${year}` : ''))
export const markInspection = (s: Settings, body: Record<string, unknown>) => call<Inspection>(s, '/inspection/mark', json(body))
export const signInspection = (s: Settings, body: Record<string, unknown>) => call<Inspection>(s, '/inspection/sign', json(body))
export const seenInspection = (s: Settings, i: number) => call<{ alerts: InspAlert[] }>(s, '/inspection/seen', json({ i }))
export const getDiary = (s: Settings, year: number) => call<Diary>(s, `/inspection/diary?year=${year}`)

// ------------------------------------------------------------------ the farm's location
export type FarmLocation = { lat: number | null; lon: number | null; alt_m: number | null; source: 'typed' | 'map' | null;
  typed: { lat: number; lon: number; alt_m: number | null; set_on: string } | null; map: { lat: number; lon: number } | null; map_km?: number; refetch?: boolean
  /** the farm's clock: a zone name or offset; null until set (the farm then keeps India's clock) */
  timezone: string | null; offset: string }
/** This computer's own time zone, the first choice for a farm that has none. */
export const localZone = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || '' } catch { return '' } }
export const getLocation = (s: Settings) => call<FarmLocation>(s, '/farm/location')
/** The farm's phones show lengths as this computer does, unless one chooses for itself. */
export const shareLength = (s: Settings, length: 'm' | 'ft') => call<{ length: string }>(s, '/farm/units', { ...json({ length }), method: 'PUT' })
export const saveLocation = (s: Settings, body: Record<string, unknown>) => call<FarmLocation>(s, '/farm/location', { ...json(body), method: 'PUT' })

// ------------------------------------------------------------------ the working registers (book.py) and their sums (farmwork.py)
export type BookKind = 'assets' | 'harvest_lots' | 'stock_items' | 'stock_moves' | 'nursery_batches' | 'workers' | 'work_days' | 'irrigation_runs' | 'budgets' | 'soil_tests' | 'water_tests' | 'fertility_inputs'
  | 'animal_groups' | 'animal_events' | 'compost_batches' | 'compost_logs' | 'water_links'
export type BookRow = { uid: string; updated_at?: string; attrs?: Record<string, unknown>; [k: string]: unknown }
export type BookList = { kind: BookKind; label: string; rows: BookRow[]; fields: Record<string, { type: string; required: boolean; choices: string[] | null }> }
export type Places = { areas: { uid: string; name: string; layer: string; ha: number }[]; crops: string[]; species: { uid: string; name: string }[]
  zones: { uid: string; name: string; flow_lph: number | null }[]; lines: { uid: string; name: string }[]; pumps: { uid: string; name: string }[]
  workers: { uid: string; name: string; day_wage: number | null }[]; stock: { uid: string; name: string; unit: string | null }[]
  mothers: { uid: string; name: string }[]; plants?: { uid: string; name: string; kind: string; area_uid: string | null }[]; categories: { expense: string[]; sale: string[] }
  groups: { uid: string; name: string; kind: string }[]; waters: { uid: string; name: string; layer: string }[] }
const qs = (q: Record<string, string | number | undefined | null>) => {
  const p = Object.entries(q).filter(([, v]) => v != null && v !== '').map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')
  return p ? `?${p}` : ''
}
export const getBook = (s: Settings, kind: BookKind, from?: string, to?: string) => call<BookList>(s, `/book/${kind}${qs({ from, to })}`)
export const addBook = (s: Settings, kind: BookKind, body: Record<string, unknown>) => call<BookRow>(s, `/book/${kind}`, { ...json(body), method: 'POST' })
export const changeBook = (s: Settings, kind: BookKind, uid: string, body: Record<string, unknown>) => call<BookRow>(s, `/book/${kind}/${uid}`, { ...json(body), method: 'PUT' })
export const dropBook = (s: Settings, kind: BookKind, uid: string) => call<{ removed: string }>(s, `/book/${kind}/${uid}`, { method: 'DELETE' })
/** A place found by name for the map (GET /places/search, OpenStreetMap's Nominatim; only the words leave this computer). */
export type Place = { name: string; lat: number; lon: number; kind: string; bbox?: [number, number, number, number] }
export const searchPlaces = (s: Settings, q: string) =>
  call<{ places: Place[] }>(s, '/places/search?' + new URLSearchParams({ q }).toString()).then((r) => r.places)

/** What to grow, area by area (GET /soil/advice), and fetching the public soil map's estimate (POST /soil/estimate). */
export const getSoilAdvice = <T,>(s: Settings) => call<T>(s, '/soil/advice')
export const fetchSoilEstimate = <T,>(s: Settings) => call<T>(s, '/soil/estimate', { method: 'POST' })
export const getWork = <T,>(s: Settings, what: string, q: Record<string, string | number | undefined | null> = {}) => call<T>(s, `/work/${what}${qs(q)}`)
export const plantOut = (s: Settings, uid: string, body: Record<string, unknown>) => call<unknown>(s, `/work/nursery/${uid}/plant`, { ...json(body), method: 'POST' })
export const setPipe = (s: Settings, uid: string, body: Record<string, unknown>) => call<unknown>(s, `/work/pipes/${uid}`, { ...json(body), method: 'PUT' })
/** A new pipeline, zone or valve: the farm puts a placeholder in the middle of the map, to be drawn where it really is. */
export const addPipe = (s: Settings, body: Record<string, unknown>) => call<{ added: string; table: MapTable }>(s, '/work/pipes', json(body))
export const dropPipe = (s: Settings, uid: string) => call<unknown>(s, `/work/pipes/${uid}`, { method: 'DELETE' })
export type RecordMedia = { uid: string; name: string; kind: 'photo' | 'video' | 'document'; caption: string | null; taken_at?: string | null }
/** A photo or video for any record (body = the file). */
export async function addBookMedia(s: Settings, kind: BookKind, uid: string, f: File, caption = ''): Promise<RecordMedia> {
  const q = `name=${encodeURIComponent(f.name)}${caption ? `&caption=${encodeURIComponent(caption)}` : ''}`
  return call<RecordMedia>(s, `/book/${kind}/${uid}/media?${q}`, { method: 'PUT', body: f, headers: { 'Content-Type': 'application/octet-stream' } })
}
export const dropBookMedia = (s: Settings, muid: string) => call<{ removed: string }>(s, `/book/media/${muid}`, { method: 'DELETE' })

// Backups: an encrypted copy of the farm in a folder a cloud app syncs.
export type BackupKind = 'photos' | 'videos' | 'docs' | 'vault'
export type BackupSettings = {
  folder: string | null; every: 'off' | 'daily' | 'weekly'; keep: number; photos: boolean; videos: boolean; docs: boolean; vault: boolean
  password_set: boolean; next: string | null
  status: { last_ok?: string; last_try?: string; running?: boolean; error?: string | null; progress?: { stage?: string; done?: number; total?: number }; file?: string; bytes?: number; has?: string[]; counts?: Record<string, number>; removed?: string[] }
  sizes: Record<'farm' | BackupKind, { files: number; bytes: number }>
  suggested: { name: string; path: string }[]
  backups: { file: string; bytes: number; made: string | null; has: string[] | null }[]
}
export type SolarDay = { inverter: string; day: string; source: string; readings: number; from: string; to: string; hours: number; pv_kwh: number; out_kwh: number; pv_peak_w: number; batt_min: number | null; batt_max: number | null; modes: string[] }
export type SolarSource = { source: string; label: string; readings: number; first: string; last: string; imported: string | null }
export type SolarSummary = { readings: number; inverters: string[]; days: SolarDay[]; whole_days: number; avg_pv_kwh: number | null; how: string
  totals: { day: string; pv_kwh: number; out_kwh: number; hours: number; inverters: number; rain_mm: number | null; t_max: number | null; t_min: number | null; full_at: string | null
    sun?: number | null; sky?: 'sunny' | 'partly' | 'cloudy' | null; sun_mj?: number | null }[]
  full_pct: number; sunny_pct?: number; cloudy_pct?: number
  marks: { inverter: string; start: string; end: string; label: string }[]
  sources: SolarSource[]; solar_assistant: { names: Record<string, string>; matched_by: string | null } | null }
export type SolarBackup = { file: string; weeks: number; readings: number; added: number; from: string | null; to: string | null; by_inverter: Record<string, number> }
export type SolarImport = { files: number; readings: number; added: number; by_inverter: Record<string, number>; cut_short: { file: string; inverter: string; from: string; to: string }[]; backups: SolarBackup[]; summary: SolarSummary }
export type SolarReading = { t: string; pv_w: number | null; out_w: number | null; batt_pct: number | null; batt_v: number | null; mode: string | null }
export type SolarDayDetail = { day: string; inverters: Record<string, SolarReading[]>; sources: Record<string, string>; together: { t: string; pv_w: number; out_w: number; batt_pct: number | null }[] }
export const getSolar = (s: Settings) => call<SolarSummary>(s, '/solar')
export const getSolarDay = (s: Settings, d: string) => call<SolarDayDetail>(s, `/solar/day?d=${d}`)
export const importSolar = (s: Settings, folder: string) => call<SolarImport>(s, '/solar/import', json({ folder }))
export type HarvestCalc = {
  surface: string; coeff: number; area_m2: number; tank_l: number; use_l_day: number; flush_mm: number; normal_year_mm: number
  parts: { name: string | null; m2: number; surface: string; label: string; coeff: number }[]
  could_catch_year_l: number; use_year_l: number; steady_l_day: number; covered_pct: number; rain_from: string; how: string
  record: { from: string; to: string; days: number }
  years: { year: number; rain_mm: number; could_catch_l: number; caught_l: number; used_l: number; overflow_l: number; short_l: number; covered_pct: number; partial: boolean }[]
  monthly: { month: string; rain_mm: number; shed_l: number; used_l: number; short_l: number }[]
  sizes: { target: number; tank_l: number | null }[]
  level: { day: string; l: number }[]
  surfaces: Record<string, { label: string; coeff: number }>
}
export const harvestCalc = (s: Settings, b: { area_m2: number; surface: string; tank_l: number; use_l_day: number; roofs?: string[] }) =>
  call<HarvestCalc>(s, '/water/harvest', json(b))
export const getBackup = (s: Settings) => call<BackupSettings>(s, '/backup')

// ---------------------------------------------------------------- farmOS: bring a farm's history across, once
export type FarmOSStatus = {
  state: 'idle' | 'running' | 'done' | 'failed'; step?: string; error?: string; started?: string; finished?: string
  report?: {
    lines: [number, string][]; new_plants: string[]; new_plants_total?: number; files_missing?: number
    date_differs: { kind: string; plant?: string; map: string; farmos: string }[]; date_differs_total?: number
  }
  previous: { url: string; user: string }
  time_zone_set?: boolean; on_server?: boolean
}
export const getOfflineAI = (s: Settings) => call<OfflineAI>(s, '/journal/offline-ai')
/** Download one model through Ollama: only after the farmer said yes to the size and the data use. */
export const pullModel = (s: Settings, model: string, update = false) =>
  call<OfflineAI['pull']>(s, '/journal/offline-ai/pull', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model, confirm: true, update }) })
/** Remove an installed model: only after the farmer said yes. */
export const deleteModel = (s: Settings, model: string) =>
  call<{ deleted: string }>(s, '/journal/offline-ai/delete', json({ model, confirm: true }))
/** Look for newer versions now ({check: true}) or set whether they're fetched by themselves ({auto}). */
export const modelUpdates = (s: Settings, b: { check?: boolean; auto?: boolean }) => call<OfflineAI>(s, '/journal/offline-ai/updates', json(b))
export const getFarmOS = (s: Settings) => call<FarmOSStatus>(s, '/import/farmos')
export const startFarmOS = (s: Settings, url: string, username: string, password: string) =>
  call<FarmOSStatus>(s, '/import/farmos', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ url, username, password }) })
export const saveBackup = (s: Settings, b: Partial<BackupSettings> & { password?: string }) => call<BackupSettings>(s, '/backup', { ...json(b), method: 'PUT' })
export const runBackup = (s: Settings) => call<{ started: boolean }>(s, '/backup/run', { method: 'POST', ...json({}) })
export const checkBackup = (s: Settings, file: string, password?: string) => call<{ ok: boolean; bytes: number; made: string; has: string[] }>(s, '/backup/check', { method: 'POST', ...json({ file, password }) })
export const restoreBackup = (s: Settings, file: string, password?: string) => call<{ folder: string; farm_file: string; files: number; made: string; has: string[] }>(s, '/backup/restore', { method: 'POST', ...json({ file, password }) })

// ------------------------------------------------------------------ the biodiversity meter
export type BioPart = { key: string; label: string; about: string; score: number | null; why?: string; detail?: string; value?: number
  roles?: { role: string; label: string; species: number; of: number; score: number }[] }
export type BioMeter = { day: string; index: number | null; band: string | null; measured: number; parts: BioPart[] }
export type BioPoint = { day: string; index: number | null; measured: number; birds: number | null; roles: number | null
  balance: number | null; trees: number | null; wildlife: number | null }
export type BioHistory = {
  now: BioMeter; points: BioPoint[]; first: string; last: string; since: string
  change: { from: string; to: string; points: number; on: string[]; word: 'up' | 'down' | 'steady' } | null
  refs: { birds: number; roles: Record<string, number>; trees: number; layers: number; native_share: number; wildlife: number; min_listening_days: number }
  parts: { key: string; label: string; about: string }[]; bands: { from: number; word: string }[]
  how: string; sources: { title: string; url: string | null }[]; wording: string
}
export const getBiodiversity = (s: Settings, from = '', to = '') =>
  call<BioHistory>(s, `/farm/biodiversity?from=${from}&to=${to}`)

// ------------------------------------------------------------------ the web of life and the nature score
export type WebNode = { id: string; label: string; about: string; found: boolean; kinds: number | null; note: string
  depth: number; ref: number; names: string[]; more: number; unnamed: number; hint: string | null }
export type WebLink = { from: string; to: string; verb: string; working: boolean; strength: number; grade: 'strong' | 'growing' | 'thin' | 'missing' }
export type FarmWeb = {
  from: string; to: string; nodes: WebNode[]; links: WebLink[]; wording: string
  connected: { working: number; of: number; strong: number; score: number; found: number; parts: number
    weakest: { from: string; to: string; verb: string; grade: WebLink['grade'] }[] }
}
export type ScoreSub = { key: string; label: string; score: number | null; note: string }
export type ScorePart = { key: 'biodiversity' | 'web' | 'positive'; label: string; score: number | null; note: string
  band?: string | null; word?: string; status?: string; parts?: (BioPart | ScoreSub)[] }
export type NatureScore = { day: string; score: number | null; band: string | null; parts: ScorePart[]; web: FarmWeb; wording: string }
export const getWeb = (s: Settings) => call<FarmWeb>(s, '/farm/web')
export const getNatureScore = (s: Settings) => call<NatureScore>(s, '/farm/score')

// ------------------------------------------------------------------ the land over time (Sentinel-2)
export type SatScene = {
  key: string; date: string; scene: string; season: string | null; monthly?: boolean; cloud: number
  ndvi: number | null; ndvi_around: number | null; green: number | null; green_around: number | null
  picture: string; greenness: string
}
export type SatFinding = { season: string; first: string; last: string; green_from: number; green_to: number; text: string }
export type Satellite = {
  scenes: SatScene[]; window: { w: number; h: number; res: number } | null; outline: [number, number][][]
  corners: [number, number][] | null
  checked: string | null; attribution: string; seasons: Record<string, string>; findings: SatFinding[]
  state: { busy: boolean; step: string | null; problem: string | null; last: { added: number; scenes: number } | null }
}
export const getSatellite = (s: Settings) => call<Satellite>(s, '/farm/satellite')
export const updateSatellite = (s: Settings) => call<Satellite['state']>(s, '/farm/satellite/update', { method: 'POST' })
const satBlobs = new Map<string, Promise<string>>()
/** A kept satellite picture, as a blob URL (the server needs the pairing code). */
export function satelliteImage(s: Settings, name: string): Promise<string> {
  let p = satBlobs.get(name)
  if (!p) {
    p = fetch(base(s) + '/farm/satellite/img/' + encodeURIComponent(name), { headers: { 'X-Farm-Code': s.code } })
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error('missing'))))
      .then((b) => URL.createObjectURL(b))
    satBlobs.set(name, p)
    p.catch(() => satBlobs.delete(name))
  }
  return p
}

// ------------------------------------------------------------------ the farm map: drawing and editing
export type MapTable = 'areas' | 'lines' | 'spots'
export type ShapeRef = { table: MapTable; uid: string }
export type Geom = { type: 'Polygon'; coordinates: number[][][] } | { type: 'LineString'; coordinates: number[][] } | { type: 'Point'; coordinates: number[] }
export type FieldDef = { key: string; label: string; type: 'text' | 'number' | 'choice' | 'date' | 'yesno'; choices?: string[]; unit?: string }
export type MapShape = {
  uid: string; table: MapTable; layer: string; name: string | null; notes: string | null; parent_uid?: string | null; area_uid?: string | null
  attrs: Record<string, unknown> & { fields?: Record<string, string | number | boolean>; planned?: boolean; height_m?: number; made_on?: string }
  geometry: Geom | null; deleted_at: string | null; created_at: string; updated_at: string
}
export type ShapeVersion = { uid: string; at: string; why: string; layer: string | null; name: string | null; drawn: boolean; was_removed: boolean; area_m2?: number; perimeter_m?: number; length_m?: number }
export type InsidePlant = { uid: string; label: string | null; nickname: string | null; status: string; kind: string | null }
export type ShapeInfo = {
  shape: MapShape; size: { area_m2?: number; perimeter_m?: number; length_m?: number }; history: ShapeVersion[]; fields: FieldDef[]
  warnings: string[]; inside: { plants: number; planned: number; kinds: [string, number][]; list: InsidePlant[] } | null
  part_of: { uid: string; name: string | null; layer: string; m2: number | null }[]; parent?: string | null; record_m2: number | null
}
export type AreaRow = {
  uid: string; layer: string; name: string | null; parent: string | null; parent_chosen: boolean; drawn: boolean; m2: number | null
  perimeter_m: number | null; record_m2: number | null; planned: boolean; share: number | null; plants: number; planned_plants: number
  kinds: [string, number][]; parts_m2: number | null; free_m2: number | null; overlay: boolean
}
export type AreaTree = {
  areas: AreaRow[]; totals: { layer: string; count: number; drawn: number; m2: number; plants: number }[]
  farm: { m2: number | null; from: 'boundary' | 'plots' | null; record_m2: number | null; plants: number }
  not_drawn: { uid: string; layer: string; name: string | null }[]
}
export type Kinds = Record<MapTable, { value: string; label: string }[]>
export type TimeSpan = { uid: string; table: MapTable; layer: string; name: string | null; from: string | null; to: string | null; planned: boolean; geometry: Geom }

export const mapKinds = (s: Settings) => call<Kinds>(s, '/map/kinds')
export const mapAreas = (s: Settings) => call<AreaTree>(s, '/map/areas')
export const mapTimeline = (s: Settings) => call<{ spans: TimeSpan[] }>(s, '/map/timeline')
export const shapeInfo = (s: Settings, r: ShapeRef) => call<ShapeInfo>(s, `/map/shape/${r.table}/${encodeURIComponent(r.uid)}`)
export type ShapeSave = Partial<{ table: MapTable; uid: string; layer: string; name: string | null; notes: string | null; parent_uid: string | null
  geometry: Geom; how: string; planned: boolean; height_m: number | null; made_on: string | null; fields: Record<string, unknown>; why: string }>
export const saveShape = (s: Settings, b: ShapeSave) => call<MapShape>(s, '/map/shapes', json(b))
/** Groves worked out by the farm's computer (nothing is saved): from the plants standing together, or the land cut by
 *  height. `replace`: old groves being redone, whose plants may be grouped again. */
export type GroveSuggestion = {
  by: 'plants' | 'land'; terrain: 'drone' | 'glo30' | 'tiles' | null; why?: string; can_by_land: boolean; alone: number
  groves: { name: string; notes: string; geometry: Geom; count: number; m2: number; low_m: number | null; high_m: number | null; slope_pct: number | null; faces: string | null }[]
  old_groves: { uid: string; name: string | null; grove_like: boolean; replaced: boolean }[]
}
export const suggestGroves = (s: Settings, by: 'plants' | 'land', replace: string[]) =>
  call<GroveSuggestion>(s, `/map/groves?by=${by}&replace=${replace.map(encodeURIComponent).join(',')}`)
export const removeShape = (s: Settings, r: ShapeRef) => call<{ removed: string }>(s, `/map/shapes/${r.table}/${encodeURIComponent(r.uid)}`, { method: 'DELETE' })
export const revertShape = (s: Settings, r: ShapeRef, version: string) =>
  call<MapShape>(s, `/map/shapes/${r.table}/${encodeURIComponent(r.uid)}/revert`, json({ version }))
export const splitArea = (s: Settings, uid: string, line: Geom) =>
  call<{ kept: string; new: string; kept_m2: number; new_m2: number }>(s, '/map/split', json({ uid, line }))
export const mergeAreas = (s: Settings, uids: string[], geometry: Geom) =>
  call<{ kept: string; removed: string[]; m2: number }>(s, '/map/merge', json({ uids, geometry }))
export type NewPlantBody = {
  lon: number; lat: number; species: string; planted_on?: string; notes?: string; count?: number; how?: string
  variety?: string; source?: string; nickname?: string; height_m?: number; health?: 'Healthy' | 'Stressed'
  /** the tree it climbs; "none" in support: no tree (otherwise a climber goes up the nearest free one) */
  support_uid?: string; support?: 'none'; mother_uid?: string
}
export const plantHere = (s: Settings, b: NewPlantBody) =>
  call<{ planting_uid: string; spot_uid: string; label: string; number: number | null; area_uid: string | null; support_uid: string | null }>(s, '/map/plant', json(b))
export const getFields = (s: Settings, layer: string) => call<{ fields: FieldDef[] }>(s, `/map/fields/${encodeURIComponent(layer)}`)
export const setFields = (s: Settings, layer: string, fields: FieldDef[], geometry: string) =>
  call<{ fields: FieldDef[] }>(s, `/map/fields/${encodeURIComponent(layer)}`, { ...json({ fields, geometry }), method: 'PUT' })
/** An outline found in a KML, KMZ, GeoJSON or DXF file. `survey_like`: its name looks like a survey number (private). */
export type FileOutline = { name: string | null; survey_like: boolean; geometry: Geom; area_m2: number; perimeter_m: number; huge: boolean }
/** The outlines in a boundary file (the file is the body). Only read: nothing is kept until one is saved with saveShape. */
/** A surveyor's drawing (DXF) in their own grid: its closed shapes in metres, for the map to place (map/Placer.tsx). */
export type LocalDrawing = { unit: string; shapes: { name: string | null; ring: number[][]; area_m2: number }[]; lines: number[][][]; size_m: number[] }
export const readOutlines = (s: Settings, f: File) =>
  call<{ outlines: FileOutline[]; notes: string[]; local?: undefined } | { local: LocalDrawing; notes: string[]; outlines?: undefined }>(s, `/map/outlines?name=${encodeURIComponent(f.name || 'boundary.kml')}`,
    { method: 'POST', body: f, headers: { 'Content-Type': 'application/octet-stream' } })
/** Karnataka only: a survey number's outline from K-GIS. Sends the farm's place (or lat/lon, the middle of the map)
 * and the survey number to K-GIS, so it is asked only on a button that says so. */
export const findSurveyKgis = (s: Settings, b: { survey: string; lat?: number; lon?: number }) =>
  call<{ outlines: FileOutline[]; notes: string[]; survey: string; village: { village: string | null; hobli: string | null; taluk: string | null; district: string | null } }>(s, '/map/kgis', json(b))
export const exportMap = (s: Settings, name: string, ext: 'csv' | 'geojson', text: string) =>
  call<{ saved: string }>(s, '/map/export', json({ name, ext, text }))

// ---------------------------------------------------------------- switches: valves, motors and lights through Home Assistant
export type ControlDevice = {
  uid: string; name: string; layer: string; entity: string; domain: string; can_switch: boolean; timed: boolean
  state: string | null; on: boolean; unit: string | null; since: string | null
  timer: { since: string; by: string; minutes: number | null; until: string | null } | null
  fills?: string[] | null   // a motor: the tanks it fills
}
export type ControlLog = { at: string; what: 'on' | 'off'; spot: string; name: string; by: string; ok: boolean; words: string }
export type Controls = {
  url: string; has_token: boolean; on: boolean; error: string | null
  pretend?: boolean   // a demo farm's pretend switches: nothing real is switched
  mqtt?: boolean; user?: string; connected?: boolean; broker_error?: string | null   // straight to an MQTT broker
  devices: ControlDevice[]; places: { uid: string; name: string; layer: string }[]; log: ControlLog[]
  schedules?: ControlSchedule[]
  notes?: string[]    // a tank full or nearly empty
  tanks?: { uid: string; name: string }[]
}
export type ControlSchedule = {
  uid: string; spot: string; name: string; layer: string | null; at: string; minutes: number | null
  every_days: number; skip_rain: boolean; on: boolean; last: string | null
}
export type ZoneRun = {
  uid: string; name: string; valve: string | null; spot: string | null; linked: boolean; flow_lph: number
  plants: number; need_l_day: number; every_days: number; litres: number; minutes: number
  soil_pct: number | null; skip: boolean; why: string | null   // a soil probe in the zone says it is still wet
}
export type Watering = { zones: ZoneRun[]; rain_2d_mm: number | null; skip: boolean; why: string | null; how: string }
export type HaEntity = { entity: string; name: string; state: string; domain: string; unit: string | null; can_switch: boolean }
const postJson = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Device-Name': 'This computer' }, body: JSON.stringify(body) })
export const getControls = (s: Settings) => call<Controls>(s, '/controls')
export const haEntities = (s: Settings) => call<{ entities: HaEntity[] }>(s, '/controls/entities')
export const saveControlSettings = (s: Settings, url: string, token: string, user = '') =>
  call<{ url: string; has_token: boolean; on: boolean }>(s, '/controls/settings', postJson({ url, token, user }))
export const linkControl = (s: Settings, spot: string, entity: string | null) => call<unknown>(s, '/controls/link', postJson({ spot, entity }))
export const setFills = (s: Settings, motor: string, tank: string | null) => call<{ fills: string[] }>(s, '/controls/fills', postJson({ motor, tank }))
export const controlWatering = (s: Settings) => call<Watering>(s, '/controls/watering')
export const saveSchedule = (s: Settings, b: Partial<ControlSchedule> & { delete?: boolean }) =>
  call<{ schedules: ControlSchedule[] }>(s, '/controls/schedule', postJson(b))
export const switchControl = (s: Settings, spot: string, on: boolean, minutes?: number) =>
  call<{ uid: string; state: string | null; on: boolean }>(s, '/controls/switch', postJson({ spot, on, minutes }))

// ---------------------------------------------------------------- the farm assistant (talk.py) and WhatsApp (whatsapp.py)
export type TalkDraft = { kind: 'note' | 'expense' | 'work' | 'harvest' | 'done' | 'switch'; line: string; state: 'draft' | 'saved' | 'held' | 'dropped' | 'failed'; error?: string }
export type TalkMessage = { id?: number; role: 'person' | 'assistant'; text: string; at: string; by?: string; heard?: { lang: string | null; by: string }; drafts?: TalkDraft[]; model?: string }
export type SpeechState = { sarvam: boolean; last4: string; local: boolean; chosen: 'auto' | 'sarvam' | 'local'; uses: 'sarvam' | 'local' | null }
export type TalkState = { on: boolean; speech: SpeechState; messages: TalkMessage[] }
export type WhatsAppProblem = { code: number | string; title: string; at: string; hint: string }
export type WhatsAppSettings = { phone_id: string; has_token: boolean; has_secret: boolean; verify: string; on: boolean; has_waba: boolean; link: { ok: boolean; text: string; at: string; hint?: string } | null; problems: WhatsAppProblem[]; people: { number: string; name: string; can: 'work' | 'all'; trusted?: boolean }[] }
const talkPost = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Device-Name': 'This computer' }, body: JSON.stringify(body) })
export const getTalk = (s: Settings) => call<TalkState>(s, '/talk')
export const talkSay = (s: Settings, text: string) => call<{ messages: TalkMessage[] }>(s, '/talk', talkPost({ text }))
export const talkVoice = (s: Settings, audio: Blob, lang = '') =>
  call<{ messages: TalkMessage[] }>(s, `/talk/voice${lang ? `?lang=${encodeURIComponent(lang)}` : ''}`, { method: 'POST', headers: { 'Content-Type': audio.type || 'audio/mp4', 'X-Device-Name': 'This computer' }, body: audio })
export const talkSave = (s: Settings, msg: number, drop = false) => call<{ messages: TalkMessage[] }>(s, '/talk/save', talkPost({ msg, drop }))
export const talkForget = (s: Settings) => call<{ messages: TalkMessage[] }>(s, '/talk/forget', talkPost({}))
export const talkSettings = (s: Settings, body: { on?: boolean; speech?: string; sarvam_key?: string; forget_sarvam?: boolean }) => call<TalkState>(s, '/talk/settings', talkPost(body))
export const getWhatsApp = (s: Settings) => call<WhatsAppSettings>(s, '/whatsapp/settings')
export const saveWhatsApp = (s: Settings, body: Partial<{ phone_id: string; token: string; secret: string; verify: string; waba_id: string; on: boolean; forget_problems: boolean }>) => call<WhatsAppSettings>(s, '/whatsapp/settings', talkPost(body))
export const whatsAppPerson = (s: Settings, body: { number: string; name?: string; can?: string; trusted?: boolean; remove?: boolean }) => call<WhatsAppSettings>(s, '/whatsapp/people', talkPost(body))

// ---------------------------------------------------------------- dashboards and reports you arrange (series.py, boards.py)
export type SeriesInfo = { key: string; label: string; unit: string; group: string; how: string; hows: string[]; by: string[]; money: boolean; about: string; many: boolean }
export type SeriesList = { series: SeriesInfo[]; choices: Record<string, { value: string; label: string }[]>; hows: string[]; steps: string[]; periods: string[]; currency: string; today: string }
export type SeriesAsk = { key: string; how?: string; filters?: Record<string, string> }
export type SeriesSpec = { series: SeriesAsk[]; period?: string; from?: string; to?: string; step?: string }
export type SeriesOut = { key: string; label: string; unit: string; group: string; how: string; filters: Record<string, string>; money: boolean; points: [string, number | null][]; total: number | null }
export type SeriesData = { series: SeriesOut[]; from: string; to: string; step: string; period: string | null }
export type CardKind = 'number' | 'chart' | 'table' | 'gauge' | 'note' | 'builtin' | 'heading'
export type Card = {
  uid: string; kind: CardKind; title?: string; size: 1 | 2 | 3; series?: SeriesAsk[]; period?: string; from?: string; to?: string
  step?: string; chart?: 'line' | 'bar' | 'area'; name?: string; text?: string; max?: number
}
export type Layout = { cards: Card[]; own: boolean; farm_set: boolean }
export type FarmAbout = { title: string; text: string; show: boolean }
export type FarmReport = { uid: string; title: string; period?: string; from?: string; to?: string; blocks: Card[] }
export type Boards = { about: FarmAbout; home: Layout; phone: Layout; reports: FarmReport[] }

const withDevice = (init: RequestInit = {}): RequestInit => ({ ...init, headers: { ...init.headers, 'X-Device': deviceUid() } })
export const seriesList = (s: Settings) => call<SeriesList>(s, '/series')
export const seriesData = (s: Settings, spec: SeriesSpec) => call<SeriesData>(s, '/series/data?q=' + encodeURIComponent(JSON.stringify(spec)))
export const getBoards = (s: Settings) => call<Boards>(s, '/boards', withDevice())
/** The farm's layout (own false) or this computer's own (own true); cards null goes back to the farm's / the built-in. */
export const saveLayout = (s: Settings, screen: 'home' | 'phone', cards: Card[] | null, own = false) =>
  call<Boards>(s, '/boards/layout', withDevice(postJson({ screen, cards, own })))
export const saveReport = (s: Settings, r: Partial<FarmReport> & { delete?: boolean }) =>
  call<Boards>(s, '/boards/report', withDevice(postJson(r)))
export const getAbout = (s: Settings) => call<FarmAbout>(s, '/farm/about')
export const saveAbout = (s: Settings, b: Partial<FarmAbout>) => call<FarmAbout>(s, '/farm/about', postJson(b))
