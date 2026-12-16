// What the farm's weather still says when it is read later in the field. Tested in mobile/tests/day.test.ts.

/** How old a reading is now, in minutes: its age when the phone fetched it, and the time since. */
export const readingAge = (ageMin: number | null | undefined, fetchedAt: string, now: number): number =>
  (ageMin ?? 0) + Math.max(0, (now - Date.parse(fetchedAt)) / 60000)
export const STILL_NOW = 120      // minutes: after that the air has changed, and "fine for spraying now" may be wrong

/** The last 30 days' rain: the computer lists this year first, then the years before. */
export const rain30 = (years: { rain_mm?: number | null }[] | null | undefined, usual: number | null | undefined) =>
  years?.length ? { mm: years[0]?.rain_mm, usual } : undefined
