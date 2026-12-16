import { PlantsScreen } from '../../simple/PlantsScreen'
import { Screen } from '../../ui/Screen'
import { NeedsFarm } from '../../simple/bits'
import { useT } from '../../i18n/index.ts'

export default function Plants() {
  const t = useT()
  return <Screen title={t('tab_plants')}><NeedsFarm><PlantsScreen /></NeedsFarm></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
