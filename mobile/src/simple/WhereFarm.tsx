// "Where is your farm?": asked on Today until the farm's place is saved, because the weather, the rain record, the
// wildlife nearby and the season advice all start from it. Simple mode keeps it in the phone's farm file (farm_meta
// "farm_location", as the engine does: engine/farmstories/location.py); Advanced mode saves it on the paired computer
// (PUT /farm/location). Standing on the farm and tapping the button is the easy way; typing coordinates also works.
import { useEffect, useRef, useState } from 'react'
import { Alert, Text } from 'react-native'
import { farmDb } from '../farm/phone'
import { meta } from '../farm/store'
import { pairing } from '../lib/live'
import { call } from '../sync'
import { steadyFix, today } from '../ui/formBits'
import { dateIn, useT } from '../i18n/index.ts'
import { Button, Card, Input, Title, farmChanged, useLook } from './bits'
import { parseSpot, type Spot } from './spot.ts'

type Place = { lat: number; lon: number; set_on?: string | null }
function phonePlace(): Place | null {
  try { const v = JSON.parse(meta(farmDb(), 'farm_location') ?? 'null'); return v?.lat != null ? v : null } catch { return null }
}
export const phoneFarmHasPlace = (): boolean => !!phonePlace()
const showPlace = (p: Place) => `${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}`

function savePhoneFarm(p: Spot) {
  const v = JSON.stringify({ lat: Math.round(p.lat * 1e6) / 1e6, lon: Math.round(p.lon * 1e6) / 1e6, alt_m: p.alt_m ?? null, set_on: today() })
  farmDb().run('INSERT OR REPLACE INTO farm_meta (key, value) VALUES (?, ?)', ['farm_location', v])
  farmChanged()
}

/** On Today: asks only while the place is missing. In Settings (`settings`): always there, showing the place saved. */
export function WhereFarm({ advanced, settings }: { advanced?: boolean; settings?: boolean }) {
  const { c } = useLook()
  const t = useT()
  const [place, setPlace] = useState<Place | null>(() => (advanced ? null : phonePlace()))
  const [need, setNeed] = useState(() => !advanced && !phonePlace())
  const [asked, setAsked] = useState<'' | 'yes' | 'no'>(advanced && pairing() ? '' : 'yes')     // whether the computer has said where the farm is
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const stop = useRef(false)
  useEffect(() => {
    if (!advanced) return
    const p = pairing()
    if (!p) return
    call<{ source: string | null; lat: number | null; lon: number | null; typed?: { set_on?: string } | null }>(p.base, '/farm/location', p.code, {}, 5000)
      .then((r) => { setNeed(r.source !== 'typed'); if (r.source === 'typed' && r.lat != null && r.lon != null) setPlace({ lat: r.lat, lon: r.lon, set_on: r.typed?.set_on }); setAsked('yes') }).catch(() => setAsked('no'))
  }, [advanced])
  useEffect(() => () => { stop.current = true }, [])
  // a sync can bring the place from the computer while this card is up: look again on each draw (farmChanged redraws)
  if (!advanced && need && phonePlace()) { setNeed(false); setPlace(phonePlace()) }
  if (!need && !settings) return null

  const keep = async (p: Spot) => {
    if (advanced) {
      const pr = pairing()
      if (!pr) return
      await call(pr.base, '/farm/location', pr.code, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(p) })
    } else savePhoneFarm(p)
    setNeed(false); setText(''); setMsg(settings ? t('saved') : '')
    setPlace({ lat: p.lat, lon: p.lon, set_on: today() })
    // say so: on Today the card goes away once the place is saved, which looked like nothing had happened (beta feedback)
    Alert.alert(t('where_saved'), t(advanced ? 'where_saved_hint' : 'where_saved_lite', { place: showPlace(p) }))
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
    <Card c={c} tint={settings ? undefined : c.wash}>
      <Title c={c}>📍 {t(settings ? 'where_settings' : 'where_title')}</Title>
      {settings && <Text style={{ color: place ? c.ink : asked === 'yes' ? c.warn : c.muted, fontWeight: '700' }}>{place ? showPlace(place) + (place.set_on ? ` · ${dateIn(place.set_on, { day: 'numeric', month: 'short', year: 'numeric' })}` : '') : t(asked === 'yes' ? 'where_not_set' : asked === 'no' ? 'where_unreached' : 'where_asking')}</Text>}
      <Text style={{ color: settings ? c.muted : c.ink }}>{t(advanced ? 'where_hint_pc' : 'where_hint')}</Text>
      <Button c={c} label={busy ? t('working') : t('where_here')} onPress={here} disabled={busy} />
      <Input c={c} value={text} onChangeText={setText} placeholder={t('where_type')} autoCorrect={false} keyboardType="numbers-and-punctuation" />
      {text.trim() !== '' && <Button c={c} ghost label={t('save')} onPress={typed} disabled={busy} />}
      {msg !== '' && <Text style={{ color: c.muted }}>{msg}</Text>}
    </Card>
  )
}
