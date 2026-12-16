import type { Geometry } from 'geojson'

export type Feature = {
  type: 'Feature'
  geometry: Geometry
  properties: Record<string, string | number | null>
}
export type FC = { type: 'FeatureCollection'; features: Feature[] }

export type StoryEvent = {
  uid?: string
  at: string
  kind: string
  notes: string | null
  origin: string
  attrs: Record<string, unknown>
  media: string[]
}

export type Planting = {
  /** its name without a number: normally its kind ("Silver Oak") */
  label: string | null
  /** its number among the plants of its kind (Silver Oak #14), given by the farm file */
  number?: number | null
  nickname: string | null
  status: string
  planted_on: string | null
  ended_on: string | null
  end_reason: string | null
  source: string | null
  variety?: string | null
  notes: string | null
  spot_uid: string | null
  previous_uid: string | null
  support_uid: string | null
  mother_uid: string | null
  common_name: string | null
  scientific_name: string | null
  canopy_layer: string | null
  native_status?: string | null
  /** its kind's type: Tree, Palm, Shrub, Climber/Vine, Bamboo/Grass, Herb, Ground cover */
  growth_form?: string | null
  count?: number | null
  /** a shade tree for Smithsonian Bird Friendly (QGIS "bf_shade_species") */
  shade_tree?: boolean
  /** what it does on the farm, from QGIS's func_ columns: nitrogen_fixer, windbreak, … */
  functions?: string[]
  /** only farmOS knew of it: to be checked on the ground */
  to_check?: boolean
  support: string | null
  mother: string | null
  area: string | null
  events: StoryEvent[]
}

export type FarmData = {
  farm?: string
  /** what the farm's phones show lengths in, once chosen on a computer */
  length?: 'm' | 'ft'
  'areas.geojson': FC
  'lines.geojson': FC
  'spots.geojson': FC
  'plantings.json': Record<string, Planting>
}

export type NameIdea = { name: string; means: string; pair_with?: string }
export type Theme = { id: string; title: string }

export type JournalOption = { id: string; label: string }
export type JournalItem = {
  uid: string
  kind: 'weather' | 'planted' | 'work' | 'sighting' | 'hunch' | 'note'
  summary: string
  status: 'saved' | 'question' | 'answered' | 'skipped'
  question: string | null
  options: JournalOption[]
  made: string[]
  plants: string[]
  when: string | null
  time_of_day: string | null
  pick: { kind: string; count: number; area: string | null } | null
}
export type JournalMedia = { uid: string; name: string; kind: 'photo' | 'video'; caption: string | null; taken_at: string | null; from?: 'work' }
/** The farm's own day, by part (engine/farmstories/daybook.py). */
export type FarmDayFacts = {
  weather?: { rain_mm?: number | null; t_min?: number | null; t_max?: number | null }
  birds?: { kinds: number; birds: number; others: number; calls: number; loudest: string[]; new: string[]; new_unnamed: number; unnamed: number }
  wildlife?: { kinds: number; names: string[] }
  plants?: { planted?: { what: string; n: number }[]; lost?: { what: string; n: number }[] }
  work?: Record<string, number>
  water?: { runs: number; minutes: number; litres: number | null }
  harvests?: { crops: { what: string; kg: number | null; count: number | null }[] }
  tasks?: { done: string[] }
  nature?: { index: number; band: string | null; measured?: number }
}
export type JournalEntry = {
  uid: string
  at: string
  /** The day it belongs to, on the farm's clock. */
  day: string
  text: string
  status: 'waiting' | 'read' | 'failed'
  /** Who read it: a model, 'none' (no AI read it) or 'farm' (the farm's own day). */
  reader: string | null
  error: string | null
  kind: 'written' | 'farm'
  starred: boolean
  tags: string[]
  media: JournalMedia[]
  /** How many earlier versions of the words are kept. */
  versions: number
  edited_at: string | null
  facts: FarmDayFacts | null
  /** The farm's day for today, still growing. */
  partial: boolean
  edited: boolean
  device: string | null
  created_at: string
  items: JournalItem[]
}
export type JournalDay = { written: number; farm: boolean; photos: number; starred: boolean; first: string }
export type JournalStats = { entries: number; days: number; words: number; photos: number; streak: number; best_streak: number; tags: { tag: string; n: number }[] }
export type Journal = {
  entries: JournalEntry[]
  model: string
  models: { id: string; title: string }[]
  waiting: number
  reader: { busy: boolean; last_problem: string | null }
  /** Whether any AI reads the journal. */
  ai: boolean
  local_model: string
  local_models: string[]
  /** 'not_set_up': the computer model is chosen but none is there yet; entries wait quietly. */
  ai_state?: 'off' | 'not_set_up' | 'on'
  /** One line, once, when a model turned up and reading switched on by itself. */
  ai_notice?: string | null
  auto: { on: boolean; parts: string[]; all: { id: string; title: string }[] }
  stats: JournalStats
  on_this_day: JournalEntry[]
  calendar?: Record<string, JournalDay>
}

