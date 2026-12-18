import { describe, expect, it } from 'vitest'
import { samplePolyline, travelKeyframes } from './path.ts'

describe('samplePolyline', () => {
  it('spaces points evenly along every segment, with the heading of each', () => {
    const points = samplePolyline(
      [
        [0, 0],
        [100, 0],
        [100, 100],
      ],
      5,
    )
    expect(points.map(({ x, y }) => [x, y])).toEqual([
      [0, 0],
      [50, 0],
      [100, 0],
      [100, 50],
      [100, 100],
    ])
    expect(points[1]?.angle).toBe(0)
    expect(points[3]?.angle).toBe(90)
  })

  it('can start and stop part way along', () => {
    const points = samplePolyline(
      [
        [0, 0],
        [200, 0],
      ],
      3,
      0.25,
      0.75,
    )
    expect(points.map(({ x }) => x)).toEqual([50, 100, 150])
  })

  it('returns nothing for a line too short to follow', () => {
    expect(samplePolyline([[0, 0]], 4)).toEqual([])
  })
})

describe('travelKeyframes', () => {
  it('moves and turns with transform and fades in and out with opacity, nothing else', () => {
    const frames = travelKeyframes(
      samplePolyline(
        [
          [0, 0],
          [0, 300],
        ],
        11,
      ),
    )
    expect(frames).toHaveLength(11)
    for (const frame of frames) expect(Object.keys(frame).sort()).toEqual(['offset', 'opacity', 'transform'])
    expect(frames[0]?.['opacity']).toBe(0)
    expect(frames[5]?.['opacity']).toBe(1)
    expect(frames[10]?.['opacity']).toBe(0)
    expect(frames[5]?.['transform']).toBe('translate(0.0px, 150.0px) translate(-50%, -50%) rotate(90.0deg)')
    expect(frames.map((frame) => frame.offset)).toEqual(frames.map((_, index) => index / 10))
  })
})
