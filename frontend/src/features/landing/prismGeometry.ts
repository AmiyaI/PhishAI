// The prism section's geometry and light, measured from the laid out page
// (PrismSection.tsx): where the beam and each ray run, and the Web Animations
// that carry light along them. Pure apart from reading element boxes.
import { samplePolyline, travelKeyframes, type PathPoint } from '../../motion/path.ts'
import type { ScriptedAnimation } from '../../motion/useScriptedMotion.ts'

type Point = readonly [x: number, y: number]

/**
 * Where light enters and leaves the glass fish (prismArt.ts), as shares of
 * its picture, measured on the render's own edges (scripts/process-art.py
 * crops it; the art README records how): in at the lower edge of the nose,
 * just below its tip, and out at the notch where the two tail lobes meet,
 * where the rays fan out. The entry sits low enough that the light's line
 * through the glass passes under the eye (PRISM_EYE). The same ports serve
 * both layouts: stacked, the light comes down beside the nose and turns into
 * it, and the rays leave the tail, run down clear of its lobes and back
 * under the fish to the labels.
 */
export const PRISM_PORTS = { entry: [0.066, 0.565], exit: [0.8795, 0.5092] } as const satisfies { entry: Point; exit: Point }

/** The fish's eye on the render: its centre, and how far its ring reaches up and down (shares of the picture's width and height). */
export const PRISM_EYE = { centre: [0.208, 0.476], reach: 0.05 } as const

/** The glass's leftmost point (the tip of the nose) and rightmost (the tail lobes' tips), as shares of the picture's width. */
export const PRISM_EXTENT = { left: 0.037, right: 0.962 } as const

/** The fish picture's aspect ratio (width over height), which its box keeps at every size. */
export const PRISM_ASPECT = 1212 / 923

const along = (from: Point, to: Point, t: number): Point => [from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t]

/** Stacked, how far apart the rays run, the radius of their turns, and how far the light's lane stays clear of the glass, in pixels. */
const LANE = 8
const TURN = 6
const CLEAR = 6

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
 * Stacked (phones and tablets), the light comes down from the message in a
 * lane just left of the nose and turns into the glass at the entry.
 */
export function stackedBeam(start: Point, laneX: number, entry: Point): Point[] {
  return roundCorners([[laneX, start[1]], [laneX, entry[1]], entry], TURN * 2)
}

/**
 * Stacked, the rays leave the tail notch together, run out between the lobes
 * and down past them side by side (from `rightX`), turn under the fish one
 * after another (from `turnTop`), run into a gutter left of the list and
 * down it, and each turns into its own label's mark. The ray for the last
 * label runs nearest the fish and turns first; the one for the first label
 * runs outermost, turns last and takes the lane nearest the list. So no two
 * rays ever cross.
 */
export function stackedRays(exit: Point, rightX: number, turnTop: number, marks: readonly Point[]): Point[][] {
  const count = marks.length
  return marks.map(([markX, markY], index) => {
    const order = count - 1 - index
    const drop = rightX + order * LANE
    const level = turnTop + order * LANE
    const lane = markX - 10 - index * LANE
    const corners: Point[] = [exit, [drop, exit[1]], [drop, level], [lane, level], [lane, markY], [markX, markY]]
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
 * comes down from the message beside the nose and into it, and the rays
 * leave the tail and run round to the labels, each ending at its own mark.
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
  const entry: Point = [g.left + g.width * PRISM_PORTS.entry[0], g.top + g.height * PRISM_PORTS.entry[1]]
  const exit: Point = [g.left + g.width * PRISM_PORTS.exit[0], g.top + g.height * PRISM_PORTS.exit[1]]
  const centres = marks.map((mark): Point => {
    const b = box(mark)
    return [b.left - 4, b.top + b.height / 2]
  })
  if (sideBySide) {
    const beamStart: Point = [m.left + m.width, m.top + m.height / 2]
    return { width: origin.width, height: origin.height, beam: [beamStart, entry], inner: [entry, exit], rays: centres.map((centre): Point[] => [exit, centre]) }
  }
  // Stacked: down beside the nose and into it; the rays out past the tail and back under the fish, in the gap above the list.
  const laneX = g.left + g.width * PRISM_EXTENT.left - CLEAR
  const beam = stackedBeam([laneX, m.top + m.height], laneX, entry)
  const rays = stackedRays(exit, g.left + g.width * PRISM_EXTENT.right + CLEAR, g.top + g.height + 12, centres)
  return { width: origin.width, height: origin.height, beam, inner: [entry, exit], rays }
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

