// Days as this phone's calendar has them. A saved time is in UTC, whose day in India is still yesterday until 5:30 in
// the morning, so a day is never cut out of the time's text. Tested in mobile/tests/day.test.ts.
const pad = (n: number) => String(n).padStart(2, '0')
export const dayString = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
/** The day an entry belongs to, on this phone's calendar. */
export function dayOfStamp(at: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(at)) return at
  const t = new Date(at)
  return isNaN(t.getTime()) ? at.slice(0, 10) : dayString(t)
}
/** The last `days` days, oldest first. */
export const lastDays = (days: number, now: Date): string[] =>
  Array.from({ length: days }, (_, i) => dayString(new Date(now.getFullYear(), now.getMonth(), now.getDate() - (days - 1 - i), 12)))
/** Today, this month, and a week from today. */
export const aroundToday = (now: Date) => ({ day: dayString(now), month: dayString(now).slice(0, 7),
  week: dayString(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 7, 12)) })

/** Milliseconds gone by since a moment. One that seems to be ahead was noted by a clock put right since: long ago then,
 *  so that a sync or a backup waiting for its time is made now, not once the clock has caught up. */
export function since(at: number): number {
  const ms = Date.now() - at
  return ms >= -1000 ? ms : Infinity   // NaN too: no moment at all
}
