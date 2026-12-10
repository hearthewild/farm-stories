/** What the computer takes from the phone: kinds of photo and video, and the biggest file (the computer's own limit is
 * 200 MB for journal and record media). Checked when a file is chosen, so one the computer would refuse never waits to
 * be sent and holds every sync back. */
const SENDABLE = new Set(['jpg', 'jpeg', 'png', 'heic', 'heif', 'webp', 'gif', 'bmp', 'tif', 'tiff', 'avif',
  'mp4', 'mov', 'm4v', '3gp', 'webm'])
const MAX_BYTES = 190 * 1024 * 1024

/** The file's kind, from its name. */
export const extOf = (uri: string, video: boolean) => (uri.split('?')[0].split('.').pop() || (video ? 'mp4' : 'jpg')).toLowerCase()

/** Why a chosen photo or video can't go to the computer, or null when it can. */
export function cannotSend(a: { uri: string; type?: string | null; fileSize?: number | null }): string | null {
  const ext = extOf(a.uri, a.type === 'video')
  if (!SENDABLE.has(ext)) return `A .${ext} file can't be sent to the computer. Choose a photo or video in another format.`
  if (a.fileSize && a.fileSize > MAX_BYTES) return `This ${a.type === 'video' ? 'video' : 'file'} is too big to send (${Math.round(a.fileSize / 1048576)} MB; 190 MB at most). A shorter clip will go.`
  return null
}