export type Sighting = {
  uid: string
  at: string
  day: string
  what: string
  scientific: string | null
  group: string | null
  source: 'inaturalist' | 'hearthewild' | 'journal' | 'log'
  how: 'seen' | 'heard' | 'said' | 'hunch'
  photo: string | null
  photo_credit: string | null
  url: string | null
  detections: number | null
}
export type Neighbour = { what: string; scientific: string; group: string | null; count: number; photo: string | null; photo_credit: string | null }
export type Sightings = {
  sightings: Sighting[]
  neighbours: { project: string; fetched_at: string; species: Neighbour[]; threatened_left_out: number } | null
}
export type Sources = {
  inat_user: string
  inat_project: string
  htw_link: string
  inat_synced: string | null
  htw_synced: string | null
  neighbours: number
}
export type WeatherDay = {
  day: string
  t_min: number | null
  t_max: number | null
  t_mean: number | null
  rain_mm: number | null
  humidity: number | null
  wind_ms: number | null
  hours_logged: number | null
  how: 'measured' | 'estimated'
}
export type Period = {
  since: string
  until: string
  species: { what: string; group: string | null; how: string[]; times: number; photo: string | null; photo_credit: string | null; detections: number
    scientific?: string | null; job?: { job: JobId; label: string; text: string; by: 'traits' | 'group' } | null }[]
  jobs?: { job: JobId; label: string; kinds: number; detections: number }[]
  groups: Record<string, number>
  /** every kind of wildlife in the period, threatened ones included (they count but are never named, so never in `species`) */
  kinds?: number
  /** threatened kinds counted in `kinds` but left out of `species` */
  unnamed?: number
  /** birds not yet looked up as protected or not: shown on the farm's own screens, only counted in what is printed */
  unchecked?: Period['species']
  /** calls the microphones heard in the period, every kind's */
  calls?: number
  /** the period's first and last day (`until` is the day after the last) */
  first?: string
  last?: string
  seen: number
  heard_days: number
  work: Record<string, number>
  planted: Record<string, number>
  health: { healthy: number; not_healthy: number; unknown: number; by_status: Record<string, number> }
  hunches: string[]
  journal_entries: number
  weather: { days: WeatherDay[]; rain_mm: number | null; rain_days: number; low: number | null; high: number | null; measured_days: number }
}

// iNaturalist by year (GET /farm/inaturalist): on the farm (within radius_m) and around it.
export type InatSide = { observations: number; research_grade: number; kinds: number; groups: Record<string, number>; observers: Record<string, number>; new_kinds?: number; kinds_so_far?: number }
export type InatStats = {
  years: { year: string; farm: InatSide; around: InatSide }[]
  radius_m: number
  project: null | {
    project: string; title: string | null; url: string; fetched_at: string; observations: number; research_grade: number; species: number
    contributors: { login: string; observations: number; species: number }[]; by_year: Record<string, number>; groups: Record<string, number>
  }
}

