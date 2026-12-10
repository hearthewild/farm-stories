// Farm Stories, phone: log what happened in the field, offline, and sync it to the computer over home Wi-Fi. Photos and
// videos are copied into the app's storage, GPS is taken at save time, and nothing leaves the phone except to your
// computer. Five tabs, in the phone's own tab bar; Sync and Settings open as sheets over them.
import { Platform } from 'react-native'
import { NativeTabs } from 'expo-router/native-tabs'
import { usePalette } from '../../theme'

export default function TabsLayout() {
  const c = usePalette()
  // Android draws a Material bar with its own lilac tint: give it the farm's paper, green and wash, and a label under
  // every tab as on the iPhone. iOS keeps the system bar as it was.
  const android = Platform.OS === 'android'
    ? { backgroundColor: c.card, indicatorColor: c.wash, rippleColor: c.wash, labelVisibilityMode: 'labeled' as const,
        iconColor: { default: c.muted, selected: c.brand }, labelStyle: { default: { color: c.muted }, selected: { color: c.brand } } }
    : {}
  return (
      <NativeTabs tintColor={c.brand} {...android}>
        <NativeTabs.Trigger name="index">
          <NativeTabs.Trigger.Label>Today</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="sun.max.fill" md="wb_sunny" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="map">
          <NativeTabs.Trigger.Label>Map</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="map.fill" md="map" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="farm">
          <NativeTabs.Trigger.Label>Farm</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="leaf.fill" md="eco" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="log">
          <NativeTabs.Trigger.Label>Log</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="square.and.pencil" md="edit" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="journal">
          <NativeTabs.Trigger.Label>Journal</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="book.fill" md="menu_book" />
        </NativeTabs.Trigger>
      </NativeTabs>
  )
}
