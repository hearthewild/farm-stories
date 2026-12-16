import { WorkScreen } from '../../simple/WorkScreen'
import { Screen } from '../../ui/Screen'
import { NeedsFarm } from '../../simple/bits'
import { useT } from '../../i18n/index.ts'

export default function Work() {
  const t = useT()
  return <Screen title={t('tab_work')}><NeedsFarm><WorkScreen /></NeedsFarm></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
