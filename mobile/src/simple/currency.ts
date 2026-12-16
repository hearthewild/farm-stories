// The farm's currency on this phone: the farm file's (farm_meta money.base, as the engine keeps it); a phone that
// shares a computer's farm takes the computer's at each sync (src/sync.ts).
import { farmDb, hasFarm } from '../farm/phone'
import { baseCurrency } from '../farm/store.ts'
import { currencyFor } from '../lib/currency.ts'
import { setMoneyIn } from '../i18n/index.ts'

const phones = (): string => { const o = Intl.DateTimeFormat().resolvedOptions(); return currencyFor(o.locale ?? '', o.timeZone ?? '') }
export const farmCurrency = (): string => { try { return hasFarm() ? baseCurrency(farmDb()) : phones() } catch { return phones() } }
/** Amounts are shown in the farm's currency from now on: at start, and after any change to the farm. */
export const refreshMoney = (): void => setMoneyIn(farmCurrency())

/** Count in another currency. What is already written in the old one keeps its numbers (`relabel`). */
export function setCurrency(code: string, relabel: boolean): void {
  const db = farmDb(), was = baseCurrency(db)
  if (code === was) return
  db.tx(() => {
    if (relabel) db.run('UPDATE expenses SET currency = ?, updated_at = ? WHERE currency = ?', [code, new Date().toISOString(), was])
    db.run('INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)', ['money', JSON.stringify({ base: code, display: code })])
  })
}
