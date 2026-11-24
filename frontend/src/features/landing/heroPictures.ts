// The hero's two pictures: their file stems, widths and sizes hints. Shared by
// art.ts (the <picture> markup) and vite.config.ts (the landing route's
// preload), so the preload always asks for exactly the file the page uses and
// the browser never fetches twice. No asset imports here: the build config
// reads this file in Node.

/** The fish's width: 240px on phones, 320px from sm, and from lg as large as the screen's height allows, 200px to 480px (--fish-w in index.css). */
export const HERO_FISH_SIZES = '(min-width: 1024px) clamp(200px, calc((100vh - 452px) * 4 / 3), 480px), (min-width: 640px) 320px, 240px'

/** The conduit layer's width (.hero-conduit-box in index.css). */
export const HERO_CONDUITS_SIZES = '(min-width: 1280px) 100vw, (min-width: 1024px) 1280px, (min-width: 640px) 140vw, 200vw'

/**
 * Below lg the conduits are drawn twice the stage wide and are the first
 * screen's largest paint, so there they are fetched at high priority too;
 * from lg the fish and the headline are, and the conduits wait their turn.
 */
export const HERO_NARROW = '(max-width: 1023px)'

/** Each hero picture, and the screens on which it holds the largest paint (fetched at high priority there). */
export type HeroPicture = { stem: string; widths: readonly number[]; sizes: string; highPriority: 'always' | typeof HERO_NARROW }

export const HERO_PICTURES: readonly HeroPicture[] = [
  { stem: 'hero-fish', widths: [480, 800, 1200], sizes: HERO_FISH_SIZES, highPriority: 'always' },
  { stem: 'hero-conduits', widths: [836, 1672], sizes: HERO_CONDUITS_SIZES, highPriority: HERO_NARROW },
]

/** The only route that shows the hero, and so the only one that preloads its pictures. */
export const HERO_ROUTE = '/'

/**
 * Pictures with no edge to resolve: the conduits are soft, blooming light by
 * design, and the image model's largest render (1672px) is all the detail
 * they have; a larger file would only be an upscale of it. Every other
 * picture ships enough pixels for the size it renders at, at 2x and at 3x on
 * phones (e2e/landing-art.spec.ts). The prism and the envelope scene are
 * drawn, not rendered, so they are sharp at any density.
 */
export const SOFT_FOCUS_ART: ReadonlySet<string> = new Set(['hero-conduits'])
