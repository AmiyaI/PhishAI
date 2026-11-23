// How a company's colour is used inside a scenario. Every brand element sits on a ground
// chosen for contrast: the logo band at the top of an email or page and the round badge
// are white with the logo in the brand colour when that colour reads on white, and
// otherwise are filled with the brand colour, with the logo in the computed foreground
// (white or black); the button is always a brand fill with the computed foreground. None
// is drawn on a PhishAI theme surface, so the result is the same in the light and the
// dark theme, and every pair meets WCAG AA for every company (palette.test.ts checks all
// 52 in both themes). A phishing and a legitimate scenario about one company get the same
// palette: it depends on the organization alone.
import type { CSSProperties } from 'react'
import type { Organization } from '../../api/types.ts'
import { GRAPHIC_MINIMUM, TEXT_MINIMUM, WHITE, contrast, foregroundOn, isHex, type Hex } from './color.ts'

/**
 * The simulated message's own neutral colours, fixed in both themes because real emails
 * and sign in pages are light whatever the reader's theme. Equal to the --sim-* tokens in
 * src/styles/index.css (palette.test.ts compares them).
 */
export const SIM = {
  paper: '#FFFFFF',
  ink: '#1F1F1F',
  muted: '#5F6368',
} as const satisfies Record<string, Hex>

/** Used in place of a colour outside the contract, so a bad value cannot break the layout. */
const FALLBACK: Hex = '#5F6368'

export type BrandPalette = {
  /** The brand colour: the button fill, and the logo's colour or ground. */
  brand: Hex
  /** Text, logos and markers on a brand fill: white where it reaches AA, else black (color.ts). */
  onBrand: Hex
  /** True when the logo's ground is the brand colour itself, because the colour fails on white. */
  filled: boolean
  /** What the logo or wordmark sits on: the band at the top of an email or page, the badge. */
  ground: Hex
  /** The colour the logo, or the wordmark when there is no icon, is drawn in on that ground. */
  logo: Hex
  /** The company name beside an icon: the brand colour where it reads as text, else ink. */
  name: Hex
}

export function brandColor(organization: Organization): Hex {
  return isHex(organization.color) ? organization.color : FALLBACK
}

/** Whether the scenario's company has an icon to draw; otherwise its name is the wordmark. */
export function hasIcon(organization: Organization): boolean {
  return organization.logo !== null
}

/**
 * Picks the colours a branded layout needs for one company. An icon logo needs 3:1
 * against its ground (a graphic, SC 1.4.11); a wordmark or an initial is text and needs
 * 4.5:1 (SC 1.4.3). Where the brand colour reaches that on white, the logo is drawn in it
 * on white, as on most real emails and sign in pages. Where it does not (lime, yellow,
 * pale greens and oranges), the ground becomes the brand colour and the logo is drawn in
 * the foreground computed for it, as those brands do themselves.
 */
export function brandPalette(organization: Organization): BrandPalette {
  const brand = brandColor(organization)
  const onBrand = foregroundOn(brand)
  const minimum = hasIcon(organization) ? GRAPHIC_MINIMUM : TEXT_MINIMUM
  const filled = contrast(brand, WHITE) < minimum
  return {
    brand,
    onBrand,
    filled,
    ground: filled ? brand : WHITE,
    logo: filled ? onBrand : brand,
    name: filled ? onBrand : contrast(brand, WHITE) >= TEXT_MINIMUM ? brand : SIM.ink,
  }
}

/** The custom properties the .sim-* classes in src/styles/index.css read. */
export function brandStyle(palette: BrandPalette): CSSProperties {
  return {
    '--brand': palette.brand,
    '--on-brand': palette.onBrand,
    '--brand-ground': palette.ground,
    '--brand-logo': palette.logo,
    '--brand-name': palette.name,
  } as CSSProperties
}
