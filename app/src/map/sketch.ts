// A sketch of the land as a picture the map can show: a PDF page (an FMB, a village map, a surveyor's plan), drawn
// with pdf.js (Mozilla, Apache-2.0) on this computer, or a photo of a paper sketch. Nothing is sent anywhere.

const MAX_SIDE = 3000           // pixels: sharp enough to trace, and within what every graphics card takes

export type Sketch = { url: string; w: number; h: number; name: string; pages: number; page: number }

async function toBlobUrl(c: HTMLCanvasElement): Promise<string> {
  const b = await new Promise<Blob | null>((ok) => c.toBlob(ok, 'image/png'))
  if (!b) throw new Error('that sketch couldn’t be drawn')
  return URL.createObjectURL(b)
}

export async function openSketch(file: File, page = 1): Promise<Sketch> {
  const name = file.name.replace(/\.[^.]+$/, '')
  if (file.type === 'application/pdf' || /\.pdf$/i.test(file.name)) {
    // the legacy build runs on older web views too (Linux's WebKitGTK)
    const pdfjs = await import('pdfjs-dist/legacy/build/pdf.mjs')
    pdfjs.GlobalWorkerOptions.workerSrc = (await import('pdfjs-dist/legacy/build/pdf.worker.min.mjs?url')).default
    const task = pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()) })
    let doc
    try {
      doc = await task.promise
    } catch (e) {
      throw new Error((e as Error)?.name === 'PasswordException' ? 'that PDF has a password: open it and save a copy without one'
        : 'that PDF couldn’t be read')
    }
    try {
      const n = Math.min(Math.max(1, page), doc.numPages)
      const pg = await doc.getPage(n)
      const one = pg.getViewport({ scale: 1 })
      const vp = pg.getViewport({ scale: MAX_SIDE / Math.max(one.width, one.height) })
      const c = document.createElement('canvas')
      c.width = Math.round(vp.width); c.height = Math.round(vp.height)
      const ctx = c.getContext('2d')!
      ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height)
      await pg.render({ canvas: c, canvasContext: ctx, viewport: vp }).promise
      return { url: await toBlobUrl(c), w: c.width, h: c.height, name, pages: doc.numPages, page: n }
    } finally { void task.destroy() }
  }
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) && !/\.(jpe?g|png|webp)$/i.test(file.name))
    throw new Error('a sketch can be a PDF or a photo (JPG, PNG, WebP)')
  let bm: ImageBitmap
  try { bm = await createImageBitmap(file, { imageOrientation: 'from-image' }) } catch { throw new Error('that picture couldn’t be read') }
  const k = Math.min(1, MAX_SIDE / Math.max(bm.width, bm.height))
  const c = document.createElement('canvas')
  c.width = Math.round(bm.width * k); c.height = Math.round(bm.height * k)
  c.getContext('2d')!.drawImage(bm, 0, 0, c.width, c.height)
  bm.close()
  return { url: await toBlobUrl(c), w: c.width, h: c.height, name, pages: 1, page: 1 }
}
