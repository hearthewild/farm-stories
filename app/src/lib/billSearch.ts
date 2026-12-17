// Money and bills: the lines that have every word typed, in any year. Nothing is imported, so tests/billSearch.test.ts
// checks it as it is.
type Bill = { day: string; amount: number; kind: string; category?: string | null; supplier?: string | null; what?: string | null; invoice_no?: string | null; notes?: string | null; crop?: string | null; receipts?: { caption?: string | null }[] }
const plain = (s: string) => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/(\d),(?=\d)/g, '$1')

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
// What a line can be found by, worked out once for each line the farm sent (a changed bill comes as a new line): every
// key typed went through every year's bills again.
const texts = new WeakMap<Bill, string>()
const textOf = (l: Bill) => {
  let t = texts.get(l)
  if (t == null) texts.set(l, t = plain([l.what, l.supplier, l.category, l.invoice_no, l.notes, l.crop, l.day, l.amount,
    MONTHS[Number(l.day.slice(5, 7)) - 1], ...(l.receipts ?? []).map((r) => r.caption)].filter((x) => x != null).join(' \n ')))
  return t
}

/** Words found in what was bought, the shop, the kind of cost, the bill's number, its notes, crop, file name, day and
 * amount ("3,650" finds 3650). */
export function findBills<T extends Bill>(lines: T[], typed: string): T[] {
  const words = plain(typed).replace(/₹/g, ' ').split(/\s+/).filter(Boolean)
  if (!words.length) return []
  return lines.filter((l) => { const text = textOf(l); return words.every((w) => text.includes(w)) })
}
