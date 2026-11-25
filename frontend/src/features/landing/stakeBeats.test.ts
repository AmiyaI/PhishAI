import { describe, expect, it } from 'vitest'
import { arrivalDelays, beatForProgress, cardForScroll, countProgress, figureAt, formatFigure, parseFigure, pinnedProgress, scrollTargetFor, voiceGroup } from './stakeBeats.ts'

describe('which fact is on stage', () => {
  it('gives each fact an equal share of the pinned distance', () => {
    expect([0, 0.19, 0.2, 0.39, 0.4, 0.59, 0.6, 0.79, 0.8, 0.99].map((progress) => beatForProgress(progress, 5))).toEqual([0, 0, 1, 1, 2, 2, 3, 3, 4, 4])
  })

  it('holds the last fact at the end and the first before the start', () => {
    expect(beatForProgress(1, 5)).toBe(4)
    expect(beatForProgress(7, 5)).toBe(4)
    expect(beatForProgress(-3, 5)).toBe(0)
    expect(beatForProgress(Number.NaN, 5)).toBe(0)
    expect(beatForProgress(0.9, 1)).toBe(0)
  })

  it('measures progress through the pinned distance only', () => {
    // A track two and a half screens tall pins for one and a half.
    expect(pinnedProgress(300, 2500, 1000)).toBe(0)
    expect(pinnedProgress(0, 2500, 1000)).toBe(0)
    expect(pinnedProgress(-750, 2500, 1000)).toBe(0.5)
    expect(pinnedProgress(-1500, 2500, 1000)).toBe(1)
    expect(pinnedProgress(-2400, 2500, 1000)).toBe(1)
    expect(pinnedProgress(-10, 900, 1000)).toBe(0)
  })

  it('scrolls a jump to the middle of the fact, which that position then shows', () => {
    for (let index = 0; index < 5; index += 1) {
      const target = scrollTargetFor(index, 5, 4000, 2500, 1000)
      const top = 4000 - target
      expect(beatForProgress(pinnedProgress(top, 2500, 1000), 5)).toBe(index)
    }
    expect(scrollTargetFor(0, 5, 4000, 2500, 1000)).toBeGreaterThan(4000)
    expect(scrollTargetFor(4, 5, 4000, 2500, 1000)).toBeLessThan(4000 + 1500)
  })
})

describe('a figure counting up', () => {
  it.each([
    ['$20.9 billion', { before: '$', after: ' billion', value: 20.9, decimals: 1, grouped: false }],
    ['73%', { before: '', after: '%', value: 73, decimals: 0, grouped: false }],
    ['22,364', { before: '', after: '', value: 22364, decimals: 0, grouped: true }],
    ['Under 60 seconds', { before: 'Under ', after: ' seconds', value: 60, decimals: 0, grouped: false }],
    ['3 seconds', { before: '', after: ' seconds', value: 3, decimals: 0, grouped: false }],
  ])('finds the number in %s', (figure, parts) => {
    expect(parseFigure(figure)).toEqual(parts)
  })

  it('leaves a figure of only words alone', () => {
    expect(parseFigure('Every week')).toBeNull()
    expect(figureAt('Every week', 100, 900)).toBe('Every week')
  })

  it('keeps the words, the decimals and the grouping while it counts', () => {
    const parts = parseFigure('$442 billion')
    const group = parseFigure('22,364')
    expect(parts && formatFigure(parts, 221)).toBe('$221 billion')
    expect(group && formatFigure(group, 5123.4)).toBe('5,123')
    const money = parseFigure('$20.9 billion')
    expect(money && formatFigure(money, 4)).toBe('$4.0 billion')
  })

  it('starts at zero, decelerates, and ends exactly on the figure', () => {
    expect(figureAt('73%', 0, 900)).toBe('0%')
    const early = countProgress(225, 900)
    const late = countProgress(675, 900)
    expect(early).toBeGreaterThan(0.5)
    expect(late).toBeGreaterThan(early)
    expect(late - early).toBeLessThan(early)
    expect(figureAt('73%', 900, 900)).toBe('73%')
    expect(figureAt('$20.9 billion', 5000, 900)).toBe('$20.9 billion')
    expect(figureAt('73%', -50, 900)).toBe('0%')
  })
})

describe('the phone cards and the AI strip', () => {
  it('names the card in view from how far the row has scrolled', () => {
    expect([0, 140, 160, 300, 620, 900, 5000].map((left) => cardForScroll(left, 300, 3))).toEqual([0, 0, 1, 1, 2, 2, 2])
    expect(cardForScroll(-40, 300, 3)).toBe(0)
    expect(cardForScroll(400, 0, 3)).toBe(0)
    expect(cardForScroll(Number.NaN, 300, 3)).toBe(0)
  })

  it('brings the three AI figures in one after another', () => {
    expect(arrivalDelays(3)).toEqual([0, 700, 1400])
    expect(arrivalDelays(0)).toEqual([])
  })

  it('splits the voice line into one even part per figure', () => {
    const groups = Array.from({ length: 26 }, (_, bar) => voiceGroup(bar, 26, 3))
    expect(groups[0]).toBe(0)
    expect(groups[25]).toBe(2)
    expect(new Set(groups)).toEqual(new Set([0, 1, 2]))
    expect(groups).toEqual([...groups].sort((a, b) => a - b))
    for (const group of [0, 1, 2]) expect(groups.filter((value) => value === group).length).toBeGreaterThanOrEqual(8)
  })
})
