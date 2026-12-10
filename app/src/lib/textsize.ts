// Text size on this computer: one number that every size in the style sheets is measured from (they are in rem, and
// the page's root size is 16 px times this). Cmd-plus and Cmd-minus change it too, like zooming a web page, but only
// the words grow: maps, pictures and spacing stay as they are.
const KEY = 'farmstories.textsize'
export const TEXT_SIZES: [number, string][] = [[1, 'Standard'], [1.12, 'Large'], [1.25, 'Larger'], [1.4, 'Largest']]
const clamp = (v: number) => Math.min(1.6, Math.max(0.85, Math.round(v * 100) / 100))

export function textSize(): number {
  const v = Number(localStorage.getItem(KEY))
  return Number.isFinite(v) && v > 0 ? clamp(v) : 1
}
export function applyTextSize() { document.documentElement.style.setProperty('--text', String(textSize())) }
export function setTextSize(v: number) {
  localStorage.setItem(KEY, String(clamp(v)))
  applyTextSize()
  window.dispatchEvent(new Event('farmstories-textsize'))
}
/** One step bigger (+1) or smaller (-1), through the named sizes and a little past them. */
export function stepTextSize(dir: 1 | -1) {
  const now = textSize()
  const steps = [0.9, ...TEXT_SIZES.map(([v]) => v), 1.6]
  const next = dir > 0 ? steps.find((s) => s > now + 0.001) : [...steps].reverse().find((s) => s < now - 0.001)
  if (next) setTextSize(next)
}
