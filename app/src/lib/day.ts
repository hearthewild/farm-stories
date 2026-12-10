/** A day as YYYY-MM-DD in the farm's own (local) time. Date.toISOString() is UTC: in India it gives yesterday's date
 * before 5:30 am, and turns a local midnight (new Date(y, m, d)) into the day before. */
export const localDay = (d: Date = new Date()) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** The day after a YYYY-MM-DD day: for the engine's day ranges, whose end is exclusive (a picked "to" is inclusive). */
export const nextDay = (day: string) => {
  const [y, m, d] = day.slice(0, 10).split('-').map(Number)
  return localDay(new Date(y, m - 1, d + 1))
}

/** The day n days before a YYYY-MM-DD day (n = 29 gives the first day of "the last 30 days", today included). */
export const daysBefore = (day: string, n: number) => {
  const [y, m, d] = day.slice(0, 10).split('-').map(Number)
  return localDay(new Date(y, m - 1, d - n))
}
