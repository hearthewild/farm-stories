// The farm file keeps the computer's English names for kinds of money and work; these say them in the farmer's language.
import { t, type Key } from './index.ts'
import type { MoneyLine } from '../farm/totals.ts'

const slug = (s: string) => s.toLowerCase().replace(/[^a-z]+/g, '_').replace(/^_|_$/g, '')
export const catName = (cat: string): string => { const k = `cat_${slug(cat)}` as Key; const v = t(k); return v === k ? cat : v }
/** A line of the books in the farmer's words: the computer writes a work day's as "Name: weeding". */
export const lineName = (l: MoneyLine): string => l.task != null ? `${l.supplier ? l.supplier + ': ' : ''}${l.task ? taskName(l.task) : t('farm_work')}`
  : l.what || catName(l.category ?? 'Other')
export const taskName = (task: string): string => { const k = `task_${slug(task)}` as Key; const v = t(k); return v === k ? task : v }
/** A moment in a plant's story. The farm file says "Taken out: why" in the computer's English; a moment with no words is
 *  its kind ("Watered"). */
export function momentName(n: { kind: string; text: string }): string {
  if (n.kind === 'died') return `${t('plant_dead')}${n.text ? ': ' + n.text : ''}`
  const out = n.kind === 'note' ? /^Taken out(?:: ([^]*))?$/.exec(n.text) : null
  if (out) return `${t('plant_removed')}${out[1] ? ': ' + out[1] : ''}`
  const k = `moment_${slug(n.kind)}` as Key, v = t(k)
  return n.text || (v === k ? n.kind.replace(/_/g, ' ') : v)
}
