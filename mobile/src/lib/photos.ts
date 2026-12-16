// Photos and videos taken or chosen in a form: copied into the app's own folder at once, and, when Android closes the
// app while the camera is open, given back to the form that opened it and to no other.
import { Alert } from 'react-native'
import { Directory, File, Paths } from 'expo-file-system'
import * as ImagePicker from 'expo-image-picker'
import { t } from '../i18n/index.ts'
import { getSetting, setSetting, uid } from '../db'
import { cannotSend, extOf } from './pick'

export type Shot = { uid: string; kind: 'photo' | 'video'; path: string }
const OWNER = 'camera.for'

/** Copy a picked file into Documents/<folder>. Done before it returns, so a form never keeps a photo that isn't there. */
export function keepFile(folder: 'media' | 'journal', a: { uri: string; type?: string | null; fileSize?: number | null }): Shot | null {
  const video = a.type === 'video'
  const no = cannotSend(a)
  if (no) { Alert.alert(t('not_added'), no); return null }
  try {
    const dir = new Directory(Paths.document, folder)
    if (!dir.exists) dir.create({ intermediates: true })
    const id = uid()
    const dest = new File(dir, `${id}.${extOf(a.uri, video)}`)
    new File(a.uri).copySync(dest)
    return { uid: id, kind: video ? 'video' : 'photo', path: dest.uri }
  } catch (e) {
    Alert.alert(t('not_added'), t('photo_not_kept', { why: (e as Error).message }))
    return null
  }
}

/** Open the camera for one form (`owner`). Null when nothing was taken, or it was not allowed. */
export async function shoot(owner: string, folder: 'media' | 'journal', video = false): Promise<Shot | null> {
  const perm = await ImagePicker.requestCameraPermissionsAsync()
  if (!perm.granted) { Alert.alert(t('camera_needed')); return null }
  setSetting(OWNER, owner)
  try {
    const r = await ImagePicker.launchCameraAsync({ mediaTypes: video ? ['videos'] : ['images'], quality: 0.8, videoMaxDuration: 120 })
    return r.canceled || !r.assets?.[0] ? null : keepFile(folder, { ...r.assets[0], type: video ? 'video' : 'image' })
  } catch (e) {
    Alert.alert(t('not_added'), (e as Error).message)
    return null
  } finally { setSetting(OWNER, '') }
}

/** The photo taken just before Android closed the app, for the form that opened the camera. */
export async function pendingShot(owner: string, folder: 'media' | 'journal'): Promise<Shot | null> {
  if (getSetting(OWNER) !== owner) return null
  setSetting(OWNER, '')
  const r = await ImagePicker.getPendingResultAsync().catch(() => null)
  return r && 'assets' in r && !r.canceled && r.assets?.[0] ? keepFile(folder, r.assets[0]) : null
}

/** Choose from the phone's own photos. */
export async function chooseShots(folder: 'media' | 'journal', many: boolean): Promise<Shot[]> {
  try {
    const r = await ImagePicker.launchImageLibraryAsync(many
      ? { mediaTypes: ['images', 'videos'], quality: 0.8, allowsMultipleSelection: true, selectionLimit: 10 }
      : { mediaTypes: ['images'], quality: 0.8 })
    return r.canceled ? [] : r.assets.map((a) => keepFile(folder, a)).filter((x): x is Shot => !!x)
  } catch (e) {
    Alert.alert(t('not_added'), (e as Error).message)
    return []
  }
}

export const dropFile = (path: string) => { try { new File(path).delete() } catch { /* already gone */ } }
