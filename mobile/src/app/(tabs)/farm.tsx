import { FarmScreen } from '../../screens/FarmScreen'
import { Screen } from '../../ui/Screen'
import { useFocusKey } from '../../ui/useFocusKey'

export default function Farm() {
  const key = useFocusKey()       // read afresh each time: a sync or a live answer shows at once
  return <Screen title="Farm"><FarmScreen key={key} /></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
