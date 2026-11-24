// How a company's colour is used inside a scenario. Every brand element sits on a ground
// chosen for contrast, never on a PhishAI theme surface, so the result is the same in the
// light and the dark theme, and every pair meets WCAG AA for every company
// (scripts/brand-contrast.test.ts checks all of them in both themes, and
// e2e/brand-contrast.spec.ts measures what the browser draws).
//
// The general rule: the band an email or page opens with, and the badge, are white with
// the logo in the brand colour where that colour reads on white, and otherwise filled
// with the brand colour with the logo in the computed foreground (white or black); the
// button is a brand fill with the computed foreground. On a dark sign in page the band is
// the page's own black, with the logo in the brand colour where that reads, else white.
// The most impersonated companies override parts of this with their own look
// (presentation.ts). A phishing and a legitimate scenario about one company get the same
// palette: it depends on the organization alone.
import type { CSSProperties } from 'react'
import type { Organization } from '../../api/types.ts'
import { BLACK, GRAPHIC_MINIMUM, TEXT_MINIMUM, WHITE, contrast, foregroundOn, isHex, type Hex } from './color.ts'
import { presentationOf, type Surface } from './presentation.ts'

export type { Surface } from './presentation.ts'

/**
 * The simulated message's own neutrals on each surface, fixed in both themes: real
 * emails and sign in pages look the same whatever the reader's theme. Equal to the
 * --sim-* tokens in src/styles/index.css (brand-contrast.test.ts compares them).
 */
export const SIM = {
  light: { canvas: '#F1F3F4', paper: '#FFFFFF', ink: '#1F1F1F', muted: '#5F6368', line: '#DADCE0' },
  dark: { canvas: '#000000', paper: '#121212', ink: '#FFFFFF', muted: '#B3B3B3', line: '#404040' },
} as const satisfies Record<Surface, Record<string, Hex>>

/** Used in place of a colour outside the contract, so a bad value cannot break the layout. */
const FALLBACK: Hex = '#5F6368'

/** A ground with the logo, or the wordmark, drawn on it, and the company's name beside it. */
export type Ground = {
  ground: Hex
  /** The logo's colour, or the wordmark's for a company with no icon. */
  logo: Hex
  /** The company's name as text beside an icon: the logo colour where it reads as text, else a readable neutral. */
  name: Hex
}

export type BrandPalette = {
  /** The brand colour, as the API sent it (or the neutral fallback). */
  brand: Hex
  /** The surface of the company's sign in page. */
  page: Surface
  /** The band on each surface: an email is always light, a page is light or dark. */
  band: Record<Surface, Ground>
  /** The badge: a browser tab's icon, a caller's picture. Only drawn for a company with an icon. */
  badge: Pick<Ground, 'ground' | 'logo'>
  /**
   * The company's primary button. A fill that barely differs from its page (Snapchat's
   * yellow on white) gets an edge in its label colour, so it still reads as a button.
   */
  button: { fill: Hex; label: Hex; edge: Hex | null }
}

/** Below this contrast with its page, a button's fill alone does not show where it is. */
export const BUTTON_VISIBLE = 1.3

export function brandColor(organization: Organization): Hex {
  return isHex(organization.color) ? organization.color : FALLBACK
}

/** Whether the scenario's company has an icon to draw; otherwise its name is the wordmark. */
export function hasIcon(organization: Organization): boolean {
  return organization.logo !== null
}

/** The name beside a logo: in the logo's colour where it reads as text there, else the ground's foreground. */
function withName(ground: Hex, logo: Hex): Ground {
  return { ground, logo, name: contrast(logo, ground) >= TEXT_MINIMUM ? logo : foregroundOn(ground) }
}

/**
 * The general rule on a light surface. An icon needs 3:1 against its ground (a graphic,
 * SC 1.4.11); a wordmark is text and needs 4.5:1 (SC 1.4.3). Where the brand colour
 * reaches that on white, the logo is drawn in it on white, as on most real emails and
 * sign in pages. Where it does not (lime, yellow, pale greens and oranges), the ground
 * becomes the brand colour and the logo is drawn in the foreground computed for it, as
 * those brands do themselves.
 */
function onLight(brand: Hex, minimum: number): Ground {
  if (contrast(brand, WHITE) < minimum) return withName(brand, foregroundOn(brand))
  return { ground: WHITE, logo: brand, name: contrast(brand, WHITE) >= TEXT_MINIMUM ? brand : SIM.light.ink }
}

/** The general rule on a dark sign in page: the page's black, the logo in the brand colour where it reads. */
function onDark(brand: Hex, minimum: number): Ground {
  return withName(BLACK, contrast(brand, BLACK) >= minimum ? brand : WHITE)
}

/** Picks the colours a branded layout needs for one company. */
export function brandPalette(organization: Organization): BrandPalette {
  const brand = brandColor(organization)
  const minimum = hasIcon(organization) ? GRAPHIC_MINIMUM : TEXT_MINIMUM
  const own = presentationOf(organization.id)
  const band = own.band ? withName(own.band.ground, own.band.logo) : null
  const light = onLight(brand, minimum)
  const page = own.page ?? 'light'
  const { fill, label } = own.button ?? { fill: brand, label: foregroundOn(brand) }
  return {
    brand,
    page,
    band: { light: band ?? light, dark: band ?? onDark(brand, minimum) },
    badge: own.badge ?? { ground: light.ground, logo: light.logo },
    button: { fill, label, edge: contrast(fill, SIM[page].paper) < BUTTON_VISIBLE ? label : null },
  }
}

/** The custom properties of a band (styles/index.css, .sim-band). */
export function bandStyle(ground: Ground): CSSProperties {
  return { '--band-ground': ground.ground, '--band-logo': ground.logo, '--band-name': ground.name } as CSSProperties
}

/** The custom properties of a badge (styles/index.css, .sim-badge). */
export function badgeStyle(palette: BrandPalette): CSSProperties {
  return { '--badge-ground': palette.badge.ground, '--badge-logo': palette.badge.logo } as CSSProperties
}

/** The custom properties of the simulated message: its button (styles/index.css, .sim-button). */
export function simStyle(palette: BrandPalette): CSSProperties {
  const { fill, label, edge } = palette.button
  return { '--button-fill': fill, '--button-label': label, '--button-edge': edge ?? 'transparent' } as CSSProperties
}