// Nature positive (GET /farm/nature), worked out in the engine from the farm file.
export type Guild = { guild: string; label: string; signal: string; species: number; calls: number; occupancy: number | null }
export type Trend = { ratio: number | null; p: number; change: 'clear' | 'maybe' | 'none'; direction: 'up' | 'down' | 'same' } | null
export type MonthRow = {
  month: string; first: string; last: string; wild_species: number; chao2: number; birds: number; migrants: number; threatened: number
  effort: { audio_h: number; days: number; days_listened: number; full_days: number; estimated: boolean }
  guilds: Guild[]
}
export type BioYear = {
  year: number; kinds: number; new: number; so_far: number; heard: number; seen: number; noted: number
  research_grade: number; observations: number; listening_days: number; full_days: number; groups: Record<string, number>
}
export type Target = { target: number; title: string; plain: string; status: 'evidence' | 'started' | 'none' | 'later'; points: string[]; next: string | null; url: string }
export type NatureOverview = {
  scorecard: null | {
    first_day: string; months: MonthRow[]; wording: string; effort_note: string | null
    starting_year: { months_ready: number; of: number; full_days_needed: number; year_on_year_from: string }
    compare: null | { month: string; before: string; species_now: number; species_before: number; note: string
      guilds: { guild: string; label: string; species_now: number; species_before: number; trend: Trend }[] }
  }
  by_year: { years: BioYear[]; wording: string; direction: { status: 'up' | 'down' | 'steady' | 'starting' | 'too_early'; basis: string | null; text: string; baseline_year?: number } }
  targets: {
    targets: Target[]; pact: string; wording: string; checked: string
    actions: { kind: string; title: string; started_on: string | null; before_listening: boolean }[]
    certifications: { uid: string; standard: string | null; name: string; scope: string | null; status: string }[]
  }
}

// The weather card (GET /farm/weather), shaped like Hear The Wild's farm-weather answer.
export type FarmWeather = {
  source: 'station' | 'area' | null; today: string; data_to: string; first_day: string | null; station_from?: string; filled_days?: number
  today_summary: { t_min: number | null; t_max: number | null; rain_mm: number | null } | null
  rain_30d: { year: number; rain_mm: number | null; days: number }[]; rain_30d_usual_mm: number | null
  gdd: { since: string; base_c: number; value: number | null }
  water_7d: { days: number; et0_mm: number; rain_mm: number; balance_mm: number; sun_days?: number; et0_temp_mm?: number } | null
  water_30d: { days: number; et0_mm: number; rain_mm: number; balance_mm: number; sun_days?: number; et0_temp_mm?: number } | null
  et0_how?: string
  wet_spell_days: number; wet_days_14d: number
  now: null | { measured?: boolean; age_min: number; t_c: number | null; rh: number | null; wind_ms: number | null; spray_ok: boolean | null; spray_reasons: string[]
    rain_next_24h_mm: number | null; next_24h: { t_min: number; t_max: number } | null }
  errors: string[]; credits: string[]
}

// The farmer cards (GET /farm/helpers), from Hear The Wild's "My farm" page.
export type Helper = { scientific: string; common: string; calls: number; days: number; photo: string | null; photo_credit: string | null; job_text: string | null; first_heard?: string; last_day?: string; movement_text?: string | null }
export type Helpers = {
  from: string; to: string; days: number; wild_species: number; hourly: number[]
  jobs: { job: string; label: string; species: number; calls: number; top: Helper[] }[]
  pest_patrol: { share: number | null; calls: number; bird_calls: number; species: number; level: 'strong' | 'steady' | 'low' | null }
  raiders: { label: string; harm: string; advice: string; level: number; calls: number; hours: number[]; species: string[]; last_day: string; days_heard: number; night_share: number; recent: boolean; peak_hour: number | null }[]
  visitors: Helper[]; newcomers: Helper[]
  mini_forest: { plants: number; kinds: number; native: number; native_pct: number | null; layers: Record<string, number>; level: string; top: { name: string; native: string | null; layer: string | null; plants: number }[] }
}

