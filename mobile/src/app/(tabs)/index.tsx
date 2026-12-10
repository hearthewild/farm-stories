import { TodayScreen } from '../../screens/TodayScreen'
import { Screen } from '../../ui/Screen'
import { useFocusKey } from '../../ui/useFocusKey'

export default function Today() {
  const k = useFocusKey()
  return <Screen title="Farm Stories"><TodayScreen key={k} /></Screen>
}
