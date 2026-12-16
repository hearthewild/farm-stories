// The currency a new farm counts in: its country's, told by the computer's clock, else by its language and region.

const EURO = 'Amsterdam Andorra Athens Berlin Bratislava Brussels Busingen Dublin Helsinki Lisbon Ljubljana Luxembourg Madrid Malta Mariehamn Monaco Paris Podgorica Riga Rome San_Marino Tallinn Vatican Vienna Vilnius Zagreb'.split(' ')
const ZONE: Record<string, string> = {
  'Asia/Kolkata': 'INR', 'Asia/Calcutta': 'INR', 'Asia/Thimphu': 'INR', 'Asia/Colombo': 'LKR', 'Asia/Kathmandu': 'NPR', 'Asia/Katmandu': 'NPR', 'Asia/Dhaka': 'BDT',
  'Asia/Dubai': 'AED', 'Asia/Jakarta': 'IDR', 'Asia/Makassar': 'IDR', 'Asia/Jayapura': 'IDR', 'Asia/Pontianak': 'IDR', 'Asia/Manila': 'PHP', 'Asia/Bangkok': 'THB',
  'Asia/Ho_Chi_Minh': 'VND', 'Asia/Saigon': 'VND', 'Asia/Kuala_Lumpur': 'MYR', 'Asia/Kuching': 'MYR', 'Asia/Singapore': 'SGD', 'Asia/Tokyo': 'JPY', 'Asia/Nicosia': 'EUR',
  'Africa/Nairobi': 'KES', 'Africa/Dar_es_Salaam': 'TZS', 'Africa/Kampala': 'UGX', 'Africa/Lagos': 'NGN', 'Africa/Accra': 'GHS', 'Africa/Johannesburg': 'ZAR',
  'Europe/London': 'GBP', 'Europe/Belfast': 'GBP', 'Europe/Zurich': 'CHF', 'Europe/Stockholm': 'SEK', 'Europe/Oslo': 'NOK', 'Europe/Copenhagen': 'DKK', 'Europe/Warsaw': 'PLN',
  'Pacific/Auckland': 'NZD', 'America/Sao_Paulo': 'BRL', 'America/Mexico_City': 'MXN', 'America/Bogota': 'COP', 'America/Toronto': 'CAD', 'America/Vancouver': 'CAD', 'America/Winnipeg': 'CAD', 'America/Edmonton': 'CAD', 'America/Halifax': 'CAD',
  ...Object.fromEntries(EURO.map((c) => [`Europe/${c}`, 'EUR'])),
}
const REGION: Record<string, string> = {
  IN: 'INR', US: 'USD', GB: 'GBP', AU: 'AUD', CA: 'CAD', NZ: 'NZD', LK: 'LKR', NP: 'NPR', BD: 'BDT', KE: 'KES', TZ: 'TZS', UG: 'UGX', NG: 'NGN', GH: 'GHS', ZA: 'ZAR',
  ID: 'IDR', PH: 'PHP', TH: 'THB', VN: 'VND', MY: 'MYR', SG: 'SGD', BR: 'BRL', MX: 'MXN', CO: 'COP', AE: 'AED', JP: 'JPY', BT: 'INR', CH: 'CHF', SE: 'SEK', NO: 'NOK', DK: 'DKK', PL: 'PLN',
  ...Object.fromEntries('AT BE CY DE EE ES FI FR GR HR IE IT LT LU LV MT NL PT SI SK'.split(' ').map((c) => [c, 'EUR'])),
}
/** What Settings and a bill offer besides the ones the European Central Bank publishes. */
export const MORE = ['LKR', 'NPR', 'BDT', 'KES', 'TZS', 'UGX', 'NGN', 'GHS', 'AED', 'VND', 'COP']

/** Null when it can't be told: then the farm keeps rupees until Settings says otherwise. */
export function currencyFor(timezone: string, locale: string): string | null {
  if (ZONE[timezone]) return ZONE[timezone]
  if (timezone.startsWith('Australia/')) return 'AUD'
  return REGION[/[-_]([A-Z]{2})\b/.exec(locale)?.[1] ?? ''] ?? null
}
