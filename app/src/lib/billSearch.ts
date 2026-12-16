// Money and bills: the lines that have every word typed, in any year. Nothing is imported, so tests/billSearch.test.ts
// checks it as it is.
type Bill = { day: string; amount: number; kind: string; category?: string | null; supplier?: string | null; what?: string | null; invoice_no?: string | null; notes?: string | null; crop?: string | null; receipts?: { caption?: string | null }[] }
const plain = (s: string) => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/(\d),(?=\d)/g, '$1')

/** Words found in what was bought, the shop, the kind of cost, the bill's number, its notes, crop, file name, day and
 * amount ("3,650" finds 3650). */
export function findBills<T extends Bill>(lines: T[], typed: string): T[] {
  const words = plain(typed).replace(/₹/g, ' ').split(/\s+/).filter(Boolean)
  if (!words.length) return []
  return lines.filter((l) => {
    const text = plain([l.what, l.supplier, l.category, l.invoice_no, l.notes, l.crop, l.day, l.amount,
      new Date(l.day + 'T12:00:00').toLocaleDateString('en', { month: 'long' }), ...(l.receipts ?? []).map((r) => r.caption)].filter((x) => x != null).join(' \n '))
    return words.every((w) => text.includes(w))
  })
}
