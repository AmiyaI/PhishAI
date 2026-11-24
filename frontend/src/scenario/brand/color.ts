// Contrast for brand colours, from WCAG 2.2: relative luminance and contrast ratio
// (Understanding SC 1.4.3 and 1.4.11). Brand colours arrive from the API as #RRGGBB and
// are not chosen for any surface: Robinhood's lime vanishes on white, Apple's black on a
// dark page. Nothing here adjusts a brand's colour; palette.ts picks what goes with it
// (the ground a logo sits on, the foreground on a brand fill) from these measurements.

export type Hex = `#${string}`

/** AA for text (SC 1.4.3): logo wordmarks, initials and button labels. */
export const TEXT_MINIMUM = 4.5
/** AA for graphics that identify something (SC 1.4.11): an icon logo. */
export const GRAPHIC_MINIMUM = 3

export const WHITE: Hex = '#FFFFFF'
export const BLACK: Hex = '#000000'

const HEX = /^#[0-9A-Fa-f]{6}$/

export function isHex(value: string): value is Hex {
  return HEX.test(value)
}

function channel(value: number): number {
  const c = value / 255
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}

/** Relative luminance, 0 for black to 1 for white. */
export function luminance(color: Hex): number {
  const value: string = color
  if (!isHex(value)) throw new Error(`Not a #RRGGBB colour: ${value}`)
  const [r, g, b] = [1, 3, 5].map((start) => channel(Number.parseInt(color.slice(start, start + 2), 16)))
  return 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0)
}

/** Contrast ratio between two colours, from 1 to 21. */
export function contrast(a: Hex, b: Hex): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05)
}

/**
 * Text or a glyph drawn on a fill of this colour: white wherever white reaches AA for
 * text, as brands set their own buttons (Microsoft's blue, PayPal's navy), and black
 * otherwise (yellow, lime, pale green). A fill on which white falls short of 4.5:1 has a
 * luminance above 0.18, so black reaches at least 4.66:1 on it: this always meets AA.
 */
export function foregroundOn(fill: Hex): Hex {
  return contrast(fill, WHITE) >= TEXT_MINIMUM ? WHITE : BLACK
}
