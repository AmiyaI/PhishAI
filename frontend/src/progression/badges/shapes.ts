// The badge art's geometry (BadgeArt.tsx): one outline per group, drawn in the pixels of the
// size it is shown at, so every size is designed rather than scaled. Pure and tested.
import type { BadgeGroup } from './catalogue.ts'

export type Point = readonly [x: number, y: number]

/** The sizes the art is designed for, in CSS pixels. */
export const BADGE_SIZES = [24, 40, 64, 128] as const
export type BadgeSize = (typeof BADGE_SIZES)[number]

/**
 * How much each size draws. The smallest is a silhouette and its glyph; detail arrives as the
 * size can carry it (the approved proposal, section 5, Sizes): 40 keeps the body, the highlight
 * and the fringe; 64 and 128 carry the full glass.
 */
export type Detail = {
  /** Empty space round the outline, in pixels: room for the rim light and, at the larger sizes, the cast light. */
  readonly margin: number
  /** The inner face's size as a share of the outline: the band between them is the bevel. 1 draws no bevel. */
  readonly face: number
  /** The corner radius as a share of the size. */
  readonly corner: number
  /** The rim's width, in pixels. */
  readonly rim: number
  /** The glyph's box as a share of the size, before each group's own optical correction. */
  readonly glyph: number
  /** The glyph's weight: bold where a fine line would blur. */
  readonly weight: 'bold' | 'regular'
  /** The glyph is cut into the glass: a lit lower edge (from 40) and a shaded upper one (from 64). */
  readonly engraved: 0 | 1 | 2
  /** The soft light the glass casts on the surface under it. */
  readonly cast: boolean
  /** The specular highlight along the bevel facing the light, and its width in pixels (0: none). */
  readonly highlight: number
  /** The dispersion fringe on the edge the light leaves by, and its width in pixels (0: none). Split in two lines from 64. */
  readonly fringe: number
  /** The caustic: light gathered along the inside of the far lower wall, brightest toward the exit side. */
  readonly caustic: boolean
  /** The glass's depth: a highlight that tapers and breaks, as on a real bevel. */
  readonly depth: boolean
  /** The small facets under the art that count the tiers, and the height of their strip in pixels (0: none at this size). */
  readonly facets: number
  /** The progress arc's width, in pixels. */
  readonly arc: number
  /**
   * The glass's volume (BadgeArt's Volume): light blurred inside the glass, the thickness of its
   * walls, a hot spot, a reflection of the room and the glyph sunk into it. It takes SVG filters,
   * so only the large sizes draw it; the sizes shown many at once stay filter free.
   */
  readonly volume: boolean
}

export const DETAIL: Readonly<Record<BadgeSize, Detail>> = {
  24: { margin: 0.5, face: 1, corner: 0.07, rim: 1, glyph: 0.62, weight: 'bold', engraved: 0, cast: false, highlight: 0.75, fringe: 0, caustic: false, depth: false, facets: 0, arc: 2, volume: false },
  40: { margin: 1, face: 0.8, corner: 0.08, rim: 1, glyph: 0.48, weight: 'bold', engraved: 1, cast: false, highlight: 1.2, fringe: 1.5, caustic: false, depth: false, facets: 8, arc: 2.5, volume: false },
  64: { margin: 3, face: 0.8, corner: 0.08, rim: 1, glyph: 0.42, weight: 'bold', engraved: 2, cast: true, highlight: 1.25, fringe: 1.5, caustic: true, depth: true, facets: 8, arc: 2.5, volume: false },
  128: { margin: 8, face: 0.82, corner: 0.07, rim: 1, glyph: 0.4, weight: 'regular', engraved: 2, cast: true, highlight: 1.75, fringe: 2.25, caustic: true, depth: true, facets: 12, arc: 3, volume: true },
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
  // An equilateral triangle the full width of the box, set low so it sits where the eye expects it (it holds less than the other shapes, so it takes all the room it can).
  skill: { kind: 'polygon', points: [[0.5, 0.045], [1, 0.91], [0, 0.91]] },
  mastery: { kind: 'polygon', points: hexagon(0.5) },
  consistency: { kind: 'circle', radius: 0.47 },
  discovery: { kind: 'polygon', points: [[0.5, 0.01], [0.96, 0.5], [0.5, 0.99], [0.04, 0.5]] },
}

