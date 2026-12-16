// The farm assistant on the phone: hold nothing, just tap the microphone, speak (English, Tamil, Kannada…), tap again
// to send. The farm hears it, answers from its records and drafts entries; nothing is saved until Save is pressed.
// Only while the farm answers: a voice note is never queued. docs/studies/VOICE-AND-WHATSAPP.md
import { useCallback, useEffect, useMemo, useState } from 'react'
import { ActivityIndicator, Pressable, Text, TextInput, View } from 'react-native'
import { File } from 'expo-file-system'
import { RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder, useAudioRecorderState } from 'expo-audio'
import { usePalette } from '../theme'
import { appStyles } from '../ui/styles'
import { Badge, Rise } from '../ui/look'
import { pairing } from '../lib/live'
import { call, who } from '../sync'
import { useDraft } from '../lib/draft'

type Draft = { kind: string; line: string; state: 'draft' | 'saved' | 'held' | 'dropped' | 'failed'; error?: string }
type Msg = { role: 'person' | 'assistant'; text: string; heard?: { lang: string | null }; drafts?: Draft[] }
type Talk = { on: boolean; speech: { uses: string | null }; messages: Msg[] }
const ICON: Record<string, string> = { note: '📝', expense: '💰', work: '👷', harvest: '🧺', done: '✅', switch: '🎛️' }

export function TalkCard({ live }: { live: boolean }) {
  const c = usePalette()
  const s = useMemo(() => appStyles(c), [c])
  const [t, setT] = useState<Talk | null>(null)
  const [{ text }, setDraft] = useDraft('talk', { text: '' })   // another tab, or no signal, doesn't lose what was typed
  const setText = (x: string) => setDraft({ text: x })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY)
  const rec = useAudioRecorderState(recorder)

  const load = useCallback(() => {
    const p = pairing()
    if (!p) return
    call<Talk>(p.base, '/talk', p.code, {}, 8000).then(setT).catch(() => setT(null))
  }, [])
  useEffect(() => { if (live) load() }, [live, load])

  if (!live || !t?.on) return null

  const run = async (fn: () => Promise<{ messages: Msg[] }>) => {
    setBusy(true); setErr('')
    try { const r = await fn(); setT((o) => (o ? { ...o, messages: r.messages } : o)); return true } catch (e) { setErr((e as Error).message); return false } finally { setBusy(false) }
  }
  const post = (path: string, body: unknown) => {
    const p = pairing()
    if (!p) return Promise.reject(new Error('Pair the phone with the farm first.'))
    return call<{ messages: Msg[] }>(p.base, path, p.code, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, 120000)
  }
  const send = async () => { const w = text.trim(); if (w && await run(() => post('/talk', { text: w }))) setText('') }   // kept in the box when it couldn't be sent
  const mic = async () => {
    setErr('')
    if (rec.isRecording) {
      await recorder.stop()
      const uri = recorder.uri
      const p = pairing()
      if (!uri || !p) return
      run(async () => {
        const r = await new File(uri).upload(`${p.base}/talk/voice`, { httpMethod: 'POST', headers: { 'X-Farm-Code': p.code, 'Content-Type': 'audio/mp4', ...who() } })
        const body = JSON.parse(r.body || '{}')
        if (r.status >= 300) throw new Error(body.error || `The farm said ${r.status}`)
        return body
      })
      return
    }
    const perm = await requestRecordingPermissionsAsync()
    if (!perm.granted) { setErr('Allow the microphone for Farm Stories in Settings to send voice notes.'); return }
    await setAudioModeAsync({ playsInSilentMode: true, allowsRecording: true })
    await recorder.prepareToRecordAsync()
    recorder.record()
  }

  const last = [...t.messages].reverse().slice(0, 4).reverse()
  const lastIdx = t.messages.length - last.length
  return (
    <Rise i={1} style={s.card}>
      <Badge icon="🎙️" c={c} />
      <Text style={s.cardTitle}>Tell the farm</Text>
      {last.length === 0 && <Text style={s.hint}>Tap the microphone and say what happened, or ask: “paid Ravi 600 for weeding today”, “how much did we spend on labour this month?”</Text>}
      {last.map((m, k) => {
        const i = lastIdx + k
        const open = (m.drafts ?? []).some((d) => d.state === 'draft')
        return (
          <View key={i} style={{ alignSelf: m.role === 'person' ? 'flex-end' : 'flex-start', maxWidth: '88%', padding: 10, borderRadius: 14,
            backgroundColor: m.role === 'person' ? c.brand : c.wash, gap: 6 }}>
            <Text style={{ color: m.role === 'person' ? c.onBrand : c.ink, fontSize: 15 }}>{m.heard ? '🎙️ ' : ''}{m.text}</Text>
            {(m.drafts ?? []).map((d, j) => (
              <Text key={j} style={[s.hint, { color: d.state === 'failed' ? c.warn : c.ink, textDecorationLine: d.state === 'dropped' ? 'line-through' : 'none' }]}>
                {ICON[d.kind] ?? '•'} {d.line}{d.state === 'saved' ? '  ✓ saved' : d.state === 'held' ? '  ⏳ sent for the owner’s OK' : d.state === 'failed' ? `  (${d.error ?? 'not saved'})` : ''}
              </Text>
            ))}
            {open && (
              <View style={{ flexDirection: 'row', gap: 8 }}>
                <Pressable disabled={busy} onPress={() => run(() => post('/talk/save', { msg: i }))} style={({ pressed }) => [{ backgroundColor: c.brand, paddingVertical: 8, paddingHorizontal: 14, borderRadius: 10 }, pressed && { opacity: 0.6 }]}>
                  <Text style={{ color: c.onBrand, fontWeight: '700' }}>Save</Text>
                </Pressable>
                <Pressable disabled={busy} onPress={() => run(() => post('/talk/save', { msg: i, drop: true }))} style={({ pressed }) => [{ paddingVertical: 8, paddingHorizontal: 14, borderRadius: 10, borderWidth: 1, borderColor: c.rule }, pressed && { opacity: 0.6 }]}>
                  <Text style={{ color: c.brand, fontWeight: '700' }}>Don’t save</Text>
                </Pressable>
              </View>
            )}
          </View>
        )
      })}
      {err ? <Text style={[s.hint, { color: c.warn }]}>{err}</Text> : null}
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
        <Pressable onPress={mic} disabled={busy || (!t.speech.uses && !rec.isRecording)} accessibilityRole="button" accessibilityLabel={rec.isRecording ? 'Stop and send' : 'Speak'}
          style={({ pressed }) => [{ width: 56, height: 56, borderRadius: 28, alignItems: 'center', justifyContent: 'center', backgroundColor: rec.isRecording ? c.warn : c.brand, opacity: busy || !t.speech.uses ? 0.5 : 1 }, pressed && { opacity: 0.6 }]}>
          {busy ? <ActivityIndicator color={c.onBrand} /> : <Text style={{ fontSize: 24, color: c.onBrand }}>{rec.isRecording ? '■' : '🎙️'}</Text>}
        </Pressable>
        <TextInput value={text} onChangeText={setText} onSubmitEditing={send} placeholder={rec.isRecording ? `Listening… ${Math.round(rec.durationMillis / 1000)} s` : 'Or type it'}
          placeholderTextColor={c.faint} style={[s.input, { flex: 1 }]} editable={!busy && !rec.isRecording} returnKeyType="send" />
      </View>
      {!t.speech.uses && <Text style={s.hint}>Voice notes need a Sarvam key on the farm’s computer (Farm assistant › Settings).</Text>}
    </Rise>
  )
}
