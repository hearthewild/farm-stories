// Units for display, chosen in Settings and kept on this computer. The farm file always stores metric; only what is
// shown changes.
import { useEffect, useState } from 'react'

export type Land = 'acre_cent' | 'acre' | 'ha' | 'm2' | 'gunta' | 'acre_rood' | 'sqft'
export type Units = { rain: 'mm' | 'in'; temp: 'C' | 'F'; length: 'm' | 'ft'; area: Land; volume: 'L' | 'gal'; wind: 'kmh' | 'mph' | 'ms' }
export const METRIC: Units = { rain: 'mm', temp: 'C', length: 'm', area: 'acre_cent', volume: 'L', wind: 'kmh' }
export const IMPERIAL: Units = { rain: 'in', temp: 'F', length: 'ft', area: 'acre', volume: 'gal', wind: 'mph' }
// Ways of saying how big a piece of land is. Acres and cents (100 cents to the acre) is how land is spoken of in much
// of South India; guntas (40 to the acre) in Karnataka and Telangana records; roods and perches (4 roods, 160 perches
// to the acre) in Sri Lanka and older records elsewhere.
export const ACRE_M2 = 4046.8564224
export const LAND_UNITS: { key: Land; label: string; short: string }[] = [
  { key: 'acre_cent', label: 'acres and cents', short: 'acres + cents' },
  { key: 'acre', label: 'acres', short: 'acres' },
  { key: 'ha', label: 'hectares (ha)', short: 'ha' },
  { key: 'm2', label: 'square metres (m²)', short: 'm²' },
  { key: 'gunta', label: 'acres and guntas', short: 'acres + guntas' },
  { key: 'acre_rood', label: 'acres, roods and perches', short: 'acres + roods + perches' },
  { key: 'sqft', label: 'square feet', short: 'sq ft' },
]
export const CHOICES: { key: keyof Units; label: string; opts: [string, string][] }[] = [
  { key: 'rain', label: 'Rain', opts: [['mm', 'millimetres (mm)'], ['in', 'inches (in)']] },
  { key: 'temp', label: 'Temperature', opts: [['C', 'Celsius (°C)'], ['F', 'Fahrenheit (°F)']] },
  { key: 'length', label: 'Lengths and heights', opts: [['m', 'metres (m)'], ['ft', 'feet (ft)']] },
  { key: 'area', label: 'Land', opts: LAND_UNITS.map((x) => [x.key, x.label] as [string, string]) },
  { key: 'volume', label: 'Water', opts: [['L', 'litres (L, kL)'], ['gal', 'US gallons (gal)']] },
  { key: 'wind', label: 'Wind', opts: [['kmh', 'km/h'], ['mph', 'mph'], ['ms', 'm/s']] },
]
const KEY = 'farmstories.units'
export function getUnits(): Units {
  try {
    const u: Units = { ...METRIC, ...JSON.parse(localStorage.getItem(KEY) || '{}') }
    // Land sizes in acres and cents unless chosen otherwise (chosen 9 Dec 2026). Hectares were the old
    // default, saved with every other unit, so they are switched once; a land unit chosen after that stays.
    if (!localStorage.getItem(KEY + '.land') && u.area === 'ha') u.area = 'acre_cent'
    return u
  } catch { return METRIC }
}
/** Has anyone chosen units on this computer? */
export const unitsChosen = () => !!localStorage.getItem(KEY)
export function setUnits(u: Units) {
  localStorage.setItem(KEY, JSON.stringify(u))
  localStorage.setItem(KEY + '.land', '1')
  window.dispatchEvent(new Event('units'))
}
export function useUnits(): Units {
  const [u, setU] = useState(getUnits)
  useEffect(() => {
    const f = () => setU(getUnits())
    window.addEventListener('units', f)
    return () => window.removeEventListener('units', f)
  }, [])
  return u
}
const n = (v: number, d = 0) => v.toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: 0 })
/** Formatters for the chosen units; each takes the metric value. */
export function fmt(u: Units) {
  return {
    rain: (mm: number) => u.rain === 'in' ? `${n(mm / 25.4, mm < 254 ? 1 : 0)} in` : `${n(mm)} mm`,
    rainN: (mm: number) => u.rain === 'in' ? mm / 25.4 : mm,
    rainU: u.rain === 'in' ? 'in' : 'mm',
    temp: (c: number) => u.temp === 'F' ? `${n(c * 9 / 5 + 32)}°F` : `${n(c, 1)}°C`,
    len: (m: number) => u.length === 'ft' ? `${n(m * 3.2808, m < 3 ? 1 : 0)} ft` : `${n(m, m < 10 ? 1 : 0)} m`,
    area: (ha: number) => land(ha * 10000, u.area),
    land: (m2: number) => land(m2, u.area),
    m2: (m2: number) => u.length === 'ft' ? `${n(m2 * 10.764)} sq ft` : `${n(m2)} m²`,
    vol: (l: number) => u.volume === 'gal' ? (l >= 100000 ? `${n(l / 3785.41 / 1000, 1)}k gal` : `${n(l / 3.78541)} gal`)
      : l >= 10000 ? `${n(l / 1000)} kL` : `${n(l)} L`,
    m3: (m3: number) => u.volume === 'gal' ? `${n(m3 * 264.172 / 1000, 0)}k gal` : `${n(m3)} m³`,
    wind: (kmh: number) => u.wind === 'mph' ? `${n(kmh / 1.609)} mph` : u.wind === 'ms' ? `${n(kmh / 3.6, 1)} m/s` : `${n(kmh)} km/h`,
  }
}

