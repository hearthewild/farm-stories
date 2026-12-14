// The "Excel" button under Money, Work, Harvest and Plants: the period on screen as an Excel file, to share.
import { useState } from 'react'
import { Alert } from 'react-native'
import { useT } from '../i18n/index.ts'
import { Button, useLook } from './bits'
import { shareExcel } from './excel'

export function ExcelButton({ period }: { period: string }) {
  const { c } = useLook()
  const t = useT()
  const [busy, setBusy] = useState(false)
  return (
    <Button c={c} ghost label={busy ? t('working') : `📊 ${t('excel_share')}`} disabled={busy}
      onPress={async () => {
        setBusy(true)
        try { await shareExcel(period) } catch (e) { Alert.alert(t('excel_share'), String((e as Error).message)) } finally { setBusy(false) }
      }} />
  )
}
