// The badge art's geometry (BadgeArt.tsx): one outline per group, drawn in the pixels of the
// size it is shown at, so every size is designed rather than scaled. Pure and tested.
import type { BadgeGroup } from './catalogue.ts'

export type Point = readonly [x: number, y: number]

/** The sizes the art is designed for, in CSS pixels. */
export const BADGE_SIZES = [24, 40, 64, 128] as const
export type BadgeSize = (typeof BADGE_SIZES)[number]

/**
 * How much each size draws. The smallest is a shape and its glyph; detail arrives as the
 * size can carry it (the approved proposal, section 5, Sizes).
 */
export type Detail = {
  /** Empty space round the outline, in pixels: room for the rim light and, at the larger sizes, the cast light. */
  readonly margin: number
  /** The inner face's size as a share of the outline: the band between them is the bevel. 1 draws no bevel. */
  readonly face: number
  /** The corner radius as a share of the size. */
  readonly corner: number
  /** The rim light's width, in pixels. */
  readonly rim: number
  /** The glyph's box as a share of the size, before each group's own optical correction. */
  readonly glyph: number
  readonly weight: 'bold' | 'regular' | 'light'
  /** A deep copy of the glyph under it, a pixel down: the line reads as cut into the glass. */
  readonly engraved: boolean
  /** The soft light the glass casts on the surface under it. */
  readonly cast: boolean
  /** The glass's upper gloss. */
  readonly gloss: boolean
  /** A hairline just inside the outline: the glass's thickness. */
  readonly lip: boolean
  /** The small facets under the art that count the tiers, and the height of their strip in pixels (0: none at this size). */
  readonly facets: number
  /** The progress arc's width, in pixels. */
  readonly arc: number
}

export const DETAIL: Readonly<Record<BadgeSize, Detail>> = {
  24: { margin: 1, face: 1, corner: 0.075, rim: 1, glyph: 0.58, weight: 'bold', engraved: false, cast: false, gloss: false, lip: false, facets: 0, arc: 2 },
  40: { margin: 1.5, face: 0.78, corner: 0.085, rim: 1, glyph: 0.48, weight: 'bold', engraved: false, cast: false, gloss: true, lip: false, facets: 8, arc: 2.5 },
  64: { margin: 3, face: 0.78, corner: 0.085, rim: 1.25, glyph: 0.42, weight: 'bold', engraved: true, cast: true, gloss: true, lip: true, facets: 8, arc: 2.5 },
  128: { margin: 8, face: 0.8, corner: 0.075, rim: 1.5, glyph: 0.4, weight: 'regular', engraved: true, cast: true, gloss: true, lip: true, facets: 12, arc: 3 },
}

/**
 * Each group's outline in a unit box, clockwise from the top, and where its glyph sits.
 * Skill is the prism's triangle, point up; mastery a hexagon, a cut gem; consistency a ring;
 * discovery a rhombus, a lens. The group reads from the silhouette alone, without colour.
 */
type Outline = { readonly kind: 'polygon'; readonly points: readonly Point[] } | { readonly kind: 'circle'; readonly radius: number }

const hexagon = (radius: number): Point[] =>
  Array.from({ length: 6 }, (_, index) => {
    const angle = (-90 + index * 60) * (Math.PI / 180)
    return [0.5 + radius * Math.cos(angle), 0.5 + radius * Math.sin(angle)]
  })

export const OUTLINES: Readonly<Record<BadgeGroup, Outline>> = {
  // An equilateral triangle as wide as the box allows, set low so it sits where the eye expects it.
  skill: { kind: 'polygon', points: [[0.5, 0.075], [0.97, 0.89], [0.03, 0.89]] },
  mastery: { kind: 'polygon', points: hexagon(0.5) },
  consistency: { kind: 'circle', radius: 0.47 },
  discovery: { kind: 'polygon', points: [[0.5, 0.01], [0.96, 0.5], [0.5, 0.99], [0.04, 0.5]] },
}

/** The glyph's box relative to the size's own (Detail.glyph): each outline holds a different square. */
export const GLYPH_SCALE: Readonly<Record<BadgeGroup, number>> = { skill: 0.74, mastery: 1, consistency: 1, discovery: 0.86 }

/** How much wider each group's face is than the size's own (Detail.face): the triangle's narrow interior needs room for its glyph. */
const FACE_BONUS: Readonly<Record<BadgeGroup, number>> = { skill: 0.06, mastery: 0, consistency: 0, discovery: 0.02 }

/** The centre a shape's bevel closes in on and its glyph sits on: the incentre, so the bevel is the same width all round. */
export function centreOf(outline: Outline): Point {
  if (outline.kind === 'circle') return [0.5, 0.5]
  const points = outline.points
  if (points.length === 3) {
    const [a, b, c] = points as readonly [Point, Point, Point]
    const side = (p: Point, q: Point) => Math.hypot(p[0] - q[0], p[1] - q[1])
    const la = side(b, c)
    const lb = side(a, c)
    const lc = side(a, b)
    const sum = la + lb + lc
    return [(la * a[0] + lb * b[0] + lc * c[0]) / sum, (la * a[1] + lb * b[1] + lc * c[1]) / sum]
  }
  const x = points.reduce((total, point) => total + point[0], 0) / points.length
  const y = points.reduce((total, point) => total + point[1], 0) / points.length
  return [x, y]
}

