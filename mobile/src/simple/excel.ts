// "Excel" in Lite (beta feedback: "can we export data into Excel?"): the period shown (a month, a year or all time)
// as one Excel file, with a sheet each for money, work, harvests and plants, handed to the phone's share menu
// (WhatsApp, email, Drive, Files). Headings are in the phone's language; numbers stay numbers so Excel can add them.
import { File, Paths } from 'expo-file-system'
import { xlsx, type Sheet } from '../lib/xlsx'
import { moneyIn, moneyOf, t } from '../i18n/index.ts'
import { catName, lineName, taskName } from '../i18n/names'
import { monthSpan } from './bits'
import { lots, moneyLines, plantsOf, workDays } from './data'
import { shareFile } from './shareFile'

/** The workbook for a period: "2026-12", "2026", two days "2026-11-05~2026-12-14", or "all". */
export function farmSheets(period: string): Sheet[] {
  const [first, last] = monthSpan(period)
  const yes = t('yes'), no = t('no')
  const money = moneyLines(first, last).slice().sort((a, b) => a.day.localeCompare(b.day))
  const work = workDays(first, last).slice().sort((a, b) => a.day.localeCompare(b.day))
  const harvest = lots(first, last).slice().sort((a, b) => a.day.localeCompare(b.day))
  // plants: those planted in the period (all of them for "all time")
  const plants = plantsOf().filter((p) => period === 'all' || ((p.day ?? '') >= first && (p.day ?? '') <= last)).sort((a, b) => (a.day ?? '').localeCompare(b.day ?? ''))
  return [
    { name: t('tab_money'), rows: [
      [t('day'), t('money_in'), t('money_out'), t('xl_kind'), t('xl_what'), t('xl_who')],
      // in the farm's currency, so Excel can add them; a line paid in another says what was paid beside it
      ...money.map((l) => [l.day, l.kind === 'sale' ? l.base : null, l.kind === 'sale' ? null : l.base, catName(l.category ?? 'Other'),
        (l.what ? lineName(l) : '') + (l.currency === moneyIn() ? '' : ` (${moneyOf(l.amount, l.currency)})`) || null, l.supplier]),
    ] },
    { name: t('tab_work'), rows: [
      [t('day'), t('xl_person'), t('xl_work'), t('days_worked'), t('wages'), t('paid')],
      ...work.map((d) => [d.day, d.who, d.task ? taskName(d.task) : t('farm_work'), d.days, d.wage, d.paid ? yes : no]),
    ] },
    { name: t('tab_harvest'), rows: [
      [t('day'), t('xl_crop'), 'kg', t('xl_code'), t('sold')],
      ...harvest.map((l) => [l.day, l.crop, l.kg, l.code, l.fate === 'sold' ? yes : null]),
    ] },
    { name: t('tab_plants'), rows: [
      [t('plant_planted_col'), t('xl_plant'), t('xl_count'), t('xl_plot'), t('xl_status'), t('xl_ended'), t('xl_why'), t('xl_spot')],
      ...plants.map((p) => [p.day, p.label || p.name, p.count, p.plot, p.status === 'alive' ? t('xl_alive') : p.status === 'dead' ? t('plant_dead') : p.status === 'finished' ? t('plant_finished') : t('plant_removed'),
        p.ended_on, p.why, p.at ? yes : no]),
    ] },
  ]
}

/** Make the file and open the share menu. */
export async function shareExcel(period: string): Promise<void> {
  const name = `Farm-${period === 'all' ? t('all_time').replace(/\s+/g, '-') : period.replace('~', '_to_')}.xlsx`
  const f = new File(Paths.cache, name)
  if (f.exists) f.delete()
  f.create()
  f.writeSync(xlsx(farmSheets(period)))
  await shareFile(f.uri, { mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', UTI: 'org.openxmlformats.spreadsheetml.sheet', title: name })
}
