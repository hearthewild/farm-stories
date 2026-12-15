// What is new on the farm since this window last looked, told apart from what this window saved itself.

export type Stamp = { ids: number[]; rest: string }   // the newest changes (newest first), and what undo/redo and the OK list say

/** Did someone else change the farm between two looks? `own`: changes this window saved; `saved`: it saved something
 * in between (an undo or an approval moves `rest` without a change of its own in the list). */
export function isNews(was: Stamp, now: Stamp, own: ReadonlySet<number>, saved: boolean): boolean {
  const top = was.ids[0] ?? 0
  if (now.ids.some((id) => id > top && !own.has(id))) return true
  return now.rest !== was.rest && !saved
}
