// The farm's money on the phone: which currency a new farm starts with, and how an amount is written in it. Rupees keep
// Indian grouping (₹1,25,000); other currencies are grouped in threes ($125,000). Tested in tests/currency.test.ts.

/** What Settings offers; a paired farm uses the computer's, whatever it is. */
export const CURRENCIES = ['INR', 'USD', 'EUR', 'GBP', 'AUD', 'CAD', 'NZD', 'LKR', 'NPR', 'BDT', 'KES', 'TZS', 'UGX', 'NGN', 'GHS', 'ZAR', 'IDR', 'PHP', 'THB', 'VND', 'MYR', 'BRL', 'MXN', 'COP', 'AED']
const SIGN: Record<string, string> = { INR: '₹', USD: '$', EUR: '€', GBP: '£', AUD: 'A$', CAD: 'C$', NZD: 'NZ$', JPY: '¥', PHP: '₱', VND: '₫', NGN: '₦', BRL: 'R$', ZAR: 'R' }
const OF: Record<string, string> = {
  IN: 'INR', US: 'USD', GB: 'GBP', AU: 'AUD', CA: 'CAD', NZ: 'NZD', LK: 'LKR', NP: 'NPR', BD: 'BDT', KE: 'KES', TZ: 'TZS', UG: 'UGX', NG: 'NGN', GH: 'GHS',
  ZA: 'ZAR', ID: 'IDR', PH: 'PHP', TH: 'THB', VN: 'VND', MY: 'MYR', BR: 'BRL', MX: 'MXN', CO: 'COP', AE: 'AED', JP: 'JPY', BT: 'INR',
  ...Object.fromEntries('AT BE CY DE EE ES FI FR GR HR IE IT LT LU LV MT NL PT SI SK'.split(' ').map((c) => [c, 'EUR'])),
}

/** A new farm's currency: India's clock says rupees whatever language the phone is in, else the phone's country. */
export function currencyFor(locale: string, timezone: string): string {
  if (timezone === 'Asia/Kolkata' || timezone === 'Asia/Calcutta') return 'INR'
  const region = /[-_]([A-Z]{2})\b/.exec(locale)?.[1]
  return (region && OF[region]) || 'INR'
}
export const signOf = (cur: string): string => SIGN[cur] ?? `${cur} `

/** 1,25,000 (rupees) or 125,000; parts of a whole only when there are some. */
export function grouped(x: number, cur: string): string {
  const [whole, frac] = Math.abs(Math.round(x * 100) / 100).toFixed(2).split('.')
  const last3 = whole.slice(-3), rest = whole.slice(0, -3)
  const g = rest ? rest.replace(cur === 'INR' ? /\B(?=(\d{2})+(?!\d))/g : /\B(?=(\d{3})+(?!\d))/g, ',') + ',' + last3 : last3
  return frac !== '00' ? `${g}.${frac}` : g
}
