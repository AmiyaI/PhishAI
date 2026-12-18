import { describe, expect, it } from 'vitest'
import { activeWordCount } from './taglineProgress.ts'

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

