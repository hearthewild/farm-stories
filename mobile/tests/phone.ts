// The phone's own sync code (src/sync.ts, src/db.ts) run by Node: the parts that belong to the phone itself (Expo, React
// Native, the screens) are stood in for, its tables are Node's SQLite, and the computer is a small farm below.
import { registerHooks } from 'node:module'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const STAND: Record<string, string> = {
  'expo-sqlite': `import { DatabaseSync } from 'node:sqlite'
    const open = globalThis.dbs = new Map()
    export function openDatabaseSync(name) {
      if (open.has(name)) return open.get(name)
      const d = new DatabaseSync(':memory:'), a = (x) => (x.length === 1 && Array.isArray(x[0]) ? x[0] : x)
      const db = { execSync: (s) => d.exec(s), runSync: (s, ...x) => d.prepare(s).run(...a(x)), getAllSync: (s, ...x) => d.prepare(s).all(...a(x)),
        getFirstSync: (s, ...x) => d.prepare(s).get(...a(x)) ?? null, closeSync() {},
        withTransactionSync(f) { d.exec('BEGIN'); try { f(); d.exec('COMMIT') } catch (e) { d.exec('ROLLBACK'); throw e } } }
      open.set(name, db); return db
    }`,
  'expo-crypto': `import { randomUUID, randomBytes } from 'node:crypto'; export { randomUUID }; export const getRandomBytes = (n) => new Uint8Array(randomBytes(n))`,
  'expo-file-system': `export const gone = new Set(), kept = new Set(); globalThis.files = { gone, kept }
    export const Paths = { document: '/Documents', cache: '/cache' }
    export class File { constructor(...p) { this.uri = p.map((x) => x.uri ?? x).join('/') } get exists() { return this.uri.endsWith('.gpkg') ? !!globalThis.dbs?.has("farm.gpkg") : kept.has(this.uri) } delete() { kept.delete(this.uri) } }
    export class Directory extends File {}`,
  'expo-constants': `export default { expoConfig: { version: '0' }, deviceName: 'phone' }`,
  'react-native': `export const Platform = { OS: 'android', constants: {} }, AppState = { currentState: 'active', addEventListener: () => ({ remove() {} }) }`,
  react: `export const useState = (x) => [x, () => {}], useEffect = () => {}, useCallback = (f) => f, useSyncExternalStore = (a, b) => b()`,
  'expo-router': `export const useFocusEffect = () => {}`,
  './simple/bits': `export const farmChanged = () => { globalThis.drawn = (globalThis.drawn ?? 0) + 1 }`,
  './bits': `export const farmChanged = () => {}`,
}
const src = new URL('../src/', import.meta.url).href
registerHooks({
  resolve(spec, ctx, next) {
    if (spec in STAND) return { url: `stand:${spec}`, shortCircuit: true }
    if (spec.startsWith('.') && ctx.parentURL?.startsWith(src) && !/\.(ts|json)$/.test(spec)) {
      const u = new URL(spec, ctx.parentURL).href
      for (const x of [u + '.ts', u + '/index.ts']) if (existsSync(fileURLToPath(x))) return next(x, ctx)
    }
    return next(spec, ctx)
  },
  load(url, ctx, next) {
    if (url.startsWith('stand:')) return { format: 'module', source: STAND[url.slice(6)], shortCircuit: true }
    return next(url, ctx)
  },
})

type Entry = { uid: string; at: string; day: string; text: string; kind: string; starred: boolean; rev: string; media: object[] }
/** A computer's farm: its diary, and what else it was sent. `no`: an entry it refuses (by its words). */
export class Farm {
  name: string; id?: string; restored?: { id: string; made: string }
  diary = new Map<string, Entry>(); took: { path: string; body: Record<string, unknown> }[] = []
  no = ''; shares = true
  constructor(name: string, id?: string) { this.name = name; this.id = id }
  answer(method: string, url: string, body: Record<string, unknown>): [number, unknown] {
    const path = url.replace(/^https?:\/\/[^/]+/, '')
    if (path === '/sync/hello') return [200, { app: 'Farm Stories', farm: this.name, farm_id: this.id, restored: this.restored }]
    if (method === 'GET' && path.startsWith('/journal?')) return [200, { entries: [...this.diary.values()] }]
    if (method === 'GET' && path.startsWith('/phone/farm')) return this.shares ? [200, { since: '', stamp: '', tables: {}, plants: 2 }] : [403, { error: 'not for this phone' }]
    if (path === '/farm/all.json') return [200, { 'spots.geojson': {}, 'areas.geojson': {} }]
    if (path === '/sync/plants') return [200, { plants: [] }]
    if (method === 'GET') return [404, { error: 'not here' }]
    this.took.push({ path, body })
    if (path === '/journal') {
      if (this.no && String(body.text).includes(this.no)) return [400, { error: 'not a day' }]
      const e = { uid: String(body.uid), at: String(body.at), day: String(body.at).slice(0, 10), text: String(body.text), kind: 'written', starred: false, rev: '1', media: [] }
      this.diary.set(e.uid, this.diary.get(e.uid) ?? e)
      return [200, e]
    }
    if (path.startsWith('/journal/') && !this.diary.has(path.split('/')[2])) return [404, { error: 'no such entry' }]
    if (path === '/sync/push') return [200, { accepted: ((body.events ?? []) as { uid: string }[]).map((e) => e.uid), need_media: [], refused: {} }]
    return [200, { accepted: [], refused: {}, ok: true }]
  }
}
let here: Farm
/** The computer at the phone's address, from now on. */
export const pairWith = (f: Farm) => { here = f }
globalThis.fetch = (async (url: string, o: RequestInit = {}) => {
  const [status, body] = here.answer(o.method ?? 'GET', String(url), typeof o.body === 'string' ? JSON.parse(o.body) : {})
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', Date: new Date().toUTCString() } })
}) as typeof fetch
export const phoneDb = await import('../src/db.ts')
const { syncNow } = await import('../src/sync.ts')
export const sync = (f: Farm) => { pairWith(f); return syncNow('http://farm:8787', 'CODE', () => {}) }
