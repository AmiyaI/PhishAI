// The pieces of a company's look inside a scenario: its logo, the band an email or a page
// opens with, and the small picture a mail app, a browser tab or a phone shows for it.
//
// Boundary: the band is drawn inside the simulated message (the .sim surface in
// src/styles/index.css), which looks like the impersonated company's design, not
// PhishAI's, the way a screenshot inside a product page does. The badge sits in PhishAI's
// own chrome (the mail app header, the browser tab, the call screen) but carries its own
// ground, so it never depends on the theme. Logos are built from Simple Icons path data as
// SVG elements: nothing is fetched and no markup is injected. A company with no icon (logo
// null) is shown by its name, set as a wordmark in its colour; no logo is ever drawn in
// its place.
import { useMemo, type CSSProperties } from 'react'
import type { Organization } from '../../api/types.ts'
import { useLogo } from './logoStore.ts'
import { WIDE_LOGO, logoAspect } from './logoShapes.ts'
import { brandPalette, brandStyle } from './palette.ts'
import { pathBounds } from './pathBounds.ts'

type GlyphProps = {
  slug: string
  className: string
  /** Fill a box of the logo's own shape (band), or fit inside a square (badge). */
  fit: 'shape' | 'square'
}

/**
 * A Simple Icons logo as an SVG element, in the current text colour, with the view box
 * cropped to its ink so it fills the space it is given. Always hidden from assistive
 * technology: whatever shows it gives the company's name in text or a label. Its box has
 * its final size before the path arrives (logoShapes.ts), so loading moves nothing.
 */
export function LogoGlyph({ slug, className, fit }: GlyphProps) {
  const icon = useLogo(slug)
  const viewBox = useMemo(() => {
    if (!icon) return '0 0 24 24'
    const box = pathBounds(icon.path)
    return `${String(box.x)} ${String(box.y)} ${String(box.width)} ${String(box.height)}`
  }, [icon])
  const style: CSSProperties | undefined = fit === 'shape' ? { aspectRatio: String(logoAspect(slug)) } : undefined
  return (
    <svg viewBox={viewBox} aria-hidden="true" focusable="false" fill="currentColor" className={className} style={style} data-logo={slug}>
      {icon && <path d={icon.path} />}
    </svg>
  )
}

/** First letter of the company's name, for a badge when there is no icon. */
function initial(name: string): string {
  return Array.from(name.trim())[0]?.toUpperCase() ?? ''
}

/**
 * The band an email or a page opens with. A compact symbol (PayPal's P, Apple's apple)
 * sits beside the company's name; a wide logo is a wordmark that already spells the name
 * (FedEx, Uber), so it stands alone and the name is given to assistive technology only;
 * a company with no icon is its name, set as a wordmark. The band is white with the logo
 * in the brand colour, or filled with the brand colour when that would not read on white
 * (palette.ts), and looks the same in both themes.
 */
export function BrandBand({ organization }: { organization: Organization }) {
  const palette = brandPalette(organization)
  const slug = organization.logo
  const wide = slug !== null && logoAspect(slug) >= WIDE_LOGO
  return (
    <div className="sim-ground flex min-h-16 min-w-0 items-center gap-3 px-4 py-4 sm:px-8" data-filled={palette.filled} style={brandStyle(palette)}>
      {slug !== null && <LogoGlyph slug={slug} fit="shape" className={`sim-logo max-w-full shrink-0 ${wide ? 'h-7' : 'h-8'}`} />}
      {slug === null ? (
        <span className="sim-wordmark min-w-0 break-words heading-5">{organization.name}</span>
      ) : (
        <span className={wide ? 'sr-only' : 'sim-name min-w-0 break-words title-1'}>{organization.name}</span>
      )}
    </div>
  )
}

type BadgeProps = {
  organization: Organization
  /** sm: a browser tab's icon; md: a mail app's sender picture; lg: a caller's picture. */
  size: 'sm' | 'md' | 'lg'
  /** Text for assistive technology when nothing beside the badge names the company. */
  label?: string | undefined
}

// The glyph fills most of the badge: many logos are wordmarks (FedEx, DHL) drawn wide and
// short, and would be unreadable any smaller.
const BADGE = {
  sm: { box: 'size-5 rounded-sm', glyph: 'size-4', initial: 'caption-3' },
  md: { box: 'size-10 rounded-full', glyph: 'size-6', initial: 'title-3' },
  lg: { box: 'size-20 rounded-full', glyph: 'size-12', initial: 'heading-3' },
} as const

/**
 * The small picture of the company: a browser tab's icon, the sender picture a mail app
 * shows for a verified sender, the picture a phone shows for a known caller. The logo is
 * on the ground chosen for it (palette.ts), or the initial when there is no icon. A ring
 * in the theme's line colour keeps a white badge visible on the light theme and a dark
 * one on the dark theme.
 */
export function BrandBadge({ organization, size, label }: BadgeProps) {
  const palette = brandPalette(organization)
  const slug = organization.logo
  const named = label === undefined ? { 'aria-hidden': true } : { role: 'img', 'aria-label': label }
  const look = BADGE[size]
  return (
    <span {...named} className={`sim-badge grid shrink-0 place-items-center border border-line ${look.box}`} style={brandStyle(palette)}>
      {slug !== null ? (
        <LogoGlyph slug={slug} fit="square" className={`sim-logo ${look.glyph}`} />
      ) : (
        <span className={`sim-logo font-sim ${look.initial}`}>{initial(organization.name)}</span>
      )}
    </span>
  )
}
