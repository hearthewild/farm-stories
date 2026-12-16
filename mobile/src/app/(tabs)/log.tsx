import { LogScreen } from '../../screens/LogScreen'
import { Screen } from '../../ui/Screen'

export default function Log() {
  return <Screen title="Log"><LogScreen /></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
