// Lengths and heights in metres or feet, as chosen in Settings. The phone and the farm always keep metres; only what is
// shown and typed changes. Nothing is imported, so tests/feet.test.ts checks it as it is; screens use ui/useLength.ts.
export type LengthUnit = 'm' | 'ft'
const FT = 3.28084
const tidy = (v: number) => String(v < 10 ? Math.round(v * 10) / 10 : Math.round(v))

function make(unit: LengthUnit) {
  const per = unit === 'ft' ? FT : 1
  return {
    unit,
    /** metres in words: "2.1 m", "7 ft" */
    len: (m: number) => `${tidy(m * per)} ${unit}`,
    /** how close a GPS fix is: whole numbers */
    acc: (m: number) => `${Math.round(m * per)} ${unit}`,
    /** metres as a number to put in a box being typed in */
    box: (m: number) => String(Math.round(m * per * 10) / 10),
    /** what was typed, in metres (to a centimetre); NaN when it isn't a number */
    metres: (typed: string) => (typed.trim() ? Math.round((Number(typed.replace(',', '.')) / per) * 100) / 100 : NaN),
    land: (m2: number) => (unit === 'ft' ? `${Math.round(m2 * FT * FT).toLocaleString('en-IN')} sq ft` : `${Math.round(m2)} m²`),
    /** the farm's own words, always in metres: "2.1 m tall", "moved 12 m north" */
    said: (text: string) => (unit === 'm' ? text : text.replace(/^([\d.]+) m(?= tall)/, (_, v) => `${tidy(Number(v) * FT)} ft`).replace(/(moved )([\d.]+) m\b/g, (_, w, v) => `${w}${tidy(Number(v) * FT)} ft`)),
  }
}
export type Lengths = ReturnType<typeof make>
export const LENGTHS: Record<LengthUnit, Lengths> = { m: make('m'), ft: make('ft') }

/** A scale bar for the map: a round length that fits in so many pixels. */
export function scaleBar(unit: LengthUnit, zoom: number, lat: number, most: number): { label: string; px: number } {
  const pxPer = 2 ** zoom / (78271.517 * Math.cos((lat * Math.PI) / 180)) / (unit === 'ft' ? FT : 1)
  const top = most / pxPer, ten = 10 ** Math.floor(Math.log10(top))
  const n = [5, 2, 1].find((k) => k * ten <= top)! * ten
  const big = unit === 'ft' ? 5280 : 1000
  if (n >= big) {   // miles or kilometres, round ones too
    const t = top / big, d = 10 ** Math.floor(Math.log10(t)), k = [5, 2, 1].find((x) => x * d <= t)! * d
    return { label: `${k} ${unit === 'ft' ? 'mi' : 'km'}`, px: k * big * pxPer }
  }
  return { label: `${n} ${unit}`, px: n * pxPer }
}
