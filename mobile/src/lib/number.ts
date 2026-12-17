// A number as people type it on the farm: 1,20,000 · 1,250.50 · 2,5 · ₹ 500 · ೧೨೦ (Kannada, Tamil and Hindi digits).
// What can't be read in full is null, never a part of it (16 Dec: 1,250 was kept as 1.25).
const LOCAL = /[೦-೯௦-௯०-९]/g
const digit = (ch: string) => String((ch.charCodeAt(0) - 6) % 16)   // each script's 0 sits at …6 in Unicode

export const plainDigits = (t: string) => t.replace(LOCAL, digit)

const bare = (typed: string) => plainDigits(typed).replace(/[₹$€£¥₱₫₦\s]/g, '').replace(/^(rs\.?|[a-z]{3})(?=\d)/i, '')

export function readNumber(typed: string): number | null {
  const t = bare(typed)
  if (/^0,\d+$/.test(t)) return parseFloat(t.replace(',', '.'))                                   // 0,125: nothing is grouped after a 0
  if (/^\d{1,3}(,\d{2,3})*,\d{3}(\.\d*)?$/.test(t)) return parseFloat(t.replace(/,/g, ''))      // grouped: 1,250 · 1,20,000
  if (/^\d{1,3}(\.\d{3})+,\d{1,2}$/.test(t)) return parseFloat(t.replace(/\./g, '').replace(',', '.'))  // 1.250,50 as in Europe
  if (/^[1-9]\d{0,2}(\.\d{3}){2,}$/.test(t)) return parseFloat(t.replace(/\./g, ''))              // 1.250.000
  if (/^\d+,\d{1,2}$/.test(t)) return parseFloat(t.replace(',', '.'))                             // 2,5 kilos
  if (/^(\d+\.?\d*|\.\d+)$/.test(t)) return parseFloat(t)
  return null
}

/** A sum of money. Nobody writes a thousandth of a rupee or a euro, so here 1.250 is 1250 (in kilos it is 1.25). */
export function readMoney(typed: string): number | null {
  const t = bare(typed)
  return /^[1-9]\d{0,2}\.\d{3}$/.test(t) ? parseFloat(t.replace('.', '')) : readNumber(typed)
}

/** A pairing code as the farm keeps it, 1234-5678-9012, however it was typed: no dashes, spaces, another script's digits. */
export function pairingCode(typed: string): string {
  const d = plainDigits(typed).replace(/[\s\u2010-\u2015-]/g, '')
  return /^\d{12}$/.test(d) ? `${d.slice(0, 4)}-${d.slice(4, 8)}-${d.slice(8)}` : typed.trim()
}
