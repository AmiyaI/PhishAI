import { describe, expect, it } from 'vitest'
import type { Calibration } from '../api/types.ts'
import { calibrationLine, formatDay, freezeLine, percent, roundStatusNote, score, streakChangeLine, streakStatusLine } from './copy.ts'

const calibration = (over: Partial<Calibration> = {}): Calibration => ({ hits: 3, misses: 1, falseAlarms: 0, correctRejections: 4, ...over })

describe('progression copy', () => {
  it('describes every streak status, with the days at stake', () => {
    const streak = { days: 4, longest: 6, freezeAvailableThisWeek: true }
    expect(streakStatusLine({ ...streak, status: 'due_today' })).toBe('Finish a round today to keep your 4 day streak.')
    expect(streakStatusLine({ ...streak, days: 1, status: 'due_today' })).toBe('Finish a round today to keep your 1 day streak.')
    expect(streakStatusLine({ ...streak, status: 'freeze_pending' })).toMatch(/weekly freeze keeps your 4 day streak\.$/)
    expect(streakStatusLine({ ...streak, days: 0, status: 'paused' })).toBe('Your streak paused. Finish a round to start a new one.')
    expect(streakStatusLine({ ...streak, days: 0, status: 'not_started' })).toBe('Finish a round to start a streak.')
    expect(streakStatusLine({ ...streak, status: 'done_today' })).toBe('Today counts. Come back tomorrow to keep it going.')
  })

  it('says whether the weekly freeze is ready', () => {
    expect(freezeLine({ days: 2, longest: 2, status: 'done_today', freezeAvailableThisWeek: true })).toMatch(/ready/)
    expect(freezeLine({ days: 2, longest: 2, status: 'done_today', freezeAvailableThisWeek: false })).toMatch(/used/)
  })

  it('describes every streak change, naming the day a freeze covered', () => {
    expect(streakChangeLine({ change: 'extended', days: 1, longest: 1 })).toBe('Your streak starts today.')
    expect(streakChangeLine({ change: 'extended', days: 5, longest: 5 })).toBe('Day 5 of your streak.')
    expect(streakChangeLine({ change: 'freeze_used', days: 6, longest: 6, frozenDay: '2026-11-23' })).toBe(
      'Your weekly freeze covered Monday, November 23, so your streak goes on. Day 6.',
    )
    expect(streakChangeLine({ change: 'reset', days: 1, longest: 9 })).toBe('A new streak starts today. Your longest so far is 9 days.')
    expect(streakChangeLine({ change: 'already_counted', days: 3, longest: 3 })).toMatch(/already counts/)
    expect(streakChangeLine({ change: 'not_counted', days: 3, longest: 3 })).toMatch(/did not count/)
  })

  it('reads a local date as the calendar date it names, in any zone', () => {
    expect(formatDay('2026-01-01')).toBe('Thursday, January 1')
  })

  it('explains a round that did not count, and says nothing for one that did', () => {
    expect(roundStatusNote('counts')).toBeNull()
    for (const status of ['too_few_fresh', 'too_small', 'abandoned'] as const) expect(roundStatusNote(status)).toMatch(/XP/)
  })

  it('puts the lean in one sentence, and says how to see it before there is one', () => {
    expect(calibrationLine(calibration())).toMatch(/Answer both/)
    expect(calibrationLine(calibration({ bias: 'cautious' }))).toMatch(/^You lean cautious/)
    expect(calibrationLine(calibration({ bias: 'balanced' }))).toMatch(/^You are balanced/)
    expect(calibrationLine(calibration({ bias: 'trusting' }))).toMatch(/^You lean trusting/)
  })

  it('scores right answers from the calibration counts', () => {
    expect(score(calibration())).toEqual({ right: 7, answered: 8 })
    expect(percent(1, 3)).toBe(33)
    expect(percent(0, 0)).toBeNull()
  })
})
