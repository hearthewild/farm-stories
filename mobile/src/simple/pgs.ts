// The farm's record for PGS-India (Participatory Guarantee System): a PDF made on the phone from the farm's own
// records for a year — inputs bought and put on the land, the work done, harvests and sales — with room for the
// local group's peer-review signatures. Shared through the phone's share sheet; nothing goes to us.
import * as Print from 'expo-print'
import { shareFile } from './shareFile'
import { File, Paths } from 'expo-file-system'
import { farmDb } from '../farm/phone'
import { meta } from '../farm/store.ts'
import { rows } from '../farm/records.ts'
import { simpleTotals } from '../farm/totals.ts'
import { kg, money, moneyOf, t } from '../i18n/index.ts'
import { catName, taskName } from '../i18n/names'

const INPUTS = ['Seeds and plants', 'Manure and compost', 'Organic sprays', 'Fertiliser', 'Pest control', 'Animal feed']
const esc = (s: unknown) => String(s ?? '').replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[ch]!)

export function pgsHtml(year: string): string {
  const db = farmDb()
  const first = `${year}-01-01`, last = `${year}-12-31`
  const farm = meta(db, 'farm_name') ?? ''
  const inputs = db.all<{ day: string; category: string; what: string | null; supplier: string | null; amount: number; currency: string; organic: string | null }>(
    `SELECT day, category, what, supplier, amount, currency, organic FROM expenses WHERE deleted_at IS NULL AND kind = 'expense' AND day BETWEEN ? AND ? ` +
    `AND category IN (${INPUTS.map(() => '?').join(',')}) ORDER BY day`, [first, last, ...INPUTS])
  const work = rows(db, 'work_days', 'day BETWEEN ? AND ?', [first, last])
  const byTask = new Map<string, number>()
  for (const w of work) byTask.set(String(w.task ?? 'other'), (byTask.get(String(w.task ?? 'other')) ?? 0) + Number(w.days || (w.hours ? Number(w.hours) / 8 : 0)))
  const lots = rows(db, 'harvest_lots', 'day BETWEEN ? AND ?', [first, last]).reverse()
  const sales = db.all<{ day: string; category: string | null; what: string | null; supplier: string | null; amount: number; currency: string }>(
    "SELECT day, category, what, supplier, amount, currency FROM expenses WHERE deleted_at IS NULL AND kind = 'sale' AND day BETWEEN ? AND ? ORDER BY day", [first, last])
  const tot = simpleTotals(db, first, last)
  const flagged = (x: { what: string | null; category: string }) => /urea|dap|npk|chemical|pesticide|herbicide|glyphosate|यूरिया|ಯೂರಿಯಾ|யூரியா/i.test(`${x.what ?? ''} ${x.category}`)
  const table = (head: string[], body: string[][]) =>
    `<table><thead><tr>${head.map((h) => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${body.length ? body.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('') : `<tr><td colspan="${head.length}">${esc(t('nothing_yet'))}</td></tr>`}</tbody></table>`
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    body{font-family:-apple-system,Roboto,'Noto Sans',sans-serif;font-size:11pt;color:#14281c;margin:28px}
    h1{font-size:18pt;margin:0}h2{font-size:13pt;margin:22px 0 6px;border-bottom:2px solid #1f6f4a}
    table{width:100%;border-collapse:collapse}th,td{border:1px solid #c9d3cc;padding:4px 6px;text-align:left;vertical-align:top}
    th{background:#eef5f0}.warn{color:#9a3e1b;font-weight:bold}.sign{display:flex;gap:30px;margin-top:40px}.sign div{flex:1;border-top:1px solid #000;padding-top:4px}
    .muted{color:#4d5d52}</style></head><body>
    <h1>${esc(t('pgs_title'))}</h1>
    <p><b>${esc(t('farm_name'))}:</b> ${esc(farm)} &nbsp; <b>${esc(t('pgs_year'))}:</b> ${esc(year)}</p>
    <p class="muted">${esc(t('pgs_about'))}</p>
    <h2>1. ${esc(t('pgs_inputs'))}</h2>
    ${table([t('day'), t('for_what'), t('what_placeholder'), t('shop'), t('how_much')], inputs.map((x) => [
      esc(x.day), esc(catName(x.category)), (flagged(x) ? `<span class="warn">⚠ ${esc(x.what)}</span>` : esc(x.what)), esc(x.supplier), esc(moneyOf(x.amount, x.currency))]))}
    ${inputs.some(flagged) ? `<p class="warn">⚠ ${esc(t('pgs_flagged'))}</p>` : ''}
    <h2>2. ${esc(t('pgs_work'))}</h2>
    ${table([t('what_work'), t('days_worked')], [...byTask.entries()].map(([k, v]) => [esc(taskName(k)), esc(Math.round(v * 10) / 10)]))}
    <h2>3. ${esc(t('harvests'))}</h2>
    ${table([t('day'), t('crop'), t('how_many_kg'), t('xl_code')], lots.map((l) => [esc(l.day), esc(l.crop), esc(l.weight_kg != null ? kg(Number(l.weight_kg)) : ''), esc(l.code)]))}
    <p><b>${esc(t('picked'))}:</b> ${esc(kg(tot.harvest.kg))}</p>
    <h2>4. ${esc(t('pgs_sales'))}</h2>
    ${table([t('day'), t('for_what'), t('what_placeholder'), t('buyer'), t('how_much')], sales.map((s) => [esc(s.day), esc(catName(s.category ?? 'Other produce')), esc(s.what), esc(s.supplier), esc(moneyOf(s.amount, s.currency))]))}
    <p><b>${esc(t('money_in'))}:</b> ${esc(money(tot.money.sold))} &nbsp; <b>${esc(t('money_out'))}:</b> ${esc(money(tot.money.spent))}</p>
    <h2>5. ${esc(t('pgs_declaration'))}</h2>
    <p>${esc(t('pgs_declaration_text'))}</p>
    <div class="sign"><div>${esc(t('pgs_farmer_sign'))}</div><div>${esc(t('pgs_peer_sign'))}</div><div>${esc(t('pgs_group_sign'))}</div></div>
    <p class="muted" style="margin-top:30px">${esc(t('pgs_made_with'))}</p>
  </body></html>`
}

export async function sharePgs(year: string): Promise<void> {
  const { uri } = await Print.printToFileAsync({ html: pgsHtml(year) })
  // Print names the file with a random id: give it a name the farmer will know in WhatsApp or Files.
  const named = new File(Paths.cache, `PGS-India-${year}.pdf`)
  if (named.exists) named.delete()
  new File(uri).moveSync(named)
  await shareFile(named.uri, { mimeType: 'application/pdf', UTI: 'com.adobe.pdf', title: t('pgs_title') })
}