/** A piece of land's size in one unit: "2 acres 34 cents", "0.95 ha", "1,240 m²", "1 acre 14 guntas". */
export function land(m2: number, unit: Land): string {
  if (!isFinite(m2)) return '—'
  if (unit === 'm2') return `${n(m2)} m²`
  if (unit === 'sqft') return `${n(m2 * 10.7639)} sq ft`
  if (unit === 'ha') return `${n(m2 / 10000, m2 < 10000 ? 3 : 2)} ha`
  const acres = m2 / ACRE_M2
  if (unit === 'acre_rood') {
    // 1 acre = 4 roods = 160 perches; perches to one decimal, carried up when they round to a whole rood or acre.
    let tenths = Math.round(acres * 1600)
    const whole = Math.floor(tenths / 1600); tenths -= whole * 1600
    const roods = Math.floor(tenths / 400); const perches = (tenths - roods * 400) / 10
    const say = (v: number, one: string, many: string) => `${n(v, 1)} ${v === 1 ? one : many}`
    const parts = [whole ? say(whole, 'acre', 'acres') : '', roods ? say(roods, 'rood', 'roods') : '', perches ? say(perches, 'perch', 'perches') : '']
    return parts.filter(Boolean).join(' ') || '0 perches'
  }
  if (unit === 'acre') return `${n(acres, acres < 1 ? 3 : 2)} acres`
  const per = unit === 'gunta' ? 40 : 100
  const word = unit === 'gunta' ? ['gunta', 'guntas'] : ['cent', 'cents']
  let whole = Math.floor(acres)
  let part = Math.round((acres - whole) * per * (unit === 'gunta' ? 10 : 1)) / (unit === 'gunta' ? 10 : 1)
  if (part >= per) { whole += 1; part = 0 }
  const a = whole ? `${n(whole)} ${whole === 1 ? 'acre' : 'acres'}` : ''
  const c = part || !whole ? `${n(part, 1)} ${part === 1 ? word[0] : word[1]}` : ''
  return [a, c].filter(Boolean).join(' ')
}

/** The same size in every unit, for a tooltip or the shape panel. */
export const landAll = (m2: number) => LAND_UNITS.map((x) => land(m2, x.key))
/** A worker's change in the farm's own words ("place moved 12 m north") in this computer's lengths; the file says metres. */
export const said = (line: string, u: Units) => line.replace(/^([\d.]+) m(?= tall)/, (_, v) => fmt(u).len(Number(v))).replace(/(moved )([\d.]+) m\b/g, (_, w, v) => w + fmt(u).len(Number(v)))
/** The farm's own sentences ("Lows of 15 °C and highs of 28 °C; 25.4 mm of rain") in this computer's units; the file says °C and mm. */
export function inUnits(line: string, u: Units): string {
  const num = String.raw`(-?[\d,]*\.?\d+)`, v = (x: string) => Number(x.replace(/,/g, ''))
  const temp = (x: string) => Math.round(v(x) * 9 / 5 + 32)
  if (u.temp === 'F') line = line.replace(new RegExp(`${num}( to |–)${num} ?°C`, 'g'), (_, a, mid, b) => `${temp(a)}${mid}${temp(b)} °F`)
    .replace(new RegExp(`${num} ?°C`, 'g'), (_, a) => `${temp(a)} °F`)
  if (u.rain === 'in') line = line.replace(new RegExp(`${num} mm\\b`, 'g'), (_, a) => fmt(u).rain(v(a)))
  return line
}
/** A map's scale bar in this computer's lengths, changing with Settings. Returns what stops it listening. */
export function followScale(scale: { setUnit: (u: 'metric' | 'imperial') => void }): () => void {
  const f = () => scale.setUnit(getUnits().length === 'ft' ? 'imperial' : 'metric')
  f(); window.addEventListener('units', f)
  return () => window.removeEventListener('units', f)
}
