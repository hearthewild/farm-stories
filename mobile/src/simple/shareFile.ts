// Hand a file to the phone's share menu (Drive, WhatsApp, Files…).
// iOS: React Native's own Share, because expo-sharing's file check refused the app's own cache files on a real
// iPhone ("You don't have access to the provided file", 14 Dec 2026) though they were there and readable; the
// simulator never showed it. Android: expo-sharing, which hands the file over through a content:// link.
import { Platform, Share } from 'react-native'
import * as Sharing from 'expo-sharing'

export async function shareFile(uri: string, o: { mimeType: string; UTI: string; title: string }): Promise<void> {
  if (Platform.OS === 'ios') {
    await Share.share({ url: uri }, { subject: o.title })
    return
  }
  if (await Sharing.isAvailableAsync()) await Sharing.shareAsync(uri, { mimeType: o.mimeType, UTI: o.UTI, dialogTitle: o.title })
}
