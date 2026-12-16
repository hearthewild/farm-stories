// Hand a file to the phone's share menu (Drive, WhatsApp, Files…).
// iOS: React Native's own Share, because expo-sharing's file check refused the app's own cache files on a real
// iPhone ("You don't have access to the provided file", 14 Dec 2026) though they were there and readable; the
// simulator never showed it. Android: expo-sharing, which hands the file over through a content:// link.
import { Platform, Share } from 'react-native'
import * as Sharing from 'expo-sharing'

/** False when the farmer closed the menu without choosing anything (only an iPhone says). */
export async function shareFile(uri: string, o: { mimeType: string; UTI: string; title: string }): Promise<boolean> {
  if (Platform.OS === 'ios') {
    return (await Share.share({ url: uri }, { subject: o.title })).action !== Share.dismissedAction
  }
  if (await Sharing.isAvailableAsync()) await Sharing.shareAsync(uri, { mimeType: o.mimeType, UTI: o.UTI, dialogTitle: o.title })
  return true      // Android doesn't say whether anything was chosen
}
