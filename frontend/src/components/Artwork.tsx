import { Reveal } from './Reveal.tsx'

export type ArtFormat = 'avif' | 'webp' | 'jpg'

/** One width of an illustration, in every format, with its exact pixel size. */
export type Rendition = { width: number; height: number } & Record<ArtFormat, string>

export type Art = {
  /** Names the illustration in the markup (data-art). */
  id: string
  /** The rendered width at each breakpoint, so the browser picks the right file before layout. */
  sizes: string
  /** The 1x rendition first, then the sharper one for high density screens. */
  renditions: readonly [Rendition, Rendition]
}

type Props = {
  art: Art
  className?: string
  /** Stagger after its neighbour, in milliseconds. */
  delay?: number
}

function srcSet(art: Art, format: ArtFormat): string {
  return art.renditions.map((rendition) => `${rendition[format]} ${String(rendition.width)}w`).join(', ')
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
  const [base] = art.renditions
  return (
    <Reveal className={className} delay={delay}>
      <div aria-hidden data-art={art.id} className="overflow-hidden rounded-3xl bg-art">
        <picture>
          <source type="image/avif" srcSet={srcSet(art, 'avif')} sizes={art.sizes} />
          <source type="image/webp" srcSet={srcSet(art, 'webp')} sizes={art.sizes} />
          <img
            src={base.jpg}
            srcSet={srcSet(art, 'jpg')}
            sizes={art.sizes}
            width={base.width}
            height={base.height}
            alt=""
            loading="lazy"
            decoding="async"
            className="block h-auto w-full"
          />
        </picture>
      </div>
    </Reveal>
  )
}
