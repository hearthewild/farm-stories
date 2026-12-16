// A farm's place typed or pasted as a GPS point (src/simple/WhereFarm.tsx). Reads what the computer reads
// (engine/farmstories/location.py): plain numbers, N/S/E/W, degrees-minutes-seconds and map links; and the decimal
// comma. Anything else is refused: a place read wrongly is worse than one not read.

export type Spot = { lat: number; lon: number; alt_m?: number | null }

const ok = (lat: number, lon: number): Spot | null =>
  Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && (lat !== 0 || lon !== 0)
    ? { lat: Math.round(lat * 1e7) / 1e7, lon: Math.round(lon * 1e7) / 1e7 } : null

/** 12°58'12"N 77°35'24"E, as Google Maps copies it. */
function dms(s: string): Spot | null {
  const re = /(\d+(?:\.\d+)?)\s*°\s*(?:(\d+(?:\.\d+)?)\s*['′’]\s*)?(?:(\d+(?:\.\d+)?)\s*(?:["″”]|'')\s*)?([NSEW])/gi
  let lat: number | null = null, lon: number | null = null
  for (const m of s.matchAll(re)) {
    const min = Number(m[2] ?? 0), sec = Number(m[3] ?? 0), d = m[4].toUpperCase()
    if (min >= 60 || sec >= 60) return null
    const v = (Number(m[1]) + min / 60 + sec / 3600) * (d === 'S' || d === 'W' ? -1 : 1)
    if (d === 'N' || d === 'S') lat = v; else lon = v
  }
  return lat != null && lon != null ? ok(lat, lon) : null
}

export function parseSpot(text: string): Spot | null {
  const s = text.trim().replace(/[−–]/g, '-')
  if (/https?:|maps/i.test(s)) {
    const m = s.match(/@(-?\d+\.\d+),(-?\d+\.\d+)/) ?? s.match(/[?&](?:q|ll|query)=(-?\d+\.\d+)(?:,|%2C)(-?\d+\.\d+)/i)
      ?? s.match(/mlat=(-?\d+\.\d+).*?mlon=(-?\d+\.\d+)/)
    return m ? ok(Number(m[1]), Number(m[2])) : null
  }
  const d = dms(s)
  if (d) return d
  // a decimal comma only where the two numbers are clearly apart: "-33,93; 18,86" or "-33,93 18,86" or "-33,93, 18,86"
  const m = s.match(/^(-?)(\d{1,2}(?:\.\d+)?)\s*°?\s*([NS])?\s*[,;\s]\s*(-?)(\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])?$/i)
    ?? s.match(/^(-?)(\d{1,2},\d+)\s*°?\s*([NS])?\s*[,;\s]\s*(-?)(\d{1,3},\d+)\s*°?\s*([EW])?$/i)
  if (!m || /^-?\d+,\d+$/.test(s)) return null   // "12,97" may be one number with a decimal comma
  const side = (minus: string, v: string, letter: string | undefined, neg: string) =>
    Number(v.replace(',', '.')) * (letter ? (letter.toUpperCase() === neg ? -1 : 1) : minus ? -1 : 1)
  return ok(side(m[1], m[2], m[3], 'S'), side(m[4], m[5], m[6], 'W'))
}
