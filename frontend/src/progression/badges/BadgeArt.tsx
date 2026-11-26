import { useId } from 'react'
import '../../styles/badges.css'
import { badgeFor, tierOf, type BadgeSpec, type Tier } from './catalogue.ts'
import { DETAIL, geometryOf, type BadgeSize } from './shapes.ts'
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
 * Earned, it is a piece of the prism: a bevelled glass face with a violet core, a cool rim light
 * from above, a highlight on the upper edge and the refracted light leaving the lower one, its
 * glyph cut into the glass; at 64 and 128 it casts a soft light on the surface under it, at the
 * capped strengths (design rules B4: `badge-art` is a luminous root). Locked, it is an unlit
 * outline with its glyph muted, and a hidden achievement's outline shows no glyph at all. In
 * progress, an arc lights along the edge for the share done.
 *
 * Pure SVG with no filter, every gradient id unique to the instance, a fixed box (no layout
 * shift), and still: the round summary forms it (styles/moments.css). Decoration only: the name
 * and the state are always text beside it.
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
  return (
    <span
      aria-hidden
      className={`badge-art ${className}`}
      style={{ width: size, height: size + facetStrip }}
      data-group={spec?.group ?? 'unknown'}
      data-state={shown}
      data-tier={material}
      data-size={size}
      data-plain={spec?.plain ? '' : undefined}
    >
      {spec ? (
        <Glass spec={spec} state={shown} size={size} material={material} tier={tier} facetCount={facetCount} facetStrip={facetStrip} share={share} forming={forming} />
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
  state: BadgeState
  size: BadgeSize
  material: Tier
  tier: number
  facetCount: number
  facetStrip: number
  share: number | null
  forming: boolean
}

function Glass({ spec, state, size, material, tier, facetCount, facetStrip, share, forming }: GlassProps) {
  const uid = `ba${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  const detail = DETAIL[size]
  const ref = (name: string) => `url(#${uid}-${name})`
  const box = `0 0 ${String(size)} ${String(size)}`
  const geometry = geometryOf(spec.group, size)
  const Glyph = spec.glyph
  const glyphAt = { x: Math.round(geometry.glyph.x - geometry.glyph.size / 2), y: Math.round(geometry.glyph.y - geometry.glyph.size / 2) }
  const lit = state === 'earned'
  const showGlyph = lit || spec.hidden !== true
  const casts = lit && detail.cast && spec.plain !== true
  const arc = share === null ? null : state === 'progress' || lit ? share : null
  const sheen = lit && forming && size >= 64

  return (
    <>
      {casts && <span className="badge-cast" />}
      <svg className="badge-svg" width={size} height={size} viewBox={box} focusable="false">
        {lit ? (
          <>
            <defs>
              {/* One light, from the top left: the bevel facing it is bright, the one facing away falls to depth. */}
              <linearGradient id={`${uid}-bevel`} x1="0.15" y1="0" x2="0.75" y2="1">
                <stop offset="0" className="ba-bevel-0" />
                <stop offset="0.3" className="ba-bevel-1" />
                <stop offset="0.66" className="ba-bevel-2" />
                <stop offset="1" className="ba-bevel-3" />
              </linearGradient>
              {/* The core glows low in the glass, where the light gathers; the well behind the glyph stays deep, so the glyph holds. */}
              <radialGradient id={`${uid}-core`} cx="0.5" cy="0.96" r="0.92">
                <stop offset="0" className="ba-core-0" />
                <stop offset="0.42" className="ba-core-1" />
                <stop offset="1" className="ba-core-2" />
              </radialGradient>
              <linearGradient id={`${uid}-rim`} x1="0.2" y1="0" x2="0.8" y2="1">
                <stop offset="0" className="ba-rim-0" />
                <stop offset="0.5" className="ba-rim-1" />
                <stop offset="1" className="ba-rim-2" />
              </linearGradient>
              {detail.gloss && (
                <linearGradient id={`${uid}-gloss`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0" className="ba-gloss-0" />
                  <stop offset="0.52" className="ba-gloss-1" />
                </linearGradient>
              )}
              {geometry.lip && (
                <linearGradient id={`${uid}-lip`} x1="0" y1="0" x2="0.5" y2="1">
                  <stop offset="0" className="ba-lip-0" />
                  <stop offset="0.36" className="ba-lip-1" />
                </linearGradient>
              )}
              {geometry.face && (
                <linearGradient id={`${uid}-edge`} x1="0.1" y1="0" x2="0.9" y2="1">
                  <stop offset="0" className="ba-edge-0" />
                  <stop offset="0.34" className="ba-edge-1" />
                  <stop offset="0.66" className="ba-edge-2" />
                  <stop offset="1" className="ba-edge-3" />
                </linearGradient>
              )}
              {material === 'spectrum' && (
                <>
                  <linearGradient id={`${uid}-fringe`} x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0" className="ba-fringe-0" />
                    <stop offset="0.3" className="ba-fringe-1" />
                    <stop offset="0.6" className="ba-fringe-2" />
                    <stop offset="0.9" className="ba-fringe-3" />
                  </linearGradient>
                  <clipPath id={`${uid}-low`}>
                    <rect x="0" y={Math.round(size * 0.55)} width={size} height={size} />
                  </clipPath>
                </>
              )}
              {arc !== null && <ArcGradient id={`${uid}-arc`} />}
              {sheen && (
                <>
                  <clipPath id={`${uid}-shape`}>
                    <path d={geometry.outer} />
                  </clipPath>
                  <linearGradient id={`${uid}-sheen`} x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0" className="ba-sheen-0" />
                    <stop offset="0.5" className="ba-sheen-1" />
                    <stop offset="1" className="ba-sheen-0" />
                  </linearGradient>
                </>
              )}
            </defs>
            {/* The glass: the bevel round the face, the face with its violet core, the gloss on its upper half. */}
            <path d={geometry.outer} fill={ref(geometry.face ? 'bevel' : 'core')} />
            {geometry.face && <path d={geometry.face} fill={ref('core')} />}
            {detail.gloss && <path d={geometry.face ?? geometry.outer} fill={ref('gloss')} />}
            {/* The face's edge: a highlight where light enters at the top, the refracted light leaving at the bottom. */}
            {geometry.face && <path d={geometry.face} fill="none" stroke={ref('edge')} strokeWidth={size >= 64 ? 1 : 0.75} />}
            {/* Prism and Spectrum cut a second step into the face: the tier shows in the glass's structure, not by colour alone. */}
            {geometry.cut && material !== 'clear' && <path className="ba-cut" d={geometry.cut} fill="none" strokeWidth={size >= 64 ? 0.75 : 0.5} />}
            {geometry.lip && <path d={geometry.lip} fill="none" stroke={ref('lip')} strokeWidth={0.75} />}
            <path d={geometry.outer} fill="none" stroke={ref('rim')} strokeWidth={detail.rim} />
            {/* Spectrum: the light leaving the glass splits along the face's lower edge, inside the bevel, never as a coloured outline. */}
            {material === 'spectrum' && <path d={geometry.face ?? geometry.outer} fill="none" stroke={ref('fringe')} strokeWidth={size >= 64 ? 1.5 : 1} clipPath={ref('low')} />}
            {detail.engraved && <Glyph className="ba-glyph-depth" x={glyphAt.x} y={glyphAt.y + 1} width={geometry.glyph.size} height={geometry.glyph.size} weight={detail.weight} />}
            <Glyph className="ba-glyph" x={glyphAt.x} y={glyphAt.y} width={geometry.glyph.size} height={geometry.glyph.size} weight={detail.weight} />
            {arc !== null && <Arc d={geometry.outer} share={arc} width={Math.max(detail.arc - 1, 1)} stroke={ref('arc')} />}
            {sheen && (
              <g clipPath={ref('shape')}>
                <g transform={`skewX(-18) translate(${String(size * -0.1)} 0)`}>
                  <rect className="ba-sheen" x={-size * 0.4} y="0" width={size * 0.4} height={size} fill={ref('sheen')} />
                </g>
              </g>
            )}
          </>
        ) : (
          <>
            {arc !== null && (
              <defs>
                <ArcGradient id={`${uid}-arc`} />
              </defs>
            )}
            {/* Unlit glass: a calm smoked silhouette, its outline, the bevel and its upper edge only hinted. */}
            <path className="ba-locked" d={geometry.outer} strokeWidth={detail.rim} />
            {geometry.face && size >= 64 && <path className="ba-locked-face" d={geometry.face} fill="none" strokeWidth={0.75} />}
            {geometry.lip && <path className="ba-locked-lip" d={geometry.lip} fill="none" strokeWidth={0.75} />}
            {showGlyph ? (
              <Glyph className="ba-glyph-locked" x={glyphAt.x} y={glyphAt.y} width={geometry.glyph.size} height={geometry.glyph.size} weight={detail.weight} />
            ) : (
              // A hidden achievement: one small facet where its glyph will be, so the shape reads as waiting, never as missing art.
              <path className="ba-veil" d={facetPath(geometry.glyph.x, geometry.glyph.y, Math.max(3, size * 0.07))} />
            )}
            {arc !== null && <Arc d={geometry.outer} share={arc} width={detail.arc} stroke={ref('arc')} />}
          </>
        )}
      </svg>
      {facetStrip > 0 && <Facets size={size} height={facetStrip} count={facetCount} lit={Math.min(Math.max(Math.round(tier), 0), facetCount)} earned={lit} />}
    </>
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
