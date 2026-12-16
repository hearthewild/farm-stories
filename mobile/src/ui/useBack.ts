// Android's Back while a page is in front. `go` is undefined when Back should do what it always does.
import { useCallback } from 'react'
import { BackHandler } from 'react-native'
import { useFocusEffect } from 'expo-router'

/** `stays`: the page may still be in front after `go` (it asks first), so Back keeps working. */
export function useBack(go: (() => void) | undefined, stays = false) {
  useFocusEffect(useCallback(() => {
    if (!go) return
    const on = BackHandler.addEventListener('hardwareBackPress', () => { if (!stays) on.remove(); go(); return true })   // once: a page left this way may not be told it was left
    return () => on.remove()
  }, [go, stays]))
}