const fixed = (value: number) => Number(value.toFixed(2))
const lerp = (from: Point, to: Point, t: number): Point => [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t]
const pt = (point: Point) => `${String(fixed(point[0]))} ${String(fixed(point[1]))}`

/**
 * A closed path through `points` with each corner rounded by `radius`, starting and ending at
 * the first corner's apex, clockwise. Starting at the top keeps a progress arc (pathLength)
 * growing from twelve o'clock on every shape.
 */
export function roundedPolygon(points: readonly Point[], radius: number): string {
  const corners = points.map((vertex, index) => {
    const previous = points[(index - 1 + points.length) % points.length] ?? vertex
    const next = points[(index + 1) % points.length] ?? vertex
    const toward = (target: Point) => {
      const length = Math.hypot(target[0] - vertex[0], target[1] - vertex[1])
      return lerp(vertex, target, length === 0 ? 0 : Math.min(radius, length / 2) / length)
    }
    const into = toward(previous)
    const out = toward(next)
    // The corner's quadratic curve split at its middle: the apex, and a control point each side.
    const apex: Point = [0.25 * into[0] + 0.5 * vertex[0] + 0.25 * out[0], 0.25 * into[1] + 0.5 * vertex[1] + 0.25 * out[1]]
    return { into, out, apex, before: lerp(into, vertex, 0.5), after: lerp(vertex, out, 0.5) }
  })
  const [first, ...rest] = corners
  if (!first) return ''
  let path = `M${pt(first.apex)} Q${pt(first.after)} ${pt(first.out)}`
  for (const corner of rest) path += ` L${pt(corner.into)} Q${pt(corner.before)} ${pt(corner.apex)} Q${pt(corner.after)} ${pt(corner.out)}`
  path += ` L${pt(first.into)} Q${pt(first.before)} ${pt(first.apex)} Z`
  return path
}

/** A circle as a path from twelve o'clock, clockwise. */
export function circlePath(cx: number, cy: number, radius: number): string {
  return `M${pt([cx, cy - radius])} A${String(fixed(radius))} ${String(fixed(radius))} 0 1 1 ${pt([cx, cy + radius])} A${String(fixed(radius))} ${String(fixed(radius))} 0 1 1 ${pt([cx, cy - radius])} Z`
}

/** The inner cut's size as a share of the face. */
const CUT = 0.86

/** How far inside the outline the lip runs, in pixels. */
const LIP_INSET = 2.25

function distanceToLine(point: Point, from: Point, to: Point): number {
  const length = Math.hypot(to[0] - from[0], to[1] - from[1])
  if (length === 0) return Math.hypot(point[0] - from[0], point[1] - from[1])
  return Math.abs((to[0] - from[0]) * (from[1] - point[1]) - (from[0] - point[0]) * (to[1] - from[1])) / length
}

export type Geometry = {
  /** The outline, in pixels of the size. */
  readonly outer: string
  /** The inner face (the outline drawn smaller about its centre), or null where the size draws no bevel. */
  readonly face: string | null
  /** A second, inner cut on the face: the stepped bevel of the higher tiers. Null where the size draws no bevel. */
  readonly cut: string | null
  /** A hairline just inside the outline, where the glass's thickness catches the light; null where the size is too small for it. */
  readonly lip: string | null
  /** The glyph's centre and box, in pixels. */
  readonly glyph: { readonly x: number; readonly y: number; readonly size: number }
}

/** The outline, face and glyph box of one group at one size. */
export function geometryOf(group: BadgeGroup, size: BadgeSize): Geometry {
  const detail = DETAIL[size]
  const outline = OUTLINES[group]
  const span = size - detail.margin * 2
  const place = (point: Point): Point => [detail.margin + point[0] * span, detail.margin + point[1] * span]
  const centre = place(centreOf(outline))
  const faceShare = Math.min(detail.face + FACE_BONUS[group], 1)
  const glyphSize = Math.round(size * detail.glyph * GLYPH_SCALE[group])
  const glyph = { x: centre[0], y: centre[1], size: glyphSize }
  if (outline.kind === 'circle') {
    const radius = outline.radius * span
    return {
      outer: circlePath(centre[0], centre[1], radius),
      face: detail.face < 1 ? circlePath(centre[0], centre[1], radius * faceShare) : null,
      cut: detail.face < 1 ? circlePath(centre[0], centre[1], radius * faceShare * CUT) : null,
      lip: detail.lip ? circlePath(centre[0], centre[1], radius - LIP_INSET) : null,
      glyph,
    }
  }
  const points = outline.points.map(place)
  const corner = size * detail.corner
  // The lip sits the same few pixels inside every edge: scale by that share of the distance from the centre to the edges.
  const inradius = Math.min(...points.map((point, index) => distanceToLine(centre, point, points[(index + 1) % points.length] ?? point)))
  const inset = (share: number) => roundedPolygon(points.map((point) => lerp(centre, point, share)), corner * share)
  return {
    outer: roundedPolygon(points, corner),
    face: detail.face < 1 ? inset(faceShare) : null,
    cut: detail.face < 1 ? inset(faceShare * CUT) : null,
    lip: detail.lip ? inset(1 - LIP_INSET / inradius) : null,
    glyph,
  }
}
