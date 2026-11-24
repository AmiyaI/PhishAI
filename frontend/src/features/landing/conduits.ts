// Where light travels in the hero's conduit render (art/hero-conduits-*.avif,
// 1672x941). Each conduit's centre line was traced from the render in its own
// pixels, from its pink end to its blue end, the direction the messages flow.
// Packets of light are carried along these lines continuously (HeroStage.tsx),
// scaled to whatever size the picture is drawn at.
import { samplePolyline, travelKeyframes } from '../../motion/path.ts'

export const CONDUIT_RENDER = { width: 1672, height: 941 } as const

export type ConduitId = 'upper-left' | 'upper-right' | 'lower-right'

type Point = readonly [x: number, y: number]

export const CENTRE_LINES: Record<ConduitId, readonly Point[]> = {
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

/** Points per trip: enough that a packet follows the tube's curves smoothly. */
export const TRIP_POINTS = 24

/**
 * One trip along each conduit, in milliseconds. Different lengths keep the
 * tubes out of step, so the light never pulses in unison; each is an ambient
 * loop of 4 seconds or longer (design rules B7).
 */
export const TRIP_MS: Record<ConduitId, number> = { 'upper-left': 4800, 'upper-right': 4200, 'lower-right': 5400 }

/** Packets in flight on each conduit at once, evenly spaced through the trip. */
export const PACKETS_PER_CONDUIT = 3

/** The whole iteration eases in and out (the ambient sine curve), so a packet launches and settles. */
export const TRIP_EASING = 'cubic-bezier(0.37, 0, 0.63, 1)'

/** The conduit's centre line in pixels of a box drawn `width` by `height`, inset from both ends. */
export function conduitPath(id: ConduitId, width: number, height: number) {
  const scaled = CENTRE_LINES[id].map(([x, y]) => [(x / CONDUIT_RENDER.width) * width, (y / CONDUIT_RENDER.height) * height] as const)
  return samplePolyline(scaled, TRIP_POINTS, 0.04, 0.96)
}

/** Keyframes and timing for packet `index` of a conduit drawn at `width` by `height`. */
export function packetAnimation(id: ConduitId, index: number, width: number, height: number) {
  const duration = TRIP_MS[id]
  return {
    keyframes: travelKeyframes(conduitPath(id, width, height)),
    timing: {
      duration,
      // A negative delay starts each packet part way through its trip, so the tube is lit from the first frame.
      delay: -(duration * index) / PACKETS_PER_CONDUIT,
      iterations: Number.POSITIVE_INFINITY,
      easing: TRIP_EASING,
    } satisfies KeyframeEffectOptions,
  }
}
