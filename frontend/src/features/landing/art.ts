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

/** A fishing line lowers a hook toward an envelope whose seal carries a scan ring. Sits beside the tagline. */
export const taglineArt: Art = {
  id: 'tagline',
  // Seven of twelve columns (672px) on large screens, capped at 680px below
  // that. The drawing's own resolution tops out at 1080px for this crop.
  sizes: '(min-width: 1024px) 672px, (min-width: 728px) 680px, 100vw',
  renditions: [
    { width: 680, height: 554, avif: tagline680Avif, webp: tagline680Webp, jpg: tagline680Jpg },
    { width: 1080, height: 880, avif: tagline1080Avif, webp: tagline1080Webp, jpg: tagline1080Jpg },
  ],
}

/** An envelope, a phone handset and a browser window: the three channels PhishAI trains on. Sits beside the benefits heading. */
export const channelsArt: Art = {
  id: 'channels',
  // Eight of twelve columns (720px) on large screens; the full content width below that.
  sizes: '(min-width: 1024px) 720px, 100vw',
  renditions: [
    { width: 720, height: 286, avif: channels720Avif, webp: channels720Webp, jpg: channels720Jpg },
    { width: 1440, height: 573, avif: channels1440Avif, webp: channels1440Webp, jpg: channels1440Jpg },
  ],
}
