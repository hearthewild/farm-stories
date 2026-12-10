// The Farm Stories icon set, drawn from the brand board: flat shapes in the brand's colours (deep green, leaf green,
// sun gold, sky blue, earth brown), on a 64×64 grid. Shared: the desktop (app/src/brand/BrandIcon.tsx) and the phone
// (mobile/src/ui/look.tsx Badge) both draw from this one file.

const G = '#1d5c33', L = '#5aa02c', LL = '#8cc63f', Y = '#f2b631', B = '#2f9fd6', BL = '#9fd8f2', E = '#7a4a21', EL = '#a8743a', W = '#ffffff', O = '#ee8a2a'

const leaf = (x: number, y: number, r: number, s = 1, c = L) =>
  `<path transform="translate(${x} ${y}) rotate(${r}) scale(${s})" d="M0 0C2-8 9-12 17-11C16-3 9 2 0 0Z" fill="${c}"/><path transform="translate(${x} ${y}) rotate(${r}) scale(${s})" d="M0 0C5-3 10-6 14-9" stroke="${G}" stroke-width="1.2" fill="none" stroke-linecap="round" opacity=".55"/>`

export const BRAND_ICONS = {
  /** Plant stories: a sprout from a mound of earth */
  plants: `<ellipse cx="32" cy="50" rx="22" ry="7" fill="${E}"/><path d="M12 50c4-6 10-8 20-8s16 2 20 8z" fill="${EL}"/><circle cx="22" cy="46" r="1.6" fill="${E}"/><circle cx="40" cy="45" r="1.4" fill="${E}"/>
    <path d="M32 44V27" stroke="${G}" stroke-width="3" stroke-linecap="round"/>${leaf(32, 30, 200, 1.05)}${leaf(32, 28, -20, 1.15, LL)}`,
  /** Birds: a kingfisher-like bird on a branch */
  birds: `<path d="M8 48c12-2 30-1 48-6" stroke="${E}" stroke-width="3" fill="none" stroke-linecap="round"/>${leaf(44, 44, -30, .6)}
    <path d="M20 40c0-11 8-19 19-18l9-3-6 6c2 11-6 18-16 19z" fill="${B}"/><path d="M26 43c2-8 8-12 15-12-1 7-6 12-15 12z" fill="${O}"/>
    <path d="M20 40l-10 9 4 0 8-6z" fill="${G}"/><circle cx="41" cy="26" r="1.8" fill="${W}"/><circle cx="41.3" cy="26" r=".9" fill="#13261a"/>
    <path d="M48 23l10-1-10 3z" fill="${G}"/><path d="M31 44v5M35 43v6" stroke="${E}" stroke-width="1.6" stroke-linecap="round"/>`,
  /** The farm's soundscape: a sound wave */
  sound: [8, 16, 24, 32, 40, 48, 56].map((x, i) => { const h = [10, 20, 30, 40, 30, 22, 12][i]; return `<rect x="${x - 2.5}" y="${32 - h / 2}" width="5" height="${h}" rx="2.5" fill="${i % 2 ? LL : L}"/>` }).join(''),
  /** Web of life: things joined to one another, a leaf at the heart */
  web: (() => {
    const p = [[32, 9], [52, 20], [52, 44], [32, 55], [12, 44], [12, 20]]
    const lines = p.map((a, i) => { const b = p[(i + 1) % 6], c = p[(i + 2) % 6]; return `<path d="M${a[0]} ${a[1]}L${b[0]} ${b[1]}M${a[0]} ${a[1]}L${c[0]} ${c[1]}" stroke="${L}" stroke-width="1.6" opacity=".7"/>` }).join('')
    return lines + p.map(([x, y]) => `<circle cx="${x}" cy="${y}" r="4.2" fill="${G}"/><circle cx="${x}" cy="${y}" r="2" fill="${LL}"/>`).join('') + leaf(25, 38, -40, 1, L)
  })(),
  /** Farm map: a folded map with a pin */
  map: `<path d="M6 18l16-6 20 6 16-6v34l-16 6-20-6-16 6z" fill="${L}"/><path d="M22 12v34l20 6V18z" fill="${LL}"/>
    <path d="M8 34c8-2 12 4 20 2s12-8 28-4" stroke="${W}" stroke-width="2.4" fill="none" opacity=".85"/><path d="M14 22c6 4 8 10 6 16" stroke="${G}" stroke-width="1.6" fill="none" opacity=".5"/>
    <path d="M40 6a8 8 0 0 1 8 8c0 6-8 14-8 14s-8-8-8-14a8 8 0 0 1 8-8z" fill="${O}"/><circle cx="40" cy="14" r="3" fill="${W}"/>`,
  /** Weather: sun behind a cloud */
  weather: `<g stroke="${Y}" stroke-width="3" stroke-linecap="round">${[0, 45, 90, 135, 180, 225, 270].map((a) => { const r = a * Math.PI / 180; return `<path d="M${24 + 13 * Math.cos(r)} ${24 - 13 * Math.sin(r)}L${24 + 18 * Math.cos(r)} ${24 - 18 * Math.sin(r)}"/>` }).join('')}</g>
    <circle cx="24" cy="24" r="10" fill="${Y}"/><path d="M18 50a9 9 0 0 1 1-18 13 13 0 0 1 25-3 10 10 0 0 1 9 21z" fill="${W}" stroke="${B}" stroke-width="3" stroke-linejoin="round"/>`,
  /** Water: a drop over waves */
  water: `<path d="M32 6c7 9 12 15 12 21a12 12 0 0 1-24 0c0-6 5-12 12-21z" fill="${B}"/><path d="M27 28a6 6 0 0 0 5 6" stroke="${BL}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
    ${[44, 53].map((y) => `<path d="M6 ${y}c5-5 9-5 13 0s9 5 13 0 9-5 13 0 9 5 13 0" stroke="${B}" stroke-width="4" fill="none" stroke-linecap="round"/>`).join('')}`,
  /** Soil health: a slice of soil, a sprout on top */
  soil: `<path d="M8 30h48v20a6 6 0 0 1-6 6H14a6 6 0 0 1-6-6z" fill="${E}"/><path d="M8 30h48v8H8z" fill="${EL}"/><path d="M8 30c8-4 16 3 24-1s16-3 24 1v-2H8z" fill="${L}"/>
    <circle cx="18" cy="46" r="2" fill="${Y}" opacity=".8"/><circle cx="34" cy="50" r="1.6" fill="${Y}" opacity=".8"/><circle cx="46" cy="44" r="2.2" fill="${Y}" opacity=".8"/>
    <path d="M32 28V16" stroke="${G}" stroke-width="2.6" stroke-linecap="round"/>${leaf(32, 19, 205, .8)}${leaf(32, 18, -25, .9, LL)}`,
  /** Sensors: a small box with a leaf, sending */
  sensors: `<rect x="12" y="28" width="34" height="26" rx="5" fill="${LL}" stroke="${G}" stroke-width="3"/><rect x="17" y="33" width="24" height="16" rx="3" fill="#eaf5d5"/>
    ${leaf(22, 46, -35, .9, L)}<path d="M40 28V16" stroke="${G}" stroke-width="3" stroke-linecap="round"/>
    <g stroke="${L}" stroke-width="3" fill="none" stroke-linecap="round"><path d="M46 14a8 8 0 0 1 6 6"/><path d="M47 7a15 15 0 0 1 11 11"/></g>`,
  /** Nature photos: a camera with a leaf */
  photos: `<path d="M10 22a5 5 0 0 1 5-5h7l4-5h12l4 5h7a5 5 0 0 1 5 5v22a5 5 0 0 1-5 5H15a5 5 0 0 1-5-5z" fill="${G}"/>
    <circle cx="32" cy="32" r="11" fill="${W}"/><circle cx="32" cy="32" r="7.5" fill="#235a73"/><circle cx="29.5" cy="29.5" r="2.2" fill="${BL}"/><rect x="45" y="21" width="5" height="3" rx="1" fill="${LL}"/>
    ${leaf(42, 56, -50, 1.25, L)}`,
  /** Learn: an open book with a leaf */
  learn: `<path d="M6 16c9-3 18-2 26 3 8-5 17-6 26-3v34c-9-3-18-2-26 3-8-5-17-6-26-3z" fill="${G}"/>
    <path d="M9 17c8-2 16-1 23 3v30c-7-4-15-5-23-3z" fill="#fbf2d6"/><path d="M55 17c-8-2-16-1-23 3v30c7-4 15-5 23-3z" fill="#f6e7bd"/>
    <path d="M13 25c5-1 10 0 15 2M13 31c5-1 10 0 15 2M13 37c5-1 10 0 15 2" stroke="#c9b27a" stroke-width="1.6" fill="none" stroke-linecap="round"/>${leaf(38, 38, -45, .95, L)}`,
  /** Biodiversity: the earth, with a leaf */
  nature: `<circle cx="30" cy="32" r="22" fill="${B}"/><path d="M15 20c5-2 9 1 12 0s5 4 2 7-8 1-10 5-2 9-6 7-4-15 2-19zM34 14c5 0 10 3 13 8-3 1-6-1-8 2s1 7-2 9-6-3-5-7-3-6-1-9 1-3 3-3zM38 40c3-2 8-1 10 2-1 4-5 7-9 8-2-3-3-7-1-10z" fill="${L}"/>
    ${leaf(36, 56, -55, 1.4, LL)}`,
} as const

export type BrandIcon = keyof typeof BRAND_ICONS

/** One icon as a whole SVG document. */
export const brandSvg = (name: BrandIcon, size = 64) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="${size}" height="${size}">${BRAND_ICONS[name]}</svg>`
