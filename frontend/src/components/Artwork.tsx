import { Reveal } from './Reveal.tsx'

/**
 * One width of a picture: AVIF and WebP, and the universally supported
 * fallback (JPEG, or PNG where the picture has transparency) where one ships
 * at that width. The first rendition always has a WebP and a fallback; a
 * wider one may leave out its WebP when that file would cost far more than
 * the few browsers that need it justify (the prism fish, prismArt.ts).
 */
export type Rendition = { width: number; height: number; avif: string; webp?: string; fallback?: string }

export type Art = {
  /** Names the picture in the markup (data-art). */
  id: string
  /** The rendered width at each breakpoint, so the browser picks the right file before layout. */
  sizes: string
  /** Narrowest first. Each is the next density step for the same slot. */
  renditions: readonly [Rendition & { webp: string; fallback: string }, ...Rendition[]]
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

/**
 * A responsive, decorative picture: AVIF, then WebP, then the fallback, each
 * at every width it ships in, with the first rendition's pixel size as the
 * element's dimensions so the space is reserved before it loads.
 */
export function Picture({ art, className = '', priority = 'lazy' }: PictureProps) {
  const [base] = art.renditions
  const fallbacks = srcSet(art, (rendition) => rendition.fallback)
  return (
    <picture>
      <source type="image/avif" srcSet={srcSet(art, (rendition) => rendition.avif)} sizes={art.sizes} />
      <source type="image/webp" srcSet={srcSet(art, (rendition) => rendition.webp)} sizes={art.sizes} />
      <img
        src={base.fallback}
        srcSet={fallbacks}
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