export type Designer = { pdc: boolean; pdc_year?: string | null; pdc_course?: string | null }
export type XY = { x: number; y: number }
export type PlanItem = {
  uid: string; status: 'draft' | 'accepted' | 'declined'; what: string; count: number; area?: string | null
  points: XY[]; spacing_m?: number | null; season?: string | null; why?: string | null; goal?: string | null
  layer?: string | null; guild?: string | null; plantings: string[]
  map?: [number, number][] | null
  /** its task in the Planner, once sent there */
  task?: { uid: string; due: string | null; status: string } | null
}
export type Plan = {
  uid: string; at: string; name: string; goals: string[]; note?: string; summary?: string; by: string; items: PlanItem[]; copied_from?: string
  // the readable parts (plans drafted from 12 Dec 2026; older ones have only the summary)
  notes?: { title: string; text: string }[]; years?: { when: string; steps: string[] }[]
  months?: { month: number; steps: string[] }[]; avoid?: { plant: string; why: string }[]
  // talking the plan over with the planner (13 Dec 2026)
  chat?: { role: 'person' | 'planner'; text: string; at: string; by?: string; changed?: boolean }[]; can_undo?: boolean
}
export type PlanLayout = {
  size_m: [number, number]
  areas: { name: string; kind: string; size_m2: number; middle: [number, number]; outline: [number, number][] }[]
  plants: { kind: string; sci?: string | null; layer?: string | null; at: [number, number]; planned?: boolean }[]
}
export type HarvestFactor = {
  key: string; icon: string; title: string; effect: 'helped' | 'hurt' | 'mixed' | 'cycle' | 'neutral' | 'unknown'
  value: string; compare: string; why?: string | null; window?: [string, string]
}
export type HarvestSeason = {
  year: number; label: string; kg: number; dry_kg: number | null; lots: number; first: string; last: string
  plants: number; bearing: number | null; young: number; picked_plants: number; per_plant: number | null
  verdict: 'first' | 'good' | 'poor' | 'usual' | null; change_pct?: number
}
export type HarvestCropWhy = {
  crop: string; key: string; known: boolean; seasons: HarvestSeason[]; focus: string; factors: HarvestFactor[]
  years: Record<string, { label: string; by_year: Record<string, { rain_mm: number; wet_days: number; dry_spell: number; trigger_on?: string | null; shower_on?: string | null }> }>
  cycle: string | null; headline: string; sure: string
  about: { pollinated?: string | null; source?: string | null; bearing?: string | null; alternate?: string | null }
  learn: string[]
}
export type HarvestWhy = { crops: HarvestCropWhy[]; weather_years: number[]; how: string }
export type Plans = { plans: Plan[]; goals: Record<string, string>; designer: Designer; layout: PlanLayout }

export type StationSettings = {
  host?: string | null; user?: string | null; key?: string | null; db?: string | null; site?: string | null
  records: number; first?: string | null; last?: string | null; synced?: string | null; problem?: string | null
  uploads?: boolean; upload_key_made?: string | null; uploader?: string | null
}
export type WeatherNow = {
  at?: number | null; temp_c?: number | null; feels_c?: number | null; dew_c?: number | null; rh?: number | null
  wind_ms?: number | null; gust_ms?: number | null; wind_from?: string | null; pressure_hpa?: number | null
  trend_hpa?: number | null; rain_rate_mmh?: number | null; rain_today_mm?: number | null
  today?: { t_min?: number | null; t_max?: number | null; gust_max_ms?: number | null }
  sunrise?: string | null; sunset?: string | null; name?: string | null
}
export type LiveWeather = { site?: string | null; source: 'site' | 'station' | null; now: WeatherNow | null; problem?: string | null }

export type BirdSource = 'htw' | 'go' | 'pi'
export type Birds = {
  use: BirdSource | null; go: string; pi: { host?: string; user?: string | null; key?: string | null; db?: string | null }
  htw_link: string; days: Record<string, number>; synced: Record<BirdSource, string | null>; problems: Record<BirdSource, string>
}

