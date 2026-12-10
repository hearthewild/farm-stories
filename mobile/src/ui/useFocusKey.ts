// A number that changes each time the tab is opened: given as a screen's key, the screen starts afresh with what is
// on the phone now (tabs stay open in the background).
import { useCallback, useState } from 'react'
import { useFocusEffect } from 'expo-router'

export function useFocusKey() {
  const [k, setK] = useState(0)
  useFocusEffect(useCallback(() => { setK((n) => n + 1) }, []))
  return k
}
