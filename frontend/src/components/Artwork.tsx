import { Reveal } from './Reveal.tsx'

/**
 * One width of a picture: AVIF always; WebP, for the browsers without AVIF,
 * where one ships at that width; and a PNG fallback only where the hero still
 * keeps one. Every browser the site's build supports (Vite's default target)
 * decodes WebP, so a JPEG or PNG is a file none of them fetches; new art ships
 * none. A picture always has a WebP at its widest width, so a browser without
 * AVIF gets every density (art.test.tsx and e2e/landing-art.spec.ts check).
 */
export type Rendition = { width: number; height: number; avif: string; webp?: string; fallback?: string }

export type Art = {
  /** Names the picture in the markup (data-art). */
  id: string
  /** The rendered width at each breakpoint, so the browser picks the right file before layout. */
  sizes: string
  /** Narrowest first. Each is the next density step for the same slot; the widest has a WebP. */
  renditions: readonly [Rendition, ...Rendition[]]
}

function srcSet(art: Art, pick: (rendition: Rendition) => string | undefined): string {
  return art.renditions
    .flatMap((rendition) => {
      const url = pick(rendition)
      return url ? [`${url} ${String(rendition.width)}w`] : []
    })
    .join(', ')
}

type PictureProps = {
  art: Art
  className?: string
  /**
   * The hero's pictures load eagerly (they are on the first screen): `high` for
   * the one that holds the largest paint, `eager` for the others. Everything
   * below the first screen is lazy.
   */
  priority?: 'high' | 'eager' | 'lazy'
}

/** The file an `<img>` falls back to: the first PNG where one ships, else the widest WebP. */
function fallbackOf(art: Art): string | undefined {
  return art.renditions.find((rendition) => rendition.fallback)?.fallback ?? art.renditions.findLast((rendition) => rendition.webp)?.webp
}

/**
 * A responsive, decorative picture: AVIF, then WebP, each at every width it
 * ships in, with the first rendition's pixel size as the element's
 * dimensions so the space is reserved before it loads. Where a PNG fallback
 * ships (the hero), the WebP is its own source and the PNG the image's;
 * elsewhere the WebP is the image's own srcset.
 */
export function Picture({ art, className = '', priority = 'lazy' }: PictureProps) {
  const [base] = art.renditions
  const webp = srcSet(art, (rendition) => rendition.webp)
  const png = srcSet(art, (rendition) => rendition.fallback)
  return (
    <picture>
      <source type="image/avif" srcSet={srcSet(art, (rendition) => rendition.avif)} sizes={art.sizes} />
      {png ? <source type="image/webp" srcSet={webp} sizes={art.sizes} /> : null}
      <img
        src={fallbackOf(art)}
        srcSet={png || webp}
        sizes={art.sizes}
        width={base.width}
        height={base.height}
        alt=""
        decoding="async"
        {...(priority === 'high' ? { fetchPriority: 'high' as const } : priority === 'lazy' ? { loading: 'lazy' as const } : {})}
        className={className}
      />
    </picture>
  )
}

type Props = {
  art: Art
  className?: string
  /** Stagger after its neighbour, in milliseconds. */
  delay?: number
}

/**
 * A decorative illustration on its own black panel.
 *
 * The art is drawn on pure black, so the panel is pure black in both themes:
 * on the dark canvas (the same black) it disappears and the line work sits
 * directly on the page, and on the light canvas it reads as a dark stage with
 * the same corner radius as the other large panels. The image fills the panel
 * edge to edge, so the panel's own rounding clips it and no inner radius is
 * needed.
 *
 * The illustrations restate what the text next to them says, so they are
 * hidden from assistive technology (alt="" and aria-hidden) rather than
 * described twice. They sit below the first screen: they load lazily, decode
 * off the main thread, and reserve their space with width and height so
 * nothing shifts when they arrive. The panel rises in with the section
 * reveals (design rules B7), as a plain fade under reduced motion.
 */
export function Artwork({ art, className = '', delay = 0 }: Props) {
  return (
    <Reveal className={className} delay={delay}>
      <div aria-hidden data-art={art.id} className="overflow-hidden rounded-3xl bg-art">
        <Picture art={art} className="block h-auto w-full" />
      </div>
    </Reveal>
  )
}
