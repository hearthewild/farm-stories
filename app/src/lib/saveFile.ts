// Saving a file out of the app. A browser does it with a download link; the desktop window ignores those, so there
// the bytes go to Rust (save_file in src-tauri/src/lib.rs), which writes them to the Downloads folder.
type T = { invoke: <R>(cmd: string, args: Uint8Array, opts: { headers: Record<string, string> }) => Promise<R> }
const tauri = () => (window as unknown as { __TAURI_INTERNALS__?: T }).__TAURI_INTERNALS__

const EXT: Record<string, string> = { 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif', 'image/heic': 'heic', 'image/avif': 'avif', 'image/svg+xml': 'svg',
  'video/mp4': 'mp4', 'video/quicktime': 'mov', 'video/webm': 'webm', 'application/pdf': 'pdf' }

/** A name a file can have on any computer, ending as its kind does ("Nursery bill" + a JPEG → "Nursery bill.jpg"). */
export function fileName(title: string, type = ''): string {
  // eslint-disable-next-line no-control-regex
  const clean = title.replace(/[\u0000-\u001f<>:"/\\|?*]+/g, ' ').replace(/\s+/g, ' ').replace(/^[. ]+/, '').trim()
  const had = clean.match(/\.[A-Za-z0-9]{2,5}$/)?.[0] ?? ''
  const ext = EXT[type.split(';')[0]]
  const same = had.toLowerCase() === '.' + ext || (ext === 'jpg' && /^\.jpeg$/i.test(had))
  const end = same || !ext ? had : '.' + ext
  const known = had && (!ext || same || Object.values(EXT).includes(had.slice(1).toLowerCase()) || /^\.jpeg$/i.test(had))
  const stem = (known ? clean.slice(0, clean.length - had.length) : clean).slice(0, 80).replace(/[ .]+$/, '')
  return (stem || 'Farm picture') + end
}

/** Saves it. In the app: where it went, to show in Finder; in a browser (which shows its own downloads): null. */
export async function saveFile(b: Blob, title: string): Promise<string | null> {
  const name = fileName(title, b.type)
  const t = tauri()
  if (t) return t.invoke<string>('save_file', new Uint8Array(await b.arrayBuffer()), { headers: { 'x-name': encodeURIComponent(name) } })
  const a = document.createElement('a'), url = URL.createObjectURL(b)
  a.href = url; a.download = name; a.click()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
  return null
}
