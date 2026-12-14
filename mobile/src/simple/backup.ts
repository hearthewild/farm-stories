// Backups only the farmer can open (src/farm/sealed.ts): made on the phone, sent wherever the farmer chooses through the
// phone's own share sheet (Google Drive, WhatsApp to yourself, Files, iCloud Drive), and opened again on any phone
// with the passphrase. The passphrase stays on this phone so later backups need no typing; it is shown once to write down.
import * as Crypto from 'expo-crypto'
import * as Sharing from 'expo-sharing'
import * as DocumentPicker from 'expo-document-picker'
import { File, Paths } from 'expo-file-system'
import { diaryDump, getSetting, setSetting, takeDiary, type DiaryDump } from '../db'
import { closeFarm, farmDb, farmFile, FARM_FILE } from '../farm/phone'
import { meta } from '../farm/store.ts'
import { isSealed, newPassphrase, open, pack, seal, unpack, type Part, tidyPassphrase } from '../farm/sealed.ts'
import { farmChanged } from './bits'
import { today } from '../ui/formBits'

const rnd = (n: number) => Crypto.getRandomBytes(n)
const docRoot = () => Paths.document.uri.replace(/\/?$/, '/')
const fsPath = (f: File) => decodeURI(f.uri.replace(/^file:\/\//, ''))
const MAX_PHOTOS = 150 * 1024 * 1024

export const passphrase = (): string | null => getSetting('backup_pass')
export function makePassphrase(): string { const p = newPassphrase(rnd); setSetting('backup_pass', p); return p }
export const lastBackup = (): string | null => getSetting('last_backup')
export const backupDue = (): boolean => { const l = lastBackup(); return !l || Date.now() - Date.parse(l) > 7 * 86400000 }

/** Make the backup and open the share sheet. Returns the file's size in bytes. */
export async function backupNow(onStep: (s: string) => void = () => {}): Promise<number> {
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
  onStep('photos')
  for (const m of diary.media) {
    const f = new File(Paths.document, ...String(m.path).split('/').map(decodeURIComponent))
    if (!f.exists || size + (f.size ?? 0) > MAX_PHOTOS) continue
    const b = f.bytesSync()
    size += b.length
    parts.push({ name: 'files/' + String(m.path), bytes: b })
  }
  onStep('seal')
  const sealed = await seal(pack(parts, { farm: meta(farmDb(), 'farm_name'), made: new Date().toISOString(), app: 'Farm Stories' }), pass, rnd)
  const name = `FarmStories-${today()}.farmbackup`
  const out = new File(Paths.cache, name)
  if (out.exists) out.delete()
  out.write(sealed)
  onStep('share')
  if (await Sharing.isAvailableAsync()) await Sharing.shareAsync(out.uri, { mimeType: 'application/octet-stream', dialogTitle: name, UTI: 'public.data' })
  setSetting('last_backup', new Date().toISOString())
  return sealed.length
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
  farmFile().write(farm.bytes)
  for (const p of parts.filter((x) => x.name.startsWith('files/'))) {
    const rel = p.name.slice('files/'.length).split('/').map(decodeURIComponent)
    const f = new File(Paths.document, ...rel)
    const dir = f.parentDirectory
    if (!dir.exists) dir.create({ intermediates: true })
    if (!f.exists) f.write(p.bytes)
  }
  const d = parts.find((x) => x.name === 'diary.json')
  const n = d ? takeDiary(JSON.parse(new TextDecoder().decode(d.bytes)) as DiaryDump, docRoot()) : 0
  setSetting('backup_pass', tidyPassphrase(pass))
  setSetting('farm_home', 'phone')
  farmChanged()
  return { farm: (about.farm as string) ?? null, diary: n }
}
