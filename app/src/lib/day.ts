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

// Making a formatter takes far longer than using it, and a long list asks for thousands: each is made once and kept.
const dates = new Map<string, Intl.DateTimeFormat>(), numbers = new Map<string, Intl.NumberFormat>()
/** A YYYY-MM-DD day in the computer's own words. Read and written as UTC, so it is the same day in every time zone. */
export function dayWords(day: string, o: Intl.DateTimeFormatOptions): string {
  const t = new Date(day + 'T12:00:00Z'), k = JSON.stringify(o)
  if (isNaN(t.getTime())) return 'Invalid Date'
  let f = dates.get(k)
  if (!f) dates.set(k, f = new Intl.DateTimeFormat(undefined, { ...o, timeZone: 'UTC' }))
  return f.format(t)
}
/** A number formatter, kept as above. */
export function numberFormat(locale: string | undefined, o: Intl.NumberFormatOptions): Intl.NumberFormat {
  const k = `${locale}|${JSON.stringify(o)}`
  let f = numbers.get(k)
  if (!f) numbers.set(k, f = new Intl.NumberFormat(locale, o))
  return f
}
