import { useLocalSearchParams } from 'expo-router'
import { PlantScreen } from '../../screens/PlantScreen'

export default function Plant() {
  const { uid } = useLocalSearchParams<{ uid: string }>()
  return <PlantScreen uid={String(uid ?? '')} />
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
