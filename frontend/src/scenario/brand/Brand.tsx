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
import type { CSSProperties, ReactNode } from 'react'
import type { Organization } from '../../api/types.ts'
import { useLogoPath } from './logoStore.ts'
import { WIDE_LOGO, logoShape, type LogoShape } from './logoShapes.ts'
import { brandPalette, brandStyle } from './palette.ts'

/**
 * A company's logo, or null when there is none to draw: no icon in Simple Icons (logo
 * null), a slug this build has no shape or path for, or a chunk that failed to load.
 * While the chunk loads, the logo is drawn as an empty box of its final size.
 */
function useBrandLogo(organization: Organization): { shape: LogoShape; path: string | null } | null {
  const shape = logoShape(organization.logo)
  const path = useLogoPath(shape ? organization.logo : null)
  if (!shape || path.status === 'missing') return null
  return { shape, path: path.status === 'ready' ? path.path : null }
}

type GlyphProps = {
  logo: { shape: LogoShape; path: string | null }
  slug: string
  className: string
  /** Fill a box of the logo's own shape (band), or fit inside a square (badge). */
  fit: 'shape' | 'square'
}

/**
 * A Simple Icons logo as an SVG element, in the current text colour, with the view box
 * cropped to its ink (logoBoxes.ts, measured when it was generated) so it fills the space
 * it is given. Always hidden from assistive technology: whatever shows it gives the
 * company's name in text or a label.
 */
function LogoGlyph({ logo, slug, className, fit }: GlyphProps) {
  const style: CSSProperties | undefined = fit === 'shape' ? { aspectRatio: String(logo.shape.aspect) } : undefined
  return (
    <svg viewBox={logo.shape.viewBox} aria-hidden="true" focusable="false" fill="currentColor" className={className} style={style} data-logo={slug}>
      {logo.path !== null && <path d={logo.path} />}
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
  const logo = useBrandLogo(organization)
  const wide = logo !== null && logo.shape.aspect >= WIDE_LOGO
  let content: ReactNode
  if (logo === null || organization.logo === null) {
    content = <span className="sim-wordmark min-w-0 break-words heading-5">{organization.name}</span>
  } else {
    content = (
      <>
        <LogoGlyph logo={logo} slug={organization.logo} fit="shape" className={`sim-logo max-w-full shrink-0 ${wide ? 'h-7' : 'h-8'}`} />
        <span className={wide ? 'sr-only' : 'sim-name min-w-0 break-words title-1'}>{organization.name}</span>
      </>
    )
  }
  return (
    <div className="sim-ground flex min-h-16 min-w-0 items-center gap-3 px-4 py-4 sm:px-8" data-filled={palette.filled} style={brandStyle(palette)}>
      {content}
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
  const logo = useBrandLogo(organization)
  const named = label === undefined ? { 'aria-hidden': true } : { role: 'img', 'aria-label': label }
  const look = BADGE[size]
  return (
    <span {...named} className={`sim-badge grid shrink-0 place-items-center border border-line ${look.box}`} style={brandStyle(palette)}>
      {logo !== null && organization.logo !== null ? (
        <LogoGlyph logo={logo} slug={organization.logo} fit="square" className={`sim-logo ${look.glyph}`} />
      ) : (
        <span className={`sim-logo font-sim ${look.initial}`}>{initial(organization.name)}</span>
      )}
    </span>
  )
}
