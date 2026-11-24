import { describe, expect, it } from 'vitest'
import { PULSE_CYCLE_MS, PULSE_POINT_MS, PULSE_POINTS, PULSE_STAGGER_MS, pulseArrival, pulseDelays, pulsePoints, type ConduitId } from './conduits.ts'

const CONDUITS: readonly ConduitId[] = ['upper-left', 'upper-right', 'lower-right']

describe('conduit pulses', () => {
  it.each(CONDUITS)('places %s points inside the picture, in order along the tube', (id) => {
    const points = pulsePoints(id)
    expect(points).toHaveLength(PULSE_POINTS)
    for (const point of points) {
      expect(point.left).toBeGreaterThan(0)
      expect(point.left).toBeLessThan(100)
      expect(point.top).toBeGreaterThan(0)
      expect(point.top).toBeLessThan(100)
    }
    // Evenly spaced: no two neighbours sit on top of each other or far apart.
    const steps = points.slice(1).map((point, index) => {
      const previous = points[index] ?? point
      return Math.hypot((point.left - previous.left) * 16.72, (point.top - previous.top) * 9.41)
    })
    expect(Math.min(...steps)).toBeGreaterThan(20)
    expect(Math.max(...steps) / Math.min(...steps)).toBeLessThan(1.5)
  })

  it('keeps the pulses on the tubes the render actually draws', () => {
    // Spot checks against the traced render: the upper left tube hugs the left edge
    // in its middle, the lower right one rises from the bottom right.
    expect(Math.min(...pulsePoints('upper-left').map((point) => point.left))).toBeLessThan(6)
    expect(pulsePoints('lower-right')[0]?.top).toBeGreaterThan(85)
    expect(pulsePoints('upper-right').at(-1)?.top).toBeLessThan(15)
  })

  it('sends one pulse every half cycle, each travelling in a little over a second', () => {
    expect(PULSE_CYCLE_MS / 2).toBeGreaterThanOrEqual(4000)
    expect(pulseDelays(0)).toEqual(Array.from({ length: PULSE_POINTS }, (_, index) => index * PULSE_STAGGER_MS))
    expect(pulseDelays(1)[0]).toBe(PULSE_CYCLE_MS / 2)
    expect(pulseArrival(0)).toBe((PULSE_POINTS - 1) * PULSE_STAGGER_MS + PULSE_POINT_MS)
    expect(pulseArrival(1)).toBe(pulseArrival(0) + PULSE_CYCLE_MS / 2)
    expect(pulseArrival(1)).toBeLessThan(PULSE_CYCLE_MS)
  })
})
