// The prism section's picture (PrismSection.tsx), in its own module so its
// files are named only in the chunk after the hero, never in the landing
// chunk the first paint waits for (art.ts holds the hero's).
import type { Art } from '../../components/Artwork.tsx'
import prismFish430Avif from './art/prism-fish-430.avif'
import prismFish860Avif from './art/prism-fish-860.avif'
import prismFish860Webp from './art/prism-fish-860.webp'

/** The prism fish's width in CSS pixels at each breakpoint (sections.css, .prism-object). */
export const PRISM_FISH_WIDTHS = { base: 280, sm: 340, lg: 360, xl: 400 } as const

/**
 * The PhishAI fish as a thick glass crystal, the prism the message's light
 * passes through (PrismSection.tsx). Its black became transparency, so the
 * same file is the render over the black panel and clear glass over the
 * light one. It shows at most 400px wide (280px on phones), so 860px covers
 * desktops at 2x and phones at 3x, in both formats. Its alpha carries the
 * glass's light, and lossy alpha bands, so the one WebP, at 860, keeps its
 * alpha lossless (stepped to 128 levels, scripts/process-art.py): the few
 * browsers without AVIF take it on every screen, so they get the same
 * sharpness. AVIF browsers take the 430 or the 860.
 */
export const prismFishArt: Art = {
  id: 'prism-fish',
  sizes: `(min-width: 1280px) ${String(PRISM_FISH_WIDTHS.xl)}px, (min-width: 1024px) ${String(PRISM_FISH_WIDTHS.lg)}px, (min-width: 640px) ${String(PRISM_FISH_WIDTHS.sm)}px, ${String(PRISM_FISH_WIDTHS.base)}px`,
  renditions: [
    { width: 430, height: 327, avif: prismFish430Avif },
    { width: 860, height: 655, avif: prismFish860Avif, webp: prismFish860Webp },
  ],
}
