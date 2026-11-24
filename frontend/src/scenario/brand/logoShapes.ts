// The shape of each logo, from the boxes the browser measured for it (logoBoxes.ts,
// generated): the view box that crops it to its ink, and its width over height. A logo at
// least WIDE_LOGO times as wide as tall is a wordmark (FedEx, DHL, Uber, eBay), which
// already spells the name, so the name is not repeated beside it.
//
// Nothing here reads path data. A slug with no entry, or an entry that is not a usable
// box, has no shape, and the layouts then show the company's name instead of a logo.
import { LOGO_BOXES } from './logoBoxes.ts'

export const WIDE_LOGO = 2

export type LogoShape = {
  /** The SVG view box, cropped to the logo's ink. */
  viewBox: string
  /** Width over height of the ink. */
  aspect: number
}

/** The shape of a logo, or null for no slug, a slug this build has no box for, or a box that is not one. */
export function logoShape(slug: string | null): LogoShape | null {
  if (slug === null || !Object.hasOwn(LOGO_BOXES, slug)) return null
  const box: unknown = LOGO_BOXES[slug]
  if (!Array.isArray(box) || box.length !== 4 || !box.every((value) => typeof value === 'number' && Number.isFinite(value))) return null
  const [x, y, width, height] = box as [number, number, number, number]
  if (width <= 0 || height <= 0) return null
  return { viewBox: `${String(x)} ${String(y)} ${String(width)} ${String(height)}`, aspect: width / height }
}
