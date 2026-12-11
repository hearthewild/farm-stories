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

type Scroller = { scrollTo?: (o: { y: number; animated?: boolean }) => void; scrollToOffset?: (o: { offset: number; animated?: boolean }) => void }

/** For a ScrollView or FlatList holding text boxes: spread `scroll` on it and add `inset` to its bottom padding. */
export function useKeyboardScroll() {
  const ref = useRef<Scroller | null>(null)
  const y = useRef(0)
  const [inset, setInset] = useState(0)
  useEffect(() => {
    let t: ReturnType<typeof setTimeout> | undefined
    const reveal = (top: number) => {
      // Wait a moment for the new bottom padding, so there is room to scroll into.
      t = setTimeout(() => {
        const box = TextInput.State.currentlyFocusedInput()
        if (!box || !ref.current) return
        box.measureInWindow((_x, by, _w, bh) => {
          const over = by + bh + GAP - top
          if (over <= 0) return
          const to = y.current + over
          if (ref.current?.scrollToOffset) ref.current.scrollToOffset({ offset: to, animated: true })
          else ref.current?.scrollTo?.({ y: to, animated: true })
        })
      }, 60)
    }
    const show = Keyboard.addListener('keyboardDidShow', (e) => {
      setInset(e.endCoordinates.height)
      reveal(e.endCoordinates.screenY)
    })
    const hide = Keyboard.addListener('keyboardDidHide', () => setInset(0))
    return () => { show.remove(); hide.remove(); if (t) clearTimeout(t) }
  }, [])
  const onScroll = useCallback((e: NativeSyntheticEvent<NativeScrollEvent>) => { y.current = e.nativeEvent.contentOffset.y }, [])
  const setRef = useCallback((node: unknown) => { ref.current = node as Scroller | null }, [])
  return { scroll: { ref: setRef, onScroll, scrollEventThrottle: 32 }, inset }
}