export type CertStatus = 'done' | 'going' | 'todo' | 'na' | 'warn' | 'info'
export type CertItem = {
  key: string; what: string; proof: string; how: 'auto' | 'manual'; status: CertStatus; says: string
  progress?: number; due?: string; start?: string; mine?: boolean; evidence?: string | null; notes?: string | null; checked_on?: string | null
}
export type Cert = {
  uid: string; std: string | null; name: string; title: string; about: string | null; scope: string | null; status: string | null
  applied_on: string | null; certified_on: string | null; expires_on: string | null; body: string | null; number: string | null
  notes: string | null; organic_since: string | null; sources: { title: string; url: string }[]; checked: string
  items: CertItem[]; done: number; total: number
}
export type CertFlag = { uid: string; at: string; kind: string; word: string; what: string; words: string }
export type Certs = {
  certs: Cert[]; flags: CertFlag[]; due: { cert: string; what: string; on: string }[]; designer: Designer
  facts: { tree_kinds: number; layers: string[]; tallest_m: number | null; areas: number; diary_months: number }
}

export type StoryText = { title: string; opening: string; chapters: { years: string; heading: string; text: string }[]; ahead: string }
export type StoryYear = {
  year: number; planted: number; still_growing: number; first_recorded_count: number; birds_heard_kinds: number; rain_mm: number | null
  work?: Record<string, number>; planted_kinds?: string[]; photo_count?: number
  photos?: { path: string; day: string; caption: string | null }[]; faces?: { what: string; photo: string; credit: string | null }[]
}
export type FarmStory = {
  story: { at: string; by: string; story: StoryText } | null
  versions?: { at: string; by: string | null; title: string | null }[]
  facts: { years: StoryYear[]; now: { living_plants: number; kinds: number; layers: string[]; bird_kinds_heard_last_90_days: number } }
}

export type WxHour = { time: string; t: number | null; rain_mm: number | null; symbol?: string | null; humidity?: number | null; wind_ms?: number | null }
export type WxDay = { date: string; t_mean: number | null; t_max: number | null; t_min: number | null; rain_mm: number | null; humidity: number | null; wind_ms: number | null; measured: boolean }
export type WxFcDay = { date: string; t_min: number; t_max: number; rain_mm: number; rain_prob: number | null; wind_max_kmh: number; humidity: number | null; symbol: string | null }
export type WxAdvice = { tone: 'rain' | 'dry' | 'heat' | 'wind' | 'damp' | 'good'; when: string; what: string; do: string }
export type WxBoard = {
  today: string; lat: number | null; lon: number | null
  now: { provider: 'station' | 'forecast'; t: number | null; feels?: number | null; humidity: number | null; wind_ms: number | null; gust_ms?: number | null; wind_from: number | null
    pressure_hpa?: number | null; trend_hpa?: number | null; symbol?: string | null; today?: { t_min: number; t_max: number } | null; sunrise?: string; sunset?: string } | null
  hours: WxHour[]; rain_next_24h_mm: number
  rain_today: { mm: number; measured: boolean; hours: number[] | null; until_hour?: number } | null
  days: WxDay[]; normal: { t_mean: number[]; rain_mm_per_day: number[] } | null; station_days: number; station_site: string | null; station_name?: string | null
  forecast: { name: string; link: string | null; credit: string; days: WxFcDay[]; fetched_at: string; provider: string } | null
  advice: WxAdvice[]; errors: string[]; credits: string[]
}
export type ForecastSettings = { provider: 'met' | 'open-meteo' | 'custom'; url: string; format: 'open-meteo' | 'met'; name: string; link: string; has_key: boolean; providers: { id: string; name: string; credit?: string }[] }

export type JobId = 'insects' | 'hunters' | 'wetland' | 'fruit' | 'seeds' | 'nectar' | 'cleanup' | 'allround' | 'plants'

