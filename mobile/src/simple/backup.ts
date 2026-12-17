// Backups only the farmer can open (src/farm/sealed.ts): made on the phone, sent wherever the farmer chooses through the
// phone's own share sheet (Google Drive, WhatsApp to yourself, Files, iCloud Drive), and opened again on any phone
// with the passphrase. The passphrase stays on this phone so later backups need no typing; it is shown once to write down.
import * as Crypto from 'expo-crypto'
import { shareFile } from './shareFile'
import * as DocumentPicker from 'expo-document-picker'
import { Directory, File, Paths } from 'expo-file-system'
import { Platform } from 'react-native'
import { diaryDump, getSetting, setSetting, takeDiary, type DiaryDump } from '../db'
import { closeFarm, farmDb, farmFile, FARM_FILE, hasFarm } from '../farm/phone'
import { meta } from '../farm/store.ts'
import { isSealed, newPassphrase, open, pack, seal, unpack, type Part, tidyPassphrase } from '../farm/sealed.ts'
import { farmChanged } from './bits'
import { AUTO_NAME, freeName, isKept, keepAs, ownCopies } from './backupName.ts'
import { today } from '../ui/formBits'
import { since } from '../lib/day.ts'

const rnd = (n: number) => Crypto.getRandomBytes(n)
const docRoot = () => Paths.document.uri.replace(/\/?$/, '/')
const fsPath = (f: File) => decodeURI(f.uri.replace(/^file:\/\//, ''))
const MAX_PHOTOS = 150 * 1024 * 1024

export const passphrase = (): string | null => getSetting('backup_pass')
export function makePassphrase(): string { const p = newPassphrase(rnd); setSetting('backup_pass', p); return p }
export const lastBackup = (): string | null => getSetting('last_backup')
/** Today's "Time for a backup": only when neither the automatic backup (within 2 days) nor one sent (within 7) covers the farm. */
export const backupDue = (): boolean => {
  const a = getSetting('auto_backup') !== 'off' ? getSetting('last_auto_backup') : null
  if (a && since(Date.parse(a)) < 2 * 86400000) return false
  const l = lastBackup(); return !l || since(Date.parse(l)) > 7 * 86400000
}

/** The farm sealed with the passphrase: the farm file, the diary, and (with `photos`) its photos up to 150 MB. */
async function sealFarm(photos: boolean, onStep: (s: string) => void = () => {}): Promise<Uint8Array> {
  const pass = passphrase() ?? makePassphrase()
  onStep('farm')
  const tmp = new File(Paths.cache, 'farm-backup.gpkg')
  if (tmp.exists) tmp.delete()
  farmDb().raw.execSync(`VACUUM INTO '${fsPath(tmp).replace(/'/g, "''")}'`)
  const parts: Part[] = [{ name: FARM_FILE, bytes: tmp.bytesSync() }]
  tmp.delete()
  const diary = diaryDump(docRoot())
  parts.push({ name: 'diary.json', bytes: new TextEncoder().encode(JSON.stringify(diary)) })
  let size = 0
  if (photos) {
    onStep('photos')
    for (const m of diary.media) {
      const f = new File(Paths.document, ...String(m.path).split('/').map(decodeURIComponent))
      if (!f.exists || size + (f.size ?? 0) > MAX_PHOTOS) continue
      const b = f.bytesSync()
      size += b.length
      parts.push({ name: 'files/' + String(m.path), bytes: b })
    }
  }
  onStep('seal')
  return seal(pack(parts, { farm: meta(farmDb(), 'farm_name'), made: new Date().toISOString(), app: 'Farm Stories', photos }), pass, rnd)
}

/** Back up now, with the photos, through the share sheet (Drive, WhatsApp, Files…). Returns the size in bytes. */
export async function backupNow(onStep: (s: string) => void = () => {}): Promise<number> {
  const sealed = await sealFarm(true, onStep)
  const name = `FarmStories-${today()}.farmbackup`
  const out = new File(Paths.cache, name)
  if (out.exists) out.delete()
  out.writeSync(sealed)
  onStep('share')
  if (await shareFile(out.uri, { mimeType: 'application/octet-stream', UTI: 'public.data', title: name })) setSetting('last_backup', new Date().toISOString())
  return sealed.length
}

// ---------------------------------------------------------------- automatic backups
// Once a day while the app is in use, the farm (without photos, so it stays small) is sealed into
// Documents/Backups/FarmStories-auto.farmbackup. The phone's own backup takes it from there: Google's on Android
// (only this folder, plugins/withBackupRules.js), iCloud Backup on an iPhone. On by default; Settings turns it off,
// which deletes the file. A folder the farmer picks (Android) gets a copy with the photos too.
const autoDir = () => new Directory(Paths.document, 'Backups')
export const autoFile = () => new File(Paths.document, 'Backups', AUTO_NAME)
export const autoOn = (): boolean => getSetting('auto_backup') !== 'off'
export const lastAuto = (): string | null => getSetting('last_auto_backup')
export const backupFolder = (): string | null => getSetting('backup_folder') || null
export const canPickFolder = Platform.OS === 'android'

const inBackups = (): File[] => (autoDir().exists ? autoDir().list().filter((x): x is File => x instanceof File) : [])
/** An automatic backup this phone didn't make (the phone's own backup brought it back, and a new farm was started
 *  instead of opening it) is perhaps the only copy of that farm: it gets another name, and is never written over. */
function keepFound(): void {
  const f = autoFile()
  if (lastAuto() || !f.exists) return
  f.moveSync(new File(Paths.document, 'Backups', keepAs(inBackups().map((x) => x.name))))
}
export type KeptBackup = { name: string; at: string; read: () => Uint8Array }
/** The backups kept that way (and one found that is still to be renamed), newest first: Settings opens them. */
export const keptBackups = (): KeptBackup[] => inBackups().filter((f) => isKept(f.name) || (f.name === AUTO_NAME && !lastAuto()))
  .sort((a, b) => (b.modificationTime ?? 0) - (a.modificationTime ?? 0))
  .map((f) => ({ name: f.name, at: f.modificationTime ? new Date(f.modificationTime).toISOString() : '', read: () => f.bytesSync() }))

export function setAuto(on: boolean): void {
  setSetting('auto_backup', on ? 'on' : 'off')
  if (!on) { keepFound(); const f = autoFile(); if (f.exists) f.delete(); setSetting('last_auto_backup', '') }
}

let running = false
/** Make today's automatic backup if it is due (or `force`). Quiet: a failure is kept in `auto_backup_error`. */
export async function autoBackup(force = false): Promise<boolean> {
  if (running || !autoOn() || !hasFarm() || !passphrase()) return false
  const l = lastAuto(), age = l ? since(Date.parse(l)) : Infinity
  // due once a day; sooner (after half an hour) when the farm changed since the last one
  if (!force && age < 20 * 3600000 && !(getSetting('auto_dirty') === '1' && age > 30 * 60000)) return false
  running = true
  try {
    setSetting('auto_dirty', '')
    const sealed = await sealFarm(false)
    if (!autoDir().exists) autoDir().create({ intermediates: true })
    const tmp = new File(Paths.document, 'Backups', AUTO_NAME + '.new')
    if (tmp.exists) tmp.delete()
    tmp.writeSync(sealed)
    keepFound()
    const f = autoFile()
    if (f.exists) f.delete()
    tmp.moveSync(f)
    setSetting('last_auto_backup', new Date().toISOString())
    setSetting('auto_backup_error', '')
    if (backupFolder()) await toFolder().catch((e) => setSetting('auto_backup_error', 'FOLDER: ' + String((e as Error).message)))
    return true
  } catch (e) {
    setSetting('auto_backup_error', String((e as Error).message))
    return false
  } finally { running = false }
}

/** A copy with the photos into the farmer's folder (Android), replacing this phone's last one. A copy that was in the
 *  folder before (another phone's, or an earlier farm's) is left alone. */
async function toFolder(): Promise<void> {
  const uri = backupFolder()
  if (!uri) return
  const sealed = await sealFarm(true)
  const dir = new Directory(uri)
  const there = dir.list().filter((x): x is File => x instanceof File)
  const mine = ownCopies(there.map((x) => x.name), getSetting('folder_file') || null, !!getSetting('last_folder_backup'))
  for (const x of there) if (mine.includes(x.name)) x.delete()
  const f = dir.createFile(freeName(AUTO_NAME, there.map((x) => x.name).filter((x) => !mine.includes(x))), 'application/octet-stream')
  f.writeSync(sealed)
  setSetting('folder_file', f.name)
  setSetting('last_folder_backup', new Date().toISOString())
}

/** Choose the folder (Android) and save a copy there now. */
export async function pickFolder(): Promise<boolean> {
  let d: Directory
  try { d = await Directory.pickDirectoryAsync() } catch { return false }
  forgetFolder()                       // nothing in this folder is ours yet
  setSetting('backup_folder', d.uri)
  await toFolder()
  return true
}
export function forgetFolder(): void { for (const k of ['backup_folder', 'last_folder_backup', 'folder_file']) setSetting(k, '') }

/** The automatic backup on this phone (after the phone's own backup put it back on a new phone), else one kept from before. */
export const foundAuto = (): Uint8Array | null => {
  const f = autoFile()
  for (const read of [...(f.exists ? [() => f.bytesSync()] : []), ...keptBackups().map((k) => k.read)]) {
    const b = read()
    if (isSealed(b)) return b
  }
  return null
}

/** Pick a backup file; null when the farmer cancelled. */
export async function pickBackup(): Promise<Uint8Array | null> {
  const r = await DocumentPicker.getDocumentAsync({ type: '*/*', copyToCacheDirectory: true, multiple: false })
  if (r.canceled || !r.assets?.[0]) return null
  const b = new File(r.assets[0].uri).bytesSync()
  if (!isSealed(b)) throw new Error('NOT_BACKUP')
  return b
}

/** Open a backup with its passphrase and put it on this phone: the farm file is replaced, diary entries are added. */
export async function restore(b: Uint8Array, pass: string): Promise<{ farm: string | null; diary: number }> {
  const { about, parts } = unpack(await open(b, tidyPassphrase(pass)))
  const farm = parts.find((p) => p.name === FARM_FILE)
  if (!farm) throw new Error('NOT_BACKUP')
  closeFarm()
  for (const ext of ['', '-wal', '-shm', '-journal']) { const f = new File(farmFile().uri + ext); if (f.exists) f.delete() }
  if (!farmFile().parentDirectory.exists) farmFile().parentDirectory.create({ intermediates: true })
  farmFile().writeSync(farm.bytes)
  for (const p of parts.filter((x) => x.name.startsWith('files/'))) {
    const rel = p.name.slice('files/'.length).split('/').map(decodeURIComponent)
    const f = new File(Paths.document, ...rel)
    const dir = f.parentDirectory
    if (!dir.exists) dir.create({ intermediates: true })
    if (!f.exists) f.writeSync(p.bytes)
  }
  const d = parts.find((x) => x.name === 'diary.json')
  const n = d ? takeDiary(JSON.parse(new TextDecoder().decode(d.bytes)) as DiaryDump, docRoot()) : 0
  setSetting('backup_pass', tidyPassphrase(pass))
  setSetting('farm_home', 'phone')
  // an older farm than the last sync's: the next one sends and takes everything, so nothing made in between is missed
  for (const k of ['farm_pushed', 'farm_pulled']) setSetting(k, '')
  // another farm than the one shared with the computer: the next sync asks, as for any two farms, before it mixes them
  if (meta(farmDb(), 'farm_name') !== getSetting('farm_with'))
    for (const k of ['farm_with', 'farm_id', 'farm_shared', 'farm_apart', 'farm_plants', 'farm_copy']) setSetting(k, '')
  farmChanged()
  return { farm: (about.farm as string) ?? null, diary: n }
}
