// Farm Stories, phone: log what happened in the field, offline, and sync it to your computer over home Wi-Fi. Photos
// and videos are copied into the app's storage, GPS is taken at save time, and nothing leaves the phone except to your
// own computer. The tabs, and Settings as a sheet over them.
import { useEffect } from 'react'
import { Stack } from 'expo-router'
import * as SplashScreen from 'expo-splash-screen'
import { SafeAreaProvider } from 'react-native-safe-area-context'
import { startLook } from '../ui/lookSetting'
import { startLiveWatch } from '../lib/live'
import { getSetting, setSetting } from '../db'
import { startLang } from '../i18n/index.ts'
import { PassphraseAsk } from '../simple/Passphrase'
import { refreshMoney } from '../simple/currency'
import { startAutoBackup } from '../simple/autoRun'

SplashScreen.preventAutoHideAsync()
startLook()
startLang({ get: getSetting, set: setSetting })
refreshMoney()

export default function Layout() {
  useEffect(() => { SplashScreen.hide() }, [])
  useEffect(() => startAutoBackup(), [])     // the farm on the phone, sealed once a day for the phone's own backup
  useEffect(() => startLiveWatch(), [])      // at home: the live dot, and a quiet sync when something waits
  return (
    <SafeAreaProvider>
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="settings" options={{ presentation: 'modal' }} />
        <Stack.Screen name="plant/[uid]" options={{ presentation: 'modal' }} />
        <Stack.Screen name="sync" options={{ presentation: 'modal' }} />
        <Stack.Screen name="approvals" options={{ presentation: 'modal' }} />
      </Stack>
      <PassphraseAsk />
    </SafeAreaProvider>
  )
}

export { Broken as ErrorBoundary } from '../ui/Broken'
