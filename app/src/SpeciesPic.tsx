// A species photo from the web (Hear The Wild or iNaturalist). Those sites are optional: when one cannot be reached,
// the photo quietly becomes the leaf mark instead of a broken image.
import { useState } from 'react'

export function SpeciesPic({ src, credit, className }: { src: string | null | undefined; credit?: string | null; className?: string }) {
  const [bad, setBad] = useState(false)
  if (!src || bad) return <span className={`noimg ${className ?? ''}`} aria-hidden>❦</span>
  return <img className={className} src={src} alt="" loading="lazy" title={credit ? `Photo: ${credit}` : ''} onError={() => setBad(true)} />
}
