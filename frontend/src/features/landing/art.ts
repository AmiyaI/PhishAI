// The landing page illustrations. Each one is drawn as thin white line work
// with a violet accent on pure black, and ships at the width it renders at
// (1x) and a sharper width for high density screens (2x, or the full
// resolution of the drawing when that is less), as AVIF and WebP with a JPEG
// fallback. The files are imported so Vite fingerprints them and serves them
// from the site's own origin, as the Content-Security-Policy (img-src 'self')
// requires.
import type { Art } from '../../components/Artwork.tsx'
import channels1440Avif from './art/channels-1440.avif'
import channels1440Jpg from './art/channels-1440.jpg'
import channels1440Webp from './art/channels-1440.webp'
import channels720Avif from './art/channels-720.avif'
import channels720Jpg from './art/channels-720.jpg'
import channels720Webp from './art/channels-720.webp'
import tagline1080Avif from './art/tagline-1080.avif'
import tagline1080Jpg from './art/tagline-1080.jpg'
import tagline1080Webp from './art/tagline-1080.webp'
import tagline680Avif from './art/tagline-680.avif'
import tagline680Jpg from './art/tagline-680.jpg'
import tagline680Webp from './art/tagline-680.webp'

/**
 * The landing sections' layout, as Tailwind lays it out: `max-w-6xl` (1152px)
 * with `px-4` gutters (16px), `sm:px-6` (24px) from 640px, and from `lg`
 * (1024px) a twelve column grid with `gap-12` (48px). e2e/landing-art.spec.ts
 * checks the hints below against the rendered width, so a change to those
 * classes that is not made here fails the suite.
 */
const GRID = { maxWidth: 1152, gutter: 16, gutterSm: 24, sm: 640, lg: 1024, columns: 12, gap: 48 } as const

/**
 * The `sizes` hint for art that spans `span` columns from `lg` and the content
 * width below it, at most `cap` pixels wide. The columns are fluid between
 * `lg` and the maximum width, so that range is a calc() rather than a fixed
 * width: a fixed width there overstates the slot and the browser downloads a
 * larger file than it shows.
 */
export function gridSizes(span: number, cap: number = Number.POSITIVE_INFINITY): string {
  const { maxWidth, gutter, gutterSm, sm, lg, columns, gap } = GRID
  const gaps = (columns - 1) * gap
  const spanned = (span - 1) * gap
  const widest = ((maxWidth - 2 * gutterSm - gaps) / columns) * span + spanned
  const entries = [
    `(min-width: ${String(maxWidth)}px) ${String(Math.min(widest, cap))}px`,
    `(min-width: ${String(lg)}px) calc((100vw - ${String(2 * gutterSm + gaps)}px) * ${String(span)} / ${String(columns)} + ${String(spanned)}px)`,
  ]
  // Below lg the art takes the content width until that reaches its cap. A
  // cap under the sm content width would need a phone breakpoint as well.
  if (cap + 2 * gutterSm < sm) throw new Error(`A ${String(cap)}px cap is narrower than the content at ${String(sm)}px.`)
  if (cap + 2 * gutterSm < lg) entries.push(`(min-width: ${String(cap + 2 * gutterSm)}px) ${String(cap)}px`)
  entries.push(`(min-width: ${String(sm)}px) calc(100vw - ${String(2 * gutterSm)}px)`, `calc(100vw - ${String(2 * gutter)}px)`)
  return entries.join(', ')
}

/** A fishing line lowers a hook toward an envelope whose seal carries a scan ring. Sits beside the tagline. */
export const taglineArt: Art = {
  id: 'tagline',
  // Seven of twelve columns on large screens (624px at the widest), the
  // content width capped at 680px below that (TaglineReveal.tsx). The
  // drawing's own resolution tops out at 1080px for this crop.
  sizes: gridSizes(7, 680),
  renditions: [
    { width: 680, height: 554, avif: tagline680Avif, webp: tagline680Webp, jpg: tagline680Jpg },
    { width: 1080, height: 880, avif: tagline1080Avif, webp: tagline1080Webp, jpg: tagline1080Jpg },
  ],
}

/** An envelope, a phone handset and a browser window: the three channels PhishAI trains on. Sits beside the benefits heading. */
export const channelsArt: Art = {
  id: 'channels',
  // Eight of twelve columns on large screens (720px at the widest), the full
  // content width below that (LandingPage.tsx, Benefits).
  sizes: gridSizes(8),
  renditions: [
    { width: 720, height: 286, avif: channels720Avif, webp: channels720Webp, jpg: channels720Jpg },
    { width: 1440, height: 573, avif: channels1440Avif, webp: channels1440Webp, jpg: channels1440Jpg },
  ],
}
