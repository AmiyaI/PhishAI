import { describe, expect, it } from 'vitest'
import { BLACK, WHITE, contrast, foregroundOn, isHex, luminance, type Hex } from './color.ts'

describe('colour contrast (WCAG 2.2)', () => {
  it('measures the extremes and known pairs', () => {
    expect(luminance(BLACK)).toBe(0)
    expect(luminance(WHITE)).toBeCloseTo(1, 10)
    expect(contrast(BLACK, WHITE)).toBeCloseTo(21, 10)
    expect(contrast(WHITE, BLACK)).toBeCloseTo(21, 10)
    expect(contrast('#777777', WHITE)).toBeCloseTo(4.48, 2)
    expect(contrast('#0078D4', WHITE)).toBeCloseTo(4.53, 2)
    expect(contrast('#ff9900', WHITE)).toBeCloseTo(2.14, 2)
  })

  it('accepts only #RRGGBB', () => {
    expect(isHex('#0078D4')).toBe(true)
    expect(isHex('#0078d4')).toBe(true)
    for (const bad of ['0078D4', '#07D', '#0078D4FF', 'red', '#GG0000']) expect(isHex(bad)).toBe(false)
    expect(() => luminance('red' as Hex)).toThrow('Not a #RRGGBB colour')
  })

  it('picks black or white on any fill, always at AA for text', () => {
    expect(foregroundOn('#FFCC00')).toBe(BLACK)
    expect(foregroundOn('#002991')).toBe(WHITE)
    // White wherever it reaches AA, even when black would contrast slightly more.
    expect(foregroundOn('#0078D4')).toBe(WHITE)
    expect(foregroundOn('#FF9900')).toBe(BLACK)
    // Every grey from black to white.
    for (let level = 0; level < 256; level += 1) {
      const fill: Hex = `#${level.toString(16).padStart(2, '0').repeat(3)}`
      expect(contrast(fill, foregroundOn(fill))).toBeGreaterThanOrEqual(4.5)
    }
  })
})
