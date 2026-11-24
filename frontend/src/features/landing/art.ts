// The landing page pictures. Each ships at the width it renders at (1x) and
// sharper widths for high density screens, as AVIF and WebP, with a JPEG (or,
// for pictures with transparency, PNG) fallback at the first width. The files
// are imported so Vite fingerprints them and serves them from the site's own
// origin, as the Content-Security-Policy (img-src 'self') requires. The
// masters and the script that makes these files (process.py) live with the
// design assets, outside the repository, so no master reaches the bundle.
import type { Art } from '../../components/Artwork.tsx'
import channels1440Avif from './art/channels-1440.avif'
import channels1440Jpg from './art/channels-1440.jpg'
import channels1440Webp from './art/channels-1440.webp'
import channels720Avif from './art/channels-720.avif'
import channels720Jpg from './art/channels-720.jpg'
import channels720Webp from './art/channels-720.webp'
import conduits1672Avif from './art/hero-conduits-1672.avif'
import conduits1672Webp from './art/hero-conduits-1672.webp'
import conduits836Avif from './art/hero-conduits-836.avif'
import conduits836Png from './art/hero-conduits-836.png'
import conduits836Webp from './art/hero-conduits-836.webp'
import fish1200Avif from './art/hero-fish-1200.avif'
import fish1200Webp from './art/hero-fish-1200.webp'
import fish480Avif from './art/hero-fish-480.avif'
import fish480Png from './art/hero-fish-480.png'
import fish480Webp from './art/hero-fish-480.webp'
import fish800Avif from './art/hero-fish-800.avif'
import fish800Webp from './art/hero-fish-800.webp'
import prism1440Avif from './art/prism-1440.avif'
import prism1440Jpg from './art/prism-1440.jpg'
import prism1440Webp from './art/prism-1440.webp'
import prism720Avif from './art/prism-720.avif'
import prism720Jpg from './art/prism-720.jpg'
import prism720Webp from './art/prism-720.webp'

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

/**
 * A glass prism splits a white beam (a message) into coloured rays (its red
 * flags). Spans the full content width under the tagline (TaglineReveal.tsx),
 * on its own black stage in both themes. The render tops out at 1440px.
 */
export const prismArt: Art = {
  id: 'prism',
  sizes: gridSizes(12),
  renditions: [
    { width: 720, height: 396, avif: prism720Avif, webp: prism720Webp, fallback: prism720Jpg },
    { width: 1440, height: 792, avif: prism1440Avif, webp: prism1440Webp, fallback: prism1440Jpg },
  ],
}

/**
 * The fish, the brand mark, rendered as a glossy object: the hero's one
 * picture and its largest element, so it loads eagerly at high priority. It
 * shows at 240px wide on phones, 320px from sm, 400px from lg and 480px on
 * tall large screens (the --fish-w steps in index.css, checked by
 * e2e/hero.spec.ts), so 480px covers phones at 2x and the desktop at 1x, and
 * 1200px the desktop at 2.5x.
 */
export const HERO_FISH_WIDTH = { base: 240, sm: 320, lg: 400, lgTall: 480 } as const

export const heroFishArt: Art = {
  id: 'hero-fish',
  sizes: [
    `(min-width: 1024px) and (min-height: 860px) ${String(HERO_FISH_WIDTH.lgTall)}px`,
    `(min-width: 1024px) ${String(HERO_FISH_WIDTH.lg)}px`,
    `(min-width: 640px) ${String(HERO_FISH_WIDTH.sm)}px`,
    `${String(HERO_FISH_WIDTH.base)}px`,
  ].join(', '),
  renditions: [
    { width: 480, height: 360, avif: fish480Avif, webp: fish480Webp, fallback: fish480Png },
    { width: 800, height: 600, avif: fish800Avif, webp: fish800Webp },
    { width: 1200, height: 900, avif: fish1200Avif, webp: fish1200Webp },
  ],
}

/**
 * The glowing conduits behind the hero, with transparency so the same file
 * lights the black stage and sits as saturated tubes on the white one. The
 * layer is wider than the screen (index.css, .hero-conduit-box): below lg two
 * copies show one upper corner each, twice the stage wide on phones and 1.4
 * times from sm, and from lg one centred copy at least 1280px wide. Soft
 * enough that the 1672px render
 * stays crisp at those sizes.
 */
export const heroConduitsArt: Art = {
  id: 'hero-conduits',
  sizes: '(min-width: 1280px) 100vw, (min-width: 1024px) 1280px, (min-width: 640px) 140vw, 200vw',
  renditions: [
    { width: 836, height: 470, avif: conduits836Avif, webp: conduits836Webp, fallback: conduits836Png },
    { width: 1672, height: 941, avif: conduits1672Avif, webp: conduits1672Webp },
  ],
}

/** An envelope, a phone handset and a browser window: the three channels PhishAI trains on. Sits beside the benefits heading. */
export const channelsArt: Art = {
  id: 'channels',
  // Eight of twelve columns on large screens (720px at the widest), the full
  // content width below that (LandingPage.tsx, Benefits).
  sizes: gridSizes(8),
  renditions: [
    { width: 720, height: 286, avif: channels720Avif, webp: channels720Webp, fallback: channels720Jpg },
    { width: 1440, height: 573, avif: channels1440Avif, webp: channels1440Webp, fallback: channels1440Jpg },
  ],
}
