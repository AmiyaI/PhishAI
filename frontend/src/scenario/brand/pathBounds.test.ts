import { describe, expect, it } from 'vitest'
import { LOGOS } from './logos.ts'
import { pathBounds, type Bounds } from './pathBounds.ts'

function close(actual: Bounds, expected: Bounds) {
  for (const key of ['x', 'y', 'width', 'height'] as const) expect(actual[key], key).toBeCloseTo(expected[key], 6)
}

describe('path bounds', () => {
  it('measures straight lines, absolute and relative', () => {
    close(pathBounds('M2 3L10 3L10 9Z'), { x: 2, y: 3, width: 8, height: 6 })
    close(pathBounds('m2 3h8v6h-8z'), { x: 2, y: 3, width: 8, height: 6 })
    // Pairs after a moveto are linetos.
    close(pathBounds('M1 1 5 1 5 4'), { x: 1, y: 1, width: 4, height: 3 })
  })

  it('reads numbers written without separators', () => {
    close(pathBounds('M.5.5l1-1.5h2'), { x: 0.5, y: -1, width: 3, height: 1.5 })
  })

  it('measures a cubic curve at its extreme, not at its control points', () => {
    // A symmetric arch from (0,0) to (10,0) whose controls are at y = 8 peaks at y = 6.
    close(pathBounds('M0 0C0 8 10 8 10 0'), { x: 0, y: 0, width: 10, height: 6 })
  })

  it('reflects the control point of a smooth curve', () => {
    // The second arch mirrors the first, so it dips to y = -6.
    close(pathBounds('M0 0C0 8 10 8 10 0S20 -8 20 0'), { x: 0, y: -6, width: 20, height: 12 })
  })

  it('measures quadratic curves', () => {
    // Peak of a quadratic with its control at y = 8 is halfway: y = 4.
    close(pathBounds('M0 0Q5 8 10 0'), { x: 0, y: 0, width: 10, height: 4 })
    close(pathBounds('M0 0Q5 8 10 0T20 0'), { x: 0, y: -4, width: 20, height: 8 })
  })

  it('measures arcs by the part of the ellipse they sweep', () => {
    // A full circle of radius 5 around (12, 12), drawn as two half arcs.
    close(pathBounds('M7 12a5 5 0 1 0 10 0a5 5 0 1 0-10 0'), { x: 7, y: 7, width: 10, height: 10 })
    // The upper half only, with compact flags.
    close(pathBounds('M7 12A5 5 0 0 1 17 12'), { x: 7, y: 7, width: 10, height: 5 })
  })

  it('refuses path data it cannot read', () => {
    expect(() => pathBounds('M1 1 L x')).toThrow('Unreadable path data')
  })

  it.each(Object.entries(LOGOS))('fits %s inside the 24 by 24 box Simple Icons draws in', (_slug, icon) => {
    const box = pathBounds(icon.path)
    expect(box.x).toBeGreaterThanOrEqual(-0.01)
    expect(box.y).toBeGreaterThanOrEqual(-0.01)
    expect(box.x + box.width).toBeLessThanOrEqual(24.01)
    expect(box.y + box.height).toBeLessThanOrEqual(24.01)
    expect(box.width).toBeGreaterThan(0)
    expect(box.height).toBeGreaterThan(0)
  })
})
