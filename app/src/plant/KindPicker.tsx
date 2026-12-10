// Choosing what a plant is. As a name is typed it offers the farm's own kinds first (with how many are growing), then
// the plant list's: by name, local names ("halasu" finds Jackfruit) and scientific name. Picking one brings its type,
// layer and whether it is native, which the form fills in for the farmer to keep or change.
import { useEffect, useMemo, useRef, useState } from 'react'
import { plantKindList, type KindInfo, type KindList, type Settings } from '../farm'

let cache: Promise<KindList> | null = null
/** The kinds to pick from, loaded once (again after `fresh`). */
export function useKinds(settings: Settings, fresh = 0): KindList | null {
  const [k, setK] = useState<KindList | null>(null)
  useEffect(() => {
    if (fresh || !cache) cache = plantKindList(settings)
    cache.then(setK).catch(() => { cache = null })
  }, [settings, fresh])
  return k
}

const low = (s: string | null | undefined) => (s ?? '').toLowerCase()
/** How well a kind fits what was typed (lower is better), and the other name it matched by, if any. */
function fit(k: KindInfo, q: string): [number, string | null] | null {
  if (!q) return [k.on_farm ? 0 : 5, null]
  const n = low(k.name)
  if (n === q) return [0, null]
  if (n.startsWith(q)) return [1, null]
  const a = k.also.find((x) => low(x).startsWith(q))
  if (a) return [2, a]
  if (n.split(/[\s/-]+/).some((w) => w.startsWith(q))) return [3, null]
  if (low(k.sci).startsWith(q)) return [4, k.sci]
  if (n.includes(q)) return [5, null]
  const a2 = k.also.find((x) => low(x).includes(q))
  return a2 ? [6, a2] : null
}

/** "Canopy tree · native" */
export function kindLine(k: Pick<KindInfo, 'form' | 'layer' | 'native'>): string {
  const form = k.form ? k.form.replace('Climber/Vine', 'climber').replace('Bamboo/Grass', 'bamboo or grass').toLowerCase() : ''
  const native = k.native === 'Native' ? 'native to India' : k.native === 'Non-native' ? 'not native' : k.native === 'Verify' ? 'native? not sure' : ''
  return [[k.layer, form].filter(Boolean).join(' '), native].filter(Boolean).join(' · ')
}

export function KindPicker({ value, onChange, onPick, kinds, autoFocus, id }: {
  value: string; onChange: (v: string) => void; onPick: (k: KindInfo) => void; kinds: KindInfo[] | undefined
  autoFocus?: boolean; id?: string
}) {
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState(0)
  const box = useRef<HTMLDivElement>(null)
  const q = low(value.trim())
  const list = useMemo(() => {
    const out: [KindInfo, number, string | null][] = []
    for (const k of kinds ?? []) { const f = fit(k, q); if (f) out.push([k, f[0], f[1]]) }
    return out.sort((a, b) => a[1] - b[1] || Number(b[0].on_farm) - Number(a[0].on_farm) || b[0].growing - a[0].growing || a[0].name.localeCompare(b[0].name)).slice(0, 8)
  }, [kinds, q])
  useEffect(() => setAt(0), [q])
  const pick = (k: KindInfo) => { onChange(k.name); onPick(k); setOpen(false) }
  return (
    <div className="kp" ref={box} onBlur={(e) => { if (!box.current?.contains(e.relatedTarget as Node)) setOpen(false) }}>
      <input id={id} value={value} autoFocus={autoFocus} autoComplete="off" spellCheck={false} placeholder="Start typing: mango, halasu, Piper…"
        role="combobox" aria-expanded={open && list.length > 0} aria-autocomplete="list"
        onChange={(e) => { onChange(e.target.value); setOpen(true) }} onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (!open || !list.length) return
          if (e.key === 'ArrowDown') { e.preventDefault(); setAt((at + 1) % list.length) }
          else if (e.key === 'ArrowUp') { e.preventDefault(); setAt((at - 1 + list.length) % list.length) }
          else if (e.key === 'Enter') { e.preventDefault(); pick(list[at][0]) }
          else if (e.key === 'Escape') { e.stopPropagation(); setOpen(false) }
        }} />
      {open && list.length > 0 && (
        <ul className="kp-list" role="listbox">
          {list.map(([k, , by], i) => (
            <li key={k.name} role="option" aria-selected={i === at}>
              <button type="button" tabIndex={-1} className={i === at ? 'on' : ''} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(k)} onMouseEnter={() => setAt(i)}>
                <span className={`kp-dot l-${low(k.layer).replace(/\s+/g, '-') || 'none'}`} aria-hidden />
                <span className="kp-main">
                  <b>{k.name}</b>{by && by !== k.sci && <span className="kp-by"> · {by}</span>}
                  <small>{[k.sci, kindLine(k)].filter(Boolean).join(' · ')}</small>
                </span>
                {k.on_farm ? <span className="kp-n">{k.growing ? `${k.growing} growing` : 'on the farm'}</span> : <span className="kp-n new">new</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
