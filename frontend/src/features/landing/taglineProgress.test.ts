import { describe, expect, it } from 'vitest'
import { PRISM_TILT, activeWordCount, prismTilt, visibleChipCount } from './taglineProgress.ts'

const VIEWPORT = 1000

describe('activeWordCount', () => {
  it('lights nothing before the tagline reaches the start line', () => {
    expect(activeWordCount({ top: 900, height: 100 }, VIEWPORT, 12)).toBe(0)
  })

  it('lights words one by one in reading order as the tagline rises', () => {
    const counts = [800, 750, 700, 650, 600, 550, 500, 450, 400, 350].map((top) =>
      activeWordCount({ top, height: 100 }, VIEWPORT, 12),
    )
    expect(counts[0]).toBe(0)
    expect(counts.at(-1)).toBe(12)
    for (let index = 1; index < counts.length; index++) {
      expect(counts[index]).toBeGreaterThanOrEqual(counts[index - 1] ?? 0)
    }
    expect(new Set(counts).size).toBeGreaterThan(5)
  })

  it('lights every word once the tagline is past the trigger line, even after a jump', () => {
    expect(activeWordCount({ top: -2000, height: 100 }, VIEWPORT, 12)).toBe(12)
  })
})

describe('visibleChipCount', () => {
  it('shows one more red flag for each equal share of the words lit', () => {
    expect([0, 2, 3, 5, 6, 9, 11, 12].map((active) => visibleChipCount(active, 12, 4))).toEqual([0, 0, 1, 1, 2, 3, 3, 4])
  })

  it('never shows more flags than there are, and shows them all without words', () => {
    expect(visibleChipCount(40, 12, 4)).toBe(4)
    expect(visibleChipCount(0, 0, 4)).toBe(4)
  })
})

describe('prismTilt', () => {
  it('tilts from one side to the other as the panel crosses the screen', () => {
    expect(prismTilt({ top: VIEWPORT, height: 600 }, VIEWPORT)).toBe(-PRISM_TILT)
    expect(prismTilt({ top: (VIEWPORT - 600) / 2, height: 600 }, VIEWPORT)).toBe(0)
    expect(prismTilt({ top: -600, height: 600 }, VIEWPORT)).toBe(PRISM_TILT)
  })

  it('stays within its range however far the page jumps', () => {
    expect(prismTilt({ top: 9000, height: 600 }, VIEWPORT)).toBe(-PRISM_TILT)
    expect(prismTilt({ top: -9000, height: 600 }, VIEWPORT)).toBe(PRISM_TILT)
  })
})
