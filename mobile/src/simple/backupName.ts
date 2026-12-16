// Names for backup files, so one the phone didn't make is never written over or deleted. Tested in
// mobile/tests/backup.test.ts.
export const AUTO_NAME = 'FarmStories-auto.farmbackup'
const KEPT_NAME = 'FarmStories-before.farmbackup'

/** `name`, or name-2, name-3… when it is taken. */
export function freeName(name: string, taken: string[]): string {
  const [, stem, ext] = /^(.*?)(\.[^.]*)?$/.exec(name)!
  for (let n = 1; ; n++) { const x = n === 1 ? name : `${stem}-${n}${ext ?? ''}`; if (!taken.includes(x)) return x }
}
/** What a backup found on the phone is kept as. */
export const keepAs = (taken: string[]): string => freeName(KEPT_NAME, taken)
export const isKept = (name: string): boolean => /^FarmStories-before(-\d+)?\.farmbackup$/.test(name)

/** Which files in the farmer's folder are this phone's own last copy, to be replaced: the one it wrote (`wrote`), or,
 *  from before the name was remembered, any automatic one once it has made a copy there (`hadCopy`). */
export const ownCopies = (names: string[], wrote: string | null, hadCopy: boolean): string[] =>
  names.filter((n) => (wrote ? n === wrote : hadCopy && n.startsWith('FarmStories-auto')))
