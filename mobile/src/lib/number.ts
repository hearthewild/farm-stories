// A number as people type it on the farm: 1,20,000 · 1,250.50 · 2,5 · ₹ 500 · ೧೨೦ (Kannada, Tamil and Hindi digits).
// What can't be read in full is null, never a part of it (16 Dec: 1,250 was kept as 1.25).
const LOCAL = /[೦-೯௦-௯०-९]/g
const digit = (ch: string) => String((ch.charCodeAt(0) - 6) % 16)   // each script's 0 sits at …6 in Unicode

export const plainDigits = (t: string) => t.replace(LOCAL, digit)

export function readNumber(typed: string): number | null {
  const t = plainDigits(typed).replace(/[₹$€£¥₱₫₦\s]/g, '').replace(/^(rs\.?|[a-z]{3})(?=\d)/i, '')
  if (/^\d{1,3}(,\d{2,3})*,\d{3}(\.\d*)?$/.test(t)) return parseFloat(t.replace(/,/g, ''))      // grouped: 1,250 · 1,20,000
  if (/^\d{1,3}(\.\d{3})+,\d{1,2}$/.test(t)) return parseFloat(t.replace(/\./g, '').replace(',', '.'))  // 1.250,50 as in Europe
  if (/^\d+,\d{1,2}$/.test(t)) return parseFloat(t.replace(',', '.'))                             // 2,5 kilos
  if (/^(\d+\.?\d*|\.\d+)$/.test(t)) return parseFloat(t)
  return null
}
