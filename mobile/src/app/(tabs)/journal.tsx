import { JournalScreen } from '../../JournalScreen'
import { Screen } from '../../ui/Screen'
import { useMode } from '../../simple/useMode'
import { useT } from '../../i18n/index.ts'
import { useFocusKey } from '../../ui/useFocusKey'

export default function Journal() {
  const k = useFocusKey()
  const t = useT()
  const simple = useMode() === 'simple'
  return <Screen title={simple ? t('tab_diary') : 'Journal'}><JournalScreen key={k} /></Screen>
}