/** The glyph's box relative to the size's own (Detail.glyph): each outline holds a different square. */
export const GLYPH_SCALE: Readonly<Record<BadgeGroup, number>> = { skill: 0.82, mastery: 1, consistency: 1, discovery: 0.86 }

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

/** The table (the small flat top of a faceted face) as a share of the face: the facets of the higher tiers are broad planes from it to the face's edge. */
const TABLE = 0.2

/** How far inside the outline the light runs along its edges, in pixels: just inside the rim. */
const RUN_INSET: Readonly<Record<BadgeSize, number>> = { 24: 1.6, 40: 2, 64: 2.5, 128: 4 }

/** The fringe's second line, its pink, this much further inside than its cyan: the light split in two. */
const SPLIT: Readonly<Record<BadgeSize, number>> = { 24: 0, 40: 0, 64: 2, 128: 3.5 }

/**
 * Where the light meets each outline, as positions along it: for a polygon, k is its k-th corner
 * clockwise from the top and k + 0.5 the middle of the edge after it; for the ring, turns clockwise
 * from twelve o'clock. One light, from the upper left: the specular highlight runs along the bevel
 * facing it, and the light leaves by the far side, where it splits into the fringe, cyan at the top
 * turning pink toward the bottom (the prism's own motif: light in on the left, the spectrum out on
 * the right, as along the glass fish's back and tail).
 */
export const LIGHT_RUNS: Readonly<Record<BadgeGroup, { readonly highlight: readonly [number, number]; readonly fringe: readonly [number, number]; readonly caustic: readonly [number, number] }>> = {
  // Corners: top, lower right, lower left. The highlight climbs the left side to the apex; the fringe runs down the right side and round its corner; the caustic lies along the inside of the base.
  skill: { highlight: [2.25, 2.97], fringe: [0.1, 1.2], caustic: [1.12, 1.7] },
  // Corners: top, upper right, lower right, bottom, lower left, upper left.
  mastery: { highlight: [4.3, 5.82], fringe: [0.45, 2.7], caustic: [2.3, 3.45] },
  // Corners: top, right, bottom, left.
  discovery: { highlight: [3.1, 3.9], fringe: [0.3, 1.88], caustic: [1.45, 2.3] },
  // Turns from twelve o'clock.
  consistency: { highlight: [0.67, 0.95], fringe: [0.06, 0.45], caustic: [0.36, 0.6] },
}

function distanceToLine(point: Point, from: Point, to: Point): number {
  const length = Math.hypot(to[0] - from[0], to[1] - from[1])
  if (length === 0) return Math.hypot(point[0] - from[0], point[1] - from[1])
  return Math.abs((to[0] - from[0]) * (from[1] - point[1]) - (from[0] - point[0]) * (to[1] - from[1])) / length
}

/** The point at `position` along a polygon's edges (LIGHT_RUNS: k is its k-th corner, k + 0.5 the middle of the edge after it). */
export function pointAt(points: readonly Point[], position: number): Point {
  const count = points.length
  const index = Math.floor(position)
  const from = points[((index % count) + count) % count] ?? [0, 0]
  const to = points[(((index + 1) % count) + count) % count] ?? from
  return lerp(from, to, position - index)
}

/** A run of light along a polygon's edges from position `start` to `end` (LIGHT_RUNS), its corners rounded by `radius`. */
export function runAlong(points: readonly Point[], start: number, end: number, radius: number): { d: string; from: Point; to: Point } {
  const at = (position: number): Point => pointAt(points, position)
  const from = at(start)
  const to = at(end)
  let d = `M${pt(from)}`
  for (let corner = Math.floor(start) + 1; corner < end; corner++) {
    const vertex = at(corner)
    const before = at(corner - 1)
    const after = at(corner + 1)
    const toward = (target: Point) => {
      const length = Math.hypot(target[0] - vertex[0], target[1] - vertex[1])
      return lerp(vertex, target, length === 0 ? 0 : Math.min(radius, length / 2) / length)
    }
    d += ` L${pt(toward(before))} Q${pt(vertex)} ${pt(toward(after))}`
  }
  d += ` L${pt(to)}`
  return { d, from, to }
}

