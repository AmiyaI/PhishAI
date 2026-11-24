// The prism section's geometry and light, measured from the laid out page
// (PrismSection.tsx): where the beam and each ray run, and the Web Animations
// that carry light along them. Pure apart from reading element boxes.
import { samplePolyline, travelKeyframes, type PathPoint } from '../../motion/path.ts'
import type { ScriptedAnimation } from '../../motion/useScriptedMotion.ts'

type Point = readonly [x: number, y: number]

/**
 * The drawn prism (PrismGlass.tsx), in the units of its viewBox: the front
 * face's corners, the far corners of the right side seen past it, the inner
 * edge of the bevel (the face inset by 16 units about its incentre) and the
 * centre of the violet core.
 */
export const PRISM_SHAPE = {
  width: 400,
  height: 360,
  apex: [200, 22],
  left: [34, 318],
  right: [366, 318],
  back: [
    [214, 16],
    [380, 311],
  ],
  inner: [
    [200, 54.8],
    [61.4, 302],
    [338.6, 302],
  ],
  core: [204, 236],
} as const satisfies {
  width: number
  height: number
  apex: Point
  left: Point
  right: Point
  back: readonly [Point, Point]
  inner: readonly [Point, Point, Point]
  core: Point
}

const share = ([x, y]: Point): Point => [x / PRISM_SHAPE.width, y / PRISM_SHAPE.height]
const along = (from: Point, to: Point, t: number): Point => [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t]

/**
 * Where light enters and leaves the prism, as shares of the drawing. Side by
 * side it crosses the glass: in through the middle of the left face, out
 * lower on the right one, bent toward the base as a real prism bends it.
 * Stacked it falls through it: in below the apex, out through the base.
 */
export const PRISM_PORTS = {
  across: { entry: share(along(PRISM_SHAPE.apex, PRISM_SHAPE.left, 0.5)), exit: share(along(PRISM_SHAPE.apex, PRISM_SHAPE.right, 0.62)) },
  down: { entry: share([PRISM_SHAPE.apex[0], 70]), exit: share([PRISM_SHAPE.apex[0], PRISM_SHAPE.left[1]]) },
} as const

/** Stacked, how far apart the rays run, and the radius of their turns, in pixels. */
const LANE = 8
const TURN = 6

/** A polyline with each inner corner replaced by a short arc of `radius`, so the path and the light that travels it turn smoothly. */
export function roundCorners(points: readonly Point[], radius: number): Point[] {
  const result: Point[] = []
  points.forEach((point, index) => {
    const previous = points[index - 1]
    const next = points[index + 1]
    if (!previous || !next) {
      result.push(point)
      return
    }
    const toward = (target: Point): Point => {
      const length = Math.hypot(target[0] - point[0], target[1] - point[1])
      const t = length === 0 ? 0 : Math.min(radius, length / 2) / length
      return along(point, target, t)
    }
    const start = toward(previous)
    const end = toward(next)
    for (let step = 0; step <= 4; step++) {
      const t = step / 4
      // A quadratic curve from start to end with the corner as its control point.
      const x = (1 - t) ** 2 * start[0] + 2 * (1 - t) * t * point[0] + t ** 2 * end[0]
      const y = (1 - t) ** 2 * start[1] + 2 * (1 - t) * t * point[1] + t ** 2 * end[1]
      result.push([x, y])
    }
  })
  return result
}

/**
 * Stacked (phones and tablets), the rays leave the base side by side, turn
 * into a gutter left of the list one after another and run down it, and each
 * turns into its own label's mark. The ray for the first label runs nearest
 * the list and turns off first, so no two rays ever cross.
 */
export function stackedRays(exit: Point, turnTop: number, marks: readonly Point[]): Point[][] {
  const count = marks.length
  return marks.map(([markX, markY], index) => {
    const drop = exit[0] - (index - (count - 1) / 2) * LANE
    const level = turnTop + (count - 1 - index) * LANE
    const lane = markX - 10 - index * LANE
    const corners: Point[] = [exit, [drop, level], [lane, level], [lane, markY], [markX, markY]]
    return roundCorners(
      corners.filter((point, position) => position === 0 || point[0] !== corners[position - 1]?.[0] || point[1] !== corners[position - 1]?.[1]),
      TURN,
    )
  })
}

/** Whether two measurements draw the same picture, to the half pixel. */
export function sameGeometry(a: PrismGeometry | null, b: PrismGeometry | null): boolean {
  if (a === b) return true
  if (!a || !b) return false
  const flat = (g: PrismGeometry) => [g.width, g.height, ...[g.beam, g.inner, ...g.rays].flat(2)]
  const left = flat(a)
  const right = flat(b)
  return left.length === right.length && left.every((value, index) => Math.abs(value - (right[index] ?? Number.NaN)) < 0.5)
}

/** One loop of the light: through the message, the prism and out to every flag. */
export const PRISM_CYCLE_MS = 5200

