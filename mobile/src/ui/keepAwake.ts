// Keep the screen on while a walk is recorded. Returns the way to let it sleep again.
import { activateKeepAwakeAsync, deactivateKeepAwake } from 'expo-keep-awake'

export function keepAwake(): () => void {
  activateKeepAwakeAsync('walk').catch(() => undefined)   // only a help: without it the phone sleeps as it always does
  return () => { deactivateKeepAwake('walk').catch(() => undefined) }
}
