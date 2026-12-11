// Keep the box being typed in above the keyboard.
//
// The app is drawn edge to edge (Android 15+ makes it so, and Expo turns it on for every version), so Android no
// longer shrinks the screen when the keyboard opens: `adjustResize` in the manifest does nothing. A form at the
// bottom of a page stays under the keyboard unless the page moves it. These hooks give a scrolling page room at the
// bottom while the keyboard is up, and scroll the focused box into view.
import { useCallback, useEffect, useRef, useState } from 'react'
import { Keyboard, Platform, TextInput, type NativeScrollEvent, type NativeSyntheticEvent } from 'react-native'

const GAP = 16   // space left between the box and the top of the keyboard

/** The keyboard's height while it is open, else 0. */
export function useKeyboardHeight() {
  const [h, setH] = useState(0)
  useEffect(() => {
    // iOS has "will" events, which let the page move with the keyboard; Android only has "did".
    const show = Keyboard.addListener(Platform.OS === 'ios' ? 'keyboardWillShow' : 'keyboardDidShow', (e) => setH(e.endCoordinates.height))
    const hide = Keyboard.addListener(Platform.OS === 'ios' ? 'keyboardWillHide' : 'keyboardDidHide', () => setH(0))
    return () => { show.remove(); hide.remove() }
  }, [])
  return h
}

type Scroller = { measureInWindow?: (cb: (x: number, y: number, w: number, h: number) => void) => void; scrollTo?: (o: { y: number; animated?: boolean }) => void; scrollToOffset?: (o: { offset: number; animated?: boolean }) => void }

/** For a ScrollView or FlatList holding text boxes: spread `scroll` on it and add `inset` to its bottom padding.
 *  `inset` is for a page that reaches the bottom of the screen; a sheet already lifted above the keyboard leaves it
 *  out. Give each box `onFocus={focus}`: moving to the next box while the keyboard is up fires no keyboard event. */
export function useKeyboardScroll() {
  const ref = useRef<Scroller | null>(null)
  const y = useRef(0)
  const kbTop = useRef<number | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const [inset, setInset] = useState(0)
  /** Scroll the focused box up until it clears both the keyboard and the scrolling view's own bottom edge. */
  const reveal = useCallback((delay: number) => {
    if (timer.current) clearTimeout(timer.current)
    // Wait a moment for the new bottom padding (or the lifted sheet), so there is room to scroll into.
    timer.current = setTimeout(() => {
      const box = TextInput.State.currentlyFocusedInput()
      const view = ref.current
      if (!box || !view || kbTop.current == null) return
      const go = (limit: number) => box.measureInWindow((_x, by, _w, bh) => {
        const over = by + bh + GAP - limit
        if (over <= 0) return
        const to = y.current + over
        if (view.scrollToOffset) view.scrollToOffset({ offset: to, animated: true })
        else view.scrollTo?.({ y: to, animated: true })
      })
      const top = kbTop.current
      if (view.measureInWindow) view.measureInWindow((_x, vy, _w, vh) => go(vh > 0 ? Math.min(top, vy + vh) : top))
      else go(top)
    }, delay)
  }, [])
  useEffect(() => {
    const show = Keyboard.addListener('keyboardDidShow', (e) => {
      kbTop.current = e.endCoordinates.screenY
      setInset(e.endCoordinates.height)
      reveal(80)
    })
    const hide = Keyboard.addListener('keyboardDidHide', () => { kbTop.current = null; setInset(0) })
    return () => { show.remove(); hide.remove(); if (timer.current) clearTimeout(timer.current) }
  }, [reveal])
  const onScroll = useCallback((e: NativeSyntheticEvent<NativeScrollEvent>) => { y.current = e.nativeEvent.contentOffset.y }, [])
  const setRef = useCallback((node: unknown) => { ref.current = node as Scroller | null }, [])
  const focus = useCallback(() => reveal(120), [reveal])
  // iOS: dragging the form down takes the keyboard with it, as in Apple's own apps
  return { scroll: { ref: setRef, onScroll, scrollEventThrottle: 32, keyboardDismissMode: Platform.OS === 'ios' ? 'interactive' as const : 'none' as const }, inset, focus }
}
