/** A point on a path, with the direction of travel there in degrees (0 points right, 90 down). */
export type PathPoint = { x: number; y: number; angle: number }

type Point = readonly [x: number, y: number]

/**
 * `count` points evenly spaced along a polyline, from `start` to `end` of the
 * way along (0 to 1), each with the heading of the segment it falls on. Pure,
 * so the geometry can be tested without a browser.
 */
export function samplePolyline(line: readonly Point[], count: number, start = 0, end = 1): PathPoint[] {
  if (line.length < 2 || count < 1) return []
  const lengths = line.slice(1).map((point, index) => {
    const previous = line[index] ?? point
    return Math.hypot(point[0] - previous[0], point[1] - previous[1])
  })
  const total = lengths.reduce((sum, length) => sum + length, 0)
  return Array.from({ length: count }, (_, index) => {
    let distance = total * (start + ((end - start) * index) / Math.max(count - 1, 1))
    let segment = 0
    while (segment < lengths.length - 1 && distance > (lengths[segment] ?? 0)) {
      distance -= lengths[segment] ?? 0
      segment += 1
    }
    const from = line[segment] ?? line[0] ?? [0, 0]
    const to = line[segment + 1] ?? from
    const length = lengths[segment] ?? 0
    const t = length === 0 ? 0 : Math.min(distance / length, 1)
    return {
      x: from[0] + (to[0] - from[0]) * t,
      y: from[1] + (to[1] - from[1]) * t,
      angle: (Math.atan2(to[1] - from[1], to[0] - from[0]) * 180) / Math.PI,
    }
  })
}

/**
 * Keyframes that carry an element along `points` (in pixels of its positioned
 * parent), turned to face the way it travels, fading in over the first and
 * out over the last `fade` share of the trip. Transform and opacity only, so
 * the browser runs it on the compositor.
 */
export function travelKeyframes(points: readonly PathPoint[], fade = 0.15): Keyframe[] {
  const last = Math.max(points.length - 1, 1)
  return points.map((point, index) => {
    const offset = index / last
    return {
      offset,
      transform: `translate(${point.x.toFixed(1)}px, ${point.y.toFixed(1)}px) translate(-50%, -50%) rotate(${point.angle.toFixed(1)}deg)`,
      opacity: Math.min(1, offset / fade, (1 - offset) / fade),
    }
  })
}
