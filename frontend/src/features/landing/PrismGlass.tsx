import { useId } from 'react'
import { PRISM_SHAPE } from './prismGeometry.ts'

type Point = readonly [x: number, y: number]

const along = (from: Point, to: Point, t: number): Point => [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t]

const points = (...corners: readonly Point[]) => corners.map(([x, y]) => `${String(x)},${String(y)}`).join(' ')

/**
 * The glass prism, drawn rather than rendered, so its facets stay sharp at
 * any size and pixel density: a near equilateral front face with a thick
 * bevel (lit on the left, in shadow on the right, a faint iridescent fringe
 * along the base), its far edges seen through the glass, a violet core, a
 * cool rim light on the right and fine highlight lines along every edge. Its colours are theme tokens set in
 * sections.css (.prism-glass), so it reads as clear glass on the black panel and
 * as tinted glass on the light one. Decoration only.
 */
export function PrismGlass() {
  const id = useId()
  const ref = (name: string) => `url(#${id}${name})`
  const { width, height, apex, left, right, back, inner, core } = PRISM_SHAPE
  const [a, l, r] = inner
  const bevels = [
    { name: 'lit', from: along(apex, left, 0.5), to: along(a, l, 0.5) },
    { name: 'shade', from: along(apex, right, 0.5), to: along(a, r, 0.5) },
    { name: 'base', from: along(left, right, 0.5), to: along(l, r, 0.5) },
  ]
  return (
    <svg className="prism-glass block h-auto w-full" viewBox={`0 0 ${String(width)} ${String(height)}`} fill="none">
      <defs>
        <linearGradient id={`${id}face`} x1="0" y1={apex[1]} x2="0" y2={left[1]} gradientUnits="userSpaceOnUse">
          <stop offset="0" className="pg-face-top" />
          <stop offset="0.55" className="pg-face-mid" />
          <stop offset="1" className="pg-face-low" />
        </linearGradient>
        <radialGradient id={`${id}core`} cx={core[0]} cy={core[1]} r="132" gradientUnits="userSpaceOnUse">
          <stop offset="0" className="pg-core-in" />
          <stop offset="1" className="pg-core-out" />
        </radialGradient>
        {/* Each bevel is shaded across its width, from the outer edge in, the way a rounded edge catches light. */}
        {bevels.map((bevel) => (
          <linearGradient key={bevel.name} id={`${id}${bevel.name}`} x1={bevel.from[0]} y1={bevel.from[1]} x2={bevel.to[0]} y2={bevel.to[1]} gradientUnits="userSpaceOnUse">
            <stop offset="0" className={`pg-${bevel.name}-out`} />
            <stop offset="0.45" className={`pg-${bevel.name}-mid`} />
            <stop offset="1" className={`pg-${bevel.name}-in`} />
          </linearGradient>
        ))}
        <linearGradient id={`${id}fringe`} x1={left[0]} y1="0" x2={right[0]} y2="0" gradientUnits="userSpaceOnUse">
          <stop offset="0" className="pg-fringe-a" />
          <stop offset="0.3" className="pg-fringe-b" />
          <stop offset="0.5" className="pg-fringe-n" />
          <stop offset="0.72" className="pg-fringe-c" />
          <stop offset="1" className="pg-fringe-a" />
        </linearGradient>
        <linearGradient id={`${id}spec`} x1={apex[0]} y1={apex[1]} x2={left[0]} y2={left[1]} gradientUnits="userSpaceOnUse">
          <stop offset="0" className="pg-spec-top" />
          <stop offset="0.6" className="pg-spec-mid" />
          <stop offset="1" className="pg-spec-low" />
        </linearGradient>
        <clipPath id={`${id}clip`}>
          <polygon points={points(apex, left, right)} />
        </clipPath>
        <linearGradient id={`${id}sheen`} x1={left[0]} y1={apex[1]} x2={core[0]} y2={core[1]} gradientUnits="userSpaceOnUse">
          <stop offset="0" className="pg-sheen-on" />
          <stop offset="1" className="pg-sheen-off" />
        </linearGradient>
      </defs>

      {/* The front face: tinted glass with a violet core. */}
      <polygon className="pg-body" points={points(apex, left, right)} fill={ref('face')} />
      <polygon points={points(a, l, r)} fill={ref('core')} />

      {/* The far edges, seen through the glass. */}
      <g clipPath={ref('clip')}>
        <polygon className="pg-back" points={points(back[0], [left[0] + back[0][0] - apex[0], left[1] + back[0][1] - apex[1]], back[1])} />
        <polygon points={points(apex, left, along(left, right, 0.42), core)} fill={ref('sheen')} />
      </g>

      {/* The bevel: lit on the left, in shadow on the right, iridescent along the base. */}
      <polygon points={points(apex, left, l, a)} fill={ref('lit')} />
      <polygon points={points(apex, right, r, a)} fill={ref('shade')} />
      <polygon points={points(left, right, r, l)} fill={ref('base')} />
      <polygon className="pg-fringe" points={points(left, right, r, l)} fill={ref('fringe')} />

      {/* Fine lines on every facet edge. */}
      <polygon className="pg-edge-inner" points={points(a, l, r)} />
      <path className="pg-edge-miter" d={`M${points(apex)} L${points(a)} M${points(left)} L${points(l)} M${points(right)} L${points(r)}`} />
      <polygon className="pg-edge" points={points(apex, left, right)} />

      {/* A cool rim along the right edge, a long highlight down the left, and the glint at the apex. */}
      <line className="pg-rim" x1={apex[0] + 2} y1={apex[1] + 4} x2={right[0] - 3} y2={right[1] - 1} />
      <polygon points={points([apex[0] - 4, apex[1] + 10], [left[0] + 9, left[1] - 7], [left[0] + 14, left[1] - 7], [apex[0] - 2, apex[1] + 15])} fill={ref('spec')} />
      <circle className="pg-glint" cx={apex[0]} cy={apex[1] + 4} r="2" />
    </svg>
  )
}
