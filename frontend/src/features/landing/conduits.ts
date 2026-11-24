// Where the light pulses travel in the hero's conduit render
// (art/hero-conduits-*.avif, 1672x941). Each conduit's centre line was traced
// from the render in its own pixels, from its pink end to its blue end, the
// direction the messages flow. The pulses are placed as percentages of the
// picture's box, so they stay on the tubes at every size the box is drawn.

export const CONDUIT_RENDER = { width: 1672, height: 941 } as const

export type ConduitId = 'upper-left' | 'upper-right' | 'lower-right'

type Point = readonly [x: number, y: number]

const CENTRE_LINES: Record<ConduitId, readonly Point[]> = {
  // Enters at the top, swings out to the left edge and sweeps down into the stage.
  'upper-left': [
    [247, 0],
    [216, 69],
    [147, 140],
    [73, 209],
    [60, 289],
    [83, 360],
    [153, 429],
    [251, 500],
    [333, 571],
    [387, 640],
    [416, 720],
    [432, 800],
    [440, 941],
  ],
  // Enters on the right edge and curls up and out through the top.
  'upper-right': [
    [1672, 220],
    [1549, 207],
    [1451, 180],
    [1360, 129],
    [1293, 69],
    [1273, 0],
  ],
  // Rises from the bottom and leaves through the right edge.
  'lower-right': [
    [1240, 941],
    [1300, 820],
    [1360, 720],
    [1420, 640],
    [1480, 571],
    [1567, 520],
    [1672, 500],
  ],
}

/** How many glow points make up one travelling pulse. */
export const PULSE_POINTS = 12

export type PulsePoint = { left: number; top: number }

/**
 * `count` points evenly spaced along a conduit's centre line, inset from both
 * ends so a pulse never sits on the picture's edge, as percentages of the box.
 */
export function pulsePoints(id: ConduitId, count: number = PULSE_POINTS): PulsePoint[] {
  const line = CENTRE_LINES[id]
  const lengths = line.slice(1).map((point, index) => {
    const previous = line[index] ?? point
    return Math.hypot(point[0] - previous[0], point[1] - previous[1])
  })
  const total = lengths.reduce((sum, length) => sum + length, 0)
  return Array.from({ length: count }, (_, index) => {
    // From 6% to 94% of the way along.
    let distance = total * (0.06 + (0.88 * index) / Math.max(count - 1, 1))
    let segment = 0
    while (segment < lengths.length - 1 && distance > (lengths[segment] ?? 0)) {
      distance -= lengths[segment] ?? 0
      segment += 1
    }
    const from = line[segment] ?? line[0] ?? [0, 0]
    const to = line[segment + 1] ?? from
    const t = (lengths[segment] ?? 0) === 0 ? 0 : distance / (lengths[segment] ?? 1)
    const x = from[0] + (to[0] - from[0]) * t
    const y = from[1] + (to[1] - from[1]) * t
    return {
      left: Math.round((x / CONDUIT_RENDER.width) * 10000) / 100,
      top: Math.round((y / CONDUIT_RENDER.height) * 10000) / 100,
    }
  })
}

/**
 * One cycle of the ambient light, in milliseconds. Two pulses per cycle,
 * half a cycle apart, so a message arrives every 4.5 seconds (design rules
 * B7, ambient loops: 4 seconds or longer per cycle).
 */
export const PULSE_CYCLE_MS = 9000
/** Each glow point lights and fades over this long... */
export const PULSE_POINT_MS = 360
/** ...one after another, this far apart, so the light travels down the tube. */
export const PULSE_STAGGER_MS = 75

/** When, within the cycle, each point of a conduit's pulse lights. */
export function pulseDelays(slot: 0 | 1, count: number = PULSE_POINTS): number[] {
  const start = slot * (PULSE_CYCLE_MS / 2)
  return Array.from({ length: count }, (_, index) => start + index * PULSE_STAGGER_MS)
}

/** The moment a pulse reaches the end of its conduit, which the fish's rim flash follows. */
export function pulseArrival(slot: 0 | 1, count: number = PULSE_POINTS): number {
  return slot * (PULSE_CYCLE_MS / 2) + (count - 1) * PULSE_STAGGER_MS + PULSE_POINT_MS
}