/** A run of light along a circle, from `start` to `end` turns clockwise from twelve o'clock. */
export function arcAlong(cx: number, cy: number, radius: number, start: number, end: number): { d: string; from: Point; to: Point } {
  const at = (turn: number): Point => [cx + radius * Math.sin(turn * 2 * Math.PI), cy - radius * Math.cos(turn * 2 * Math.PI)]
  const from = at(start)
  const to = at(end)
  return { d: `M${pt(from)} A${String(fixed(radius))} ${String(fixed(radius))} 0 ${end - start > 0.5 ? 1 : 0} 1 ${pt(to)}`, from, to }
}

/** A stroke of light: its path, and where it starts and ends, so its gradient can run along it. */
export type Run = { readonly d: string; readonly from: Point; readonly to: Point }

export type Geometry = {
  /** The outline, in pixels of the size. */
  readonly outer: string
  /** The inner face (the outline drawn smaller about its centre), or null where the size draws no bevel. */
  readonly face: string | null
  /** The specular highlight along the bevel facing the light. */
  readonly highlight: Run
  /** The fringe along the edge the light leaves by, and its second, inner line (the split), where the size has room for it. */
  readonly fringe: Run
  readonly split: Run | null
  /** The facets of the higher tiers, between the table and the face's edge, clockwise from the top; the one the light leaves by is `exit`. Empty where the size draws no bevel. */
  readonly facets: readonly string[]
  readonly exit: number
  /** The table of a faceted face, or null where the size draws no bevel. */
  readonly table: string | null
  /** The caustic: a crescent of gathered light along the inside of the far lower wall, just within the face's edge. */
  readonly caustic: Run
  /** The glyph's centre and box, in pixels. */
  readonly glyph: { readonly x: number; readonly y: number; readonly size: number }
  /**
   * Where the volume's light sits (Detail.volume): the hot spot on the lit bevel, the point on the
   * far wall the light gathers toward on its way out, and the box the outline fills.
   */
  readonly volume: { readonly hotspot: Point; readonly exit: Point; readonly box: { readonly x: number; readonly y: number; readonly width: number; readonly height: number } }
}

/** How far along the highlight's run the hot spot sits, from its lower end: high on the lit bevel, below the top. */
const HOTSPOT = 0.68

/** The direction the light leaves by (lower right), for choosing the facet it lights. */
const EXIT: Point = [0.85, 0.53]

