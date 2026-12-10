// The farm server as the desktop app runs it (src-tauri/src/farm.rs). In a plain browser none of this exists and
// the app connects to whatever address and pairing code Settings holds.
export type FarmHost = { running: boolean; path: string | null; address: string; code: string | null; phone: string[]; recent: string[]; error: string | null; log: string | null
  /** the server that is the farm's home, when one is set (docs/SELF-HOSTING.md); its pairing code stays in Rust */
  server?: string | null
  /** the farm answers only this computer: no phones (Settings › Your farm) */
  alone?: boolean }

type T = { invoke: <R>(cmd: string, args?: Record<string, unknown>) => Promise<R> }
const tauri = () => (window as unknown as { __TAURI_INTERNALS__?: T }).__TAURI_INTERNALS__

export const hasHost = () => !!tauri()
export const hostStatus = () => tauri()!.invoke<FarmHost>('farm_status')
export const hostStart = (path?: string) => tauri()!.invoke<FarmHost>('farm_start', { path: path ?? null })
export const hostStop = () => tauri()!.invoke<FarmHost>('farm_stop')
export const hostPick = () => tauri()!.invoke<string | null>('farm_pick')
/** A folder chosen in the system's folder picker (any drive or folder); null if cancelled. */
export const pickFolder = (prompt?: string) => tauri()!.invoke<string | null>('pick_folder', { prompt })
export const hostForget = (path: string) => tauri()!.invoke<string[]>('farm_forget', { path })
/** Open the made-up demo farm, made by the engine the first time (and again once it is a month old). */
export const hostDemo = () => tauri()!.invoke<FarmHost>('farm_demo')
/** "Start a new farm…": an empty farm file named after the farm, in that folder, then opened. */
export const hostNew = (name: string, folder: string) => tauri()!.invoke<FarmHost>('farm_new', { name, folder })
/** "Only this computer" on or off; the farm starts again with it. */
export const hostAlone = (alone: boolean) => tauri()!.invoke<FarmHost>('farm_alone', { alone })
/** The recent list's name for the farm on the server. */
export const SERVER = 'server'
/** "Use the farm on my server": address and pairing code, kept on this computer; opens the farm through a copy. */
export const hostServerUse = (url: string, code: string) => tauri()!.invoke<FarmHost>('server_use', { url, code })
/** After the farm was sent to the server: the file here is put aside (<farm>.on-server) and the server's farm opens. */
export const hostSent = (path: string) => tauri()!.invoke<FarmHost>('farm_sent', { path })

// Mac and Windows paths alike (lib/paths.ts).
export { farmLabel, shortPath } from './paths'

/** Show a file in Finder (Explorer, the file manager), selected in its folder. Desktop only. */
export const revealFile = (path: string) =>
  import('@tauri-apps/plugin-opener').then((m) => m.revealItemInDir(path)).catch((err) => console.error('could not show', path, err))
