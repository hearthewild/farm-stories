import { JournalScreen } from '../../JournalScreen'
import { Screen } from '../../ui/Screen'
import { useFocusKey } from '../../ui/useFocusKey'

export default function Journal() {
  const k = useFocusKey()
  return <Screen title="Journal"><JournalScreen key={k} /></Screen>
}
