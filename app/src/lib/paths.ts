// Paths and shortcut keys as each computer writes them. The farm server hands the app real paths from this computer:
// /Users/asha/Documents/Farm Stories/farm.gpkg on a Mac, C:\Users\asha\Documents\Farm Stories\farm.gpkg on Windows.
// Nothing is imported here, so `npm test` (node --test) checks this file as it is: see app/tests/paths.test.ts.

export type OS = 'mac' | 'windows' | 'other'

export function osOf(platform: string, userAgent = ''): OS {
  if (/^(Mac|iPhone|iPad)/i.test(platform) || /Mac OS X/.test(userAgent)) return 'mac'
  if (/^Win/i.test(platform) || /Windows NT/.test(userAgent)) return 'windows'
  return 'other'
}

export const OS_NAME: OS = typeof navigator === 'undefined' ? 'other' : osOf(navigator.platform ?? '', navigator.userAgent ?? '')

/** The shortcut key in hints: ⌘ on a Mac, Ctrl+ elsewhere. The app listens for both everywhere. */
export const keyOf = (os: OS = OS_NAME) => ({ mod: os === 'mac' ? '⌘' : 'Ctrl+', shiftMod: os === 'mac' ? '⇧⌘' : 'Ctrl+Shift+', enter: os === 'mac' ? '↩' : 'Enter' })
export const KEY = keyOf()

/** The folders and file of a path, split at / and at \ (Windows). */
export const pathParts = (p: string) => p.split(/[\\/]+/).filter(Boolean)

/** The file's own name, "farm.gpkg", from either kind of path. */
export const baseName = (p: string) => pathParts(p).pop() ?? ''

/** "farm.gpkg" in "…/Farm Stories" → "Farm Stories"; a file named for its farm keeps its own name. */
export function farmLabel(path: string): string {
  const parts = pathParts(path)
  const file = (parts.pop() ?? path).replace(/\.gpkg$/i, '')
  return file.toLowerCase() === 'farm' && parts.length && !/^[A-Za-z]:$/.test(parts[parts.length - 1]) ? parts[parts.length - 1] : file
}

/** A path made shorter to show: the home folder becomes ~ on a Mac or Linux, and is left out on Windows. */
export const shortPath = (p: string) => p.replace(/^\/(?:Users|home)\/[^/]+/, '~').replace(/^[A-Za-z]:\\Users\\[^\\]+\\/i, '')

/** The command that starts a farm by hand from the engine folder, in this computer's own terminal (PowerShell on
 *  Windows). Without a file, the farm in Documents › Farm Stories. */
export function serveCommand(file?: string, os: OS = OS_NAME): string {
  if (os === 'windows') return `py -X utf8 -m farmstories serve "${file ?? '$HOME\\Documents\\Farm Stories\\farm.gpkg'}"`
  return `python3 -m farmstories serve ${file ? `"${file}"` : '~/"Documents/Farm Stories/farm.gpkg"'}`
}
