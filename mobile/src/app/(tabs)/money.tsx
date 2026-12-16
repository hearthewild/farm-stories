import { MoneyScreen } from '../../simple/MoneyScreen'
import { Screen } from '../../ui/Screen'
import { NeedsFarm } from '../../simple/bits'
import { useT } from '../../i18n/index.ts'

export default function Money() {
  const t = useT()
  return <Screen title={t('tab_money')}><NeedsFarm><MoneyScreen /></NeedsFarm></Screen>
}

export { Broken as ErrorBoundary } from '../../ui/Broken'
