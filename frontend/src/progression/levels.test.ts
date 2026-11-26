import { describe, expect, it } from 'vitest'
import type { LevelProgress } from '../api/types.ts'
import { MAX_LEVEL, TITLE_BANDS, formatAward, levelProgressLine, levelStart, levelsGainedLine, nextLevelLine } from './levels.ts'

const level = (over: Partial<LevelProgress> = {}): LevelProgress => ({
  level: 3,
  title: 'Observer',
  totalXp: 220,
  xpIntoLevel: 40,
  xpForNextLevel: 120,
  xpToNextLevel: 80,
  fraction: 40 / 120,
  ...over,
})

describe('the level ladder', () => {
  it('bands the titles without gaps from level 1 to 20', () => {
    expect(TITLE_BANDS[0]?.from).toBe(1)
    expect(TITLE_BANDS.at(-1)?.to).toBe(MAX_LEVEL)
    TITLE_BANDS.forEach((band, index) => {
      const next = TITLE_BANDS[index + 1]
      if (next) expect(next.from).toBe(band.to + 1)
      expect(band.startsAt).toBe(levelStart(band.from))
    })
  })

  it('says what is left to the next level, and the top of the ladder plainly', () => {
    expect(nextLevelLine(level())).toBe('80 XP to level 4')
    expect(levelProgressLine(level())).toBe('40 of 120 XP')
    const top: LevelProgress = { level: 20, title: 'Guardian', totalXp: 5120, xpIntoLevel: 180, fraction: 1 }
    expect(nextLevelLine(top)).toBe('Top level reached. 5,120 XP in total.')
    expect(levelProgressLine(top)).toBe('5,120 XP')
  })

  it('words awards and levels gained', () => {
    expect(formatAward(15)).toBe('+15 XP')
    expect(levelsGainedLine([])).toBeNull()
    expect(levelsGainedLine([4])).toBe('Level 4')
    expect(levelsGainedLine([3, 4])).toBe('Levels 3 and 4')
    expect(levelsGainedLine([2, 3, 4])).toBe('Levels 2, 3 and 4')
  })
})