export type PrismGeometry = {
  width: number
  height: number
  /** From the message to the prism's entry face. */
  beam: readonly Point[]
  /** Through the glass, entry to exit. */
  inner: readonly Point[]
  /** From the exit face to each flag's mark, in flag order. */
  rays: readonly (readonly Point[])[]
}

/**
 * Measures the beam and rays from the laid out elements, in pixels of the
 * panel. Beside each other (from lg) the beam leaves the message's right edge
 * and each ray ends at its flag's mark; stacked (phones and tablets) the beam
 * drops from the message into the prism and the rays run down beside the
 * list, each ending at its own label's mark.
 */
export function measurePrism(panel: HTMLElement): PrismGeometry | null {
  const message = panel.querySelector('.prism-message')
  const glass = panel.querySelector('.prism-object')
  const list = panel.querySelector('.prism-flags')
  const marks = [...panel.querySelectorAll('.prism-flag-mark')]
  if (!message || !glass || !list || marks.length === 0) return null
  const origin = panel.getBoundingClientRect()
  const box = (element: Element) => {
    const rect = element.getBoundingClientRect()
    return { left: rect.left - origin.left, top: rect.top - origin.top, width: rect.width, height: rect.height }
  }
  const m = box(message)
  const g = box(glass)
  const l = box(list)
  const sideBySide = l.left > g.left + g.width / 2
  const ports = sideBySide ? PRISM_PORTS.across : PRISM_PORTS.down
  const entry: Point = [g.left + g.width * ports.entry[0], g.top + g.height * ports.entry[1]]
  const exit: Point = [g.left + g.width * ports.exit[0], g.top + g.height * ports.exit[1]]
  const beamStart: Point = sideBySide ? [m.left + m.width, m.top + m.height / 2] : [m.left + m.width / 2, m.top + m.height]
  const centres = marks.map((mark): Point => {
    const b = box(mark)
    return [b.left - 4, b.top + b.height / 2]
  })
  const rays = sideBySide
    ? centres.map((centre): Point[] => [exit, centre])
    : // Below the glass, in the gap above the list.
      stackedRays(exit, g.top + g.height + 12, centres)
  return { width: origin.width, height: origin.height, beam: [beamStart, entry], inner: [entry, exit], rays }
}

export const pathOf = (points: readonly Point[]) => points.map(([x, y], index) => `${index === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`).join(' ')

/** Keyframes that carry a packet along `points` during [start, end] of the loop, unseen the rest of it. */
export function windowedTravel(points: readonly PathPoint[], start: number, end: number): Keyframe[] {
  const frames = travelKeyframes(points).map((frame) => ({ ...frame, offset: start + (frame.offset ?? 0) * (end - start) }))
  const first = frames[0]
  const last = frames[frames.length - 1]
  if (!first || !last) return []
  return [...(start > 0 ? [{ ...first, offset: 0, opacity: 0 }] : []), ...frames, ...(end < 1 ? [{ ...last, offset: 1, opacity: 0 }] : [])]
}

/** Keyframes that light an element to full and back during [start, end] of the loop. */
export function windowedGlow(start: number, end: number): Keyframe[] {
  const peak = start + (end - start) * 0.3
  return [
    { offset: 0, opacity: 0 },
    { offset: start, opacity: 0 },
    { offset: peak, opacity: 1 },
    { offset: end, opacity: 0 },
    { offset: 1, opacity: 0 },
  ]
}

const timing: KeyframeEffectOptions = { duration: PRISM_CYCLE_MS, iterations: Number.POSITIVE_INFINITY }
const sample = (points: readonly Point[]) => samplePolyline(points, 16)

/** The order of the loop, as shares of it: the message's red flags light, the light runs into the prism, splits, and lands on each label. */
export function prismAnimations(panel: HTMLElement, geometry: PrismGeometry): ScriptedAnimation[] {
  const all = (selector: string) => [...panel.querySelectorAll(selector)]
  const animations: ScriptedAnimation[] = []
  all('.prism-evidence-glow').forEach((element, index) => {
    const flag = Number((element as HTMLElement).dataset['flag'] ?? index)
    animations.push({ element, keyframes: windowedGlow(0.02 + flag * 0.03, 0.2 + flag * 0.03), timing })
  })
  const beam = panel.querySelector('.prism-packet[data-path="beam"]')
  if (beam) animations.push({ element: beam, keyframes: windowedTravel(sample([...geometry.beam, ...geometry.inner.slice(1)]), 0.16, 0.42), timing })
  all('.prism-packet[data-path="ray"]').forEach((element, index) => {
    const ray = geometry.rays[index]
    if (ray) animations.push({ element, keyframes: windowedTravel(sample(ray), 0.42 + index * 0.03, 0.62 + index * 0.03), timing })
  })
  all('.prism-flag-glow').forEach((element, index) => {
    animations.push({ element, keyframes: windowedGlow(0.6 + index * 0.03, 0.86 + index * 0.03), timing })
  })
  return animations
}

