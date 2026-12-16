import { JournalScreen } from '../../JournalScreen'
import { Screen } from '../../ui/Screen'
import { useMode } from '../../simple/useMode'
import { useT } from '../../i18n/index.ts'

export default function Journal() {
  const t = useT()
  const simple = useMode() === 'simple'
  return <Screen title={simple ? t('tab_diary') : 'Journal'}><JournalScreen /></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
