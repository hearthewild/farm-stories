// GeoPackage geometry on the phone, as the engine keeps it (engine/farmstories/gpkg.py): a "GP" header, then WKB.
// The phone's database layer passes only text and numbers, so geometry goes in and out of SQLite as hex
// (`unhex(?)` and `hex(geom)`), and travels between the phone and a computer as GeoJSON, never as bytes.
// Written 2D and little-endian like the engine's; read with or without heights (ISO or EWKB).

export type Geo = { type: string; coordinates: unknown }

const HEX = '0123456789ABCDEF'
const toHex = (b: Uint8Array): string => Array.from(b, (x) => HEX[x >> 4] + HEX[x & 15]).join('')
function fromHex(h: string): Uint8Array {
  const b = new Uint8Array(h.length >> 1)
  for (let i = 0; i < b.length; i++) b[i] = parseInt(h.substr(i * 2, 2), 16)
  return b
}

/** GeoJSON (Point, LineString, Polygon and their Multi forms) to a GeoPackage blob, as hex. */
export function geoToHex(g: Geo): string {
  const parts: number[] = []
  const u8 = (x: number) => parts.push(x & 255)
  const u32 = (x: number) => { const d = new DataView(new ArrayBuffer(4)); d.setUint32(0, x, true); parts.push(...new Uint8Array(d.buffer)) }
  const f64 = (x: number) => { const d = new DataView(new ArrayBuffer(8)); d.setFloat64(0, x, true); parts.push(...new Uint8Array(d.buffer)) }
  const pt = (c: number[]) => { f64(Number(c[0])); f64(Number(c[1])) }
  const seq = (cs: number[][]) => { u32(cs.length); cs.forEach(pt) }
  const wkb = (t: string, c: any): void => {
    const code = ({ Point: 1, LineString: 2, Polygon: 3, MultiPoint: 4, MultiLineString: 5, MultiPolygon: 6 } as Record<string, number>)[t]
    if (!code) throw new Error(`geometry type ${t} isn't kept`)
    u8(1); u32(code)
    if (t === 'Point') pt(c)
    else if (t === 'LineString') seq(c)
    else if (t === 'Polygon') { u32(c.length); c.forEach(seq) }
    else { u32(c.length); const sub = t.slice(5); c.forEach((x: unknown) => wkb(sub, x)) }
  }
  // the header: "GP", version 0, flags 1 (little-endian, no envelope), srs 4326
  parts.push(0x47, 0x50, 0, 1); u32(4326)
  wkb(g.type, g.coordinates)
  return toHex(new Uint8Array(parts))
}

/** A GeoPackage blob, as hex, to GeoJSON; null when empty or not a GeoPackage geometry. */
export function hexToGeo(h: string | null | undefined): Geo | null {
  if (!h || h.length < 16) return null
  const b = fromHex(h)
  if (b[0] !== 0x47 || b[1] !== 0x50) return null
  const flags = b[3]
  if ((flags >> 4) & 1) return null
  const env = ([0, 32, 48, 48, 64] as number[])[(flags >> 1) & 7] ?? 0
  const d = new DataView(b.buffer, b.byteOffset, b.byteLength)
  let o = 8 + env
  const read = (): Geo => {
    const le = d.getUint8(o) === 1; o += 1
    let t = d.getUint32(o, le); o += 4
    let z = !!(t & 0x80000000), m = !!(t & 0x40000000)
    if (t & 0x20000000) o += 4
    t &= 0x0fffffff
    if (t >= 1000 && t < 4000) { const k = Math.floor(t / 1000); z = z || k === 1 || k === 3; m = m || k === 2 || k === 3; t %= 1000 }
    const dims = 2 + (z ? 1 : 0) + (m ? 1 : 0)
    const pt = (): number[] => { const c = [d.getFloat64(o, le), d.getFloat64(o + 8, le)]; if (z) c.push(d.getFloat64(o + 16, le)); o += 8 * dims; return c }
    const n = (): number => { const x = d.getUint32(o, le); o += 4; return x }
    const seq = (): number[][] => Array.from({ length: n() }, pt)
    if (t === 1) return { type: 'Point', coordinates: pt() }
    if (t === 2) return { type: 'LineString', coordinates: seq() }
    if (t === 3) return { type: 'Polygon', coordinates: Array.from({ length: n() }, seq) }
    if (t >= 4 && t <= 6) return { type: ['MultiPoint', 'MultiLineString', 'MultiPolygon'][t - 4], coordinates: Array.from({ length: n() }, () => read().coordinates) }
    throw new Error(`geometry type ${t} isn't kept`)
  }
  try { return read() } catch { return null }
}