export type MoneyReceipt = { uid: string; name: string; kind: 'photo' | 'document'; caption: string | null }
export type MoneyLine = { group?: 'place' | 'setup' | 'running';
  uid: string; day: string; kind: 'expense' | 'sale'; amount: number; currency: string; category: string | null
  supplier: string | null; what: string | null; quantity: number | null; unit: string | null; invoice_no: string | null
  organic: 'certified' | 'allowed' | 'not_allowed' | 'unsure' | null; notes: string | null; updated_at: string
  input: boolean; flag: { word: string; what: string } | null; receipts: MoneyReceipt[]
  amount_base: number | null; rate: number | null; rate_to: string | null
  task?: string | null
  area_uid?: string | null
  crop?: string | null
  asset_uid?: string | null
  work_uid?: string | null
  made_by?: string | null          // the page whose record keeps this bill: its day and amount are changed there
}
export type MoneyGroup = { key: 'place' | 'setup' | 'running'; label: string; spent: number; lines: number }
export type Money = {
  groups: MoneyGroup[]
  farming: { spent: number; sold: number; net: number; how: string }
  years: number[]
  lines: MoneyLine[]
  money: MoneySettings
  totals: { spent: number; sold: number; net: number; no_rate: number; lines: number; with_receipt: number; inputs: number; inputs_with_receipt: number; flags: number; inputs_unsure: number }
  by_category: { category: string; amount: number }[]
  by_month: { month: string; expense: number; sale: number }[]
  categories: { expense: string[]; sale: string[] }
  suppliers: string[]
}
export type MoneySettings = { base: string; display: string; rate: number | null; rate_day: string | null; currencies: string[]; credit: string | null; fresh?: boolean }
export type KindPage = {
  what: string; scientific: string | null; group: string | null
  job: { job: JobId; label: string; text: string; by: 'traits' | 'group' } | null
  traits: { eats?: string; habitat?: string; movement_text?: string; family?: string; crop_note?: string; status?: string; mass_g?: number }
  photo: string | null; photo_credit: string | null; first: string | null; last: string | null
  days_heard: number; calls: number; best: number | null; hourly: number[]; peak_hour: number | null
  months: { month: string; calls: number }[]; sources: string[]; seen_times: number
  links: { name: string; text: string; url: string }[]; bid: string | null
  sightings: { uid: string; day: string; how: string; source: string; detections?: number | null; quality?: string | null; observer?: string | null; url?: string | null }[]
}
export type CostKey = 'chem' | 'labour' | 'rat' | 'harvest' | 'wage' | 'sapling'
export type FarmCosts = {
  facts: Record<string, number>; first: string; last: string; starter: Record<string, number>
  costs: Record<CostKey, { value: number; bills: number; from: 'books' | 'typed' | 'starter'; how: string }>
  /** what the farm's own records give: the land, young trees come up by themselves, the main crop, sprays done */
  /** the facts the farmer typed in (the rest are starter values or come from the records) */
  typed?: string[]
  records?: { acres?: { value: number; how: string }; seedlings?: { value: number; how: string }
    crop_name?: { value: string; how: string }; sprays_done?: { value: number; how: string } }
}
export type HtwPic = { url: string; credit?: string | null; license?: string | null; license_url?: string | null; source?: string | null }
export type HtwCard = {
  bid: string; common: string | null; scientific: string | null; photo: HtwPic | null; art: HtwPic | null
  about: string | null; wikipedia: string | null; ebird: string | null
  traits: { job_text?: string; eats?: string; habitat?: string; movement_text?: string; status_text?: string; status_level?: string; crop_note?: string; watch_out?: string; family?: string; mass_g?: number }
  calls_total: number | null; last_7_days: Record<string, number>; hours_recent: number[]; page: string; fetched: string
}
export type FarmDoc = {
  uid: string; kind: string; kind_label: string; title: string; day: string | null; cert_uid: string | null; tags: string[]
  vault: boolean; source: string | null; file: string; name: string | null; size: number | null; sha256: string
  expires_on: string | null; extracted: Record<string, unknown> | null; status: 'new' | 'read' | 'checked'; notes: string | null
  created_at: string; updated_at: string; locked?: boolean
  reading?: { kind: string; by: string; at: string; data: Record<string, unknown> } | null
}
export type SoilTest = { uid: string; day: string | null; doc_uid: string; sample: string | null; ph: number | null; ec: number | null; oc_pct: number | null; n: number | null; p: number | null; k: number | null; attrs: { units?: string | null; others?: Record<string, string>; lab?: string | null } }
export type LandParcels = { parcels: { uid: string; doc_uid: string; extent_ha: number | null; survey_no?: string; village?: string; paper?: string }[]; locked: boolean; total_ha: number }
export type DocList = { docs: FarmDoc[]; kinds: Record<string, string>; counts: Record<string, number>; to_check: number }
export type VaultState = { set_up: boolean; open: boolean; seconds_left: number; created: string | null; papers: number }

