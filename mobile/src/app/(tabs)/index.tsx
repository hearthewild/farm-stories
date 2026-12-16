import { TodayScreen } from '../../screens/TodayScreen'
import { SimpleToday } from '../../simple/TodayScreen'
import { Screen } from '../../ui/Screen'
import { useFocusKey } from '../../ui/useFocusKey'
import { useMode } from '../../simple/useMode'
import { useT } from '../../i18n/index.ts'

export default function Today() {
  const k = useFocusKey()
  const m = useMode()
  const t = useT()
  return m === 'simple'
    ? <Screen title={t('tab_today')}><SimpleToday key={k} /></Screen>
    : <Screen title="Farm Stories"><TodayScreen key={k} /></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
