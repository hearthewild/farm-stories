// "Where is your farm?": asked on Today until the farm's place is saved, because the weather, the rain record, the
// wildlife nearby and the season advice all start from it. Simple mode keeps it in the phone's farm file (farm_meta
// "farm_location", as the engine does: engine/farmstories/location.py); Advanced mode saves it on the paired computer
// (PUT /farm/location). Standing on the farm and tapping the button is the easy way; typing coordinates also works.
import { useEffect, useRef, useState } from 'react'
import { Text } from 'react-native'
import { farmDb } from '../farm/phone'
import { meta } from '../farm/store'
import { pairing } from '../lib/live'
import { call } from '../sync'
import { steadyFix } from '../ui/formBits'
import { useT } from '../i18n/index.ts'
import { Button, Card, Input, Title, farmChanged, useLook } from './bits'
import { parseSpot, type Spot } from './spot.ts'

export function phoneFarmHasPlace(): boolean {
  try { return !!JSON.parse(meta(farmDb(), 'farm_location') ?? 'null')?.lat } catch { return false }
}

function savePhoneFarm(p: Spot) {
  const v = JSON.stringify({ lat: Math.round(p.lat * 1e6) / 1e6, lon: Math.round(p.lon * 1e6) / 1e6, alt_m: p.alt_m ?? null, set_on: new Date().toISOString().slice(0, 10) })
  farmDb().run('INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)', ['farm_location', v])
  farmChanged()
}

export function WhereFarm({ advanced }: { advanced?: boolean }) {
  const { c } = useLook()
  const t = useT()
  const [need, setNeed] = useState(() => !advanced && !phoneFarmHasPlace())
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const stop = useRef(false)
  useEffect(() => {
    if (!advanced) return
    const p = pairing()
    if (!p) return
    call<{ source: string | null }>(p.base, '/farm/location', p.code, {}, 5000).then((r) => setNeed(r.source !== 'typed')).catch(() => {})
  }, [advanced])
  useEffect(() => () => { stop.current = true }, [])
  if (!need) return null

  const keep = async (p: Spot) => {
    if (advanced) {
      const pr = pairing()
      if (!pr) return
      await call(pr.base, '/farm/location', pr.code, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(p) })
    } else savePhoneFarm(p)
    setNeed(false)
  }
  const here = async () => {
    setBusy(true); setMsg(t('where_looking'))
    try {
      const f = await steadyFix(5, { stop, onWait: (s) => setMsg(`${t('where_looking')} ${s} s`) })
      if (!f) { setMsg(t('where_nofix')); return }
      await keep({ lat: f.lat, lon: f.lon })
    } catch (e) { setMsg(String((e as Error).message)) } finally { setBusy(false) }
  }
  const typed = async () => {
    const p = parseSpot(text)
    if (!p) { setMsg(t('where_bad')); return }
    setBusy(true)
    try { await keep(p) } catch (e) { setMsg(String((e as Error).message)) } finally { setBusy(false) }
  }
  return (
    <Card c={c} tint={c.wash}>
      <Title c={c}>📍 {t('where_title')}</Title>
      <Text style={{ color: c.ink }}>{t(advanced ? 'where_hint_pc' : 'where_hint')}</Text>
      <Button c={c} label={busy ? t('working') : t('where_here')} onPress={here} disabled={busy} />
      <Input c={c} value={text} onChangeText={setText} placeholder={t('where_type')} autoCorrect={false} keyboardType="numbers-and-punctuation" />
      {text.trim() !== '' && <Button c={c} ghost label={t('save')} onPress={typed} disabled={busy} />}
      {msg !== '' && <Text style={{ color: c.muted }}>{msg}</Text>}
    </Card>
  )
}
