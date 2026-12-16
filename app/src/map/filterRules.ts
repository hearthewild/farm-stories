// What the farm map hides and shows, as kept on this computer. Nothing is imported here, so `npm test` (node --test)
// checks this file as it is: see app/tests/filterRules.test.ts.

export type Filters = {
  areas: Record<string, boolean>; lines: Record<string, boolean>; points: Record<string, boolean>
  plants: boolean; alive: boolean; planned: boolean; dead: boolean; gone: boolean
  layers: Record<string, boolean>; kinds: string[]
  /** the kinds the farm had when `kinds` was chosen: one it got later was never hidden by anyone, so it shows */
  known?: string[]
  yearFrom: number | null; yearTo: number | null
  named: boolean; attention: boolean; toCheck: boolean; insideArea: string | null
  labelAreas: boolean; labelSizes: boolean; labelPlants: boolean
}
export const NO_FILTERS: Filters = {
  areas: {}, lines: {}, points: {}, plants: true, alive: true, planned: true, dead: false, gone: false, layers: {}, kinds: [],
  yearFrom: null, yearTo: null, named: false, attention: false, toCheck: false, insideArea: null,
  labelAreas: true, labelSizes: true, labelPlants: true,
}

/** What the map showed last time. Dead plants are hidden unless asked for (16 Dec); choices saved before that had them on. */
export function keptFilters(saved: string | null): Filters {
  try {
    const was = saved ? JSON.parse(saved) as Partial<Filters> & { v?: number } : {}
    return { ...NO_FILTERS, ...was, ...(was.v === 2 ? {} : { dead: false }) }
  } catch { return NO_FILTERS }
}
export const filtersToKeep = (f: Filters) => JSON.stringify({ ...f, v: 2 })

/** Is this kind of plant shown? No list means all of them. */
export const kindShown = (f: Pick<Filters, 'kinds' | 'known'>, k: string) =>
  f.kinds.length === 0 || f.kinds.includes(k) || (!!f.known && !f.known.includes(k))
