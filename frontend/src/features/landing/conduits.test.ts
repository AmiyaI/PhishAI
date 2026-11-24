import { describe, expect, it } from 'vitest'
import { CENTRE_LINES, CONDUIT_RENDER, PACKETS_PER_CONDUIT, TRIP_MS, TRIP_POINTS, conduitPath, packetAnimation, type ConduitId } from './conduits.ts'

const CONDUITS = Object.keys(CENTRE_LINES) as ConduitId[]

describe('conduit light', () => {
  it.each(CONDUITS)('keeps the %s trip inside the picture, scaled to the size it is drawn at', (id) => {
    for (const [width, height] of [
      [1672, 941],
      [780, 439],
    ] as const) {
      const points = conduitPath(id, width, height)
      expect(points).toHaveLength(TRIP_POINTS)
      for (const point of points) {
        expect(point.x).toBeGreaterThanOrEqual(0)
        expect(point.x).toBeLessThanOrEqual(width)
        expect(point.y).toBeGreaterThanOrEqual(0)
        expect(point.y).toBeLessThanOrEqual(height)
      }
    }
  })

  it('follows the tubes the render actually draws', () => {
    // Spot checks against the traced render: the upper left tube hugs the left edge in its
    // middle, the lower right one rises from the bottom right, the upper right leaves at the top.
    const { width, height } = CONDUIT_RENDER
    expect(Math.min(...conduitPath('upper-left', width, height).map((point) => point.x))).toBeLessThan(width * 0.06)
    expect(conduitPath('lower-right', width, height)[0]?.y).toBeGreaterThan(height * 0.85)
    expect(conduitPath('upper-right', width, height).at(-1)?.y).toBeLessThan(height * 0.15)
  })

  it('keeps several packets in flight on every tube, out of step with the others', () => {
    for (const id of CONDUITS) {
      // An ambient loop: 4 seconds or longer per trip (design rules B7).
      expect(TRIP_MS[id]).toBeGreaterThanOrEqual(4000)
      const delays = Array.from({ length: PACKETS_PER_CONDUIT }, (_, index) => packetAnimation(id, index, 800, 450).timing.delay)
      // Evenly spread through the trip, so the tube is lit from the first frame.
      expect(delays).toEqual(Array.from({ length: PACKETS_PER_CONDUIT }, (_, index) => -(TRIP_MS[id] * index) / PACKETS_PER_CONDUIT))
      expect(packetAnimation(id, 0, 800, 450).timing.iterations).toBe(Number.POSITIVE_INFINITY)
    }
    expect(new Set(Object.values(TRIP_MS)).size).toBe(CONDUITS.length)
    expect(PACKETS_PER_CONDUIT).toBeGreaterThanOrEqual(2)
  })
})
