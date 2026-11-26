import { useId } from 'react'
import '../../styles/badges.css'
import { isHidden, isRetiring } from '../achievements.ts'
import { badgeFor, tierOf, type BadgeSpec, type Tier } from './catalogue.ts'
import { usePlainGlass } from './plainGlass.ts'
import { DETAIL, geometryOf, type BadgeSize, type Geometry, type Run } from './shapes.ts'
import { progressShare, type BadgeProgress, type BadgeState } from './state.ts'

type Props = {
  /** The achievement's id. One this build does not know draws the generic ring. */
  id: string
  state: BadgeState
  size: BadgeSize
  /** The tier shown, from 1. Today's achievements have one tier, so they draw tier one, Clear. */
  tier?: number
  /** How many tiers the achievement has: the facets under the art count them when there are several. */
  tierCount?: number
  /**
   * Progress toward the goal, only when the API sends it: in progress it lights an arc along the
   * edge, and on an earned badge a thin arc toward the next tier. Never invented: without it an
   * unearned badge is drawn locked.
   */
  progress?: BadgeProgress
  /**
   * The badge is forming (the round summary's reveal): an earned badge of 64 pixels or more
   * carries the band of light that styles/moments.css passes through its glass. It rests unseen.
   */
  forming?: boolean
  className?: string
}

/**
 * The art for one achievement, drawn from data: the group's shape, the achievement's glyph and
 * the tier's glass, in its state, designed for the size it is shown at (shapes.ts, DETAIL).
 *
 * Earned, it is a piece of the prism: cut glass with light passing through it, in the landing
 * page's glass fish's family (EarnedGlass has its layers); at 64 and 128 it casts a soft light on
 * the surface under it, at the capped strengths (design rules B4: `badge-art` is a luminous root).
 * Locked, it is an unlit outline with its glyph muted, and a hidden achievement's outline shows
 * no glyph at all. In progress, an arc lights along the edge for the share done.
 *
 * SVG, every id unique to the instance, a fixed box (no layout shift), and still: the round summary
 * assembles it (styles/moments.css). The sizes shown many at once (24, 40, 64) have no filter, mask
 * or clip; earned at 128 the glass has its volume (VolumeInside, VolumeGlints), from filters over
 * the badge's own box, unless the system asks for plain glass (plainGlass.ts). Decoration only:
 * the name and the state are always text beside it.
 */
export function BadgeArt({ id, state, size, tier = 1, tierCount = 1, progress, forming = false, className = '' }: Props) {
  const spec = badgeFor(id)
  const share = progressShare(progress)
  // An unearned badge with nothing to measure is locked: the art never shows progress the API did not send.
  const shown: BadgeState = state === 'progress' && share === null ? 'locked' : state
  const material = tierOf(tier)
  const detail = DETAIL[size]
  const facetCount = spec && detail.facets > 0 ? Math.min(Math.max(Math.round(tierCount), 1), 3) : 1
  const facetStrip = facetCount > 1 ? detail.facets : 0
  // The large sizes give earned glass its volume, unless the system asks for plain glass (plainGlass.ts, which
  // only the large sizes listen to), or the achievement is being retired and so drawn plainly.
  const plainGlass = usePlainGlass(detail.volume)
  const volume = spec !== null && shown === 'earned' && detail.volume && !plainGlass && !isRetiring({ id })
  return (
    <span
      aria-hidden
      className={`badge-art ${className}`}
      style={{ width: size, height: size + facetStrip }}
      data-group={spec?.group ?? 'unknown'}
      data-state={shown}
      data-tier={material}
      data-size={size}
      data-plain={isRetiring({ id }) ? '' : undefined}
      data-volume={volume ? '' : undefined}
    >
      {spec ? (
        <Glass spec={spec} hidden={isHidden({ id })} plain={isRetiring({ id })} state={shown} size={size} material={material} tier={tier} facetCount={facetCount} facetStrip={facetStrip} share={share} forming={forming} volume={volume} />
      ) : (
        <UnknownRing size={size} />
      )}
    </span>
  )
}

