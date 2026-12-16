import { HarvestScreen } from '../../simple/HarvestScreen'
import { Screen } from '../../ui/Screen'
import { NeedsFarm } from '../../simple/bits'
import { useT } from '../../i18n/index.ts'

export default function Harvest() {
  const t = useT()
  return <Screen title={t('tab_harvest')}><NeedsFarm><HarvestScreen /></NeedsFarm></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
