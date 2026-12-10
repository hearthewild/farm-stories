export type WaterKind = 'pond' | 'well' | 'bund' | 'tank' | 'borewell' | 'pit' | 'swale' | 'trench' | 'check_dam' | 'stream' | 'roof'
export type WaterState = 'idea' | 'planned' | 'digging' | 'built'
export type WaterWork = {
  uid: string; kind: WaterKind; label: string; name: string; state: WaterState; built_on: string | null
  capacity_l: number | null; how: string; area_m2: number | null; length_m: number | null; harvest: boolean | null
  source: string | null; notes: string | null; attrs: Record<string, unknown>; geometry: GeoJSON.Geometry | null
  readings: Record<string, { at: string; value: number; unit: string }>
  catchment_ha?: number; inflow_m3?: number; fills?: number; elev_m?: number
}
export type Catchment = { ha: number; elev_m: number; outline: GeoJSON.Polygon | null; edge: boolean; inflow_m3: number; slope_pct: number | null }
export type WaterSummary = {
  works: WaterWork[]
  settings: { cover: string; covers: Record<string, string>; soil: string; soils: Record<string, string>; method: string; methods: Record<string, string>; own_roots_after: number; land_ha: number | null }
  land: { ha: number; from: string; rain_mm: number; rain_from: string; normal_mm: number; rain_m3: number; cover_label: string; cn: number
    runoff_bare_m3: number; runoff_cover_m3: number; caught_m3: number; leaves_m3: number; kept_m3: number; kept_pct: number | null; kept_with_plan_m3: number; how: string }
  storage: { built_l: number; planned_l: number; by_kind: Record<string, number>; earthworks_built_m3: number; earthworks_planned_m3: number }
  roof: { m2: number; all_m2: number; litres_year: number; potential_l: number; wasted_l: number; wasted_since_l: number; rain_mm: number; runoff: number | null; flush_kept: number
    monthly: { month: number; rain_mm: number; roof_l: number; potential_l: number }[]
    surfaces: Record<string, { label: string; coeff: number }>
    roofs: RoofInfo[]
    years: { year: number; rain_mm: number; days: number; partial: boolean; potential_l: number; caught_l: number; wasted_l: number }[] }
  climate?: { online: boolean; normal_year_mm: number; normal_from: string; years: { year: number; rain_mm: number; days: number; station_days: number }[]
    station_only: { normal_year_mm: number; rain_mm: number; days: number; normal_from: string } | null }
  carbon: { soil_t_co2: number; plants_t_co2: number; total_t_co2: number; yearly_t_co2: number; oc_pct: number; oc_from: string; plants: number; how: string[] }
  watering: { months: { month: number; et0_mm: number | null; rain_mm: number | null; need_l_day: number; dry: boolean }[]; dry_months: number[]
    plants_watered: number; plants: number; need_l_day_now: number; need_l_day_peak: number; every_days: number; per_watering_l: number
    soil: string; awc_mm_m: number; root_m: number; method: string; stored_l: number; store_notes: string[]; inflow_l_day: number; pond_evap_l: number
    lasts_days: number | null; runs_out_on: string | null; rains_month: number | null; enough_until: string; need_until_rains_l: number; short_l: number; how: string[]
    /** the same plan with evaporation from temperature alone (Hargreaves), shown beside the main one */
    by_temperature?: { need_l_day_now: number; need_l_day_peak: number; every_days: number; per_watering_l: number; lasts_days: number | null
      runs_out_on: string | null; short_l: number; need_until_rains_l: number; dry_months: number[]; months: { month: number; et0_mm: number | null; need_l_day: number }[] }
    groups: { layer: string; plants: number; watered: number }[] }
  terrain: { ready: boolean; busy: boolean; problem: string | null; onto?: { ha: number; farm_ha: number; runoff_m3: number; outline: GeoJSON.Polygon | null } | null; runoff_mm?: number; rain_mm?: number }
  sources: string[]
}
export type WaterTerrain = { terrain: { ready: boolean; busy: boolean; problem: string | null }; bbox?: [number, number, number, number]
  contours?: GeoJSON.FeatureCollection; streams?: GeoJSON.FeatureCollection; attribution?: string }

export type RoofPart = { name: string; m2: number; surface: string; label: string; coeff: number; from: 'measured' | 'map' }
export type RoofInfo = { uid: string; name: string; m2: number; map_m2: number | null; harvest: boolean; parts: RoofPart[]; material_set: boolean
  area_from: string | null; same_as: string | null; litres_year: number }
