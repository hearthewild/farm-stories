// Where and when a photo was taken, from the EXIF block phones and cameras write into it (JPEG, and the HEIC an
// iPhone takes). Only the place (GPS) and the time are read; nothing leaves the computer.

export type PhotoFacts = { lat?: number; lon?: number; alt_m?: number; taken?: string }

const EXIF = [0x45, 0x78, 0x69, 0x66, 0, 0] // "Exif\0\0", just before the TIFF block in both JPEG and HEIC

/** The TIFF block's start: after "Exif\0\0", where "II*\0" or "MM\0*" begins. */
function tiffStart(b: Uint8Array): number {
  outer: for (let i = 0; i + 10 < b.length; i++) {
    for (let j = 0; j < EXIF.length; j++) if (b[i + j] !== EXIF[j]) continue outer
    const t = i + 6
    if ((b[t] === 0x49 && b[t + 1] === 0x49 && b[t + 2] === 0x2a && b[t + 3] === 0) ||
        (b[t] === 0x4d && b[t + 1] === 0x4d && b[t + 2] === 0 && b[t + 3] === 0x2a)) return t
  }
  return -1
}

type Entry = { type: number; count: number; at: number }

/** Reads where and when from the photo's bytes; an empty answer if it has neither. */
export function readPhotoFacts(bytes: Uint8Array): PhotoFacts {
  const t = tiffStart(bytes)
  if (t < 0) return {}
  const v = new DataView(bytes.buffer, bytes.byteOffset + t, bytes.length - t)
  const le = v.getUint16(0) === 0x4949
  const u16 = (o: number) => v.getUint16(o, le)
  const u32 = (o: number) => v.getUint32(o, le)
  const SIZE: Record<number, number> = { 1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8 }
  const ifd = (off: number): Map<number, Entry> => {
    const out = new Map<number, Entry>()
    const n = u16(off)
    for (let i = 0; i < n; i++) {
      const e = off + 2 + i * 12
      const type = u16(e + 2), count = u32(e + 4)
      const inline = (SIZE[type] ?? 1) * count <= 4
      out.set(u16(e), { type, count, at: inline ? e + 8 : u32(e + 8) })
    }
    return out
  }
  const nums = (e?: Entry): number[] => {
    if (!e) return []
    if (e.type === 5 || e.type === 10) return Array.from({ length: e.count }, (_, i) => { const d = u32(e.at + i * 8 + 4); return d ? u32(e.at + i * 8) / d : NaN })
    if (e.type === 3) return Array.from({ length: e.count }, (_, i) => u16(e.at + i * 2))
    if (e.type === 4) return Array.from({ length: e.count }, (_, i) => u32(e.at + i * 4))
    return Array.from({ length: e.count }, (_, i) => v.getUint8(e.at + i))
  }
  const text = (e?: Entry): string => e ? String.fromCharCode(...nums({ ...e, type: 1 })).replace(/\0+$/, '').trim() : ''
  const out: PhotoFacts = {}
  try {
    const zero = ifd(u32(4))
    const gpsAt = zero.get(0x8825), exifAt = zero.get(0x8769)
    if (gpsAt) {
      const g = ifd(nums(gpsAt)[0])
      const dms = (x: number[]) => x.length === 3 && x.every(isFinite) ? x[0] + x[1] / 60 + x[2] / 3600 : NaN
      const lat = dms(nums(g.get(2))), lon = dms(nums(g.get(4)))
      if (isFinite(lat) && isFinite(lon) && (lat !== 0 || lon !== 0)) {
        out.lat = text(g.get(1)).toUpperCase() === 'S' ? -lat : lat
        out.lon = text(g.get(3)).toUpperCase() === 'W' ? -lon : lon
        const alt = nums(g.get(6))[0]
        if (isFinite(alt)) out.alt_m = nums(g.get(5))[0] === 1 ? -alt : alt
      }
    }
    const when = text((exifAt ? ifd(nums(exifAt)[0]).get(0x9003) : undefined) ?? zero.get(0x0132))
    const m = /^(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2})/.exec(when)
    if (m) out.taken = `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}`
  } catch { /* a damaged or unusual EXIF block: keep what was read */ }
  return out
}

export async function photoFacts(f: File): Promise<PhotoFacts> {
  try { return readPhotoFacts(new Uint8Array(await f.arrayBuffer())) } catch { return {} }
}

/** Metres between two points (near enough for a farm). */
export function metresBetween(a: { lon: number; lat: number }, b: { lon: number; lat: number }): number {
  const k = Math.PI / 180, x = (b.lon - a.lon) * k * Math.cos(((a.lat + b.lat) / 2) * k), y = (b.lat - a.lat) * k
  return Math.sqrt(x * x + y * y) * 6371000
}
