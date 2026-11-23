import { describe, expect, it } from 'vitest'
import { describeReset, describeWait, formatDuration } from './resetTime.ts'

/** ICU separates the time from AM/PM with a narrow no-break space; compare words, not space characters. */
function words(text: string): string {
  return text.replace(/\s/g, ' ')
}

describe('formatDuration', () => {
  it.each([
    [1, 'less than a minute'],
    [59, 'less than a minute'],
    [60, '1 minute'],
    [61, '2 minutes'],
    [45 * 60, '45 minutes'],
    [3600, '1 hour'],
    [3600 + 60, '1 hour and 1 minute'],
    [3 * 3600 + 12 * 60, '3 hours and 12 minutes'],
    [86_400, '24 hours'],
  ])('%i seconds reads as %s', (seconds, expected) => {
    expect(formatDuration(seconds)).toBe(expected)
  })
})

describe('describeReset', () => {
  it('names the duration and the clock time on the same day', () => {
    const now = new Date('2026-11-23T15:48:00Z')
    expect(words(describeReset(3 * 3600 + 12 * 60, { now, timeZone: 'UTC' }))).toBe(
      'It resets in 3 hours and 12 minutes, at 7:00 PM.',
    )
  })

  it('says tomorrow when the reset falls on the next local day', () => {
    // 20:00 in New York is 01:00 UTC: the UTC day rolls over at 19:00 local time the next evening.
    const now = new Date('2026-11-24T01:00:00Z')
    expect(words(describeReset(23 * 3600, { now, timeZone: 'America/New_York' }))).toBe(
      'It resets in 23 hours, at 7:00 PM tomorrow.',
    )
  })
})

describe('describeWait', () => {
  it.each([
    [1, 'Try again in 1 second.'],
    [2, 'Try again in 2 seconds.'],
    [59, 'Try again in 59 seconds.'],
    [60, 'Try again in 1 minute.'],
    [150, 'Try again in 3 minutes.'],
  ])('%i seconds reads as %s', (seconds, expected) => {
    expect(describeWait(seconds)).toBe(expected)
  })
})
