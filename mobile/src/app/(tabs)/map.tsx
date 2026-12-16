import { MapScreen } from '../../MapScreen'
import { Screen } from '../../ui/Screen'

export default function Map() {
  // Today reads the phone afresh each time it opens, so a plant added here shows there without telling it
  return <Screen title="Map"><MapScreen onSaved={() => {}} /></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
