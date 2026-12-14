// The colours of the map's dots, shared by Advanced's map (MapScreen.tsx) and Lite's (simple/LiteMap.tsx).
// The map's dots: a plant by its form (from its kind of plant), a dead one grey, every other point by what it is.
// Beta feedback: the valves were the same blue as anything else, and looked like a kind of tree. A key shows each.
export const FORMS: [string, string, string][] = [['tree', 'Trees', '#1b5e3a'], ['palm', 'Palms', '#d68c1e'], ['shrub', 'Shrubs', '#74c69d'],
  ['climber', 'Climbers', '#9d4edd'], ['herb', 'Herbs and grasses', '#a7c957'], ['plant', 'Other plants', '#52796f'], ['dead', 'Gone', '#bcb8b1']]
export const POINTS: [string, string, string][] = [['valve', 'Valves', '#2f80ed'], ['tank', 'Tanks', '#0b4f8a'], ['borewell', 'Borewells', '#00a6c8'],
  ['sensor', 'Sensors', '#e0457b'], ['switch', 'Switches', '#f26b1d'], ['hive', 'Bee hives', '#e6b400'], ['gate', 'Gates', '#7f5539'],
  ['equipment', 'Equipment', '#6c757d'], ['material', 'Materials', '#a98467'], ['marker', 'Markers', '#343a40'], ['nest', 'Nests', '#bc6c25']]
export const OTHER_POINT = '#577590'
export const formOf = (g: string | null | undefined): string => {
  const f = (g ?? '').toLowerCase()
  return /palm/.test(f) ? 'palm' : /tree/.test(f) ? 'tree' : /shrub|bush/.test(f) ? 'shrub' : /climb|vine|creeper/.test(f) ? 'climber' : /herb|grass|bamboo/.test(f) ? 'herb' : 'plant'
}
