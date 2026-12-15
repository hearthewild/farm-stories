// "Done" above the iPhone's keyboard, so it can always be put away: the number pad has no return key, and a note
// box's return key makes a new line. Android has its own hide-keyboard key, so nothing is drawn there.
// Mount <DoneBar /> once in a screen (or a sheet: a Modal is its own window) and give its boxes
// inputAccessoryViewID={DONE}.
import { InputAccessoryView, Keyboard, Platform, Pressable, Text, View } from 'react-native'
import { usePalette } from '../theme'
import { t } from '../i18n/index.ts'

export const DONE = 'farmstories-done'

export function DoneBar() {
  const c = usePalette()
  if (Platform.OS !== 'ios') return null
  return (
    <InputAccessoryView nativeID={DONE}>
      <View style={{ flexDirection: 'row', justifyContent: 'flex-end', backgroundColor: c.wash, borderTopWidth: 0.5, borderTopColor: c.rule, paddingHorizontal: 8 }}>
        <Pressable onPress={() => Keyboard.dismiss()} accessibilityRole="button" accessibilityLabel={t('hide_keyboard')}
          hitSlop={8} style={({ pressed }) => ({ paddingHorizontal: 14, paddingVertical: 10, opacity: pressed ? 0.5 : 1 })}>
          <Text style={{ color: c.brand, fontSize: 17, fontWeight: '600' }}>{t('done')}</Text>
        </Pressable>
      </View>
    </InputAccessoryView>
  )
}
