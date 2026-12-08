// The pieces of a company's look inside a scenario: its logo, the band an email or a page
// opens with, and the small picture a browser tab or a phone shows for it, plus the
// neutral sender picture of an email.
//
// Boundary: the band is drawn inside the simulated message (the .sim surface in
// src/styles/index.css), which looks like the impersonated company's design, not
// PhishAI's, the way a screenshot inside a product page does. The badges sit in PhishAI's
// own chrome (the browser tab, the call screen, the mail app header) and carry their own
// ground, so they never depend on the theme. Logos are built from Simple Icons path data
// as SVG elements: nothing is fetched and no markup is injected. A company with no icon
// (logo null) is shown by its name, set as a wordmark; no logo is ever drawn in its place,
// and its badge is the same neutral mark an unknown site or caller gets.
import { GlobeSimpleIcon, UserIcon } from '@phosphor-icons/react'
import type { Organization } from '../../api/types.ts'
import { useLogoPath } from './logoStore.ts'
import { WIDE_LOGO, logoShape, type LogoShape } from './logoShapes.ts'
import { styleClass } from '../../site/styleClass.ts'
import { badgeStyle, bandStyle, brandPalette, type Surface } from './palette.ts'

type Logo = { slug: string; shape: LogoShape; path: string | null }

/**
 * A company's logo, or null when there is none to draw: no icon in Simple Icons (logo
 * null), a slug this build has no shape or path for, or a chunk that failed to load.
 * While the chunk loads, the logo is an empty box of its final size, so nothing moves.
 */
function useBrandLogo(organization: Organization): Logo | null {
  const slug = organization.logo
  const shape = logoShape(slug)
  const path = useLogoPath(shape ? slug : null)
  if (slug === null || !shape || path.status === 'missing') return null
  return { slug, shape, path: path.status === 'ready' ? path.path : null }
}

/**
 * A Simple Icons logo as an SVG element, in the current text colour, with the view box
 * cropped to its ink (logoBoxes.ts, measured when it was generated) so it fills the space
 * it is given. Always hidden from assistive technology: whatever shows it gives the
 * company's name in text or a label.
 */
function LogoGlyph({ logo, className, fit }: { logo: Logo; className: string; fit: 'shape' | 'square' }) {
  const shaped = fit === 'shape' ? ` ${styleClass({ aspectRatio: String(logo.shape.aspect) })}` : ''
  return (
    <svg viewBox={logo.shape.viewBox} aria-hidden="true" focusable="false" fill="currentColor" className={`${className}${shaped}`} data-logo={logo.slug}>
      {logo.path !== null && <path d={logo.path} />}
    </svg>
  )
}

/**
 * The band an email or a page opens with. A compact symbol (PayPal's P, Apple's apple)
 * sits beside the company's name; a wide logo is a wordmark that already spells the name
 * (FedEx, Uber), so it stands alone and the name is given to assistive technology only;
 * a company with no icon, or a logo that cannot be drawn, is its name set as a wordmark.
 * Its colours come from palette.ts for the surface it sits on.
 */
export function BrandBand({ organization, surface = 'light' }: { organization: Organization; surface?: Surface }) {
  const palette = brandPalette(organization)
  const logo = useBrandLogo(organization)
  const wide = logo !== null && logo.shape.aspect >= WIDE_LOGO
  return (
    <div className={`sim-band flex min-h-16 min-w-0 items-center gap-3 px-4 py-4 sm:px-8 ${styleClass(bandStyle(palette.band[surface]))}`}>
      {logo === null ? (
        // The name is the company's own wordmark when it has no icon; else it stands in for one.
        <span className={`${organization.logo === null ? 'sim-band-logo' : 'sim-band-name'} min-w-0 break-words heading-5`} data-wordmark>
          {organization.name}
        </span>
      ) : (
        <>
          <LogoGlyph logo={logo} fit="shape" className={`sim-band-logo max-w-full shrink-0 ${wide ? 'h-7' : 'h-8'}`} />
          <span className={wide ? 'sr-only' : 'sim-band-name min-w-0 break-words title-1'}>{organization.name}</span>
        </>
      )}
    </div>
  )
}

type BadgeProps = {
  organization: Organization
  /** tab: a browser tab's icon; caller: the picture on an incoming call screen. */
  kind: 'tab' | 'caller'
  /** Text for assistive technology when nothing beside the badge names the company. */
  label?: string | undefined
}

// The glyph fills most of the badge. A caller's wide wordmark (DHL, FedEx) gets a wide
// badge, so it is as legible as a compact symbol rather than a thin strip in a circle.
const BADGE = {
  tab: { box: 'size-5 rounded-sm', wideBox: 'size-5 rounded-sm', glyph: 'size-4', wideGlyph: 'size-4', neutral: 14 },
  caller: { box: 'size-20 rounded-full', wideBox: 'h-20 w-40 rounded-2xl', glyph: 'size-12', wideGlyph: 'w-32', neutral: 40 },
} as const

/**
 * The small picture of the company: a browser tab's icon, the picture a phone's caller
 * ID shows (which a spoofed number gets just the same, the lesson of a phishing call).
 * The logo is on the ground chosen for it (palette.ts). A company with no icon gets the
 * neutral mark a browser or a phone shows when it has none: a globe or a person. A ring
 * in the theme's line colour keeps a white badge visible on the light theme and a dark
 * one on the dark theme.
 */
export function BrandBadge({ organization, kind, label }: BadgeProps) {
  const palette = brandPalette(organization)
  const logo = useBrandLogo(organization)
  const named = label === undefined ? { 'aria-hidden': true } : { role: 'img', 'aria-label': label }
  const look = BADGE[kind]
  if (logo === null) {
    const Neutral = kind === 'tab' ? GlobeSimpleIcon : UserIcon
    return (
      <span {...named} className={`grid shrink-0 place-items-center border border-line bg-surface-3 text-ink-muted ${look.box}`} data-neutral>
        <Neutral aria-hidden size={look.neutral} weight={kind === 'tab' ? 'regular' : 'fill'} />
      </span>
    )
  }
  const wide = logo.shape.aspect >= WIDE_LOGO
  return (
    <span {...named} className={`sim-badge grid shrink-0 place-items-center border border-line ${wide ? look.wideBox : look.box} ${styleClass(badgeStyle(palette))}`}>
      <LogoGlyph logo={logo} fit={wide && kind === 'caller' ? 'shape' : 'square'} className={`sim-badge-logo ${wide ? look.wideGlyph : look.glyph}`} />
    </span>
  )
}

/** The first letter or digit of a sender's name, as a mail app's picture for a sender it cannot verify. */
function initialOf(name: string): string | null {
  return /[\p{L}\p{N}]/u.exec(name)?.[0]?.toLocaleUpperCase() ?? null
}

/**
 * The sender picture of every email, phishing or legitimate: the neutral initial a mail
 * app shows for a sender it has not verified. Real mail apps only show a brand's logo
 * for a sender whose domain proves it (BIMI), so a logo beside a lookalike address
 * would teach the wrong cue. The company's logo stays in the message itself, which the
 * sender writes in real life. Depends on the display name only, never on the answer.
 */
export function SenderAvatar({ name }: { name: string }) {
  const letter = initialOf(name)
  return (
    <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-surface-3 title-3 text-ink-muted" data-sender-avatar>
      {letter ?? <UserIcon size={20} weight="fill" />}
    </span>
  )
}