/** The outline, face, light and glyph box of one group at one size. */
export function geometryOf(group: BadgeGroup, size: BadgeSize): Geometry {
  const detail = DETAIL[size]
  const outline = OUTLINES[group]
  const runs = LIGHT_RUNS[group]
  const span = size - detail.margin * 2
  const place = (point: Point): Point => [detail.margin + point[0] * span, detail.margin + point[1] * span]
  const centre = place(centreOf(outline))
  const faceShare = Math.min(detail.face + FACE_BONUS[group], 1)
  const glyphSize = Math.round(size * detail.glyph * GLYPH_SCALE[group])
  const glyph = { x: centre[0], y: centre[1], size: glyphSize }
  const bevelled = detail.face < 1
  const pickExit = (middles: readonly Point[]) =>
    middles.reduce((best, middle, index) => {
      const score = (point: Point) => {
        const length = Math.hypot(point[0] - centre[0], point[1] - centre[1]) || 1
        return ((point[0] - centre[0]) * EXIT[0] + (point[1] - centre[1]) * EXIT[1]) / length
      }
      return score(middle) > score(middles[best] ?? centre) ? index : best
    }, 0)

  if (outline.kind === 'circle') {
    const radius = outline.radius * span
    const inset = RUN_INSET[size]
    const faceRadius = radius * faceShare
    const tableRadius = faceRadius * TABLE
    const wedges = 8
    const facets = bevelled
      ? Array.from({ length: wedges }, (_, index) => {
          const a0 = index / wedges
          const a1 = (index + 1) / wedges
          const on = (r: number, turn: number) => pt([centre[0] + r * Math.sin(turn * 2 * Math.PI), centre[1] - r * Math.cos(turn * 2 * Math.PI)])
          return `M${on(faceRadius, a0)} A${String(fixed(faceRadius))} ${String(fixed(faceRadius))} 0 0 1 ${on(faceRadius, a1)} L${on(tableRadius, a1)} A${String(fixed(tableRadius))} ${String(fixed(tableRadius))} 0 0 0 ${on(tableRadius, a0)} Z`
        })
      : []
    const middles = Array.from({ length: wedges }, (_, index): Point => {
      const turn = (index + 0.5) / wedges
      return [centre[0] + Math.sin(turn * 2 * Math.PI), centre[1] - Math.cos(turn * 2 * Math.PI)]
    })
    return {
      outer: circlePath(centre[0], centre[1], radius),
      face: bevelled ? circlePath(centre[0], centre[1], faceRadius) : null,
      highlight: arcAlong(centre[0], centre[1], radius - inset, runs.highlight[0], runs.highlight[1]),
      fringe: arcAlong(centre[0], centre[1], radius - inset, runs.fringe[0], runs.fringe[1]),
      split: SPLIT[size] > 0 ? arcAlong(centre[0], centre[1], radius - inset - SPLIT[size], (runs.fringe[0] + runs.fringe[1]) / 2, runs.fringe[1] - 0.01) : null,
      facets,
      exit: pickExit(middles),
      table: bevelled ? circlePath(centre[0], centre[1], tableRadius) : null,
      caustic: arcAlong(centre[0], centre[1], faceRadius * 0.93, runs.caustic[0], runs.caustic[1]),
      glyph,
      volume: {
        hotspot: arcAlong(centre[0], centre[1], radius - inset * 1.6, runs.highlight[0] + (runs.highlight[1] - runs.highlight[0]) * HOTSPOT, runs.highlight[1]).from,
        exit: arcAlong(centre[0], centre[1], faceRadius * 0.9, (runs.fringe[0] + runs.fringe[1]) / 2 + 0.06, runs.fringe[1]).from,
        box: { x: centre[0] - radius, y: centre[1] - radius, width: radius * 2, height: radius * 2 },
      },
    }
  }
  const points = outline.points.map(place)
  const corner = size * detail.corner
  const inradius = Math.min(...points.map((point, index) => distanceToLine(centre, point, points[(index + 1) % points.length] ?? point)))
  const scaled = (share: number) => points.map((point) => lerp(centre, point, share))
  const inset = (share: number) => roundedPolygon(scaled(share), corner * share)
  const runShare = 1 - RUN_INSET[size] / inradius
  const splitShare = 1 - (RUN_INSET[size] + SPLIT[size]) / inradius
  const faceCorners = scaled(faceShare * 0.985)
  const tableCorners = scaled(faceShare * TABLE)
  const facets = bevelled
    ? faceCorners.map((point, index) => {
        const next = (index + 1) % faceCorners.length
        const quad = [point, faceCorners[next] ?? point, tableCorners[next] ?? point, tableCorners[index] ?? point]
        return `M${quad.map(pt).join(' L')} Z`
      })
    : []
  const middles = points.map((point, index) => lerp(point, points[(index + 1) % points.length] ?? point, 0.5))
  return {
    outer: roundedPolygon(points, corner),
    face: bevelled ? inset(faceShare) : null,
    highlight: runAlong(scaled(runShare), runs.highlight[0], runs.highlight[1], corner * runShare),
    fringe: runAlong(scaled(runShare), runs.fringe[0], runs.fringe[1], corner * runShare),
    split: SPLIT[size] > 0 ? runAlong(scaled(splitShare), (runs.fringe[0] + runs.fringe[1]) / 2, runs.fringe[1] - 0.04, corner * splitShare) : null,
    facets,
    exit: pickExit(middles),
    table: bevelled ? inset(faceShare * TABLE) : null,
    caustic: runAlong(scaled(faceShare * 0.92), runs.caustic[0], runs.caustic[1], corner * faceShare),
    glyph,
    volume: {
      hotspot: pointAt(scaled(1 - (RUN_INSET[size] * 1.6) / inradius), runs.highlight[0] + (runs.highlight[1] - runs.highlight[0]) * HOTSPOT),
      exit: pointAt(scaled(faceShare * 0.9), (runs.fringe[0] + runs.fringe[1]) / 2 + 0.25),
      box: boxOf(points),
    },
  }
}

function boxOf(points: readonly Point[]): { x: number; y: number; width: number; height: number } {
  const xs = points.map((point) => point[0])
  const ys = points.map((point) => point[1])
  const x = Math.min(...xs)
  const y = Math.min(...ys)
  return { x, y, width: Math.max(...xs) - x, height: Math.max(...ys) - y }
}
