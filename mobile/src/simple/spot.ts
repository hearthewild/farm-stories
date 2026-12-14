// A farm's place typed as a GPS point (src/simple/WhereFarm.tsx).

export type Spot = { lat: number; lon: number; alt_m?: number | null }

/** "12.97, 77.59" (or with N/E and spaces) as a place; null if it isn't one. */
export function parseSpot(s: string): Spot | null {
  const m = s.replace(/[°NnEe]/g, ' ').match(/(-?\d{1,2}(?:\.\d+)?)[\s,;]+(-?\d{1,3}(?:\.\d+)?)/)
  if (!m) return null
  const lat = Number(m[1]), lon = Number(m[2])
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && (lat !== 0 || lon !== 0) ? { lat, lon } : null
}