/** An achievement this build does not know yet: a plain ring, its name beside it. */
function UnknownRing({ size }: { size: BadgeSize }) {
  const detail = DETAIL[size]
  return (
    <svg className="badge-svg" width={size} height={size} viewBox={`0 0 ${String(size)} ${String(size)}`} focusable="false">
      <circle className="ba-unknown" cx={size / 2} cy={size / 2} r={size / 2 - detail.margin - detail.rim} fill="none" strokeWidth={detail.rim + 0.25} />
    </svg>
  )
}

type GlassProps = {
  spec: BadgeSpec
  /** Hidden until earned: locked, it never shows its glyph. */
  hidden: boolean
  /** Drawn plainly, without its cast light: an achievement being retired. */
  plain: boolean
  state: BadgeState
  size: BadgeSize
  material: Tier
  tier: number
  facetCount: number
  facetStrip: number
  share: number | null
  forming: boolean
  /** Draw the glass's volume (VolumeInside, VolumeGlints): the large sizes, earned, unless the system asks for plain glass. */
  volume: boolean
}

/** The spectrum's four light stops, in the order a prism spreads them. */
const SPECTRUM = ['violet', 'blue', 'cyan', 'pink'] as const

function Glass({ spec, hidden, plain, state, size, material, tier, facetCount, facetStrip, share, forming, volume }: GlassProps) {
  const uid = `ba${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  const lit = state === 'earned'
  const arc = share === null ? null : state === 'progress' || lit ? share : null
  return (
    <>
      {lit ? <EarnedGlass spec={spec} plain={plain} size={size} material={material} arc={arc} forming={forming} volume={volume} uid={uid} /> : <UnlitGlass spec={spec} hidden={hidden} size={size} arc={arc} uid={uid} />}
      {facetStrip > 0 && <Facets size={size} height={facetStrip} count={facetCount} lit={Math.min(Math.max(Math.round(tier), 0), facetCount)} earned={lit} />}
    </>
  )
}

/**
 * Earned: a piece of cut glass with light passing through it, in layers from the back.
 *
 * - The body: tinted glass you see the surface through, deeper toward the shaded lower left and
 *   clearer where the light leaves, lower right; a violet core glows low inside it.
 * - The bevel: one band round the face, bright where it faces the light and holding the violet
 *   on the far side, as thick glass holds its colour in its walls.
 * - The tier: Clear is smooth; Prism cuts the face into facets round a table and one facet carries
 *   a band of split light; Spectrum carries the spectrum through every facet.
 * - The light: from 64 the caustic, light gathered along the inside of the far lower wall,
 *   brightest toward the side the light leaves by, white turning cyan; a thin specular highlight along the bevel facing the light, and on the far edge the
 *   dispersion fringe, cyan with pink split just inside it (the prism's own motif).
 * - The glyph, cut into the glass: its lit lower edge, its shaded upper edge, then the cut itself.
 *
 * Small sizes draw less (shapes.ts, DETAIL); only the large ones add the volume, with its filters.
 */
function EarnedGlass({ spec, plain, size, material, arc, forming, volume, uid }: { spec: BadgeSpec; plain: boolean; size: BadgeSize; material: Tier; arc: number | null; forming: boolean; volume: boolean; uid: string }) {
  const detail = DETAIL[size]
  const geometry = geometryOf(spec.group, size)
  const ref = (name: string) => `url(#${uid}-${name})`
  const Glyph = spec.glyph
  const glyphAt = { x: geometry.glyph.x - geometry.glyph.size / 2, y: geometry.glyph.y - geometry.glyph.size / 2 }
  const engrave = Math.max(0.5, size / 96)
  const casts = detail.cast && !plain
  const sheen = forming && size >= 64
  const faceted = material !== 'clear' && geometry.facets.length > 0
  const along = (run: Run) => ({ gradientUnits: 'userSpaceOnUse' as const, x1: run.from[0], y1: run.from[1], x2: run.to[0], y2: run.to[1] })
  const glyphProps = { width: geometry.glyph.size, height: geometry.glyph.size, weight: detail.weight }

  return (
    <>
      {casts && <span className="badge-cast" />}
      <svg className="badge-svg" width={size} height={size} viewBox={`0 0 ${String(size)} ${String(size)}`} focusable="false">
        <defs>
          {/* The body: shaded toward the lower left, clearer where the light leaves, lower right. */}
          <linearGradient id={`${uid}-body`} x1="0.35" y1="0" x2="0.5" y2="1">
            <stop offset="0" className="ba-body-0" />
            <stop offset="0.62" className="ba-body-1" />
            <stop offset="1" className="ba-body-2" />
          </linearGradient>
          {/* The core: violet light gathered low in the glass. */}
          <radialGradient id={`${uid}-core`} cx="0.55" cy="0.96" r="0.56">
            <stop offset="0" className="ba-core-0" />
            <stop offset="1" className="ba-core-1" />
          </radialGradient>
          {geometry.face && (
            <linearGradient id={`${uid}-bevel`} x1="0.1" y1="0" x2="0.9" y2="1">
              <stop offset="0" className="ba-bevel-0" />
              <stop offset="0.45" className="ba-bevel-1" />
              <stop offset="1" className="ba-bevel-2" />
            </linearGradient>
          )}
          {geometry.face && (
            // From 40 the rim itself carries the iridescence of thick glass: cyan where the light enters, pink where it leaves.
            <linearGradient id={`${uid}-rim`} x1="0.15" y1="0" x2="0.85" y2="1">
              <stop offset="0" className="ba-rim-0" />
              <stop offset="0.5" className="ba-rim-1" />
              <stop offset="1" className="ba-rim-2" />
            </linearGradient>
          )}
          {detail.depth && (
            <linearGradient id={`${uid}-highlight`} {...along(geometry.highlight)}>
              <stop offset="0" className="ba-highlight-0" />
              <stop offset="0.4" className="ba-highlight-1" />
              <stop offset="0.82" className="ba-highlight-2" />
              <stop offset="1" className="ba-highlight-3" />
            </linearGradient>
          )}
          {detail.caustic && (
            <linearGradient id={`${uid}-caustic`} {...along(geometry.caustic)}>
              <stop offset="0" className="ba-caustic-0" />
              <stop offset="0.62" className="ba-caustic-1" />
              <stop offset="0.8" className="ba-caustic-2" />
              <stop offset="1" className="ba-caustic-3" />
            </linearGradient>
          )}
          {detail.fringe > 0 && (
            <linearGradient id={`${uid}-fringe`} {...along(geometry.fringe)}>
              <stop offset="0" className="ba-fringe-0" />
              <stop offset="0.18" className="ba-fringe-1" />
              <stop offset="0.82" className="ba-fringe-2" />
              <stop offset="1" className="ba-fringe-3" />
            </linearGradient>
          )}
          {geometry.split && detail.fringe > 0 && (
            <linearGradient id={`${uid}-split`} {...along(geometry.split)}>
              <stop offset="0" className="ba-split-0" />
              <stop offset="0.4" className="ba-split-1" />
              <stop offset="1" className="ba-split-2" />
            </linearGradient>
          )}
          {faceted &&
            (material === 'prism' ? ['band'] : SPECTRUM).map((hue) => (
              <linearGradient key={hue} id={`${uid}-${hue}`} x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" className={`ba-${hue}-0`} />
                <stop offset="1" className={`ba-${hue}-1`} />
              </linearGradient>
            ))}
          {arc !== null && <ArcGradient id={`${uid}-arc`} />}
          {(sheen || volume) && (
            <clipPath id={`${uid}-shape`}>
              <path d={geometry.outer} />
            </clipPath>
          )}
          {volume && <VolumeDefs uid={uid} size={size} />}
          {sheen && (
            <>
              <linearGradient id={`${uid}-sheen`} x1="0" y1="0" x2="1" y2="0">
                <stop offset="0" className="ba-sheen-0" />
                <stop offset="0.5" className="ba-sheen-1" />
                <stop offset="1" className="ba-sheen-0" />
              </linearGradient>
            </>
          )}
        </defs>

        {/* The glass itself: body, core, bevel and the tier's cut. */}
        <g className="ba-glass">
          <path d={geometry.outer} fill={ref('body')} />
          <path d={geometry.face ?? geometry.outer} fill={ref('core')} />
          {geometry.face && <path className="ba-bevel" d={`${geometry.outer} ${geometry.face}`} fillRule="evenodd" fill={ref('bevel')} />}
          {faceted &&
            geometry.facets.map((facet, index) => (
              <path
                key={index}
                d={facet}
                className={material === 'spectrum' ? 'ba-facet-hue' : index === geometry.exit ? 'ba-facet-band' : index % 2 === 0 ? 'ba-facet-light' : 'ba-facet-shade'}
                fill={material === 'spectrum' ? ref(SPECTRUM[index % SPECTRUM.length] ?? 'violet') : index === geometry.exit ? ref('band') : undefined}
              />
            ))}
          {faceted && geometry.table && <path className="ba-table" d={geometry.table} fill="none" strokeWidth={size >= 64 ? 0.75 : 0.5} />}
          <path className="ba-rim" d={geometry.outer} fill="none" stroke={geometry.face ? ref('rim') : undefined} strokeWidth={detail.rim} />
        </g>

        {volume && <VolumeInside geometry={geometry} size={size} uid={uid} />}

        {/* The light through it: the caustic, the specular highlight, the fringe. */}
        {detail.caustic && <path className="ba-caustic" d={geometry.caustic.d} fill="none" stroke={ref('caustic')} strokeWidth={size >= 128 ? 2.5 : 1.5} strokeLinecap="round" />}
        {detail.highlight > 0 && (
          // From 64 the reflection breaks once, as a reflection on a bevel does.
          <path className="ba-highlight" d={geometry.highlight.d} fill="none" stroke={detail.depth ? ref('highlight') : undefined} strokeWidth={detail.highlight} strokeLinecap="round" {...(detail.depth ? { pathLength: 100, strokeDasharray: '64 9 27 100' } : {})} />
        )}
        {detail.fringe > 0 && (
          <g className="ba-fringe">
            <path d={geometry.fringe.d} fill="none" stroke={ref('fringe')} strokeWidth={detail.fringe} strokeLinecap="round" />
            {geometry.split && <path d={geometry.split.d} fill="none" stroke={ref('split')} strokeWidth={detail.fringe * 0.8} strokeLinecap="round" />}
          </g>
        )}

        {volume && <VolumeGlints geometry={geometry} size={size} detail={detail} uid={uid} />}

        {/* The glyph, cut into the glass: the cut's lit lower edge, its shaded upper edge, then the cut. */}
        {volume && (
          // From 128 the cut has depth: a soft shadow inside it, where the glass is thinner. (The glyph is an icon, so it never takes a light colour: design rules B4.)
          <g className="ba-volume ba-v-cut" filter={ref('soft')}>
            <Glyph className="ba-v-sunk" x={glyphAt.x + engrave * 0.8} y={glyphAt.y + engrave * 1.6} {...glyphProps} />
          </g>
        )}
        {detail.engraved >= 1 && <Glyph className="ba-glyph-lit" x={glyphAt.x + engrave * 0.6} y={glyphAt.y + engrave} {...glyphProps} />}
        {detail.engraved >= 2 && <Glyph className="ba-glyph-shade" x={glyphAt.x - engrave * 0.4} y={glyphAt.y - engrave * 0.6} {...glyphProps} />}
        <Glyph className="ba-glyph" x={glyphAt.x} y={glyphAt.y} {...glyphProps} />

        {arc !== null && <Arc d={geometry.outer} share={arc} width={Math.max(detail.arc - 1, 1)} stroke={ref('arc')} />}
        {sheen && (
          <g clipPath={ref('shape')}>
            <g transform={`skewX(-18) translate(${String(size * -0.1)} 0)`}>
              <rect className="ba-sheen" x={-size * 0.4} y="0" width={size * 0.4} height={size} fill={ref('sheen')} />
            </g>
          </g>
        )}
      </svg>
    </>
  )
}

/** A filter's region: the badge's own box, in its pixels, so nothing it draws reaches past it. */
function region(size: BadgeSize) {
  return { filterUnits: 'userSpaceOnUse' as const, x: 0, y: 0, width: size, height: size, colorInterpolationFilters: 'sRGB' as const }
}

/**
 * A band of the painted shape just inside its edge, `spread` pixels deep: the shape made solid
 * (its paint is translucent, and its own alpha would leave the whole face painted), blurred, and
 * taken out of the paint, which is left only where the blurred copy thins, along the edge.
 */
function EdgeBand({ id, size, spread }: { id: string; size: BadgeSize; spread: number }) {
  return (
    <filter id={id} {...region(size)}>
      <feComponentTransfer in="SourceAlpha" result="solid">
        <feFuncA type="linear" slope={64} intercept={0} />
      </feComponentTransfer>
      <feGaussianBlur in="solid" stdDeviation={spread} result="inset" />
      <feComposite in="SourceGraphic" in2="inset" operator="out" />
    </filter>
  )
}

/**
 * The volume's paints and filters (the large sizes only). Widely supported primitives alone, the
 * same in Chromium, Firefox and Safari: feGaussianBlur, feComponentTransfer (a linear alpha),
 * feComposite (out) and feMerge, each over the badge's own box, in sRGB. No lighting filter (its
 * relief follows the screen's pixel density, and Safari's differs), and no feTurbulence, feImage
 * or feDisplacementMap.
 */
function VolumeDefs({ uid, size }: { uid: string; size: BadgeSize }) {
  return (
    <>
      {/* Light deep in the glass, spread as it is through thick glass. */}
      <filter id={`${uid}-deep`} {...region(size)}>
        <feGaussianBlur stdDeviation={size * 0.06} />
      </filter>
      {/* The walls' thickness: a band of their light just inside the edge. */}
      <EdgeBand id={`${uid}-wall`} size={size} spread={size * 0.03} />
      {/* The wall's lip: the same, narrow, a sharp line of light refracted just inside the edge (the Fresnel edge, as along the fish's outline). */}
      <EdgeBand id={`${uid}-lip`} size={size} spread={size * 0.007} />
      {/* A glint with its own bloom: a blurred copy under the sharp one. */}
      <filter id={`${uid}-glint`} {...region(size)}>
        <feGaussianBlur in="SourceGraphic" stdDeviation={size * 0.02} result="bloom" />
        <feMerge>
          <feMergeNode in="bloom" />
          <feMergeNode in="bloom" />
          <feMergeNode in="SourceGraphic" />
        </feMerge>
      </filter>
      {/* A touch of softness: the shadow inside the glyph's cut, the reflection's edge. */}
      <filter id={`${uid}-soft`} {...region(size)}>
        <feGaussianBlur stdDeviation={size * 0.007} />
      </filter>
      <radialGradient id={`${uid}-vcore`}>
        <stop offset="0" className="ba-v-core-0" />
        <stop offset="0.55" className="ba-v-core-1" />
        <stop offset="1" className="ba-v-core-2" />
      </radialGradient>
      <radialGradient id={`${uid}-vexit`}>
        <stop offset="0" className="ba-v-exit-0" />
        <stop offset="0.45" className="ba-v-exit-1" />
        <stop offset="1" className="ba-v-exit-2" />
      </radialGradient>
      {/* The walls' light, by where each part faces: lit toward the light, clear on the sides, cyan then pink where the light leaves. */}
      <linearGradient id={`${uid}-vwall`} x1="0.1" y1="0" x2="0.9" y2="1">
        <stop offset="0" className="ba-v-wall-0" />
        <stop offset="0.3" className="ba-v-wall-1" />
        <stop offset="0.6" className="ba-v-wall-2" />
        <stop offset="0.78" className="ba-v-wall-3" />
        <stop offset="1" className="ba-v-wall-4" />
      </linearGradient>
      <linearGradient id={`${uid}-vroom`} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" className="ba-v-room-0" />
        <stop offset="1" className="ba-v-room-1" />
      </linearGradient>
    </>
  )
}

/**
 * Inside the glass, under its glints: the light gathered deep in it (a violet core low down, and a
 * tight gathering of light at the wall it leaves by), the thickness of its walls as two sharp
 * edges (the outer lip and the inner face's line), each lit by where it faces, and a reflection of
 * the room across its upper face. All clipped to the glass; the body between stays clear.
 */
function VolumeInside({ geometry, size, uid }: { geometry: Geometry; size: BadgeSize; uid: string }) {
  const { box, exit } = geometry.volume
  const ref = (name: string) => `url(#${uid}-${name})`
  const room = { x: box.x + box.width * 0.38, y: box.y + box.height * 0.2 }
  return (
    <g className="ba-volume ba-v-inside" clipPath={ref('shape')}>
      <g className="ba-v-light" filter={ref('deep')}>
        <ellipse className="ba-v-core" cx={box.x + box.width * 0.54} cy={box.y + box.height * 0.84} rx={box.width * 0.3} ry={box.height * 0.16} fill={ref('vcore')} />
        <ellipse className="ba-v-exit" cx={exit[0]} cy={exit[1]} rx={size * 0.11} ry={size * 0.11} fill={ref('vexit')} />
      </g>
      <path className="ba-v-wall" d={geometry.outer} fill={ref('vwall')} filter={ref('wall')} />
      <path className="ba-v-lip" d={geometry.outer} fill={ref('vwall')} filter={ref('lip')} />
      {geometry.face && <path className="ba-v-face" d={geometry.face} fill="none" stroke={ref('vwall')} strokeWidth={size * 0.009} />}
      <ellipse className="ba-v-room" cx={room.x} cy={room.y} rx={box.width * 0.3} ry={box.height * 0.05} transform={`rotate(-24 ${String(room.x)} ${String(room.y)})`} fill={ref('vroom')} filter={ref('soft')} />
    </g>
  )
}

/**
 * Over the glass: the highlight with its glow, the fringe's dispersion kept tight to its edge, and
 * the hot spot, a sharp point of light with a small bloom. Clipped to the glass, so no light leaves
 * it (design rules B4: the cast under it is the only light outside).
 */
function VolumeGlints({ geometry, size, detail, uid }: { geometry: Geometry; size: BadgeSize; detail: (typeof DETAIL)[BadgeSize]; uid: string }) {
  const ref = (name: string) => `url(#${uid}-${name})`
  const [hx, hy] = geometry.volume.hotspot
  return (
    <g className="ba-volume ba-v-glints" clipPath={ref('shape')}>
      <path className="ba-v-rimlight" d={geometry.highlight.d} fill="none" stroke={ref('highlight')} strokeWidth={detail.highlight * 1.8} strokeLinecap="round" filter={ref('soft')} />
      <path className="ba-v-spread" d={geometry.fringe.d} fill="none" stroke={ref('fringe')} strokeWidth={detail.fringe * 1.6} strokeLinecap="round" filter={ref('soft')} />
      <g className="ba-v-hotspot" filter={ref('glint')}>
        <ellipse className="ba-v-spot" cx={hx} cy={hy} rx={size * 0.018} ry={size * 0.007} transform={`rotate(-55 ${String(hx)} ${String(hy)})`} />
      </g>
    </g>
  )
}

/** Locked or in progress: no glass and no light. A calm silhouette, its outline at 3:1 or more; a hidden achievement shows no glyph. */
function UnlitGlass({ spec, hidden, size, arc, uid }: { spec: BadgeSpec; hidden: boolean; size: BadgeSize; arc: number | null; uid: string }) {
  const detail = DETAIL[size]
  const geometry = geometryOf(spec.group, size)
  const Glyph = spec.glyph
  const glyphAt = { x: geometry.glyph.x - geometry.glyph.size / 2, y: geometry.glyph.y - geometry.glyph.size / 2 }
  return (
    <svg className="badge-svg" width={size} height={size} viewBox={`0 0 ${String(size)} ${String(size)}`} focusable="false">
      {arc !== null && (
        <defs>
          <ArcGradient id={`${uid}-arc`} />
        </defs>
      )}
      <path className="ba-locked" d={geometry.outer} strokeWidth={detail.rim} />
      {geometry.face && size >= 64 && <path className="ba-locked-face" d={geometry.face} fill="none" strokeWidth={0.75} />}
      {hidden ? (
        // A hidden achievement: one small facet where its glyph will be, so the shape reads as waiting, never as missing art.
        <path className="ba-veil" d={facetPath(geometry.glyph.x, geometry.glyph.y, Math.max(3, size * 0.07))} />
      ) : (
        <Glyph className="ba-glyph-locked" x={glyphAt.x} y={glyphAt.y} width={geometry.glyph.size} height={geometry.glyph.size} weight={detail.weight} />
      )}
      {arc !== null && <Arc d={geometry.outer} share={arc} width={detail.arc} stroke={`url(#${uid}-arc)`} />}
    </svg>
  )
}

/** A small upright rhombus centred on (x, y), `width` across. */
function facetPath(x: number, y: number, width: number): string {
  const height = width * 1.35
  return `M${String(x)} ${String(y - height / 2)} L${String(x + width / 2)} ${String(y)} L${String(x)} ${String(y + height / 2)} L${String(x - width / 2)} ${String(y)} Z`
}

function ArcGradient({ id }: { id: string }) {
  return (
    <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" className="ba-arc-0" />
      <stop offset="1" className="ba-arc-1" />
    </linearGradient>
  )
}

/** Light along the edge from twelve o'clock, clockwise, for the share done. */
function Arc({ d, share, width, stroke }: { d: string; share: number; width: number; stroke: string }) {
  if (share <= 0) return null
  return <path className="ba-arc" d={d} fill="none" stroke={stroke} strokeWidth={width} strokeLinecap="round" pathLength={100} strokeDasharray={`${String(share * 100)} 100`} />
}

/** The tier count under the art, in its own strip: one short segment per tier, the tiers reached lit. Quiet marks, never jewels. */
function Facets({ size, height, count, lit, earned }: { size: number; height: number; count: number; lit: number; earned: boolean }) {
  const wide = Math.round(size * 0.1)
  const tall = Math.max(2, Math.round(height * 0.3))
  const gap = Math.max(2, Math.round(size * 0.035))
  const row = count * wide + (count - 1) * gap
  return (
    <svg className="badge-facets" width={size} height={height} viewBox={`0 0 ${String(size)} ${String(height)}`} focusable="false">
      {Array.from({ length: count }, (_, index) => (
        <rect
          key={index}
          className={earned && index < lit ? 'ba-facet-lit' : 'ba-facet'}
          x={size / 2 - row / 2 + index * (wide + gap)}
          y={(height - tall) / 2}
          width={wide}
          height={tall}
          rx={tall / 2}
        />
      ))}
    </svg>
  )
}
