import { useEffect, useState } from 'react'
import { mediaUrl, type Settings } from './farm'

export function Photo({ path, settings, live, className = 'photo', alt = '' }: {
  path: string; settings: Settings; live: boolean; className?: string; alt?: string
}) {
  const [src, setSrc] = useState<string | null>(null)
  useEffect(() => {
    let on = true
    mediaUrl(settings, path, live).then((u) => on && setSrc(u)).catch(() => on && setSrc(null))
    return () => { on = false }
  }, [path, settings, live])
  if (!src) return <div className={className + ' photo-wait'} />
  return <img className={className} src={src} alt={alt} loading="lazy" />
}
