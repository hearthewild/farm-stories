// Farm Stories, phone: log what happened in the field, offline, and sync it to the computer over home Wi-Fi. Photos and
// videos are copied into the app's storage, GPS is taken at save time, and nothing leaves the phone except to your
// computer. Simple (Lite) has six tabs (Today, Money, Work, Harvest, Plants, Diary), Advanced five (Today, Map, Farm, Log, Journal); Sync and Settings open as sheets over them.
import { Platform } from 'react-native'
import { NativeTabs } from 'expo-router/native-tabs'
import { usePalette } from '../../theme'
import { useMode } from '../../simple/useMode'
import { useT } from '../../i18n/index.ts'

export default function TabsLayout() {
  const c = usePalette()
  const simple = useMode() === 'simple'
  const t = useT()
  // Android draws a Material bar with its own lilac tint: give it the farm's paper, green and wash, and a label under
  // every tab as on the iPhone. iOS keeps the system bar as it was.
  const android = Platform.OS === 'android'
    ? { backgroundColor: c.card, indicatorColor: c.wash, rippleColor: c.wash, labelVisibilityMode: 'labeled' as const,
        iconColor: { default: c.muted, selected: c.brand }, labelStyle: { default: { color: c.muted }, selected: { color: c.brand } } }
    : {}
  return (
      // Back goes to the tab you came from (its default is always the first one, Today)
      <NativeTabs tintColor={c.brand} backBehavior="history" {...android}>
        <NativeTabs.Trigger name="index">
          <NativeTabs.Trigger.Label>{simple ? t('tab_today') : 'Today'}</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="sun.max.fill" md="wb_sunny" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="map" hidden={simple}>
          <NativeTabs.Trigger.Label>Map</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="map.fill" md="map" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="farm" hidden={simple}>
          <NativeTabs.Trigger.Label>Farm</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="leaf.fill" md="eco" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="log" hidden={simple}>
          <NativeTabs.Trigger.Label>Log</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="square.and.pencil" md="edit" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="money" hidden={!simple}>
          <NativeTabs.Trigger.Label>{t('tab_money')}</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="indianrupeesign.circle.fill" md="currency_rupee" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="work" hidden={!simple}>
          <NativeTabs.Trigger.Label>{t('tab_work')}</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="person.2.fill" md="groups" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="harvest" hidden={!simple}>
          <NativeTabs.Trigger.Label>{t('tab_harvest')}</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="basket.fill" md="shopping_basket" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="plants" hidden={!simple}>
          <NativeTabs.Trigger.Label>{t('tab_plants')}</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="tree.fill" md="park" />
        </NativeTabs.Trigger>
        <NativeTabs.Trigger name="journal">
          <NativeTabs.Trigger.Label>{simple ? t('tab_diary') : 'Journal'}</NativeTabs.Trigger.Label>
          <NativeTabs.Trigger.Icon sf="book.fill" md="menu_book" />
        </NativeTabs.Trigger>
      </NativeTabs>
  )
}
