import { BRAND_ICONS, type BrandIcon as Name } from '../../../shared/brandIcons'

/** One of the brand's own icons. The SVG strings are the app's own, fixed at build time (never user text). */
export function BrandIcon({ name, size = 40, className }: { name: Name; size?: number; className?: string }) {
  return <svg className={className} viewBox="0 0 64 64" width={size} height={size} aria-hidden dangerouslySetInnerHTML={{ __html: BRAND_ICONS[name] }} />
}
