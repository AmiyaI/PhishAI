import { describe, expect, it } from 'vitest'
import { allStats, beats } from './stakes.ts'
import { ARRIVAL_SPREAD_MS, arrivalDelays, beatForProgress, cardForScroll, figureGlyphs, glyphStep, pinFits, pinnedProgress, railLabel, scrollTargetFor, voiceGroup } from './stakeBeats.ts'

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

  it('measures from where the stage holds, when it holds below the top of the screen', () => {
    // A 400px stage held 250px down pins while the track's top falls from 250 by the track less the stage.
    expect(pinnedProgress(250, 2000, 400, 250)).toBe(0)
    expect(pinnedProgress(250 - 800, 2000, 400, 250)).toBe(0.5)
    expect(pinnedProgress(250 - 1600, 2000, 400, 250)).toBe(1)
    expect(pinnedProgress(400, 2000, 400, 250)).toBe(0)
  })

  it('scrolls a jump to the middle of the fact, which that position then shows', () => {
    for (const stickyTop of [0, 96, 250]) {
      for (let index = 0; index < 5; index += 1) {
        const target = scrollTargetFor(index, 5, 4000, 2500, 1000, stickyTop)
        const top = 4000 - target
        expect(beatForProgress(pinnedProgress(top, 2500, 1000, stickyTop), 5)).toBe(index)
      }
    }
    expect(scrollTargetFor(0, 5, 4000, 2500, 1000)).toBeGreaterThan(4000)
    expect(scrollTargetFor(4, 5, 4000, 2500, 1000)).toBeLessThan(4000 + 1500)
  })

  it('pins only a stage that fits under the header with as much room below it', () => {
    // Centred on a tall screen it fits; held just under the header on a short one, it may not.
    expect(pinFits(450, 1024, (1024 - 450) / 2)).toBe(true)
    expect(pinFits(450, 512, 96)).toBe(false)
    expect(pinFits(320, 512, 96)).toBe(true)
    expect(pinFits(322, 512, 96)).toBe(false)
    expect(pinFits(0, 900, 96)).toBe(false)
  })
})

describe('a figure arriving', () => {
  // The owner's rule for a sourced statistic: it is never shown at a value other than its true one. The
  // figure arrives by moving its characters, so what they spell is the figure itself at every moment.
  it.each(allStats.map((stat) => [stat.figure] as const))('spells %s exactly, in reading order, whatever moves', (figure) => {
    const glyphs = figureGlyphs(figure)
    expect(glyphs.words.map((word) => word.chars.map((glyph) => glyph.char).join('')).join(' ')).toBe(figure)
    expect(glyphs.words.flatMap((word) => word.chars.map((glyph) => glyph.index))).toEqual(Array.from({ length: glyphs.count }, (_, index) => index))
  })

  it('lands every figure within the same short spread, whatever its length', () => {
    for (const stat of allStats) {
      const { count } = figureGlyphs(stat.figure)
      expect(glyphStep(count) * (count - 1), stat.figure).toBeLessThanOrEqual(ARRIVAL_SPREAD_MS)
      expect(glyphStep(count), stat.figure).toBeGreaterThan(0)
    }
    expect(glyphStep(1)).toBe(0)
    expect(glyphStep(0)).toBe(0)
  })

  it('labels each dot on the rail with its figure, the unit shortened and the number unchanged', () => {
    expect(beats.map((beat) => railLabel(beat.figure))).toEqual(['Every week', '$20.9B', 'Under 60 sec', '73%', '$442B'])
    for (const beat of beats) {
      const numbers = (text: string) => text.match(/\d[\d,.]*/g) ?? []
      expect(numbers(railLabel(beat.figure)), beat.id).toEqual(numbers(beat.figure))
    }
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
