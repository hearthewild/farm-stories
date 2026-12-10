// A person's face on the farm: their own photo when one is kept with them, otherwise a drawn face that is always the
// same for the same name (skin, clothes and what they wear on their head picked from it), so people tell each other
// apart at a glance.
import { useEffect, useState } from 'react'
import { mediaUrl, type Settings } from './farm'

export type Face = { uid: string; name: string; kind: string }

const SKIN = ['#8d5524', '#9c6236', '#a86f3f', '#b97f4c', '#c68f5c', '#7d4a24']
const HAIR = '#2b1d14'
const STRAW = '#d9b36c'

const hash = (s: string) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 2166136261)

type Wear = 'bun' | 'scarf' | 'short' | 'turban' | 'cap' | 'hat'
const WEAR: Record<string, Wear[]> = { woman: ['bun', 'scarf', 'hat'], man: ['short', 'turban', 'cap', 'hat'], other: ['hat', 'short', 'cap'] }

/** The drawn face. */
export function DrawnFace({ seed, gender, size = 46 }: { seed: string; gender?: string | null; size?: number }) {
  const h = hash(seed || '?')
  const hue = h % 360, hue2 = (hue + 140 + (h >> 9) % 80) % 360
  const skin = SKIN[(h >> 3) % SKIN.length]
  const wears = WEAR[gender ?? ''] ?? WEAR.other
  const wear = wears[(h >> 5) % wears.length]
  const cloth = `hsl(${hue2} 52% 44%)`, wrap = `hsl(${hue} 62% 48%)`, wrapDark = `hsl(${hue} 55% 36%)`
  const clip = `fc${h.toString(36)}`
  return (
    <svg className="face" width={size} height={size} viewBox="0 0 64 64" aria-hidden>
      <defs><clipPath id={clip}><circle cx="32" cy="32" r="32" /></clipPath></defs>
      <g clipPath={`url(#${clip})`}>
        <rect width="64" height="64" style={{ fill: `light-dark(hsl(${hue} 50% 87%), hsl(${hue} 28% 28%))` }} />
        {wear === 'scarf' && <path d="M18 33 C 16 44 19 52 26 58 L 20 64 L 12 64 C 12 52 13 42 18 33 Z" fill={wrap} />}
        <path d="M9 64 C 11 51 21 46 32 46 C 43 46 53 51 55 64 Z" fill={cloth} />
        <rect x="28" y="37" width="8" height="11" rx="3" fill={skin} style={{ filter: 'brightness(.88)' }} />
        <ellipse cx="32" cy="28.5" rx="11" ry="12.5" fill={skin} />
        <circle cx="27.8" cy="28.5" r="1.4" fill={HAIR} />
        <circle cx="36.2" cy="28.5" r="1.4" fill={HAIR} />
        <path d="M28.6 33.6 Q32 36.4 35.4 33.6" fill="none" stroke="#3b2416" strokeWidth="1.5" strokeLinecap="round" />
        {wear === 'bun' && <>
          <circle cx="32" cy="12.5" r="5.2" fill={HAIR} />
          <path d="M20.5 30 C 19 17 26 14 32 14 C 39 14 45 18 43.5 30 C 42 23 37 19.5 32 19.5 C 27 19.5 22 23 20.5 30 Z" fill={HAIR} />
          <circle cx="37" cy="11.5" r="1.8" fill="#f6e7a8" /><circle cx="35.5" cy="9.6" r="1.4" fill="#fbf3d0" />
        </>}
        {wear === 'scarf' && <path d="M18 34 C 17 18 25 11 32 11 C 39 11 47 18 46 34 C 44 25.5 40 20.5 32 20.5 C 24 20.5 20 25.5 18 34 Z" fill={wrap} />}
        {wear === 'short' && <path d="M21 27 C 20 17 27 13.5 33 14 C 39 14 44 18 43 27 C 41 22 36 19.5 31 20 C 26 20 23 23 21 27 Z" fill={HAIR} />}
        {wear === 'turban' && <>
          <path d="M19 24.5 C 19 13 26 10 32 10 C 39 10 45 13 45 24.5 C 41 20.5 37 19.5 32 19.5 C 27 19.5 23 20.5 19 24.5 Z" fill={wrap} />
          <path d="M21.5 19.5 C 27 14.5 37 14.5 42.5 18.5" fill="none" stroke={wrapDark} strokeWidth="1.6" strokeLinecap="round" />
        </>}
        {wear === 'cap' && <>
          <path d="M20.5 24 C 20.5 15 26 12 32 12 C 38 12 43.5 15 43.5 24 Z" fill={wrap} />
          <path d="M31 22.5 C 38 21.5 46 22.5 50 25.5 C 44 25.8 37 25 31 25 Z" fill={wrapDark} />
        </>}
        {wear === 'hat' && <>
          {gender === 'woman' && <path d="M20.5 31 C 19.5 24 22 21 25 20.5 L 39 20.5 C 42 21 44.5 24 43.5 31 C 42 26 38 23 32 23 C 26 23 22 26 20.5 31 Z" fill={HAIR} />}
          <ellipse cx="32" cy="21.5" rx="19" ry="4.2" fill={STRAW} />
          <path d="M23 21.5 C 23 12 27 9 32 9 C 37 9 41 12 41 21.5 Z" fill={STRAW} />
          <path d="M23.3 18 L 40.7 18 L 41 20.8 L 23 20.8 Z" fill={wrap} />
        </>}
      </g>
    </svg>
  )
}

/** Their photo if there is one, else the drawn face. */
export function Avatar({ name, gender, photo, settings, size = 46 }: { name: string; gender?: string | null; photo?: Face | null; settings: Settings; size?: number }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    let on = true
    setUrl(null)
    if (photo) mediaUrl(settings, photo.name, true).then((u) => on && setUrl(u)).catch(() => {})
    return () => { on = false }
  }, [settings, photo])
  if (photo && url) return <img className="face photo" src={url} alt={`${name}`} width={size} height={size} style={{ width: size, height: size }} />
  return <DrawnFace seed={name} gender={gender} size={size} />
}
