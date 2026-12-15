/** What the computer takes from the phone: kinds of photo and video, and the biggest file (the computer's own limit is
 * 200 MB for journal and record media). Checked when a file is chosen, so one the computer would refuse never waits to
 * be sent and holds every sync back. */
import { t } from '../i18n/index.ts'

const SENDABLE = new Set(['jpg', 'jpeg', 'png', 'heic', 'heif', 'webp', 'gif', 'bmp', 'tif', 'tiff', 'avif',
  'mp4', 'mov', 'm4v', '3gp', 'webm'])
const MAX_BYTES = 190 * 1024 * 1024

/** The file's kind, from its name. */
export const extOf = (uri: string, video: boolean) => (uri.split('?')[0].split('.').pop() || (video ? 'mp4' : 'jpg')).toLowerCase()

/** Why a chosen photo or video can't go to the computer, or null when it can. */
export function cannotSend(a: { uri: string; type?: string | null; fileSize?: number | null }): string | null {
  const ext = extOf(a.uri, a.type === 'video')
  if (!SENDABLE.has(ext)) return t('send_bad_type', { ext })
  if (a.fileSize && a.fileSize > MAX_BYTES) return t(a.type === 'video' ? 'send_big_video' : 'send_big_file', { mb: Math.round(a.fileSize / 1048576) })
  return null
}
