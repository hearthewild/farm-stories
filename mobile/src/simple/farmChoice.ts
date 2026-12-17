// Two farms: the phone's own (made in Lite) and the paired computer's. sync.ts holds the Lite sync ("ask") until the
// owner picks one of these; farm/both.ts joinOf decides when to ask. Beta feedback, 14 Dec.
import { File } from 'expo-file-system'
import { getSetting, setSetting } from '../db'
import { closeFarm, farmDb, farmDir, farmFile } from '../farm/phone'
import { farmChanged } from './bits'

/** The computer's farm the phone is asked about (its name, as the computer says it). */
export const askedFarm = (): string | null => (getSetting('farm_shared') === 'ask' || getSetting('farm_shared') === 'apart') ? getSetting('farm_ask') : null

/** Start again from the computer's farm: the phone's own is kept beside it as farm-own-<day>.gpkg, never deleted. */
export function takeTheirs(): string {
  const db = farmDb()
  db.exec('PRAGMA wal_checkpoint(TRUNCATE)')     // everything into the one file before it is moved
  closeFarm()
  const stamp = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, '')
  const kept = new File(farmDir(), `farm-own-${stamp}.gpkg`)
  farmFile().moveSync(kept)
  for (const ext of ['-wal', '-shm', '-journal']) { const f = new File(farmFile().uri + ext); if (f.exists) f.delete() }
  fresh()
  return kept.name
}

/** Put the phone's farm into the computer's: everything is sent at the next sync and everything taken. */
export function addMine(): void {
  const theirs = getSetting('farm_ask') ?? ''
  // one farm from now on, by the computer's name
  if (theirs) farmDb().run("UPDATE farm_meta SET value = ? WHERE key = 'farm_name'", [theirs])
  fresh()
  setSetting('farm_with', theirs); setSetting('farm_id', getSetting('farm_ask_id') ?? '')
}

/** Leave both as they are; Lite stays on the phone's farm and shares none of it with this computer's. */
export function keepApart(): void {
  setSetting('farm_apart', getSetting('farm_ask') ?? '')
  setSetting('farm_shared', 'apart')
  farmChanged()
}

/** Ask again at the next sync (Settings). */
export function chooseAgain(): void {
  setSetting('farm_apart', '')
  setSetting('farm_shared', '')
  farmChanged()
}

// the next sync starts from nothing: all of the phone's rows go, all of the computer's come
function fresh(): void {
  for (const k of ['farm_pushed', 'farm_pulled', 'farm_plants', 'farm_shared', 'farm_apart']) setSetting(k, '')
  farmChanged()
}