export type TaskList = { uid: string; name: string; colour: string; sort: number; open?: number }
export type Task = {
  uid: string; title: string; notes: string | null; list_uid: string | null; due: string | null; due_time: string | null
  repeat: string | null; priority: number; status: 'open' | 'done' | 'dropped'; done_at: string | null; subject_uid: string | null
  source: 'user' | 'system' | 'ai'; reason: string | null; attrs: { steps?: { text: string; done: boolean }[]; key?: string; next_uid?: string }
  created_at: string; updated_at: string
}
export type TaskBoard = { tasks: Task[]; today: string; lists: TaskList[]; counts: { overdue: number; today: number; week: number; someday: number; open: number } }
export type TaskSuggestion = { key: string; title: string; due: string | null; reason: string; list: string; priority: number; subject_uid: string | null }
export type TaskParse = { title: string; due: string | null; due_time: string | null; repeat: string | null; priority: number; list: string | null }

export type PlanPlant = { name: string; sci: string; row: string; why: string; native: boolean }
export type PlanOption = { key: string; title: string; why: string; plants: PlanPlant[]; steps: { title: string; due: string }[]; source: 'researched' | 'ai' }
export type CertPlan = { cert: string; key: string; what: string; proof: string; rains_start: string; options: PlanOption[]; chosen: string[]
  tasks: { uid: string; title: string; due: string | null; status: string; done_at: string | null; option: string }[]; done: number; checked: string | null; added?: number }

export type RainYear = { year: number; nasa_mm: number; nasa_days: number; station_mm: number | null; station_days: number }
export type RainHistory = {
  online: boolean; years: RainYear[]; nasa_mean_mm: number | null; wettest: number | null; driest: number | null
  both: { month: string; station_mm: number; nasa_mm: number }[]; station_vs_nasa_pct: number | null
  onset: { year: number; on: string; doy: number; from: 'station' | 'nasa' }[]; south?: boolean; note: string; source: string
}

export type SeasonInsight = {
  onset: { year: number; on: string; doy: number; from: string }[]; usual_onset: string | null; usual_onset_label: string | null
  planting: { year: number; count: number; doy: number; on: string; after_rains_days: number | null }[]
  usual_planting_label: string | null; best_from_label: string | null; season_end_label: string | null
  south?: boolean; best_from_doy: number | null; season_end_doy: number | null; usual_onset_doy: number | null; usual_planting_doy: number | null
  curve: { doy: number; full_pct: number }[]; findings: string[]; years: number; station_years: number[]; online: boolean; how: string
}

export type AssistantProposal = { action: 'add' | 'move' | 'done'; task: string | null; title: string; due: string | null; why: string; state: 'proposed' | 'accepted' | 'declined' }
export type AssistantMessage = { id?: number; role: 'farmer' | 'assistant'; text: string; at: string; proposals?: AssistantProposal[]; model?: string }

/** Offline AI setup (GET /journal/offline-ai): Ollama, its models, and what this computer can run. */
export type OfflineModel = {
  model: string; download_gb: number; ram_min_gb: number; ram_good_gb: number; about: string
  level: 'good' | 'slow' | 'no'; disk_ok: boolean; can_download: boolean; words: string; installed: boolean
}
export type OfflineAI = {
  ollama: { installed: boolean; running: boolean; version: string | null }
  installed: string[]
  system: { ram_gb: number | null; apple_silicon: boolean; gpu_gb: number | null; disk_free_gb: number | null; models_dir: string }
  models: OfflineModel[]
  suggest: string | null
  heavy: string
  data: string
  install_steps: string[]
  pull: { model: string | null; running: boolean; done: boolean; error: string | null; status: string; completed: number; total: number }
  chosen: string
  on_server: boolean
  /** The models Ollama has (any, not only the table's), each with whether a newer version is out (null: not asked yet). */
  here?: { name: string; size_gb: number; listed: boolean; in_use: boolean; newer: boolean | null | undefined }[]
  updates?: { checked: string | null; error: string; auto: boolean }
}
