// The farm file keeps the computer's English names for kinds of money and work; these say them in the farmer's language.
import { t, type Key } from './index.ts'

const slug = (s: string) => s.toLowerCase().replace(/[^a-z]+/g, '_').replace(/^_|_$/g, '')
export const catName = (cat: string): string => { const k = `cat_${slug(cat)}` as Key; const v = t(k); return v === k ? cat : v }
export const taskName = (task: string): string => { const k = `task_${slug(task)}` as Key; const v = t(k); return v === k ? task : v }
